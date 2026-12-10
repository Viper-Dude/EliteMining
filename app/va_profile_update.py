"""VoiceAttack profile update check, update dialog, keybind carry-over merge and manual Preserve / Re-apply Keybinds (moved from main.py)."""

import logging
import os
import sys

from localization import t


class VaProfileUpdateMixin:
    def _check_va_profile_update(self):
        """Check for VoiceAttack profile updates on startup"""
        import threading
        
        def do_check():
            result = self._check_va_profile_update_impl()
            if result:
                # Schedule dialog on main thread
                version_info, profile_path = result
                self.after(0, lambda: self._show_va_profile_update_dialog(
                    version_info.get('current'), 
                    version_info.get('new'), 
                    profile_path
                ))
        
        # Run check in background thread to avoid blocking UI
        thread = threading.Thread(target=do_check, daemon=True)
        thread.start()
    
    def _check_va_profile_update_impl(self):
        """Implementation of VA profile update check - runs in background thread"""
        # DEBUG: Write to file for troubleshooting
        debug_file = None
        try:
            from path_utils import get_app_data_dir
            debug_file = os.path.join(get_app_data_dir(), "va_profile_check_debug.txt")
            with open(debug_file, 'w') as f:
                f.write("=== VA Profile Check Debug Log ===\n")
        except:
            pass
        
        def debug_log(msg):
            if debug_file:
                try:
                    with open(debug_file, 'a') as f:
                        f.write(f"{msg}\n")
                except:
                    pass
            logging.info(f"[VA_PROFILE] {msg}")
        
        try:
            import os  # Ensure os is available throughout this function
            debug_log("Check started")
            
            # Determine VA folder - use configured root or try to find it
            va_folder = None
            if hasattr(self, 'va_root') and self.va_root:
                va_folder = self.va_root
                debug_log(f"Using configured VA root: {va_folder}")
            else:
                debug_log("No va_root attribute, trying standard location")
                # Try to find VA Apps/EliteMining folder for testing
                # Standard VA location: C:\Users\<user>\AppData\Local\VoiceAttack.com\VoiceAttack\Apps\EliteMining
                local_appdata = os.getenv('LOCALAPPDATA')
                if local_appdata:
                    test_path = os.path.join(local_appdata, 'VoiceAttack.com', 'VoiceAttack', 'Apps', 'EliteMining')
                    if os.path.exists(test_path):
                        va_folder = test_path
                        debug_log(f"Found VA folder at standard location: {test_path}")
            
            if not va_folder or not os.path.exists(va_folder):
                debug_log(f"No VA folder found, exiting (va_folder={va_folder})")
                return
            
            debug_log(f"VA folder confirmed: {va_folder}")
            
            from path_utils import get_app_data_dir
            import json
            import glob
            import re
            
            # State file to track installed profile version
            state_file = os.path.join(get_app_data_dir(), "va_profile_state.json")
            
            # Get the new profile file that came with this installation
            # va_folder is already the EliteMining folder
            # Look for versioned profile: EliteMining v*-Profile.vap
            profile_pattern = os.path.join(va_folder, "EliteMining v*-Profile.vap")
            profile_files = glob.glob(profile_pattern)
            
            if not profile_files:
                # Fallback to old naming convention
                old_profile = os.path.join(va_folder, "EliteMining-Profile.vap")
                if os.path.exists(old_profile):
                    profile_files = [old_profile]
            
            if not profile_files:
                debug_log(f"No profile file found in: {va_folder}")
                return
            
            debug_log(f"Found {len(profile_files)} profile file(s): {profile_files}")
            
            # If multiple profile files, pick the one with highest version
            def extract_version(filepath):
                """Extract version number from profile filename"""
                basename = os.path.basename(filepath)
                match = re.search(r'v([\d.]+)-Profile\.vap', basename)
                if match:
                    return match.group(1)
                return "0"
            
            # Sort by version (highest first) and pick the newest
            from packaging import version as pkg_version
            try:
                profile_files.sort(key=lambda f: pkg_version.parse(extract_version(f)), reverse=True)
            except:
                # Fallback to string sort if packaging not available
                profile_files.sort(key=lambda f: extract_version(f), reverse=True)
            
            new_profile_path = profile_files[0]
            debug_log(f"Using profile: {new_profile_path}")
            
            # Parse new profile to get its version
            try:
                from va_profile_parser import VAProfileParser
                parser = VAProfileParser()
                tree = parser.parse(new_profile_path)
                new_version = parser.get_profile_version(tree)
                debug_log(f"Profile version: {new_version}")
                
                if new_version == "unknown":
                    debug_log("Could not extract version from profile, exiting")
                    return
                
                # Load last known installed version from state file
                installed_version = None
                if os.path.exists(state_file):
                    try:
                        with open(state_file, 'r') as f:
                            state = json.load(f)
                            installed_version = state.get('installed_version')
                        debug_log(f"State file exists, installed_version: {installed_version}")
                    except Exception as e:
                        debug_log(f"Error reading state file: {e}")
                else:
                    debug_log("No state file found (first run)")
                
                debug_log(f"Installed: {installed_version}, Available: {new_version}")
                
                # Helper to check if new version is actually newer
                def is_newer_version(new_ver, old_ver):
                    """Return True only if new_ver > old_ver using proper version comparison"""
                    try:
                        return pkg_version.parse(new_ver) > pkg_version.parse(old_ver)
                    except:
                        return new_ver != old_ver
                
                # Check if this is truly a first install or an existing user
                if installed_version is None:
                    # No state file - check if old profile exists (existing user from pre-v4.76)
                    # Old naming convention: EliteMining-Profile.vap (no version in filename)
                    # New naming convention: EliteMining v4.76-Profile.vap (version in filename)
                    old_profile = os.path.join(va_folder, "EliteMining-Profile.vap")
                    
                    if os.path.exists(old_profile):
                        # Old profile exists - this is an existing user upgrading from v4.75 or earlier
                        debug_log(f"Found old profile format: {old_profile}")
                        try:
                            old_tree = parser.parse(old_profile)
                            old_version = parser.get_profile_version(old_tree)
                            debug_log(f"Old profile version: {old_version}")
                            
                            if old_version != "unknown":
                                # Return info to show update dialog
                                debug_log(f"Upgrade from old profile: {old_version} -> {new_version}")
                                return ({'current': old_version, 'new': new_version}, new_profile_path)
                            else:
                                # Couldn't parse old version - show dialog anyway for existing users
                                debug_log("Existing user (old profile, version unknown) - showing dialog")
                                return ({'current': None, 'new': new_version}, new_profile_path)
                        except Exception as e:
                            debug_log(f"Error parsing old profile: {e} - showing dialog anyway")
                            return ({'current': None, 'new': new_version}, new_profile_path)
                    else:
                        # No old profile - true first install (only new versioned profile exists)
                        debug_log("True first install - creating state file silently")
                        self._save_va_profile_state(state_file, new_version)
                elif is_newer_version(new_version, installed_version):
                    # New version is actually newer - show update dialog with keybind preservation
                    debug_log(f"Update available: {installed_version} -> {new_version}")
                    return ({'current': installed_version, 'new': new_version}, new_profile_path)
                else:
                    debug_log(f"Profile up to date (installed: {installed_version}, available: {new_version})")
                    
            except Exception as e:
                logging.error(f"[VA_PROFILE] Error checking new profile version: {e}")
                
        except Exception as e:
            logging.error(f"[VA_PROFILE] Error checking for profile update: {e}")
        
        return None  # No update needed
    
    def _save_va_profile_state(self, state_file, version):
        """Save the installed VA profile version to state file"""
        import json
        try:
            os.makedirs(os.path.dirname(state_file), exist_ok=True)
            with open(state_file, 'w') as f:
                json.dump({'installed_version': version}, f)
        except Exception as e:
            logging.error(f"[VA_PROFILE] Error saving state: {e}")
    
    def _show_va_profile_update_dialog(self, current_version, new_version, profile_path):
        """Show dialog for VA profile update with keybind preservation option"""
        # Defer dialog to ensure UI is fully ready
        def show_when_ready():
            try:
                # Check if app is fully loaded and window is mapped
                if not getattr(self, '_app_fully_loaded', False) or not self.winfo_ismapped():
                    # Not ready yet, try again later
                    self.after(1000, show_when_ready)
                    return
                    
                # Additional safety: make sure window is visible and has size
                if self.winfo_width() < 100 or self.winfo_height() < 100:
                    self.after(1000, show_when_ready)
                    return

                # Wait for any other startup dialog (e.g. hotspot database notice) to close first
                if getattr(self, '_startup_dialog_active', False):
                    self.after(1000, show_when_ready)
                    return

                self._show_va_profile_update_dialog_impl(current_version, new_version, profile_path)
            except Exception as e:
                logging.error(f"[VA_PROFILE] Error showing dialog: {e}")
        
        self.after(2000, show_when_ready)
    
    def _show_va_profile_update_dialog_impl(self, current_version, new_version, profile_path):
        """Implementation of VA profile update dialog"""
        try:
            logging.info(f"[VA_PROFILE] Showing update dialog: {current_version} -> {new_version}")
            
            # Ensure window is fully ready - use multiple update calls
            for _ in range(3):
                self.update()
                self.update_idletasks()
            
            from app_utils import centered_askyesno

            # Show update message with keybind preservation info
            current_display = current_version if current_version else "Unknown"
            message = t("voiceattack.profile_update_message").format(
                current=current_display,
                new=new_version
            )
            
            result = centered_askyesno(
                self,
                t("voiceattack.profile_update_title"),
                message,
                require_answer=True
            )
            
            logging.info(f"[VA_PROFILE] Update dialog answer: {'Yes' if result else 'No'}")
            if result:
                self._va_profile_auto_merge(current_version, new_version, profile_path)
            else:
                self._mark_va_profile_handled(new_version)

        except Exception as e:
            logging.error(f"[VA_PROFILE] Error showing update dialog: {e}")

    def _mark_va_profile_handled(self, new_version):
        """Save the new version only once the update flow has finished, so an interrupted update is offered again"""
        if not new_version:
            return
        from path_utils import get_app_data_dir
        state_file = os.path.join(get_app_data_dir(), "va_profile_state.json")
        self._save_va_profile_state(state_file, new_version)
        logging.info(f"[VA_PROFILE] Saved new version to state: {new_version}")

    def _va_profile_auto_merge(self, current_version, new_version, profile_path):
        """Read the player's current bindings from VoiceAttack's data file; any failure falls back to the export flow"""
        import threading
        from app_utils import centered_askyesno

        try:
            from va_process_manager import VAProcessManager
            while VAProcessManager.is_running():
                closed = centered_askyesno(self, t("voiceattack.close_va_title"), t("voiceattack.close_va_message"),
                                           require_answer=True)
                logging.info(f"[VA_PROFILE] Close VoiceAttack prompt answer: {'Yes' if closed else 'No'}")
                if not closed:
                    self._va_profile_export_merge(new_version, profile_path)
                    return
            include_live = True
        except Exception as e:
            # Without a running check, read only the backups VoiceAttack has finished writing
            logging.warning(f"[VA_PROFILE] Could not check whether VoiceAttack is running: {e}")
            include_live = False

        logging.info(f"[VA_PROFILE] Reading VoiceAttack bindings (live file allowed: {include_live})")

        def worker():
            try:
                from va_profile_reader import read_profile_bindings
                read = read_profile_bindings(installed_version=current_version, include_live=include_live)
            except Exception as e:
                logging.error(f"[VA_PROFILE] Reading VoiceAttack bindings failed: {e}")
                read = None
            self.after(0, lambda: self._va_profile_auto_merge_complete(read, new_version, profile_path))

        threading.Thread(target=worker, daemon=True).start()

    def _va_profile_auto_merge_complete(self, read, new_version, profile_path):
        import shutil
        from app_utils import centered_askyesno, centered_message

        if read is None:
            import va_profile_reader
            tie = (va_profile_reader.last_failure or "").startswith(va_profile_reader.TIE_PREFIX)
            logging.info(f"[VA_PROFILE] Reading VoiceAttack bindings failed ({'profiles tie' if tie else 'other'}), "
                         "falling back to export")
            centered_message(self, t("voiceattack.profile_update_title"),
                             t("voiceattack.profiles_tie_message" if tie else "voiceattack.read_failed_message"))
            self._va_profile_export_merge(new_version, profile_path)
            return

        try:
            chosen = next((p for p in read.candidates if p.id == read.profile_id), None)
            bound = chosen.bound if chosen else 0
            logging.info(f"[VA_PROFILE] Read '{read.profile_name}' ({read.reason}) with {bound} shortcuts "
                         f"from {os.path.basename(read.backup_path)}")
            # Ask only when the profile was a guess among several; otherwise the success dialog names it
            if read.guessed:
                confirm = t("voiceattack.confirm_read_message").format(name=read.profile_name, count=bound)
                confirmed = centered_askyesno(self, t("voiceattack.confirm_read_title"), confirm,
                                              yes_text=t("voiceattack.yes_recommended"), require_answer=True)
                logging.info(f"[VA_PROFILE] Profile confirmation answer: {'Yes' if confirmed else 'No'}")
                if not confirmed:
                    self._va_profile_export_merge(new_version, profile_path)
                    return
            try:
                self._merge_profiles_with_keybinds(read.xml_path, profile_path, new_version,
                                                   source_name=read.profile_name)
                self._mark_va_profile_handled(new_version)
            except Exception as e:
                logging.error(f"[VA_PROFILE] Merge from VoiceAttack data failed: {e}")
                centered_message(self, t("voiceattack.profile_update_title"), t("voiceattack.read_failed_message"))
                self._va_profile_export_merge(new_version, profile_path)
        finally:
            shutil.rmtree(os.path.dirname(read.xml_path), ignore_errors=True)

    def _va_profile_export_merge(self, new_version, profile_path):
        """Fallback: the player exports the current profile as XML and selects it"""
        logging.info("[VA_PROFILE] Export flow started")
        try:
            self._va_profile_export_merge_steps(new_version, profile_path)
        finally:
            self._mark_va_profile_handled(new_version)

    def _va_profile_export_merge_steps(self, new_version, profile_path):
        from app_utils import centered_message
        from tkinter import filedialog

        # Get the EliteMining folder path for instructions
        elitemining_folder = self.va_root if hasattr(self, 'va_root') and self.va_root else profile_path.rsplit(os.sep, 1)[0]
        suggested_filename = "EliteMining_old-Profile.vap"

        # Ask user to select their exported XML profile
        export_instructions = t("voiceattack.export_instructions").format(
            folder=elitemining_folder,
            filename=suggested_filename
        )

        centered_message(self, t("voiceattack.export_step_title"), export_instructions)

        # Open file dialog starting in the EliteMining folder
        old_profile_path = filedialog.askopenfilename(
            parent=self,
            title=t("voiceattack.select_exported_profile"),
            filetypes=[("VoiceAttack Profile", "*.vap"), ("All files", "*.*")],
            initialdir=elitemining_folder
        )
        logging.info(f"[VA_PROFILE] Exported profile {'selected' if old_profile_path else 'not selected'}")

        if old_profile_path:
            # Try to merge keybinds
            try:
                self._merge_profiles_with_keybinds(old_profile_path, profile_path, new_version)
            except Exception as e:
                logging.error(f"[VA_PROFILE] Merge failed: {e}")
                centered_message(
                    self,
                    "Merge Failed",
                    f"Could not merge keybinds automatically:\n{e}\n\n"
                    f"Please import the new profile manually from:\n{profile_path}"
                )
        else:
            # User cancelled - show manual instructions
            manual_instructions = f"""Manual update:

Import the new profile from:
{profile_path}

Your keybinds will need to be reconfigured manually."""
            centered_message(self, "Manual Update", manual_instructions)

    def _merge_profiles_with_keybinds(self, old_profile_path, new_profile_path, new_version, source_name=None):
        """Merge keybinds from old profile into new profile"""
        from va_profile_parser import VAProfileParser
        from va_keybind_extractor import VAKeybindExtractor
        from va_keybind_applier import VAKeybindApplier
        from app_utils import centered_message
        from path_utils import get_app_data_dir
        import shutil
        from datetime import datetime
        
        logging.info(f"[VA_PROFILE] Merging keybinds from {old_profile_path} to {new_profile_path}")
        
        parser = VAProfileParser()
        extractor = VAKeybindExtractor()
        applier = VAKeybindApplier()
        
        # Step 1: Parse old profile and extract keybinds
        old_tree = parser.parse(old_profile_path)
        keybinds = extractor.extract(old_tree)
        keybind_count = len(keybinds)
        logging.info(f"[VA_PROFILE] Extracted {keybind_count} keybinds from old profile")
        
        if keybind_count == 0 and not extractor.skipped:
            centered_message(
                self,
                t("voiceattack.no_keybinds_title"),
                t("voiceattack.no_keybinds_message")
            )
            return
        
        # Step 2: Parse new profile
        new_tree = parser.parse(new_profile_path)
        
        # Step 3: Apply keybinds to new profile
        merged_tree = applier.apply(new_tree, keybinds)
        
        # Step 4: Create backup of original new profile
        backup_dir = os.path.join(get_app_data_dir(), "Backups")
        os.makedirs(backup_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Step 5: Save merged profile (overwrite the new profile in place)
        # IMPORTANT: Save as uncompressed XML so user can import it in VoiceAttack
        parser.save(merged_tree, new_profile_path, compress=False)
        logging.info(f"[VA_PROFILE] Merged profile saved to: {new_profile_path}")
        
        # Step 6: Show success message with applied count and the bindings that were not applied
        result = applier.last_result
        not_applied = list(result.not_applied) + list(extractor.skipped)
        not_applied_text = ""
        if not_applied:
            max_listed = 15
            lines = [
                "  - {}: {}".format(name.split(";")[0].strip(), t(f"voiceattack.merge_reason_{reason}"))
                for name, reason in not_applied[:max_listed]
            ]
            if len(not_applied) > max_listed:
                lines.append(t("voiceattack.merge_not_applied_more").format(n=len(not_applied) - max_listed))
            not_applied_text = "\n\n" + t("voiceattack.merge_not_applied_header").format(
                n=len(not_applied), list="\n".join(lines)
            )
        logging.info(f"[VA_PROFILE] Merge applied {len(result.applied)} of {keybind_count} keybinds, "
                     f"{len(not_applied)} not applied")
        centered_message(
            self,
            t("voiceattack.merge_success_title"),
            t("voiceattack.merge_success_message").format(
                count=len(result.applied),
                source=t("voiceattack.merge_source").format(name=source_name) if source_name else "",
                not_applied=not_applied_text,
                path=new_profile_path
            )
        )
    
    def _newest_shipped_va_profile(self, *, include_dev_profile=False):
        """Newest 'EliteMining v*-Profile.vap' in the EliteMining folder, or None"""
        import glob
        from va_profile_parser import VAProfileParser

        folder = self.va_root if hasattr(self, 'va_root') and self.va_root else None
        if not folder:
            return None

        def key(path):
            version = VAProfileParser.version_from_name(os.path.basename(path))
            try:
                return tuple(int(p) for p in version.split('.'))
            except (AttributeError, ValueError):
                return ()

        pattern = "EliteMining v*-Profile.vap"
        files = glob.glob(os.path.join(folder, pattern))
        if not files and include_dev_profile and not getattr(sys, "frozen", False):
            files = glob.glob(os.path.join(folder, "Voiceattack Profile", pattern))
        return max(files, key=key) if files else None

    def _manual_va_keybind_preserve(self):
        """Triggered from Settings tab - read the current shortcuts from VoiceAttack and merge them into the newest profile"""
        profile_path = self._newest_shipped_va_profile()
        if profile_path:
            logging.info(f"[VA_PROFILE] Manual shortcut merge into {os.path.basename(profile_path)}")
            self._va_profile_auto_merge(None, None, profile_path)
        else:
            self._manual_va_keybind_preserve_files()

    def _manual_va_keybind_preserve_files(self):
        """No shipped profile found: the player picks the exported old profile and the new profile"""
        try:
            from app_utils import centered_message
            from tkinter import filedialog

            elitemining_folder = self.va_root if hasattr(self, 'va_root') and self.va_root else os.path.expanduser("~")
            suggested_filename = "EliteMining_old-Profile.vap"

            # Step 1: Show instructions to export old profile
            export_instructions = t("voiceattack.export_instructions").format(
                folder=elitemining_folder,
                filename=suggested_filename
            )
            centered_message(self, t("voiceattack.export_step_title"), export_instructions)

            # Step 2: Select old profile (with custom keybinds)
            old_profile_path = filedialog.askopenfilename(
                parent=self,
                title=t("voiceattack.select_exported_profile"),
                filetypes=[("VoiceAttack Profile", "*.vap"), ("All files", "*.*")],
                initialdir=elitemining_folder
            )
            if not old_profile_path:
                return

            # Step 3: Select new profile (the target to apply keybinds to)
            new_profile_path = filedialog.askopenfilename(
                parent=self,
                title=t("voiceattack.select_new_profile"),
                filetypes=[("VoiceAttack Profile", "*.vap"), ("All files", "*.*")],
                initialdir=elitemining_folder
            )
            if not new_profile_path:
                return

            # Step 4: Merge
            try:
                self._merge_profiles_with_keybinds(old_profile_path, new_profile_path, None)
            except Exception as e:
                logging.error(f"[VA_PROFILE] Manual merge failed: {e}")
                from app_utils import centered_message as cm
                cm(self, "Merge Failed", f"Could not merge keybinds:\n{e}\n\nVerify both profile files are valid.")
        except Exception as e:
            logging.error(f"[VA_PROFILE] Error in manual keybind preserve: {e}")
