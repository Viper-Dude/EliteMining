# -*- coding: utf-8 -*-
"""
Hotspots Finder saving: save rows to the local database, Inara PowerPlay fetch and
reserve level updates, each with its background worker. Mixed into RingFinder
(ring_finder.py); PP_FETCH_MAX_BATCH and PP_FETCH_DELAY_SECS stay on RingFinder.
"""
import datetime
import logging
import threading
import tkinter as tk
from tkinter import ttk

import requests
from service_status import tracked_request
from ui.dialogs import centered_info_dialog

try:
    from localization import t
except Exception:
    def t(key, **kwargs):
        return key

# Same logger name as ring_finder.py so log lines keep their source
log = logging.getLogger('ring_finder')


class RingFinderSaveMixin:
    def _save_to_database(self):
        """Save selected Spansh entries to local database - runs in background thread"""
        selection = self.results_tree.selection()
        if not selection:
            return
        self._save_items_to_database(selection)

    def _save_all_new_to_database(self):
        """Save all Spansh-only/Both entries in the current results to local database, regardless of selection"""
        all_items = self.results_tree.get_children()
        if not all_items:
            return
        self._save_items_to_database(all_items)

    def _save_items_to_database(self, items, new_only=False):
        """Classify given treeview items by source type and save the new/updated ones to the database.

        new_only (auto-save): silent, inserts only hotspots not yet in the database, never updates existing ones.
        """
        # Classify items by source type
        spansh_items = []
        local_items = []
        both_items = []  # Items that exist in both (🗄️ + 🌐)
        for item in items:
            values = self.results_tree.item(item, 'values')
            if values and len(values) > 10:
                source = str(values[12])  # Source column is index 12
                has_spansh = '🌐' in source
                has_local = '🗄️' in source

                if has_spansh and has_local:
                    # "Both" source - might have updated data from Spansh
                    both_items.append(item)
                elif has_spansh:
                    # Spansh-only - new entry
                    spansh_items.append(item)
                elif has_local:
                    # Local-only - already saved, but could still need updates
                    local_items.append(item)

        # Combine Spansh-only and Both items for processing (both may need saving/updating)
        items_to_process = spansh_items + both_items

        if not items_to_process:
            if new_only:
                return
            if local_items:
                # All rows are local-only (no Spansh data to merge)
                message = t('ring_finder.already_in_database')
                message += f"\n\n{len(local_items)} " + t('ring_finder.entries_skipped_already_saved')
                centered_info_dialog(self.parent, t('ring_finder.already_saved_title'), message)
            else:
                # No Spansh results at all
                message = t('ring_finder.no_spansh_results_selected')
                centered_info_dialog(self.parent, t('ring_finder.save_failed_title'), message)
            return

        # Extract all data from treeview on main thread (Tkinter widgets can't be accessed from worker thread)
        items_data = []
        for item in items_to_process:
            values = self.results_tree.item(item, 'values')
            if values and len(values) >= 11:
                items_data.append(values)

        # Build a coords lookup from the search results cache - Spansh already returns
        # system_x/y/z for each body, so we can reuse it instead of re-fetching from EDSM
        search_coords = {}
        if self._search_cache:
            for h in self._search_cache:
                sys_name = h.get('systemName') or h.get('system')
                coords = h.get('coords')
                if sys_name and coords and coords.get('x') is not None:
                    search_coords[sys_name.lower()] = (coords['x'], coords['y'], coords['z'])

        if new_only:
            threading.Thread(target=self._save_to_database_worker, args=(items_data, None, None, search_coords, True), daemon=True).start()
            return

        # Show progress dialog while saving
        from config import load_theme, scaled_font
        from ui.dialogs import center_window
        _theme = load_theme()
        _bg = "#000000" if _theme == "elite_orange" else "#1e1e1e"
        _fg = "#ff8c00" if _theme == "elite_orange" else "#e0e0e0"

        wait_dialog = tk.Toplevel(self.parent)
        wait_dialog.withdraw()  # Prevent blinking on wrong monitor
        wait_dialog.title(t('ring_finder.saving_title'))
        wait_dialog.resizable(False, False)
        wait_dialog.protocol("WM_DELETE_WINDOW", lambda: None)
        wait_dialog.configure(bg=_bg)
        try:
            from app_utils import get_app_icon_path
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                wait_dialog.iconbitmap(icon_path)
        except Exception:
            pass
        wait_frame = tk.Frame(wait_dialog, bg=_bg, padx=20, pady=15)
        wait_frame.pack(fill="both", expand=True)
        tk.Label(wait_frame, text=t('ring_finder.saving_please_wait'),
                 bg=_bg, fg=_fg, font=scaled_font(10)).pack(pady=(0, 12))
        progress_bar = ttk.Progressbar(wait_frame, mode='indeterminate', length=260)
        progress_bar.pack(pady=(0, 5))
        progress_bar.start(12)
        wait_dialog.update_idletasks()
        _top = self.parent.winfo_toplevel()
        _top._center_dialog_on_parent(wait_dialog)
        wait_dialog.deiconify()
        wait_dialog.attributes('-topmost', True)
        wait_dialog.lift()
        try:
            wait_dialog.grab_set()
        except Exception:
            pass

        def _keep_wait_on_top():
            try:
                if wait_dialog.winfo_exists():
                    wait_dialog.lift()
                    wait_dialog.after(100, _keep_wait_on_top)
            except Exception:
                pass
        wait_dialog.after(100, _keep_wait_on_top)

        # Run save operation in background thread with extracted data
        self.status_var.set(f"Saving {len(items_data)} entries to database...")
        threading.Thread(target=self._save_to_database_worker, args=(items_data, wait_dialog, progress_bar, search_coords), daemon=True).start()

    def _save_to_database_worker(self, items_data, wait_dialog=None, progress_bar=None, search_coords=None, new_only=False):
        """Worker thread for saving to database"""
        saved_rows = 0  # Count of successfully saved rows
        new_rows = 0  # Count of new entries
        updated_rows = 0  # Count of updated entries
        skipped_count = 0
        error_count = 0
        errors = []
        new_hotspot_count = 0  # Sum of hotspot counts for brand-new entries (matches the pre-save "N new hotspots" hint)
        new_systems = set()  # Distinct systems with no prior local data (globe-only source, matches the pre-save hint)
        
        total = len(items_data)
        
        for values in items_data:
            row_saved = False  # Track if this row was successfully saved
            try:
                if not values or len(values) < 13:
                    skipped_count += 1
                    errors.append("Missing data columns")
                    continue

                # Extract data from row (column indices based on your tree structure)
                distance = values[0]  # Distance
                ls_distance = values[1]  # LS
                system_name = values[2]  # System
                body_name = values[3]  # Location (body/ring name)
                visits = values[5]  # Visits
                ring_type = values[6]  # Ring Type
                hotspots_display = values[8]  # Hotspots (e.g., "Plat (2), Rhod (1)")
                overlap_display = values[9]  # Overlap
                res_display = values[10]  # RES
                reserve_level = values[7]  # Reserve
                source = values[12]  # Source column is index 12
                
                # Validate critical fields
                if not system_name or system_name == "No data":
                    skipped_count += 1
                    errors.append(f"Missing system name")
                    continue
                
                if not body_name or body_name == "No data":
                    skipped_count += 1
                    errors.append(f"{system_name}: Missing body name")
                    continue
                
                # Get coordinates - try multiple sources
                coordinates = None
                try:
                    # First, use coords already returned by Spansh for this search
                    if search_coords:
                        coordinates = search_coords.get(system_name.lower())

                    # Next, try the galaxy database cache
                    if not coordinates:
                        system_info = self.systems_data.get(system_name.lower())
                        if system_info and 'x' in system_info:
                            coordinates = (system_info['x'], system_info['y'], system_info['z'])

                    # If not in galaxy database, try visited systems
                    if not coordinates:
                        coordinates = self.user_db._get_coordinates_from_visited_systems(system_name)

                    # If still no coordinates, try to fetch from EDSM
                    if not coordinates and not new_only:
                        edsm_coords = self._get_system_coords_from_edsm(system_name)
                        if edsm_coords and 'x' in edsm_coords:
                            coordinates = (edsm_coords['x'], edsm_coords['y'], edsm_coords['z'])
                except Exception as e:
                    log.error(f"[SAVE] Error getting coordinates for {system_name}: {e}")
                
                if not coordinates:
                    skipped_count += 1
                    errors.append(f"{system_name}: Missing coordinates")
                    continue
                
                # Parse hotspots display to extract materials and counts
                # Format: "Plat (2), Rhod (1)" or just "Platinum"
                materials_to_save = []
                if hotspots_display and hotspots_display != "-" and hotspots_display != "No data":
                    import re
                    # Match patterns like "Plat (2)" or "Platinum"
                    pattern = r'([A-Za-z\s\.]+)(?:\s*\((\d+)\))?'
                    matches = re.findall(pattern, hotspots_display)
                    for material_name, count_str in matches:
                        material_name = material_name.strip()
                        if material_name and material_name != ',':
                            # Ensure count is at least 1 - if hotspot exists, count should be >= 1
                            count = max(int(count_str), 1) if count_str else 1
                            materials_to_save.append((material_name, count))
                
                if not materials_to_save:
                    skipped_count += 1
                    errors.append(f"{system_name} {body_name}: No materials found")
                    continue
                
                # Convert LS distance
                ls_val = None
                try:
                    if ls_distance and ls_distance != "No data":
                        ls_val = float(ls_distance.replace(',', ''))
                except:
                    pass
                
                # Clean up ring type
                ring_type_clean = ring_type if ring_type and ring_type != "No data" else None
                reserve_clean = reserve_level if reserve_level and reserve_level != "No data" else None
                
                # Track if any material in this row already existed
                row_had_updates = False
                row_had_new = False
                
                # Check reserve level once for the whole ring (not per material)
                current_reserve = self.user_db.get_reserve_level(system_name, body_name) if reserve_clean else None
                reserve_needs_update = reserve_clean and (not current_reserve or current_reserve != reserve_clean)
                
                # Save each material as a separate hotspot entry
                for material_name, hotspot_count in materials_to_save:
                    try:
                        # Normalize material name (expand abbreviations)
                        material_full = self._expand_material_abbreviation(material_name)
                        
                        # Check if entry already exists and if we need to update it
                        existing_data = self.user_db.get_hotspot_data(system_name, body_name, material_full)
                        if new_only and existing_data:
                            continue

                        needs_update = False
                        if existing_data:
                            # ONLY update hotspot_count if NEW count is HIGHER (don't downgrade)
                            existing_count = existing_data.get('hotspot_count', 0)
                            if hotspot_count > existing_count:
                                needs_update = True
                            # Only update coordinates if we have new ones AND they're missing or different
                            elif coordinates and not existing_data.get('x_coord'):
                                needs_update = True
                            elif coordinates and existing_data.get('x_coord') and abs(existing_data.get('x_coord') - coordinates[0]) > 0.01:
                                needs_update = True
                            # Only update ring type if we have new data AND it's missing or different
                            elif ring_type_clean and not existing_data.get('ring_type'):
                                needs_update = True
                            elif ring_type_clean and existing_data.get('ring_type') and existing_data.get('ring_type') != ring_type_clean:
                                needs_update = True
                            # Only update LS if we have new data AND it's missing or different (with tolerance)
                            elif ls_val and not existing_data.get('ls_distance'):
                                needs_update = True
                            elif ls_val and existing_data.get('ls_distance') and abs(existing_data.get('ls_distance') - ls_val) > 1.0:
                                needs_update = True
                            # Use the pre-checked reserve level flag
                            elif reserve_needs_update:
                                needs_update = True
                        else:
                            # New entry
                            needs_update = True
                        
                        if needs_update:
                            self.user_db.add_hotspot_data(
                                system_name=system_name,
                                body_name=body_name,
                                material_name=material_full,
                                hotspot_count=hotspot_count,
                                scan_date=datetime.datetime.utcnow().isoformat() + "Z",
                                coordinates=coordinates,
                                coord_source="galaxy_db",
                                ring_type=ring_type_clean,
                                ls_distance=ls_val
                            )
                            
                            # Update reserve level if available
                            if reserve_clean:
                                self.user_db.bulk_update_reserve_levels(system_name, {body_name: reserve_clean})
                            
                            row_saved = True  # Mark this row as successfully saved

                            # Track new vs updated
                            if existing_data:
                                row_had_updates = True
                            else:
                                row_had_new = True
                                new_hotspot_count += hotspot_count
                        # else: data is identical, skip silently
                        
                    except Exception as e:
                        error_count += 1
                        errors.append(f"{system_name} {body_name} {material_name}: {str(e)[:50]}")
                
                # If at least one material from this row was saved, count the row as saved
                if row_saved:
                    saved_rows += 1
                    # Prioritize "new" if row had any new materials
                    if row_had_new:
                        new_rows += 1
                        if '🌐' in str(source) and '🗄️' not in str(source):
                            new_systems.add(system_name)
                    elif row_had_updates:
                        updated_rows += 1
                
            except Exception as e:
                error_count += 1
                errors.append(f"Row error: {str(e)[:50]}")
        
        # Update UI on main thread
        if new_only:
            self.parent.after(0, lambda: self._auto_save_complete(new_hotspot_count))
            return
        self.parent.after(0, lambda: self._save_to_database_complete(saved_rows, new_rows, updated_rows, skipped_count, error_count, errors, wait_dialog, progress_bar, new_hotspot_count, len(new_systems)))

    def _auto_save_complete(self, new_hotspot_count):
        if new_hotspot_count > 0:
            found = getattr(self, '_auto_save_status', '')
            if found and self.status_var.get() == found:
                self.status_var.set(f"{found} · " + t('ring_finder.auto_saved').format(count=new_hotspot_count))
            self._update_database_info()
            if hasattr(self, 'local_db') and hasattr(self.local_db, 'clear_cache'):
                self.local_db.clear_cache()

    def _save_to_database_complete(self, saved_rows, new_rows, updated_rows, skipped_count, error_count, errors, wait_dialog=None, progress_bar=None, new_hotspot_count=0, new_system_count=0):
        """Handle completion of save to database (runs on main thread)"""
        if progress_bar is not None:
            progress_bar.stop()
        if wait_dialog is not None:
            try:
                wait_dialog.grab_release()
                wait_dialog.destroy()
            except Exception:
                pass
        # Show results
        if saved_rows > 0:
            message = t('ring_finder.save_success').format(count=new_hotspot_count, rows=saved_rows, systems=new_system_count)

            if skipped_count > 0:
                message += f"\n⚠ " + t('ring_finder.skipped').format(count=skipped_count)
            if error_count > 0:
                message += f"\n✗ " + t('ring_finder.errors').format(count=error_count)
            
            # Show detailed errors if any
            if errors and len(errors) <= 10:
                message += "\n\n" + t('ring_finder.error_details') + ":\n" + "\n".join(errors[:10])
            elif errors:
                message += f"\n\n" + t('ring_finder.showing_errors').format(count=len(errors)) + ":\n" + "\n".join(errors[:10])
            
            self.status_var.set(t('ring_finder.saved_to_db').format(count=saved_rows))
            
            # Update database info counter to reflect new entries
            self._update_database_info()
            
            centered_info_dialog(self.parent, t('ring_finder.save_complete'), message)
            
            # Clear local database cache to ensure fresh data on next search
            if hasattr(self, 'local_db') and hasattr(self.local_db, 'clear_cache'):
                self.local_db.clear_cache()
            
            # Trigger a fresh search to show updated data
            # Use cached Spansh results to avoid redundant API calls
            if not self._search_in_progress:
                self._use_cached_spansh = True  # Reuse cached Spansh results
                self.search_hotspots()
        elif saved_rows == 0 and skipped_count == 0 and error_count == 0:
            # No updates needed - all entries already in database with same data
            message = t('ring_finder.already_in_database')
            self.status_var.set(t('ring_finder.already_in_database'))
            centered_info_dialog(self.parent, t('ring_finder.save_complete'), message)
        else:
            error_msg = t('ring_finder.no_entries_saved')
            if errors:
                error_msg += "\n\n" + t('ring_finder.error_details') + ":\n" + "\n".join(errors[:10])
            self.status_var.set(t('ring_finder.save_failed'))
            centered_info_dialog(self.parent, t('ring_finder.save_failed_title'), error_msg, message_type="error")

    def _fetch_pp_from_inara(self):
        """Fetch Inara powerplay for all uniquely-named selected systems (up to PP_FETCH_MAX_BATCH)."""
        selection = self.results_tree.selection()
        if not selection:
            return
        seen = set()
        systems = []
        for item in selection:
            vals = self.results_tree.item(item, 'values')
            if vals and len(vals) > 2:
                sys_name = vals[2]
                if sys_name and sys_name not in seen:
                    seen.add(sys_name)
                    systems.append(sys_name)
        if not systems:
            return
        if len(systems) > self.PP_FETCH_MAX_BATCH:
            systems = systems[:self.PP_FETCH_MAX_BATCH]
        if len(systems) == 1:
            self.status_var.set(t('ring_finder.fetching_pp').format(system=systems[0]))
        else:
            self.status_var.set(t('ring_finder.fetching_pp_batch').format(n=len(systems)))
        threading.Thread(target=self._fetch_pp_batch_worker, args=(systems,), daemon=True).start()

    def _fetch_pp_batch_worker(self, systems):
        """Sequential background fetch: one Inara request per system with a delay between."""
        import time
        from system_finder_api import SystemFinderAPI
        total = len(systems)
        done = 0
        failed = 0
        for i, system_name in enumerate(systems):
            self.parent.after(0, lambda n=system_name, idx=i + 1:
                self.status_var.set(t('ring_finder.fetching_pp_progress').format(
                    current=idx, total=total, system=n)))
            result = SystemFinderAPI.fetch_and_store_powerplay_from_inara(system_name)
            if result:
                done += 1
            else:
                failed += 1
            quiet = total > 1
            self.parent.after(0, lambda n=system_name, r=result, q=quiet:
                self._fetch_pp_complete(n, r, quiet=q))
            if i < total - 1:
                time.sleep(self.PP_FETCH_DELAY_SECS)
        if total > 1:
            self.parent.after(0, lambda d=done, f=failed:
                self.status_var.set(t('ring_finder.fetching_pp_done').format(done=d, failed=f)))

    def _fetch_pp_complete(self, system_name, result, quiet=False):
        """Update treeview row(s) for system_name with fetched PP data (runs on main thread)."""
        if result:
            pp_power = result.get('controlling_power', '')
            pp_state = result.get('power_state', '')
            pp_age = self._format_pp_age(result.get('updated_at')) if (pp_power or pp_state) else ''
            pp_age_suffix = f" ({pp_age})" if pp_age else ''
            if pp_power == '~none~':
                pp_str = (pp_state or t('common.pp_no_power')) + pp_age_suffix
            elif pp_power and pp_state:
                pp_str = f"{pp_power} / {pp_state}{pp_age_suffix}"
            else:
                pp_str = f"{pp_power}{pp_age_suffix}"
            for item in self.results_tree.get_children():
                vals = list(self.results_tree.item(item, 'values'))
                if vals and len(vals) > 11 and vals[2] == system_name:
                    vals[11] = pp_str
                    self.results_tree.item(item, values=vals)
            if not quiet:
                if pp_power == '~none~':
                    self.status_var.set(t('ring_finder.pp_fetch_no_power').format(system=system_name))
                else:
                    self.status_var.set(t('ring_finder.pp_fetch_success').format(system=system_name, power=pp_str))
        else:
            if not quiet:
                self.status_var.set(t('ring_finder.pp_fetch_none').format(system=system_name))

    def _update_reserve_from_spansh(self):
        """Update reserve levels for selected Local entries from Spansh - runs in background thread"""
        selection = self.results_tree.selection()
        if not selection:
            return

        # Collect unique systems from Local source with missing reserve
        systems_to_update = set()
        for item in selection:
            values = self.results_tree.item(item, 'values')
            if values and len(values) > 12:
                source = values[12]  # Source column is index 12
                reserve = values[7] if len(values) > 7 else ""  # Reserve column is index 7
                system_name = values[2] if len(values) > 2 else ""  # System column

                # Only process Local source with missing reserve (🗄️ = local database)
                if source and '🗄️' in str(source):
                    if not reserve or reserve in ['-', 'No data', '']:
                        if system_name:
                            systems_to_update.add(system_name)
        
        if not systems_to_update:
            centered_info_dialog(self.parent, t('ring_finder.update_reserve_title'), 
                               t('ring_finder.no_local_missing_reserve'))
            return
        
        # Run update in background thread
        self.status_var.set(f"Updating reserve levels for {len(systems_to_update)} system(s)...")
        threading.Thread(target=self._update_reserve_worker, args=(systems_to_update,), daemon=True).start()

    def _update_reserve_worker(self, systems_to_update):
        """Worker thread for updating reserve levels - fetches per-system Spansh data
        concurrently (same /api/bodies/search endpoint confirmed slow, ~24-25s/call, so
        a large system count would take far too long run sequentially)."""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        updated_count = 0
        systems_processed = 0

        with ThreadPoolExecutor(max_workers=min(len(systems_to_update), 10)) as executor:
            futures = {executor.submit(self._fetch_reserve_levels_for_system, name): name for name in systems_to_update}
            for future in as_completed(futures):
                system_name = futures[future]
                try:
                    reserve_data = future.result()
                    if reserve_data:
                        # Update database with bulk_update_reserve_levels
                        count = self.user_db.bulk_update_reserve_levels(system_name, reserve_data)
                        updated_count += count
                        systems_processed += 1
                except Exception as e:
                    log.error(f"[RESERVE UPDATE] Error updating {system_name}: {e}")

        # Update UI on main thread
        self.parent.after(0, lambda: self._update_reserve_complete(updated_count, systems_processed, len(systems_to_update)))

    def _update_reserve_complete(self, updated_count, systems_processed, total_systems):
        """Handle completion of reserve update (runs on main thread)"""
        # Show results
        if updated_count > 0:
            message = t('ring_finder.reserve_update_success').format(
                rings=updated_count, 
                systems=systems_processed
            )
            self.status_var.set(f"Updated {updated_count} rings in {systems_processed} systems")
            
            # Show dialog
            centered_info_dialog(self.parent, t('ring_finder.update_reserve_title'), message)
            
            # Refresh the current search to show updated data
            print("[RESERVE UPDATE] Triggering search refresh...")
            self.parent.after(100, lambda: self.search_hotspots(auto_refresh=True))
        else:
            message = t('ring_finder.reserve_update_none').format(systems=total_systems)
            centered_info_dialog(self.parent, t('ring_finder.update_reserve_title'), message)

    def _fetch_reserve_levels_for_system(self, system_name: str) -> dict:
        """Fetch reserve levels for all rings in a system from Spansh"""
        try:
            # Use the same API format as journal_parser
            payload = {
                "filters": {
                    "system_name": {"value": [system_name]},
                    "rings": {"value": [True]}
                },
                "sort": [{"distance": {"order": "asc"}}],
                "size": 50
            }
            
            response = tracked_request('spansh', requests.post,
                'https://spansh.co.uk/api/bodies/search',
                json=payload,
                headers={'Content-Type': 'application/json'},
                timeout=30
            )
            
            if response.status_code == 200:
                data = response.json()
                bodies = data.get('results', [])
                
                print(f"[RESERVE UPDATE] Spansh returned {len(bodies)} bodies for {system_name}")
                
                reserve_levels = {}
                for body in bodies:
                    reserve = body.get('reserve_level', '')
                    if reserve:  # Only process if reserve level exists
                        body_rings = body.get('rings', [])
                        for ring in body_rings:
                            ring_name = ring.get('name', '')
                            if ring_name:
                                # Store with just the ring part (without system prefix)
                                if ring_name.startswith(system_name):
                                    ring_name = ring_name[len(system_name):].strip()
                                
                                print(f"[RESERVE UPDATE] Found: {ring_name} = {reserve}")
                                reserve_levels[ring_name] = reserve
                
                print(f"[RESERVE UPDATE] Total reserve levels found: {len(reserve_levels)}")
                return reserve_levels
            else:
                print(f"[RESERVE UPDATE] Spansh API returned status {response.status_code}")
                return {}
                
        except Exception as e:
            log.error(f"[RESERVE UPDATE] Error fetching from Spansh: {e}")
            import traceback
            traceback.print_exc()
            return {}
