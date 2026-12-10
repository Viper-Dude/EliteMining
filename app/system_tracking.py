"""System tracking: route poll, commander/system footer, current system, visit recording and reserve level fetch (moved from main.py)."""

import json
import logging
import os
import threading
import tkinter as tk
from typing import Optional

log = logging.getLogger("EliteMining")


class SystemTrackingMixin:
    def _latest_journal_for_route(self, journal_dir: str):
        # CargoMonitor already tracks the newest journal; list the folder only when it can't help
        monitor = getattr(self, 'cargo_monitor', None)
        current = getattr(monitor, 'last_journal_file', None)
        if current and os.path.exists(current) and                 os.path.normcase(os.path.abspath(os.path.dirname(current))) == os.path.normcase(os.path.abspath(journal_dir)):
            return current
        journal_files = [f for f in os.listdir(journal_dir) if f.startswith('Journal.') and f.endswith('.log')]
        return os.path.join(journal_dir, max(journal_files)) if journal_files else None

    def _poll_route_status(self) -> None:
        """Poll journal and NavRoute for changes (runs every 2 seconds)"""
        try:
            journal_dir = self.prospector_panel.journal_dir if hasattr(self, 'prospector_panel') else None
            if not journal_dir or not os.path.exists(journal_dir):
                self.after(2000, self._poll_route_status)
                return
            
            route_changed = False
            navroute_file_changed = False
            
            # Check NavRoute.json for changes (modification time)
            navroute_path = os.path.join(journal_dir, "NavRoute.json")
            
            if os.path.exists(navroute_path):
                try:
                    mtime = os.path.getmtime(navroute_path)
                    cached_mtime = getattr(self, '_navroute_mtime', 0)
                    
                    if mtime != cached_mtime:
                        self._navroute_mtime = mtime
                        navroute_file_changed = True
                except Exception as e:
                    log.error(f"[ROUTE] Error checking NavRoute: {e}")
                if navroute_file_changed:
                    try:
                        with open(navroute_path, 'r', encoding='utf-8') as nf:
                            if not json.load(nf).get('Route', []):
                                if getattr(self, '_cached_route_jumps', None) != 0:
                                    self._cached_route_jumps = 0
                                    self._write_jumps_left(0)
                                    route_changed = True
                    except Exception:
                        pass
            
            # Always scan journal for FSDTarget (authoritative source)
            if True:
                # Check latest journal for FSDTarget
                latest_journal = self._latest_journal_for_route(journal_dir)
                if latest_journal:
                    try:
                        with open(latest_journal, 'r', encoding='utf-8') as f:
                            f.seek(0, 2)
                            file_size = f.tell()
                            f.seek(max(0, file_size - 5120))  # Last 5KB
                            lines = f.readlines()
                            
                            # Scan backwards for latest route-related event
                            for line in reversed(lines):
                                if not line.strip():
                                    continue
                                try:
                                    event = json.loads(line)
                                    event_type = event.get('event')
                                    
                                    # Priority order: FSDTarget > NavRoute > FSDJump > NavRouteClear
                                    if event_type == 'FSDTarget':
                                        jumps = event.get('RemainingJumpsInRoute')
                                        if jumps is not None:
                                            # Check if we've arrived at final destination
                                            # If current system matches last system in route, set jumps to 0
                                            if jumps > 0 and os.path.exists(navroute_path):
                                                try:
                                                    with open(navroute_path, 'r', encoding='utf-8') as nf:
                                                        navroute_data = json.load(nf)
                                                        route = navroute_data.get('Route', [])
                                                        if route:
                                                            final_system = route[-1].get('StarSystem', '')
                                                            current_system = self.get_current_system()
                                                            if current_system and final_system and current_system == final_system:
                                                                # Arrived at final destination - route complete
                                                                jumps = 0
                                                except Exception:
                                                    pass
                                            
                                            cached_jumps = getattr(self, '_cached_route_jumps', None)
                                            if cached_jumps != jumps:
                                                self._cached_route_jumps = jumps
                                                self._write_jumps_left(jumps)
                                                route_changed = True
                                        break
                                    elif event_type == 'NavRoute':
                                        # New route plotted - first entry is current system
                                        if os.path.exists(navroute_path):
                                            try:
                                                with open(navroute_path, 'r', encoding='utf-8') as nf:
                                                    navroute_data = json.load(nf)
                                                    route = navroute_data.get('Route', [])
                                                    jumps = max(0, len(route) - 1) if route else 0
                                                    cached_jumps = getattr(self, '_cached_route_jumps', None)
                                                    if cached_jumps != jumps:
                                                        self._cached_route_jumps = jumps
                                                        self._write_jumps_left(jumps)
                                                        route_changed = True
                                            except Exception:
                                                pass
                                        break
                                    elif event_type == 'FSDJump':
                                        # FSDJump doesn't have count - continue scanning for FSDTarget
                                        continue
                                    elif event_type in ['NavRouteClear', 'Docked', 'Touchdown']:
                                        cached_jumps = getattr(self, '_cached_route_jumps', None)
                                        if cached_jumps != 0:
                                            self._cached_route_jumps = 0
                                            self._write_jumps_left(0)
                                            route_changed = True
                                        break
                                except json.JSONDecodeError:
                                    continue
                    except Exception:
                        pass
            
            # Update display if route changed
            if route_changed and hasattr(self, 'cmdr_label_value'):
                self.after(0, self._update_cmdr_system_display)
        
        except Exception as e:
            log.error(f"Error polling route status: {e}")
        
        # Schedule next poll
        self.after(2000, self._poll_route_status)

    def _update_cmdr_system_display(self) -> None:
        """Update commander name and current system display"""
        try:
            cmdr_name = ""
            current_system = ""
            
            # Get CMDR name from journal
            if hasattr(self, 'prospector_panel') and self.prospector_panel.journal_dir:
                if not hasattr(self, '_cached_cmdr_name'):
                    from journal_parser import JournalParser
                    parser = JournalParser(self.prospector_panel.journal_dir)
                    self._cached_cmdr_name = parser.get_commander_name()
                
                cmdr_name = self._cached_cmdr_name or ""
            
            # Get current system from centralized source
            current_system = self.get_current_system() or ""
            
            # Get remaining jumps from cached value (set by _poll_route_status)
            jumps_remaining = getattr(self, '_cached_route_jumps', 0) or 0
            
            # Get visit count for CURRENT system from database
            visits_count = 0
            if current_system and hasattr(self, 'cargo_monitor') and hasattr(self.cargo_monitor, 'user_db') and self.cargo_monitor.user_db:
                try:
                    visit_data = self.cargo_monitor.user_db.is_system_visited(current_system)
                    if visit_data:
                        visits_count = visit_data.get('visit_count', 0)
                except Exception:
                    pass
            
            # Update individual labels (white prefix, yellow value)
            self.cmdr_label_value.config(text=cmdr_name)
            
            if current_system:
                self.system_label_prefix.config(text=self._footer_text('status_bar.current_system').rstrip() + " ")
                self.system_label_value.config(text=current_system)
            else:
                self.system_label_prefix.config(text="")
                self.system_label_value.config(text="")
            
            self.visits_label_prefix.config(text=self._footer_text('status_bar.visits').rstrip() + " ")
            self.visits_label_value.config(text=str(visits_count))
            
            modern = self.current_theme in ("modern", "modern_slate", "modern_orange")
            route_key = 'status_bar.route_short' if modern else 'status_bar.systems_in_route'
            self.route_label_prefix.config(text=self._footer_text(route_key).rstrip() + " ")
            self.route_label_value.config(text=str(jumps_remaining))
            for label in (self.route_label_prefix, self.route_label_value):
                if modern and not jumps_remaining:
                    label.grid_remove()
                else:
                    label.grid()
            
        except Exception as e:
            log.error(f"Error updating CMDR/system display: {e}")

    def _auto_calculate_if_populated(self):
        """Auto-calculate System A ↔ B distance if both fields have values"""
        try:
            system_a = self.distance_system_a.get().strip()
            system_b = self.distance_system_b.get().strip()
            
            if system_a and system_b:
                self._calculate_distances()
        except Exception:
            pass

    def _ensure_current_system_visited(self):
        """Ensure current system has a visit record.
        
        This ONLY creates a record if the system has NEVER been visited.
        It does NOT increment the count - that only happens on FSDJump events.
        
        Purpose: Safety net for ALL edge cases where player is in a system
        but has no visit record:
        - Fleet Carrier jump (docked or undocked, your carrier or another player's)
        - Game startup (Location event)
        - Any missed or unprocessed arrival events
        - First time running the app
        
        Logic: If player is HERE, visits must be >= 1
        """
        try:
            current_system = self.get_current_system()
            if not current_system:
                return
            
            user_db = None
            if hasattr(self, 'cargo_monitor') and hasattr(self.cargo_monitor, 'user_db'):
                user_db = self.cargo_monitor.user_db
            
            if not user_db:
                return
            
            # Check if system was EVER visited
            visit_data = user_db.is_system_visited(current_system)
            
            if not visit_data:
                # System never visited - create initial record with count=1
                # Use a minimal timestamp so future actual visits will be newer
                self.record_system_visit(current_system, "0001-01-01T00:00:00Z")
            
            # Refresh the display (shows current count)
            self._update_cmdr_system_display()
            
        except Exception:
            log.exception("Recording current system visit failed")

    def get_current_system(self) -> Optional[str]:
        """Centralized method to get current system - single source of truth"""
        # Return cached value if available
        if self.current_system:
            return self.current_system
        
        # Try to get from prospector panel (already scanned on startup)
        if hasattr(self, 'prospector_panel') and self.prospector_panel.last_system:
            self.current_system = self.prospector_panel.last_system
            return self.current_system
        
        return None
    
    def _set_current_system_from_journal(self) -> None:
        """Set current system from journal after UI is built (robust against FC jumps/docked)"""
        try:
            from journal_parser import JournalParser
            
            # Get journal directory from prospector panel
            if not hasattr(self, 'prospector_panel') or not self.prospector_panel:
                return
            
            journal_dir = self.prospector_panel.journal_dir
            if not journal_dir or not os.path.isdir(journal_dir):
                return
            
            parser = JournalParser(journal_dir)
            last_system, location_timestamp = parser.get_last_known_system_with_timestamp()
            
            if last_system:
                # Store the location timestamp for offline carrier jump detection
                self._location_event_timestamp = location_timestamp
                
                # Use update_current_system to notify all components
                # This is startup/refresh - NOT a visit
                self.update_current_system(last_system, count_visit=False)
                
                # Note: Reserve levels will be fetched automatically when journal monitoring
                # processes the Location event or when user scans a ring
                
        except Exception:
            log.exception("Reading last known system from journal failed")
    
    def record_system_visit(self, system_name: str, event_timestamp: str, coordinates: Optional[tuple] = None, system_address: Optional[int] = None) -> bool:
        """Single source of truth for recording system visits.
        
        This method handles all visit recording logic:
        - Uses journal event timestamp for duplicate detection
        - Calls add_visited_system which checks if visit_date > last_visit
        
        Args:
            system_name: Name of the star system
            event_timestamp: ISO timestamp from the journal event (REQUIRED)
            coordinates: Optional (x, y, z) coordinates
            system_address: Optional system address from journal
            
        Returns:
            True if visit was recorded, False if skipped (duplicate/error)
        """
        if not system_name or not event_timestamp:
            return False
        
        try:
            user_db = None
            if hasattr(self, 'cargo_monitor') and hasattr(self.cargo_monitor, 'user_db'):
                user_db = self.cargo_monitor.user_db
            elif hasattr(self, 'user_db'):
                user_db = self.user_db
                
            if user_db:
                user_db.add_visited_system(
                    system_name=system_name,
                    visit_date=event_timestamp,
                    system_address=system_address,
                    coordinates=coordinates
                )
                return True
        except Exception as e:
            # Called once per jump during journal imports; log each distinct error once.
            if getattr(self, '_visit_last_error', None) != repr(e):
                self._visit_last_error = repr(e)
                log.warning("Recording system visit failed: %s", e)
        return False
    
    def _fetch_reserve_levels_for_system(self, system_name: str, on_complete=None) -> None:
        """Fetch reserve levels in the background, sharing overlapping requests."""
        if getattr(self, '_network_closing', False):
            return
        monitor = getattr(self, 'cargo_monitor', None)
        jp = getattr(monitor, 'journal_parser', None)
        if jp is None:
            return
        pending = getattr(self, '_reserve_requests', None)
        if pending is None:
            pending = self._reserve_requests = {}
        if system_name in pending:
            if on_complete:
                pending[system_name].append(on_complete)
            return
        pending[system_name] = [on_complete] if on_complete else []

        def complete(reserve_levels, error):
            callbacks = pending.pop(system_name, [])
            if getattr(self, '_network_closing', False):
                return
            jp.system_reserve_levels.update(reserve_levels)
            for callback in callbacks:
                callback(reserve_levels, error)

        def fetch_worker():
            reserve_levels, error = {}, None
            try:
                reserve_levels = jp._fetch_system_reserve_levels_from_spansh(system_name)
                if (reserve_levels and not getattr(self, '_network_closing', False)
                        and monitor.user_db):
                    monitor.user_db.bulk_update_reserve_levels(system_name, reserve_levels)
            except Exception as e:
                error = str(e)
                log.warning("Error fetching reserve levels for %s: %s", system_name, e)
            if not getattr(self, '_network_closing', False):
                try:
                    self.after(0, complete, reserve_levels, error)
                except (RuntimeError, tk.TclError):
                    pass

        threading.Thread(target=fetch_worker, daemon=True).start()

    def update_current_system(self, system_name: str, coords: Optional[tuple] = None, count_visit: bool = True, event_timestamp: Optional[str] = None) -> None:
        """Centralized method to update current system - notifies all interested components
        
        Args:
            system_name: Name of the current system
            coords: Optional (x, y, z) coordinates
            count_visit: Whether to count this as a visit. Set False for Location events
                         (game startup) which shouldn't count as arrivals.
            event_timestamp: Optional ISO timestamp from the journal event. If provided,
                             uses this for visit recording to prevent duplicate counting.
                             If None, uses current UTC time.
        """
        if not system_name:
            return
        
        # Check if this is actually a NEW system (not same as before)
        previous_system = getattr(self, 'current_system', None)
        is_different_system = previous_system != system_name
            
        # Update central cache
        self.current_system = system_name
        self.current_system_coords = coords
        
        # Count visit if we're in a different system than before AND count_visit is True
        # This includes first arrival (when previous_system is None)
        # count_visit should be False for Location events (game startup) since those
        # aren't actual arrivals - just loading into a system you were already in
        if is_different_system and count_visit:
            # Use event timestamp if provided, otherwise generate current UTC time
            if event_timestamp:
                timestamp = event_timestamp
            else:
                import datetime
                timestamp = datetime.datetime.utcnow().isoformat() + "Z"
            
            # Use single source of truth for visit recording
            self.record_system_visit(system_name, timestamp, coords)
        
        # SAFETY NET: Ensure visit count is at least 1 when player is in a system
        # This handles ALL edge cases where player arrived without a proper jump event:
        # - Fleet Carrier jump where commander IS onboard (count_visit=True)
        # - Traveling on another player's Fleet Carrier
        # - Any missed or unprocessed arrival events
        # Logic: If player is HERE, visits must be >= 1
        # IMPORTANT: Only run safety net when count_visit=True (means commander actually arrived)
        if is_different_system and count_visit:
            self.after(50, self._ensure_current_system_visited)
        
        # Fetch reserve levels from Spansh when entering a different system
        # This updates the database with reserve data for any existing hotspot entries
        if is_different_system and hasattr(self, 'cargo_monitor') and self.cargo_monitor:
            self.after(100, lambda: self._fetch_reserve_levels_for_system(system_name))
        
        # Notify all components that use current system
        # 1. Update ring finder reference system (only if auto-search is enabled)
        if (hasattr(self, 'ring_finder') and hasattr(self.ring_finder, 'system_var')
                and getattr(self.ring_finder, 'auto_search_var', None) and self.ring_finder.auto_search_var.get()):
            self.ring_finder.system_var.set(system_name)
            if coords:
                self.ring_finder.current_system_coords = coords
        
        # 2. Update distance calculator display
        if hasattr(self, 'distance_current_system'):
            self.distance_current_system.set(system_name)
            self._update_home_fc_distances()
        
        # 3. Update Mining Analytics (prospector panel) session system
        if hasattr(self, 'prospector_panel') and hasattr(self.prospector_panel, 'session_system'):
            self.prospector_panel.session_system.set(system_name)
        
        # 4. Update CMDR/System display in actions bar (including visit count)
        # Use a delay to ensure database write is committed
        if hasattr(self, 'system_label_value'):
            self.after(100, self._update_cmdr_system_display)
        
        # 5. Refresh visit count display after database update
        if hasattr(self, 'distance_visits_label'):
            self.after(150, lambda: self._refresh_visit_count(system_name))
        
        # 5. Update System Finder current system display and reference field
        if hasattr(self, 'sysfinder_reference_system'):
            self.sysfinder_reference_system.set(system_name)
            self._confirm_sysfinder_reference()
        
        # Clear any selection that might have been applied and set neutral focus
        try:
            self.after(50, lambda: (self.ring_finder.system_entry.selection_clear() if hasattr(self, 'ring_finder') and hasattr(self.ring_finder, 'system_entry') else None))
            self.after(50, lambda: (self.sysfinder_ref_entry.selection_clear() if hasattr(self, 'sysfinder_ref_entry') else None))
        except Exception:
            pass
        
        print(f"[SYSTEM] Updated current system: {system_name}")
