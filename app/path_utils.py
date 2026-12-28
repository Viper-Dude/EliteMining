"""
Centralized path utilities for EliteMining
Handles differences between development and installer environments

CRITICAL: All user data paths MUST go through these functions to ensure:
1. Correct location in dev vs installer mode
2. User data preservation during updates
3. Proper backup/restore functionality

USER DATA PATHS (must be preserved):
- Ship Presets: get_ship_presets_dir()
- Reports: get_reports_dir()
- Bookmarks: get_bookmarks_file()

APP RESOURCE PATHS (can be overwritten):
- Images: get_images_dir()
"""
import glob
import logging
import os
import re
import shutil
import subprocess
import sys

_JOURNAL_SUBDIR = ("Frontier Developments", "Elite Dangerous")
_ED_APP_ID = "359320"

def _windows_journal_candidates():
    """Saved Games as Windows reports it, then common translated folder names."""
    try:
        import ctypes
        import uuid
        from ctypes import wintypes

        # FOLDERID_SavedGames = {4C5C32FF-BB9D-43b0-B5B4-2D72E54EAAA4}
        folder_id = uuid.UUID('{4C5C32FF-BB9D-43b0-B5B4-2D72E54EAAA4}').bytes_le

        get_path = ctypes.windll.shell32.SHGetKnownFolderPath
        get_path.argtypes = [ctypes.c_char_p, wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(wintypes.LPWSTR)]

        path_ptr = wintypes.LPWSTR()
        if get_path(folder_id, 0, 0, ctypes.byref(path_ptr)) == 0:
            saved_games = path_ptr.value
            ctypes.windll.ole32.CoTaskMemFree(path_ptr)
            yield os.path.join(saved_games, *_JOURNAL_SUBDIR)
    except Exception as e:
        logging.getLogger(__name__).debug(f"Shell API method failed: {e}")

    home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    for name in ("Saved Games", "Gespeicherte Spiele", "Opgeslagen spellen", "Guardado juegos"):
        yield os.path.join(home, name, *_JOURNAL_SUBDIR)

def _proton_journal_candidates():
    """The game's Proton folder in each Steam library (standard and Flatpak Steam)."""
    home = os.path.expanduser("~")
    roots = [os.path.join(home, *parts) for parts in (
        (".local", "share", "Steam"),
        (".steam", "steam"),
        (".var", "app", "com.valvesoftware.Steam", ".local", "share", "Steam"),
    )]
    libraries = list(roots)
    for root in roots:
        try:
            with open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
                libraries += re.findall(r'"path"\s+"([^"]+)"', f.read())
        except OSError:
            pass
    for library in libraries:
        yield os.path.join(library, "steamapps", "compatdata", _ED_APP_ID, "pfx", "drive_c",
                           "users", "steamuser", "Saved Games", *_JOURNAL_SUBDIR)

def _newest_journal_time(folder):
    times = []
    for path in glob.glob(os.path.join(glob.escape(folder), "Journal.*.log")):
        try:
            times.append(os.path.getmtime(path))
        except OSError:
            pass
    return max(times, default=0)

def detect_journal_dir():
    """Return the game's journal folder, or None if it was not found."""
    if sys.platform == "win32":
        return next((p for p in _windows_journal_candidates() if os.path.isdir(p)), None)
    found = [p for p in _proton_journal_candidates() if os.path.isdir(p)]
    return max(found, key=_newest_journal_time, default=None)

def default_journal_dir():
    """The detected journal folder, or the standard location when there is none."""
    return detect_journal_dir() or os.path.join(os.path.expanduser("~"), "Saved Games", *_JOURNAL_SUBDIR)

def open_path(path):
    """Open a file or folder with the system's default program."""
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", path])

