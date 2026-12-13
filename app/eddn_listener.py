"""
EDDN (Elite Dangerous Data Network) Listener
Real-time market data stream from community players

Connects to EDDN ZeroMQ stream and updates local commodity database
"""

import zmq
import zlib
import json
import sqlite3
import threading
import time
from datetime import datetime
from typing import Optional
import logging
import carrier_names
import system_info_cache

log = logging.getLogger('EliteMining.EDDN')


def _build_price_upsert_sql() -> str:
    """Shared by every price writer: a late or replayed report must never overwrite a fresher price.

    julianday() because stored dates mix '...Z', '....000Z' and '+00:00'; equal dates keep the stored price,
    and a stored row with no readable date is always replaced. Station details are not prices: any report
    may fill a missing type, coordinates or arrival distance (search write-backs carry them merged in from
    Ardent/Spansh), and a report without a type never erases a known one.
    """
    newer = ('(julianday(commodity_prices_data.updated_at) IS NULL '
             'OR julianday(excluded.updated_at) > julianday(commodity_prices_data.updated_at))')
    unknown = "({0} IS NULL OR {0} IN ('', 'Unknown'))"
    price_cols = ', '.join(f'{c} = CASE WHEN {newer} THEN excluded.{c} ELSE {c} END'
                           for c in ('sell_price', 'buy_price', 'demand', 'stock', 'market_id', 'updated_at', 'source'))
    detail_cols = ', '.join(f'{c} = COALESCE(excluded.{c}, {c})'
                            for c in ('system_x', 'system_y', 'system_z', 'distance_to_arrival'))
    return f'''
        INSERT INTO commodity_prices_data
        (system_name, system_x, system_y, system_z, station_name, station_type,
         commodity_name, sell_price, buy_price, demand, stock, distance_to_arrival,
         market_id, updated_at, source)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(system_name, station_name, commodity_name) DO UPDATE SET
            {price_cols}, {detail_cols},
            station_type = CASE
                WHEN {unknown.format('excluded.station_type')} THEN COALESCE(station_type, excluded.station_type)
                WHEN {unknown.format('station_type')} OR {newer} THEN excluded.station_type
                ELSE station_type END
    '''


