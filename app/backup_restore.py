"""Backup and Restore dialogs and logic for Settings (moved from main.py)."""

import datetime as dt
import json
import os
import sys
import tkinter as tk
import zipfile
from tkinter import filedialog, messagebox
from typing import Dict, Optional

from app_utils import get_app_icon_path
from config import _save_cfg, flush_config
from localization import t
from path_utils import get_ship_presets_dir, get_reports_dir
from ui.themed_checkbox import ThemedCheckbutton
from version import get_version

APP_VERSION = "v" + get_version()


class BackupRestoreMixin:
    def _show_backup_dialog(self) -> None:
        """Show backup dialog with options to select what to backup"""
        try:
            dialog = tk.Toplevel(self)
            dialog.withdraw()  # Hide initially to prevent blinking on wrong monitor
            dialog.title(t('dialogs.backup_title'))
            dialog.geometry("450x600")
            dialog.resizable(True, True)
            dialog.minsize(450, 600)
            dialog.configure(bg="#1e1e1e")
            
            # Set app icon if available
            try:
                icon_path = get_app_icon_path()
                if icon_path and os.path.exists(icon_path):
                    if icon_path.endswith('.ico'):
                        dialog.iconbitmap(icon_path)
                    elif icon_path.endswith('.png'):
                        dialog.iconphoto(False, tk.PhotoImage(file=icon_path))
            except Exception:
                pass
            
            # Center on parent, then make transient so it stays on top of main window
            dialog.update_idletasks()
            x = self.winfo_x() + (self.winfo_width() // 2) - (dialog.winfo_width() // 2)
            y = self.winfo_y() + (self.winfo_height() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")
            dialog.transient(self)
            dialog.deiconify()
            dialog.grab_set()
            
            # Title
            title_label = tk.Label(dialog, text="📦 " + t('dialogs.backup_title'), 
                                 font=self._scaled_font(14, "bold"),
                                 bg="#1e1e1e", fg="#ff9800")
            title_label.pack(pady=15)
            
            # Instructions
            inst_label = tk.Label(dialog, text=t('dialogs.backup_instructions'),
                                font=self._scaled_font(10),
                                bg="#1e1e1e", fg="#aaaaaa")
            inst_label.pack(pady=(0, 20))
            
            # Backup options frame
            options_frame = tk.Frame(dialog, bg="#1e1e1e")
            options_frame.pack(pady=10)
            
            # Backup option variables - all default to unticked
            backup_presets = tk.IntVar(value=0)
            backup_reports = tk.IntVar(value=0)
            backup_bookmarks = tk.IntVar(value=0)
            backup_va_profile = tk.IntVar(value=0)
            backup_userdb = tk.IntVar(value=0)
            backup_journals = tk.IntVar(value=0)
            backup_config = tk.IntVar(value=0)
            backup_all = tk.IntVar(value=0)
            
            def on_all_change():
                """Toggle all checkboxes on/off based on Backup Everything state"""
                new_value = backup_all.get()
                backup_presets.set(new_value)
                backup_reports.set(new_value)
                backup_bookmarks.set(new_value)
                backup_va_profile.set(new_value)
                backup_userdb.set(new_value)
                backup_journals.set(new_value)
                backup_config.set(new_value)
            
            # All checkbox
            all_cb = ThemedCheckbutton(options_frame, text="📂 " + t('dialogs.backup_everything'),
                                  variable=backup_all,
                                  command=on_all_change,
                                  bg="#1e1e1e", fg="#ffffff",
                                  selectcolor="#2a2a2a",
                                  activebackground="#2a2a2a",
                                  activeforeground="#ffffff",
                                  font=self._scaled_font(10, "bold"))
            all_cb.pack(anchor="w", pady=5)
            
            # Separator
            sep = tk.Frame(options_frame, height=1, bg="#ff9800")
            sep.pack(fill="x", pady=10)
            
            # Individual checkboxes
            presets_cb = ThemedCheckbutton(options_frame, text="⚙️ " + t('dialogs.ship_presets'),
                                      variable=backup_presets,
                                      bg="#1e1e1e", fg="#ffffff",
                                      selectcolor="#2a2a2a",
                                      activebackground="#2a2a2a",
                                      activeforeground="#ffffff",
                                      font=self._scaled_font(10))
            presets_cb.pack(anchor="w", pady=2)
            
            reports_cb = ThemedCheckbutton(options_frame, text="📊 " + t('dialogs.mining_reports'),
                                      variable=backup_reports,
                                      bg="#1e1e1e", fg="#ffffff",
                                      selectcolor="#2a2a2a",
                                      activebackground="#2a2a2a",
                                      activeforeground="#ffffff",
                                      font=self._scaled_font(10))
            reports_cb.pack(anchor="w", pady=2)
            
            bookmarks_cb = ThemedCheckbutton(options_frame, text="🔖 " + t('dialogs.mining_bookmarks'),
                                        variable=backup_bookmarks,
                                        bg="#1e1e1e", fg="#ffffff",
                                        selectcolor="#2a2a2a",
                                        activebackground="#2a2a2a",
                                        activeforeground="#ffffff",
                                        font=self._scaled_font(10))
            bookmarks_cb.pack(anchor="w", pady=2)
            
            va_profile_cb = ThemedCheckbutton(options_frame, text="🎤 " + t('dialogs.voiceattack_profile'),
                                         variable=backup_va_profile,
                                         bg="#1e1e1e", fg="#ffffff",
                                         selectcolor="#2a2a2a",
                                         activebackground="#2a2a2a",
                                         activeforeground="#ffffff",
                                         font=self._scaled_font(10))
            if sys.platform == "win32":
                va_profile_cb.pack(anchor="w", pady=2)
            
            userdb_cb = ThemedCheckbutton(options_frame, text="💾 " + t('dialogs.user_database'),
                                       variable=backup_userdb,
                                       bg="#1e1e1e", fg="#ffffff",
                                       selectcolor="#2a2a2a",
                                       activebackground="#2a2a2a",
                                       activeforeground="#ffffff",
                                       font=self._scaled_font(10))
            userdb_cb.pack(anchor="w", pady=2)
            
            journals_cb = ThemedCheckbutton(options_frame, text="📝 " + t('dialogs.journal_files'),
                                        variable=backup_journals,
                                        bg="#1e1e1e", fg="#ffffff",
                                        selectcolor="#2a2a2a",
                                        activebackground="#2a2a2a",
                                        activeforeground="#ffffff",
                                        font=self._scaled_font(10))
            journals_cb.pack(anchor="w", pady=2)
            
            config_cb = ThemedCheckbutton(options_frame, text="🔧 " + t('dialogs.configuration'),
                                      variable=backup_config,
                                      bg="#1e1e1e", fg="#ffffff",
                                      selectcolor="#2a2a2a",
                                      activebackground="#2a2a2a",
                                      activeforeground="#ffffff",
                                      font=self._scaled_font(10))
            config_cb.pack(anchor="w", pady=2)
            
            # Buttons frame
            btn_frame = tk.Frame(dialog, bg="#1e1e1e")
            btn_frame.pack(pady=20)
            
            def on_create_backup():
                # Get selected options
                include_presets = backup_presets.get() or backup_all.get()
                include_reports = backup_reports.get() or backup_all.get()
                include_bookmarks = backup_bookmarks.get() or backup_all.get()
                include_va_profile = backup_va_profile.get() or backup_all.get()
                include_userdb = backup_userdb.get() or backup_all.get()
                include_journals = backup_journals.get() or backup_all.get()
                include_config = backup_config.get() or backup_all.get()
                
                if not (include_presets or include_reports or include_bookmarks or include_va_profile or include_userdb or include_journals or include_config):
                    messagebox.showwarning(t('dialogs.no_selection'), t('dialogs.no_selection_msg'))
                    return
                
                dialog.destroy()
                self._create_backup(include_presets, include_reports, include_bookmarks, include_va_profile, include_userdb, include_journals, include_config)
            
            def on_cancel():
                dialog.destroy()
            
            create_btn = tk.Button(btn_frame, text=t('dialogs.create_backup'), command=on_create_backup,
                                 bg="#27ae60", fg="white", font=self._scaled_font(10, "bold"),
                                 width=15, cursor="hand2")
            create_btn.pack(side=tk.LEFT, padx=5)
            
            cancel_btn = tk.Button(btn_frame, text=t('dialogs.cancel'), command=on_cancel,
                                 bg="#e74c3c", fg="white", font=self._scaled_font(10, "bold"),
                                 width=15, cursor="hand2")
            cancel_btn.pack(side=tk.LEFT, padx=5)
            
            # Bind escape key
            dialog.bind('<Escape>', lambda e: on_cancel())
            
            dialog.wait_window()
            
        except Exception as e:
            messagebox.showerror("Backup Dialog Error", f"Failed to show backup dialog: {str(e)}")

    def _create_backup(self, include_presets: bool, include_reports: bool, include_bookmarks: bool, include_va_profile: bool, include_userdb: bool = False, include_journals: bool = False, include_config: bool = False) -> None:
        """Create backup zip file with selected data"""
        try:
            # Ask for backup location
            timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            
            # Create descriptive name based on what's included
            parts = []
            if include_presets:
                parts.append("Ship Presets")
            if include_reports:
                parts.append("Reports")
            if include_bookmarks:
                parts.append("Bookmarks")
            if include_va_profile:
                parts.append("VA Profile")
            if include_userdb:
                parts.append("UserDB")
            if include_journals:
                parts.append("Journals")
            if include_config:
                parts.append("Config")
            
            if len(parts) == 7:
                content_desc = "Full"
            else:
                content_desc = "_".join(parts)
            
            default_name = f"EliteMining_Backup_{content_desc}_{timestamp}.zip"
            
            backup_path = filedialog.asksaveasfilename(
                title=t('dialogs.save_backup_as'),
                defaultextension=".zip",
                filetypes=[("ZIP files", "*.zip"), ("All files", "*.*")],
                initialfile=default_name
            )
            
            if not backup_path:
                return
            
            # Create backup zip
            with zipfile.ZipFile(backup_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                # Get the correct app data directory
                app_data_dir = self._get_app_data_dir()
                
                # Debug: Show what directory we're using
                print(f"BACKUP DEBUG: app_data_dir = '{app_data_dir}'")
                print(f"BACKUP DEBUG: Frozen = {getattr(sys, 'frozen', False)}")
                print(f"BACKUP DEBUG: sys.executable = '{sys.executable if getattr(sys, 'frozen', False) else 'N/A'}'")
                
                # Add ship presets
                if include_presets:
                    # Use dedicated path function for correct installer/dev paths
                    settings_dir = get_ship_presets_dir()
                    print(f"BACKUP DEBUG: Looking for presets in: '{settings_dir}'")
                    print(f"BACKUP DEBUG: Presets folder exists: {os.path.exists(settings_dir)}")
                    if os.path.exists(settings_dir):
                        preset_count = 0
                        for file_name in os.listdir(settings_dir):
                            if file_name.endswith('.json'):
                                file_path = os.path.join(settings_dir, file_name)
                                zipf.write(file_path, f"Settings/{file_name}")
                                preset_count += 1
                                print(f"BACKUP DEBUG: Added preset: {file_name}")
                        print(f"BACKUP DEBUG: Total presets backed up: {preset_count}")
                    else:
                        print(f"BACKUP DEBUG: Presets folder NOT FOUND!")
                        # Try alternate paths
                        alt_path = os.path.join(app_data_dir, "Ship Presets")
                        print(f"BACKUP DEBUG: Trying alternate path: '{alt_path}' - Exists: {os.path.exists(alt_path)}")
                
                # Add mining reports
                if include_reports:
                    # Use dedicated path function - gets Reports root, not Mining Session subdirectory
                    reports_root = os.path.dirname(get_reports_dir())  # Get Reports folder (parent of Mining Session)
                    print(f"BACKUP DEBUG: Looking for reports in: '{reports_root}'")
                    print(f"BACKUP DEBUG: Reports folder exists: {os.path.exists(reports_root)}")
                    if os.path.exists(reports_root):
                        report_count = 0
                        for root, dirs, files in os.walk(reports_root):
                            for file_name in files:
                                # Include all report types: CSV, TXT, JSON, PNG (graphs/cards), HTML
                                if file_name.endswith(('.csv', '.txt', '.json', '.png', '.html')):
                                    file_path = os.path.join(root, file_name)
                                    rel_path = os.path.relpath(file_path, os.path.dirname(reports_root))
                                    zipf.write(file_path, rel_path)
                                    report_count += 1
                                    print(f"BACKUP DEBUG: Added report: {rel_path}")
                        print(f"BACKUP DEBUG: Total report files backed up: {report_count}")
                    else:
                        print(f"BACKUP DEBUG: Reports folder NOT FOUND!")
                        # Try alternate path
                        alt_path = os.path.join(app_data_dir, "Reports")
                        print(f"BACKUP DEBUG: Trying alternate path: '{alt_path}' - Exists: {os.path.exists(alt_path)}")
                
                # Add mining bookmarks
                if include_bookmarks:
                    bookmarks_file = os.path.join(app_data_dir, "mining_bookmarks.json")
                    print(f"BACKUP DEBUG: Looking for bookmarks at: '{bookmarks_file}'")
                    print(f"BACKUP DEBUG: Bookmarks file exists: {os.path.exists(bookmarks_file)}")
                    
                    if os.path.exists(bookmarks_file):
                        zipf.write(bookmarks_file, "mining_bookmarks.json")
                        print(f"BACKUP DEBUG: Bookmarks file backed up successfully")
                        # Also back up BookmarkScreenshots folder
                        from path_utils import get_bookmark_screenshots_dir
                        ss_root = get_bookmark_screenshots_dir()
                        if os.path.exists(ss_root):
                            for dirpath, dirnames, filenames in os.walk(ss_root):
                                for filename in filenames:
                                    full_path = os.path.join(dirpath, filename)
                                    arcname = os.path.join("BookmarkScreenshots",
                                                           os.path.relpath(full_path, ss_root))
                                    zipf.write(full_path, arcname)
                            print(f"BACKUP DEBUG: BookmarkScreenshots folder backed up")
                    else:
                        print(f"BACKUP DEBUG: Bookmarks file NOT FOUND!")
                        # List what's actually in app_data_dir
                        if os.path.exists(app_data_dir):
                            files = os.listdir(app_data_dir)
                            print(f"BACKUP DEBUG: Files in app_data_dir: {files[:10]}")  # First 10 files
                
                # Add VoiceAttack profile
                if include_va_profile:
                    import glob
                    va_profile_path = None
                    
                    # VoiceAttack profile is in the installer dir at \Apps\EliteMining\
                    if getattr(sys, 'frozen', False):
                        # Running as executable - profile is in parent directory
                        exe_dir = os.path.dirname(sys.executable)
                        parent_dir = os.path.dirname(exe_dir)
                        
                        # Look for versioned profile pattern first
                        profile_pattern = os.path.join(parent_dir, "EliteMining v*-Profile.vap")
                        profile_files = glob.glob(profile_pattern)
                        
                        if profile_files:
                            va_profile_path = profile_files[0]
                        else:
                            # Fallback to old naming
                            old_path = os.path.join(parent_dir, "EliteMining-Profile.vap")
                            if os.path.exists(old_path):
                                va_profile_path = old_path
                    else:
                        # Running in development - profile is in project root
                        project_root = os.path.dirname(app_data_dir)
                        profile_dir = os.path.join(project_root, "Voiceattack Profile")
                        if not os.path.isdir(profile_dir):
                            profile_dir = project_root
                        profile_pattern = os.path.join(profile_dir, "EliteMining v*-Profile.vap")
                        profile_files = glob.glob(profile_pattern)
                        
                        if profile_files:
                            va_profile_path = profile_files[0]
                        else:
                            # Fallback
                            old_path = os.path.join(profile_dir, "EliteMining-Profile.vap")
                            if os.path.exists(old_path):
                                va_profile_path = old_path
                    
                    if va_profile_path and os.path.exists(va_profile_path):
                        # Use original filename in backup
                        zipf.write(va_profile_path, os.path.basename(va_profile_path))
                        if not getattr(sys, 'frozen', False):
                            print(f"DEBUG: Successfully added VoiceAttack profile to backup: {os.path.basename(va_profile_path)}")
                    else:
                        if not getattr(sys, 'frozen', False):
                            print(f"DEBUG: VoiceAttack profile not found")
                
                # Add user database
                if include_userdb:
                    userdb_path = os.path.join(app_data_dir, "data", "user_data.db")
                    if os.path.exists(userdb_path):
                        import sqlite3
                        import tempfile
                        from contextlib import closing
                        with tempfile.TemporaryDirectory() as backup_dir:
                            snapshot = os.path.join(backup_dir, "user_data.db")
                            with closing(sqlite3.connect(userdb_path)) as source, closing(sqlite3.connect(snapshot)) as target:
                                source.backup(target)
                            zipf.write(snapshot, "data/user_data.db")
                
                # Add journal files
                if include_journals:
                    # Get journal folder from prospector panel
                    journal_folder = None
                    if hasattr(self, 'prospector_panel') and hasattr(self.prospector_panel, 'journal_dir'):
                        journal_folder = self.prospector_panel.journal_dir
                    
                    if journal_folder and os.path.isdir(journal_folder):
                        journal_files = [f for f in os.listdir(journal_folder) if f.endswith('.log')]
                        
                        if journal_files:
                            journal_count = 0
                            journal_size = 0
                            
                            for journal_file in journal_files:
                                journal_path = os.path.join(journal_folder, journal_file)
                                if os.path.isfile(journal_path):
                                    zipf.write(journal_path, f"Journals/{journal_file}")
                                    journal_count += 1
                                    journal_size += os.path.getsize(journal_path)
                            
                            if not getattr(sys, 'frozen', False):  # Only show debug in development
                                print(f"DEBUG: Backed up {journal_count} journal files ({journal_size / 1024 / 1024:.1f} MB) from {journal_folder}")
                        else:
                            messagebox.showwarning("No Journal Files", f"No journal (.log) files found in:\n{journal_folder}")
                    else:
                        messagebox.showwarning("Journal Folder Not Set", 
                                             "Journal folder is not configured in Interface Options.\n\n"
                                             "Please set your journal folder first, then try again.")
                
                # Add configuration file
                if include_config:
                    from config import CONFIG_FILE
                    flush_config()
                    if os.path.exists(CONFIG_FILE):
                        zipf.write(CONFIG_FILE, "config.json")
                
                # Add manifest file with backup info
                manifest = {
                    "backup_date": dt.datetime.now().isoformat(),
                    "app_version": APP_VERSION,
                    "included": {
                        "ship_presets": include_presets,
                        "mining_reports": include_reports,
                        "mining_bookmarks": include_bookmarks,
                        "va_profile": include_va_profile,
                        "user_database": include_userdb,
                        "journal_files": include_journals,
                        "configuration": include_config
                    }
                }
                zipf.writestr("backup_manifest.json", json.dumps(manifest, indent=2))
            
            from app_utils import centered_message
            centered_message(self, "Backup Complete", f"Backup created successfully!\n\nLocation: {backup_path}")
            self._set_status(f"Backup created: {os.path.basename(backup_path)}")
            
        except Exception as e:
            messagebox.showerror("Backup Failed", f"Failed to create backup: {str(e)}")

    def _show_restore_dialog(self) -> None:
        """Show restore dialog to select backup file and options"""
        try:
            # Ask for backup file
            backup_path = filedialog.askopenfilename(
                title=t('dialogs.select_backup_file'),
                filetypes=[("ZIP files", "*.zip"), ("All files", "*.*")]
            )
            
            if not backup_path:
                return
            
            # Check if it's a valid backup
            try:
                with zipfile.ZipFile(backup_path, 'r') as zipf:
                    file_list = zipf.namelist()
                    
                    # Check for manifest (optional for older backups)
                    manifest = None
                    if "backup_manifest.json" in file_list:
                        manifest_data = zipf.read("backup_manifest.json")
                        manifest = json.loads(manifest_data.decode('utf-8'))
                    
                    # Determine what's available in backup
                    has_presets = any(f.startswith("Settings/") and f.endswith(".json") for f in file_list)
                    has_reports = any(f.startswith("Reports/") for f in file_list)
                    has_bookmarks = "mining_bookmarks.json" in file_list
                    # Check for versioned or old profile naming
                    has_va_profile = any(f.endswith("-Profile.vap") or f == "EliteMining-Profile.vap" for f in file_list)
                    has_userdb = "data/user_data.db" in file_list
                    has_journals = any(f.startswith("Journals/") and f.endswith(".log") for f in file_list)
                    has_config = "config.json" in file_list
                    
                    if not (has_presets or has_reports or has_bookmarks or has_va_profile or has_userdb or has_journals or has_config):
                        messagebox.showerror(t('dialogs.invalid_backup'), t('dialogs.invalid_backup_msg'))
                        return
                    
                    self._show_restore_options_dialog(backup_path, has_presets, has_reports, has_bookmarks, has_va_profile, has_userdb, has_journals, manifest, has_config)
                    
            except zipfile.BadZipFile:
                messagebox.showerror(t('dialogs.invalid_file'), t('dialogs.invalid_zip_msg'))
            except Exception as e:
                messagebox.showerror("Error", f"Failed to read backup file: {str(e)}")
                
        except Exception as e:
            messagebox.showerror("Restore Dialog Error", f"Failed to show restore dialog: {str(e)}")

    def _show_restore_options_dialog(self, backup_path: str, has_presets: bool, has_reports: bool, 
                                   has_bookmarks: bool, has_va_profile: bool, has_userdb: bool = False, has_journals: bool = False, manifest: Optional[Dict] = None, has_config: bool = False) -> None:
        """Show dialog to select what to restore from backup"""
        try:
            dialog = tk.Toplevel(self)
            dialog.withdraw()  # Hide initially to prevent blinking on wrong monitor
            dialog.title(t('dialogs.restore_title'))
            dialog.geometry("450x750")
            dialog.resizable(True, True)
            dialog.minsize(450, 750)
            dialog.configure(bg="#1e1e1e")
            
            # Set app icon if available
            try:
                icon_path = get_app_icon_path()
                if icon_path and os.path.exists(icon_path):
                    if icon_path.endswith('.ico'):
                        dialog.iconbitmap(icon_path)
                    elif icon_path.endswith('.png'):
                        dialog.iconphoto(False, tk.PhotoImage(file=icon_path))
            except Exception:
                pass
            
            # Center on parent, then make transient so it stays on top of main window
            dialog.update_idletasks()
            x = self.winfo_x() + (self.winfo_width() // 2) - (dialog.winfo_width() // 2)
            y = self.winfo_y() + (self.winfo_height() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")
            dialog.transient(self)
            dialog.deiconify()
            dialog.grab_set()
            
            # Title
            title_label = tk.Label(dialog, text=t('dialogs.restore_title'), 
                                 font=self._scaled_font(14, "bold"),
                                 bg="#1e1e1e", fg="#ff9800")
            title_label.pack(pady=15)
            
            # Backup info
            if manifest:
                backup_date = manifest.get("backup_date", "Unknown")
                app_version = manifest.get("app_version", "Unknown")
                info_text = f"{t('dialogs.backup_date')}: {backup_date[:19].replace('T', ' ')}\n{t('dialogs.app_version')}: {app_version}"
            else:
                info_text = f"{t('dialogs.backup_file')}: {os.path.basename(backup_path)}"
                
            info_label = tk.Label(dialog, text=info_text,
                                font=self._scaled_font(9),
                                bg="#1e1e1e", fg="#aaaaaa")
            info_label.pack(pady=(0, 10))
            
            # Instructions
            inst_label = tk.Label(dialog, text=t('dialogs.restore_instructions'),
                                font=self._scaled_font(10),
                                bg="#1e1e1e", fg="#aaaaaa")
            inst_label.pack(pady=(0, 20))
            
            # Restore options frame
            options_frame = tk.Frame(dialog, bg="#1e1e1e")
            options_frame.pack(pady=10)
            
            # Restore option variables - all default to unticked
            restore_presets = tk.IntVar(value=0)
            restore_reports = tk.IntVar(value=0)
            restore_bookmarks = tk.IntVar(value=0)
            restore_va_profile = tk.IntVar(value=0)
            restore_userdb = tk.IntVar(value=0)
            restore_journals = tk.IntVar(value=0)
            restore_config = tk.IntVar(value=0)
            restore_all = tk.IntVar(value=0)
            
            def on_restore_all_change():
                """Toggle all available checkboxes on/off based on Restore Everything state"""
                new_value = restore_all.get()
                if has_presets:
                    restore_presets.set(new_value)
                if has_reports:
                    restore_reports.set(new_value)
                if has_bookmarks:
                    restore_bookmarks.set(new_value)
                if has_va_profile:
                    restore_va_profile.set(new_value)
                if has_userdb:
                    restore_userdb.set(new_value)
                if has_journals:
                    restore_journals.set(new_value)
                if has_config:
                    restore_config.set(new_value)
            
            # Restore Everything checkbox
            all_cb = ThemedCheckbutton(options_frame, text=t('dialogs.restore_everything'),
                                  variable=restore_all,
                                  command=on_restore_all_change,
                                  bg="#1e1e1e", fg="#ffffff",
                                  selectcolor="#2a2a2a",
                                  activebackground="#2a2a2a",
                                  activeforeground="#ffffff",
                                  font=self._scaled_font(10, "bold"))
            all_cb.pack(anchor="w", pady=5)
            
            # Separator
            sep = tk.Frame(options_frame, height=1, bg="#ff9800")
            sep.pack(fill="x", pady=10)
            
            # Checkboxes for available items
            if has_presets:
                presets_cb = ThemedCheckbutton(options_frame, text=t('dialogs.ship_presets'),
                                          variable=restore_presets,
                                          bg="#1e1e1e", fg="#ffffff",
                                          selectcolor="#2a2a2a",
                                          activebackground="#2a2a2a",
                                          activeforeground="#ffffff",
                                          font=self._scaled_font(10))
                presets_cb.pack(anchor="w", pady=2)
            
            if has_reports:
                reports_cb = ThemedCheckbutton(options_frame, text=t('dialogs.mining_reports'),
                                          variable=restore_reports,
                                          bg="#1e1e1e", fg="#ffffff",
                                          selectcolor="#2a2a2a",
                                          activebackground="#2a2a2a",
                                          activeforeground="#ffffff",
                                          font=self._scaled_font(10))
                reports_cb.pack(anchor="w", pady=2)
            
            if has_bookmarks:
                bookmarks_cb = ThemedCheckbutton(options_frame, text=t('dialogs.mining_bookmarks'),
                                            variable=restore_bookmarks,
                                            bg="#1e1e1e", fg="#ffffff",
                                            selectcolor="#2a2a2a",
                                            activebackground="#2a2a2a",
                                            activeforeground="#ffffff",
                                            font=self._scaled_font(10))
                bookmarks_cb.pack(anchor="w", pady=2)
            
            if has_va_profile:
                va_profile_cb = ThemedCheckbutton(options_frame, text=t('dialogs.voiceattack_profile'),
                                             variable=restore_va_profile,
                                             bg="#1e1e1e", fg="#ffffff",
                                             selectcolor="#2a2a2a",
                                             activebackground="#2a2a2a",
                                             activeforeground="#ffffff",
                                             font=self._scaled_font(10))
                if sys.platform == "win32":
                    va_profile_cb.pack(anchor="w", pady=2)
            
            if has_userdb:
                userdb_cb = ThemedCheckbutton(options_frame, text=t('dialogs.user_database'),
                                          variable=restore_userdb,
                                          bg="#1e1e1e", fg="#ffffff",
                                          selectcolor="#2a2a2a",
                                          activebackground="#2a2a2a",
                                          activeforeground="#ffffff",
                                          font=self._scaled_font(10))
                userdb_cb.pack(anchor="w", pady=2)
            
            if has_journals:
                journals_cb = ThemedCheckbutton(options_frame, text=t('dialogs.journal_files'),
                                           variable=restore_journals,
                                           bg="#1e1e1e", fg="#ffffff",
                                           selectcolor="#2a2a2a",
                                           activebackground="#2a2a2a",
                                           activeforeground="#ffffff",
                                           font=self._scaled_font(10))
                journals_cb.pack(anchor="w", pady=2)
            
            if has_config:
                config_cb = ThemedCheckbutton(options_frame, text=t('dialogs.configuration'),
                                          variable=restore_config,
                                          bg="#1e1e1e", fg="#ffffff",
                                          selectcolor="#2a2a2a",
                                          activebackground="#2a2a2a",
                                          activeforeground="#ffffff",
                                          font=self._scaled_font(10))
                config_cb.pack(anchor="w", pady=2)
            
            # Warning label
            warning_label = tk.Label(dialog, 
                                   text=t('dialogs.restore_warning'),
                                   font=self._scaled_font(9, "bold"),
                                   bg="#1e1e1e", fg="#e74c3c")
            warning_label.pack(pady=(20, 5))
            
            # Restart info label
            restart_label = tk.Label(dialog, 
                                   text=t('dialogs.restart_info'),
                                   font=self._scaled_font(9),
                                   bg="#1e1e1e", fg="#888888")
            restart_label.pack(pady=(0, 10))
            
            # Buttons frame
            btn_frame = tk.Frame(dialog, bg="#1e1e1e")
            btn_frame.pack(pady=20)
            
            def on_restore():
                # Check if anything is selected
                restore_any = False
                if has_presets and restore_presets.get():
                    restore_any = True
                if has_reports and restore_reports.get():
                    restore_any = True
                if has_bookmarks and restore_bookmarks.get():
                    restore_any = True
                if has_va_profile and restore_va_profile.get():
                    restore_any = True
                if has_userdb and restore_userdb.get():
                    restore_any = True
                if has_journals and restore_journals.get():
                    restore_any = True
                if has_config and restore_config.get():
                    restore_any = True
                
                if not restore_any:
                    messagebox.showwarning(t('dialogs.no_selection'), t('dialogs.no_selection_msg'))
                    return
                
                # Confirm action
                from app_utils import centered_askyesno
                result = centered_askyesno(self, t('dialogs.confirm_restore'), 
                                           t('dialogs.confirm_restore_msg'))
                if not result:
                    return
                
                dialog.destroy()
                self._restore_from_backup(backup_path,
                                        restore_presets.get() if has_presets else False,
                                        restore_reports.get() if has_reports else False,
                                        restore_bookmarks.get() if has_bookmarks else False,
                                        restore_va_profile.get() if has_va_profile else False,
                                        restore_userdb.get() if has_userdb else False,
                                        restore_journals.get() if has_journals else False,
                                        restore_config.get() if has_config else False)
            
            def on_cancel():
                dialog.destroy()
            
            restore_btn = tk.Button(btn_frame, text=t('dialogs.restore_button'), command=on_restore,
                                  bg="#27ae60", fg="white", font=self._scaled_font(10, "bold"),
                                  width=18, cursor="hand2")
            restore_btn.pack(side=tk.LEFT, padx=10)
            
            cancel_btn = tk.Button(btn_frame, text=t('dialogs.cancel'), command=on_cancel,
                                 bg="#e74c3c", fg="white", font=self._scaled_font(10, "bold"),
                                 width=18, cursor="hand2")
            cancel_btn.pack(side=tk.LEFT, padx=10)
            
            # Bind escape key
            dialog.bind('<Escape>', lambda e: on_cancel())
            
            dialog.wait_window()
            
        except Exception as e:
            messagebox.showerror("Restore Options Error", f"Failed to show restore options: {str(e)}")

    def _restore_from_backup(self, backup_path: str, restore_presets: bool, 
                           restore_reports: bool, restore_bookmarks: bool, restore_va_profile: bool, restore_userdb: bool = False, restore_journals: bool = False, restore_config: bool = False) -> None:
        """Restore selected items from backup zip file"""
        try:
            app_data_dir = self._get_app_data_dir()
            restored_items = []
            restart_required = False
            
            with zipfile.ZipFile(backup_path, 'r') as zipf:
                restart_required = ((restore_config and "config.json" in zipf.namelist()) or
                                    (restore_userdb and "data/user_data.db" in zipf.namelist()))
                if restart_required and hasattr(self, 'prospector_panel') and self.prospector_panel.session_active:
                    self.prospector_panel._session_stop()
                # Restore ship presets
                if restore_presets:
                    settings_dir = os.path.join(app_data_dir, "Ship Presets")
                    os.makedirs(settings_dir, exist_ok=True)
                    
                    preset_files = [f for f in zipf.namelist() if f.startswith("Settings/") and f.endswith(".json")]
                    for file_path in preset_files:
                        file_name = os.path.basename(file_path)
                        target_path = os.path.join(settings_dir, file_name)
                        with open(target_path, 'wb') as f:
                            f.write(zipf.read(file_path))
                    
                    if preset_files:
                        restored_items.append(f"{len(preset_files)} Ship Presets")
                        self._refresh_preset_list()  # Refresh preset list
                
                # Restore mining reports
                if restore_reports:
                    reports_dir = os.path.join(app_data_dir, "Reports")
                    os.makedirs(reports_dir, exist_ok=True)
                    
                    report_files = [f for f in zipf.namelist() if f.startswith("Reports/")]
                    for file_path in report_files:
                        target_path = os.path.join(app_data_dir, file_path)
                        target_dir = os.path.dirname(target_path)
                        os.makedirs(target_dir, exist_ok=True)
                        with open(target_path, 'wb') as f:
                            f.write(zipf.read(file_path))
                    
                    if report_files:
                        restored_items.append(f"{len(report_files)} Report Files")
                
                # Restore mining bookmarks
                if restore_bookmarks and "mining_bookmarks.json" in zipf.namelist():
                    target_path = os.path.join(app_data_dir, "mining_bookmarks.json")
                    with open(target_path, 'wb') as f:
                        f.write(zipf.read("mining_bookmarks.json"))
                    restored_items.append("Mining Bookmarks")
                    # Restore BookmarkScreenshots folder
                    from path_utils import get_bookmark_screenshots_dir
                    ss_root = get_bookmark_screenshots_dir()
                    ss_entries = [n for n in zipf.namelist() if n.startswith("BookmarkScreenshots/")]
                    for entry in ss_entries:
                        rel = entry[len("BookmarkScreenshots/"):]
                        if not rel:
                            continue
                        dest = os.path.join(ss_root, rel)
                        os.makedirs(os.path.dirname(dest), exist_ok=True)
                        with open(dest, 'wb') as f:
                            f.write(zipf.read(entry))
                    # Refresh bookmarks display
                    if hasattr(self, 'prospector_panel') and self.prospector_panel:
                        self.prospector_panel._load_bookmarks()
                        self.prospector_panel._refresh_bookmarks()
                
                # Restore VoiceAttack profile
                if restore_va_profile:
                    profile_files = [name for name in zipf.namelist()
                                     if os.path.basename(name) == name and name.endswith("-Profile.vap")]
                    profile_dir = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(app_data_dir)
                    if getattr(sys, 'frozen', False) and os.path.basename(profile_dir).lower() == "configurator":
                        profile_dir = os.path.dirname(profile_dir)
                    if not getattr(sys, 'frozen', False):
                        dev_profile_dir = os.path.join(profile_dir, "Voiceattack Profile")
                        if os.path.isdir(dev_profile_dir):
                            profile_dir = dev_profile_dir
                    os.makedirs(profile_dir, exist_ok=True)
                    for profile_name in profile_files:
                        with open(os.path.join(profile_dir, profile_name), 'wb') as f:
                            f.write(zipf.read(profile_name))
                    if profile_files:
                        restored_items.append("VoiceAttack Profile")

                # Restore user database
                if restore_userdb and "data/user_data.db" in zipf.namelist():
                    userdb_dir = os.path.join(app_data_dir, "data")
                    os.makedirs(userdb_dir, exist_ok=True)
                    target_path = os.path.join(userdb_dir, "user_data.db")
                    import sqlite3
                    import tempfile
                    from contextlib import closing
                    with tempfile.TemporaryDirectory() as restore_dir:
                        snapshot = os.path.join(restore_dir, "user_data.db")
                        with open(snapshot, 'wb') as f:
                            f.write(zipf.read("data/user_data.db"))
                        with closing(sqlite3.connect(snapshot)) as source, closing(sqlite3.connect(target_path)) as target:
                            source.backup(target)
                    restored_items.append("User Database")
                
                # Restore journal files
                if restore_journals:
                    journal_files = [f for f in zipf.namelist() if f.startswith("Journals/") and f.endswith(".log")]
                    
                    if journal_files:
                        # Ask user where to restore journals
                        restore_location = filedialog.askdirectory(
                            title="Select where to restore journal files",
                            initialdir=os.path.expanduser("~")
                        )
                        
                        if restore_location:
                            os.makedirs(restore_location, exist_ok=True)
                            journal_count = 0
                            
                            for file_path in journal_files:
                                file_name = os.path.basename(file_path)
                                target_path = os.path.join(restore_location, file_name)
                                
                                with open(target_path, 'wb') as f:
                                    f.write(zipf.read(file_path))
                                journal_count += 1
                            
                            restored_items.append(f"Journal Files ({journal_count} files)")
                
                # Restore configuration through the shared cache before restarting.
                if restore_config and "config.json" in zipf.namelist():
                    restored_config = json.loads(zipf.read("config.json").decode("utf-8-sig"))
                    _save_cfg(restored_config)
                    flush_config()
                    restored_items.append("Configuration")
            
            if restored_items:
                items_text = ", ".join(restored_items)
                from app_utils import centered_message
                message = t('dialogs.restore_success_msg') + "\n" + items_text
                if restart_required:
                    message += "\n\n" + t('settings.restore_restart')
                centered_message(self, t('dialogs.restore_success'), message)
                self._set_status(f"Restored from backup: {items_text}")
                if restart_required:
                    self._restart_app()
            else:
                messagebox.showwarning("Nothing Restored", "No items were restored from the backup.")
                
        except Exception as e:
            messagebox.showerror("Restore Failed", f"Failed to restore from backup: {str(e)}")