def get_app_data_dir():
    """Get the writable app data directory for both dev and installer"""
    if getattr(sys, 'frozen', False):
        # Installer version - try multiple methods to find the app directory
        va_root = os.environ.get('VA_ROOT')
        if va_root:
            return os.path.join(va_root, "app")
        else:
            # Fallback: use executable directory
            # In PyInstaller, sys.executable points to the .exe file
            # Structure: ...\EliteMining\Configurator\EliteMining.exe
            # We need: ...\EliteMining\app\
            exe_dir = os.path.dirname(sys.executable)
            
            # Check if we're in the Configurator subdirectory
            if os.path.basename(exe_dir).lower() == 'configurator':
                # Go up one level to EliteMining, then into app
                parent_dir = os.path.dirname(exe_dir)  # EliteMining folder
                app_dir = os.path.join(parent_dir, "app")
                if os.path.exists(app_dir):
                    return app_dir
            
            # Check if we're in an app subdirectory
            if os.path.basename(exe_dir).lower() == 'app':
                return exe_dir  # We're already in the app directory
            
            # Try app folder as subdirectory of current location
            app_dir = os.path.join(exe_dir, "app")
            if os.path.exists(app_dir):
                return app_dir
            
            # Last resort - use exe directory itself
            return exe_dir
    else:
        # Development version - use actual app directory
        return os.path.dirname(os.path.abspath(__file__))

def seed_user_database(data_dir):
    """Give a first start the bundled hotspot database; an update never replaces the player's own."""
    target = os.path.join(data_dir, "user_data.db")
    source = os.path.join(data_dir, "UserDb for install", "user_data.db")
    if os.path.exists(target) or not os.path.exists(source):
        return
    shutil.copyfile(source, target + ".part")
    os.replace(target + ".part", target)

def seed_ship_presets(data_dir, presets_dir):
    """Give a player without any presets the default ones; existing presets are never replaced."""
    source = os.path.join(data_dir, "Ship Presets for install")
    if not os.path.isdir(source) or any(name.lower().endswith(".json") for name in os.listdir(presets_dir)):
        return
    for name in os.listdir(source):
        shutil.copyfile(os.path.join(source, name), os.path.join(presets_dir, name))

def get_ship_presets_dir():
    """
    Get ship presets directory - ensures user presets are preserved
    User data location that should NOT be overwritten during updates
    """
    if getattr(sys, 'frozen', False):
        # Installer version - use VA root
        va_root = os.environ.get('VA_ROOT')
        if va_root:
            presets_dir = os.path.join(va_root, "app", "Ship Presets")
            # Ensure directory exists
            os.makedirs(presets_dir, exist_ok=True)
            return presets_dir
    else:
        # Development version - use local folder
        presets_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Ship Presets")
        os.makedirs(presets_dir, exist_ok=True)
        return presets_dir
    
    # Fallback - should rarely be used
    presets_dir = os.path.join(get_app_data_dir(), "Ship Presets")
    os.makedirs(presets_dir, exist_ok=True)
    return presets_dir

def get_reports_dir():
    """
    Get reports directory - user's mining session reports
    User data location that should NOT be overwritten during updates
    Protected by backup/restore system during updates
    """
    reports_dir = os.path.join(get_app_data_dir(), "Reports", "Mining Session")
    os.makedirs(reports_dir, exist_ok=True)
    return reports_dir

def get_bookmarks_file():
    """
    Get path to mining bookmarks JSON file
    User data file that should NOT be overwritten during updates
    Protected by backup/restore system during updates
    """
    return os.path.join(get_app_data_dir(), "mining_bookmarks.json")

def get_bookmark_screenshots_dir():
    """
    Get root directory for bookmark screenshots (user data).
    Structure: <app_data>/BookmarkScreenshots/<sanitized_system_body>/
    Protected by backup/restore system.
    """
    screenshots_dir = os.path.join(get_app_data_dir(), "BookmarkScreenshots")
    os.makedirs(screenshots_dir, exist_ok=True)
    return screenshots_dir

def get_images_dir():
    """
    Get images directory for app assets (logos, icons, etc.)
    These are app resources, NOT user data
    """
    return os.path.join(get_app_data_dir(), "Images")