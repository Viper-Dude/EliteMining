"""
EDDN (Elite Dangerous Data Network) Sender
Sends market data to EDDN for community sharing

Follows EDDN schema specifications
"""

import requests
import json
import gzip
import os
import queue
import threading
from copy import deepcopy
from datetime import datetime, timezone
from typing import Optional, Dict, List
import logging

log = logging.getLogger('EliteMining.EDDN_Sender')


class EDDNSender:
    """
    Sends market and system data to EDDN
    """
    
    EDDN_UPLOAD_URL = "https://eddn.edcd.io:4430/upload/"
    
    # Schema URLs (use exact paths from live EDDN)
    SCHEMA_COMMODITY_V3 = "https://eddn.edcd.io/schemas/commodity/3"
    SCHEMA_JOURNAL_V1 = "https://eddn.edcd.io/schemas/journal/1"
    
    def __init__(self, commander_name: str = "Unknown", app_name: str = "EliteMining", app_version: str = "4.4.1"):
        """
        Initialize EDDN sender
        
        Args:
            commander_name: Elite Dangerous commander name
            app_name: Application name
            app_version: Application version
        """
        self.commander_name = commander_name
        self.app_name = app_name
        self.app_version = app_version
        self.enabled = False
        self.messages_sent = 0
        self._journal_queue = queue.Queue()
        self._journal_worker = None
        self._journal_lock = threading.Lock()
        self._stopped = False
        
        # Game version info (updated from journal LoadGame event)
        self.game_version = ""
        self.game_build = ""
        self.horizons = None
        self.odyssey = None
        
    def set_enabled(self, enabled: bool):
        """Enable or disable EDDN sending"""
        self.enabled = enabled
        log.info(f"EDDN sending {'enabled' if enabled else 'disabled'}")
    
    def update_game_info(self, load_game_event: Dict):
        """
        Update game version info from LoadGame journal event
        
        Args:
            load_game_event: LoadGame event from journal
        """
        previous = (self.game_version, self.horizons, self.odyssey)
        # Elite's LoadGame event uses lowercase 'gameversion'/'build' (not 'GameVersion'/'Build')
        self.game_version = load_game_event.get('gameversion') or load_game_event.get('GameVersion', '')
        self.game_build = load_game_event.get('build') or load_game_event.get('Build', '')
        self.horizons = load_game_event.get('Horizons')
        self.odyssey = load_game_event.get('Odyssey')
        
        # Update commander name if available
        if 'Commander' in load_game_event:
            self.commander_name = load_game_event['Commander']
        
        if (self.game_version, self.horizons, self.odyssey) != previous:
            log.info(f"Updated game info: {self.game_version}, Horizons={self.horizons}, Odyssey={self.odyssey}")

    def prime_from_journal(self, journal_dir: str) -> bool:
        """
        Scan the latest journal file for a LoadGame event and prime game info.

        Needed when the user launches EliteMining after Elite is already running —
        the live watcher will never see a LoadGame, so gameversion/gamebuild stay
        empty and EDDN rejects every commodity message.

        Returns True if a LoadGame was found and applied.
        """
        try:
            if not journal_dir or not os.path.isdir(journal_dir):
                return False

            journal_files = [f for f in os.listdir(journal_dir)
                             if f.startswith("Journal.") and f.endswith(".log")]
            if not journal_files:
                return False
            journal_files.sort(reverse=True)

            for jf in journal_files[:3]:
                path = os.path.join(journal_dir, jf)
                try:
                    with open(path, 'r', encoding='utf-8') as f:
                        for line in f:
                            line = line.strip()
                            if not line or '"LoadGame"' not in line:
                                continue
                            try:
                                entry = json.loads(line)
                            except Exception:
                                continue
                            if entry.get("event") == "LoadGame":
                                self.update_game_info(entry)
                                return True
                except Exception as e:
                    log.debug(f"EDDN prime: error reading {jf}: {e}")
                    continue
            return False
        except Exception as e:
            log.error(f"EDDN prime_from_journal error: {e}")
            return False
        
    def send_commodity_data(self, system_name: str, station_name: str,
                           market_id: int, commodities: List[Dict],
                           station_data: Optional[Dict] = None,
                           timestamp: Optional[str] = None) -> bool:
        """
        Send commodity market data to EDDN

        Args:
            system_name: System name
            station_name: Station name
            market_id: Market ID
            commodities: List of commodity dictionaries
            station_data: Optional station metadata
            timestamp: ISO 8601 timestamp from Market.json (preferred over wall-clock)

        Returns:
            True if sent successfully
        """
        if not self.enabled:
            return False

        # EDDN requires gameversion/gamebuild — drop the message rather than send empty strings
        if not self.game_version or not self.game_build:
            log.warning("EDDN: skipping commodity send — gameversion/gamebuild not yet known (no LoadGame seen)")
            return False

        try:
            # Build EDDN message
            message = {
                "$schemaRef": self.SCHEMA_COMMODITY_V3,
                "header": {
                    "uploaderID": self.commander_name,
                    "softwareName": self.app_name,
                    "softwareVersion": self.app_version,
                    "gameversion": self.game_version,
                    "gamebuild": self.game_build
                },
                "message": {
                    "systemName": system_name,
                    "stationName": station_name,
                    "marketId": market_id,
                    "timestamp": timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "commodities": commodities
                }
            }
            
            # Add horizons/odyssey flags if available
            if self.horizons is not None:
                message['message']['horizons'] = self.horizons
            if self.odyssey is not None:
                message['message']['odyssey'] = self.odyssey
            
            # Add station type if provided (supported by commodity v3 schema)
            if station_data and station_data.get('type'):
                message['message']['stationType'] = station_data['type']
            
            # Send to EDDN
            success = self._send_message(message)
            
            if success:
                self.messages_sent += 1
                log.info(f"✅ Sent market data for {station_name} in {system_name} to EDDN")
            
            return success
            
        except Exception as e:
            log.error(f"Error sending commodity data to EDDN: {e}")
            return False
    
    def send_journal_event(self, event_type: str, event_data: Dict, background: bool = False) -> bool:
        """
        Send journal event to EDDN
        
        Args:
            event_type: Event type (e.g., "FSDJump", "Docked")
            event_data: Event data from journal
            background: Queue the message for ordered background delivery
            
        Returns:
            True if sent successfully, or queued when background=True
        """
        if not self.enabled:
            return False

        if not self.game_version or not self.game_build:
            log.warning("EDDN: skipping journal send — gameversion/gamebuild not yet known (no LoadGame seen)")
            return False

        try:
            # Filter sensitive data
            filtered_data = self._filter_journal_data(event_data)
            if self.horizons is not None:
                filtered_data['horizons'] = self.horizons
            if self.odyssey is not None:
                filtered_data['odyssey'] = self.odyssey

            # Build EDDN message
            message = {
                "$schemaRef": self.SCHEMA_JOURNAL_V1,
                "header": {
                    "uploaderID": self.commander_name,
                    "softwareName": self.app_name,
                    "softwareVersion": self.app_version,
                    "gameversion": self.game_version,
                    "gamebuild": self.game_build
                },
                "message": filtered_data
            }
            
            if background:
                with self._journal_lock:
                    if self._stopped:
                        return False
                    self._journal_queue.put((deepcopy(message), event_type))
                    if self._journal_worker is None:
                        self._journal_worker = threading.Thread(target=self._journal_upload_loop, daemon=True)
                        self._journal_worker.start()
                return True
            return self._send_journal_message(message, event_type)
            
        except Exception as e:
            log.error(f"Error sending journal event to EDDN: {e}")
            return False
    
    def _send_journal_message(self, message: Dict, event_type: str) -> bool:
        success = self._send_message(message)
        if success:
            self.messages_sent += 1
            log.debug(f"Sent journal event '{event_type}' to EDDN")
        return success

    def _journal_upload_loop(self):
        while True:
            item = self._journal_queue.get()
            try:
                if item is None:
                    return
                if self.enabled and not self._stopped:
                    self._send_journal_message(*item)
            except Exception:
                log.exception("Error sending queued journal event to EDDN")
            finally:
                self._journal_queue.task_done()

    def stop(self):
        with self._journal_lock:
            if not self._stopped:
                self._stopped = True
                self.enabled = False
                if self._journal_worker is not None:
                    self._journal_queue.put(None)

    def _send_message(self, message: Dict) -> bool:
        """
        Send message to EDDN gateway
        
        Args:
            message: EDDN message dictionary
            
        Returns:
            True if sent successfully
        """
        try:
            # Convert to JSON
            json_data = json.dumps(message, ensure_ascii=False)
            
            # Compress with gzip
            compressed_data = gzip.compress(json_data.encode('utf-8'))
            
            # Send to EDDN
            response = requests.post(
                self.EDDN_UPLOAD_URL,
                data=compressed_data,
                headers={
                    'Content-Type': 'application/json; charset=utf-8',
                    'Content-Encoding': 'gzip'
                },
                timeout=10
            )
            
            if response.status_code == 200:
                return True
            else:
                log.warning(f"EDDN upload failed: {response.status_code} - {response.text}")
                return False
                
        except Exception as e:
            log.error(f"Error sending to EDDN: {e}")
            return False
    
    def _filter_journal_data(self, event_data: Dict) -> Dict:
        """
        Filter sensitive data from journal events
        
        Args:
            event_data: Raw journal event data
            
        Returns:
            Filtered event data safe for EDDN
        """
        # Commander identity and private fields never shared
        sensitive_fields = [
            'Commander', 'FID', 'Name', 'Ship', 'ShipID',
            # FSDJump/CarrierJump — player-specific flight data not in EDDN schema
            'JumpDist', 'FuelUsed', 'FuelLevel', 'BoostUsed',
            # Location/FSDJump/Docked — player status disallowed by the journal schema
            'Wanted', 'ActiveFine', 'CockpitBreach', 'Latitude', 'Longitude',
        ]
        faction_fields = ('HappiestSystem', 'HomeSystem', 'MyReputation', 'SquadronFaction')

        filtered = self._strip_localised(event_data)
        for field in sensitive_fields:
            filtered.pop(field, None)
        if isinstance(filtered.get('Factions'), list):
            filtered['Factions'] = [
                {k: v for k, v in faction.items() if k not in faction_fields}
                if isinstance(faction, dict) else faction
                for faction in filtered['Factions']
            ]

        return filtered

    @classmethod
    def _strip_localised(cls, value):
        """Copy value without any *_Localised keys, at every nesting level."""
        if isinstance(value, dict):
            return {k: cls._strip_localised(v) for k, v in value.items() if not k.endswith('_Localised')}
        if isinstance(value, list):
            return [cls._strip_localised(v) for v in value]
        return value
    
    def get_stats(self) -> Dict:
        """Get sender statistics"""
        return {
            'enabled': self.enabled,
            'messages_sent': self.messages_sent,
            'commander': self.commander_name
        }


# Example usage
if __name__ == "__main__":
    # Setup logging
    logging.basicConfig(level=logging.INFO)
    
    # Create sender
    sender = EDDNSender(commander_name="TestCMDR", app_name="EliteMining", app_version="4.4.1")
    sender.set_enabled(True)
    
    # Example: Send commodity data
    commodities = [
        {
            "name": "Platinum",
            "buyPrice": 0,
            "sellPrice": 285000,
            "demand": 1000,
            "stock": 0
        }
    ]
    
    success = sender.send_commodity_data(
        system_name="Sol",
        station_name="Abraham Lincoln",
        market_id=128666762,
        commodities=commodities
    )
    
    print(f"Send successful: {success}")
    print(f"Stats: {sender.get_stats()}")
