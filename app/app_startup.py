"""App startup: splash status and dismissal, legacy file cleanup, config migration check, startup dialogs and database migrations (moved from main.py)."""

import os

from ui.dialogs import centered_info_dialog


class AppStartupMixin:
    def _set_splash_status(self, text: str) -> None:
        """Update the splash screen's status line, forcing an immediate repaint
        even though mainloop() hasn't started yet (update() pumps pending events)."""
        if self._splash and self._splash_status_var:
            try:
                self._splash_status_var.set(text)
                self._splash.update()
            except Exception:
                pass

    def _dismiss_splash(self):
        """Dismiss the startup splash screen and reveal the main window."""
        if self._splash:
            try:
                self._splash.destroy()
            except Exception:
                pass
            self._splash = None
            self._splash_photo = None
            self._splash_status_var = None
        # Restore geometry and reveal main window
        self._ui_scale_resize_ratio = 1.0
        self._restore_window_geometry()
        self.lift()
        # Now that the window has its real, restored position, it's safe to check
        # for pending database migrations and show any related notice dialogs
        # (centering on self would use stale/default geometry before this point)
        self.after(200, self._run_database_migrations)
        # Re-trigger sash initialization
        self._sash_initialized = False
        self._sidebar_sash_initialized = False
        self.after(300, self._reinitialize_sash_positions)
        # Apply stay-on-top AFTER splash is gone and window is fully visible
        self.after(500, self._apply_stay_on_top_after_init)
        self._watch_service_wake()

    def _cleanup_legacy_files(self):
        """Remove legacy files from older versions that are no longer used"""
        from path_utils import get_app_data_dir
        
        # Legacy files to clean up (removed in v4.6.7+)
        legacy_files = [
            # Old incremental journal scan state files (now using full scan)
            os.path.join(get_app_data_dir(), "last_app_close.json"),
            os.path.join(get_app_data_dir(), "last_journal_scan.json"),
            # Also check app directory for dev installs
            os.path.join(os.path.dirname(__file__), "last_app_close.json"),
            os.path.join(os.path.dirname(__file__), "last_journal_scan.json"),
            os.path.join(os.path.dirname(__file__), "journal_scan_state.py"),
            os.path.join(os.path.dirname(__file__), "incremental_journal_scanner.py"),
        ]
        
        for filepath in legacy_files:
            try:
                if os.path.exists(filepath):
                    os.remove(filepath)
                    print(f"[CLEANUP] Removed legacy file: {os.path.basename(filepath)}")
            except Exception as e:
                # Silently ignore errors (file in use, permissions, etc.)
                pass

    def _check_config_migration(self):
        """Check if config needs migration and perform it if necessary"""
        import logging
        from datetime import datetime
        
        log = logging.getLogger("EliteMining.Migration")
        
        try:
            from config import _load_cfg, needs_config_migration, migrate_config, _save_cfg, CONFIG_FILE
            
            # Log migration check start
            log.info(f"=== CONFIG MIGRATION CHECK START === {datetime.now().isoformat()}")
            log.info(f"Config file path: {CONFIG_FILE}")
            
            cfg = _load_cfg()
            current_version = cfg.get("config_version", "0.0.0")
            log.info(f"Current config version: {current_version}")
            
            if needs_config_migration(cfg):
                log.info(f"Migration needed from {current_version}")
                
                # Create backup
                import shutil
                backup_path = CONFIG_FILE + f".backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                try:
                    shutil.copy2(CONFIG_FILE, backup_path)
                    log.info(f"Config backup created: {backup_path}")
                except Exception as backup_error:
                    log.error(f"Failed to create backup: {backup_error}")
                
                # Perform migration
                migrated_cfg = migrate_config(cfg)
                log.info(f"About to save migrated config to: {CONFIG_FILE}")
                _save_cfg(migrated_cfg)
                log.info(f"Config saved successfully")
                
                # Clear config cache to force fresh reload
                import config
                config._cached_config = {}
                config._last_load_time = 0
                log.info(f"Config cache cleared to force fresh reload")
                
                new_version = migrated_cfg.get("config_version", "unknown")
                log.info(f"Config successfully migrated from {current_version} to {new_version}")
                
                # Add small delay before verification
                import time
                time.sleep(0.1)
                
                # Verify migration
                log.info(f"Verifying migration by reading from: {CONFIG_FILE}")
                verification_cfg = _load_cfg()
                verification_version = verification_cfg.get("config_version", "failed")
                if verification_version == new_version:
                    log.info(f"Migration verification successful: {verification_version}")
                else:
                    log.error(f"Migration verification failed: expected {new_version}, got {verification_version}")
                    log.error(f"Verification read from: {CONFIG_FILE}")
                    
            else:
                log.info(f"Config is up to date at version {current_version}")
            
            # Also run layout migration (separate from config version migration)
            try:
                from config import migrate_layout_settings
                migrate_layout_settings()
            except Exception as layout_error:
                log.warning(f"Layout migration failed: {layout_error}")
                
            log.info(f"=== CONFIG MIGRATION CHECK END === {datetime.now().isoformat()}")

            # Database migrations are scheduled from _dismiss_splash(), after window
            # geometry is restored - centering dialogs on self here would use stale geometry

        except Exception as e:
            log.error(f"Config migration check failed: {e}", exc_info=True)
            # Continue startup even if migration fails

    def _show_startup_dialog(self, dialog_fn, *args, **kwargs):
        """Run a blocking startup dialog while flagging it active, so other
        startup flows (e.g. VA profile update) can wait for it to close first."""
        self._startup_dialog_active = True
        try:
            return dialog_fn(*args, **kwargs)
        finally:
            self._startup_dialog_active = False

    def _run_database_migrations(self):
        """Run any pending database migrations"""
        import logging
        log = logging.getLogger("EliteMining.Migration")
        
        try:
            # Import all migrations
            from migrations.fix_metalic_typo import (
                is_migration_needed as metalic_needed,
                get_database_path,
                run_migration as run_metalic_migration
            )
            
            db_path = get_database_path()
            
            # Run Metalic typo fix migration (v4.82)
            if metalic_needed(db_path):
                log.info("[MIGRATION] Running 'Metalic' typo fix...")
                success = run_metalic_migration(db_path)
                if success:
                    log.info("[MIGRATION] ✓ 'Metalic' typo fix completed")
                    print("[MIGRATION v4.82] Fixed 'Metalic' -> 'Metallic' typo in database")
                else:
                    log.warning("[MIGRATION] 'Metalic' typo fix failed")
            else:
                log.debug("[MIGRATION] 'Metalic' typo fix not needed or already applied")

            # Show a one-time notice if the hotspot dataset merge (user_database.py) added new hotspots
            try:
                notice = getattr(self.cargo_monitor.user_db, 'last_hotspot_merge_notice', None)
                if notice:
                    backup_line = f"\n\nA backup of your previous database was saved to:\n{notice['backup_path']}" if notice.get('backup_path') else ""
                    self._show_startup_dialog(
                        centered_info_dialog,
                        self,
                        "Hotspot Database Updated",
                        f"Added {notice['inserted']} new community hotspots to your database.\n"
                        f"Your existing hotspots and visit history were not changed.{backup_line}"
                    )
                    self.cargo_monitor.user_db.last_hotspot_merge_notice = None
            except Exception as notice_error:
                log.warning(f"Could not show hotspot merge notice: {notice_error}")

        except Exception as e:
            log.error(f"Database migrations failed: {e}", exc_info=True)
            # Continue startup even if migration fails
