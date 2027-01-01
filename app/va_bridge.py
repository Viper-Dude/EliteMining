"""VoiceAttack bridge: Variables and command-file watchers, VA commands, Variables writes, sound events, toggles, fire groups, timers and thrust (moved from main.py)."""

import logging
import os
import sys
from typing import Dict, Optional

import announcer
from app_utils import get_app_data_dir, get_variables_dir
from config import _load_cfg
from core.constants import NATO, SOUND_EVENT_CATEGORIES, TIMERS, TOGGLES, VA_VARS
from localization import t
from ui.dialogs import centered_yesno_dialog
from ui.stepper import Stepper
from ui.themed_slider import slider_colors

log = logging.getLogger("EliteMining")


def _atomic_write_text(path: str, text: str) -> None:
    """
    Write small text files atomically so VoiceAttack never reads partial content.
    """
    try:
        folder = os.path.dirname(path) or "."
        os.makedirs(folder, exist_ok=True)
        tmp_path = path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(text)
        # On Windows, replace is atomic for same-volume paths (Python 3.8+).
        os.replace(tmp_path, path)
    except PermissionError:
        # File likely locked by VoiceAttack - direct write as fallback
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        except Exception:
            pass
        # Clean up temp file if it exists
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
    except Exception as e:
        try:
            # Best effort fallback (non-atomic)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        except Exception:
            pass
        # Clean up temp file if it exists
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        log.exception("Atomic write failed for %s: %s", path, e)


