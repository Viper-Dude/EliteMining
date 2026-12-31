"""Preference handlers for tooltips, stay on top, auto features, API upload, journal and screenshot folders, and text/cargo overlays (moved from main.py)."""

import json
import logging
import os
import threading
import time
import tkinter as tk
from path_utils import detect_journal_dir
from tkinter import filedialog, messagebox

from config import _load_cfg, _save_cfg
from localization import t
from overlays import _find_game_window_rect
from ui.tooltip import ToolTip

log = logging.getLogger("EliteMining")


class PreferencesMixin:
    # ---------- Tooltip preference handling ----------
    def _load_tooltip_preference(self) -> None:
        """Load tooltip enabled state from config"""
        cfg = _load_cfg()
        enabled = cfg.get("tooltips_enabled", True)  # Default to enabled
        self.tooltips_enabled.set(1 if enabled else 0)
        ToolTip.set_enabled(enabled)

    def _save_tooltip_preference(self) -> None:
        """Save tooltip enabled state to config"""
        from config import update_config_value
        update_config_value("tooltips_enabled", bool(self.tooltips_enabled.get()))
    
    def _save_import_prompt_preference(self) -> None:
        """Save import prompt preference to config"""
        from config import update_config_value
        update_config_value("ask_import_on_path_change", bool(self.ask_import_on_path_change.get()))

    def _on_tooltip_toggle(self, *args) -> None:
        """Called when tooltip checkbox is toggled"""
        enabled = bool(self.tooltips_enabled.get())
        ToolTip.set_enabled(enabled)
        self._save_tooltip_preference()

    def _on_main_announcement_toggle(self, *args) -> None:
        """Called when main announcement toggle is changed"""
        # Save the preference
        from config import update_config_value
        update_config_value("main_announcement_enabled", bool(self.main_announcement_enabled.get()))
        
        # The prospector panel will automatically respond to changes through the shared variable
        # No need to explicitly call anything since it's using the same IntVar reference

    def _load_main_announcement_preference(self) -> None:
        """Load main announcement toggle state from config"""
        cfg = _load_cfg()
        enabled = cfg.get("main_announcement_enabled", True)  # Default to enabled
        self.main_announcement_enabled.set(1 if enabled else 0)

    # ---------- Stay on top preference handling ----------
    def _load_stay_on_top_preference(self) -> None:
        """Load stay on top state from config"""
        cfg = _load_cfg()
        enabled = cfg.get("stay_on_top", False)  # Default to disabled
        self.stay_on_top.set(1 if enabled else 0)
        # Don't apply immediately - will be applied after window is fully created
        # (See _apply_stay_on_top_after_init called in main())
    
    def _apply_stay_on_top_after_init(self) -> None:
        """Apply stay-on-top setting after window is fully initialized"""
        try:
            enabled = bool(self.stay_on_top.get())
            self.wm_attributes("-topmost", enabled)
            if enabled:
                print("[STAY ON TOP] Applied at startup: enabled")
        except Exception as e:
            log.error(f"[STAY ON TOP] Failed to apply at startup: {e}")

    def _save_stay_on_top_preference(self) -> None:
        """Save stay on top state to config"""
        from config import update_config_value
        update_config_value("stay_on_top", bool(self.stay_on_top.get()))

    def _on_stay_on_top_toggle(self, *args) -> None:
        """Called when stay on top checkbox is toggled"""
        enabled = bool(self.stay_on_top.get())
        try:
            self.wm_attributes("-topmost", enabled)
            # Bring window to front without stealing focus (doesn't work perfectly with all apps)
            if enabled:
                self.lift()
                # Don't use focus_force() - it steals focus from the game
            self._save_stay_on_top_preference()
            self._set_status(f"Stay on top {'enabled' if enabled else 'disabled'}")
        except Exception as e:
            log.error(f"Error setting stay on top: {e}")
            self._set_status("Error changing stay on top setting")
    
    def _load_auto_scan_preference(self) -> None:
        """Load auto-scan journals preference from config"""
        cfg = _load_cfg()
        enabled = cfg.get("auto_scan_journals", True)  # Default to enabled
        self.auto_scan_journals.set(1 if enabled else 0)
        print(f"Loaded auto-scan preference: {enabled}")
    
    def _save_auto_scan_preference(self) -> None:
        """Save auto-scan journals preference to config"""
        from config import update_config_value
        update_config_value("auto_scan_journals", bool(self.auto_scan_journals.get()))
        print(f"Saved auto-scan preference: {bool(self.auto_scan_journals.get())}")
    
    def _on_auto_scan_toggle(self, *args) -> None:
        """Called when auto-scan checkbox is toggled"""
        enabled = bool(self.auto_scan_journals.get())
        self._save_auto_scan_preference()
        self._set_status(f"Auto-scan on startup {'enabled' if enabled else 'disabled'}")
    
    def _load_auto_search_preference(self) -> None:
        """Load auto-search hotspots preference from Variables folder (syncs with ring_finder)"""
        try:
            import os
            vars_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Variables")
            auto_search_file = os.path.join(vars_dir, "autoSearch.txt")
            if os.path.exists(auto_search_file):
                with open(auto_search_file, 'r') as f:
                    content = f.read().strip()
                    self.auto_search_enabled.set(content == "1")
                    print(f"Loaded auto-search preference: {content == '1'}")
                    return
        except Exception as e:
            pass
        self.auto_search_enabled.set(False)
        print(f"Loaded auto-search preference: False (default)")
    
    def _record_ui_activity(self, event=None) -> None:
        # Overlays sit over the game as app windows; cursor movement there while
        # the game has focus is not app use and must not block auto switching.
        try:
            if self.focus_get() is None:
                return
        except (KeyError, tk.TclError):
            pass
        self._last_ui_activity = time.monotonic()

    def _can_auto_switch_tabs(self) -> bool:
        if not self.auto_switch_tabs.get():
            return False
        idle = time.monotonic() - self._last_ui_activity
        if idle < 10:
            log.info(f"[AUTO-TAB] Skipped: app used {idle:.0f}s ago (needs 10s idle)")
            return False
        if self.grab_current() is not None:
            log.info("[AUTO-TAB] Skipped: a dialog is open")
            return False
        controls = [getattr(self, name, None) for name in (
            '_marketplace_search_control', '_trade_search_control',
            '_systems_search_control', '_traders_search_control')]
        controls.append(getattr(getattr(self, 'multi_mineral_tab', None), '_search_control', None))
        if any(control is not None and control.running for control in controls):
            log.info("[AUTO-TAB] Skipped: a search is running")
            return False
        if getattr(getattr(self, 'ring_finder', None), '_search_in_progress', False):
            log.info("[AUTO-TAB] Skipped: a Hotspots Finder search is running")
            return False
        return True

    def _load_auto_switch_tabs_preference(self) -> None:
        """Load auto-switch tabs preference from config"""
        cfg = _load_cfg()
        enabled = cfg.get("auto_switch_tabs", True)  # Default to enabled
        self.auto_switch_tabs.set(1 if enabled else 0)
        print(f"Loaded auto-switch tabs preference: {enabled}")
    
    def _save_auto_switch_tabs_preference(self) -> None:
        """Save auto-switch tabs preference to config"""
        from config import update_config_value
        update_config_value("auto_switch_tabs", bool(self.auto_switch_tabs.get()))
        print(f"Saved auto-switch tabs preference: {bool(self.auto_switch_tabs.get())}")
    
    def _on_auto_switch_tabs_toggle(self, *args) -> None:
        """Called when auto-switch tabs checkbox is toggled"""
        enabled = bool(self.auto_switch_tabs.get())
        self._save_auto_switch_tabs_preference()
        self._set_status(f"Auto-switch tabs on ring entry/exit {'enabled' if enabled else 'disabled'}")
        
        # Sync with Ring Finder checkbox if it exists
        if hasattr(self, 'ring_finder') and self.ring_finder:
            if hasattr(self.ring_finder, 'auto_switch_tabs_var'):
                self.ring_finder.auto_switch_tabs_var.set(enabled)
    
    def _on_auto_prices_overlay_toggle(self, *args) -> None:
        """Save Auto Prices overlay preference and sync the Ring Finder checkbox"""
        from config import update_config_value
        enabled = bool(self.auto_prices_overlay.get())
        update_config_value("auto_prices_overlay", enabled)
        ring_finder = getattr(self, 'ring_finder', None)
        if ring_finder and hasattr(ring_finder, 'prices_overlay_var') and ring_finder.prices_overlay_var.get() != enabled:
            ring_finder.prices_overlay_var.set(enabled)

    def _on_auto_prices_overlay_duration_change(self, *args) -> None:
        """Save how long the Auto Prices overlay stays on screen"""
        from config import update_config_value
        duration = int(self.auto_prices_overlay_duration.get())
        update_config_value("auto_prices_overlay_duration", duration)

        # Show a preview message if overlay is enabled to test duration
        if self.text_overlay.overlay_enabled:
            self.text_overlay.show_message(t('settings.auto_prices_duration_preview').format(seconds=duration),
                                           duration_ms=duration * 1000, ignore_sc_hide=True)

    def switch_to_tab(self, tab_name: str) -> None:
        """Switch to a main tab by its key in self._main_tabs (e.g. 'route', 'system_finder')."""
        try:
            frame = getattr(self, '_main_tabs', {}).get(tab_name)
            if frame is not None:
                self.notebook.select(frame)
                log.info(f"[AUTO-TAB] Switched to tab: {tab_name}")
        except Exception as e:
            log.error(f"[AUTO-TAB] Error switching to tab {tab_name}: {e}")
    
    def _load_auto_start_preference(self) -> None:
        """Load auto-start session preference from config"""
        cfg = _load_cfg()
        enabled = cfg.get("auto_start_session", False)  # Default to disabled
        self.auto_start_session.set(1 if enabled else 0)
        print(f"Loaded auto-start session preference: {enabled}")
    
    def _save_auto_start_preference(self) -> None:
        """Save auto-start session preference to config"""
        from config import update_config_value
        update_config_value("auto_start_session", bool(self.auto_start_session.get()))
        print(f"Saved auto-start session preference: {bool(self.auto_start_session.get())}")
    
    def _on_auto_start_toggle(self, *args) -> None:
        """Called when auto-start session checkbox is toggled"""
        enabled = bool(self.auto_start_session.get())
        self._save_auto_start_preference()
        # Auto-start is now handled exclusively by prospector panel via txt files
        # No need to sync from config.json
        
        self._set_status(f"Auto-start session setting handled by prospector panel")

    def _load_prompt_on_full_preference(self) -> None:
        """Load prompt on cargo full preference from config"""
        cfg = _load_cfg()
        enabled = cfg.get("prompt_on_cargo_full", False)  # Default to disabled
        self.prompt_on_cargo_full.set(1 if enabled else 0)
        print(f"Loaded prompt on cargo full preference: {enabled}")
    
    def _save_prompt_on_full_preference(self) -> None:
        """Save prompt on cargo full preference to config"""
        from config import update_config_value
        update_config_value("prompt_on_cargo_full", bool(self.prompt_on_cargo_full.get()))
        print(f"Saved prompt on cargo full preference: {bool(self.prompt_on_cargo_full.get())}")
    
    def _on_prompt_on_full_toggle(self, *args) -> None:
        """Called when prompt on cargo full checkbox is toggled"""
        enabled = bool(self.prompt_on_cargo_full.get())
        self._save_prompt_on_full_preference()
        # Prompt-when-full is now handled exclusively by prospector panel via txt files
        # No need for main.py to interfere with this setting
        
        self._set_status(f"Prompt-when-full setting handled by prospector panel")
    
    def _on_eddn_send_toggle(self) -> None:
        """Called when EDDN send checkbox is toggled"""
        enabled = bool(self.eddn_send_enabled.get())
        from config import update_config_value
        update_config_value("eddn_send_enabled", enabled)
        if hasattr(self, 'eddn_sender'):
            self.eddn_sender.set_enabled(enabled)
            status_msg = "EDDN sharing enabled - Contributing to community" if enabled else "EDDN sharing disabled"
            self._set_status(status_msg)
            print(f"[OK] {status_msg}")
    
    def _on_api_upload_toggle(self) -> None:
        """Called when API upload checkbox is toggled"""
        enabled = bool(self.api_upload_enabled.get())
        from config import save_api_upload_enabled
        save_api_upload_enabled(enabled)
        self._update_api_status()
        status_msg = "API upload enabled" if enabled else "API upload disabled"
        self._set_status(status_msg)
    
    def _save_api_settings(self) -> None:
        """Save API upload settings to config"""
        from config import save_api_upload_settings
        try:
            settings = {
                "enabled": bool(self.api_upload_enabled.get()),
                "endpoint_url": self.api_endpoint_url.get().strip(),
                "api_key": self.api_key.get().strip(),
                "cmdr_name": self.api_cmdr_name.get().strip()
            }
            save_api_upload_settings(settings)
            self._update_api_status()
            from app_utils import centered_message
            centered_message(self, "Saved", "API upload settings saved successfully!")
        except ValueError as e:
            messagebox.showerror("Error", str(e))
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save settings: {e}")
    
    def _test_api_connection(self) -> None:
        """Test connection to API server without blocking Tk."""
        if getattr(self, '_api_test_in_progress', False):
            return
        from api_uploader import APIUploader
        try:
            self._save_api_settings()
            uploader = APIUploader()
        except Exception as e:
            self._finish_api_connection_test(f"Error: {e}")
            return

        self._api_test_in_progress = True

        def worker():
            try:
                success, message = uploader.test_connection()
                result = f"{'✓' if success else '✗'} {message}"
            except Exception as e:
                result = f"Error: {e}"
            if not getattr(self, '_network_closing', False):
                try:
                    self.after(0, self._finish_api_connection_test, result)
                except (RuntimeError, tk.TclError):
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _finish_api_connection_test(self, message):
        self._api_test_in_progress = False
        if not getattr(self, '_network_closing', False) and self.winfo_exists():
            from app_utils import centered_message
            centered_message(self, "Connection Test", message)

    def _bulk_upload_api_data(self) -> None:
        """Bulk upload all sessions and hotspots"""
        if not self.api_upload_enabled.get():
            messagebox.showwarning("Upload Disabled", "Please enable API upload first.")
            return
        
        # Confirm action
        from app_utils import centered_askyesno
        result = centered_askyesno(self, "Bulk Upload",
                                   "This will upload all mining sessions and hotspots to the server.\n\n"
                                   "This may take several minutes depending on your data.\n\n"
                                   "Continue?")
        
        if not result:
            return
        
        # TODO: Implement bulk upload in Phase 5
        # For now, show a placeholder
        from app_utils import centered_message
        centered_message(self, "Coming Soon",
                         "Bulk upload functionality will be implemented in Phase 5.\n\n"
                         "For now, new sessions will be uploaded automatically when you end a mining session.")
    
    def _update_api_status(self) -> None:
        """Update API status label"""
        if hasattr(self, 'api_status_label'):
            from config import load_api_upload_settings
            settings = load_api_upload_settings()
            
            if settings["enabled"]:
                # Check if configured
                if settings["api_key"] and settings["cmdr_name"]:
                    self.api_status_label.configure(
                        text="✓ API upload enabled and configured",
                        fg="#00ff00"
                    )
                else:
                    self.api_status_label.configure(
                        text="⚠ API upload enabled but not configured (add CMDR name and API key)",
                        fg="#ffaa00"
                    )
            else:
                self.api_status_label.configure(
                    text="API upload disabled",
                    fg="gray"
                )
    
    def _on_journal_file_change(self, file_path: str):
        """Called when a file in journal directory changes"""
        file_name = os.path.basename(file_path).lower()
        log.debug(f"File watcher triggered for: {file_name}")
        
        # NavRoute.json changed = check if route cleared
        if file_name == 'navroute.json':
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    navroute_data = json.load(f)
                    route = navroute_data.get('Route', [])
                    if len(route) == 0:
                        # Empty route = cleared
                        self._write_jumps_left(0)
                        print("[jumpsleft] NavRoute cleared (empty), set to 0")
                    else:
                        # Route has systems - will be updated by FSDTarget event
                        print(f"[jumpsleft] NavRoute updated ({len(route)} systems)")
            except json.JSONDecodeError:
                # Game truncates the file before rewriting it; the next change event has the real data
                pass
            except Exception as e:
                log.error(f"Error reading NavRoute.json: {e}")
            return
        
        # Process Market.json for EDDN sending
        if file_name == 'market.json' and hasattr(self, 'market_handler'):
            self.market_handler.process_market_file(file_path)
        

    # ---------- Journal folder preference handling ----------
    def _rewatch_journal_dir(self, old_dir, new_dir):
        """Move the Market.json/NavRoute.json watch to a newly selected journal folder"""
        try:
            from file_watcher import get_file_watcher
            watcher = get_file_watcher()
            if old_dir:
                watcher.remove_watch(old_dir)
            if new_dir and os.path.isdir(new_dir):
                watcher.add_watch(new_dir, self._on_journal_file_change)
                self.cargo_monitor.backfill_carrier_names(self.eddn_listener.database_path, new_dir)
                import asteroid_log
                asteroid_log.set_folder(new_dir)
        except Exception as e:
            log.error(f"Could not move journal folder watch: {e}")

    def _change_journal_dir(self) -> None:
        """Change the Elite Dangerous journal folder"""
        from tkinter import filedialog
    # import os removed (already imported globally)
        
        # Get current directory from prospector panel if available
        current_dir = None
        if hasattr(self, 'prospector_panel') and hasattr(self.prospector_panel, 'journal_dir'):
            current_dir = self.prospector_panel.journal_dir
        
        sel = filedialog.askdirectory(
            title="Select Elite Dangerous Journal folder",
            initialdir=current_dir or os.path.expanduser("~")
        )
        
        if sel and os.path.isdir(sel):
            # Update prospector panel if it exists
            if hasattr(self, 'prospector_panel'):
                self.prospector_panel.journal_dir = sel
                self.prospector_panel._journal_attached = False
            
            # Update cargo_monitor to keep them synchronized
            if hasattr(self, 'cargo_monitor'):
                self.cargo_monitor.journal_dir = sel
                # Update dependent paths in cargo_monitor
                self.cargo_monitor.cargo_json_path = os.path.join(sel, "Cargo.json")
                self.cargo_monitor.status_json_path = os.path.join(sel, "Status.json")
            
            self._rewatch_journal_dir(current_dir, sel)

            # Save to config.json so it persists across restarts
            from config import update_config_value
            update_config_value("journal_dir", sel)
            
            # Update the UI label
            if hasattr(self, 'journal_lbl'):
                self.journal_lbl.config(text=self._short_journal_path(sel))
            
            self._set_status("Journal folder updated and saved.")
            
            # Show import prompt (if not disabled)
            self._show_journal_import_prompt(sel)

    @staticmethod
    def _short_journal_path(path: str, limit: int = 70) -> str:
        """Drive and last folders of a long path, so the Change and Import buttons stay in view."""
        if len(path) <= limit:
            return path
        parts = path.replace('\\', '/').split('/')
        head, tail = parts[0], parts[-1]
        for part in reversed(parts[1:-1]):
            if len(f"{head}/…/{part}/{tail}") > limit:
                break
            tail = f"{part}/{tail}"
        return f"{head}/…/{tail}"

    def _update_journal_label(self) -> None:
        """Update the journal folder label in Interface Options"""
        if hasattr(self, 'journal_lbl') and hasattr(self, 'prospector_panel'):
            journal_dir = getattr(self.prospector_panel, 'journal_dir', None)
            
            if journal_dir and os.path.exists(journal_dir):
                # Show the full path
                self.journal_lbl.config(text=self._short_journal_path(journal_dir), fg="#ffffff")
            else:
                self.journal_lbl.config(text="(not set)", fg="gray")
                
    def _set_default_journal_folder(self) -> None:
        """Set the default Elite Dangerous journal folder if it exists"""
        if hasattr(self, 'prospector_panel'):
            # Check common Elite Dangerous journal locations
            possible_dirs = [
                detect_journal_dir(),
                os.path.join(os.path.expanduser("~"), "Documents", "Frontier Developments", "Elite Dangerous")
            ]
            
            # Check if no journal dir is already set
            current_dir = getattr(self.prospector_panel, 'journal_dir', None)
            
            if not current_dir:
                # Try to find the default directory
                for default_dir in possible_dirs:
                    if default_dir and os.path.exists(default_dir):
                        self.prospector_panel.journal_dir = default_dir
                        
                        # Also update cargo_monitor if it exists
                        if hasattr(self, 'cargo_monitor'):
                            self.cargo_monitor.journal_dir = default_dir
                            self.cargo_monitor.cargo_json_path = os.path.join(default_dir, "Cargo.json")
                            self.cargo_monitor.status_json_path = os.path.join(default_dir, "Status.json")
                        
                        self._rewatch_journal_dir(None, default_dir)

                        # Save to config
                        from config import update_config_value
                        update_config_value("journal_dir", default_dir)
                        break
                        
            # Always update the label after checking/setting
            self._update_journal_label()
            
    def _change_screenshots_folder(self) -> None:
        """Change the default screenshots folder"""
        try:
            # Start from current folder if set, otherwise use Pictures
            current_folder = self.screenshots_folder_path.get() or os.path.join(os.path.expanduser("~"), "Pictures")
            if not os.path.isdir(current_folder):
                current_folder = os.path.expanduser("~")
                
            folder = filedialog.askdirectory(
                title="Select Default Screenshots folder",
                initialdir=current_folder
            )
            
            if folder:
                self.screenshots_folder_path.set(folder)
                # Update the label text to match new path
                if hasattr(self, 'screenshots_folder_lbl'):
                    self.screenshots_folder_lbl.config(text=folder)
                
                # Save to config
                cfg = _load_cfg()
                cfg['screenshots_folder'] = folder
                _save_cfg(cfg)
                
                self._set_status("Screenshots folder updated.")
            
        except Exception as e:
            messagebox.showerror("Error", f"Error updating screenshots folder: {e}")

    # ---------- Text overlay preference handling ----------
    def _load_text_overlay_preference(self) -> None:
        """Load text overlay enabled state and transparency from config"""
        cfg = _load_cfg()
        enabled = cfg.get("text_overlay_enabled", True)  # Default to enabled
        transparency = cfg.get("text_overlay_transparency", 90)  # Default to 90%
        color = cfg.get("text_overlay_color", "White")  # Default to white
        size = cfg.get("text_overlay_size", "Normal")  # Default to normal size
        duration = cfg.get("text_overlay_duration", 7)  # Default to 7 seconds
        overlay_mode = cfg.get("overlay_mode", "enhanced")  # Default to enhanced mode
        show_all = cfg.get("prospector_show_all", False)  # Default to threshold only
        
        self.text_overlay_enabled.set(1 if enabled else 0)
        self.text_overlay_transparency.set(transparency)
        self.text_overlay_color.set(color)
        self.text_overlay_size.set(size)
        self.text_overlay_duration.set(duration)
        self.overlay_mode.set(overlay_mode)
        self.prospector_show_all.set(1 if show_all else 0)
        
        self.text_overlay.set_enabled(enabled)
        self.text_overlay.set_transparency(transparency)
        # Set color after transparency to ensure proper brightness calculation
        color_hex = self.color_options.get(color, "#FFFFFF")
        self.text_overlay.set_color(color_hex)
        # Position is always upper left
        self.text_overlay.set_position("upper_left")
        # Set font size
        size_value = self.size_options.get(size, 14)
        self.text_overlay.set_font_size(size_value)
        # Set display duration
        self.text_overlay.set_display_duration(duration)

        # Sync cargo text overlay with same visual settings
        self.cargo_text_overlay.set_transparency(transparency)
        self.cargo_text_overlay.set_color(color_hex)
        self.cargo_text_overlay.set_font_size(size_value)

    def _save_text_overlay_preference(self) -> None:
        """Save text overlay enabled state, transparency, color, and settings to config"""
        from config import update_config_values
        updates = {
            "text_overlay_enabled": bool(self.text_overlay_enabled.get()),
            "text_overlay_transparency": int(self.text_overlay_transparency.get()),
            "text_overlay_color": str(self.text_overlay_color.get()),
            "text_overlay_size": str(self.text_overlay_size.get()),
            "text_overlay_duration": int(self.text_overlay_duration.get()),
            "overlay_mode": str(self.overlay_mode.get()),
            "prospector_show_all": bool(self.prospector_show_all.get())
        }
        update_config_values(updates)

    def _load_vr_window_preference(self) -> None:
        cfg = _load_cfg()
        self.vr_window_enabled.set(bool(cfg.get("vr_window_enabled", False)))
        self.vr_window_text_size.set(cfg.get("vr_window_text_size", "Normal"))

    def _save_vr_window_preference(self) -> None:
        from config import update_config_values
        update_config_values({
            "vr_window_enabled": bool(self.vr_window_enabled.get()),
            "vr_window_text_size": str(self.vr_window_text_size.get()),
        })

    def _on_vr_window_toggle(self, *args) -> None:
        self._save_vr_window_preference()
        self.vr_window.apply()
        self._apply_overlay_enabled_state()

    def _on_vr_window_text_size_change(self, *args) -> None:
        self._save_vr_window_preference()
        self.vr_window.set_text_size()

    def _refresh_auto_prices_settings(self) -> None:
        """Show the Ring Finder's Auto Prices values; Auto Prices needs Auto-Search."""
        ring_finder = getattr(self, 'ring_finder', None)
        if not ring_finder:
            return
        self.settings_auto_prices.set(ring_finder.prefetch_prices_var.get())
        self.settings_prices_return.set(ring_finder.prices_return_var.get())
        enabled = bool(ring_finder.auto_search_var.get())
        self._settings_auto_prices_cb.config(state="normal" if enabled else "disabled",
                                             fg="#ffffff" if enabled else "#666666")

    def _apply_overlay_enabled_state(self) -> None:
        """Grey out or restore all overlay sub-controls based on the master toggle state."""
        enabled = bool(self.text_overlay_enabled.get())
        state = "normal" if enabled else "disabled"
        fg = "#ffffff" if enabled else "#666666"

        for cb in getattr(self, '_overlay_mode_cbs', []):
            cb.config(state=state, fg=fg)

        if hasattr(self, '_mining_session_cb'):
            self._mining_session_cb.config(state=state, fg=fg)

        self._apply_cargo_line_state()

        if hasattr(self, '_auto_prices_overlay_cb'):
            self._auto_prices_overlay_cb.config(state=state, fg=fg)
        if hasattr(self, '_auto_prices_in_system_cb'):
            # The VR window follows this option too, and works with the text overlay off
            in_system = enabled or bool(self.vr_window_enabled.get())
            self._auto_prices_in_system_cb.config(state="normal" if in_system else "disabled",
                                                  fg="#ffffff" if in_system else "#666666")

        if hasattr(self, '_sc_checkbox'):
            if not enabled:
                self._sc_checkbox.config(state="disabled", fg="#666666")
            elif self.overlay_only_mining_session.get():
                self._sc_checkbox.config(state="disabled", fg="#666666")
            else:
                self._sc_checkbox.config(state="normal", fg="#ffffff")

        if hasattr(self, 'transparency_scale'):
            self.transparency_scale.config(state=state)
        if hasattr(self, 'duration_scale'):
            self.duration_scale.config(state=state)
        if hasattr(self, 'color_menu'):
            self.color_menu.config(state=state)
        if hasattr(self, 'size_combo'):
            self.size_combo.config(state="normal" if enabled else "disabled")

    def _apply_cargo_line_state(self) -> None:
        """The cargo line options need the VR window, or both the text overlay and the cargo overlay."""
        enabled = bool(self.vr_window_enabled.get()) or (
            bool(self.text_overlay_enabled.get()) and bool(self.cargo_show_in_overlay.get()))
        for widget in getattr(self, '_cargo_line_widgets', []):
            widget.config(state="normal" if enabled else "disabled", fg="#ffffff" if enabled else "#666666")

    def _on_text_overlay_toggle(self, *args) -> None:
        """Called when text overlay checkbox is toggled (master toggle for all overlays)"""
        enabled = bool(self.text_overlay_enabled.get())
        self.text_overlay.set_enabled(enabled)
        # Master toggle: also hide cargo overlay when text overlay is disabled
        if not enabled and hasattr(self, 'cargo_text_overlay'):
            self.cargo_text_overlay.set_enabled(False)
        elif enabled and hasattr(self, 'cargo_text_overlay') and self.cargo_show_in_overlay.get():
            self.cargo_text_overlay.set_enabled(True)
            self.cargo_text_overlay.reinstate()
            self.cargo_text_overlay.update_cargo(self.cargo_monitor)
        self._apply_overlay_enabled_state()
        self._save_text_overlay_preference()
        
    def _on_transparency_change(self, *args) -> None:
        """Called when brightness slider is changed"""
        transparency = int(self.text_overlay_transparency.get())
        self.text_overlay.set_transparency(transparency)
        self.cargo_text_overlay.set_transparency(transparency)
        self._save_text_overlay_preference()
        
        # Show a preview message if overlay is enabled to test brightness
        if self.text_overlay.overlay_enabled:
            self.text_overlay.show_message(f"Text Brightness: {transparency}%")

    def _on_color_change(self, *args) -> None:
        """Called when color selection is changed"""
        color_name = self.text_overlay_color.get()
        color_hex = self.color_options.get(color_name, "#FFFFFF")
        self.text_overlay.set_color(color_hex)
        self.cargo_text_overlay.set_color(color_hex)
        self._save_text_overlay_preference()
        
        # Update the option menu button to show the selected color
        self._update_color_menu_display()
        
        # Show a preview message if overlay is enabled to test color
        if self.text_overlay.overlay_enabled:
            self.text_overlay.show_message(f"Color: {color_name}")

    def _on_size_change(self, *args) -> None:
        """Called when text size selection is changed"""
        size_name = self.text_overlay_size.get()
        size_value = self.size_options.get(size_name, 12)
        self.text_overlay.set_font_size(size_value)
        self.cargo_text_overlay.set_font_size(size_value)
        self._save_text_overlay_preference()
        
        # Show a preview message if overlay is enabled to test size
        if self.text_overlay.overlay_enabled:
            self.text_overlay.show_message(f"Text Size: {size_name}")

    def _on_duration_change(self, *args) -> None:
        """Called when display duration slider is changed"""
        duration = int(self.text_overlay_duration.get())
        self.text_overlay.set_display_duration(duration)
        self._save_text_overlay_preference()
        
        # Show a preview message if overlay is enabled to test duration
        if self.text_overlay.overlay_enabled:
            self.text_overlay.show_message(f"Display Duration: {duration} seconds - This message will stay for {duration} seconds!")

    def _on_overlay_mode_change(self, *args) -> None:
        """Called when overlay mode (standard/enhanced) is changed"""
        mode = self.overlay_mode.get()
        self._save_text_overlay_preference()
        
        # Show a preview message if overlay is enabled
        if self.text_overlay.overlay_enabled:
            mode_name = "Enhanced Prospector" if mode == "enhanced" else "Standard Text"
            self.text_overlay.show_message(f"Overlay Mode: {mode_name}")

    def _on_show_all_change(self, *args) -> None:
        """Called when show all materials checkbox is changed"""
        show_all = bool(self.prospector_show_all.get())
        self._save_text_overlay_preference()
        
        # Show a preview message if overlay is enabled
        if self.text_overlay.overlay_enabled:
            filter_mode = "All Materials" if show_all else "Threshold Only"
            self.text_overlay.show_message(f"Prospector Filter: {filter_mode}")

    def _update_color_menu_display(self):
        """Redraw the colour swatches so the selected colour is ringed"""
        try:
            self.color_menu.refresh()
        except Exception as e:
            log.error(f"Error updating color menu display: {e}")

    # ---------- Cargo Monitor Methods ----------
    def _load_cargo_preferences(self) -> None:
        """Load cargo monitor preferences from config"""
        cfg = _load_cfg()
        self.cargo_max_capacity.set(cfg.get("cargo_max_capacity", 200))
        self.cargo_show_in_overlay.set(cfg.get("cargo_show_in_overlay", True))
        self.overlay_only_game_focused.set(cfg.get("overlay_only_game_focused", True))
        self.cargo_overlay_show_value.set(cfg.get("cargo_overlay_show_value", True))
        self.cargo_overlay_show_eta.set(cfg.get("cargo_overlay_show_eta", True))
        self.hide_overlays_in_supercruise.set(cfg.get("hide_overlays_in_supercruise", False))
        self.overlay_only_mining_session.set(cfg.get("overlay_only_mining_session", False))
        # Same rule as the checkbox: "Only during Mining Session" switches "Hide in Supercruise" off
        if self.overlay_only_mining_session.get():
            self.hide_overlays_in_supercruise.set(False)
        # Apply saved cargo overlay state
        self.cargo_text_overlay.set_enabled(cfg.get("cargo_show_in_overlay", True))
    
    def _save_cargo_preferences(self) -> None:
        """Save cargo monitor preferences to config"""
        from config import update_config_values
        updates = {
            "cargo_max_capacity": int(self.cargo_max_capacity.get()),
            "cargo_show_in_overlay": bool(self.cargo_show_in_overlay.get()),
            "overlay_only_game_focused": bool(self.overlay_only_game_focused.get()),
            "cargo_overlay_show_value": bool(self.cargo_overlay_show_value.get()),
            "cargo_overlay_show_eta": bool(self.cargo_overlay_show_eta.get()),
            "hide_overlays_in_supercruise": bool(self.hide_overlays_in_supercruise.get()),
            "overlay_only_mining_session": bool(self.overlay_only_mining_session.get())
        }
        update_config_values(updates)

    def _on_cargo_capacity_change(self, *args) -> None:
        """Called when cargo capacity is changed manually in UI"""
        capacity = int(self.cargo_max_capacity.get())
        self.cargo_monitor.set_max_cargo(capacity)
        self._save_cargo_preferences()
    
    def _on_cargo_capacity_detected(self, detected_capacity: int) -> None:
        """Called when CargoMonitor detects cargo capacity from Elite Dangerous"""
        if not hasattr(self, 'cargo_max_capacity'):
            # The startup scan runs before the capacity setting exists; it is applied after the
            # preferences load. Not after(0): splash update() would re-run it forever.
            self._pending_detected_capacity = detected_capacity
            return
        current_capacity = int(self.cargo_max_capacity.get())
        if detected_capacity != current_capacity and detected_capacity > 0:
            # Update the UI setting to match the detected capacity
            self.cargo_max_capacity.set(detected_capacity)
            # Save the detected capacity to config
            self._save_cargo_preferences()
            log.info(f"Auto-updated cargo capacity: {current_capacity}t -> {detected_capacity}t")
    
    def _on_cargo_overlay_toggle(self, *args) -> None:
        """Called when cargo monitor overlay checkbox is toggled"""
        enabled = bool(self.cargo_show_in_overlay.get()) and bool(self.text_overlay_enabled.get())
        self.cargo_text_overlay.set_enabled(enabled)
        if enabled:
            self.cargo_text_overlay.reinstate()
            self.cargo_text_overlay.update_cargo(self.cargo_monitor)
        self._apply_cargo_line_state()
        self._save_cargo_preferences()

    def _reapply_cargo_overlay_state(self) -> None:
        """Safety net: re-apply cargo overlay enabled state after full startup.
        Guards against race conditions on first launch after an update where
        the overlay ends up hidden despite being enabled in settings."""
        try:
            if not hasattr(self, 'cargo_text_overlay') or not hasattr(self, 'cargo_show_in_overlay'):
                return
            if _find_game_window_rect() is None:
                return
            if self.cargo_show_in_overlay.get() and self.text_overlay_enabled.get():
                # Don't restore if session-only mode and no session is active
                if self.overlay_only_mining_session.get():
                    session_active = hasattr(self, 'prospector_panel') and self.prospector_panel and getattr(self.prospector_panel, 'session_active', False)
                    if not session_active:
                        return
                self.cargo_text_overlay.set_enabled(True)
                self.cargo_text_overlay.update_cargo(self.cargo_monitor)
        except Exception:
            log.exception("[OVERLAY] re-applying the cargo overlay state failed")
