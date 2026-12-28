"""
Update checker module for EliteMining
Checks GitHub releases for new versions
"""

import logging
import requests
import threading
import time
import json
import os
import sys
import tempfile
import re
from pathlib import Path
from packaging import version
import tkinter as tk
from tkinter import messagebox
import webbrowser

log = logging.getLogger("EliteMining.UpdateChecker")

LINUX_ASSET = re.compile(r"EliteMining-(.+)-linux\.tar\.gz")

class UpdateChecker:
    """Handles checking for application updates"""
    
    def __init__(self, current_version: str, check_url: str, settings_dir: str = None):
        self.current_version = current_version
        self.check_url = check_url
        
        # Use provided settings directory or create one in user's app data
        if settings_dir:
            settings_path = Path(settings_dir)
        else:
            # Use writable app directory
            if getattr(sys, 'frozen', False):
                # Installer - use VA root app directory (writable)
                va_root = os.environ.get('VA_ROOT', '')
                if va_root:
                    settings_path = Path(va_root) / "Apps" / "EliteMining" / "app"
                else:
                    settings_path = Path(tempfile.gettempdir()) / "EliteMining"
            else:
                # Dev - use app directory  
                settings_path = Path(os.path.dirname(os.path.abspath(__file__)))
        
        settings_path.mkdir(exist_ok=True)
        self.last_check_file = settings_path / "last_update_check.json"
        
    def should_check_for_updates(self, interval_seconds: int = 86400) -> bool:
        """Check if enough time has passed since last update check"""
        try:
            if not self.last_check_file.exists():
                return True
                
            with open(self.last_check_file, 'r') as f:
                data = json.load(f)
                last_check = data.get('last_check', 0)
                
            return time.time() - last_check > interval_seconds
        except:
            return True
    
    def save_last_check_time(self):
        """Save current time as last check time"""
        try:
            data = {'last_check': time.time()}
            with open(self.last_check_file, 'w') as f:
                json.dump(data, f)
        except:
            pass
    
    def check_for_updates_async(self, parent_window=None, show_no_updates=False):
        """Check for updates in background thread"""
        def worker():
            try:
                self._check_for_updates(parent_window, show_no_updates)
            except Exception as e:
                log.error(f"Update check failed: {e}")
        
        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
    
    def _check_for_updates(self, parent_window=None, show_no_updates=False):
        """Check GitHub API for latest release"""
        try:
            log.info(f"Checking for updates... Current version: {self.current_version}")
            
            linux = sys.platform != 'win32'
            # GitHub's "latest" skips pre-releases, which is where Linux betas may be published
            url = self.check_url.removesuffix('/latest') if linux else self.check_url
            response = requests.get(url, timeout=10)
            if response.status_code != 200:
                log.warning(f"Update check failed: HTTP {response.status_code}")
                return
            
            if linux:
                latest_version, download_url = self._linux_release(response.json())
            else:
                release_data = response.json()
                latest_version = release_data.get('tag_name', '').lstrip('v')
                download_url = None

                # Find the .exe file in assets
                for asset in release_data.get('assets', []):
                    if asset['name'].endswith('.exe'):
                        download_url = asset['browser_download_url']
                        break

                if not download_url:
                    # Fallback to release page if no exe found
                    download_url = release_data.get('html_url')
            
            self.save_last_check_time()
            
            # Compare versions
            if self._is_newer_version(latest_version, self.current_version):
                # Show update notification
                if parent_window:
                    parent_window.after(0, self._show_update_dialog, 
                                      latest_version, download_url, parent_window)
                else:
                    log.info(f"Update available: {latest_version}")
            elif show_no_updates:
                if parent_window:
                    parent_window.after(0, self._show_no_updates_dialog, parent_window)
                else:
                    log.info("No updates available")
            
        except Exception as e:
            log.error(f"Update check error: {e}")
    
    def _linux_release(self, releases):
        """Version and page of the newest release holding a Linux archive."""
        found = []
        for release in releases:
            if release.get('draft'):
                continue
            for asset in release.get('assets', []):
                match = LINUX_ASSET.fullmatch(asset.get('name', ''))
                if match:
                    found.append((match.group(1), release.get('html_url')))
        return max(found, key=lambda item: version.parse(self._normalize(item[0])),
                   default=(self.current_version, None))

    def _is_newer_version(self, latest: str, current: str) -> bool:
        """Compare version strings"""
        try:
            return version.parse(self._normalize(latest)) > version.parse(self._normalize(current))
        except:
            # Fallback to string comparison
            return latest > current

    @staticmethod
    def _normalize(v: str) -> str:
        """Convert loose pre-release labels (e.g. "5.3.3 beta") to PEP 440 form
        (e.g. "5.3.3b0") so packaging.version can parse and compare them correctly."""
        v = v.strip()
        for label, pep440 in (("alpha", "a0"), ("beta", "b0"), ("rc", "rc0")):
            idx = v.lower().find(" " + label)
            if idx != -1:
                return v[:idx] + pep440
        return v
    
    def _show_update_dialog(self, latest_version: str, download_url: str, parent_window):
        """Show update available dialog"""
        try:
            from app_utils import centered_askyesno
            from localization import t
            result = centered_askyesno(
                parent_window,
                t('dialogs.update_available'),
                t('dialogs.update_available_msg').format(current=self.current_version, latest=latest_version)
            )
            
            if result and download_url:
                # Set flag to stop any pending background tasks (journal scan, etc.)
                if hasattr(parent_window, '_update_in_progress'):
                    parent_window._update_in_progress = True
                webbrowser.open(download_url)
        except:
            pass
    
    def _show_no_updates_dialog(self, parent_window):
        """Show no updates available dialog"""
        try:
            from app_utils import centered_message
            from localization import t
            centered_message(parent_window, t('dialogs.no_updates'), t('dialogs.latest_version').format(version=self.current_version))
        except:
            pass
    
    def manual_check(self, parent_window=None):
        """Manually check for updates (show result regardless)"""
        self.check_for_updates_async(parent_window, show_no_updates=True)