class VoiceAttackBridgeMixin:
    # "Repeat results" and the option numbers belong to the last search started: Sell My Hold's, or Nearest's
    sell_options_latest = False

    # =========================================================================
    # VoiceAttack Variables Folder Watcher
    # =========================================================================
    def _start_variables_watcher(self):
        """Start watching the Variables folder for changes made by VoiceAttack"""
        self._vars_watcher_running = True
        self._vars_last_check = {}
        
        # Build list of files to watch from TIMERS, TOGGLES, etc.
        self._watched_files = set()
        for name, (fname, _, _, _) in TIMERS.items():
            self._watched_files.add(fname.lower())
        for name, (fname, _) in TOGGLES.items():
            self._watched_files.add(fname.lower())
        for tool, cfg in VA_VARS.items():
            if cfg["fg"]:
                self._watched_files.add(cfg["fg"].lower() + ".txt")
            if cfg["btn"]:
                self._watched_files.add(cfg["btn"].lower() + ".txt")
        # Add extra files
        self._watched_files.add("laserminingextra_count.txt")
        self._watched_files.add("delayprospector.txt")
        self._watched_files.add("thrustscoopopen.txt")
        self._watched_files.add("thrustscoopclosed.txt")
        self._watched_files.add("thrustupduration.txt")
        
        self._write_sound_levels()
        self._write_var_text("soundPlaying", "0")

        # Get initial file timestamps
        self._update_vars_timestamps()
        
        # Start periodic check
        self._check_variables_changes()
        print(f"[VARS WATCHER] Watching {len(self._watched_files)} files in: {self.vars_dir}")
    
    def _update_vars_timestamps(self):
        """Update cached timestamps for watched files"""
        try:
            for fname in os.listdir(self.vars_dir):
                if fname.lower() in self._watched_files:
                    fpath = os.path.join(self.vars_dir, fname)
                    try:
                        self._vars_last_check[fname.lower()] = os.path.getmtime(fpath)
                    except:
                        pass
        except Exception as e:
            pass
    
    def _check_variables_changes(self):
        """Check for file changes in Variables folder"""
        if not getattr(self, '_vars_watcher_running', False):
            return
        
        try:
            changes_detected = False
            for fname in os.listdir(self.vars_dir):
                if fname.lower() in self._watched_files:
                    fpath = os.path.join(self.vars_dir, fname)
                    try:
                        mtime = os.path.getmtime(fpath)
                        last_mtime = self._vars_last_check.get(fname.lower(), 0)
                        if mtime > last_mtime:
                            changes_detected = True
                            self._vars_last_check[fname.lower()] = mtime
                    except:
                        pass
            
            if changes_detected:
                # Debounce - wait 200ms before importing
                if hasattr(self, '_vars_import_scheduled'):
                    self.after_cancel(self._vars_import_scheduled)
                self._vars_import_scheduled = self.after(200, self._on_variables_changed)
        except Exception as e:
            pass
        
        # Schedule next check (every 500ms)
        self.after(500, self._check_variables_changes)
    
    def _on_variables_changed(self):
        """Handle changes detected in Variables folder"""
        print("[VARS WATCHER] Changes detected - refreshing values from VoiceAttack")
        self._import_all_from_txt()
        self._ship_check_modified()

    # =========================================================================
    # VoiceAttack Command Watcher
    # =========================================================================
    def _start_va_command_watcher(self):
        """Start watching for VoiceAttack commands via text file"""
        self._va_command_file = os.path.join(self.va_root, "Variables", "eliteMiningCommand.txt")
        self._va_last_command = ""
        self._va_command_watcher_running = True
        
        # Write exe path so VoiceAttack can find it to launch
        self._write_exe_path()
        
        self._check_va_command()
        log.info(f"VA command watcher started: {self._va_command_file}")
        print(f"[VA WATCHER] Watching: {self._va_command_file}")
    
    def _write_exe_path(self):
        """Write the EliteMining executable path to a file for VoiceAttack to use"""
        try:
            # Determine the exe path
            if getattr(sys, 'frozen', False):
                exe_path = sys.executable
            else:
                # For dev mode, point to the script location
                exe_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py")
            
            # Write to Variables folder
            path_file = os.path.join(self.va_root, "Variables", "eliteMiningExePath.txt")
            with open(path_file, 'w', encoding='utf-8') as f:
                f.write(exe_path)
            print(f"[VA] Wrote exe path: {exe_path}")
        except Exception as e:
            log.error(f"Failed to write exe path: {e}")
    
    def _check_va_command(self):
        """Check for new VoiceAttack commands (called periodically)"""
        if not getattr(self, '_va_command_watcher_running', False):
            return
        
        try:
            if os.path.exists(self._va_command_file):
                with open(self._va_command_file, 'r', encoding='utf-8') as f:
                    command = f.read().strip()
                
                # Only process if there's a new non-empty command
                if command and command != self._va_last_command:
                    print(f"[VA COMMAND] Received: {command}")
                    self._va_last_command = command
                    self._execute_va_command(command)
                    
                    # Clear the file after processing
                    try:
                        with open(self._va_command_file, 'w', encoding='utf-8') as f:
                            f.write('')
                        self._va_last_command = ""  # Reset so same command can be sent again
                    except:
                        pass
        except Exception as e:
            log.debug(f"VA command check error: {e}")
        
        # Check again in 250ms (fast response)
        self.after(250, self._check_va_command)
    
    def _execute_va_command(self, command: str):
        """Execute a VoiceAttack command"""
        log.info(f"VA command received: {command}")
        
        try:
            parts = command.upper().split(':')
            cmd_type = parts[0] if parts else ""
            
            if cmd_type == "TAB":
                # Tab switching: TAB:MINING, TAB:HOTSPOTS, etc.
                tab_name = parts[1] if len(parts) > 1 else ""
                self._va_switch_tab(tab_name)
                
            elif cmd_type == "PRESET":
                # Preset handling: PRESET:LOAD:1, PRESET:SAVE:1
                action = parts[1] if len(parts) > 1 else ""
                num = int(parts[2]) if len(parts) > 2 else 1
                self._va_handle_preset(action, num)
                
            elif cmd_type == "SESSION":
                # Session control: SESSION:START, SESSION:END, SESSION:RESET
                action = parts[1] if len(parts) > 1 else ""
                self._va_handle_session(action)
                
            elif cmd_type == "ANNOUNCEMENT":
                # Announcement presets: ANNOUNCEMENT:LOAD:1
                action = parts[1] if len(parts) > 1 else ""
                num = int(parts[2]) if len(parts) > 2 else 1
                self._va_handle_announcement_preset(action, num)
                
            elif cmd_type == "APP":
                # App control: APP:CLOSE, APP:MINIMIZE, APP:RESTORE
                action = parts[1] if len(parts) > 1 else ""
                self._va_handle_app(action)
                
            elif cmd_type == "SIDEBAR":
                action = parts[1] if len(parts) > 1 else ""
                if action in ("SHOW", "HIDE") and self._sidebar_visible != (action == "SHOW"):
                    self._toggle_sidebar_visibility()
                elif action == "SWAP" and self._sidebar_visible:
                    self._swap_sidebar_panes()

            elif cmd_type == "SEARCH":
                action = parts[1] if len(parts) > 1 else ""
                if action == "BEST_MINING_SYSTEM":
                    self.switch_to_tab('hotspots_finder')
                    self.ring_finder._bm_show_view()
                elif action == "NEAREST":
                    # SEARCH:NEAREST:PLATINUM
                    self.ring_finder._nearest_voice_search(parts[2])
                elif action == "SELL":
                    self.cargo_sell_planner.voice_search()
                elif action == "REPEAT":
                    if self.sell_options_latest:
                        self.cargo_sell_planner.voice_repeat()
                    else:
                        self.ring_finder._nearest_voice_repeat()
                elif action in ("PLOT", "ROUTE"):
                    # SEARCH:PLOT:2 plots in game, SEARCH:ROUTE:2 in the Route tab
                    plot = (self.cargo_sell_planner.voice_plot if self.sell_options_latest
                            else self.ring_finder._nearest_voice_plot)
                    plot(int(parts[2]), in_game=action == "PLOT")

            elif cmd_type == "BOOKMARK":
                action = parts[1] if len(parts) > 1 else ""
                if action == "ADD":
                    self.switch_to_tab('bookmarks')
                    self.prospector_panel._show_bookmark_dialog({
                        'system': self.prospector_panel.last_system,
                        'body': self.prospector_panel.last_body,
                    })

            elif cmd_type == "OVERLAY":
                # Overlay control: OVERLAY:ENABLE, OVERLAY:DISABLE, OVERLAY:STANDARD,
                # OVERLAY:ENHANCED, OVERLAY:CARGO:ON, OVERLAY:CARGO:OFF
                action = ":".join(parts[1:]) if len(parts) > 1 else ""
                self._va_handle_overlay(action)
                
            else:
                log.warning(f"Unknown VA command: {command}")
                
        except Exception as e:
            log.error(f"Error executing VA command '{command}': {e}")
    
    def _va_switch_tab(self, tab_name: str):
        """Switch to specified tab"""
        mining_tabs = {
            'REPORTS': '_reports_tab_frame',
            'STATISTICS': '_statistics_tab_frame',
            'MISSIONS': '_missions_tab_frame',
        }
        if tab_name in mining_tabs:
            panel = self.prospector_panel
            frame = getattr(panel, mining_tabs[tab_name], None)
            if frame is not None:
                self.switch_to_tab('mining_session')
                panel.nb.select(frame)
            return

        tab_mapping = {
            'MINING': 'mining_session',
            'HOTSPOTS': 'hotspots_finder',
            'MARKET': 'commodity_market',
            'ROUTE': 'route',
            'SYSTEMS': 'system_finder',
            'DISTANCE': 'distance_calculator',
            'VOICEATTACK': 'voiceattack',
            'BOOKMARKS': 'bookmarks',
            'SETTINGS': 'settings',
            'FLEETCARRIER': 'fleet_carrier',
        }
        
        internal_name = tab_mapping.get(tab_name)
        if internal_name:
            self.switch_to_tab(internal_name)
            self._set_status(f"Switched to {tab_name.title()} tab")
            log.info(f"VA: Switched to tab {internal_name}")
        else:
            log.warning(f"VA: Unknown tab name: {tab_name}")
    
    def _va_handle_preset(self, action: str, num: int):
        """Handle ship preset commands"""
        if action == "LOAD":
            # Load ship preset
            if hasattr(self, '_load_preset_by_number'):
                self._load_preset_by_number(num)
                self._set_status(f"Loaded ship preset {num}")
            elif hasattr(self, 'preset_tree'):
                # Fallback: try to select and load from tree
                self._set_status(f"Ship preset {num} (tree method not implemented)")
        elif action == "SAVE":
            self._set_status(f"Save preset via voice not supported")
    
    def _va_handle_session(self, action: str):
        """Handle mining session commands"""
        if not hasattr(self, 'prospector_panel') or not self.prospector_panel:
            log.warning("VA: Prospector panel not available")
            return
        
        # Auto-switch to Mining Session tab for session commands
        self.switch_to_tab('mining_session')
            
        if action == "START":
            if hasattr(self.prospector_panel, '_session_start'):
                self.prospector_panel._session_start()
                self._set_status("Mining session started")
        elif action == "STOP" or action == "END":
            # Stop/End = save session data
            if hasattr(self.prospector_panel, '_session_stop'):
                self.prospector_panel._session_stop()
                self._set_status("Mining session ended and saved")
        elif action == "PAUSE":
            # Pause/Resume toggle
            if hasattr(self.prospector_panel, '_toggle_pause_resume'):
                self.prospector_panel._toggle_pause_resume()
                # Check if now paused or resumed
                if getattr(self.prospector_panel, 'session_paused', False):
                    self._set_status("Mining session paused")
                else:
                    self._set_status("Mining session resumed")
        elif action == "CANCEL":
            # Cancel = discard session data
            if hasattr(self.prospector_panel, '_session_cancel'):
                self.prospector_panel._session_cancel()
                self._set_status("Mining session cancelled")
    
    def _va_handle_announcement_preset(self, action: str, num: int):
        """Handle announcement preset commands"""
        if action == "LOAD":
            if hasattr(self, '_ann_load_preset'):
                self._ann_load_preset(num)
                self._set_status(f"Loaded announcement preset {num}")
    
    def _va_handle_app(self, action: str):
        """Handle app control commands"""
        if action == "CLOSE":
            # Gracefully close the app
            print("[VA COMMAND] Closing EliteMining...")
            self._set_status("Closing EliteMining...")
            self.after(500, self._close_app_gracefully)
        elif action == "MINIMIZE":
            self.iconify()
            self._set_status("EliteMining minimized")
        elif action == "RESTORE":
            self.deiconify()
            self.lift()
            self.focus_force()
            self._set_status("EliteMining restored")
    
    def _va_handle_overlay(self, action: str):
        """Handle overlay control commands from VoiceAttack.
        
        Commands: OVERLAY:TEXT:ON, OVERLAY:TEXT:OFF,
                  OVERLAY:STANDARD:ON, OVERLAY:STANDARD:OFF,
                  OVERLAY:ENHANCED:ON, OVERLAY:ENHANCED:OFF,
                  OVERLAY:CARGO:ON, OVERLAY:CARGO:OFF
        """
        if action == "TEXT:ON":
            self.text_overlay_enabled.set(1)
            self._set_status("Text overlay enabled")
            log.info("VA: Text overlay enabled")
        elif action == "TEXT:OFF":
            self.text_overlay_enabled.set(0)
            self._set_status("Text overlay disabled")
            log.info("VA: Text overlay disabled")
        elif action == "STANDARD:ON":
            self.overlay_mode.set("standard")
            if hasattr(self, '_overlay_standard_var'):
                self._overlay_standard_var.set(1)
                self._overlay_enhanced_var.set(0)
            self._set_status("Overlay mode: Standard Text")
            log.info("VA: Standard overlay enabled")
        elif action == "STANDARD:OFF":
            self.overlay_mode.set("enhanced")
            if hasattr(self, '_overlay_standard_var'):
                self._overlay_standard_var.set(0)
                self._overlay_enhanced_var.set(1)
            self._set_status("Overlay mode: Enhanced Prospector")
            log.info("VA: Standard overlay disabled (switched to enhanced)")
        elif action == "ENHANCED:ON":
            self.overlay_mode.set("enhanced")
            if hasattr(self, '_overlay_standard_var'):
                self._overlay_standard_var.set(0)
                self._overlay_enhanced_var.set(1)
            self._set_status("Overlay mode: Enhanced Prospector")
            log.info("VA: Enhanced overlay enabled")
        elif action == "ENHANCED:OFF":
            self.overlay_mode.set("standard")
            if hasattr(self, '_overlay_standard_var'):
                self._overlay_standard_var.set(1)
                self._overlay_enhanced_var.set(0)
            self._set_status("Overlay mode: Standard Text")
            log.info("VA: Enhanced overlay disabled (switched to standard)")
        elif action == "CARGO:ON":
            self.cargo_show_in_overlay.set(True)
            self._set_status("Cargo status overlay enabled")
            log.info("VA: Cargo overlay enabled")
        elif action == "CARGO:OFF":
            self.cargo_show_in_overlay.set(False)
            self._set_status("Cargo status overlay disabled")
            log.info("VA: Cargo overlay disabled")
        else:
            log.warning(f"VA: Unknown overlay action: {action}")
    
    def _close_app_gracefully(self):
        """Close the app gracefully, saving state"""
        try:
            # Stop the command watcher
            self._va_command_watcher_running = False
            # Trigger normal close
            self.destroy()
        except Exception as e:
            log.error(f"Error during graceful close: {e}")
            self.destroy()

    def _update_pulsewave_dependency(self, reset_value=True):
        """Enable/disable Continuous Pulsewave based on Pulse Wave Analyser state"""
        try:
            if "Pulse Wave Analyser" not in self.toggle_vars or "Continuous Pulsewave" not in self.toggle_checkboxes:
                return
            pwa_enabled = self.toggle_vars["Pulse Wave Analyser"].get() == 1
            cp_checkbox = self.toggle_checkboxes["Continuous Pulsewave"]
            if pwa_enabled:
                cp_checkbox.configure(state="normal")
            else:
                cp_checkbox.configure(state="disabled")
                if reset_value:
                    self.toggle_vars["Continuous Pulsewave"].set(0)
        except Exception as e:
            log.error(f"Error updating pulsewave dependency: {e}")

    def _update_fsdjump_dependencies(self):
        """Enable/disable Open System Map and its timers based on FSD Jump Sequence / Open System Map state"""
        try:
            if "FSD Jump Sequence" not in self.toggle_vars or "Open System Map" not in self.toggle_checkboxes:
                return
            master_enabled = self.toggle_vars["FSD Jump Sequence"].get() == 1
            checkbox = self.toggle_checkboxes["Open System Map"]
            checkbox.configure(state="normal" if master_enabled else "disabled")

            osm_enabled = master_enabled and self.toggle_vars["Open System Map"].get() == 1
            spinboxes = getattr(self, "fsdjump_timer_spinboxes", {})
            if "FSD System Map Timer" in spinboxes:
                spinboxes["FSD System Map Timer"].configure(state="normal" if osm_enabled else "disabled")
            if "FSD Jump Pause Timer" in spinboxes:
                pause_enabled = master_enabled and not osm_enabled
                spinboxes["FSD Jump Pause Timer"].configure(state="normal" if pause_enabled else "disabled")
        except Exception as e:
            log.error(f"Error updating FSD jump dependency: {e}")

    _DECIMAL_TIMERS = {"Continuous Prospector Sequence Timer"}

    def _update_prospector_dependencies(self):
        """Enable/disable dependent toggles based on Prospector Sequence state"""
        try:
            if "Prospector Sequence" not in self.toggle_vars or "Prospector Sequence" not in self.toggle_checkboxes:
                return
            
            # Get master toggle state
            master_enabled = self.toggle_vars["Prospector Sequence"].get() == 1
            
            # Update dependent checkboxes
            for dependent in ["Prospector Sound Effect", "Thrust Up", "Continuous Prospector Sequence"]:
                if dependent in self.toggle_checkboxes:
                    checkbox = self.toggle_checkboxes[dependent]
                    if master_enabled:
                        checkbox.configure(state="normal")
                    else:
                        checkbox.configure(state="disabled")
                        # NOTE: Don't uncheck/reset values - preserve user's setting
                        # They just can't be changed while Prospector Sequence is off

            if hasattr(self, 'cpst_spinbox') and hasattr(self, 'prospector_cooldown_spinbox'):
                cont_on = master_enabled and self.toggle_vars.get("Continuous Prospector Sequence") is not None \
                    and self.toggle_vars["Continuous Prospector Sequence"].get() == 1
                self.cpst_spinbox.configure(state="normal" if cont_on else "disabled")
                self.cpst_label.configure(fg=self._cpst_fg if cont_on else "#666666")
                self.prospector_cooldown_spinbox.configure(state="normal" if master_enabled else "disabled")
                self.prospector_cooldown_label.configure(fg=self._cpst_fg if master_enabled else "#666666")
        except Exception as e:
            log.error(f"Error updating prospector dependencies: {e}")

    # ---------- TXT Read/Write ----------
    def _index_vars_dir(self) -> Dict[str, str]:
        idx: Dict[str, str] = {}
        try:
            for fn in os.listdir(self.vars_dir):
                if fn.lower().endswith(".txt"):
                    idx[fn.lower()] = os.path.join(self.vars_dir, fn)
        except Exception:
            pass
        return idx

    def _read_var_text(self, base_without_txt: str) -> Optional[str]:
        idx = self._index_vars_dir()
        key = (base_without_txt + ".txt").lower()
        path = idx.get(key)
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return f.read().strip()
            except Exception:
                return None
        return None

    def _write_var_text(self, base_without_txt: str, text: str) -> None:
        idx = self._index_vars_dir()
        key = (base_without_txt + ".txt").lower()
        path = idx.get(key, os.path.join(self.vars_dir, base_without_txt + ".txt"))
        _atomic_write_text(path, text)
    
    def _write_jumps_left(self, jumps: int) -> None:
        """Write jumpsleft.txt - wrapper for VA variables"""
        try:
            if hasattr(self, 'va_variables') and self.va_variables:
                self.va_variables.update_jumps_left(jumps)
            else:
                # Fallback: write directly to file
                jumps_file = os.path.join(self.vars_dir, "jumpsleft.txt")
                _atomic_write_text(jumps_file, str(jumps))
        except Exception as e:
            log.error(f"[ROUTE] Error writing jumpsleft: {e}")
    
    def _save_laser_extra_repeat(self) -> None:
        """Save laser mining extra repeat count to txt file"""
        # Skip save during import to prevent feedback loop
        if getattr(self, '_importing', False):
            return
        try:
            count = self.laser_extra_repeat_var.get()
            txt_path = os.path.join(self.vars_dir, "laserminingextra_count.txt")
            print(f"[SAVE DEBUG] Writing laser_extra to: {txt_path}")
            _atomic_write_text(txt_path, str(count))
            
            # Update status label
            times_text = t('voiceattack.time') if count == 1 else t('voiceattack.times')
            self.laser_extra_status_label.config(text=f"({t('voiceattack.will_run')} {count} {times_text})")

            print(f"[LASER EXTRA] Saved repeat count: {count}")
            self._ship_check_modified()
        except Exception as e:
            log.error(f"[LASER EXTRA] Error saving repeat count: {e}")
    
    def _save_prospector_delay(self) -> None:
        """Save prospector delay to delayprospector.txt"""
        # Skip save during import to prevent feedback loop
        if getattr(self, '_importing', False):
            return
        try:
            delay = self.prospector_delay_var.get()
            txt_path = os.path.join(self.vars_dir, "delayprospector.txt")
            # Always use period (.) as decimal separator for VoiceAttack compatibility
            delay_str = f"{delay:.1f}".replace(',', '.')
            _atomic_write_text(txt_path, delay_str)

            print(f"[PROSPECTOR DELAY] Saved delay: {delay_str} seconds")
            self._ship_check_modified()
        except Exception as e:
            log.error(f"[PROSPECTOR DELAY] Error saving delay: {e}")
    
    def _list_sound_events(self) -> dict:
        """{event: ["British Female", ...]} from Sound_Packs/<pack>/<pack>_<voice>/*.wav; fills self._sound_label_map"""
        root = os.path.join(get_app_data_dir(), "Sound_Packs")
        events = {}
        self._sound_label_map = {}
        try:
            for pack in sorted(os.listdir(root)):
                for voice in ("Female", "Male"):
                    folder = os.path.join(root, pack, f"{pack}_{voice}")
                    if not os.path.isdir(folder):
                        continue
                    for f in os.listdir(folder):
                        if f.lower().endswith(".wav"):
                            label = f"{pack.replace('_', ' ')} {voice}"
                            self._sound_label_map[label] = (pack, voice)
                            events.setdefault(os.path.splitext(f)[0], []).append(label)
        except OSError:
            pass
        return dict(sorted(events.items()))

    def _write_sound_event_paths(self) -> None:
        """Write soundPath_<event> (full wav path, "none" when Off or the file is missing)"""
        root = os.path.join(get_app_data_dir(), "Sound_Packs")
        for event, var in self.sound_event_vars.items():
            path = "none"
            if var.get() == t('voiceattack.sound_event_tts'):
                path = "tts"
            elif var.get() in self._sound_label_map:
                pack, voice = self._sound_label_map[var.get()]
                candidate = os.path.join(root, pack, f"{pack}_{voice}", f"{event}.wav")
                if os.path.isfile(candidate):
                    path = candidate
            self._write_var_text(f"soundPath_{event}", path)

    def _test_sound_event(self, event: str) -> None:
        """Play/speak the current choice for an event using the volume/balance sliders"""
        announcer.stop()
        if self.sound_event_vars[event].get() == t('voiceattack.sound_event_tts'):
            self._speak_sound_event(event)
            return
        pack, voice = self._sound_label_map.get(self.sound_event_vars[event].get(), ("", ""))
        path = os.path.join(get_app_data_dir(), "Sound_Packs", pack, f"{pack}_{voice}", f"{event}.wav")
        if os.path.isfile(path):
            self._play_wav_scaled(path, self.sound_volume.get() * self._WAV_VOLUME_FACTOR, self.sound_balance.get())

    @staticmethod
    def _play_wav_scaled(path: str, volume: int, balance: int) -> None:
        """Play a wav with volume (0-100) and balance (-100..100) applied, like VoiceAttack does"""
        if sys.platform != "win32":
            return
        import wave, array, io, threading, winsound
        try:
            with wave.open(path, "rb") as w:
                channels, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
                frames = w.readframes(w.getnframes())
            if width != 2 or channels not in (1, 2):
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
                return
            samples = array.array("h")
            samples.frombytes(frames)
            if channels == 1:
                samples = array.array("h", [x for s in samples for x in (s, s)])
            vol, bal = volume / 100.0, balance / 100.0
            gains = (vol * (1 - max(0.0, bal)), vol * (1 - max(0.0, -bal)))
            scaled = array.array("h", (int(s * gains[i & 1]) for i, s in enumerate(samples)))
            buf = io.BytesIO()
            with wave.open(buf, "wb") as out:
                out.setnchannels(2)
                out.setsampwidth(2)
                out.setframerate(rate)
                out.writeframes(scaled.tobytes())
            threading.Thread(target=winsound.PlaySound, args=(buf.getvalue(), winsound.SND_MEMORY), daemon=True).start()
        except Exception as e:
            print(f"[SOUND TEST] {e}")

    def _speak_sound_event(self, event: str) -> None:
        announcer.say(self.sound_event_names[event], self.sound_event_tts_vars[event].get() or None,
                      self.sound_volume.get())

    def _poll_sound_trigger(self) -> None:
        """VoiceAttack writes the event name to soundTrigger.txt for events set to TTS"""
        try:
            path = os.path.join(get_variables_dir(), "soundTrigger.txt")
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8") as f:
                    event = f.read().strip()
                if event:
                    self._write_var_text("soundTrigger", "")
                    if event in self.sound_event_tts_vars and self.sound_event_vars[event].get() == t('voiceattack.sound_event_tts'):
                        self._speak_sound_event(event)
        except Exception as e:
            print(f"[SOUND TRIGGER] {e}")
        self.after(300, self._poll_sound_trigger)

    def _sync_voice_feedback_enabled(self) -> None:
        """Grey out the volume, balance and sound event controls while Voice Feedback is off"""
        enabled = bool(self.toggle_vars["Voice Feedback"].get())
        for widget, on_state in self._vf_controls:
            widget.configure(state=on_state if enabled else "disabled")
        for sync in self._vf_tts_syncs:
            sync()

    def _on_voice_set_toggle(self, category: str, label: str) -> None:
        """Voice set checkboxes are exclusive per section; none ticked = custom per-event choices"""
        from config import update_config_value
        active = label if self._voice_set_vars[(category, label)].get() else ""
        if active:
            self._voice_set_active[category] = active
        else:
            self._voice_set_active.pop(category, None)
        for (cat, other), sv in self._voice_set_vars.items():
            if cat == category:
                sv.set(other == active)
        update_config_value("sound_voice_sets", dict(self._voice_set_active))
        off_label = t('voiceattack.sound_event_off')
        tts_label = t('voiceattack.sound_event_tts')
        custom = _load_cfg().get("sound_events", {})
        self._updating_sound_events = True
        try:
            for event, var in self.sound_event_vars.items():
                if SOUND_EVENT_CATEGORIES.get(event, "other") != category:
                    continue
                packs = self._sound_event_packs[event]
                if active:
                    value = active if active in packs or active == tts_label else off_label
                else:
                    saved = custom.get(event)
                    value = off_label if saved == "" else tts_label if saved == "tts" else saved if saved in packs else packs[0]
                var.set(value)
        finally:
            self._updating_sound_events = False
        self._save_sound_events()

    def _clear_voice_set(self, category: str) -> None:
        """Editing a dropdown makes the section custom: untick its voice set and keep the rows as they are"""
        if category not in self._voice_set_active:
            return
        from config import update_config_value
        del self._voice_set_active[category]
        for (cat, _label), sv in self._voice_set_vars.items():
            if cat == category:
                sv.set(False)
        update_config_value("sound_voice_sets", dict(self._voice_set_active))
        self._save_sound_events()

    def _reset_sound_events(self, category: str = None) -> None:
        """Reset a section (or all) to the default voice for every event and untick its voice set"""
        if not centered_yesno_dialog(self, t('voiceattack.sound_reset_title'),
                                     t('voiceattack.sound_reset_confirm')):
            return
        from config import update_config_value
        default_tts = _load_cfg().get("tts_voice") or ""
        self._updating_sound_events = True
        try:
            for event, var in self.sound_event_vars.items():
                if category and SOUND_EVENT_CATEGORIES.get(event, "other") != category:
                    continue
                packs = self._sound_event_packs[event]
                var.set(next((p for p in packs if p.endswith(" Female")), packs[0]))
                if default_tts:
                    self.sound_event_tts_vars[event].set(default_tts)
        finally:
            self._updating_sound_events = False
        for cat in ([category] if category else list(self._voice_set_active)):
            self._voice_set_active.pop(cat, None)
        for (cat, _label), sv in self._voice_set_vars.items():
            if not category or cat == category:
                sv.set(False)
        update_config_value("sound_voice_sets", dict(self._voice_set_active))
        self._save_sound_events()

    def _save_sound_events(self) -> None:
        """Persist per-event choice ("" = Off, "tts", or "<pack> <voice>") and TTS voice, and write the path variables"""
        if getattr(self, '_updating_sound_events', False):
            return
        from config import update_config_values
        off_label = t('voiceattack.sound_event_off')
        tts_label = t('voiceattack.sound_event_tts')
        active = getattr(self, '_voice_set_active', {})
        existing = _load_cfg().get("sound_events", {})
        events = {}
        for e, v in self.sound_event_vars.items():
            if SOUND_EVENT_CATEGORIES.get(e, "other") in active:
                if e in existing:
                    events[e] = existing[e]
            else:
                events[e] = "" if v.get() == off_label else "tts" if v.get() == tts_label else v.get()
        update_config_values({
            "sound_events": events,
            "sound_event_tts": {e: vv.get() for e, vv in self.sound_event_tts_vars.items()},
        })
        self._write_sound_event_paths()

    _SOUND_LEVEL_FILES = {"sound_volume": "soundVolume", "sound_balance": "soundBalance"}
    _WAV_VOLUME_FACTOR = 0.5  # recorded sounds play slightly lower so TTS (capped at 100) matches them
    _VOICE_CONFIG_KEYS = {"Voice Feedback": "voice_feedback"}

    def _write_sound_levels(self) -> None:
        """Write sound volume (0-100) and balance (-100..100) for VoiceAttack's Variable volume/balance"""
        from config import update_config_values
        levels = {}
        for var_name, fname in self._SOUND_LEVEL_FILES.items():
            var = getattr(self, var_name, None)
            if var is not None:
                out = round(var.get() * self._WAV_VOLUME_FACTOR) if var_name == "sound_volume" else var.get()
                self._write_var_text(fname, str(out))
                levels[var_name] = var.get()
        if levels:
            update_config_values(levels)

    def _save_toggle(self, toggle_name: str) -> None:
        """Save a toggle to file immediately on change"""
        if toggle_name in self._VOICE_CONFIG_KEYS:
            from config import update_config_value
            update_config_value(self._VOICE_CONFIG_KEYS[toggle_name], self.toggle_vars[toggle_name].get())
        # Skip save during import to prevent feedback loop
        if getattr(self, '_importing', False):
            return
        try:
            if toggle_name not in TOGGLES:
                return
            fname, _help = TOGGLES[toggle_name]
            base = os.path.splitext(fname)[0]
            
            if toggle_name == "Auto Honk":
                val = "enabled" if self.toggle_vars[toggle_name].get() else "disabled"
                self._write_var_text(base, val)
            elif toggle_name == "Headtracker Docking Control":
                self._write_var_text(base, "1" if self.toggle_vars[toggle_name].get() else "0")
            else:
                self._write_var_text(base, str(self.toggle_vars[toggle_name].get()))
            
            print(f"[TOGGLE] Auto-saved {toggle_name}: {self.toggle_vars[toggle_name].get()}")
            self._ship_check_modified()
        except Exception as e:
            log.error(f"[TOGGLE] Error auto-saving {toggle_name}: {e}")
    
    def _save_firegroup(self, tool: str) -> None:
        """Save a firegroup assignment to file immediately on change"""
        # Skip save during import to prevent feedback loop
        if getattr(self, '_importing', False):
            return
        try:
            cfg = VA_VARS.get(tool)
            if not cfg or cfg["fg"] is None:
                return
            
            fg_name = cfg["fg"]
            letter = self.tool_fg[tool].get()
            if letter:
                self._write_var_text(fg_name, NATO.get(letter, letter))
                print(f"[FIREGROUP] Auto-saved {tool}: {letter}")
                self._ship_check_modified()
        except Exception as e:
            log.error(f"[FIREGROUP] Error auto-saving {tool}: {e}")
    
    def _save_fire_button(self, tool: str) -> None:
        """Save a fire button assignment to file immediately on change"""
        # Skip save during import to prevent feedback loop
        if getattr(self, '_importing', False):
            return
        try:
            cfg = VA_VARS.get(tool)
            if not cfg or cfg["btn"] is None:
                return
            
            btn_name = cfg["btn"]
            v = self.tool_btn[tool].get()
            if v in (1, 2):
                self._write_var_text(btn_name, "primary" if v == 1 else "secondary")
                print(f"[FIRE BUTTON] Auto-saved {tool}: {'primary' if v == 1 else 'secondary'}")
                self._ship_check_modified()
        except Exception as e:
            log.error(f"[FIRE BUTTON] Error auto-saving {tool}: {e}")
    
    def _make_stepper(self, parent, lo, hi, variable, bg, fg, increment=1, command=None):
        """Themed number stepper used for the VoiceAttack Controls timers"""
        return Stepper(parent, lo, hi, variable, increment=increment, command=command, bg=bg, fg=fg,
                       font=self._scaled_font(9), scale=self._scaled_px(100) / 100,
                       accent=slider_colors(self.current_theme)["accent"])

    def _save_timer(self, timer_name: str, filename: str, lo: int, hi: int) -> None:
        """Save any timer to file immediately on change"""
        # Skip save during import to prevent feedback loop
        if getattr(self, '_importing', False):
            return
        try:
            delay = self.timer_vars[timer_name].get()
            if timer_name in self._DECIMAL_TIMERS:
                delay = round(delay, 1)
            # Clamp to valid range
            delay = max(lo, min(hi, delay))
            self.timer_vars[timer_name].set(delay)

            # Write to file
            base = os.path.splitext(filename)[0]
            self._write_var_text(base, str(delay))
            print(f"[TIMER] Auto-saved {timer_name}: {delay} seconds")
            self._ship_check_modified()
        except Exception as e:
            log.error(f"[TIMER] Error auto-saving {timer_name}: {e}")
    
    def _save_thrust_upduration(self) -> None:
        """Save thrust key hold duration to thrustUpduration.txt"""
        if getattr(self, '_importing', False):
            return
        try:
            delay = self.thrust_upduration_var.get()
            txt_path = os.path.join(self.vars_dir, "thrustUpduration.txt")
            delay_str = f"{delay:.1f}".replace(',', '.')
            _atomic_write_text(txt_path, delay_str)
            print(f"[THRUST UPDURATION] Saved: {delay_str} seconds")
            self._ship_check_modified()
        except Exception as e:
            log.error(f"[THRUST UPDURATION] Error saving: {e}")

    def _save_thrust_closed(self) -> None:
        """Save thrust closed timing to thrustScoopClosed.txt"""
        # Skip save during import to prevent feedback loop
        if getattr(self, '_importing', False):
            return
        try:
            delay = self.thrust_closed_var.get()
            txt_path = os.path.join(self.vars_dir, "thrustScoopClosed.txt")
            # Always use period (.) as decimal separator for VoiceAttack compatibility
            delay_str = f"{delay:.1f}".replace(',', '.')
            _atomic_write_text(txt_path, delay_str)
            print(f"[THRUST CLOSED] Saved timing: {delay_str} seconds")
            self._ship_check_modified()
        except Exception as e:
            log.error(f"[THRUST CLOSED] Error saving timing: {e}")
    
    def _save_thrust_open(self) -> None:
        """Save thrust open timing to thrustScoopOpen.txt"""
        # Skip save during import to prevent feedback loop
        if getattr(self, '_importing', False):
            return
        try:
            delay = self.thrust_open_var.get()
            txt_path = os.path.join(self.vars_dir, "thrustScoopOpen.txt")
            # Always use period (.) as decimal separator for VoiceAttack compatibility
            delay_str = f"{delay:.1f}".replace(',', '.')
            _atomic_write_text(txt_path, delay_str)
            print(f"[THRUST OPEN] Saved timing: {delay_str} seconds")
            self._ship_check_modified()
        except Exception as e:
            log.error(f"[THRUST OPEN] Error saving timing: {e}")
    
    def _initialize_va_variables(self) -> None:
        """Initialize VoiceAttack variables manager"""
        try:
            from va_variables import VAVariablesManager
            journal_dir = self.prospector_panel.journal_dir if hasattr(self, 'prospector_panel') else None
            self.va_variables = VAVariablesManager(self.vars_dir, journal_dir)
            self.va_variables.initialize_jumps_left()
            print("✅ Initialized VoiceAttack variables (jumpsleft.txt)")
            
            # Start polling for route status (CMDR/system display updates)
            self.after(2000, self._poll_route_status)
        except Exception as e:
            log.error(f"Error initializing VA variables: {e}")