class EDDNListener:
    """
    Listens to EDDN stream and updates local commodity price database.
    Only stores commodities relevant to EliteMining searches.
    """

    EDDN_RELAY = "tcp://eddn.edcd.io:9500"
    RECONNECT_DELAY = 30  # Seconds between reconnection attempts
    SILENT_RECONNECT_SECS = 180  # Reconnect after this long with no messages
    CLEANUP_INTERVAL = 3600  # Clean up old data every hour
    MAX_DATA_AGE_HOURS = 336  # Keep data for 14 days
    MAX_DB_SIZE_BYTES = 350 * 1024 * 1024  # 350MB size cap safety net

    # Only store these commodities — everything else is discarded at ingestion
    TRACKED_COMMODITIES = frozenset({
        # Mining high-value
        "opal", "voidopal",
        "lowtemperaturediamond",
        "painite",
        "platinum",
        "bromellite",
        "alexandrite",
        "benitoite",
        "grandidierite",
        "monazite",
        "musgravite",
        "rhodplumsite",
        "serendibite",
        "taaffeite",
        # Surface mining
        "bastnasite", "deuterium", "diamond", "helium", "helium3", "iridium", "jadeite", "magnesite", "olivine", "periclasedunite", "quartzpyroxenite", "ruby", "sapphire", "thortveitite",
        # Carrier fuel & common high-value
        "tritium",
        "gold",
        "silver",
        "palladium",
        "osmium",
        "uranium",
        "cobalt",
        "indium",
        "beryllium",
        "gallium",
        "indite",
        "praseodymium",
        "samarium",
        "coltan",
        "lepidolite",
        "bertrandite",
        "lithium",
    })

    PRICE_UPSERT_SQL = _build_price_upsert_sql()

    def __init__(self, database_path: str):
        """
        Initialize EDDN listener
        
        Args:
            database_path: Path to marketplace_cache.db
        """
        self.database_path = database_path
        self.running = False
        self.thread = None
        self.cleanup_thread = None
        self.messages_received = 0
        self.last_message_time = None
        self.last_cleanup_time = time.time()
        self._init_database()

    def _init_database(self):
        """Create tables if they don't exist"""
        # WAL lets the UI read and write while this thread commits; the mode is stored in the file
        try:
            wal_conn = sqlite3.connect(self.database_path)
            try:
                mode = wal_conn.execute('PRAGMA journal_mode=WAL').fetchone()[0]
                if str(mode).lower() != 'wal':
                    log.warning(f"EDDN database stayed in {mode} mode, continuing")
            finally:
                wal_conn.close()
        except Exception as e:
            log.warning(f"Could not switch EDDN database to WAL, continuing: {e}")
        try:
            with sqlite3.connect(self.database_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS system_coords (
                        name TEXT PRIMARY KEY,
                        x REAL,
                        y REAL,
                        z REAL,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS commodity_prices_data (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        system_name TEXT,
                        system_x REAL,
                        system_y REAL,
                        system_z REAL,
                        station_name TEXT,
                        station_type TEXT,
                        commodity_name TEXT,
                        sell_price INTEGER,
                        buy_price INTEGER,
                        demand INTEGER,
                        stock INTEGER,
                        distance_to_arrival INTEGER,
                        market_id INTEGER,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(system_name, station_name, commodity_name)
                    )
                ''')
                EDDNListener.ensure_source_column(cursor)
                cursor.execute('''
                    CREATE INDEX IF NOT EXISTS idx_commodity_name
                    ON commodity_prices_data(commodity_name)
                ''')
                cursor.execute('''
                    CREATE INDEX IF NOT EXISTS idx_commodity_name_lower_updated
                    ON commodity_prices_data(LOWER(commodity_name), updated_at)
                ''')
                cursor.execute('''
                    CREATE INDEX IF NOT EXISTS idx_market_id
                    ON commodity_prices_data(market_id)
                ''')
                # Station metadata cache — populated from EDDN Docked/Location events.
                # Commodity messages don't carry stationType, so we cache it separately.
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS station_metadata (
                        market_id INTEGER PRIMARY KEY,
                        station_name TEXT,
                        system_name TEXT,
                        station_type TEXT,
                        max_landing_pad_size INTEGER,
                        distance_to_arrival REAL,
                        updated_at TEXT
                    )
                ''')
                cursor.execute('''
                    CREATE INDEX IF NOT EXISTS idx_station_metadata_mid
                    ON station_metadata(market_id)
                ''')
                # Powerplay data — populated from FSDJump/Location journal events
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS system_powerplay (
                        system_name TEXT PRIMARY KEY,
                        controlling_power TEXT,
                        power_state TEXT,
                        powers TEXT,
                        updated_at TEXT
                    )
                ''')
                cursor.execute('''
                    CREATE INDEX IF NOT EXISTS idx_powerplay_system_nocase
                    ON system_powerplay(system_name COLLATE NOCASE)
                ''')
                # System status (security, faction states...) from FSDJump/Location/CarrierJump
                carrier_names.ensure_tables(cursor)
                system_info_cache.ensure_table(cursor)
                # Drop FTS5 table if it exists from older versions (unused, wastes space)
                cursor.execute('DROP TABLE IF EXISTS commodity_prices_fts')
                conn.commit()
                log.info("EDDN database initialized")
        except Exception as e:
            log.error(f"EDDN database init error: {e}")
        
    @staticmethod
    def ensure_source_column(cursor):
        """Add the price source column to caches created before it existed."""
        columns = {row[1] for row in cursor.execute('PRAGMA table_info(commodity_prices_data)').fetchall()}
        if columns and 'source' not in columns:
            cursor.execute('ALTER TABLE commodity_prices_data ADD COLUMN source TEXT')

    def start(self):
        """Start the EDDN listener in background thread"""
        if self.running:
            log.warning("EDDN listener already running")
            return
        
        # Purge stale data on startup (no point keeping >8h old prices)
        deleted = self._cleanup_old_data()
        if deleted > 0:
            log.info(f"🧹 Startup cleanup: removed {deleted:,} stale records")
            
        self.running = True
        self.thread = threading.Thread(target=self._listen_loop, daemon=True)
        self.thread.start()
        
        # Start cleanup thread
        self.cleanup_thread = threading.Thread(target=self._cleanup_loop, daemon=True)
        self.cleanup_thread.start()
        
        log.info("EDDN listener started (with auto-cleanup every hour)")
        
    def stop(self):
        """Stop the EDDN listener"""
        self.running = False
        if self.thread:
            self.thread.join(timeout=5)
        if self.cleanup_thread:
            self.cleanup_thread.join(timeout=5)
        log.info("EDDN listener stopped")
    
    def _cleanup_loop(self):
        """Periodic cleanup of old data (runs in background thread)"""
        while self.running:
            try:
                # Wait for cleanup interval
                time.sleep(self.CLEANUP_INTERVAL)
                
                if not self.running:
                    break
                
                # Perform cleanup
                log.info("🧹 Running database cleanup (14d for market data; PowerPlay kept until size cap)...")
                deleted_count = self._cleanup_old_data()
                log.info(f"🧹 Cleanup complete: Removed {deleted_count:,} old records")
                
            except Exception as e:
                log.error(f"Cleanup loop error: {e}")
    
    def _cleanup_old_data(self) -> int:
        """
        Remove data older than MAX_DATA_AGE_HOURS
        
        Returns:
            Number of records deleted
        """
        try:
            with sqlite3.connect(self.database_path) as conn:
                cursor = conn.cursor()

                # Delete data older than MAX_DATA_AGE_HOURS from most tables.
                # system_powerplay is excluded - PowerPlay control/state only changes on the
                # weekly tick, and often persists across many ticks, so a fixed age cutoff would
                # discard still-accurate data. It's bounded instead by the size cap below.
                cutoff_expr = f"datetime('now', '-{self.MAX_DATA_AGE_HOURS} hours')"
                total_deleted = 0
                for table in ('commodity_prices_data', 'station_metadata', 'system_coords'):
                    cursor.execute(f'DELETE FROM {table} WHERE updated_at < {cutoff_expr}')
                    total_deleted += cursor.rowcount
                deleted_data = total_deleted
                conn.commit()

            # Size cap: if DB exceeds 100MB, delete oldest rows until under limit
            import os
            db_size = os.path.getsize(self.database_path)
            if db_size > self.MAX_DB_SIZE_BYTES:
                log.warning(f"⚠️ DB size {db_size / 1024 / 1024:.1f}MB exceeds cap — trimming oldest rows...")
                with sqlite3.connect(self.database_path) as conn:
                    cursor = conn.cursor()
                    # Delete oldest 20% of rows in each table to avoid repeatedly hitting the cap
                    trimmed = 0
                    for table, pk in (('commodity_prices_data', 'id'), ('system_powerplay', 'system_name'),
                                      ('system_info', 'system_name')):
                        cursor.execute(f'''
                            DELETE FROM {table}
                            WHERE {pk} IN (
                                SELECT {pk} FROM {table}
                                ORDER BY updated_at ASC
                                LIMIT (SELECT COUNT(*) / 5 FROM {table})
                            )
                        ''')
                        trimmed += cursor.rowcount
                    conn.commit()
                log.warning(f"⚠️ Size trim complete: removed {trimmed:,} oldest rows")
                deleted_data += trimmed

            return deleted_data

        except Exception as e:
            log.error(f"Error cleaning up old data: {e}")
            return 0
        
    def _listen_loop(self):
        """Main listening loop (runs in background thread)"""
        context = zmq.Context()
        
        while self.running:
            try:
                # Create socket and connect
                log.info(f"Connecting to EDDN: {self.EDDN_RELAY}")
                subscriber = context.socket(zmq.SUB)
                subscriber.connect(self.EDDN_RELAY)
                subscriber.subscribe(b'')  # Subscribe to all messages
                subscriber.setsockopt(zmq.RCVTIMEO, 60000)  # 60 second timeout
                
                log.info("Connected to EDDN stream")
                
                # Listen for messages
                last_recv = time.monotonic()
                while self.running:
                    try:
                        # Receive compressed message
                        raw_message = subscriber.recv()
                        last_recv = time.monotonic()
                        
                        # Decompress
                        message_json = zlib.decompress(raw_message).decode('utf-8')
                        message = json.loads(message_json)
                        
                        # Process message
                        self._process_message(message)
                        
                        # Update stats
                        self.messages_received += 1
                        self.last_message_time = datetime.now()
                        
                        if self.messages_received == 1:
                            log.info("📡 EDDN: First message received")
                        
                    except zmq.Again:
                        # Timeout - check if we should continue
                        log.debug("EDDN: Receive timeout (no messages)")
                        # A dead link gives no error, only silence; the feed normally sends ~20 msgs/s
                        if time.monotonic() - last_recv >= self.SILENT_RECONNECT_SECS:
                            log.info(f"EDDN: No messages for {self.SILENT_RECONNECT_SECS}s, reconnecting")
                            break
                        continue
                        
                    except Exception as e:
                        log.error(f"EDDN: Error processing message: {e}")
                        continue
                
                subscriber.close(linger=0)
                
            except Exception as e:
                log.error(f"EDDN: Connection error: {e}")
                if self.running:
                    log.info(f"EDDN: Reconnecting in {self.RECONNECT_DELAY} seconds...")
                    time.sleep(self.RECONNECT_DELAY)
        
        context.term()
        log.info("EDDN listener loop exited")
        
    def _process_message(self, message: dict):
        """
        Process incoming EDDN message and update database
        
        Args:
            message: Decoded EDDN message
        """
        try:
            schema_ref = message.get('$schemaRef', '')

            # Legacy (pre-Odyssey) galaxy is a separate universe; skip all of its data
            game_version = str(message.get('header', {}).get('gameversion') or '')
            if 'legacy' in game_version.lower() or game_version.startswith(('2.', '3.')):
                return

            # Commodity market data — update prices
            if 'commodity' in schema_ref.lower():
                self._process_commodity_message(message)
            # Journal Docked/Location events — cache station metadata (stationType etc.)
            elif schema_ref.rstrip('#/').endswith('/fsssignaldiscovered/1'):
                signals = message.get('message', {}).get('signals', [])
                carrier_names.store_names(self.database_path, map(carrier_names.from_signal, signals))
            elif 'journal' in schema_ref.lower():
                self._process_journal_message(message)
                
        except Exception as e:
            log.error(f"EDDN: Error processing message: {e}")
            
    def _process_commodity_message(self, message: dict):
        """Handle EDDN commodity/v3 messages — update price data."""
        try:
            msg_data = message.get('message', {})
            header = message.get('header', {})
            
            system_name = msg_data.get('systemName')
            station_name = msg_data.get('stationName')
            timestamp = msg_data.get('timestamp') or header.get('gatewayTimestamp')
            commodities = msg_data.get('commodities', [])
            
            if not system_name or not station_name or not commodities:
                return
            
            market_id = msg_data.get('marketId', 0)
            # Commodity schema does NOT include stationType — always falls back to 'Unknown'.
            # The actual type is sourced from station_metadata (populated by Docked events).
            station_type = msg_data.get('stationType') or 'Unknown'
            
            self._update_commodity_prices(
                system_name=system_name,
                station_name=station_name,
                station_type=station_type,
                market_id=market_id,
                commodities=commodities,
                timestamp=timestamp
            )
        except Exception as e:
            log.error(f"EDDN: Error processing commodity message: {e}")

    def _process_journal_message(self, message: dict):
        """Handle EDDN journal messages — station metadata and powerplay data."""
        try:
            msg_data = message.get('message', {})
            event = msg_data.get('event', '')

            if event not in ('Docked', 'Location', 'FSDJump', 'CarrierJump'):
                return

            timestamp = msg_data.get('timestamp') or message.get('header', {}).get('gatewayTimestamp', '')

            self._store_system_coords(msg_data, timestamp)

            # Station metadata — Docked and Location only
            if event in ('Docked', 'Location'):
                market_id = msg_data.get('MarketID')
                station_type = msg_data.get('StationType')
                if market_id and station_type:
                    station_name = msg_data.get('StationName', '')
                    system_name = msg_data.get('StarSystem', '')
                    distance_to_arrival = msg_data.get('DistFromStarLS') or msg_data.get('DistanceFromArrivalLS')
                    max_pad = (self._pad_from_landing_pads(msg_data.get('LandingPads'))
                               or self._infer_max_pad(station_type))
                    try:
                        with sqlite3.connect(self.database_path) as conn:
                            conn.execute('''
                                INSERT OR REPLACE INTO station_metadata
                                (market_id, station_name, system_name, station_type,
                                 max_landing_pad_size, distance_to_arrival, updated_at)
                                VALUES (?, ?, ?, ?, ?, ?, ?)
                            ''', (market_id, station_name, system_name, station_type,
                                  max_pad, distance_to_arrival, timestamp))
                            conn.commit()
                    except Exception as e:
                        log.debug(f"EDDN: station_metadata write error: {e}")

            # Powerplay data — FSDJump and Location carry system-level PP fields
            if event in ('FSDJump', 'Location'):
                self._process_powerplay_from_event(msg_data, timestamp)

            if event in ('FSDJump', 'Location', 'CarrierJump'):
                self._process_system_info_from_event(message, msg_data)

        except Exception as e:
            log.error(f"EDDN: Error processing journal message: {e}")

    def _store_system_coords(self, msg_data: dict, timestamp: str):
        """Save the system's position so price reports from systems missing in the galaxy database get a distance."""
        system_name = msg_data.get('StarSystem')
        star_pos = msg_data.get('StarPos')
        if not system_name or not isinstance(star_pos, (list, tuple)) or len(star_pos) != 3:
            return
        try:
            x, y, z = (float(v) for v in star_pos)
        except (TypeError, ValueError):
            return
        # Explorer jumps would grow the table by ~100k systems a day; only keep systems that can have a market
        at_station = msg_data.get('event') in ('Docked', 'CarrierJump') or msg_data.get('Docked') is True
        try:
            with sqlite3.connect(self.database_path) as conn:
                if not at_station and conn.execute(
                        'SELECT 1 FROM commodity_prices_data WHERE system_name = ? LIMIT 1',
                        (system_name,)).fetchone() is None:
                    return
                conn.execute('INSERT OR REPLACE INTO system_coords (name, x, y, z, updated_at) VALUES (?, ?, ?, ?, ?)',
                             (system_name, x, y, z, timestamp))
                conn.commit()
        except Exception as e:
            log.debug(f"EDDN: system_coords write error: {e}")

    def _process_powerplay_from_event(self, msg_data: dict, timestamp: str):
        """Upsert powerplay data for a system from a FSDJump or Location event."""
        system_name = msg_data.get('StarSystem')
        if not system_name:
            return

        controlling_power = msg_data.get('ControllingPower')  # PP2.0 explicit field
        power_state = msg_data.get('PowerplayState')
        powers = msg_data.get('Powers')  # list of all powers present

        # Only store if there is powerplay data at all
        if not power_state and not controlling_power and not powers:
            return

        powers_json = json.dumps(powers) if powers else None

        try:
            with sqlite3.connect(self.database_path) as conn:
                system_info_cache.upsert_powerplay(
                    conn, [(system_name, controlling_power, power_state, powers_json, timestamp)])
                conn.commit()
        except Exception as e:
            log.debug(f"EDDN: system_powerplay write error: {e}")

    def _process_system_info_from_event(self, message: dict, msg_data: dict):
        """Store system status from a jump/location event, keeping whichever report is newest."""
        info = system_info_cache.info_from_journal_event(msg_data)
        if not info:
            return
        try:
            with sqlite3.connect(self.database_path) as conn:
                system_info_cache.upsert(conn, info)
                conn.commit()
        except Exception as e:
            log.debug(f"EDDN: system_info write error: {e}")

    @staticmethod
    def _pad_from_landing_pads(pads) -> int:
        """Largest pad from a Docked event's LandingPads counts; 0 when the report has none."""
        if not isinstance(pads, dict):
            return 0
        for size, key in ((3, 'Large'), (2, 'Medium'), (1, 'Small')):
            try:
                if int(pads.get(key) or 0) > 0:
                    return size
            except (TypeError, ValueError):
                continue
        return 0

    @staticmethod
    def _infer_max_pad(station_type: str) -> int:
        """Infer max landing pad size from station type string."""
        large_pad_types = {
            'Coriolis', 'Orbis', 'Ocellus', 'Bernal', 'Dodec', 'DodecahedronBay',
            'AsteroidBase', 'MegaShip', 'FleetCarrier', 'DrakeClass',
            'StrongholdCarrier', 'CraterPort',
            'OrbitalStation', 'SpaceConstructionDepot',
        }
        medium_pad_types = {'Outpost', 'CraterOutpost', 'PlanetaryConstructionDepot'}
        if station_type in large_pad_types:
            return 3
        if station_type in medium_pad_types or 'Outpost' in station_type:
            return 2
        if 'Carrier' in station_type or 'Orbis' in station_type or 'Coriolis' in station_type:
            return 3
        if 'Surface' in station_type or 'Planetary' in station_type:
            return 2
        return 3  # Default to large for unknown orbital types
            
    def _update_commodity_prices(self, system_name: str, station_name: str, 
                                 station_type: str, market_id: int,
                                 commodities: list, timestamp: str):
        """
        Update commodity prices in database
        
        Args:
            system_name: System name
            station_name: Station name
            station_type: Station type (e.g., "Coriolis")
            market_id: Market ID
            commodities: List of commodity data
            timestamp: ISO timestamp of data
        """
        try:
            with sqlite3.connect(self.database_path) as conn:
                cursor = conn.cursor()
                
                # Get system coordinates (if we have them cached)
                cursor.execute('''
                    SELECT x, y, z FROM system_coords WHERE name = ?
                ''', (system_name,))
                coords_row = cursor.fetchone()
                
                system_x = coords_row[0] if coords_row else None
                system_y = coords_row[1] if coords_row else None
                system_z = coords_row[2] if coords_row else None
                
                # Update each commodity — only tracked ones
                for commodity in commodities:
                    commodity_name = commodity.get('name')
                    if not commodity_name:
                        continue
                    # Discard irrelevant commodities to keep the DB small
                    if commodity_name.lower() not in self.TRACKED_COMMODITIES:
                        continue
                    sell_price = commodity.get('sellPrice', 0)
                    buy_price = commodity.get('buyPrice', 0)
                    demand = commodity.get('demand', 0)
                    stock = commodity.get('stock', 0)
                    
                    cursor.execute(self.PRICE_UPSERT_SQL, (system_name, system_x, system_y, system_z, station_name, station_type,
                          commodity_name, sell_price, buy_price, demand, stock, None,
                          market_id, timestamp, 'EDDN'))
                
                conn.commit()
                
        except Exception as e:
            log.error(f"EDDN: Database update error: {e}")
    
    def get_stats(self) -> dict:
        """Get listener statistics"""
        return {
            'running': self.running,
            'messages_received': self.messages_received,
            'last_message_time': self.last_message_time
        }
    
    def get_database_stats(self) -> dict:
        """Get database population statistics"""
        try:
            with sqlite3.connect(self.database_path) as conn:
                cursor = conn.cursor()
                
                # Count total commodity records
                cursor.execute('SELECT COUNT(*) FROM commodity_prices_data')
                total_records = cursor.fetchone()[0]
                
                # Count unique systems
                cursor.execute('SELECT COUNT(DISTINCT system_name) FROM commodity_prices_data')
                unique_systems = cursor.fetchone()[0]
                
                # Count unique stations
                cursor.execute('SELECT COUNT(DISTINCT station_name) FROM commodity_prices_data')
                unique_stations = cursor.fetchone()[0]
                
                # Get most recent update
                cursor.execute('SELECT MAX(updated_at) FROM commodity_prices_data')
                last_update = cursor.fetchone()[0]
                
                return {
                    'total_records': total_records,
                    'unique_systems': unique_systems,
                    'unique_stations': unique_stations,
                    'last_update': last_update
                }
        except Exception as e:
            log.error(f"Error getting database stats: {e}")
            return {
                'total_records': 0,
                'unique_systems': 0,
                'unique_stations': 0,
                'last_update': None
            }


# Example usage
if __name__ == "__main__":
    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(message)s'
    )
    
    # Start listener
    listener = EDDNListener("app/data/marketplace_cache.db")
    listener.start()
    
    try:
        # Run for a while
        print("EDDN listener running. Press Ctrl+C to stop...")
        while True:
            time.sleep(10)
            stats = listener.get_stats()
            print(f"Stats: {stats['messages_received']} messages, "
                  f"Last: {stats['last_message_time']}")
    except KeyboardInterrupt:
        print("\nStopping...")
        listener.stop()
