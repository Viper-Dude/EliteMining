"""
Elite Dangerous Journal Parser for EliteMining
Extracts hotspot and visited system data from journal files
"""

import os
import json
import glob
import logging
import sqlite3
import time
import tempfile
from typing import List, Dict, Any, Optional, Generator, Tuple
from datetime import datetime, timezone, timedelta
import re

from user_database import UserDatabase

log = logging.getLogger("EliteMining.JournalParser")


class JournalParser:
    """Parses Elite Dangerous journal files to extract mining-relevant data"""
    
    # Canonical material name mapping - normalizes all variants to standard forms
    # Includes: English, German, French, Spanish, Russian
    MATERIAL_NAME_MAP = {
        # Tritium variants (same in most languages)
        'tritium': 'Tritium',
        'Tritium': 'Tritium',
        
    # Low Temperature Diamonds variants
    'low temperature diamonds': 'Low Temperature Diamonds',
    'Low Temperature Diamonds': 'Low Temperature Diamonds',
    'low temp diamonds': 'Low Temperature Diamonds',
    'Low Temp Diamonds': 'Low Temperature Diamonds',
    'low temp. diamonds': 'Low Temperature Diamonds',
    'Low Temp. Diamonds': 'Low Temperature Diamonds',
    'LowTemperatureDiamond': 'Low Temperature Diamonds',
    'lowtemperaturediamond': 'Low Temperature Diamonds',
    'tieftemperaturdiamanten': 'Low Temperature Diamonds',  # German
    'Tieftemperaturdiamanten': 'Low Temperature Diamonds',  # German
    'diamants basse température': 'Low Temperature Diamonds',  # French
    'Diamants Basse Température': 'Low Temperature Diamonds',  # French
    'diamantes de baja temperatura': 'Low Temperature Diamonds',  # Spanish
    'Diamantes De Baja Temperatura': 'Low Temperature Diamonds',  # Spanish
    'алмазы низкой температуры': 'Low Temperature Diamonds',  # Russian
    'Алмазы Низкой Температуры': 'Low Temperature Diamonds',  # Russian
        
        # Void Opals variants
        'void opals': 'Void Opals',
        'Void Opals': 'Void Opals',
        'void opal': 'Void Opals',
        'Void opal': 'Void Opals',
        'Void Opal': 'Void Opals',
        'opal': 'Void Opals',
        'Opal': 'Void Opals',
        'leeren-opale': 'Void Opals',  # German
        'Leeren-Opale': 'Void Opals',  # German
        'opales du vide': 'Void Opals',  # French
        'Opales Du Vide': 'Void Opals',  # French
        'ópalos del vacío': 'Void Opals',  # Spanish
        'Ópalos Del Vacío': 'Void Opals',  # Spanish
        'опалы пустоты': 'Void Opals',  # Russian
        'Опалы Пустоты': 'Void Opals',  # Russian
        
        # Alexandrite
        'alexandrite': 'Alexandrite',
        'Alexandrite': 'Alexandrite',
        'alexandrit': 'Alexandrite',  # German
        'Alexandrit': 'Alexandrite',  # German
        'alexandrita': 'Alexandrite',  # Spanish
        'Alexandrita': 'Alexandrite',  # Spanish
        'александрит': 'Alexandrite',  # Russian
        'Александрит': 'Alexandrite',  # Russian
        
        # Benitoite
        'benitoite': 'Benitoite',
        'Benitoite': 'Benitoite',
        'benitoïte': 'Benitoite',  # French
        'Benitoïte': 'Benitoite',  # French
        'benitoita': 'Benitoite',  # Spanish
        'Benitoita': 'Benitoite',  # Spanish
        'бенитоит': 'Benitoite',  # Russian
        'Бенитоит': 'Benitoite',  # Russian
        
        # Bromellite
        'bromellite': 'Bromellite',
        'Bromellite': 'Bromellite',
        'bromellit': 'Bromellite',  # German
        'Bromellit': 'Bromellite',  # German
        'bromellita': 'Bromellite',  # Spanish
        'Bromellita': 'Bromellite',  # Spanish
        'бромеллит': 'Bromellite',  # Russian
        'Бромеллит': 'Bromellite',  # Russian
        
        # Grandidierite
        'grandidierite': 'Grandidierite',
        'Grandidierite': 'Grandidierite',
        'grandidierit': 'Grandidierite',  # German
        'Grandidierit': 'Grandidierite',  # German
        'grandidiérite': 'Grandidierite',  # French
        'Grandidiérite': 'Grandidierite',  # French
        'grandidierita': 'Grandidierite',  # Spanish
        'Grandidierita': 'Grandidierite',  # Spanish
        'грандидиерит': 'Grandidierite',  # Russian
        'Грандидиерит': 'Grandidierite',  # Russian
        
        # Monazite
        'monazite': 'Monazite',
        'Monazite': 'Monazite',
        'monazit': 'Monazite',  # German
        'Monazit': 'Monazite',  # German
        'monazita': 'Monazite',  # Spanish
        'Monazita': 'Monazite',  # Spanish
        'монацит': 'Monazite',  # Russian
        'Монацит': 'Monazite',  # Russian
        
        # Musgravite
        'musgravite': 'Musgravite',
        'Musgravite': 'Musgravite',
        'musgrafit': 'Musgravite',  # German
        'Musgrafit': 'Musgravite',  # German
        'musgravita': 'Musgravite',  # Spanish
        'Musgravita': 'Musgravite',  # Spanish
        'мусгравит': 'Musgravite',  # Russian
        'Мусгравит': 'Musgravite',  # Russian
        
        # Painite
        'painite': 'Painite',
        'Painite': 'Painite',
        'painit': 'Painite',  # German
        'Painit': 'Painite',  # German
        'païnite': 'Painite',  # French
        'Païnite': 'Painite',  # French
        'painita': 'Painite',  # Spanish
        'Painita': 'Painite',  # Spanish
        'пейнит': 'Painite',  # Russian
        'Пейнит': 'Painite',  # Russian
        
        # Platinum
        'platinum': 'Platinum',
        'Platinum': 'Platinum',
        'platin': 'Platinum',  # German
        'Platin': 'Platinum',  # German
        'platine': 'Platinum',  # French
        'Platine': 'Platinum',  # French
        'platino': 'Platinum',  # Spanish
        'Platino': 'Platinum',  # Spanish
        'платина': 'Platinum',  # Russian
        'Платина': 'Platinum',  # Russian
        
        # Rhodplumsite
        'rhodplumsite': 'Rhodplumsite',
        'Rhodplumsite': 'Rhodplumsite',
        'rhodplumsit': 'Rhodplumsite',  # German
        'Rhodplumsit': 'Rhodplumsite',  # German
        'rhodplumsita': 'Rhodplumsite',  # Spanish
        'Rhodplumsita': 'Rhodplumsite',  # Spanish
        'родплюмсит': 'Rhodplumsite',  # Russian
        'Родплюмсит': 'Rhodplumsite',  # Russian
        
        # Serendibite
        'serendibite': 'Serendibite',
        'Serendibite': 'Serendibite',
        'serendibit': 'Serendibite',  # German
        'Serendibit': 'Serendibite',  # German
        'sérendibite': 'Serendibite',  # French
        'Sérendibite': 'Serendibite',  # French
        'serendibita': 'Serendibite',  # Spanish
        'Serendibita': 'Serendibite',  # Spanish
        'серендибит': 'Serendibite',  # Russian
        'Серендибит': 'Serendibite',  # Russian
        
        # Palladium (same in most languages)
        'palladium': 'Palladium',
        'Palladium': 'Palladium',
        'паладий': 'Palladium',  # Russian
        'Паладий': 'Palladium',  # Russian
        
        # Gold
        'gold': 'Gold',
        'Gold': 'Gold',
        'or': 'Gold',  # French
        'Or': 'Gold',  # French
        'oro': 'Gold',  # Spanish
        'Oro': 'Gold',  # Spanish
        'золото': 'Gold',  # Russian
        'Золото': 'Gold',  # Russian
        
        # Osmium (same in most languages)
        'osmium': 'Osmium',
        'Osmium': 'Osmium',
        'осмий': 'Osmium',  # Russian
        'Осмий': 'Osmium',  # Russian

        # Icy ring minerals (internal journal names)
        'liquidoxygen': 'Liquid Oxygen',
        'methanolmonohydratecrystals': 'Methanol Monohydrate Crystals',
        'hydrogenperoxide': 'Hydrogen Peroxide',
        'methaneclathrate': 'Methane Clathrate',
        'lithiumhydroxide': 'Lithium Hydroxide',
    }
    
    def __init__(self, journal_dir: str, user_db: Optional[UserDatabase] = None, on_hotspot_added: Optional[callable] = None, on_game_start: Optional[callable] = None, on_reserve_updated: Optional[callable] = None, eddn_cache_path: Optional[str] = None):
        """Initialize the journal parser

        Args:
            journal_dir: Path to Elite Dangerous journal directory
            user_db: UserDatabase instance. If None, creates a new one.
            on_hotspot_added: Optional callback function called when a hotspot is added to database
            on_game_start: Optional callback function called when LoadGame event is detected
            on_reserve_updated: Optional callback function called when reserve levels are updated
            eddn_cache_path: Path to marketplace_cache.db. When set, FSDJump/Location events
                             also write PowerPlay data to system_powerplay for use by searches.
        """
        self.journal_dir = journal_dir
        self.user_db = user_db or UserDatabase()
        self.on_hotspot_added = on_hotspot_added
        self.on_game_start_callback = on_game_start
        self.on_reserve_updated = on_reserve_updated
        self.eddn_cache_path: Optional[str] = eddn_cache_path
        
        # Regex pattern to identify ring bodies from their names
        self.ring_pattern = re.compile(r'.* [A-Z]+ Ring$', re.IGNORECASE)
        
        # Dictionary to store ring information from Scan events
        # Key: (SystemAddress, RingName), Value: {'ring_class': str, 'ls_distance': float}
        self.ring_info = {}

        # Landable non-ring bodies from Scan, for surface mining signals that arrive later
        # Key: (SystemAddress, BodyID)
        self.surface_scan_info = {}
        # Bodies whose signals were saved this session, so a later Scan can fill their details
        self._surface_saved = set()

        # Cache for system reserve levels from Spansh (per system entry)
        # Key: ring_name, Value: reserve_level string
        self.system_reserve_levels = {}
        
        # Flag to track if we're in live monitoring mode (vs historical parsing)
        # Only fetch from Spansh API during live monitoring
        self.is_live_monitoring = False

        # Fleet Carrier data - populated from CarrierStats, CarrierLocation,
        # CarrierFinance, CarrierJumpRequest, CarrierDepositFuel, CarrierBankTransfer
        self.carrier_data = {
            'carrier_id': None,
            'name': None,
            'callsign': None,
            'system': None,
            'body_id': None,
            'fuel_level': None,
            'fuel_updated_at': None,
            'fuel_capacity': 1000,
            'jump_range_curr': None,
            'jump_range_max': None,
            'docking_access': None,
            'allow_notorious': None,
            'pending_decommission': False,
            'space_total': None,
            'space_crew': None,
            'space_cargo': None,
            'space_free': None,
            'balance': None,
            'reserve_balance': None,
            'balance_updated_at': None,
            'available_balance': None,
            'reserve_percent': None,
            'tax_rearm': None,
            'tax_refuel': None,
            'tax_repair': None,
            'crew': [],          # list of {CrewRole, Activated, Enabled, CrewName}
            'jump_destination': None,
            'jump_departure_time': None,
            'last_jump_arrival_time': None,
            'jump_body': None,
            'jump_history': [],  # list of {timestamp, system} most recent first, max 10
            'last_updated': None,
            'market_items': [],  # every commodity the own carrier's Market.json lists
            'market_updated': None,
            'commodity_names': {},
            # commodity key -> {'sale'|'purchase': amount, 'price': price, 'timestamp': ts} or {'cancelled': True, 'timestamp': ts}
            'trade_orders': {},
            'deliveries': {},  # local date -> {commodity key: tons moved or sold to the carrier}
            'deliveries_last_ts': None,
            'deliveries_backfilled': False,
            'docked_at_carrier': False,
        }
        self.on_carrier_updated = None  # set externally to receive update notifications
        self.on_carrier_progress = None
        self.carrier_catchup_complete = False
        # Retain the journal evidence through catch-up, including a request the parser cleared.
        self.carrier_confirmation = None
        self.carrier_completed_request = None
        from path_utils import get_app_data_dir
        self._carrier_save_path = os.path.join(get_app_data_dir(), 'last_carrier_data.json')
        self._load_carrier_data()
    
    @staticmethod
    def normalize_reserve_level(reserve_level: str) -> str:
        """Normalize reserve level from journal format to display format
        
        Args:
            reserve_level: Raw reserve level from journal (e.g., "PristineResources")
            
        Returns:
            Normalized reserve level (e.g., "Pristine")
        """
        if not reserve_level:
            return None
        
        # Map journal values to display values
        reserve_map = {
            'PristineResources': 'Pristine',
            'MajorResources': 'Major',
            'CommonResources': 'Common',
            'LowResources': 'Low',
            'DepletedResources': 'Depleted',
            # Also handle already-normalized values
            'Pristine': 'Pristine',
            'Major': 'Major',
            'Common': 'Common',
            'Low': 'Low',
            'Depleted': 'Depleted'
        }
        
        return reserve_map.get(reserve_level, reserve_level)
    
    @classmethod
    def normalize_material_name(cls, material_name: str) -> str:
        """Normalize material name to canonical form
        
        Args:
            material_name: Raw material name from journal
            
        Returns:
            Normalized material name
        """
        # Try exact match first (case-insensitive)
        normalized = cls.MATERIAL_NAME_MAP.get(material_name)
        if normalized:
            return normalized
        
        # Try lowercase match
        normalized = cls.MATERIAL_NAME_MAP.get(material_name.lower())
        if normalized:
            return normalized
        
        # If not in map, return with first letter capitalized (best effort)
        return material_name.strip().capitalize()
        
    def find_journal_files(self) -> List[str]:
        """Find all journal files in the configured directory
        
        Returns:
            List of journal file paths sorted by modification time (oldest first)
        """
        if not os.path.exists(self.journal_dir):
            log.warning("Journal directory does not exist")
            return []
            
        pattern = os.path.join(self.journal_dir, "Journal.*.log")
        files = glob.glob(pattern)
        
        # Sort by modification time (oldest first) for chronological processing
        files.sort(key=os.path.getmtime)
        
        log.debug(f"Found {len(files)} journal files")
        return files
    
    def parse_journal_file(self, file_path: str) -> Generator[Dict[str, Any], None, None]:
        """Parse a single journal file and yield events
        
        Args:
            file_path: Path to journal file
            
        Yields:
            Dictionary containing parsed journal event
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                for line_num, line in enumerate(f, 1):
                    line = line.strip()
                    if not line:
                        continue
                    
                    try:
                        event = json.loads(line)
                        yield event
                    except json.JSONDecodeError as e:
                        log.warning(f"Invalid JSON in {os.path.basename(file_path)}:{line_num}: {e}")
                        continue
                        
        except Exception as e:
            log.error(f"Error reading journal file {os.path.basename(file_path)}: {e}")
    
    def is_ring_body(self, body_name: str) -> bool:
        """Check if a body name represents a ring
        
        Args:
            body_name: Name of the celestial body
            
        Returns:
            True if the body is a ring
        """
        return bool(self.ring_pattern.match(body_name))
    
    def normalize_multistar_system_name(self, extracted_system: str, body_name: str) -> Tuple[str, str]:
        """Normalize multi-star system names for consistent database storage
        
        Multi-star systems like "HIP 39383 BC" should be stored as:
        - system_name: "HIP 39383" (base system, matches visited_systems)
        - body_name: "BC 3 A Ring" (star designation moved to body name)
        
        This ensures coordinates can be found from visited_systems table.
        
        Args:
            extracted_system: System name extracted from ring body name (e.g., "HIP 39383 BC")
            body_name: Original full body name (e.g., "HIP 39383 BC 3 A Ring")
            
        Returns:
            Tuple of (normalized_system_name, normalized_body_name)
        """
        import sqlite3
        
        if not extracted_system:
            return extracted_system, body_name
        
        # Check if this exact system exists in visited_systems with coordinates
        try:
            with sqlite3.connect(self.user_db.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT system_name FROM visited_systems 
                    WHERE system_name = ? AND x_coord IS NOT NULL
                    LIMIT 1
                ''', (extracted_system,))
                if cursor.fetchone():
                    # Exact match found - system name is correct
                    # Normalize body name by removing system prefix
                    normalized_body = body_name
                    if body_name.lower().startswith(extracted_system.lower()):
                        normalized_body = body_name[len(extracted_system):].strip()
                    return extracted_system, normalized_body
                
                # Try to find a base system by stripping star designations
                # Pattern: system name may end with " A", " B", " AB", " BC", " ABC", etc.
                star_designation_pattern = re.compile(r'^(.+?)\s+([A-Z]{1,3})$')
                match = star_designation_pattern.match(extracted_system)
                
                if match:
                    base_system = match.group(1)
                    star_designation = match.group(2)
                    
                    # Check if base system exists in visited_systems
                    cursor.execute('''
                        SELECT system_name FROM visited_systems 
                        WHERE system_name = ? AND x_coord IS NOT NULL
                        LIMIT 1
                    ''', (base_system,))
                    if cursor.fetchone():
                        # Base system found! Use it and move star designation to body name
                        # e.g., "HIP 39383 BC 3 A Ring" -> system="HIP 39383", body="BC 3 A Ring"
                        normalized_body = body_name
                        if body_name.lower().startswith(base_system.lower()):
                            normalized_body = body_name[len(base_system):].strip()
                        log.info(f"Normalized multi-star system: '{extracted_system}' -> '{base_system}', body: '{normalized_body}'")
                        return base_system, normalized_body
                    
                    # Also check galaxy_systems.db for base system
                    # This handles cases where we haven't visited the system yet
                    try:
                        from pathlib import Path
                        from app_utils import get_app_data_dir
                        galaxy_db_path = Path(get_app_data_dir()) / "data" / "galaxy_systems.db"
                        if galaxy_db_path.exists():
                            with sqlite3.connect(str(galaxy_db_path)) as galaxy_conn:
                                galaxy_cursor = galaxy_conn.cursor()
                                galaxy_cursor.execute('SELECT name FROM systems WHERE name = ? LIMIT 1', (base_system,))
                                if galaxy_cursor.fetchone():
                                    # Base system found in galaxy database
                                    normalized_body = body_name
                                    if body_name.lower().startswith(base_system.lower()):
                                        normalized_body = body_name[len(base_system):].strip()
                                    log.info(f"Normalized multi-star system (galaxy DB): '{extracted_system}' -> '{base_system}', body: '{normalized_body}'")
                                    return base_system, normalized_body
                    except Exception as e:
                        log.debug(f"Galaxy DB lookup failed: {e}")
                        
        except Exception as e:
            log.warning(f"Error normalizing multi-star system name: {e}")
        
        # No normalization needed or possible - return original
        normalized_body = body_name
        if extracted_system and body_name.lower().startswith(extracted_system.lower()):
            normalized_body = body_name[len(extracted_system):].strip()
        return extracted_system, normalized_body
    
    def extract_system_and_body_from_ring_name(self, body_name: str) -> Tuple[Optional[str], str]:
        """Extract system name and ring designation from ring body name
        
        Args:
            body_name: Full ring body name (e.g., "Coalsack Sector RI-T c3-22 6 A Ring")
            
        Returns:
            Tuple of (system_name, ring_designation) or (None, body_name) if not parseable
        """
        # Pattern to match ring names: "System Name Body Ring"
        # Examples:
        # "Coalsack Sector RI-T c3-22 6 A Ring" -> ("Coalsack Sector RI-T c3-22", "6 A Ring")
        # "HIP 12345 A Ring" -> ("HIP 12345", "A Ring")
        
        if not self.is_ring_body(body_name):
            return None, body_name
            
        # Try to extract system name by removing the ring part
        # Ring patterns typically end with: "Number Letter Ring" or "Letter Ring"
        ring_match = re.search(r'\s+([0-9]*\s*[A-Z]+\s+Ring)$', body_name, re.IGNORECASE)
        if ring_match:
            ring_part = ring_match.group(1)
            system_name = body_name[:ring_match.start()].strip()
            return system_name, ring_part
            
        # Fallback: assume everything before the last part is the system name
        parts = body_name.split()
        if len(parts) >= 2 and parts[-1].lower() == 'ring':
            system_name = ' '.join(parts[:-2])  # Everything except "X Ring"
            ring_part = ' '.join(parts[-2:])    # "X Ring"
            return system_name, ring_part
            
        return None, body_name

    # ------------------------------------------------------------------
    # Fleet Carrier event processors
    # ------------------------------------------------------------------

    _CARRIER_EVENT_HANDLERS = {
        'CarrierStats': 'process_carrier_stats',
        'CarrierLocation': 'process_carrier_location',
        'CarrierFinance': 'process_carrier_finance',
        'CarrierJumpRequest': 'process_carrier_jump_request',
        'CarrierJumpCancelled': 'process_carrier_jump_cancelled',
        'CarrierDepositFuel': 'process_carrier_deposit_fuel',
        'CarrierBankTransfer': 'process_carrier_bank_transfer',
        'Docked': 'process_carrier_docked',
        'Location': 'process_carrier_docked_via_location',
        'CarrierJump': 'process_carrier_jump_completed',
    }

    _CARRIER_CARGO_EVENTS = ('Docked', 'Location', 'Undocked', 'LoadGame',
                             'CargoTransfer', 'MarketSell', 'CarrierTradeOrder')
    _CARRIER_CARGO_MARKERS = tuple(f'"event":"{kind}"' for kind in _CARRIER_CARGO_EVENTS)

    def process_carrier_event(self, event: Dict[str, Any]) -> None:
        kind = event.get('event')
        # Squadron carrier events share these event names but must not overwrite the player's own carrier
        if event.get('CarrierType', 'FleetCarrier') != 'FleetCarrier':
            return
        if kind in self._CARRIER_CARGO_EVENTS and self._apply_carrier_cargo_event(self.carrier_data, event):
            if kind == 'CarrierTradeOrder' and not getattr(self, '_suppress_carrier_notifications', False):
                order = self.carrier_data['trade_orders'].get(self._commodity_key(event.get('Commodity')))
                log.info(f"[FC] Carrier trade order {event.get('Commodity')}: {order}")
            self._notify_carrier_updated()
        handler = self._CARRIER_EVENT_HANDLERS.get(kind)
        if handler:
            if (kind in ('CarrierLocation', 'CarrierJumpRequest', 'CarrierJumpCancelled')
                    and self.carrier_data.get('carrier_id') is not None
                    and event.get('MarketID', event.get('CarrierID')) is not None
                    and not self._is_own_carrier(event)):
                return
            getattr(self, handler)(event)

    def _is_own_carrier(self, event: Dict[str, Any]) -> bool:
        cd = self.carrier_data
        event_id = event.get('MarketID', event.get('CarrierID'))
        if cd.get('carrier_id') is not None and event_id is not None:
            return cd['carrier_id'] == event_id
        callsign = cd.get('callsign')
        return bool(callsign and event.get('StationName') == callsign)

    def _update_carrier_finance(self, finance: Dict[str, Any]) -> None:
        for field, key in (
            ('balance', 'CarrierBalance'), ('reserve_balance', 'ReserveBalance'),
            ('available_balance', 'AvailableBalance'), ('reserve_percent', 'ReservePercent'),
            ('tax_rearm', 'TaxRate_rearm'), ('tax_refuel', 'TaxRate_refuel'),
            ('tax_repair', 'TaxRate_repair'),
        ):
            if key in finance:
                self.carrier_data[field] = finance[key]

    def _notify_carrier_updated(self):
        """Fire the carrier update callback if set, and persist data to disk."""
        if getattr(self, '_suppress_carrier_notifications', False):
            return
        self._save_carrier_data()
        if self.on_carrier_updated:
            try:
                self.on_carrier_updated(self.carrier_data)
            except Exception as e:
                log.warning(f"on_carrier_updated callback error: {e}")
        self._notify_carrier_progress()

    def finish_carrier_catchup(self):
        self.carrier_catchup_complete = True
        self._notify_carrier_progress()

    def _notify_carrier_progress(self):
        if self.carrier_catchup_complete and self.on_carrier_progress:
            try:
                self.on_carrier_progress()
            except Exception:
                log.exception("Carrier route update failed")

    def _record_carrier_confirmation(self, event):
        timestamp = event.get('timestamp')
        if not timestamp:
            return True
        previous = self.carrier_confirmation
        if previous:
            if timestamp < previous['timestamp']:
                return False
            if timestamp == previous['timestamp'] and (
                    previous['event'] == 'CarrierJump' or event['event'] == previous['event']):
                return False
        self.carrier_confirmation = event.copy()
        return True

    def _save_carrier_data(self):
        """Persist carrier_data to disk so it survives app restarts."""
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                             dir=os.path.dirname(self._carrier_save_path),
                                             delete=False) as f:
                temp_path = f.name
                json.dump(self.carrier_data, f, indent=2)
            os.replace(temp_path, self._carrier_save_path)
        except Exception as e:
            log.warning(f"[FC] Could not save carrier data: {e}")
        finally:
            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)

    def _load_carrier_data(self):
        """Load previously saved carrier_data from disk."""
        try:
            if not os.path.exists(self._carrier_save_path):
                return
            with open(self._carrier_save_path, 'r', encoding='utf-8') as f:
                saved = json.load(f)
            # Pending jumps are kept: a restart resumes the journal past the request, and the tab hides expired ones
            for k, v in saved.items():
                if k in self.carrier_data:
                    self.carrier_data[k] = v
            self.carrier_data['jump_history'] = self._clean_jump_history(self.carrier_data['jump_history'])
            # Orders saved before they carried a time are rebuilt once from the journals
            if any('timestamp' not in order for order in self.carrier_data['trade_orders'].values()):
                self.carrier_data['deliveries_backfilled'] = False
            log.debug(f"[FC] Loaded saved carrier data for {self.carrier_data.get('name')}")
        except Exception as e:
            log.warning(f"[FC] Could not load saved carrier data: {e}")

    def process_carrier_stats(self, event: Dict[str, Any]) -> None:
        """Process CarrierStats event — full snapshot of carrier state."""
        try:
            cd = self.carrier_data
            cd['carrier_id']   = event.get('CarrierID', cd['carrier_id'])
            cd['name']         = event.get('Name', cd['name'])
            cd['callsign']     = event.get('Callsign', cd['callsign'])
            cd['fuel_level']   = event.get('FuelLevel', cd['fuel_level'])
            if 'FuelLevel' in event:
                cd['fuel_updated_at'] = event.get('timestamp')
            cd['jump_range_curr'] = event.get('JumpRangeCurr', cd['jump_range_curr'])
            cd['jump_range_max']  = event.get('JumpRangeMax',  cd['jump_range_max'])
            cd['docking_access']  = event.get('DockingAccess', cd['docking_access'])
            cd['allow_notorious'] = event.get('AllowNotorious', cd['allow_notorious'])
            cd['pending_decommission'] = event.get('PendingDecommission', cd['pending_decommission'])

            space = event.get('SpaceUsage', {})
            if space:
                cd['space_total'] = space.get('TotalCapacity', cd['space_total'])
                cd['space_crew']  = space.get('Crew',          cd['space_crew'])
                cd['space_cargo'] = space.get('Cargo',         cd['space_cargo'])
                cd['space_free']  = space.get('FreeSpace',     cd['space_free'])

            self._update_carrier_finance(event.get('Finance', {}))
            if 'CarrierBalance' in event.get('Finance', {}):
                cd['balance_updated_at'] = event.get('timestamp')

            crew = event.get('Crew', [])
            if crew:
                cd['crew'] = crew

            cd['last_updated'] = event.get('timestamp')
            log.debug(f"[FC] CarrierStats: {cd['name']} ({cd['callsign']}) fuel={cd['fuel_level']}")
            self._notify_carrier_updated()
        except Exception as e:
            log.warning(f"Error processing CarrierStats: {e}")

    def _record_carrier_location_change(self, new_system: str, timestamp: str, exact: bool) -> None:
        """Append a jump_history entry if the carrier's tracked system actually changed.

        Location updates (CarrierLocation/Docked/Location) self-heal cd['system'] even
        when the CarrierJump event itself was never logged (only fires when the
        commander is docked on the carrier at jump time). Deriving history from any
        change in system — not just CarrierJump — makes history self-healing too.
        """
        cd = self.carrier_data
        old_system = cd.get('system')
        if new_system and old_system and new_system != old_system:
            history = cd.get('jump_history') or []
            # A restart rescans journal lines already seen live, so older events must not be added again
            if history and timestamp and timestamp < (history[0].get('timestamp') or ''):
                return
            if not history or history[0].get('system') != new_system:
                entry = {'timestamp': timestamp, 'system': new_system, 'exact': exact}
                cd['jump_history'] = ([entry] + history)[:10]

    @staticmethod
    def _clean_jump_history(history):
        """Drop entries duplicated by earlier rescans, keeping the arrival of each stay."""
        seen, unique = set(), []
        for entry in history or []:
            key = (entry.get('timestamp'), entry.get('system'))
            if key not in seen:
                seen.add(key)
                unique.append(entry)
        cleaned = []
        for entry in sorted(unique, key=lambda e: e.get('timestamp') or ''):
            if not cleaned or cleaned[-1].get('system') != entry.get('system'):
                cleaned.append(entry)
        return cleaned[::-1]

    @staticmethod
    def _commodity_key(name) -> str:
        return (name or '').replace('$', '').replace('_name;', '').lower()

    def _apply_carrier_cargo_event(self, state: Dict[str, Any], event: Dict[str, Any]) -> bool:
        """Track docking at the own carrier, deliveries to it and its trade orders.

        Works on carrier_data or a scratch dict with the same keys. Returns True when shown data changed.
        """
        kind = event.get('event')
        if kind in ('Docked', 'Location'):
            state['docked_at_carrier'] = bool(event.get('Docked', kind == 'Docked')
                                              and event.get('StationType') == 'FleetCarrier'
                                              and self._is_own_carrier(event))
            return False
        if kind in ('Undocked', 'LoadGame'):
            state['docked_at_carrier'] = False
            return False
        if kind == 'CarrierTradeOrder':
            if not self._is_own_carrier(event):
                return False
            key = self._commodity_key(event.get('Commodity'))
            timestamp = event.get('timestamp') or ''
            # Cancellations are kept so a cancel newer than the last Market.json can clear that row
            if event.get('CancelTrade'):
                state['trade_orders'][key] = {'cancelled': True, 'timestamp': timestamp}
            elif 'PurchaseOrder' in event:
                state['trade_orders'][key] = {'purchase': event['PurchaseOrder'], 'price': event.get('Price'),
                                              'timestamp': timestamp}
            elif 'SaleOrder' in event:
                state['trade_orders'][key] = {'sale': event['SaleOrder'], 'price': event.get('Price'),
                                              'timestamp': timestamp}
            return True
        if kind == 'CargoTransfer':
            if not state['docked_at_carrier']:
                return False
            amounts = [(t.get('Type'), t.get('Count', 0), t.get('Type_Localised'))
                       for t in event.get('Transfers', []) if t.get('Direction') == 'tocarrier']
        elif kind == 'MarketSell' and self._is_own_carrier(event):
            amounts = [(event.get('Type'), event.get('Count', 0), event.get('Type_Localised'))]
        else:
            return False
        timestamp = event.get('timestamp') or ''
        last = state['deliveries_last_ts']
        if not amounts or not timestamp or (last and timestamp <= last):
            return False
        try:
            day = datetime.fromisoformat(timestamp.replace('Z', '+00:00')).astimezone().date().isoformat()
        except ValueError:
            return False
        # Replaced rather than changed in place: the tab may be reading these while catch-up runs
        totals = dict(state['deliveries'].get(day, {}))
        names = state['commodity_names']
        new_names = {}
        for name, count, localised in amounts:
            key = self._commodity_key(name)
            totals[key] = totals.get(key, 0) + count
            if localised and key not in names:
                new_names[key] = localised
        state['deliveries'] = {**state['deliveries'], day: totals}
        if new_names:
            state['commodity_names'] = {**names, **new_names}
        state['deliveries_last_ts'] = timestamp
        return True

    def backfill_carrier_deliveries(self, journal_files: List[str]) -> None:
        """Rebuild delivery totals and trade orders once from every journal; later events arrive live."""
        cd = self.carrier_data
        if cd.get('deliveries_backfilled') or cd.get('carrier_id') is None:
            return
        state = {'docked_at_carrier': False, 'deliveries': {}, 'deliveries_last_ts': None, 'trade_orders': {},
                 'commodity_names': {}}
        for path in journal_files:
            try:
                with open(path, 'r', encoding='utf-8', errors='replace') as f:
                    for line in f:
                        if not any(marker in line for marker in self._CARRIER_CARGO_MARKERS):
                            continue
                        try:
                            event = json.loads(line)
                        except ValueError:
                            continue
                        if event.get('CarrierType', 'FleetCarrier') == 'FleetCarrier':
                            self._apply_carrier_cargo_event(state, event)
            except OSError as e:
                log.warning(f"[FC] Could not read {path} for carrier deliveries: {e}")
        # Names from the carrier market win over journal names
        state['commodity_names'] = {**state['commodity_names'], **cd['commodity_names']}
        cd.update(state, deliveries_backfilled=True)
        self._notify_carrier_updated()

    def process_carrier_market(self, market: Dict[str, Any]) -> None:
        """Store the own carrier's stock and orders from Market.json, written when its market is opened."""
        try:
            if market.get('StationType') != 'FleetCarrier' or not self._is_own_carrier(market):
                return
            cd = self.carrier_data
            timestamp = market.get('timestamp') or ''
            if cd.get('market_updated') and timestamp <= cd['market_updated']:
                log.info(f"[FC] Carrier market unchanged: Market.json from {timestamp} is not newer than stored data")
                return
            items = []
            for item in market.get('Items', []):
                key = self._commodity_key(item.get('Name'))
                if item.get('Name_Localised'):
                    cd['commodity_names'][key] = item['Name_Localised']
                items.append({'key': key, 'stock': item.get('Stock', 0), 'demand': item.get('Demand', 0),
                              'sale_price': item.get('BuyPrice', 0), 'buy_price': item.get('SellPrice', 0)})
            cd['market_items'] = items
            cd['market_updated'] = timestamp
            log.info(f"[FC] Carrier market updated from Market.json: {len(items)} items, written {timestamp}")
            self._notify_carrier_updated()
        except Exception as e:
            log.warning(f"Error processing carrier Market.json: {e}")

    def process_carrier_location(self, event: Dict[str, Any]) -> None:
        """Process CarrierLocation event — where the carrier is parked."""
        try:
            if event.get('StarSystem') and not self._record_carrier_confirmation(event):
                return
            cd = self.carrier_data
            new_system = event.get('StarSystem', cd['system'])
            self._record_carrier_location_change(new_system, event.get('timestamp', ''), exact=False)
            cd['carrier_id'] = event.get('CarrierID', cd['carrier_id'])
            cd['system']     = new_system
            cd['body_id']    = event.get('BodyID', cd['body_id'])
            cd['last_updated'] = event.get('timestamp')
            log.debug(f"[FC] CarrierLocation: {cd['system']}")
            self._notify_carrier_updated()
        except Exception as e:
            log.warning(f"Error processing CarrierLocation: {e}")

    def process_carrier_docked(self, event: Dict[str, Any]) -> None:
        """Process Docked event when docked at own fleet carrier."""
        try:
            if not (event.get('StationType') == 'FleetCarrier' and event.get('StarSystem')
                    and self._is_own_carrier(event)):
                return
            cd = self.carrier_data
            new_system = event['StarSystem']
            self._record_carrier_location_change(new_system, event.get('timestamp', ''), exact=False)
            cd['system'] = new_system
            cd['last_updated'] = event.get('timestamp')
            self._notify_carrier_updated()
        except Exception as e:
            log.warning(f"Error processing Docked (FC): {e}")

    def process_carrier_docked_via_location(self, event: Dict[str, Any]) -> None:
        """Process Location when docked at the player's own carrier."""
        if event.get('Docked', False):
            self.process_carrier_docked(event)

    def process_carrier_finance(self, event: Dict[str, Any]) -> None:
        """Process CarrierFinance event — balance/tax update."""
        try:
            cd = self.carrier_data
            cd['carrier_id']        = event.get('CarrierID', cd['carrier_id'])
            self._update_carrier_finance(event)
            if 'CarrierBalance' in event:
                cd['balance_updated_at'] = event.get('timestamp')
            cd['last_updated'] = event.get('timestamp')
            log.debug(f"[FC] CarrierFinance: balance={cd['balance']}")
            self._notify_carrier_updated()
        except Exception as e:
            log.warning(f"Error processing CarrierFinance: {e}")

    def process_carrier_jump_request(self, event: Dict[str, Any]) -> None:
        """Process CarrierJumpRequest — scheduled jump destination."""
        try:
            cd = self.carrier_data
            cd['carrier_id']        = event.get('CarrierID', cd['carrier_id'])
            cd['jump_destination']  = event.get('SystemName', cd['jump_destination'])
            cd['jump_body']         = event.get('Body', cd['jump_body'])
            cd['jump_departure_time'] = event.get('DepartureTime')
            cd['last_updated'] = event.get('timestamp')
            log.debug(f"[FC] CarrierJumpRequest: -> {cd['jump_destination']} at {cd['jump_departure_time']}")
            self._notify_carrier_updated()
        except Exception as e:
            log.warning(f"Error processing CarrierJumpRequest: {e}")

    def process_carrier_jump_cancelled(self, event: Dict[str, Any]) -> None:
        """Process CarrierJumpCancelled — clear pending jump."""
        try:
            cd = self.carrier_data
            cd['jump_destination']  = None
            cd['jump_body']         = None
            cd['jump_departure_time'] = None
            cd['last_updated'] = event.get('timestamp')
            log.debug("[FC] CarrierJumpCancelled")
            self._notify_carrier_updated()
        except Exception as e:
            log.warning(f"Error processing CarrierJumpCancelled: {e}")

    def process_carrier_jump_completed(self, event: Dict[str, Any]) -> None:
        """Process CarrierJump (completed) — update location, clear pending jump, add to history."""
        try:
            if not self._is_own_carrier(event):
                return
            cd = self.carrier_data
            system = event.get('StarSystem', '')
            if system and self._record_carrier_confirmation(event):
                if cd['jump_destination'] and cd['jump_departure_time']:
                    self.carrier_completed_request = (
                        event.get('timestamp'), cd['jump_destination'], cd['jump_departure_time'],
                    )
                self._record_carrier_location_change(system, event.get('timestamp', ''), exact=True)
                cd['last_jump_arrival_time'] = event.get('timestamp')
                cd['system']   = system
                cd['body_id']  = event.get('BodyID', cd['body_id'])
                cd['jump_destination']   = None
                cd['jump_body']          = None
                cd['jump_departure_time'] = None
                cd['last_updated'] = event.get('timestamp')
                log.debug(f"[FC] CarrierJump completed: {system}")
                self._notify_carrier_updated()
        except Exception as e:
            log.warning(f"Error processing CarrierJump (FC): {e}")

    def process_carrier_deposit_fuel(self, event: Dict[str, Any]) -> None:
        """Process CarrierDepositFuel — update fuel total."""
        try:
            if not self._is_own_carrier(event):
                return
            cd = self.carrier_data
            cd['carrier_id'] = event.get('CarrierID', cd['carrier_id'])
            total = event.get('Total')
            if total is not None:
                cd['fuel_level'] = total
                cd['fuel_updated_at'] = event.get('timestamp')
            cd['last_updated'] = event.get('timestamp')
            log.debug(f"[FC] CarrierDepositFuel: total={cd['fuel_level']}")
            self._notify_carrier_updated()
        except Exception as e:
            log.warning(f"Error processing CarrierDepositFuel: {e}")

    def process_carrier_bank_transfer(self, event: Dict[str, Any]) -> None:
        """Process CarrierBankTransfer — update carrier balance."""
        try:
            cd = self.carrier_data
            cd['carrier_id'] = event.get('CarrierID', cd['carrier_id'])
            carrier_bal = event.get('CarrierBalance')
            if carrier_bal is not None:
                cd['balance'] = carrier_bal
                cd['balance_updated_at'] = event.get('timestamp')
            cd['last_updated'] = event.get('timestamp')
            log.debug(f"[FC] CarrierBankTransfer: balance={cd['balance']}")
            self._notify_carrier_updated()
        except Exception as e:
            log.warning(f"Error processing CarrierBankTransfer: {e}")

    # ------------------------------------------------------------------

    def process_scan(self, event: Dict[str, Any], fetch_reserves: bool = True) -> None:
        """Process Scan event to extract ring class information

        Args:
            event: Journal Scan event data
        """
        try:
            self._remember_surface_scan(event)
            rings = event.get('Rings', [])

            # Ring-body Scan events (BodyName ends in " Ring") carry DistanceFromArrivalLS
            # but no Rings array and no RingClass. Use them to fill in ls_distance for
            # hotspot rows that have NULL LS (e.g. ring DSS'd without FSS-resolving the
            # parent planet, so no parent-body Scan event was ever produced).
            if not rings:
                body_name_full = event.get('BodyName', '') or ''
                if body_name_full.endswith(' Ring'):
                    ls_distance_only = event.get('DistanceFromArrivalLS')
                    star_system_only = event.get('StarSystem')
                    if star_system_only and ls_distance_only is not None:
                        body_name_stripped = body_name_full
                        if body_name_stripped.lower().startswith(star_system_only.lower()):
                            body_name_stripped = body_name_stripped[len(star_system_only):].strip()
                        try:
                            self.user_db.update_ring_metadata(
                                system_name=star_system_only,
                                body_name=body_name_stripped,
                                ls_distance=ls_distance_only,
                            )
                            log.debug(f"Ring-body Scan: filled LS {ls_distance_only} for {star_system_only} - {body_name_stripped}")
                        except Exception as e:
                            log.debug(f"Ring-body Scan LS update error: {e}")
                return

            system_address = event.get('SystemAddress')
            body_id = event.get('BodyID')
            ls_distance = event.get('DistanceFromArrivalLS')
            star_system = event.get('StarSystem')  # System name from event
            
            # ReserveLevel is on the parent body, not in Rings array
            # Values: PristineResources, MajorResources, etc. - normalize to Pristine, Major, etc.
            journal_reserve_level = event.get('ReserveLevel')
            if journal_reserve_level:
                journal_reserve_level = self.normalize_reserve_level(journal_reserve_level)
            
            if not system_address or body_id is None:
                return
            
            # Store ring class, LS distance, radius, and mass for each ring
            for ring in rings:
                ring_name = ring.get('Name', '')
                ring_class = ring.get('RingClass', '')
                inner_radius = ring.get('InnerRad')  # In meters
                outer_radius = ring.get('OuterRad')  # In meters
                ring_mass = ring.get('MassMT')  # Mass in Megatons
                
                if ring_name and ring_class:
                    # Convert Elite's ring class to our format
                    # eRingClass_Rocky -> Rocky
                    # eRingClass_Metallic -> Metallic
                    # eRingClass_Metalic -> Metallic (game typo, single 'l')
                    # eRingClass_MetalRich -> Metal Rich
                    # eRingClass_Icy -> Icy
                    clean_ring_class = ring_class.replace('eRingClass_', '').replace('MetalRich', 'Metal Rich').replace('Metalic', 'Metallic')
                    
                    # Store with key: (SystemAddress, RingName)
                    key = (system_address, ring_name)
                    self.ring_info[key] = {
                        'ring_class': clean_ring_class,
                        'ls_distance': ls_distance,
                        'inner_radius': inner_radius,
                        'outer_radius': outer_radius,
                        'ring_mass': ring_mass
                    }
                    log.debug(f"Stored ring info: {ring_name} -> Class: {clean_ring_class}, LS: {ls_distance}, Mass: {ring_mass}")
                    
                    # Use ReserveLevel from journal (parent body field) - this is the authoritative source
                    # ReserveLevel applies to all rings on the body (same reserve for A Ring, B Ring, etc.)
                    reserve_level = journal_reserve_level
                    
                    if reserve_level:
                        log.info(f"Got reserve level from journal for {ring_name}: {reserve_level}")
                        # Cache it for other rings on the same body
                        self.system_reserve_levels[ring_name] = reserve_level
                    else:
                        # Check cache first (might have been set by another ring on same body)
                        reserve_level = self.system_reserve_levels.get(ring_name)
                        
                        # Only fall back to Spansh if not in journal AND not in cache AND live monitoring
                        if fetch_reserves and not reserve_level and star_system and self.is_live_monitoring:
                            log.info(f"Reserve level not in journal or cache for {ring_name}, fetching from Spansh...")
                            spansh_data = self._fetch_system_reserve_levels_from_spansh(star_system)
                            self.system_reserve_levels.update(spansh_data)
                            reserve_level = self.system_reserve_levels.get(ring_name)
                    
                    # Update existing hotspot records that are missing this metadata
                    # This fixes the timing issue where SAASignalsFound may come before Scan
                    if star_system:
                        self._update_hotspots_with_ring_metadata(
                            star_system, ring_name, clean_ring_class, ls_distance,
                            inner_radius, outer_radius, ring_mass, reserve_level
                        )
                    
        except Exception as e:
            log.error(f"Error processing Scan event: {e}")
    
    def _fetch_system_reserve_levels_from_spansh(self, system_name: str) -> Dict[str, str]:
        """Fetch reserve levels for ALL rings in a system from Spansh API
        
        Args:
            system_name: Star system name
            
        Returns:
            Dictionary mapping ring names to reserve levels
            Example: {"Delkar 7 A Ring": "Pristine", "Delkar 7 B Ring": "Major"}
        """
        reserve_levels = {}
        try:
            import requests
            
            # Use Spansh bodies search API (same as Ring Finder)
            payload = {
                "filters": {
                    "system_name": {"value": [system_name]},
                    "rings": {"value": [True]}
                },
                "sort": [{"distance": {"order": "asc"}}],
                "size": 50
            }
            
            response = requests.post(
                'https://spansh.co.uk/api/bodies/search',
                json=payload,
                headers={'Content-Type': 'application/json'},
                timeout=10
            )
            
            if response.status_code == 200:
                data = response.json()
                bodies = data.get('results', [])
                log.debug(f"Spansh returned {len(bodies)} bodies for {system_name}")
                
                for body in bodies:
                    reserve = body.get('reserve_level', '')
                    if reserve:  # Only process if reserve level exists
                        body_rings = body.get('rings', [])
                        for ring in body_rings:
                            ring_name = ring.get('name', '')
                            if ring_name:
                                reserve_levels[ring_name] = reserve
                                log.info(f"Reserve level: {ring_name} -> {reserve}")
        except Exception as e:
            log.warning(f"Could not fetch reserve levels from Spansh for {system_name}: {e}")
        return reserve_levels
    
    def _update_hotspots_with_ring_metadata(self, system_name: str, ring_name: str, 
                                            ring_type: str, ls_distance: float,
                                            inner_radius: float, outer_radius: float,
                                            ring_mass: float, reserve_level: str = None) -> None:
        """Update existing hotspot records that are missing ring metadata
        
        This handles the case where SAASignalsFound event was processed before the
        Scan event, leaving hotspots with NULL ring_type and ls_distance.
        
        Args:
            reserve_level: Optional reserve level (passed from system entry fetch)
        """
        try:
            # Extract body name from ring name (remove system prefix)
            # e.g., "Kovantani 3 A Ring" -> "3 A Ring"
            body_name = ring_name
            if system_name and ring_name.lower().startswith(system_name.lower()):
                body_name = ring_name[len(system_name):].strip()
            
            # Update hotspots for this ring that are missing metadata
            self.user_db.update_ring_metadata(
                system_name=system_name,
                body_name=body_name,
                ring_type=ring_type,
                ls_distance=ls_distance,
                inner_radius=inner_radius,
                outer_radius=outer_radius,
                ring_mass=ring_mass,
                reserve_level=reserve_level
            )
        except Exception as e:
            log.debug(f"Could not update hotspots with ring metadata: {e}")
    
    # Journal PlanetClass names that Spansh spells differently
    _SURFACE_TYPE_NAMES = {'High metal content body': 'High metal content world',
                           'Rocky ice body': 'Rocky Ice world', 'Metal rich body': 'Metal-rich body'}

    @classmethod
    def surface_body_type(cls, planet_class: str) -> Optional[str]:
        """Journal PlanetClass in Spansh's spelling, as the Surface Mining view uses."""
        if not planet_class:
            return None
        return cls._SURFACE_TYPE_NAMES.get(planet_class, planet_class)

    @staticmethod
    def surface_volcanism(volcanism) -> Optional[str]:
        """Journal Volcanism ("minor rocky magma volcanism", "") in Spansh's spelling."""
        if volcanism is None:
            return None
        text = volcanism.strip()
        if text.lower().endswith(' volcanism'):
            text = text[:-len(' volcanism')]
        return text.title() if text else 'No volcanism'

    def _remember_surface_scan(self, event: Dict[str, Any]) -> None:
        """Keep a landable body's details for its surface mining signals, and fill them
        in on a body whose signals were saved before this Scan."""
        if not event.get('Landable') or not event.get('PlanetClass'):
            return
        key = (event.get('SystemAddress'), event.get('BodyID'))
        if key[0] is None or key[1] is None:
            return
        info = {'system': event.get('StarSystem') or '', 'body_type': self.surface_body_type(event.get('PlanetClass')),
                'volcanism': self.surface_volcanism(event.get('Volcanism')),
                'distance_ls': event.get('DistanceFromArrivalLS')}
        if len(self.surface_scan_info) > 5000:
            self.surface_scan_info.clear()
        self.surface_scan_info[key] = info
        if key in self._surface_saved:
            self.user_db.update_surface_body_scan(key[0], key[1], info['body_type'], info['volcanism'],
                                                  info['distance_ls'])

    def process_body_signals(self, event: Dict[str, Any], current_system: str) -> None:
        """Save a body's Planetary Mining Location count from FSSBodySignals or a
        non-ring SAASignalsFound (Rhino surface mining)."""
        try:
            count = None
            for signal in event.get('Signals') or []:
                if 'PlanetaryMiningLocation' in str(signal.get('Type', '')):
                    count = signal.get('Count')
            if not count:
                return
            key = (event.get('SystemAddress'), event.get('BodyID'))
            info = self.surface_scan_info.get(key, {})
            body_full = (event.get('BodyName') or '').strip()
            system = info.get('system') or ''
            if not system and current_system and body_full.lower().startswith(current_system.lower()):
                system = current_system
            if not system or not body_full:
                return
            body = body_full[len(system):].strip() if body_full.lower().startswith(system.lower()) else body_full
            coords = self.user_db._get_coordinates_from_visited_systems(system)
            self.user_db.upsert_surface_bodies([{
                'system_name': system, 'body_name': body or body_full, 'system_address': key[0], 'body_id': key[1],
                'body_type': info.get('body_type'), 'volcanism': info.get('volcanism'),
                'mining_locations': count, 'distance_ls': info.get('distance_ls'),
                'x_coord': coords[0] if coords else None, 'y_coord': coords[1] if coords else None,
                'z_coord': coords[2] if coords else None, 'source': 'journal', 'updated_at': event.get('timestamp'),
            }])
            if key[0] is not None and key[1] is not None:
                self._surface_saved.add(key)
        except Exception as e:
            log.error(f"Error processing surface mining signals: {e}")

    def process_saa_signals_found(self, event: Dict[str, Any], current_system: str) -> None:
        """Process SAASignalsFound event to extract hotspot data
        
        Args:
            event: Journal event data
            current_system: Current star system name
        """
        try:
            body_name = event.get('BodyName', '')
            log.debug(f"[JOURNAL PARSER] Processing SAASignalsFound: {current_system} - {body_name}")
            if not self.is_ring_body(body_name):
                self.process_body_signals(event, current_system)
                return
            
            # Filter out phantom rings that were removed by Frontier
            # Paesia "2 C Ring" was removed but exists in old data
            if current_system == 'Paesia' and '2 C Ring' in body_name:
                log.info(f"Skipping phantom ring (removed by Frontier): {current_system} - {body_name}")
                return
                
            signals = event.get('Signals', [])
            if not signals:
                return
                
            timestamp = event.get('timestamp', '')
            system_address = event.get('SystemAddress')
            body_id = event.get('BodyID')
            
            # Extract system name from ring body name
            extracted_system, ring_designation = self.extract_system_and_body_from_ring_name(body_name)
            
            # FIX: Use extracted system name if body_name doesn't start with current_system
            # This handles multi-star systems where ring names can have different prefixes
            # e.g., system="Palliyan" but body="HIP 54072 A 1 A Ring"
            if current_system and body_name.lower().startswith(current_system.lower()):
                # Body name matches current system - use current system
                system_name = current_system
            elif extracted_system:
                # Body name has a different system prefix - use extracted system name
                system_name = extracted_system
                log.debug(f"Using extracted system name '{extracted_system}' instead of current system '{current_system}' for ring: {body_name}")
            else:
                # Fallback to current system
                system_name = current_system
            
            if not system_name:
                log.warning(f"Could not determine system name for ring: {body_name}")
                return
            
            # CRITICAL FIX: Normalize multi-star system names for consistent database storage
            # This ensures coordinates can be found from visited_systems table
            # e.g., "HIP 39383 BC" -> "HIP 39383" with body "BC 3 A Ring"
            system_name, normalized_body_name = self.normalize_multistar_system_name(system_name, body_name)
            normalized_body_name = ' '.join(normalized_body_name.split())  # Ensure proper spacing
            
            log.debug(f"Processing ring scan: {system_name} - {normalized_body_name}")
            
            # Look up ring info from previously stored Scan event
            ring_class = None
            ls_distance = None
            inner_radius = None
            outer_radius = None
            ring_mass = None
            density = None
            
            if system_address and body_name:
                key = (system_address, body_name)
                ring_data = self.ring_info.get(key)
                if ring_data:
                    # Got data from current Scan event (fresh data)
                    ring_class = ring_data.get('ring_class')
                    ls_distance = ring_data.get('ls_distance')
                    inner_radius = ring_data.get('inner_radius')
                    outer_radius = ring_data.get('outer_radius')
                    ring_mass = ring_data.get('ring_mass')
                    log.debug(f"Found ring info for {body_name}: Class={ring_class}, LS={ls_distance}, Inner={inner_radius}, Outer={outer_radius}, Mass={ring_mass}")
                else:
                    # Ring info not in cache - try to get from database (previously scanned)
                    # Use normalized body name for database lookup
                    log.debug(f"Ring info not in cache for: {key}, attempting database lookup with normalized name: {normalized_body_name}")
                    db_metadata = self.user_db.get_ring_metadata(system_name, normalized_body_name)
                    if db_metadata:
                        ring_class = db_metadata.get('ring_type')
                        ls_distance = db_metadata.get('ls_distance')
                        density = db_metadata.get('density')
                        inner_radius = db_metadata.get('inner_radius')
                        outer_radius = db_metadata.get('outer_radius')
                        ring_mass = db_metadata.get('ring_mass')
                        log.debug(f"Retrieved ring metadata from database: {body_name} = Type:{ring_class}, LS:{ls_distance}, Density:{density}")
                    else:
                        # Only warn once per ring to reduce log spam
                        warn_key = f"{system_name}_{body_name}"
                        if not hasattr(self, '_warned_rings'):
                            self._warned_rings = set()
                        if warn_key not in self._warned_rings:
                            log.debug(f"Ring metadata not available for {system_name} - {body_name}")
                            self._warned_rings.add(warn_key)
            
            # Track if we're adding truly NEW hotspots (not previously scanned)
            hotspots_are_new = False
            
            # Process each signal (material hotspot)
            for signal in signals:
                signal_type = signal.get('Type', '')
                count = signal.get('Count', 0)
                
                # For ring scans, the Type field contains the material name directly
                # (e.g., "Platinum", "Monazite"), not "Material"
                if signal_type and count > 0:
                    # Use internal Type (English) for database consistency across all languages
                    # Type is always English, Type_Localised varies by game language
                    raw_material_name = signal.get('Type', signal.get('Type_Localised', ''))
                    
                    # Normalize material name to prevent duplicates (e.g., "tritium" -> "Tritium")
                    material_name = self.normalize_material_name(raw_material_name)
                    
                    # Check if this hotspot already exists (using normalized body name from above)
                    import sqlite3
                    with sqlite3.connect(self.user_db.db_path) as conn:
                        cursor = conn.cursor()
                        cursor.execute('''
                            SELECT id FROM hotspot_data 
                            WHERE system_name = ? AND body_name = ? AND material_name = ?
                        ''', (system_name, normalized_body_name, material_name))
                        existing = cursor.fetchone()
                    
                    # If hotspot doesn't exist, it's a new discovery
                    if not existing:
                        hotspots_are_new = True
                    
                    self.user_db.add_hotspot_data(
                        system_name=system_name,
                        body_name=normalized_body_name,  # Use normalized name (without system prefix)
                        material_name=material_name,
                        hotspot_count=count,
                        scan_date=timestamp,
                        system_address=system_address,
                        body_id=body_id,
                        ring_type=ring_class,
                        ls_distance=ls_distance,
                        inner_radius=inner_radius,
                        outer_radius=outer_radius,
                        ring_mass=ring_mass
                    )
                    
                    log.debug(f"Added hotspot: {system_name} - {normalized_body_name} - {material_name} ({count})")
            
            # Update reserve level from cache if available
            if self.system_reserve_levels:
                # Create dict with just this ring's reserve level
                ring_reserve = {}
                if normalized_body_name in self.system_reserve_levels:
                    ring_reserve[normalized_body_name] = self.system_reserve_levels[normalized_body_name]
                    log.debug(f"Updating reserve level for {normalized_body_name}: {ring_reserve[normalized_body_name]}")
                elif body_name in self.system_reserve_levels:
                    ring_reserve[normalized_body_name] = self.system_reserve_levels[body_name]
                    log.debug(f"Updating reserve level for {normalized_body_name} (from {body_name}): {ring_reserve[normalized_body_name]}")
                
                if ring_reserve:
                    self.user_db.bulk_update_reserve_levels(system_name, ring_reserve)
            
            # Trigger callback ONCE after all hotspots are processed (not inside loop)
            # Pass True ONLY if at least one hotspot was NEW (not already in database)
            # Also pass normalized system/body names for highlighting
            if self.on_hotspot_added and hotspots_are_new:
                log.debug("[HOTSPOT] Triggering on_hotspot_added callback (is_new_discovery=True)")
                self.on_hotspot_added(
                    is_new_discovery=True, 
                    normalized_system=system_name, 
                    normalized_body=normalized_body_name
                )
            elif self.on_hotspot_added and not hotspots_are_new:
                log.debug("[HOTSPOT] Hotspots already exist, skipping callback")
                    
        except Exception as e:
            log.error(f"Error processing SAASignalsFound event: {e}")
    
    def process_fsd_jump(self, event: Dict[str, Any]) -> Optional[str]:
        """Process FSDJump event to track visited systems
        
        Args:
            event: Journal event data
            
        Returns:
            System name that was jumped to
        """
        try:
            system_name = event.get('StarSystem', '')
            if not system_name:
                return None
                
            timestamp = event.get('timestamp', '')
            system_address = event.get('SystemAddress')
            star_pos = event.get('StarPos', [])
            
            coordinates = None
            if len(star_pos) >= 3:
                coordinates = (star_pos[0], star_pos[1], star_pos[2])
            
            self.user_db.add_visited_system(
                system_name=system_name,
                visit_date=timestamp,
                system_address=system_address,
                coordinates=coordinates
            )
            
            # Fetch reserve levels for all rings in this system from Spansh (only during live monitoring)
            if self.is_live_monitoring:
                reserve_levels = self._fetch_system_reserve_levels_from_spansh(system_name)
                self.system_reserve_levels = reserve_levels
                
                # Bulk update existing database entries with reserve levels
                if reserve_levels and self.user_db:
                    updated_count = self.user_db.bulk_update_reserve_levels(system_name, reserve_levels)
                    if updated_count > 0:
                        log.info(f"[RESERVE] Bulk updated {updated_count} existing entries in {system_name}")
            
            log.debug(f"Added visited system: {system_name}")

            if self.eddn_cache_path:
                self._upsert_pp_from_event(event)

            return system_name

        except Exception as e:
            log.error(f"Error processing FSDJump event: {e}")
            return None

    def _upsert_pp_from_event(self, event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Write PowerPlay fields from a journal FSDJump/Location event to the EDDN cache.
        Returns {'system_name', 'controlling_power', 'power_state'} on write, else None."""
        system_name = event.get('StarSystem')
        controlling_power = event.get('ControllingPower')
        power_state = event.get('PowerplayState')
        powers = event.get('Powers')
        timestamp = event.get('timestamp')

        if not system_name:
            print("[PP] _upsert_pp_from_event: no StarSystem in event, skipping")
            return None
        if not controlling_power and not power_state and not powers:
            # No PP fields at all. During live monitoring (current game session, PP2.0 active)
            # this reliably means the system isn't claimed by any Power. Skip during historical
            # replay (parse_all_journals) since old journal lines may predate PP2.0 entirely.
            if not self.is_live_monitoring:
                print(f"[PP] {system_name}: no PP fields and not live monitoring, skipping")
                return None
            # Frontier journals do not emit an "Unoccupied" power state.
            # When a system has no controlling Power, we infer the PP2.0
            # state as "Unoccupied" until newer EDDN data is available.
            controlling_power = '~none~'
            power_state = 'Unoccupied'

        powers_json = json.dumps(powers) if powers else None
        import system_info_cache
        try:
            with sqlite3.connect(self.eddn_cache_path) as conn:
                written = system_info_cache.upsert_powerplay(
                    conn, [(system_name, controlling_power, power_state, powers_json, timestamp)])
                conn.commit()
        except Exception as e:
            print(f"[PP] Journal cache write FAILED for {system_name}: {e}")
            log.error(f"[PP] Journal cache write failed for {system_name}: {e}")
            return None
        if not written:
            print(f"[PP] {system_name}: newer PowerPlay report already stored, skipping")
            return None
        print(f"[PP] Journal live-write OK: {system_name} -> {controlling_power} / {power_state}")
        log.info(f"[PP] Journal live-write: {system_name} -> {controlling_power} / {power_state}")
        return {'system_name': system_name, 'controlling_power': controlling_power, 'power_state': power_state}

    def _upsert_system_info_from_event(self, event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Store system status from a journal jump/location event in the EDDN cache.
        Returns the stored row (the newest report for that system), or None."""
        import system_info_cache
        info = system_info_cache.info_from_journal_event(event)
        if not info:
            return None
        try:
            return system_info_cache.store(self.eddn_cache_path, info)
        except Exception as e:
            log.error(f"[SYSTEM_INFO] Journal cache write failed for {info['system_name']}: {e}")
            return None

    # Value saved as the pledged power after a PowerplayLeave event
    NOT_PLEDGED = 'Not pledged'

    @classmethod
    def pledged_power_from_event(cls, event: Dict[str, Any]) -> Optional[str]:
        """Pledged power named by a Powerplay/Join/Defect/Leave journal event, or None
        for any other event. Powerplay is written at every login while pledged."""
        kind = event.get('event')
        if kind in ('Powerplay', 'PowerplayJoin'):
            power = event.get('Power')
        elif kind == 'PowerplayDefect':
            power = event.get('ToPower')
        elif kind == 'PowerplayLeave':
            return cls.NOT_PLEDGED
        else:
            return None
        if not power:
            return None
        from system_finder_api import SystemFinderAPI
        return SystemFinderAPI._normalize_power_name(power)

    def latest_pledged_power(self, max_files: int = 20) -> Optional[Tuple[str, str]]:
        """(power, timestamp) from the newest pledge event in the newest max_files journals,
        or None when none of them has one."""
        files = sorted(glob.glob(os.path.join(self.journal_dir, 'Journal.*.log')),
                       key=os.path.getmtime, reverse=True)[:max_files]
        for fpath in files:
            latest = None
            try:
                with open(fpath, 'r', encoding='utf-8', errors='replace') as f:
                    for line in f:
                        if '"Powerplay' not in line:
                            continue
                        try:
                            event = json.loads(line)
                        except ValueError:
                            continue
                        power = self.pledged_power_from_event(event)
                        if power:
                            latest = (power, event.get('timestamp', ''))
            except OSError:
                continue
            if latest:
                return latest
        return None

    def scan_recent_journals_for_powerplay(self, max_age_hours: int = 24) -> int:
        """Scan recent journal files for FSDJump/Location events with PowerPlay data
        and write them to the EDDN cache. Events older than max_age_hours are skipped
        (they will be removed by the normal TTL cleanup anyway).
        Returns the number of unique systems written.
        """
        if not self.eddn_cache_path:
            return 0

        cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
        cutoff_ts = cutoff.timestamp()

        # Use a wider file-mtime window (2x) so we don't miss the tail of an older session file.
        # The per-event timestamp check below is the authoritative age filter.
        all_files = sorted(glob.glob(os.path.join(self.journal_dir, 'Journal.*.log')))
        recent_files = [f for f in all_files if os.path.getmtime(f) > cutoff_ts - (max_age_hours * 3600)]
        # Always include at least the last 2 files in case the player hasn't played recently
        if all_files:
            for f in all_files[-2:]:
                if f not in recent_files:
                    recent_files.append(f)

        import system_info_cache
        rows: Dict[str, tuple] = {}
        infos: Dict[str, Dict[str, Any]] = {}
        for fpath in recent_files:
            try:
                with open(fpath, 'r', encoding='utf-8', errors='replace') as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            event = json.loads(line)
                        except (json.JSONDecodeError, ValueError):
                            continue

                        if event.get('event') not in ('FSDJump', 'Location', 'CarrierJump'):
                            continue

                        system_name = event.get('StarSystem')
                        controlling_power = event.get('ControllingPower')
                        power_state = event.get('PowerplayState')
                        powers = event.get('Powers')
                        timestamp = event.get('timestamp')

                        if not system_name:
                            continue
                        if not controlling_power and not power_state and not powers:
                            # No PP fields — within this recent (max_age_hours) window PP2.0 is
                            # guaranteed active, so absence reliably means unclaimed. Same
                            # reasoning as the live-monitoring path in _upsert_pp_from_event.
                            controlling_power = '~none~'
                            power_state = 'Unoccupied'

                        # Filter by event timestamp — only keep fresh data
                        if timestamp:
                            try:
                                ts_dt = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
                                if ts_dt.timestamp() < cutoff_ts:
                                    continue
                            except Exception:
                                continue

                        info = system_info_cache.info_from_journal_event(event)
                        if info:
                            infos[system_name] = info

                        powers_json = json.dumps(powers) if powers else None
                        # Later entries overwrite earlier ones — keeps most recent jump per system
                        rows[system_name] = (system_name, controlling_power, power_state, powers_json, timestamp)
            except Exception as e:
                log.debug(f"[PP] Error reading {fpath}: {e}")

        if infos:
            try:
                with sqlite3.connect(self.eddn_cache_path) as conn:
                    system_info_cache.ensure_table(conn)
                    for info in infos.values():
                        system_info_cache.upsert(conn, info)
                    conn.commit()
            except Exception as e:
                log.debug(f"[SYSTEM_INFO] Batch journal write error: {e}")

        if not rows:
            return 0

        try:
            with sqlite3.connect(self.eddn_cache_path) as conn:
                system_info_cache.upsert_powerplay(conn, rows.values())
                conn.commit()
            return len(rows)
        except Exception as e:
            log.debug(f"[PP] Batch journal write error: {e}")
            return 0

    def process_location(self, event: Dict[str, Any]) -> Optional[str]:
        """Process Location event (current system on game start)
        
        Note: Location events do NOT count as visits - they just indicate
        where the player was when loading the game. Only FSDJump and CarrierJump
        events represent actual arrivals at a system.
        
        Args:
            event: Journal event data
            
        Returns:
            System name of current location
        """
        # Get system name
        system_name = event.get('StarSystem', '')
        
        # Fetch reserve levels for all rings in this system from Spansh (only during live monitoring)
        if system_name and self.is_live_monitoring:
            reserve_levels = self._fetch_system_reserve_levels_from_spansh(system_name)
            self.system_reserve_levels = reserve_levels
            
            # Bulk update existing database entries with reserve levels
            if reserve_levels and self.user_db:
                updated_count = self.user_db.bulk_update_reserve_levels(system_name, reserve_levels)
                if updated_count > 0:
                    log.info(f"[RESERVE] Bulk updated {updated_count} existing entries in {system_name}")
                    # Notify UI to refresh if callback is set
                    if self.on_reserve_updated:
                        self.on_reserve_updated(system_name)
        
        if self.eddn_cache_path:
            self._upsert_pp_from_event(event)

        # Return system name - do NOT add as visit
        # Location is just "where am I now", not "I arrived here"
        return system_name
    
    def process_fsd_target(self, event: Dict[str, Any]) -> Optional[int]:
        """Process FSDTarget event to track jumps remaining in route
        
        Args:
            event: Journal event data
            
        Returns:
            Number of jumps remaining, or None if not available
        """
        try:
            jumps_remaining = event.get('RemainingJumpsInRoute')
            if jumps_remaining is not None:
                log.debug(f"Route update: {jumps_remaining} jumps remaining")
                return jumps_remaining
            return None
        except Exception as e:
            log.error(f"Error processing FSDTarget event: {e}")
            return None
    
    def parse_all_journals(self, progress_callback: Optional[callable] = None) -> Dict[str, int]:
        """Parse all journal files to populate the user database
        
        Args:
            progress_callback: Optional callback function(current_file, total_files, stats)
            
        Returns:
            Dictionary with parsing statistics
        """
        journal_files = self.find_journal_files()
        if not journal_files:
            return {'files_processed': 0, 'hotspots_found': 0, 'systems_visited': 0}
        
        stats = {
            'files_processed': 0,
            'hotspots_found': 0,
            'systems_visited': 0,
            'events_processed': 0
        }
        
        current_system = None
        
        for i, file_path in enumerate(journal_files):
            log.info(f"Processing journal file {i+1}/{len(journal_files)}: {os.path.basename(file_path)}")
            
            file_stats = {'hotspots': 0, 'visits': 0, 'events': 0}
            
            for event in self.parse_journal_file(file_path):
                stats['events_processed'] += 1
                file_stats['events'] += 1
                
                event_type = event.get('event', '')
                self.process_carrier_event(event)
                
                if event_type == 'LoadGame':
                    # Game started - force re-read of current location
                    print("[JOURNAL] LoadGame detected - refreshing current location")
                    if self.on_game_start_callback:
                        self.on_game_start_callback()
                
                elif event_type == 'FSDJump':
                    current_system = self.process_fsd_jump(event)
                    if current_system:
                        stats['systems_visited'] += 1
                        file_stats['visits'] += 1
                elif event_type == 'Location':
                    # Location just tracks current system, doesn't count as a visit
                    current_system = self.process_location(event)
                    # Don't increment visit counters for Location events
                elif event_type == 'CarrierJump':
                    # Fleet carrier jumps are real arrivals - count as visits
                    current_system = self.process_fsd_jump(event)  # Same structure as FSDJump
                    if current_system:
                        stats['systems_visited'] += 1
                        file_stats['visits'] += 1

                elif event_type == 'Scan':
                    # Process Scan events to extract ring class information
                    self.process_scan(event)
                        
                elif event_type == 'FSSBodySignals':
                    self.process_body_signals(event, current_system)

                elif event_type == 'SAASignalsFound':
                    initial_hotspots = stats['hotspots_found']
                    self.process_saa_signals_found(event, current_system)
                    # Count how many hotspots were added (all signals for rings are materials)
                    signals = event.get('Signals', [])
                    if signals and self.is_ring_body(event.get('BodyName', '')):
                        stats['hotspots_found'] += len(signals)
                        file_stats['hotspots'] += len(signals)
            
            stats['files_processed'] += 1
            
            log.info(f"File {os.path.basename(file_path)}: {file_stats['events']} events, "
                    f"{file_stats['hotspots']} hotspots, {file_stats['visits']} visits")
            
            if progress_callback:
                progress_callback(i + 1, len(journal_files), stats)
        
        log.info(f"Journal parsing complete: {stats['files_processed']} files, "
                f"{stats['events_processed']} events, {stats['hotspots_found']} hotspots, "
                f"{stats['systems_visited']} systems visited")
        
        # Fix missing coordinates for rings in the same system
        fixed_count = self._fix_missing_ring_coordinates()
        if fixed_count > 0:
            log.info(f"Fixed missing coordinates for {fixed_count} hotspot entries")
        
        return stats
    
    def _fix_missing_ring_coordinates(self) -> int:
        """Fix missing coordinates for rings in the same system by copying from other rings
        
        This ensures that all rings in a system share the same system-level coordinates,
        which is needed for proper distance calculations in ring searches.
        
        Returns:
            Number of hotspot entries updated with coordinates
        """
        try:
            import sqlite3
            
            total_updated = 0
            
            # Find systems with mixed coordinate data
            with sqlite3.connect(self.user_db.db_path) as conn:
                cursor = conn.cursor()
                
                # Get systems that have BOTH rings with coords AND rings without coords
                cursor.execute("""
                    SELECT DISTINCT system_name
                    FROM hotspot_data
                    WHERE system_name IN (
                        SELECT system_name FROM hotspot_data WHERE x_coord IS NOT NULL
                    )
                    AND system_name IN (
                        SELECT system_name FROM hotspot_data WHERE x_coord IS NULL
                    )
                    ORDER BY system_name
                """)
                
                systems_to_fix = [row[0] for row in cursor.fetchall()]
                
                if not systems_to_fix:
                    return 0
                
                log.info(f"Found {len(systems_to_fix)} systems with missing ring coordinates")
                
                # Fix each system
                for system_name in systems_to_fix:
                    # Get coordinates from any ring in this system that HAS coordinates
                    cursor.execute("""
                        SELECT x_coord, y_coord, z_coord, coord_source
                        FROM hotspot_data
                        WHERE system_name = ? AND x_coord IS NOT NULL
                        LIMIT 1
                    """, (system_name,))
                    
                    coord_data = cursor.fetchone()
                    
                    if coord_data:
                        x, y, z, source = coord_data
                        
                        # Update all rings in this system that are missing coordinates
                        cursor.execute("""
                            UPDATE hotspot_data
                            SET x_coord = ?,
                                y_coord = ?,
                                z_coord = ?,
                                coord_source = ?
                            WHERE system_name = ? AND x_coord IS NULL
                        """, (x, y, z, source, system_name))
                        
                        updated = cursor.rowcount
                        total_updated += updated
                        
                        log.debug(f"Fixed {system_name}: Updated {updated} entries with coords ({x}, {y}, {z})")
                
                conn.commit()
                
            return total_updated
            
        except Exception as e:
            log.error(f"Error fixing missing ring coordinates: {e}")
            return 0
    
    def get_recent_ring_scans(self, days: int = 30) -> List[Dict[str, Any]]:
        """Get recent ring scans from the database
        
        Args:
            days: Number of days back to look
            
        Returns:
            List of recent hotspot data
        """
        try:
            # This would be implemented in the user database
            # For now, return empty list
            return []
        except Exception as e:
            log.error(f"Error getting recent ring scans: {e}")
            return []

    def get_last_known_system(self) -> Optional[str]:
        """Scan journal files for the most recent system location event by timestamp.
        
        Compares timestamps to find the actual LATEST event that includes system info.
        Priority: FSDJump, Location, Docked > CarrierJump (based on timestamp, not order).
        This handles cases where old Location events exist after a CarrierJump.
        """
        system, _ = self.get_last_known_system_with_timestamp()
        return system
    
    def get_last_known_system_with_timestamp(self) -> tuple:
        """Scan journal files for the most recent system location event by timestamp.
        
        Returns:
            Tuple of (system_name, timestamp_string) or (None, None) if not found
        
        Compares timestamps to find the actual LATEST event that includes system info.
        Priority: FSDJump, Location, Docked > CarrierJump (based on timestamp, not order).
        This handles cases where old Location events exist after a CarrierJump.
        """
        files = self.find_journal_files()
        if not files:
            system = self._get_system_from_status_json()
            return (system, None) if system else (None, None)
        
        latest_event = None
        latest_timestamp = None
        latest_timestamp_str = None
        
        # Scan all events to find the most recent one that includes system info
        for file_path in reversed(files):
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                
                # Scan backwards in the file
                for line in reversed(lines):
                    try:
                        event = json.loads(line.strip())
                    except Exception:
                        continue
                    
                    event_type = event.get('event', '')
                    
                    # Look for system-changing events
                    if event_type in ('FSDJump', 'Location', 'Docked', 'CarrierJump'):
                        system = event.get('StarSystem')
                        if not system:
                            continue
                        
                        timestamp_str = event.get('timestamp', '')
                        
                        # Track the latest event by timestamp
                        if timestamp_str:
                            try:
                                from datetime import datetime
                                event_time = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                                
                                if latest_timestamp is None or event_time > latest_timestamp:
                                    latest_timestamp = event_time
                                    latest_timestamp_str = timestamp_str
                                    latest_event = (event_type, system)
                            except Exception:
                                # Fallback: just use the first one we find
                                if latest_event is None:
                                    latest_event = (event_type, system)
                                    latest_timestamp_str = timestamp_str
                        else:
                            # No timestamp, use if we haven't found anything
                            if latest_event is None:
                                latest_event = (event_type, system)
                
            except Exception:
                continue
        
        if latest_event:
            event_type, system = latest_event
            return (system, latest_timestamp_str)
        
        # Final fallback: check Status.json for current system
        system = self._get_system_from_status_json()
        return (system, None) if system else (None, None)
    
    def _get_system_from_status_json(self) -> Optional[str]:
        """Read the current system from Status.json if available"""
        try:
            status_json_path = os.path.join(self.journal_dir, "Status.json")
            if not os.path.exists(status_json_path):
                return None
            
            with open(status_json_path, 'r', encoding='utf-8') as f:
                status_data = json.load(f)
                system = status_data.get('StarSystem')
                if system:
                    return system
        except Exception:
            pass
        return None

    def get_commander_name(self) -> Optional[str]:
        """Get the commander name from the most recent journal file.
        
        Looks for Commander or LoadGame events which contain the CMDR name.
        
        Returns:
            Commander name or None if not found
        """
        files = self.find_journal_files()
        if not files:
            return None
        
        # Check the most recent journal files (usually only need 1-2)
        for file_path in reversed(files[-3:]):
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    for line in f:
                        try:
                            event = json.loads(line.strip())
                            event_type = event.get('event', '')
                            
                            if event_type == 'Commander':
                                name = event.get('Name')
                                if name:
                                    return name
                            elif event_type == 'LoadGame':
                                name = event.get('Commander')
                                if name:
                                    return name
                        except json.JSONDecodeError:
                            continue
            except Exception:
                continue
        
        return None

    def get_systems_visited(self) -> Optional[int]:
        """Get the systems visited count from the most recent Statistics event in journal.
        
        The game writes a Statistics event containing Exploration data with Systems_Visited.
        
        Returns:
            Number of systems visited or None if not found
        """
        files = self.find_journal_files()
        if not files:
            return None
        
        # Check recent journal files (Statistics event is written periodically)
        for file_path in reversed(files[-5:]):
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    # Read file in reverse order to find most recent Statistics event
                    lines = f.readlines()
                    for line in reversed(lines):
                        try:
                            event = json.loads(line.strip())
                            if event.get('event') == 'Statistics':
                                exploration = event.get('Exploration', {})
                                systems_visited = exploration.get('Systems_Visited')
                                if systems_visited is not None:
                                    return systems_visited
                        except json.JSONDecodeError:
                            continue
            except Exception:
                continue
        
        return None

    def count_system_visits(self, system_name: str) -> int:
        """Count how many times a system has been visited by scanning all journal files.
        
        Counts FSDJump and Location events to the specified system across ALL journal files.
        
        Args:
            system_name: Name of the star system to count visits for
            
        Returns:
            Number of times the system was visited (FSDJump events to that system)
        """
        files = self.find_journal_files()
        if not files:
            return 0
        
        visit_count = 0
        system_name_lower = system_name.lower()
        
        for file_path in files:
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    for line in f:
                        try:
                            event = json.loads(line.strip())
                            event_type = event.get('event', '')
                            
                            # Count FSDJump events to this system
                            if event_type == 'FSDJump':
                                star_system = event.get('StarSystem', '')
                                if star_system.lower() == system_name_lower:
                                    visit_count += 1
                        except json.JSONDecodeError:
                            continue
            except Exception:
                continue
        
        return visit_count


def create_journal_parser_from_config(prospector_panel) -> Optional[JournalParser]:
    """Create a JournalParser instance using the configuration from prospector panel
    
    Args:
        prospector_panel: ProspectorPanel instance with journal_dir attribute
        
    Returns:
        JournalParser instance or None if journal directory not configured
    """
    journal_dir = getattr(prospector_panel, 'journal_dir', None)
    
    if not journal_dir or not os.path.exists(journal_dir):
        log.warning("Journal directory not configured or doesn't exist")
        return None
    
    return JournalParser(journal_dir)


if __name__ == "__main__":
    # Test script
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python journal_parser.py <journal_directory>")
        sys.exit(1)
        
    journal_dir = sys.argv[1]
    parser = JournalParser(journal_dir)
    
    print(f"Parsing journals from: {journal_dir}")
    
    def progress(current, total, stats):
        print(f"Progress: {current}/{total} files, "
              f"Hotspots: {stats['hotspots_found']}, "
              f"Systems: {stats['systems_visited']}")
    
    stats = parser.parse_all_journals(progress)
    print(f"Complete! Final stats: {stats}")
    
    # Show database stats
    db_stats = parser.user_db.get_database_stats()
    print(f"Database: {db_stats}")