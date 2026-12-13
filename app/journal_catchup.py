"""Journal catch-up: history import, startup scan, first-install full scan and scan checkpoints (moved from main.py)."""

import logging
import os
import threading
import tkinter as tk
from tkinter import ttk

from app_utils import set_window_icon
from localization import t
from ui.dialogs import center_window, centered_info_dialog
from ui.themed_checkbox import ThemedCheckbutton

log = logging.getLogger("EliteMining")


class JournalCatchupMixin:
    def _import_journal_history(self):
        """Import journal history from existing journal files"""
        try:
            journal_dir = self.cargo_monitor.journal_dir
            if not os.path.exists(journal_dir):
                centered_info_dialog(self, t('common.warning'), t('dialogs.journal_dir_not_found'))
                return

            from config import load_theme
            from ui.theme import get_theme_colors
            colors = get_theme_colors(load_theme())

            # Create progress window
            progress = tk.Toplevel(self)
            progress.withdraw()
            progress.title(t('dialogs.importing_journal'))
            progress.resizable(False, False)
            progress.configure(bg=colors["bg"])
            set_window_icon(progress)

            tk.Label(progress, text=t('dialogs.processing_journal_files'), bg=colors["bg"], fg=colors["fg"],
                     font=self._scaled_font(10)).pack(padx=60, pady=(25, 10))
            progress_var = tk.StringVar(value=t('dialogs.import_starting'))
            tk.Label(progress, textvariable=progress_var, bg=colors["bg"], fg=colors["fg_dim"],
                     font=self._scaled_font(9)).pack(padx=60, pady=(0, 25))

            progress.update_idletasks()
            center_window(progress, self)
            progress.deiconify()
            progress.attributes('-topmost', True)
            progress.lift()
            progress.focus_force()
            try:
                progress.grab_set()
            except Exception:
                pass

            def finish(stats, error):
                if progress.winfo_exists():
                    progress.destroy()
                if error is not None:
                    centered_info_dialog(self, t('common.error'), t('dialogs.import_error').format(error=error))
                    return
                centered_info_dialog(self, t('dialogs.import_complete_title'),
                                     t('dialogs.import_complete_body').format(
                                         systems=stats['systems_visited'],
                                         hotspots=stats['hotspots_found'],
                                         files=stats['files_processed']))

            def process_files():
                stats, error = None, None
                try:
                    # Use JournalParser class which already handles everything correctly
                    from journal_parser import JournalParser

                    # Get user_db from cargo_monitor which has it
                    user_db = self.cargo_monitor.user_db if hasattr(self.cargo_monitor, 'user_db') else self.user_db
                    parser = JournalParser(journal_dir, user_db)

                    def progress_callback(current_file, total_files, _stats):
                        text = t('dialogs.import_progress').format(current=current_file, total=total_files)
                        self.after(0, lambda: progress.winfo_exists() and progress_var.set(text))

                    stats = parser.parse_all_journals(progress_callback)
                except Exception as e:
                    log.exception("Journal history import failed")
                    error = e
                self.after(0, finish, stats, error)

            # Run in thread to keep UI responsive
            threading.Thread(target=process_files, daemon=True).start()

        except Exception as e:
            log.exception("Could not start journal history import")
            centered_info_dialog(self, t('common.error'), t('dialogs.import_error').format(error=e))

    def _show_journal_import_prompt(self, new_path: str) -> None:
        """Show dialog asking if user wants to import journal history from new path"""
        from config import _load_cfg, update_config_value
        
        # Check if user disabled this prompt
        cfg = _load_cfg()
        if not cfg.get("ask_import_on_path_change", True):
            return  # User disabled the prompt
        
        # Create modal dialog
        dialog = tk.Toplevel(self)
        dialog.withdraw()  # Hide initially to prevent blinking on wrong monitor
        dialog.title(t('dialogs.import_journal_question'))
        dialog.configure(bg="#2c3e50")
        dialog.geometry("550x350")  # Increased size to accommodate long paths
        dialog.resizable(False, False)
        # dialog.transient(self)  # Disabled - causes focus issues
        
        # Set app icon (consistent across app)
        set_window_icon(dialog)
        
        # CENTER ON PARENT (SAME MONITOR!)
        dialog.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() // 2) - (dialog.winfo_width() // 2)
        y = self.winfo_y() + (self.winfo_height() // 2) - (dialog.winfo_height() // 2)
        dialog.geometry(f"+{x}+{y}")
        dialog.deiconify()  # Show dialog after centering
        
        # Force dialog to stay on top and have focus
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()
        
        try:
            dialog.grab_set()  # Grab focus after showing
        except:
            pass
        
        # Title label
        title_label = tk.Label(
            dialog, 
            text="Import Journal History?",
            bg="#2c3e50", 
            fg="#ecf0f1", 
            font=self._scaled_font(12, "bold")
        )
        title_label.pack(pady=(20, 10))
        
        # Info text
        info_text = (
            f"You've changed to a new journal folder:\n\n"
            f"{new_path}\n\n"
            f"Would you like to scan these journal files for\n"
            f"hotspot data to add to your database?"
        )
        
        info_label = tk.Label(
            dialog,
            text=info_text,
            bg="#2c3e50",
            fg="#bdc3c7",
            font=self._scaled_font(10),
            justify="center",
            wraplength=500  # Wrap long paths
        )
        info_label.pack(pady=10)
        
        # Checkbox for "don't ask again"
        dont_ask_var = tk.IntVar(value=0)
        checkbox = ThemedCheckbutton(
            dialog,
            text="Don't ask me again when changing paths",
            variable=dont_ask_var,
            bg="#2c3e50",
            fg="#bdc3c7",
            selectcolor="#34495e",
            activebackground="#2c3e50",
            activeforeground="#ecf0f1",
            font=self._scaled_font(9)
        )
        checkbox.pack(pady=10)
        
        # Button frame
        btn_frame = tk.Frame(dialog, bg="#2c3e50")
        btn_frame.pack(pady=20)
        
        result = {"import": False, "dont_ask": False}
        
        def on_import():
            result["import"] = True
            result["dont_ask"] = bool(dont_ask_var.get())
            dialog.destroy()
        
        def on_skip():
            result["import"] = False
            result["dont_ask"] = bool(dont_ask_var.get())
            dialog.destroy()
        
        # Import button
        import_btn = tk.Button(
            btn_frame,
            text="Import Now",
            command=on_import,
            bg="#27ae60",
            fg="white",
            font=self._scaled_font(10, "bold"),
            width=12,
            height=1,
            relief=tk.FLAT,
            cursor="hand2"
        )
        import_btn.pack(side=tk.LEFT, padx=10)
        
        # Skip button
        skip_btn = tk.Button(
            btn_frame,
            text="Skip",
            command=on_skip,
            bg="#95a5a6",
            fg="white",
            font=self._scaled_font(10),
            width=12,
            height=1,
            relief=tk.FLAT,
            cursor="hand2"
        )
        skip_btn.pack(side=tk.LEFT, padx=10)
        
        # Bind Escape key to skip
        dialog.bind('<Escape>', lambda e: on_skip())
        
        # Keep dialog on top while open
        def keep_on_top():
            try:
                if dialog.winfo_exists():
                    dialog.lift()
                    dialog.after(100, keep_on_top)
            except:
                pass
        dialog.after(100, keep_on_top)
        
        # Wait for user response
        dialog.wait_window()
        
        # Save "don't ask again" preference
        if result["dont_ask"]:
            update_config_value("ask_import_on_path_change", False)
        
        # Trigger import if requested
        if result["import"]:
            self._import_journal_history()

    def _background_journal_catchup(self):
        """Background scan of journals at startup.
        
        First install: Full scan of all journals
        Subsequent runs: Scan only last 6 months of journals
        
        This runs on a background thread so it doesn't block the UI.
        
        NOTE: If the visit counts migration ran, it already scanned all journals
        for visits, so we only need to scan for hotspots/ring data here.
        """
        import threading
        import glob
        from datetime import datetime, timedelta
        
        # Skip if update is in progress (app will restart anyway)
        if getattr(self, '_update_in_progress', False):
            print("[JOURNAL] Skipping scan - update in progress")
            return
        
        # Check if migration already ran this session (it scans all journals)
        migration_ran = getattr(self, '_migration_completed', False)
        
        def catchup_scan():
            full_scan_pending = False
            try:
                # Check again in case update started while we were waiting
                if getattr(self, '_update_in_progress', False):
                    print("[JOURNAL] Scan cancelled - update in progress")
                    return
                
                # If migration already ran, skip the visit counting parts
                # Migration already fixed visit counts from ALL journals
                if migration_ran:
                    print("[JOURNAL] Migration already ran - skipping redundant visit scan")
                    # Still trigger location refresh (journal scan for current system + FC)
                    if hasattr(self, '_distance_refresh_locations'):
                        self.after(500, self._distance_refresh_locations)
                    return
                    
                self.after(0, lambda: self._set_journal_scan_status(t('status_bar.journal_scanning'), 0))
                
                # Get journal directory
                journal_dir = self.cargo_monitor.journal_dir
                if not journal_dir or not os.path.isdir(journal_dir):
                    print("[JOURNAL] No journal directory found")
                    self.after(0, lambda: self._set_journal_scan_status(t('status_bar.journal_no_folder')))
                    return
                
                # Get ALL journals
                pattern = os.path.join(journal_dir, "Journal.*.log")
                all_journals = sorted(glob.glob(pattern))
                
                if not all_journals:
                    print("[JOURNAL] No journal files found")
                    log.info("No journal files found")
                    self.after(0, lambda: self._set_journal_scan_status(t('status_bar.journal_no_files')))
                    return
                
                # Determine if this is first install or migration needed
                scan_type = self._is_first_install()  # Returns 'first_install', 'migration', or 'none'
                
                if scan_type in ('first_install', 'migration'):
                    # First install or migration: scan ALL journals - show progress dialog
                    journals_to_scan = all_journals
                    print(f"[STARTUP] {scan_type} - full scan of {len(journals_to_scan)} journals...")
                    log.info(f"Startup: {scan_type} - full scan of {len(journals_to_scan)} journals")
                    
                    # Show progress dialog (runs on main thread)
                    self.after(0, lambda j=journals_to_scan, st=scan_type: self._run_full_scan_with_dialog(j, st))
                    full_scan_pending = True
                    return  # Don't continue - dialog handles the scan
                else:
                    # Subsequent runs: only scan journal content written since the last
                    # successful scan. The 180-day window is kept purely as a safety net
                    # for when no checkpoint exists yet or the checkpointed file is gone.
                    checkpoint = self._load_journal_scan_checkpoint()
                    journals_to_scan, resume_offsets = self._get_new_journals_since_checkpoint(all_journals, checkpoint)
                    if journals_to_scan is not None and not self._fc_carrier_data_has_history():
                        # Checkpoint exists but the Fleet Carrier location/jump history
                        # cache is empty (missing/deleted last_carrier_data.json) - the
                        # incremental scan alone would never backfill it, so fall back
                        # to the 180-day scan once to rebuild it from journal content.
                        journals_to_scan = None
                    if journals_to_scan is None:
                        cutoff_date = datetime.now() - timedelta(days=180)
                        journals_to_scan = self._filter_journals_by_date(all_journals, cutoff_date)
                        resume_offsets = {}
                        print(f"[STARTUP] Regular scan (no checkpoint): {len(journals_to_scan)} of {len(all_journals)} journals (last 6 months)")
                        log.info(f"Startup: Regular scan (no checkpoint) - {len(journals_to_scan)} of {len(all_journals)} journals (last 6 months)")
                    else:
                        print(f"[STARTUP] Regular scan: {len(journals_to_scan)} new journal file(s) since last scan")
                        log.info(f"Startup: Regular scan - {len(journals_to_scan)} new journal file(s) since last scan")
                    self.after(0, lambda n=len(journals_to_scan): self._set_journal_scan_status(t('status_bar.journal_scanning_count').format(n=n) if n else t('status_bar.journal_up_to_date'), 0 if n else 3000))

                self.cargo_monitor.journal_parser.backfill_carrier_deliveries(all_journals)
                scanned_checkpoint = self._process_journals_for_catchup(journals_to_scan, is_full_sync=False, resume_offsets=resume_offsets)
                if scanned_checkpoint:
                    self._save_journal_scan_checkpoint(*scanned_checkpoint)

                # Historical catch-up is done — from here on, FSDJump/Location events reaching
                # the live journal watcher are genuinely live (current PP2.0-era session), so it's
                # now safe to enable live-only inference (see journal_parser._upsert_pp_from_event).
                if hasattr(self, 'cargo_monitor') and self.cargo_monitor and self.cargo_monitor.journal_parser:
                    self.cargo_monitor.journal_parser.is_live_monitoring = True

            except Exception as e:
                log.error(f"[JOURNAL] ERROR: {e}")
                self.after(0, lambda: self._set_journal_scan_status(t('status_bar.journal_scan_failed')))
                import traceback
                traceback.print_exc()
            finally:
                if not full_scan_pending:
                    self.cargo_monitor.journal_parser.finish_carrier_catchup()
        
        # Run on background thread
        thread = threading.Thread(target=catchup_scan, daemon=True)
        thread.start()

    def _is_first_install(self) -> str:
        """Check if this is a first install or if migration is needed
        
        Returns:
            'first_install' - No visits recorded (new user)
            'migration' - Has visits but needs full rescan (update)
            'none' - No scan needed
        """
        try:
            if hasattr(self, 'cargo_monitor') and hasattr(self.cargo_monitor, 'user_db'):
                user_db = self.cargo_monitor.user_db
                if user_db:
                    # Check if database has any visits recorded
                    count = user_db.get_total_visits_count()
                    print(f"[STARTUP] Visit count in database: {count}")
                    if count == 0:
                        print("[STARTUP] No visits in database - first install")
                        return 'first_install'
                    
                    # Check if full scan was done for this version using JSON file
                    try:
                        from path_utils import get_app_data_dir
                        from version import get_version
                        import json
                        
                        scan_status_file = os.path.join(get_app_data_dir(), "last_full_scan.json")
                        current_version = get_version()
                        print(f"[STARTUP] Checking scan status file: {scan_status_file}")
                        
                        if os.path.exists(scan_status_file):
                            with open(scan_status_file, 'r') as f:
                                scan_data = json.load(f)
                                last_scan_version = scan_data.get('version', '')
                                
                                # Full scan already done for some version - no need to rescan
                                # The v4.7.2 migration features (CSV imports, hotspot merge) 
                                # are handled separately in user_database.py with their own tracking.
                                # Only the first full scan matters, subsequent updates don't need full rescan.
                                if last_scan_version:
                                    print(f"[STARTUP] Full scan already done (v{last_scan_version}), no migration needed")
                                    return 'none'
                                else:
                                    print(f"[STARTUP] Empty scan version, needs migration")
                                    return 'migration'
                        else:
                            # No scan status file = needs full scan (update from pre-v4.7.2)
                            print(f"[STARTUP] No scan status file found, needs migration for v{current_version}")
                            return 'migration'
                            
                    except Exception as e:
                        log.error(f"[STARTUP] Scan status check error: {e}")
                        # If we can't check, assume needs migration
                        return 'migration'
                    
                    return 'none'  # Has visits and scan already done
        except Exception as e:
            log.error(f"[STARTUP] _is_first_install exception: {e}")
        return 'first_install'  # Assume first install if we can't determine

    def _get_journal_scan_state_path(self) -> str:
        """Path to the incremental journal catch-up checkpoint file"""
        from path_utils import get_app_data_dir
        return os.path.join(get_app_data_dir(), "journal_scan_state.json")

    def _load_journal_scan_checkpoint(self) -> dict:
        """Load the last-processed journal filename/byte-offset checkpoint"""
        import json
        path = self._get_journal_scan_state_path()
        try:
            if os.path.exists(path):
                with open(path, 'r') as f:
                    return json.load(f)
        except Exception as e:
            log.error(f"[JOURNAL] Failed to read scan checkpoint: {e}")
        return {}

    def _save_journal_scan_checkpoint(self, last_file: str, last_offset: int) -> None:
        """Persist the newest journal filename and its byte size after a scan"""
        import json
        path = self._get_journal_scan_state_path()
        try:
            with open(path, 'w') as f:
                json.dump({"last_file": last_file, "last_offset": last_offset}, f)
        except Exception as e:
            log.error(f"[JOURNAL] Failed to save scan checkpoint: {e}")

    def _fc_carrier_data_has_history(self) -> bool:
        """Whether the persisted Fleet Carrier cache already has a location or jump history.

        Used to detect a desync between journal_scan_state.json (incremental scan
        checkpoint) and last_carrier_data.json (FC cache) - e.g. the FC cache was
        deleted/never written even though a scan checkpoint already exists.
        """
        try:
            cd = self.cargo_monitor.journal_parser.carrier_data
        except AttributeError:
            return True
        if not cd:
            return True
        return bool(cd.get('system') or cd.get('jump_history'))

    def _get_new_journals_since_checkpoint(self, all_journals: list, checkpoint: dict):
        """Return (journals_to_scan, resume_offsets) for files newer than the checkpoint.

        Returns (None, {}) if the checkpoint is missing or its file is no longer
        on disk, signaling the caller to fall back to the 180-day safety net scan.
        """
        last_file = checkpoint.get('last_file')
        if not last_file:
            return None, {}

        last_path = None
        for p in all_journals:
            if os.path.basename(p) == last_file:
                last_path = p
                break
        if last_path is None:
            return None, {}

        idx = all_journals.index(last_path)
        last_offset = checkpoint.get('last_offset', 0)
        resume_offsets = {}
        journals_to_scan = []

        try:
            current_size = os.path.getsize(last_path)
        except OSError:
            current_size = 0
        if current_size < last_offset:
            last_offset = 0
        if current_size > last_offset:
            journals_to_scan.append(last_path)
            resume_offsets[last_path] = last_offset

        journals_to_scan.extend(all_journals[idx + 1:])
        return journals_to_scan, resume_offsets

    def _run_full_scan_with_dialog(self, journals, scan_type='first_install'):
        """Run full journal scan with a progress dialog

        Args:
            journals: List of journal files to scan
            scan_type: 'first_install' or 'migration'
        """
        import threading
        from localization import t
        from app_utils import get_app_icon_path

        # Wait for any other startup dialog (hotspot notice, VA profile update) to close
        # first - this dialog grabs input and can't be closed by the user, so showing it
        # alongside another modal leaves that other dialog stuck and unclickable
        if getattr(self, "_startup_dialog_active", False):
            self.after(1000, lambda: self._run_full_scan_with_dialog(journals, scan_type))
            return
        self._startup_dialog_active = True

        # Get theme colors
        if self.current_theme == "elite_orange":
            bg_color = "#000000"
            fg_color = "#ff8c00"
            text_color = "#ffffff"
            dim_color = "#888888"
        else:
            bg_color = "#1e1e1e"
            fg_color = "#569cd6"
            text_color = "#ffffff"
            dim_color = "#888888"
        
        # Choose text based on scan type
        if scan_type == 'migration':
            title_key = 'dialogs.migration_title'
            scanning_key = 'dialogs.migration_scanning'
            patience_key = 'dialogs.migration_patience'
        else:
            title_key = 'dialogs.first_install_title'
            scanning_key = 'dialogs.first_install_scanning'
            patience_key = 'dialogs.first_install_patience'
        
        # Create progress dialog
        progress_dialog = tk.Toplevel(self)
        progress_dialog.withdraw()  # Hide while setting up
        progress_dialog.title(t(title_key))
        progress_dialog.resizable(False, False)
        progress_dialog.transient(self)
        progress_dialog.configure(bg=bg_color)
        
        # Set app icon (same method as other dialogs)
        try:
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                progress_dialog.iconbitmap(icon_path)
        except Exception:
            pass
        
        # Prevent closing
        progress_dialog.protocol("WM_DELETE_WINDOW", lambda: None)
        
        # Title label
        title_label = tk.Label(
            progress_dialog,
            text="⏳ " + t(scanning_key),
            font=self._scaled_font(11, "bold"),
            bg=bg_color,
            fg=fg_color
        )
        title_label.pack(pady=(20, 5))
        
        # Subtitle / patience message
        subtitle_label = tk.Label(
            progress_dialog,
            text=t(patience_key),
            font=self._scaled_font(9, "italic"),
            bg=bg_color,
            fg=dim_color
        )
        subtitle_label.pack(pady=(0, 10))
        
        # Configure progress bar style for orange theme
        style = ttk.Style()
        if self.current_theme == "elite_orange":
            style.configure("Migration.Horizontal.TProgressbar", 
                          background="#ff8c00", 
                          troughcolor="#333333",
                          bordercolor="#ff6600",
                          lightcolor="#ff9933",
                          darkcolor="#ff6600")
        
        # Progress bar
        progress_var = tk.DoubleVar(value=0)
        progress_bar = ttk.Progressbar(
            progress_dialog, 
            variable=progress_var, 
            maximum=100,
            length=350,
            mode='determinate',
            style="Migration.Horizontal.TProgressbar"
        )
        progress_bar.pack(pady=10)
        
        # Status label
        status_var = tk.StringVar(value=t('dialogs.please_wait'))
        status_label = tk.Label(
            progress_dialog,
            textvariable=status_var,
            font=self._scaled_font(9),
            bg=bg_color,
            fg=dim_color
        )
        status_label.pack(pady=(5, 15))
        
        # Center dialog on parent window AFTER widgets are added
        # Force update to get accurate geometry (same as database update dialog)
        self.update()
        progress_dialog.update_idletasks()
        
        # Get main window position and size
        main_x = self.winfo_x()
        main_y = self.winfo_y()
        main_width = self.winfo_width()
        main_height = self.winfo_height()
        
        # Get dialog size
        dialog_width = progress_dialog.winfo_reqwidth()
        dialog_height = progress_dialog.winfo_reqheight()
        
        # Calculate centered position
        x = main_x + (main_width - dialog_width) // 2
        y = main_y + (main_height - dialog_height) // 2
        
        # Apply position
        progress_dialog.geometry(f"+{x}+{y}")
        
        # Show dialog
        progress_dialog.deiconify()
        progress_dialog.lift()
        progress_dialog.focus_force()
        progress_dialog.grab_set()
        progress_dialog.update()
        
        def update_progress(current, total, message):
            """Update progress from background thread"""
            pct = (current / total) * 100 if total > 0 else 0
            progress_var.set(pct)
            status_var.set(message)
            progress_dialog.update()
        
        def run_scan():
            """Run the scan in background thread"""
            try:
                total = len(journals)
                # For migration, reset visit counts first then rebuild
                is_migration = (scan_type == 'migration')
                self._process_journals_for_catchup_with_progress(
                    journals, 
                    is_full_sync=True,
                    is_migration=is_migration,
                    progress_callback=lambda c, m: self.after(0, lambda: update_progress(c, total, m))
                )
            except Exception as e:
                log.error(f"[FULL SCAN] Error: {e}")
            finally:
                # Historical catch-up is done — safe to enable live-only PP inference now
                # (see journal_parser._upsert_pp_from_event).
                if hasattr(self, 'cargo_monitor') and self.cargo_monitor and self.cargo_monitor.journal_parser:
                    self.cargo_monitor.journal_parser.is_live_monitoring = True
                    self.cargo_monitor.journal_parser.finish_carrier_catchup()
                # Close dialog when done
                self.after(0, lambda: self._close_full_scan_dialog(progress_dialog))
        
        # Run scan in background thread
        thread = threading.Thread(target=run_scan, daemon=True)
        thread.start()

    def _close_full_scan_dialog(self, dialog):
        """Close the full scan progress dialog"""
        try:
            dialog.grab_release()
            dialog.destroy()
        except:
            pass
        self._startup_dialog_active = False

    def _process_journals_for_catchup_with_progress(self, journals, is_full_sync=False, is_migration=False, progress_callback=None):
        """Process journals with progress callback for first install/migration dialog
        
        Args:
            journals: List of journal files to process
            is_full_sync: If True, this is a full sync of all journals
            is_migration: If True, RESET visit counts before scanning (fixes wrong counts)
            progress_callback: Optional callback(current, message) for progress
        """
        import json
        from localization import t
        import sqlite3
        
        visits_added = 0
        hotspots_added = 0
        scan_failures = 0
        missions_found = 0
        
        # For MIGRATION: Reset all visit counts AND dates first, then rebuild
        # This is essential to fix inflated counts from previous buggy versions
        # We must reset last_visit_date too, otherwise add_visited_system will skip old entries
        if is_migration:
            try:
                user_db = self.cargo_monitor.user_db
                if user_db:
                    with sqlite3.connect(user_db.db_path) as conn:
                        conn.execute('''
                            UPDATE visited_systems 
                            SET visit_count = 0, 
                                first_visit_date = '', 
                                last_visit_date = ''
                        ''')
                        conn.commit()
                    print("[MIGRATION] Reset all visit counts and dates before rescan")
            except Exception as e:
                log.error(f"[MIGRATION] Failed to reset visit data: {e}")
        
        # Start batch mode for mission tracker
        mission_tracker = None
        
        # Suppress fleet carrier UI notifications during scan
        self.cargo_monitor.journal_parser._suppress_carrier_notifications = True
        try:
            try:
                from mining_missions import get_mission_tracker, MISSIONS_AVAILABLE
                if MISSIONS_AVAILABLE:
                    mission_tracker = get_mission_tracker()
                    if mission_tracker:
                        mission_tracker.start_batch()
            except:
                pass
        
            total = len(journals)
            for idx, journal_path in enumerate(journals):
                # Update progress with localized message
                if progress_callback and idx % 10 == 0:
                    msg = t('dialogs.processing_journal', current=idx + 1, total=total)
                    progress_callback(idx, msg)
            
                try:
                    with open(journal_path, 'r', encoding='utf-8') as f:
                        current_system = None
                    
                        for line in f:
                            line = line.strip()
                            if not line:
                                continue
                        
                            try:
                                event = json.loads(line)
                                event_type = event.get('event', '')
                                self.cargo_monitor.journal_parser.process_carrier_event(event)
                            
                                # CarrierJump is a commander arrival; CarrierLocation only tracks the carrier.
                                if event_type in ('FSDJump', 'CarrierJump'):
                                    system_name = event.get('StarSystem', '')
                                    if system_name:
                                        timestamp = event.get('timestamp', '')
                                        system_address = event.get('SystemAddress')
                                        star_pos = event.get('StarPos', [])
                                        coordinates = tuple(star_pos) if len(star_pos) >= 3 else None
                                    
                                        # Use single source of truth for visit recording
                                        if self.record_system_visit(system_name, timestamp, coordinates, system_address):
                                            visits_added += 1
                                        current_system = system_name
                            

                                elif event_type == 'Location':
                                    system_name = event.get('StarSystem', '')
                                    if system_name:
                                        current_system = system_name

                                elif event_type == 'Scan':
                                    try:
                                        self.cargo_monitor.journal_parser.process_scan(event)
                                        hotspots_added += 1
                                    except:
                                        scan_failures += 1
                            
                                elif event_type == 'SAASignalsFound':
                                    try:
                                        self.cargo_monitor.journal_parser.process_saa_signals_found(event, current_system)
                                        hotspots_added += 1
                                    except:
                                        scan_failures += 1

                                elif event_type == 'FSSBodySignals':
                                    self.cargo_monitor.journal_parser.process_body_signals(event, current_system)
                            
                                elif event_type == 'MissionAccepted':
                                    try:
                                        from mining_missions import get_mission_tracker, MISSIONS_AVAILABLE
                                        if MISSIONS_AVAILABLE:
                                            tracker = get_mission_tracker()
                                            if tracker and tracker.process_event(event):
                                                missions_found += 1
                                    except:
                                        pass
                            
                                elif event_type in ['MissionCompleted', 'MissionAbandoned', 'CargoDepot']:
                                    try:
                                        from mining_missions import get_mission_tracker, MISSIONS_AVAILABLE
                                        if MISSIONS_AVAILABLE:
                                            tracker = get_mission_tracker()
                                            if tracker:
                                                tracker.process_event(event)
                                    except:
                                        pass
                                    
                            except json.JSONDecodeError:
                                continue
                except Exception:
                    continue
        
            # End batch mode
            if mission_tracker:
                try:
                    mission_tracker.end_batch()
                except:
                    pass
        
            # Final progress update
            if progress_callback:
                msg = t('dialogs.scan_complete', visits=visits_added, hotspots=hotspots_added)
                progress_callback(total, msg)
        
            print(f"[FIRST INSTALL] Scan complete: {total} files, {visits_added} visits, {hotspots_added} hotspots, {missions_found} missions")
            log.info(f"First install scan complete: {total} files, {visits_added} visits, {hotspots_added} hotspots, {missions_found} missions")
            if scan_failures:
                log.warning("First install scan: %d hotspot events could not be saved", scan_failures)
        finally:
            # Re-enable carrier notifications and fire a single update
            self.cargo_monitor.journal_parser._suppress_carrier_notifications = False
            self.cargo_monitor.journal_parser._notify_carrier_updated()
        
        # Sync FC location to distance calculator from the now-correct carrier_data
        def _sync_fc_location():
            try:
                cd = self.cargo_monitor.journal_parser.carrier_data
                fc_system = cd.get('system') if cd else None
                if fc_system and hasattr(self, 'distance_fc_system'):
                    self.distance_fc_system.set(fc_system)
            except Exception:
                pass
        self.after(0, _sync_fc_location)
        
        # Mark full scan as complete using JSON file
        try:
            from path_utils import get_app_data_dir
            from version import get_version
            from datetime import datetime
            import json
            
            app_dir = get_app_data_dir()
            scan_status_file = os.path.join(app_dir, "last_full_scan.json")
            
            scan_data = {
                "version": get_version(),
                "scan_date": datetime.now().isoformat(),
                "journals_scanned": total,
                "visits_added": visits_added,
                "hotspots_added": hotspots_added
            }
            
            with open(scan_status_file, 'w') as f:
                json.dump(scan_data, f, indent=2)
            
            print(f"[FIRST INSTALL] Full scan status saved: {scan_status_file}")
        except Exception as e:
            log.error(f"[FIRST INSTALL] Failed to save scan status: {e}")
        
        # Update UI components
        if hasattr(self, 'ring_finder') and self.ring_finder:
            self.after(0, self.ring_finder._update_database_info)
        if hasattr(self, '_update_cmdr_system_display'):
            self.after(0, self._update_cmdr_system_display)
        if hasattr(self, '_update_home_fc_distances'):
            self.after(100, self._update_home_fc_distances)

    def _filter_journals_by_date(self, journals: list, cutoff_date) -> list:
        """Filter journals to only include those after cutoff date.
        
        Uses the date embedded in the journal filename (Journal.YYYY-MM-DDTHHMMSS.01.log)
        rather than file modification time, which can be unreliable.
        """
        from datetime import datetime
        import re
        
        filtered = []
        # Pattern to extract date from filename: Journal.YYYY-MM-DD or Journal.YYMMDD
        # Format 1: Journal.2023-08-18T161752.01.log (current format)
        # Format 2: Journal.230818123456.01.log (old format, if any)
        date_pattern_iso = re.compile(r'Journal\.(\d{4}-\d{2}-\d{2})T')
        date_pattern_old = re.compile(r'Journal\.(\d{6,8})')
        
        for journal_path in journals:
            try:
                filename = os.path.basename(journal_path)
                
                # Try ISO format first (YYYY-MM-DD)
                match = date_pattern_iso.search(filename)
                if match:
                    date_str = match.group(1)
                    file_date = datetime.strptime(date_str, "%Y-%m-%d")
                    if file_date >= cutoff_date:
                        filtered.append(journal_path)
                    continue
                
                # Try old format (YYMMDD or YYYYMMDD)
                match = date_pattern_old.search(filename)
                if match:
                    date_str = match.group(1)
                    if len(date_str) == 6:
                        file_date = datetime.strptime(date_str, "%y%m%d")
                    else:
                        file_date = datetime.strptime(date_str, "%Y%m%d")
                    if file_date >= cutoff_date:
                        filtered.append(journal_path)
                    continue
                
                # Can't parse date, include it to be safe
                filtered.append(journal_path)
            except Exception:
                # Include if we can't determine date
                filtered.append(journal_path)
        
        return filtered

    def _process_journals_for_catchup(self, journals, is_full_sync=False, resume_offsets=None):
        """Process journal files for catchup scan

        Processes hotspots/ring data, visits, and missions from journal files.

        Args:
            journals: List of journal file paths to process
            is_full_sync: If True, this is a full sync (all journals)
            resume_offsets: Optional dict mapping journal path -> byte offset to
                seek to before reading, for a file that was partially scanned
                on a previous run
        """
        import json
        
        scanned_checkpoint = None
        checkpoint_valid = True
        visits_added = 0
        hotspots_added = 0
        missions_found = 0
        
        # Set flag to prevent auto-refresh triggers during catchup scan
        self.cargo_monitor._catchup_scan_in_progress = True
        
        # Suppress fleet carrier UI notifications during scan
        self.cargo_monitor.journal_parser._suppress_carrier_notifications = True
        try:
            # Start batch mode for mission tracker to avoid UI spam during scan
            mission_tracker = None
            try:
                from mining_missions import get_mission_tracker, MISSIONS_AVAILABLE
                if MISSIONS_AVAILABLE:
                    mission_tracker = get_mission_tracker()
                    if mission_tracker:
                        mission_tracker.start_batch()
            except:
                pass
        
            for idx, journal_path in enumerate(journals):
                # Update progress in status bar
                if idx % 25 == 0:  # Update every 25 files
                    progress = t('status_bar.journal_scanning_progress').format(done=idx, total=len(journals))
                    self.after(0, lambda p=progress: self._set_journal_scan_status(p, 0))

                try:
                    with open(journal_path, 'rb') as f:
                        if resume_offsets and journal_path in resume_offsets:
                            try:
                                offset = resume_offsets[journal_path]
                                if offset <= os.fstat(f.fileno()).st_size:
                                    f.seek(offset)
                            except Exception:
                                pass
                        current_system = None

                        position = f.tell()
                        for line in f:
                            if not line.endswith(b'\n'):
                                try:
                                    json.loads(line)
                                except (ValueError, UnicodeError):
                                    break
                            position = f.tell()
                            line = line.decode('utf-8', errors='replace').strip()
                            if not line:
                                continue
                        
                            try:
                                event = json.loads(line)
                                event_type = event.get('event', '')
                                self.cargo_monitor.journal_parser.process_carrier_event(event)
                            
                                # CarrierJump is a commander arrival; CarrierLocation only tracks the carrier.
                                if event_type in ('FSDJump', 'CarrierJump'):
                                    system_name = event.get('StarSystem', '')
                                    if system_name:
                                        timestamp = event.get('timestamp', '')
                                        system_address = event.get('SystemAddress')
                                        star_pos = event.get('StarPos', [])
                                        coordinates = tuple(star_pos) if len(star_pos) >= 3 else None
                                    
                                        # Use single source of truth for visit recording
                                        if self.record_system_visit(system_name, timestamp, coordinates, system_address):
                                            visits_added += 1
                                        current_system = system_name
                            

                                elif event_type == 'Location':
                                    # Location = game loaded, just track current system for context
                                    system_name = event.get('StarSystem', '')
                                    if system_name:
                                        current_system = system_name


                            
                                # Process Scan events for ring/hotspot data
                                elif event_type == 'Scan':
                                    try:
                                        self.cargo_monitor.journal_parser.process_scan(event)
                                        hotspots_added += 1
                                    except Exception as e:
                                        log.error(f"Error processing Scan event: {e}")
                            
                                # Process SAASignalsFound for hotspots
                                elif event_type == 'SAASignalsFound':
                                    try:
                                        self.cargo_monitor.journal_parser.process_saa_signals_found(event, current_system)
                                        hotspots_added += 1
                                    except Exception as e:
                                        log.error(f"Error processing SAASignalsFound event: {e}")

                                elif event_type == 'FSSBodySignals':
                                    self.cargo_monitor.journal_parser.process_body_signals(event, current_system)
                            
                                # Process mining missions
                                elif event_type == 'MissionAccepted':
                                    try:
                                        from mining_missions import get_mission_tracker, MISSIONS_AVAILABLE
                                        if MISSIONS_AVAILABLE:
                                            tracker = get_mission_tracker()
                                            if tracker:
                                                if tracker.process_event(event):
                                                    missions_found += 1
                                    except:
                                        pass
                            
                                elif event_type == 'MissionCompleted':
                                    try:
                                        from mining_missions import get_mission_tracker, MISSIONS_AVAILABLE
                                        if MISSIONS_AVAILABLE:
                                            tracker = get_mission_tracker()
                                            if tracker:
                                                tracker.process_event(event)
                                    except:
                                        pass
                            
                                elif event_type == 'MissionAbandoned':
                                    try:
                                        from mining_missions import get_mission_tracker, MISSIONS_AVAILABLE
                                        if MISSIONS_AVAILABLE:
                                            tracker = get_mission_tracker()
                                            if tracker:
                                                tracker.process_event(event)
                                    except:
                                        pass
                            
                                elif event_type == 'CargoDepot':
                                    try:
                                        from mining_missions import get_mission_tracker, MISSIONS_AVAILABLE
                                        if MISSIONS_AVAILABLE:
                                            tracker = get_mission_tracker()
                                            if tracker:
                                                tracker.process_event(event)
                                    except:
                                        pass
                                    
                            except json.JSONDecodeError:
                                continue
                            except:
                                continue
                        if checkpoint_valid:
                            scanned_checkpoint = (os.path.basename(journal_path), position)
                except Exception as e:
                    checkpoint_valid = False
                    log.error(f"[JOURNAL] Error reading {os.path.basename(journal_path)}: {e}")
                    continue
        
            # End batch mode for mission tracker
            if mission_tracker:
                try:
                    mission_tracker.end_batch()
                except:
                    pass
        finally:
            # Clear catchup scan flag
            self.cargo_monitor._catchup_scan_in_progress = False
            # Re-enable carrier notifications and fire a single update
            self.cargo_monitor.journal_parser._suppress_carrier_notifications = False
            self.cargo_monitor.journal_parser._notify_carrier_updated()
        
        # Sync FC location to distance calculator from the now-correct carrier_data
        def _sync_fc_location():
            try:
                cd = self.cargo_monitor.journal_parser.carrier_data
                fc_system = cd.get('system') if cd else None
                if fc_system and hasattr(self, 'distance_fc_system'):
                    self.distance_fc_system.set(fc_system)
            except Exception:
                pass
        self.after(0, _sync_fc_location)
        
        print(f"[JOURNAL] Scan complete: {len(journals)} files, {visits_added} visits, {hotspots_added} hotspots, {missions_found} mining missions")
        log.info(f"Journal scan complete: {len(journals)} files, {visits_added} visits, {hotspots_added} hotspots, {missions_found} mining missions")
        
        self.after(0, lambda: self._set_journal_scan_status(t('status_bar.journal_scan_done_count').format(n=len(journals))))
        
        # Refresh mining missions tab after scan (batch mode already notified callbacks)
        if hasattr(self, 'prospector_panel') and self.prospector_panel:
            if hasattr(self.prospector_panel, 'missions_tab') and self.prospector_panel.missions_tab:
                self.after(100, self.prospector_panel.missions_tab._refresh_missions)
        
        # Update UI components after scan (ring search already ran, just update database info)
        if hasattr(self, 'ring_finder') and self.ring_finder:
            self.after(0, self.ring_finder._update_database_info)
        if hasattr(self, '_update_cmdr_system_display'):
            self.after(0, self._update_cmdr_system_display)
        
        # Ensure current system has a visit record (safety net for carrier jumps, etc.)
        # Uses current system as reference - if player is HERE, visits must be >= 1
        self.after(50, self._ensure_current_system_visited)
        
        # Distance calculation runs AFTER journal scan is complete (now has accurate visit data)
        if hasattr(self, '_distance_refresh_locations'):
            print("[JOURNAL] Triggering location refresh and distance calculation...")
            self.after(200, self._distance_refresh_locations)
        
        # Ring finder auto-search runs AFTER journal scan is complete
        self.after(200, self._trigger_ring_auto_search)
        
        # Also trigger System A ↔ B calculation if both fields are populated
        if hasattr(self, '_calculate_distances'):
            self.after(300, self._auto_calculate_if_populated)

        return scanned_checkpoint
