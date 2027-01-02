#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EliteMining - Elite Dangerous Mining Assistant
Copyright (C) 2024-2026 Viper-Dude

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program. If not, see <https://www.gnu.org/licenses/>.
"""
from ui.theme import modern_color
from ui.color_swatches import ColorSwatchPicker
from ui.segmented_selector import SegmentedSelector

import os
import sys
import logging
import faulthandler
from functools import partial

if sys.platform != "win32" and getattr(sys, "frozen", False):
    # PyInstaller points this at its bundled libraries, which can break the browser and other
    # system programs started from the app
    original_library_path = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
    os.environ.pop("LD_LIBRARY_PATH", None)
    if original_library_path is not None:
        os.environ["LD_LIBRARY_PATH"] = original_library_path

# Tk crashes on colour emoji fonts on some Linux systems, so this file leaves them out
LINUX_FONT_CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "linux_fonts.conf")
if sys.platform != "win32":
    os.environ.setdefault("FONTCONFIG_FILE", LINUX_FONT_CONFIG)

# Set DPI awareness BEFORE importing tkinter to prevent scaling issues
# Use System DPI awareness (1) for better compatibility with saved geometry
try:
    import ctypes
    # Use System DPI awareness - safer for multi-monitor and geometry restoration
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    try:
        # Fallback to older method
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass  # Non-Windows or older Windows version

# Initialize logging for installer version (per-session logs with auto-cleanup)
from logging_setup import setup_logging, install_exception_hooks, LOG_FORMAT, SafeRotatingFileHandler
log_file = setup_logging()  # Only activates when running as packaged executable
if log_file:
    try:
        print(f"[OK] Logging enabled: {log_file}")
    except UnicodeEncodeError:
        print(f"Logging enabled: {log_file}")

# Determine app directory for both PyInstaller and script execution
if hasattr(sys, '_MEIPASS'):
    app_dir = os.path.dirname(sys.executable)
else:
    app_dir = os.path.dirname(os.path.abspath(__file__))

import json
import glob
import re
import shutil
import datetime as dt
import logging
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from typing import Dict, Optional, Any, List
import sys
import threading
import time
import announcer

# Initialize localization system FIRST - before other imports that depend on it
try:
    from localization import init as init_localization, t as _t, get_language, get_station_types, get_sort_options, get_age_options, get_material, to_english
    init_localization()
    print(f"[MAIN] Localization initialized. Language: {get_language()}")
    print(f"[MAIN] Test translation: tabs.mining_session = {_t('tabs.mining_session')}")
    
    def t(key, **kwargs):
        """Safe translation function that won't crash if localization fails"""
        try:
            result = _t(key, **kwargs)
            return result
        except Exception as ex:
            log.error(f"[MAIN] t() error for {key}: {ex}")
            return key.split('.')[-1]  # Return last part of key as fallback
except Exception as e:
    print(f"[WARNING] Could not initialize localization: {e}")
    def t(key, **kwargs):
        """Fallback translation - returns last part of key"""
        return key.split('.')[-1]

# Now import modules that depend on localization
from ring_finder import RingFinder
from marketplace_api import MarketplaceAPI
from config import _load_cfg, _save_cfg, flush_config, load_saved_va_folder, save_va_folder, save_window_geometry, update_config_value
from version import get_version, UPDATE_CHECK_URL, UPDATE_CHECK_INTERVAL
from update_checker import UpdateChecker
from journal_parser import JournalParser
from app_utils import get_app_icon_path, get_app_data_dir, get_variables_dir, get_ship_presets_dir, compact_classic_button, enable_x11_mousewheel

# Import UI components from ui module
from ui.entry_context_menu import show_entry_context_menu
from ui.theme import THEME_ELITE_ORANGE, THEME_DARK_GRAY, get_theme_colors
from ui.tooltip import ToolTip
from ui.dialogs import set_translate_func

# Set up translation for dialogs module
set_translate_func(t)
from path_utils import get_ship_presets_dir, get_reports_dir, seed_user_database, seed_ship_presets


from overlays import (
    TextOverlay, CargoTextOverlay,
    _foreground_window_title, is_game_focused, _find_game_window_rect, get_game_monitor_offset,
)


APP_TITLE = "EliteMining"
APP_VERSION = "v5.9.6"
PRESET_INDENT = "   "  # spaces used to indent preset names

LOG_FILE = os.path.join(os.path.expanduser("~"), "EliteMining.log")
EXIT_TIMEOUT_SECS = 5

if not log_file:
    _handler = SafeRotatingFileHandler(LOG_FILE, maxBytes=512*1024, backupCount=3, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[_handler], format=LOG_FORMAT)
install_exception_hooks()
log = logging.getLogger("EliteMining")

# --- Firegroup letters and NATO mapping (files use NATO words) ---
from core.constants import (
    VA_VARS, VA_TTS_ANNOUNCEMENT, TOOL_ORDER,
    ANNOUNCEMENT_TOGGLES, TOGGLES, TIMERS, MINING_MATERIALS
)

# -------------------- Config helpers (persist VA folder, window geometry, etc.) --------------------

# -------------------- VA folder detection --------------------
def detect_va_folder_interactive(parent: tk.Tk) -> Optional[str]:
    saved = load_saved_va_folder()
    if saved:
        return saved
    
    # For installer/frozen mode, use executable location
    if getattr(sys, 'frozen', False):
        exe_dir = os.path.dirname(sys.executable)
        # Structure: ...\EliteMining\Configurator\EliteMining.exe
        # Need: ...\EliteMining
        if os.path.basename(exe_dir).lower() == 'configurator':
            app_root = os.path.dirname(exe_dir)  # Go up to EliteMining folder
            save_va_folder(app_root)
            return app_root
    else:
        # Dev mode: running from source - use project root (parent of 'app' folder)
        script_dir = os.path.dirname(os.path.abspath(__file__))
        if os.path.basename(script_dir).lower() == 'app':
            dev_root = os.path.dirname(script_dir)  # Go up to project root
            print(f"[DEV MODE] Using project root: {dev_root}")
            save_va_folder(dev_root)
            return dev_root
    
    # Try VA install locations
    candidates = [
        r"D:\SteamLibrary\steamapps\common\VoiceAttack 2\Apps\EliteMining",
        r"D:\SteamLibrary\steamapps\common\VoiceAttack\Apps\EliteMining",
        r"C:\Program Files (x86)\VoiceAttack\Apps\EliteMining",
    ]
    for c in candidates:
        if os.path.isdir(c):
            save_va_folder(c)
            return c
    
    # Ask user to select folder
    folder = filedialog.askdirectory(parent=parent, title="Select your EliteMining installation folder")
    if folder and os.path.isdir(folder):
        save_va_folder(folder)
        return folder
    return None

from cargo_monitor import CargoMonitor
import limpet_reminder
from route_tab import RouteTab

from prospector_panel import ProspectorPanel

# -------------------- Main GUI --------------------

from column_visibility_helper import ColumnVisibilityMixin, displayed_column
from voiceattack_controls_tab import VoiceAttackControlsTabMixin
from commodity_market_tab import CommodityMarketTabMixin
from distance_calculator_tab import DistanceCalculatorTabMixin
from star_systems_tab import StarSystemsTabMixin
from general_settings_tab import GeneralSettingsTabMixin
from ship_presets import ShipPresetsMixin
from backup_restore import BackupRestoreMixin
from app_dialogs import AppDialogsMixin
from announcements_tab import AnnouncementsTabMixin
from theme_language import ThemeLanguageMixin
from app_preferences import PreferencesMixin
from main_sidebar import MainSidebarMixin
from vr_window import VrWindow
from va_profile_update import VaProfileUpdateMixin
from va_bridge import VoiceAttackBridgeMixin
from system_tracking import SystemTrackingMixin
from journal_catchup import JournalCatchupMixin
from app_startup import AppStartupMixin
from service_status import MARKET_SERVICES, ServiceWakeChecks
from windows_resume import watch_windows_resume

class App(tk.Tk, ColumnVisibilityMixin, VoiceAttackControlsTabMixin, CommodityMarketTabMixin, DistanceCalculatorTabMixin, StarSystemsTabMixin,
          GeneralSettingsTabMixin, ShipPresetsMixin, BackupRestoreMixin, AppDialogsMixin,
          AnnouncementsTabMixin, ThemeLanguageMixin, PreferencesMixin, MainSidebarMixin, VaProfileUpdateMixin, VoiceAttackBridgeMixin,
          SystemTrackingMixin, JournalCatchupMixin, AppStartupMixin):
    def _set_dark_title_bar(self):
        """Placeholder - title bar uses default Windows styling (light/white)"""
        # Dark title bar was too black - keeping default Windows title bar
        pass
    
    def __init__(self) -> None:
        try:
            super().__init__()
            # Tk reads the font settings at its first font use; after that, remove the variable so
            # programs started from the app keep their own fonts
            if os.environ.get("FONTCONFIG_FILE") == LINUX_FONT_CONFIG:
                self.tk.call("font", "metrics", "TkDefaultFont")
                del os.environ["FONTCONFIG_FILE"]
            
            # Prevent window from stealing focus on startup (important for gaming)
            # Window starts hidden and is shown later without grabbing focus
            self.withdraw()

            # --- Show splash screen immediately so user sees something during init ---
            self._splash = None
            self._splash_photo = None  # prevent GC
            self._splash_status_var = None
            self._startup_dialog_active = False
            try:
                from PIL import Image, ImageTk
                from config import load_window_geometry
                _saved_geom = load_window_geometry()
                _geom_str = _saved_geom.get("geometry", "")
                _app_x, _app_y, _app_w, _app_h = 0, 0, 1350, 780
                if _geom_str:
                    import re as _re
                    _gm = _re.match(r'(\d+)x(\d+)\+(-?\d+)\+(-?\d+)', _geom_str)
                    if _gm:
                        _app_w, _app_h, _app_x, _app_y = int(_gm.group(1)), int(_gm.group(2)), int(_gm.group(3)), int(_gm.group(4))
                self._splash = tk.Toplevel(self)
                self._splash.overrideredirect(True)
                self._splash.attributes('-topmost', True)
                # Use module-level app_dir (local 'app_dir' assigned later in __init__ shadows the global)
                _app_dir = globals()['app_dir']
                if getattr(sys, 'frozen', False):
                    _splash_img_path = os.path.join(os.path.dirname(_app_dir), "app", "Images", "EliteMining_splash.png")
                else:
                    _splash_img_path = os.path.join(_app_dir, "Images", "EliteMining_splash.png")
                _pil_img = Image.open(_splash_img_path)
                _max_w, _max_h = 950, 560
                _pil_img.thumbnail((_max_w, _max_h), Image.LANCZOS)
                _sw, _sh = _pil_img.size
                self._splash_photo = ImageTk.PhotoImage(_pil_img)
                _sx = _app_x + (_app_w - _sw) // 2
                _sy = _app_y + (_app_h - _sh) // 2
                self._splash.configure(bg="#000000")
                tk.Label(self._splash, image=self._splash_photo, bd=0, bg="#000000").pack()
                self._splash_status_var = tk.StringVar(value="Starting EliteMining...")
                tk.Label(self._splash, textvariable=self._splash_status_var, bg="#000000",
                         fg="#cccccc", font=("Segoe UI", 9)).pack(pady=(0, 6))
                self._splash.update_idletasks()
                _sw = max(_sw, self._splash.winfo_reqwidth())
                _sh = self._splash.winfo_reqheight()
                _sx = _app_x + (_app_w - _sw) // 2
                _sy = _app_y + (_app_h - _sh) // 2
                self._splash.geometry(f"{_sw}x{_sh}+{_sx}+{_sy}")
                # Click anywhere to dismiss early
                self._splash.bind("<Button-1>", lambda e: self._dismiss_splash())
                self._splash.update()
            except Exception as _e:
                print(f"[SPLASH] Could not load splash image: {_e}")
                if self._splash:
                    try:
                        self._splash.destroy()
                    except Exception:
                        pass
                self._splash = None

            # Check and migrate config if needed on startup
            self._check_config_migration()
        except Exception as e:
            # Log error to file BEFORE showing dialog
            import traceback
            error_details = traceback.format_exc()
            try:
                crash_log_path = os.path.join(app_dir, "init_crash_log.txt")
                with open(crash_log_path, "w", encoding="utf-8") as f:
                    f.write(f"EliteMining Initialization Crash\n")
                    f.write(f"Time: {dt.datetime.now()}\n")
                    f.write(f"Error: {str(e)}\n\n")
                    f.write(error_details)
            except:
                pass
            
            # Try to show error dialog
            try:
                messagebox.showerror(
                    "EliteMining - Initialization Error",
                    f"Failed to initialize EliteMining:\n\n{str(e)}\n\n"
                    f"Crash log saved to:\n{crash_log_path}\n\n"
                    f"Please report this error."
                )
            except:
                pass
            raise

        # --- UI scale factor (applied to fonts/row heights below) ---
        from config import load_ui_scale
        self.ui_scale = load_ui_scale()  # 1.0 = 100%

        def _scaled_font(base_size, weight="normal"):
            size = round(base_size * self.ui_scale)
            return ("Segoe UI", size) if weight == "normal" else ("Segoe UI", size, weight)

        def _scaled_px(base_px):
            return round(base_px * self.ui_scale)

        self._scaled_font = _scaled_font
        self._scaled_px = _scaled_px

        # Scale Tk's named default fonts too — ttk.Entry/Combobox render their
        # text via TkTextFont/TkDefaultFont regardless of style.configure(font=...)
        if self.ui_scale != 1.0:
            import tkinter.font as tkfont
            for _font_name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkTooltipFont"):
                try:
                    _f = tkfont.nametofont(_font_name)
                    _f.configure(size=round(_f.cget("size") * self.ui_scale))
                except Exception:
                    pass

        # --- Force clam theme for Treeview so dark styling works on Windows ---
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass


        # --- Dark style for Spinbox ---
        style.configure("TSpinbox",
                        fieldbackground="#1e1e1e",
                        background="#1e1e1e",
                        foreground="#ffffff",
                        arrowcolor="#ffffff")

        # NOTE: TEntry and Treeview styling moved to after theme_colors is defined (see below)

        # --- Dark style for Scrollbars ---
        style.configure("Vertical.TScrollbar",
                        background="#000000",
                        troughcolor="#000000",
                        bordercolor="#000000",
                        arrowcolor="#ffffff",
                        width=12)
        
        # Configure just the thumb (draggable box)
        style.element_create("Vertical.Scrollbar.thumb", "from", "clam")
        style.layout("Vertical.TScrollbar", [
            ('Vertical.Scrollbar.trough', {'children': [
                ('Vertical.Scrollbar.thumb', {'expand': '1'})
            ]})
        ])
        style.configure("Vertical.Scrollbar.thumb", background="#4a4a4a")
        style.map("Vertical.TScrollbar", 
                  background=[("active", "#000000")])
        style.map("Vertical.Scrollbar.thumb",
                  background=[("active", "#666666")])

        # NOTE: darkrow tag configured later after tree is created

        # --- Green accent button style (like ring finder buttons) ---
        style.configure("Accent.TButton",
                        background="#2a4a2a",     # Green tint
                        foreground="#e0e0e0",
                        borderwidth=1,
                        relief="raised",
                        font=_scaled_font(9))
        style.map("Accent.TButton",
                  background=[("active", "#3a5a3a"), ("pressed", "#1a3a1a")],
                  foreground=[("active", "#ffffff"), ("pressed", "#ffffff")],
                  relief=[("pressed", "sunken")])

        # Default button style
        style.configure("TButton",
                        font=_scaled_font(9))


        # --- Force clam theme for Notebook to allow tab styling ---
        try:
            style.theme_use("clam")
        except Exception as e:
            log.error("Theme switch failed: %s", e)

        # Configure horizontal scrollbar too
        style.configure("Horizontal.TScrollbar",
                        background="#000000",
                        troughcolor="#000000",
                        bordercolor="#000000",
                        arrowcolor="#ffffff",
                        width=12)
        
        style.element_create("Horizontal.Scrollbar.thumb", "from", "clam")
        style.layout("Horizontal.TScrollbar", [
            ('Horizontal.Scrollbar.trough', {'children': [
                ('Horizontal.Scrollbar.thumb', {'expand': '1'})
            ]})
        ])
        style.configure("Horizontal.Scrollbar.thumb", background="#4a4a4a")
        style.map("Horizontal.TScrollbar", 
                  background=[("active", "#000000")])
        style.map("Horizontal.Scrollbar.thumb",
                  background=[("active", "#666666")])

        # NOTE: TNotebook styling moved below after theme colors are loaded


        # --- Theme setup based on config ---
        from config import load_theme
        self.current_theme = load_theme()  # 'elite_orange' or 'dark_gray'
        
        # Get centralized theme colors (defined at top of file)
        theme = get_theme_colors(self.current_theme)
        
        # Extract commonly used colors for convenience
        dark_bg = theme["bg"]
        dark_fg = theme["fg"]
        accent = theme["bg_accent"]
        btn_fg = theme["btn_fg"]
        selection_bg = theme["selection_bg"]
        selection_fg = theme["selection_fg"]
        
        # Store full theme colors for access elsewhere
        self.theme_colors = theme
        
        style.configure(".", background=dark_bg, foreground=dark_fg)
        style.configure("TLabel", background=dark_bg, foreground=dark_fg)
        style.configure("TFrame", background=dark_bg)
        
        # Theme-aware Notebook tab styling
        style.configure("TNotebook", background=accent, borderwidth=0)
        style.configure("TNotebook.Tab",
                        background=accent,
                        foreground=dark_fg,
                        padding=[_scaled_px(8), _scaled_px(4)],
                        relief="raised",
                        borderwidth=1,
                        font=_scaled_font(9))
        style.map("TNotebook.Tab",
                   background=[("selected", dark_bg)],
                   foreground=[("selected", dark_fg)])

        # Custom dark button style
        style.configure("Dark.TButton", background="#333333", foreground=btn_fg, font=_scaled_font(9, "bold"))
        style.configure("Small.TButton", padding=(4, 0), font=_scaled_font(8))
        style.map("Dark.TButton",
                   background=[("active", "#444444"), ("disabled", "#1a1a1a")],
                   foreground=[("disabled", "#666666")])

        style.configure("TCheckbutton", background=dark_bg, foreground=dark_fg)
        style.configure("TRadiobutton", background=dark_bg, foreground=dark_fg)
        style.configure("TCombobox", fieldbackground=dark_bg, background=accent, foreground=dark_fg, font=_scaled_font(9))
        style.map("TCombobox",
                   fieldbackground=[("disabled", dark_bg), ("readonly", dark_bg)],
                   foreground=[("disabled", "#666666"), ("readonly", dark_fg)])

        self.bind_class("Treeview", "<Escape>", lambda e: e.widget.selection_remove(*e.widget.selection()), add="+")
        for widget_class in ("Entry", "TEntry", "TCombobox"):
            self.bind_class(widget_class, "<Button-3>", show_entry_context_menu, add="+")

        # Apply dark theme to classic widgets too
        self.option_add("*Listbox.background", dark_bg)
        self.option_add("*Listbox.foreground", dark_fg)
        self.option_add("*Entry.background", accent)
        self.option_add("*Entry.foreground", dark_fg)
        self.option_add("*Text.background", dark_bg)
        self.option_add("*Text.foreground", dark_fg)
        self.option_add("*TMenubutton.background", dark_bg)
        self.option_add("*TMenubutton.foreground", dark_fg)
        self.option_add("*Checkbutton.background", dark_bg)
        self.option_add("*Checkbutton.foreground", dark_fg)
        self.option_add("*Checkbutton.selectColor", "#333333")
        self.option_add("*Checkbutton.activeBackground", dark_bg)
        self.option_add("*Checkbutton.activeForeground", dark_fg)

        # --- Dark style for Entry fields (theme-aware) ---
        style.configure("TEntry",
                        fieldbackground=dark_bg,
                        foreground=dark_fg,
                        insertcolor=dark_fg,
                        font=_scaled_font(9))

        # Global Treeview styling (theme-aware)
        style.configure("Treeview",
                        background=dark_bg,
                        fieldbackground=dark_bg,
                        foreground=dark_fg,
                        borderwidth=0,
                        font=_scaled_font(9),
                        rowheight=_scaled_px(25))  # Base row height scaled by ui_scale
        style.map("Treeview",
                   background=[("selected", selection_bg)],
                   foreground=[("selected", selection_fg)])

        style.configure("Treeview.Heading",
                        background=accent,
                        foreground=dark_fg,
                        relief="raised",
                        font=_scaled_font(9, "bold"))
        style.map("Treeview.Heading",
                   background=[("active", "#333333"), ("pressed", dark_bg)],
                   foreground=[("active", dark_fg), ("pressed", dark_fg)])

        if self.current_theme in ("modern", "modern_slate", "modern_orange"):
            self._apply_modern_styles(style, theme, _scaled_font, _scaled_px)
            try:
                from ui.modern_widgets import install_modern_buttons
                install_modern_buttons()
            except Exception:
                log.exception("Modern button install failed")
            self.option_add("*TCombobox*Listbox.background", theme["panel"])
            self.option_add("*TCombobox*Listbox.foreground", theme["fg"])
            self.option_add("*TCombobox*Listbox.selectBackground", theme["selection_bg"])
            self.option_add("*TCombobox*Listbox.selectForeground", theme["selection_fg"])

        self.title(APP_TITLE)
        self.resizable(True, True)
        self.minsize(1050, 680)  # The width is replaced by _fit_min_width() once the tabs are built
        
        # Withdraw window initially to prevent flash on wrong monitor
        self.withdraw()
        
        # Set window class name for better Windows integration (PowerToys compatibility)
        try:
            self.wm_class("EliteMining", "EliteMining")
        except:
            pass
        
        # Set additional window attributes for better Windows tool compatibility
        try:
            # Make window more recognizable to Windows tools like PowerToys
            self.attributes('-toolwindow', False)  # Show in taskbar
            # Don't use focus_force() - it steals focus from game when app starts
        except Exception as e:
            log.error(f"Window attributes setup failed: {e}")

        # Don't restore geometry here - will be done after widgets load
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Two-column layout: balanced dashboard + narrower presets sidebar
        self.columnconfigure(0, weight=2, minsize=300)   # Dashboard content (tabs) - balanced
        self.columnconfigure(1, weight=1, minsize=250)   # Ship Presets sidebar - narrower
        self.rowconfigure(0, weight=1)
        self.rowconfigure(1, weight=0)      # CMDR info / buttons row
        self.rowconfigure(2, weight=0)      # Status bar

        # Resolve installation folder (VA or standalone)
        self.va_root = detect_va_folder_interactive(self)
        if not self.va_root:
            messagebox.showerror("Installation folder not found", "No EliteMining installation folder selected.")
            self.destroy()
            return
        
        # Use centralized path utilities for consistent dev/installer handling
        self.vars_dir = get_variables_dir()  # Variables folder (dev-aware)
        self.settings_dir = get_ship_presets_dir()  # Ship Presets (dev-aware)
        
        # Load commodities database for trade market tab
        self.commodities_data = {}
        try:
            # Use get_app_data_dir() for installer compatibility
            if getattr(sys, 'frozen', False):
                commodities_path = os.path.join(get_app_data_dir(), 'data', 'commodities.json')
            else:
                commodities_path = os.path.join(os.path.dirname(__file__), 'data', 'commodities.json')
            with open(commodities_path, 'r', encoding='utf-8') as f:
                self.commodities_data = json.load(f)
            log.info(f"Loaded {len(self.commodities_data)} commodity categories")
        except Exception as e:
            log.error(f"Failed to load commodities.json: {e}")
            self.commodities_data = {}
            
        # Initialize cargo monitor with correct app directory (after va_root is set)
        self._set_splash_status("Preparing hotspot database...")
        app_dir = get_app_data_dir() if getattr(sys, 'frozen', False) else None
        self.cargo_monitor = CargoMonitor(update_callback=self._on_cargo_changed,
                                        capacity_changed_callback=self._on_cargo_capacity_detected,
                                        ship_info_changed_callback=self._on_ship_info_changed,
                                        app_dir=app_dir)
        # Set the main app reference so cargo monitor can access prospector panel later
        self.cargo_monitor.main_app_ref = self
        self.cargo_monitor.add_journal_listener(self._on_journal_pledge_events)
        limpet_reminder.attach(self)
        self._set_splash_status("Preparing interface...")

        # Centralized current system tracking (single source of truth)
        self.current_system = ""
        self.current_system_coords = None
        
        # Only create Variables folder if it's in a VA installation path
        if 'VoiceAttack' in self.va_root or os.path.exists(os.path.join(self.va_root, '..', 'VoiceAttack.exe')):
            os.makedirs(self.vars_dir, exist_ok=True)
        
        os.makedirs(self.settings_dir, exist_ok=True)

        # Set window icon using centralized function
        try:
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                self.iconbitmap(icon_path)
            elif icon_path and icon_path.endswith('.png'):
                self.iconphoto(False, tk.PhotoImage(file=icon_path))
        except Exception as e:
            log.error("Icon load failed: %s", e)


        # Model vars
        self.tool_fg: Dict[str, tk.StringVar] = {t: tk.StringVar(value="") for t in TOOL_ORDER}
        self.tool_btn: Dict[str, tk.IntVar] = {t: tk.IntVar(value=0) for t in TOOL_ORDER if VA_VARS[t]["btn"] is not None}
        self.toggle_vars: Dict[str, tk.IntVar] = {name: tk.IntVar(value=0) for name in TOGGLES}
        self.timer_vars: Dict[str, tk.Variable] = {
            name: (tk.DoubleVar(value=0.0) if name in self._DECIMAL_TIMERS else tk.IntVar(value=0))
            for name in TIMERS}
        
        # Additional mining control variables (initialized once, not recreated in _build_timers_tab)
        self.laser_extra_repeat_var = tk.IntVar(value=1)
        self.prospector_delay_var = tk.DoubleVar(value=2.6)
        self.thrust_upduration_var = tk.DoubleVar(value=1.5)
        self.thrust_closed_var = tk.DoubleVar(value=1.6)
        self.thrust_open_var = tk.DoubleVar(value=3.8)
        self._ship_diff_widgets = []  # (widget, colour option, normal value, preset data paths[, only-if callable])
        self._ship_diff_tint_pending = False
        
        # Announcement toggles (moved from TOGGLES to Text Overlay section)
        self.announcement_vars: Dict[str, tk.IntVar] = {name: tk.IntVar(value=0) for name in ANNOUNCEMENT_TOGGLES}
        
        # Load saved announcement values before setting up traces
        self._load_announcement_settings()
        
        # Main announcement toggle (master control for all announcements)
        self.main_announcement_enabled = tk.IntVar(value=1)  # Default enabled
        self._load_main_announcement_preference()
        self.main_announcement_enabled.trace('w', self._on_main_announcement_toggle)
        
        # Tracing will be set up after loading from .txt files
        
        # Tooltip enable/disable
        self.tooltips_enabled = tk.IntVar(value=1)  # Default enabled
        self._load_tooltip_preference()
        self.tooltips_enabled.trace('w', self._on_tooltip_toggle)
        
        # Stay on top toggle
        self.stay_on_top = tk.IntVar(value=0)  # Default disabled
        self._load_stay_on_top_preference()
        self.stay_on_top.trace('w', self._on_stay_on_top_toggle)
        
        # Auto-scan journals on startup
        self.auto_scan_journals = tk.IntVar(value=1)  # Default enabled
        self._load_auto_scan_preference()
        self.auto_scan_journals.trace('w', self._on_auto_scan_toggle)
        
        # Auto-search hotspots after FSD jump (syncs with ring_finder)
        self.auto_search_enabled = tk.BooleanVar(value=False)
        self._load_auto_search_preference()
        
        # Auto-switch tabs on ring entry/exit
        self.auto_switch_tabs = tk.IntVar(value=1)  # Default enabled
        self._load_auto_switch_tabs_preference()
        self.auto_switch_tabs.trace('w', self._on_auto_switch_tabs_toggle)
        self._last_ui_activity = time.monotonic()
        enable_x11_mousewheel(self)
        for sequence in ('<KeyPress>', '<ButtonPress>', '<MouseWheel>', '<Motion>'):
            self.bind_all(sequence, self._record_ui_activity, add='+')

        # Show Ring Finder Auto Prices on the text overlay (syncs with ring_finder)
        self.auto_prices_overlay = tk.IntVar(value=1 if _load_cfg().get("auto_prices_overlay", False) else 0)
        self.auto_prices_overlay.trace('w', self._on_auto_prices_overlay_toggle)
        self.auto_prices_overlay_duration = tk.IntVar(value=int(_load_cfg().get("auto_prices_overlay_duration", 20)))
        self.auto_prices_overlay_duration.trace('w', self._on_auto_prices_overlay_duration_change)

        # Auto-start session on first prospector launch
        self.auto_start_session = tk.IntVar(value=1)  # Default enabled
        self._load_auto_start_preference()
        self.auto_start_session.trace('w', self._on_auto_start_toggle)
        
        # Prompt to end session when cargo full and idle
        self.prompt_on_cargo_full = tk.IntVar(value=1)  # Default enabled
        self._load_prompt_on_full_preference()
        self.prompt_on_cargo_full.trace('w', self._on_prompt_on_full_toggle)
        
        # Text overlay enable/disable, transparency, and color
        self.text_overlay_enabled = tk.IntVar(value=1)  # Default enabled
        self.text_overlay_transparency = tk.IntVar(value=90)  # Default 90% (0.9 alpha)
        self.text_overlay_color = tk.StringVar(value="White")  # Default white
        self.text_overlay_duration = tk.IntVar(value=7)  # Default 7 seconds (range: 5-30)
        self.overlay_mode = tk.StringVar(value="enhanced")  # "standard" or "enhanced" prospector overlay
        self.prospector_show_all = tk.IntVar(value=0)  # 0=threshold only, 1=all materials
        
        # EDDN sending enable/disable
        self.eddn_send_enabled = tk.IntVar(value=1 if _load_cfg().get("eddn_send_enabled", True) else 0)
        
        # Color options optimized for colorblind accessibility - subdued brightness
        self.color_options = {
            "White": "#E8E8E8",        # Soft white - high contrast but not harsh
            "Yellow": "#D4D400",       # Muted yellow, works for most colorblind types
            "Orange": "#CC7000",       # Deuteranopia/Protanopia friendly, less bright
            "Light Blue": "#6BB6D6",   # Tritanopia friendly, softer contrast
            "Light Green": "#7ACC7A",  # Gentle green, readable
            "Light Gray": "#B8B8B8",   # Subtle but readable
            "Cyan": "#00CCCC",         # Softer cyan, colorblind friendly
            "Magenta": "#CC00CC"       # Muted magenta, distinct from most backgrounds
        }
        
        # Text size options for overlay
        self.text_overlay_size = tk.StringVar(value="Normal")  # Default normal size
        self.size_options = {
            "Small": 10,      # Small text (reduced from 12)
            "Normal": 13,     # Normal text
            "Large": 15       # Large text
        }
        
        # Initialize text overlay for TTS announcements (before loading preferences)
        self.text_overlay = TextOverlay()
        self.cargo_text_overlay = CargoTextOverlay()
        self.vr_window_enabled = tk.BooleanVar(value=False)
        self.vr_window_text_size = tk.StringVar(value="Normal")
        self.vr_window = VrWindow(self)
        
        # Setup keyboard shortcuts
        self._setup_keyboard_shortcuts()
        
        # Cargo monitor preferences
        self.cargo_max_capacity = tk.IntVar(value=200)
        self.cargo_show_in_overlay = tk.BooleanVar(value=True)
        self.overlay_only_game_focused = tk.BooleanVar(value=True)
        self.cargo_overlay_show_value = tk.BooleanVar(value=True)
        self.cargo_overlay_show_eta = tk.BooleanVar(value=True)
        self.cargo_text_overlay.focus_blocked = lambda: self.overlay_only_game_focused.get() and not is_game_focused()
        self.hide_overlays_in_supercruise = tk.BooleanVar(value=False)
        self.overlay_only_mining_session = tk.BooleanVar(value=False)
        self._in_supercruise = False  # Track current supercruise state

        self._load_cargo_preferences()
        pending_capacity = getattr(self, '_pending_detected_capacity', None)
        if pending_capacity is not None:
            self._pending_detected_capacity = None
            try:
                self._on_cargo_capacity_detected(pending_capacity)
            except Exception:
                log.exception("Applying detected cargo capacity at startup failed")

        self._load_text_overlay_preference()
        self.text_overlay_enabled.trace('w', self._on_text_overlay_toggle)
        self._load_vr_window_preference()
        self.vr_window_enabled.trace('w', self._on_vr_window_toggle)
        self.vr_window_text_size.trace('w', self._on_vr_window_text_size_change)
        self.text_overlay_transparency.trace('w', self._on_transparency_change)
        self.text_overlay_color.trace('w', self._on_color_change)
        self.text_overlay_size.trace('w', self._on_size_change)
        self.text_overlay_duration.trace('w', self._on_duration_change)
        self.overlay_mode.trace('w', self._on_overlay_mode_change)
        self.prospector_show_all.trace('w', self._on_show_all_change)
        
        # Cargo monitor traces
        self.cargo_max_capacity.trace('w', self._on_cargo_capacity_change)
        self.cargo_show_in_overlay.trace('w', self._on_cargo_overlay_toggle)
        self.hide_overlays_in_supercruise.trace('w', lambda *a: self._save_cargo_preferences())

        # Setup keyboard shortcuts
        self._setup_keyboard_shortcuts()
        
        # Initialize update checker with app directory (not settings dir)
        update_dir = get_app_data_dir()
        self.update_checker = UpdateChecker(get_version(), UPDATE_CHECK_URL, update_dir)
        
        # Marketplace finder removed - using external sites ( edtools.cc) instead
        # No local database needed - simpler and more reliable
        
        # Initialize EDDN sender for sharing data back to community
        from eddn_sender import EDDNSender
        self.eddn_sender = EDDNSender(
            commander_name="EliteMining User",  # Will be updated from journal
            app_name="EliteMining",
            app_version=get_version()
        )
        self.eddn_sender.set_enabled(self.eddn_send_enabled.get() == 1)
        print(f"[OK] EDDN sender {'enabled' if self.eddn_send_enabled.get() == 1 else 'disabled'}")
        
        # Initialize EDDN listener for real-time market data
        from eddn_listener import EDDNListener
        eddn_cache_path = os.path.join(get_app_data_dir(), "data", "marketplace_cache.db")
        os.makedirs(os.path.dirname(eddn_cache_path), exist_ok=True)
        self.eddn_listener = EDDNListener(eddn_cache_path)
        self.cargo_monitor.start_carrier_names(eddn_cache_path)
        self.cargo_monitor.start_asteroid_log(self.cargo_monitor.user_db.db_path,
                                              os.path.join(get_reports_dir(), "sessions_index.csv"))
        self.eddn_listener.start()
        print(f"[OK] EDDN listener started (real-time market data) -> {eddn_cache_path}")
        
        # Make the EDDN cache path available to MarketplaceAPI and SystemFinderAPI
        from marketplace_api import MarketplaceAPI
        MarketplaceAPI.EDDN_CACHE_PATH = eddn_cache_path
        MarketplaceAPI.USER_DB_PATH = self.cargo_monitor.user_db.db_path
        from system_finder_api import SystemFinderAPI
        SystemFinderAPI.EDDN_CACHE_PATH = eddn_cache_path
        import service_status
        service_status.status_callback = self._queue_search_service_status
        import edsm_powerplay
        SystemFinderAPI.EDSM_PP_PATH = os.path.join(get_app_data_dir(), "data", "edsm_powerplay.db")
        edsm_powerplay.start(SystemFinderAPI.EDSM_PP_PATH, SystemFinderAPI._normalize_power_name)

        # Wire the EDDN cache path into the live journal parser so every FSDJump the player
        # makes is also written directly to system_powerplay (no EDDN round-trip needed).
        # Then backfill from recent journal files so searches have PP data immediately.
        if hasattr(self, 'cargo_monitor') and self.cargo_monitor and \
                hasattr(self.cargo_monitor, 'journal_parser') and self.cargo_monitor.journal_parser:
            self.cargo_monitor.journal_parser.eddn_cache_path = eddn_cache_path

            def _backfill_pp():
                try:
                    jp = self.cargo_monitor.journal_parser
                    count = jp.scan_recent_journals_for_powerplay()
                    if count:
                        print(f"[OK] Journal PP backfill: {count} systems loaded from local journals")
                except Exception as e:
                    log.warning(f"[WARN] Journal PP backfill failed: {e}")

            threading.Thread(target=_backfill_pp, daemon=True).start()

            # The worker only stores its answer; _apply_startup_pledge picks it up. Any Tk
            # call from a worker fails until mainloop runs, and building the window takes longer.
            self._journal_pledge_result = []

            def _lookup_pledge():
                try:
                    pledge = self.cargo_monitor.journal_parser.latest_pledged_power()
                except Exception as e:
                    log.warning(f"[WARN] Journal pledge lookup failed: {e}")
                    pledge = None
                self._journal_pledge_result.append(pledge)

            threading.Thread(target=_lookup_pledge, daemon=True).start()

        # Initialize API uploader for session/hotspot sharing
        from api_uploader import APIUploader
        self.api_uploader = APIUploader()
        if self.api_uploader.enabled:
            print(f"[OK] API uploader enabled - endpoint: {self.api_uploader.api_url}")
            # Retry any queued uploads from previous sessions
            self.after(3000, lambda: self.api_uploader.retry_queued_uploads(background=True))
        else:
            print(f"API uploader disabled")
        
        # Initialize market handler for Market.json processing
        from market_handler import MarketHandler
        self.market_handler = MarketHandler(self.eddn_sender)
        
        # Initialize VoiceAttack variables manager
        from va_variables import VAVariablesManager
        self.va_variables = None  # Will be initialized after UI is built
        
        # Build UI - ProspectorPanel will scan latest journal and populate current_system
        self._set_splash_status("Building interface...")
        self._build_ui()
        self._ship_presets_ready = True
        self.after_idle(self._handle_ship_info_changed)

        carrier_parser = self.cargo_monitor.journal_parser
        # Market.json is read on a worker thread; carrier data is only changed on the UI thread
        self.market_handler.on_market_data = lambda market: self.after(0, carrier_parser.process_carrier_market, market)

        # Watch for Market.json changes to send to EDDN
        # Must be AFTER _build_ui() so prospector_panel.journal_dir is available
        from file_watcher import get_file_watcher
        file_watcher = get_file_watcher()
        journal_dir = self.prospector_panel.journal_dir if hasattr(self, 'prospector_panel') else None
        if journal_dir and os.path.exists(journal_dir):
            file_watcher.add_watch(journal_dir, self._on_journal_file_change)
            print(f"[OK] Watching journal directory for Market.json updates")
            # Prime EDDN sender with LoadGame from the latest journal — required so
            # gameversion/gamebuild are populated before the first Market.json event arrives.
            if self.eddn_sender.prime_from_journal(journal_dir):
                print(f"[OK] EDDN sender primed from journal (CMDR={self.eddn_sender.commander_name}, version={self.eddn_sender.game_version})")
            else:
                print(f"[WARN] EDDN sender could not find LoadGame in recent journals — commodity uploads will be deferred until next LoadGame")
            self.market_handler.prime_from_journal(journal_dir)
            # Process existing Market.json on startup — covers the case where the player
            # was already docked at a market before EliteMining was launched.
            market_path = os.path.join(journal_dir, 'Market.json')
            if os.path.exists(market_path) and hasattr(self, 'market_handler'):
                threading.Thread(target=self.market_handler.process_market_file,
                                 args=(market_path,), daemon=True).start()
                print(f"[OK] Queued existing Market.json for startup processing")
        else:
            print(f"[WARN] Could not set up EDDN file watcher - journal_dir not available")
        
        # Clean up legacy files from older versions
        self._cleanup_legacy_files()
        
        # Set current system from ProspectorPanel's scan (already done during UI build)
        # ProspectorPanel._read_initial_location_from_journal() scans the latest file efficiently
        # Use that result instead of doing another expensive full-file scan
        # Note: prospector_panel.last_system may not be populated yet - check is done in _check_offline_arrival()
        if hasattr(self, 'prospector_panel') and self.prospector_panel and self.prospector_panel.last_system:
            self.current_system = self.prospector_panel.last_system
        
        # Initialize VoiceAttack variables after UI is built
        self.after(500, self._initialize_va_variables)
        
        # Check for updates after UI is ready (automatic check once per day)
        self.after(4000, self._check_for_updates_startup)  # Check after splash is dismissed (splash=2s)
        
        # Full journal scan runs first (only call once!)
        # Location refresh and distance calculation happens AFTER scan completes
        self.after(5000, self._background_journal_catchup)
        
        # Check for VA profile updates AFTER everything is loaded and settled
        # Use longer delay to ensure UI is fully responsive
        # Only run in installed (frozen) mode - skip during dev/VS Code runs
        if getattr(sys, 'frozen', False) and sys.platform == 'win32':
            self.after(12000, self._check_va_profile_update)
        
        # Set flag after window is fully displayed
        self._app_fully_loaded = False
        def mark_loaded():
            self._app_fully_loaded = True
        self.after(5000, mark_loaded)

        # Dismiss splash after a short delay once mainloop starts
        # (splash has been visible since the very start of __init__)
        self.after(2000, self._dismiss_splash)

        # Scheduled last, so it runs from mainloop with every tab already built
        self.after(0, self._apply_startup_pledge)

        # Safety: re-apply cargo overlay state after full init settles
        # Guards against any startup race where overlay ends up hidden despite being enabled
        self.after(3500, self._reapply_cargo_overlay_state)
        self.after(6000, self._reapply_cargo_overlay_state)  # Second pass after grace period ends

    def _trigger_ring_auto_search(self):
        """Trigger ring finder auto-search at startup if enabled"""
        if hasattr(self, 'ring_finder') and self.ring_finder:
            if hasattr(self.ring_finder, 'auto_search_var') and self.ring_finder.auto_search_var.get():
                print("[STARTUP] Triggering ring finder auto-search...")
                self.ring_finder._startup_auto_search(force=True)
        
        # Fetch reserve levels for current system (after ring finder search completes)
        if hasattr(self, 'cargo_monitor') and self.cargo_monitor and self.cargo_monitor.current_system:
            current_sys = self.cargo_monitor.current_system
            print(f"[STARTUP] Fetching reserve levels for current system: {current_sys}")
            
            # Update status bar
            if hasattr(self, 'ring_finder') and self.ring_finder:
                self.ring_finder.status_var.set(f"Fetching reserve levels for {current_sys}...")
            
            def completed(reserve_levels, error):
                if getattr(self, 'current_system', current_sys) != current_sys:
                    return
                if hasattr(self, 'ring_finder') and self.ring_finder:
                    if error:
                        self.ring_finder.status_var.set("Error fetching reserve levels")
                    elif reserve_levels:
                        self.ring_finder.status_var.set(f"Fetched {len(reserve_levels)} reserve levels for {current_sys}")
                    else:
                        self.ring_finder.status_var.set(f"No reserve levels found for {current_sys}")

            self._fetch_reserve_levels_for_system(current_sys, on_complete=completed)

    def _setup_keyboard_shortcuts(self):
        """Setup keyboard shortcuts for the application"""
        # Ctrl+T for toggling Stay on Top (same as PowerToys default)
        self.bind_all("<Control-t>", lambda e: self._toggle_stay_on_top_shortcut())
        # Alt+T as alternative
        self.bind_all("<Alt-t>", lambda e: self._toggle_stay_on_top_shortcut())
        
        # Initialize TTS announcer
        announcer.load_saved_settings()

    def _toggle_stay_on_top_shortcut(self):
        """Toggle stay on top via keyboard shortcut"""
        current = self.stay_on_top.get()
        self.stay_on_top.set(1 - current)  # Toggle between 0 and 1

    def _build_ui(self):
        """Build the main user interface"""
        # Create horizontal paned window for resizable sidebar
        self.main_paned = ttk.PanedWindow(self, orient="horizontal")
        self.main_paned.grid(row=0, column=0, columnspan=2, sticky="nsew")
        
        # Left pane: tabs container
        # Bottom padding reduced to 0 to align with sidebar/status bar
        # Modern: matching bottom gap on both columns so they end level, clear of the footer
        content_frame = ttk.Frame(self.main_paned, padding=(10, 6, 6, 8 if self.current_theme in ("modern", "modern_slate", "modern_orange") else 0))
        self.main_paned.add(content_frame, weight=3)  # Add to paned window with higher weight
        content_frame.columnconfigure(0, weight=1)
        content_frame.rowconfigure(0, weight=1)
        content_frame.rowconfigure(1, weight=0)

        self.notebook = ttk.Notebook(content_frame)
        self.notebook.grid(row=0, column=0, sticky="nsew")
        
        # Theme toggle button - will be placed in actions row below
        from config import load_theme
        _current_theme = load_theme()
        _theme_btn_text = t('sidebar.' + self._THEME_STR_KEYS.get(_current_theme, "dark_theme")) + " ▾"
        # Style button to match current theme
        if _current_theme == "elite_orange":
            _btn_bg, _btn_fg = "#1a1a1a", "#ff8c00"
            _btn_active_bg, _btn_active_fg = "#ff8c00", "#000000"
        elif _current_theme in ("modern", "modern_slate", "modern_orange"):
            _btn_bg, _btn_fg = modern_color("#262C34"), modern_color("#E6EAF0")
            _btn_active_bg, _btn_active_fg = modern_color("#FF9A32"), modern_color("#14171B")
        else:
            _btn_bg, _btn_fg = "#2d2d2d", "#ffffff"
            _btn_active_bg, _btn_active_fg = "#3d3d3d", "#ffffff"
        
        # Store theme button config for later placement in actions row
        self._theme_btn_config = {
            "text": _theme_btn_text,
            "bg": _btn_bg,
            "fg": _btn_fg,
            "activebackground": _btn_active_bg,
            "activeforeground": _btn_active_fg
        }
        
        # Clear focus when switching tabs to prevent entries from being auto-selected
        def _clear_entry_focus(event=None):
            try:
                # Focus the notebook itself to remove selection from entry widgets
                self.notebook.focus_set()
                # Clear selection from System Finder entry if it exists
                if hasattr(self, 'sysfinder_ref_entry'):
                    self.sysfinder_ref_entry.selection_clear()
                
                if self.notebook.select() == str(getattr(self, '_bookmarks_tab', '')):
                    self.prospector_panel._sync_bookmark_last_mined()
                    self.prospector_panel._refresh_bookmarks()

                # Sync Settings tab with ring_finder state when Settings tab is selected
                if self.notebook.select() == str(getattr(self, '_settings_tab', '')):
                    # Sync auto-search checkbox with ring_finder
                    if hasattr(self, 'ring_finder') and self.ring_finder and hasattr(self.ring_finder, 'auto_search_var'):
                        ring_finder_state = self.ring_finder.auto_search_var.get()
                        if self.auto_search_enabled.get() != ring_finder_state:
                            self.auto_search_enabled.set(ring_finder_state)
            except Exception:
                pass
        self.notebook.bind('<<NotebookTabChanged>>', _clear_entry_focus)

        # Mining Session tab (moved from Dashboard, with all its sub-tabs)
        mining_session_tab = ttk.Frame(self.notebook, padding=8)
        self._build_mining_session_tab(mining_session_tab)
        self.notebook.add(mining_session_tab, text=t('tabs.mining'))

        # Distance Calculator tab (build FIRST so distance_calculator exists for other tabs)
        distance_tab = ttk.Frame(self.notebook, padding=8)
        self._build_distance_calculator_tab(distance_tab)
        
        # Hotspots Finder tab (depends on distance_calculator)
        ring_finder_tab = ttk.Frame(self.notebook, padding=8)
        self._setup_ring_finder(ring_finder_tab)
        self.notebook.add(ring_finder_tab, text=t('tabs.hotspots_finder'))

        # Commodity Market tab
        marketplace_tab = ttk.Frame(self.notebook, padding=8)
        self._build_marketplace_tab(marketplace_tab)
        self.notebook.add(marketplace_tab, text=t('tabs.commodity_market'))
        self.route_tab = RouteTab(self)
        self.notebook.add(self.route_tab, text=t('tabs.route'))
        
        # System Finder tab
        self.system_finder_tab = system_finder_tab = ttk.Frame(self.notebook, padding=8)
        self._build_system_finder_tab(system_finder_tab)
        self.notebook.add(system_finder_tab, text=t('tabs.system_finder'))

        # Fleet Carrier tab - live FC status from journal events
        fleet_carrier_tab = None
        try:
            fc_frame = ttk.Frame(self.notebook, padding=0)
            self._build_fleet_carrier_tab(fc_frame)
            self.notebook.add(fc_frame, text=t('fleet_carrier.tab_title'))
            fleet_carrier_tab = fc_frame
        except Exception as _fce:
            print(f"[DEBUG] Could not create Fleet Carrier tab: {_fce}")

        # Add Distance Calculator tab now (built earlier but added here for correct order)
        self.notebook.add(distance_tab, text=t('tabs.distance_calculator'))

        # VoiceAttack Controls tab (combined Firegroups + Mining Controls)
        voiceattack_tab = ttk.Frame(self.notebook, padding=8)
        self._build_voiceattack_controls_tab(voiceattack_tab)
        self.notebook.add(voiceattack_tab, text=t('tabs.voiceattack_controls'))
        if sys.platform != "win32":
            self.notebook.hide(voiceattack_tab)  # still built: presets use its settings
        
        # Bookmarks tab - Mining location bookmarks
        bookmarks_tab = ttk.Frame(self.notebook, padding=8)
        self._bookmarks_tab = bookmarks_tab
        self._build_bookmarks_tab(bookmarks_tab)
        self.notebook.add(bookmarks_tab, text=t('tabs.bookmarks'))
        
        # Commander tab - career figures and personal records
        from commander_tab import CommanderTab
        self.commander_tab = CommanderTab(self.notebook, self)
        self.notebook.add(self.commander_tab, text=t('tabs.commander'))
        self.cargo_monitor.add_journal_listener(self.commander_tab.on_journal_events)

        # Auto-populate marketplace system after UI is built
        self.after(3000, self._populate_marketplace_system)

        # Settings tab (simplified with remaining sub-tabs)
        settings_tab = ttk.Frame(self.notebook, padding=8)
        self._settings_tab = settings_tab
        self._build_settings_notebook(settings_tab)
        self.notebook.add(settings_tab, text=t('tabs.settings'))

        self._main_tabs = {
            'mining_session': mining_session_tab,
            'hotspots_finder': ring_finder_tab,
            'commodity_market': marketplace_tab,
            'route': self.route_tab,
            'system_finder': system_finder_tab,
            'fleet_carrier': fleet_carrier_tab,
            'distance_calculator': distance_tab,
            'voiceattack': voiceattack_tab,
            'bookmarks': bookmarks_tab,
            'commander': self.commander_tab,
            'settings': settings_tab,
        }

        # About tab removed - now accessible via version button in sidebar

        # Actions row (global)
        actions = ttk.Frame(self)
        actions.grid(row=1, column=0, columnspan=2, sticky="ew", padx=(10, 10), pady=(4, 6))
        self._actions_frame = actions

        # Create the sidebar (Ship Presets + Cargo Monitor)
        self._create_main_sidebar()

        # Configure column weights for proper spacing
        actions.grid_columnconfigure(0, weight=0)  # Info frame fixed (left)
        actions.grid_columnconfigure(1, weight=1)  # Expandable space in middle
        actions.grid_columnconfigure(2, weight=0)  # Buttons fixed (right)

        # CMDR/System info container (right side) - uses frame for mixed colors
        # Use black background for orange theme
        from config import load_theme
        _info_theme = load_theme()
        _info_bg = "#000000" if _info_theme == "elite_orange" else (modern_color("#14171B") if _info_theme in ("modern", "modern_slate", "modern_orange") else "#1e1e1e")
        _info_val = modern_color("#FF9A32") if _info_theme in ("modern", "modern_slate", "modern_orange") else "#ffcc00"
        # Modern: labels regular weight, only the values bold
        _info_lbl_font = self._scaled_font(9) if _info_theme in ("modern", "modern_slate", "modern_orange") else self._scaled_font(9, "bold")

        _modern_bar = _info_theme in ("modern", "modern_slate", "modern_orange")
        _info_fg = self.theme_colors["fg_muted"] if _modern_bar else "white"
        # The unstyled root window is light and would frame the bar in white
        self.configure(bg=self.theme_colors["bg"] if _modern_bar else _info_bg)
        if _modern_bar:
            actions.grid_configure(padx=0, pady=0)
            actions.configure(padding=(10, self._scaled_px(7), 10, 6))
            tk.Frame(self, height=1, bg=self.theme_colors["border"]).grid(row=1, column=0, columnspan=2, sticky="new")

        info_frame = tk.Frame(actions, bg=_info_bg)
        info_frame.grid(row=0, column=0, sticky="w", padx=(self._scaled_px(8) if _modern_bar else 0, 0))

        # EliteMining logo (resized to fit status bar)
        try:
            from PIL import Image, ImageTk
            from path_utils import get_images_dir
            logo_path = os.path.join(get_images_dir(), "EliteMining_txt_logo_transp_resize.png")
            if os.path.exists(logo_path) and _info_theme not in ("modern", "modern_slate", "modern_orange"):
                logo_img = Image.open(logo_path)
                # Resize to fit status bar height (smaller to avoid stretched look)
                target_height = 16
                aspect_ratio = logo_img.width / logo_img.height
                target_width = int(target_height * aspect_ratio)
                logo_img = logo_img.resize((target_width, target_height), Image.LANCZOS)
                self._status_logo = ImageTk.PhotoImage(logo_img)
                logo_label = tk.Label(info_frame, image=self._status_logo, bg=_info_bg)
                logo_label.grid(row=0, column=0, sticky="e", padx=(0, 6))
        except Exception as e:
            print(f"Could not load status bar logo: {e}")

        # Labels for mixed colors (white labels, yellow values)
        self.cmdr_label_prefix = tk.Label(
            info_frame, text=self._footer_text('status_bar.cmdr'),
            fg=_info_fg, bg=_info_bg, font=_info_lbl_font,
        )
        self.cmdr_label_value = tk.Label(info_frame, text="", fg=_info_val, bg=_info_bg, font=self._scaled_font(9, "bold"))
        self.system_label_prefix = tk.Label(info_frame, text="", fg=_info_fg, bg=_info_bg, font=_info_lbl_font)
        self.system_label_value = tk.Label(info_frame, text="", fg=_info_val, bg=_info_bg, font=self._scaled_font(9, "bold"))
        self.visits_label_prefix = tk.Label(info_frame, text="", fg=_info_fg, bg=_info_bg, font=_info_lbl_font)
        self.visits_label_value = tk.Label(info_frame, text="", fg=_info_val, bg=_info_bg, font=self._scaled_font(9, "bold"), cursor="hand2")
        self.route_label_prefix = tk.Label(info_frame, text="", fg=_info_fg, bg=_info_bg, font=_info_lbl_font)
        self.route_label_value = tk.Label(info_frame, text="", fg=_info_val, bg=_info_bg, font=self._scaled_font(9, "bold"))
        # Make visits clickable to edit
        self.visits_label_value.bind("<Button-1>", lambda e: self._show_edit_visits_dialog_for_current_system())
        self.visits_label_prefix.bind("<Button-1>", lambda e: self._show_edit_visits_dialog_for_current_system())
        self.visits_label_prefix.config(cursor="hand2")
        ToolTip(self.visits_label_value, t('status_bar.click_to_edit_visits'))
        ToolTip(self.visits_label_prefix, t('status_bar.click_to_edit_visits'))
        
        # Grid them horizontally (tighter spacing) - shift columns to make room for logo
        self.cmdr_label_prefix.grid(row=0, column=1, sticky="e")
        self.cmdr_label_value.grid(row=0, column=2, sticky="w")
        self.system_label_prefix.grid(row=0, column=3, sticky="e")
        self.system_label_value.grid(row=0, column=4, sticky="w")
        self.visits_label_prefix.grid(row=0, column=5, sticky="e")
        self.visits_label_value.grid(row=0, column=6, sticky="w")
        self.route_label_prefix.grid(row=0, column=7, sticky="e")
        self.route_label_value.grid(row=0, column=8, sticky="w")

        def _open_fleet_carrier_tab():
            if self._main_tabs.get('fleet_carrier') is not None:
                self.notebook.select(self._main_tabs['fleet_carrier'])

        _gap = (self._scaled_px(8), 0)
        if _modern_bar:
            for label in (self.system_label_prefix, self.visits_label_prefix, self.route_label_prefix):
                label.grid_configure(padx=_gap)
            self.route_label_prefix.grid_remove()
            self.route_label_value.grid_remove()

        _badge_bg = modern_color("#4A3520") if _modern_bar else _info_bg
        from ui.carrier_timer import CarrierTimer
        self._carrier_timer = CarrierTimer(
            info_frame, 9, dict(fg=self.theme_colors["fg"] if _modern_bar else "white", bg=_badge_bg, font=_info_lbl_font),
            dict(fg=_info_val, bg=_badge_bg, font=self._scaled_font(9, "bold")),
            _open_fleet_carrier_tab, label_text=self._footer_text,
            padx=_gap if _modern_bar else 0, inner_padx=self._scaled_px(6) if _modern_bar else 0)
        _ind_frame = tk.Frame(actions, bg=_info_bg)
        _ind_frame.grid(row=0, column=1, sticky="e", padx=(0, 12))
        self._footer_service_statuses = dict.fromkeys(('eddn', 'spansh', *MARKET_SERVICES), 'checking')
        self._journal_scan_label = tk.Label(_ind_frame, text='', fg="#888888", bg=_info_bg, font=self._scaled_font(8))
        self._journal_scan_label.pack(side="left", padx=(0, 10))
        self._footer_services_label = tk.Label(
            _ind_frame, text='', fg="#888888", bg=_info_bg,
            font=self._scaled_font(8), cursor="hand2")
        self._footer_services_label.pack(side="left")
        _tip_colors = None
        if self.current_theme in ("modern", "modern_slate", "modern_orange"):
            _tip_theme = get_theme_colors(self.current_theme)
            _tip_colors = (_tip_theme["panel"], _tip_theme["fg"], _tip_theme["border"])
        self._footer_services_tip = ToolTip(self._footer_services_label, '', anchor_above=True, colors=_tip_colors)
        self._footer_services_label.bind('<Button-1>', self._show_service_status)
        self._update_footer_indicator('eddn', 'checking')
        
        # Load CMDR name in background
        self.after(500, self._update_cmdr_system_display)

        self._sidebar_visible = True

        if self.current_theme in ("modern", "modern_slate", "modern_orange"):
            self.after(600, self._modern_recolor_all)
            _recolor_pending = []
            _recolored_tabs = set()

            def _recolor_tab(e):
                # Only recolor the newly selected tab (full-app walk on every switch was laggy), debounced
                if _recolor_pending:
                    return
                try:
                    tab = e.widget.nametowidget(e.widget.select())
                except Exception:
                    tab = None
                if tab is not None:
                    if str(tab) in _recolored_tabs:
                        return
                    _recolored_tabs.add(str(tab))

                def _run():
                    _recolor_pending.clear()
                    self._modern_recolor_all(tab)
                _recolor_pending.append(self.after(50, _run))
            self.bind_all("<<NotebookTabChanged>>", _recolor_tab, add="+")

            def _recolor_new_popup(e):
                # Popups are built after the startup pass; recolor each one as it first appears
                w = e.widget
                if w.winfo_class() == "Toplevel" and w is not self and not getattr(w, "_modern_recolored", False):
                    w._modern_recolored = True
                    try:
                        for opt in ("bg",):
                            if str(w.cget(opt)).lower() in self._MODERN_REMAP:
                                w.configure(bg=self._MODERN_REMAP[str(w.cget(opt)).lower()])
                    except tk.TclError:
                        pass
                    w.after_idle(lambda: self._modern_recolor_all(w))
            # Class binding: fires only for Toplevels, not for every widget mapped on a tab switch
            self.bind_class("Toplevel", "<Map>", _recolor_new_popup, add="+")

            if self.current_theme == "modern_orange":
                def _orange_check_text(e):
                    # Checkbutton/Radiobutton text set to white at build time (any tab, built at any time)
                    w = e.widget
                    try:
                        if str(w.cget("fg")).lower() in ("white", "#ffffff", "#e0e0e0", "#e6e6e6", "#e6eaf0"):
                            w.configure(fg=modern_color("#FF9A32"))
                    except tk.TclError:
                        pass
                self.bind_class("Checkbutton", "<Map>", _orange_check_text, add="+")
                self.bind_class("Radiobutton", "<Map>", _orange_check_text, add="+")

        # Import existing values from VoiceAttack profile
        self.after(100, self._import_all_from_txt)
        # Set up tracing AFTER loading from .txt files
        self.after(200, self._setup_announcement_tracing)

        # Clear selection on ring finder and distance calculator entries after UI stabilized
        try:
            if hasattr(self, 'ring_finder') and hasattr(self.ring_finder, 'system_entry'):
                self.after(300, lambda: self.ring_finder.system_entry.selection_clear())
        except Exception:
            pass
        
        # Clear selection on system finder entry after UI stabilized
        try:
            if hasattr(self, 'sysfinder_ref_entry'):
                self.after(300, lambda: self.sysfinder_ref_entry.selection_clear())
        except Exception:
            pass
        
        # Initialize color menu display after UI is built
        self.after(200, self._update_color_menu_display)
        
        # Update journal label after everything is initialized
        self.after(150, self._update_journal_label)
        
        # Note: Window geometry is handled by _restore_window_geometry() called later
        # Don't override here as it breaks saved geometry on restart
        
        # Start on Hotspots Finder tab by default
        self.after(100, lambda: self.switch_to_tab('hotspots_finder'))
        
        # Start VoiceAttack command watcher (delay to ensure all components are ready)
        self.after(2000, self._start_va_command_watcher)
        
        # Start Variables folder watcher for live VA sync (after import completes)
        self.after(3000, self._start_variables_watcher)

    def _create_integrated_cargo_monitor(self, parent_frame):
        """
        Create integrated cargo monitor in the bottom pane.
        
        ✅ THIS IS THE PRIMARY CARGO DISPLAY - Default view in main app window!
        
        Display method: _update_integrated_cargo_display()
        Data source: self.cargo_monitor (CargoMonitor instance)
        Location: Bottom pane of main EliteMining window
        """
        parent_frame.columnconfigure(0, weight=1)
        parent_frame.rowconfigure(0, weight=1)
        
        # Configure LabelFrame font to match Ship Presets title
        style = ttk.Style()
        style.configure("Cargo.TLabelframe.Label", font=self._scaled_font(9, "bold"))

        # Create a LabelFrame to provide visual border around cargo monitor
        cargo_frame = ttk.LabelFrame(parent_frame, text=t('sidebar.cargo_monitor'), padding=6, style="Cargo.TLabelframe")
        cargo_frame.grid(row=0, column=0, sticky="nsew", padx=2, pady=(2, round(6 * self.ui_scale)))  # sticky="nsew" - expand in all directions
        self._cargo_frame = cargo_frame
        cargo_frame.columnconfigure(0, weight=1)
        cargo_frame.rowconfigure(1, weight=1)  # Content row expands
        
        # Simple header without buttons
        header_frame = ttk.Frame(cargo_frame)
        header_frame.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        header_frame.columnconfigure(2, weight=1)
        
        # Title and summary in one line
        title_label = ttk.Label(header_frame, text=t('sidebar.cargo_status'), font=self._scaled_font(9, "bold"))
        title_label.grid(row=0, column=0, sticky="w")

        self.integrated_cargo_summary = ttk.Label(header_frame, text="0/200t (0%) - Empty",
                                                 font=self._scaled_font(9))
        self.integrated_cargo_summary.grid(row=0, column=1, sticky="w", padx=(6, 0))

        _info_icon = ttk.Label(header_frame, text="\u24d8", foreground=self.theme_colors['fg_muted'], cursor="hand2",
                               font=self._scaled_font(10))
        _info_icon.grid(row=0, column=2, sticky="w", padx=(6, 2))
        self._cargo_info_tip = ToolTip(_info_icon, "")
        if self.current_theme in ("modern", "modern_slate", "modern_orange"):
            from ui.modern_widgets import RoundedProgressBar
            self._cargo_bar = RoundedProgressBar(header_frame, height=self._scaled_px(10))
            self._cargo_bar.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        
        # Content area - expandable
        content_frame = ttk.Frame(cargo_frame)
        content_frame.grid(row=1, column=0, sticky="nsew")
        content_frame.columnconfigure(0, weight=1)
        content_frame.rowconfigure(0, weight=1)  # Text widget row expands
        
        # Cargo text widget (theme-aware)
        _cargo_bg = self.theme_colors["bg"]
        _cargo_fg = self.theme_colors["fg"]
        self.integrated_cargo_text = tk.Text(
            content_frame,
            bg=_cargo_bg,
            fg=_cargo_fg,
            font=("Consolas", round(9 * self.ui_scale), "normal"),  # Monospace font for proper alignment
            relief="flat",
            bd=0,
            highlightthickness=0,
            wrap="none",  # No wrap - fixed-width columnar lines must not break
            height=6,  # Minimum height - will expand with pane
            width=45   # Width for complete cargo info
        )
        self.integrated_cargo_text.grid(row=0, column=0, sticky="nsew")
        
        self.integrated_cargo_text.tag_configure("limpet_clickable",
                                                 foreground=self.theme_colors.get("fg", "#e0e0e0"))
        self.integrated_cargo_text.tag_bind("limpet_clickable", "<Button-1>",
                                            lambda e: self.cargo_monitor.adjust_limpet_count())
        self.integrated_cargo_text.tag_bind("limpet_clickable", "<Enter>",
                                            lambda e: self.integrated_cargo_text.configure(cursor="hand2"))
        self.integrated_cargo_text.tag_bind("limpet_clickable", "<Leave>",
                                            lambda e: self.integrated_cargo_text.configure(cursor=""))
        self.integrated_cargo_text.tag_configure("cargo_item", font=("Consolas", round(10 * self.ui_scale), "normal"))
        self.integrated_cargo_text.tag_configure("section_header", font=("Consolas", round(10 * self.ui_scale), "bold"))
        self.integrated_cargo_text.tag_configure("material_item", font=("Consolas", round(10 * self.ui_scale), "normal"))
        self.integrated_cargo_text.tag_configure("small_italic", font=self._scaled_font(8, "italic"), foreground="#888888", justify="left")

        # Thin scrollbar
        integrated_scrollbar = ttk.Scrollbar(content_frame, orient="vertical", 
                                           command=self.integrated_cargo_text.yview)
        integrated_scrollbar.grid(row=0, column=1, sticky="ns")
        self.integrated_cargo_text.configure(yscrollcommand=integrated_scrollbar.set)
        content_frame.columnconfigure(1, weight=0)
        
        # Set up periodic update for integrated display
        self._update_integrated_cargo_display()
        self.after(1000, self._periodic_integrated_cargo_update)
        
    def _update_integrated_cargo_display(self):
        """
        Update the INTEGRATED cargo display with data from cargo monitor.
        
        ✅ PRIMARY DISPLAY METHOD - This is what users see in the main app window!
        
        Location: Bottom pane of main EliteMining window
        Widgets: self.integrated_cargo_text, self.integrated_cargo_summary
        """
        if not hasattr(self, 'integrated_cargo_summary'):
            return
            
        # Update summary
        cargo = self.cargo_monitor
        percentage = (cargo.current_cargo / cargo.max_cargo * 100) if cargo.max_cargo > 0 else 0
        
        summary_text = f"{cargo.current_cargo}/{cargo.max_cargo}t ({percentage:.0f}%)"
        self.integrated_cargo_summary.configure(text=summary_text)
        if hasattr(self, '_cargo_bar'):
            self._cargo_bar['value'] = min(percentage, 100)
        
        # Build the new content first, then skip the update if nothing changed
        # This prevents scrollbar jitter from delete+reinsert on every tick
        content_chunks = []

        def append_content(text, tags=()):
            content_chunks.append((text, tags))
        
        if not cargo.cargo_items:
            if cargo.current_cargo > 0:
                append_content(f"📊 {cargo.current_cargo}t {t('sidebar.total')}\n💡 {t('sidebar.no_item_details')}")
            else:
                append_content(f"📦 {t('sidebar.empty_cargo')}\n⛏️ {t('sidebar.start_mining')}")
        else:
            sorted_items = sorted(cargo.cargo_items.items(), key=lambda x: (x[0].lower() != 'limpet', -x[1]))
            for i, (item_name, quantity) in enumerate(sorted_items):
                display_name = item_name.replace('_', ' ').replace('$', '').title()
                if display_name in ['Low Temp. Diamonds', 'Low Temperature Diamonds']:
                    display_name = 'LTD'
                is_limpet = "limpet" in item_name.lower()
                if is_limpet:
                    display_name = t('sidebar.limpet')
                icon = "●"
                name_field = f"{display_name:<12}"[:12]
                quantity_text = f"{quantity:>4}t"
                line = f"{icon} {name_field} {quantity_text}"
                append_content(line, ("limpet_clickable", "cargo_item") if is_limpet else ("cargo_item",))
                if i < len(sorted_items) - 1:
                    append_content("\n")
        
        if cargo.materials_collected:
            sep_chars = 28
            append_content("\n" + "─" * sep_chars)
            append_content("\n")
            append_content(t('mining_session.engineering_materials'), ("section_header",))
            append_content("\n")
            sorted_materials = sorted(cargo.materials_collected.items(), key=lambda x: x[0])
            for i, (material_name, quantity) in enumerate(sorted_materials):
                grade = cargo.MATERIAL_GRADES.get(material_name, 0)
                display_name = cargo.materials_localized_names.get(material_name, material_name)[:12]
                grade_text = f"(G{grade})"
                line = f"{display_name} {grade_text} {quantity:>3}"
                append_content(line, ("material_item",))
                if i < len(sorted_materials) - 1:
                    append_content("\n")
        
        has_limpets = any("limpet" in name.lower() for name in cargo.cargo_items.keys())
        if hasattr(self, '_cargo_info_tip'):
            self._cargo_info_tip.text = t('sidebar.refinery_note').strip() + (
                "\n" + t('sidebar.limpet_click_help').strip() if has_limpets else "")
        else:
            sep_chars = 28
            append_content("\n" + "─" * sep_chars)
            append_content("\n" + t('sidebar.refinery_note'), ("small_italic",))
            if has_limpets:
                append_content("\n" + t('sidebar.limpet_click_help'), ("small_italic",))
        
        new_content_str = "".join(text for text, tags in content_chunks)
        
        # Compare with current content — skip full rewrite if unchanged
        try:
            self.integrated_cargo_text.configure(state="normal")
            current_content = self.integrated_cargo_text.get(1.0, "end-1c")
            if current_content == new_content_str:
                self.integrated_cargo_text.configure(state="disabled")
                return
        except Exception:
            pass
        
        # Content changed — do full rewrite
        # Save current scroll position before updating
        try:
            scroll_position = self.integrated_cargo_text.yview()
        except:
            scroll_position = None
        
        self.integrated_cargo_text.delete(1.0, tk.END)

        for text, tags in content_chunks:
            self.integrated_cargo_text.insert(tk.END, text, tags)

        self.integrated_cargo_text.configure(state="disabled")
        
        # Restore scroll position to prevent jumping
        if scroll_position:
            try:
                self.integrated_cargo_text.yview_moveto(scroll_position[0])
            except:
                pass
        
    def refresh_overlays(self):
        """Rebuild the cargo overlay and re-assert topmost on both overlays (recovers one the game window buried)."""
        log.info("[OVERLAY] refresh_overlays")
        try:
            if hasattr(self, 'cargo_text_overlay') and self.cargo_text_overlay.overlay_enabled and self.text_overlay_enabled.get():
                self.cargo_text_overlay.reinstate()
                self.cargo_text_overlay.update_cargo(self.cargo_monitor)
            if hasattr(self, 'text_overlay') and self.text_overlay.overlay_enabled and not self.text_overlay._is_showing:
                self.text_overlay.reinstate()
            for ov in (getattr(self, 'cargo_text_overlay', None), getattr(self, 'text_overlay', None)):
                if ov and ov.overlay_window:
                    ov.overlay_window.wm_attributes("-topmost", False)
                    ov.overlay_window.wm_attributes("-topmost", True)
                    ov.overlay_window.lift()
        except Exception:
            log.exception("[OVERLAY] refresh_overlays failed")

    def _log_overlay_error_once(self, where):
        """Log a failure in the 2 s overlay loop with its traceback, once per distinct error (the loop would otherwise flood the log)."""
        exc = sys.exc_info()[1]
        key = (where, type(exc).__name__, str(exc))
        seen = self.__dict__.setdefault('_overlay_errors_seen', set())
        if key in seen or len(seen) >= 50:
            return
        seen.add(key)
        log.exception(f"[OVERLAY] periodic update failed ({where}); further identical errors are not logged")

    def _periodic_integrated_cargo_update(self):
        """Periodically update the integrated cargo display"""
        try:
            self._update_integrated_cargo_display()
        except Exception:
            self._log_overlay_error_once("cargo display update")
        
        # Journal replay misses supercruise if no entry event is in the current session, so seed it from Status.json;
        # retried until it works, and re-run when a new game session starts (LoadGame/Location clear _sc_seeded)
        if not getattr(self, '_sc_seeded', False):
            try:
                with open(self.cargo_monitor.status_json_path, 'r', encoding='utf-8') as f:
                    self._in_supercruise = bool(json.load(f).get("Flags", 0) & 16)
                self._sc_seeded = True
                self._sc_seed_failure_logged = False
                log.info(f"[OVERLAY] supercruise seeded from Status.json: {self._in_supercruise}")
            except Exception as e:
                if not getattr(self, '_sc_seed_failure_logged', False):
                    self._sc_seed_failure_logged = True
                    log.info(f"[OVERLAY] supercruise seed failed, retrying: {e}")

        # The hide flags are re-derived every cycle (whether or not a window exists), so a rebuild or a stale
        # flag can never let an overlay show against the settings for longer than one cycle.
        # The cargo overlay shows only from update_cargo() at the end; every hide destroys its window.
        cov = getattr(self, 'cargo_text_overlay', None)
        tov = getattr(self, 'text_overlay', None)

        def drop_text_message():
            # Drop the message rather than re-show it later: re-showing a withdrawn window renders it
            # oversized/offscreen, and leaving _is_showing set made the next message reuse that broken window
            if tov and tov._is_showing and tov.overlay_window:
                tov._hide_window()
                tov._is_showing = False

        # Check game focus FIRST — set _game_hidden flags before any overlay updates
        try:
            if self.overlay_only_game_focused.get():
                game_active = is_game_focused()
                if game_active != getattr(self, '_prev_game_active', True):
                    log.info(f"[OVERLAY] game focus {'regained' if game_active else 'lost'}"
                             + ("" if game_active else f" (foreground: '{_foreground_window_title()}')"))
                if game_active and getattr(self, '_prev_game_active', True) is False:
                    self.after(0, self.refresh_overlays)
                self._prev_game_active = game_active
                game_visible = game_active
            else:
                # Setting disabled — still require the game to be running
                game_visible = _find_game_window_rect() is not None
            if cov:
                cov._game_hidden = not game_visible
                if not game_visible:
                    cov.hide()
            if tov:
                if not game_visible:
                    drop_text_message()
                tov._game_hidden = not game_visible
        except Exception:
            self._log_overlay_error_once("game focus check")

        # Hide overlays in supercruise if setting is enabled
        try:
            sc_hide = bool(self.hide_overlays_in_supercruise.get() and self._in_supercruise)
            if cov:
                if sc_hide and not cov._sc_hidden:
                    log.info("[OVERLAY] cargo hidden for supercruise")
                cov._sc_hidden = sc_hide
                if sc_hide:
                    cov.hide()
            if tov:
                tov._sc_hidden = sc_hide
                if sc_hide and not getattr(tov, '_sc_exempt', False):
                    drop_text_message()
        except Exception:
            self._log_overlay_error_once("supercruise hide/restore")

        # Hide overlays when no mining session is active (if setting enabled)
        try:
            _session_active = hasattr(self, 'prospector_panel') and self.prospector_panel and getattr(self.prospector_panel, 'session_active', False)
            session_hide = bool(self.overlay_only_mining_session.get() and not _session_active)
            if cov:
                cov._session_hidden = session_hide
                if session_hide:
                    cov.hide()
            if tov:
                tov._session_hidden = session_hide
                if session_hide and not getattr(tov, '_sc_exempt', False):
                    drop_text_message()
        except Exception:
            self._log_overlay_error_once("session hide/restore")

        # Update cargo text overlay data (respects _game_hidden — won't deiconify if hidden)
        try:
            if hasattr(self, 'cargo_text_overlay') and self.cargo_text_overlay.overlay_enabled and self.text_overlay_enabled.get():
                self.cargo_text_overlay.update_cargo(self.cargo_monitor, *self._cargo_overlay_figures())
        except Exception:
            self._log_overlay_error_once("cargo overlay update")

        # The VR window ignores every hide rule above and the text overlay switch
        try:
            if self.vr_window.window is not None:
                self.vr_window.update_cargo(self.cargo_monitor, *self._cargo_overlay_figures())
        except Exception:
            self._log_overlay_error_once("VR window cargo")

        # Schedule next update
        self.after(2000, self._periodic_integrated_cargo_update)  # Every 2 seconds
    
    def _cargo_overlay_figures(self):
        """T/hr, time to full and cargo value for the cargo overlay and the VR window, as their options allow."""
        tph = None
        if self.prospector_panel and self.prospector_panel.session_active:
            tph = getattr(self.prospector_panel, 'live_tph', 0.0)
        eta = getattr(self.prospector_panel, 'cargo_full_eta_text', None) if self.cargo_overlay_show_eta.get() else None
        value = getattr(self.prospector_panel, 'cargo_value_credits', 0) if self.cargo_overlay_show_value.get() else 0
        return tph, eta, value

    def _on_cargo_changed(self, event_type=None, count=0):
        """Callback when cargo monitor data changes - update integrated display
        
        Args:
            event_type: Optional event type (MarketSell, CargoTransfer, EjectCargo)
            count: Number of tons involved in the event
        """
        try:
            self._update_integrated_cargo_display()

            # Also refresh prospector panel statistics and ship info
            if hasattr(self, 'prospector_panel') and self.prospector_panel:
                if hasattr(self.prospector_panel, '_refresh_statistics_display'):
                    self.prospector_panel._refresh_statistics_display()
                # Update ship info display when ship data changes
                if hasattr(self.prospector_panel, '_update_ship_info_display'):
                    self.prospector_panel._update_ship_info_display()
        except Exception as e:
            log.error(f"[DEBUG] Error in _on_cargo_changed: {e}")
            import traceback
            traceback.print_exc()

    def _refresh_ring_finder(self, is_new_discovery: bool = False):
        """Refresh Ring Finder database info and cache after hotspot added
        
        Args:
            is_new_discovery: True if newly discovered hotspots (should trigger auto-refresh)
        """
        try:
            if hasattr(self, 'ring_finder') and self.ring_finder:
                # Update database info counter
                if hasattr(self.ring_finder, '_update_database_info'):
                    self.ring_finder._update_database_info()
                
                # Clear any cached results to ensure fresh data in next search
                if hasattr(self.ring_finder, 'local_db') and hasattr(self.ring_finder.local_db, 'clear_cache'):
                    self.ring_finder.local_db.clear_cache()
                    
                # Clear the pending refresh flag
                if hasattr(self, '_pending_ring_finder_refresh'):
                    self._pending_ring_finder_refresh = False
                
                # Pass is_new_discovery info to auto-refresh check
                if is_new_discovery and hasattr(self.cargo_monitor, '_check_auto_refresh_ring_finder'):
                    # This will be called with the is_new_discovery flag
                    pass
        except Exception as e:
            log.warning(f"Warning: Ring Finder refresh failed: {e}")

    # ---------- Comprehensive Dashboard with Sub-tabs ----------
    def _build_mining_session_tab(self, frame: ttk.Frame) -> None:
        """Build the mining session control tab"""
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        
        # Create the ProspectorPanel within this frame
        try:
            self.prospector_panel = ProspectorPanel(frame, self.va_root, self._set_status, self.toggle_vars, self.text_overlay, self, self.announcement_vars, self.main_announcement_enabled, ToolTip)
            self.prospector_panel.grid(row=0, column=0, sticky="nsew")
            
            # Set auto-start preference after panel is created
            # Note: Auto-start is now handled exclusively by prospector panel via txt files
            # No need to override from config.json
            
            # Set prompt on cargo full preference after panel is created
            # Note: Prompt-when-full is now handled exclusively by prospector panel via txt files
            # No need to override from config.json
            
        except Exception as e:
            # Log detailed error
            import traceback
            error_details = traceback.format_exc()
            crash_log_path = os.path.join(app_dir, "prospector_init_crash.txt")
            try:
                with open(crash_log_path, "w", encoding="utf-8") as f:
                    f.write(f"ProspectorPanel Initialization Crash\n")
                    f.write(f"Time: {dt.datetime.now()}\n")
                    f.write(f"VoiceAttack Root: {self.va_root}\n")
                    f.write(f"Error: {str(e)}\n\n")
                    f.write(error_details)
            except:
                pass
            
            # Show error to user
            messagebox.showerror(
                "EliteMining - Mining Session Error",
                f"Failed to initialize Mining Session tab:\n\n{str(e)}\n\n"
                f"Log file: {crash_log_path}\n\n"
                f"Try running as Administrator."
            )
            raise
        
        # Set default journal folder and update label after a short delay to ensure prospector panel is fully initialized
        self.after(50, self._set_default_journal_folder)

    # ---------- Interface Options tab ----------
    def _build_settings_notebook(self, frame: ttk.Frame) -> None:
        """Build the Settings tab with sub-tabs for different setting categories"""
        # Title row with help link
        settings_title_row = ttk.Frame(frame)
        settings_title_row.pack(fill="x", pady=(0, 5))
        ttk.Label(settings_title_row, text=t('tabs.settings'), font=self._scaled_font(9, "bold")).pack(side="left")
        from ui.help_link import create_help_link
        create_help_link(settings_title_row, "settings-tab", t('settings.help_tooltip'), ToolTip).pack(side="left", padx=(6, 0))

        # Create a notebook for settings sub-tabs
        self.settings_notebook = ttk.Notebook(frame)
        self.settings_notebook.pack(fill="both", expand=True)

        # === ANNOUNCEMENTS SUB-TAB ===
        announcements_tab = ttk.Frame(self.settings_notebook, padding=8)
        self._build_announcements_tab(announcements_tab)
        self.settings_notebook.add(announcements_tab, text=t('settings.announcements'))

        # === INTERFACE / OVERLAY / MINING / DATA & FILES SUB-TABS ===
        self._build_general_settings_tabs(self.settings_notebook)

        try:
            self.settings_notebook.select(int(_load_cfg().get("settings_subtab", 0)))
        except (tk.TclError, ValueError, TypeError):
            pass

        def _on_settings_subtab(event=None):
            # Drop focus so readonly comboboxes on the new page don't show a selection highlight
            self.settings_notebook.focus_set()
            update_config_value("settings_subtab", self.settings_notebook.index("current"))
        self.settings_notebook.bind('<<NotebookTabChanged>>', _on_settings_subtab)

    def _build_bookmarks_tab(self, frame: ttk.Frame) -> None:
        """Build the Bookmarks tab - Mining location bookmarks"""
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        
        # Use the prospector panel's bookmarks functionality
        if hasattr(self, 'prospector_panel') and self.prospector_panel:
            self.prospector_panel._create_bookmarks_panel(frame)

    # ---------- Status helper ----------
    def _set_status(self, msg: str, clear_after: int = 8000) -> None:
        """Routine confirmations are logged only; useful feedback is shown next to its own controls."""
        log.info("[Status] %s", msg)

    def _set_journal_scan_status(self, msg: str, clear_after: int = 5000) -> None:
        self._show_notice(getattr(self, '_journal_scan_label', None), msg, clear_after)

    def _ship_preset_done(self, key: str) -> None:
        self._show_notice(getattr(self, '_ship_preset_notice', None), t('sidebar.preset_' + key))

    def _show_notice(self, label, msg: str, clear_after: int = 6000, fg=None) -> None:
        """Show a short transient message in an inline label, then clear it."""
        try:
            if not label.winfo_exists():
                return
            kw = {'text': msg}
            if fg:
                kw['fg'] = fg
            label.config(**kw)
            token = object()
            label._notice_token = token
            if clear_after:
                def _clear():
                    try:
                        if label.winfo_exists() and getattr(label, '_notice_token', None) is token:
                            label.config(text="")
                    except Exception:
                        pass
                self.after(clear_after, _clear)
        except Exception:
            pass

    def _queue_search_service_status(self, service: str, status: str):
        def update():
            if service in MARKET_SERVICES:
                self._update_footer_indicator(service, status)
            elif service == 'spansh':
                self.ring_finder._update_spansh_status(status)
        try:
            self.after(0, update)
        except (RuntimeError, tk.TclError):
            pass

    def _watch_service_wake(self):
        if sys.platform != 'win32':
            return
        wake_checks = ServiceWakeChecks(self.after, (
            (self.ring_finder._check_spansh_status, self.ring_finder._update_spansh_status),
            (self.ring_finder._check_eddn_status, self.ring_finder._update_eddn_status),
            *((partial(self._check_market_api_status, service), partial(self._update_footer_indicator, service))
              for service in MARKET_SERVICES),
        ))
        self._service_wake_hook = watch_windows_resume(self, wake_checks.resume, wake_checks.suspend)

    def _check_market_api_status(self, service, on_result=None):
        """Check one of MARKET_SERVICES, with an optional callback for a one-shot check."""
        publish = on_result or partial(self._update_footer_indicator, service)
        def _background_check():
            import requests
            from marketplace_api import MarketplaceAPI
            status = "offline"
            try:
                base_url = MarketplaceAPI.ARDENT_URL if service == 'ardent' else MarketplaceAPI.EDDATA_URL
                headers = MarketplaceAPI.EDDATA_HEADERS if service == 'eddata' else None
                response = requests.get(f"{base_url}/system/name/Sol/commodity/name/platinum/nearby/imports?minVolume=1&maxDaysAgo=2&maxDistance=50", headers=headers, timeout=5)
                if response.status_code in (200, 429):  # a rate limit is an answer too
                    status = "online"
                else:
                    log.warning(f"[MARKET API] {service} status code: {response.status_code}")
            except Exception as e:
                log.error(f"[MARKET API] {service} exception: {e}")
            try:
                self.after(0, lambda: publish(status))
            except (RuntimeError, tk.TclError):
                pass  # Tkinter loop already stopped — app is shutting down

        threading.Thread(target=_background_check, daemon=True).start()
        if on_result is None:
            self.after(300000, self._check_market_api_status, service)

    def _start_exit_watchdog(self) -> None:
        """Force the process to end if shutdown hangs, logging what every thread was doing.

        A hung process keeps the single-instance mutex and blocks the next start. faulthandler
        runs its timer in C, so it still fires if Python itself is deadlocked.
        """
        try:
            # Own handle: logging closes its file during shutdown, before the timer may fire
            self._exit_watchdog_file = open(log_file or LOG_FILE, "a", encoding="utf-8")
            faulthandler.dump_traceback_later(EXIT_TIMEOUT_SECS, exit=True, file=self._exit_watchdog_file)
        except Exception:
            log.exception("Could not start the exit watchdog")

    def _on_close(self) -> None:
        # Check if mining session is active
        if hasattr(self, 'prospector_panel') and self.prospector_panel.session_active:
            result = self._show_session_active_dialog()

            if result == "yes":  # Stop and save
                self.prospector_panel._session_stop()
            elif result == "no":  # Cancel session
                self.prospector_panel._session_cancel()
            else:  # Cancel - Don't close
                return

        # Check if the active ship or announcement preset has unsaved changes
        if not self._confirm_unsaved_presets():
            return

        try:
            is_zoomed = (self.state() == "zoomed")
            if is_zoomed:
                self.state("normal")
                self.update_idletasks()
            geom = self.geometry()
            save_window_geometry({"geometry": geom, "zoomed": is_zoomed})
            log.info(f"Window geometry saved on close: {geom} (zoomed={is_zoomed})")
        except Exception:
            log.exception("Failed to save window geometry on close")

        # Safety net: sash positions normally save on <ButtonRelease-1>, but that
        # event may never fire if the window closes mid-drag or via a resize that
        # doesn't release over the paned widget. Capture current positions here too.
        self._save_sash_positions_now()

        # Save marketplace filter settings
        try:
            cfg = _load_cfg()
            cfg['marketplace_large_pad_only'] = self.marketplace_large_pad_only.get()
            cfg['marketplace_exclude_carriers'] = self.marketplace_exclude_carriers.get()
            _save_cfg(cfg)
        except Exception:
            log.exception("Saving marketplace filters on close failed")
        
        self._network_closing = True
        if hasattr(self, 'eddn_sender'):
            self.eddn_sender.stop()
        if hasattr(self, 'api_uploader'):
            self.api_uploader.stop()

        # Clean up text overlay
        if hasattr(self, 'text_overlay'):
            self.text_overlay.destroy()
        
        # Clean up cargo text overlay
        if hasattr(self, 'cargo_text_overlay'):
            self.cargo_text_overlay.destroy()

        if hasattr(self, 'vr_window'):
            self.vr_window.close()
            
        # Clean up cargo monitor with enhanced resource management
        if hasattr(self, 'cargo_monitor'):
            self.cargo_monitor.cleanup()  # Enhanced cleanup method
            
        # Clean up TTS system
        try:
            from announcer import cleanup_tts
            cleanup_tts()
        except:
            pass
            
        # Clean up file watcher
        try:
            from file_watcher import cleanup_file_watcher
            cleanup_file_watcher()
        except:
            pass
            
        # Clean up matplotlib resources
        try:
            import matplotlib.pyplot as plt
            plt.close('all')
        except:
            pass
        
        # EDDN listener removed - no longer needed

        # Flush any config changes still only in the in-memory cache (throttle window)
        try:
            flush_config()
        except Exception:
            pass

        self._start_exit_watchdog()
        self.destroy()

    def _get_app_icon_path(self) -> Optional[str]:
        """Get the app icon path for dialogs - uses centralized app utilities"""
        return get_app_icon_path()

    def _get_app_data_dir(self) -> str:
        """Get the application data directory - uses centralized app utilities"""
        return get_app_data_dir()

    def _setup_ring_finder(self, parent_frame):
        """Setup the ring finder tab"""
        try:
            # Pass the correct app directory to Ring Finder for proper database path
            # Only use va_root path in installer mode, None in dev mode for consistent database location
            app_dir = os.path.join(self.va_root, "app") if getattr(sys, 'frozen', False) and hasattr(self, 'va_root') and self.va_root else None
            # Pass shared user_db from CargoMonitor to avoid duplicate database initialization
            self.ring_finder = RingFinder(parent_frame, self.prospector_panel, app_dir, ToolTip, self.distance_calculator, self.cargo_monitor.user_db)
            
            # Sync auto-search state from file so both checkboxes match at startup
            if hasattr(self, 'auto_search_enabled') and hasattr(self.ring_finder, 'auto_search_var'):
                file_state = self.ring_finder.auto_search_var.get()
                self.auto_search_enabled.set(file_state)
            
            # Check if there were any pending hotspot additions while Ring Finder was being created
            if getattr(self, '_pending_ring_finder_refresh', False):
                self._refresh_ring_finder()
            
            # Update mining missions tab with references (it's created before ring_finder)
            if hasattr(self, 'prospector_panel') and self.prospector_panel:
                if hasattr(self.prospector_panel, 'missions_tab') and self.prospector_panel.missions_tab:
                    self.prospector_panel.missions_tab.set_ring_finder(self.ring_finder)
                    self.prospector_panel.missions_tab.set_main_app(self)
                    self.prospector_panel.missions_tab.set_cargo_monitor(self.cargo_monitor)
                
        except Exception as e:
            import traceback
            log.error(f"Ring finder setup failed: {e}")
            traceback.print_exc()

    # ==================== FLEET CARRIER TAB ====================
    def _build_fleet_carrier_tab(self, frame: ttk.Frame) -> None:
        """Build the Fleet Carrier tab - live FC status from journal events"""
        from fleet_carrier_tab import FleetCarrierTab
        from fleet_carrier_tracker import get_fleet_carrier_tracker
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        self.fleet_carrier_tab = FleetCarrierTab(frame)
        self.fleet_carrier_tab.grid(row=0, column=0, sticky="nsew")
        self.fleet_carrier_tab.set_tracker(get_fleet_carrier_tracker())

    PP_FETCH_MAX_BATCH = 10
    PP_FETCH_DELAY_SECS = 1.5

    def _on_journal_pledge_events(self, events):
        for event in events:
            power = JournalParser.pledged_power_from_event(event)
            if power:
                self._apply_journal_pledge(power, event.get('timestamp', ''))

    def _apply_startup_pledge(self):
        """Apply the startup journal pledge lookup once its worker has finished."""
        result = getattr(self, '_journal_pledge_result', None)
        if result is None:
            return  # no journal reader
        if not result:
            self.after(250, self._apply_startup_pledge)
            return
        if result[0]:
            self._apply_journal_pledge(*result[0])

    def _apply_journal_pledge(self, power, timestamp):
        """Set My Power from a journal pledge event. Only an event newer than the last
        one applied changes it, so a manual pick stays until the next login."""
        from config import (load_player_power, save_player_power,
                            load_player_power_journal_time, save_player_power_journal_time)
        if timestamp and timestamp <= load_player_power_journal_time():
            return
        if timestamp:
            save_player_power_journal_time(timestamp)
        if power == load_player_power():
            return
        save_player_power(power)
        log.info(f"Pledged power from journal: {power}")
        var = getattr(self, 'sysfinder_my_power_var', None)
        if var is not None:
            shown = 'Select your pledge...' if power == JournalParser.NOT_PLEDGED else power
            var.set(self._sysfinder_option_label(shown))
            if getattr(self, '_sysfinder_ref_status', None):
                self._update_sysfinder_ref_labels(self._sysfinder_ref_status)
        ring_finder = getattr(self, 'ring_finder', None)
        if ring_finder is not None and hasattr(ring_finder, '_mm_sync_power'):
            ring_finder._mm_sync_power()

    def _save_player_power(self):
        """Persist the My Power dropdown selection to config"""
        from config import save_player_power
        save_player_power(self._sysfinder_option_value(self.sysfinder_my_power_var.get()))
        if getattr(self, '_sysfinder_ref_status', None):
            self._update_sysfinder_ref_labels(self._sysfinder_ref_status)
        ring_finder = getattr(self, 'ring_finder', None)
        if ring_finder is not None and hasattr(ring_finder, '_mm_power_var'):
            ring_finder._mm_sync_power()

    def _check_for_updates_startup(self):
        """Check for updates on startup (automatic check) - checks every time app starts"""
        current_version = get_version()
        logging.info(f"[UPDATE_CHECK] Starting update check... Current version: {current_version}")
        print(f"Checking for updates... Current version: {current_version}")
        
        self.update_checker.check_for_updates_async(self)

    def _manual_update_check(self):
        """Manually check for updates (from menu)"""
        self.update_checker.manual_check(self)


if __name__ == "__main__":
    mutex = None
    if getattr(sys, 'frozen', False) and sys.platform != 'win32':
        import errno
        import socket
        try:
            # Abstract socket: the system frees the name when the process ends, however it ends
            mutex = socket.socket(socket.AF_UNIX)
            mutex.bind(f"\0EliteMining_SingleInstance_{os.getuid()}")
        except OSError as e:
            if e.errno == errno.EADDRINUSE:
                import tkinter.messagebox as messagebox
                messagebox.showerror(
                    "EliteMining Already Running",
                    "EliteMining is already running.\n\n"
                    "Only one instance can run at a time to prevent duplicate announcements and conflicts.\n\n"
                    "Please close the other instance first."
                )
                sys.exit(0)
            print(f"Warning: Could not check for a running instance: {e}")
    elif getattr(sys, 'frozen', False):
        # Single instance check - also lets the installer detect a running instance
        # via AppMutex without the slow Restart Manager scan.
        import win32event
        import win32api
        import winerror

        mutex_name = "Global\\EliteMining_SingleInstance_Mutex"

        try:
            mutex = win32event.CreateMutex(None, False, mutex_name)
            last_error = win32api.GetLastError()

            if last_error == winerror.ERROR_ALREADY_EXISTS:
                # Another instance is already running
                import tkinter.messagebox as messagebox
                messagebox.showerror(
                    "EliteMining Already Running",
                    "EliteMining is already running.\n\n"
                    "Only one instance can run at a time to prevent duplicate announcements and conflicts.\n\n"
                    "Please close the other instance first."
                )
                sys.exit(0)
        except Exception as e:
            print(f"Warning: Could not create mutex for single instance check: {e}")
            # Continue anyway - better to run than to fail completely

    # Clean up any restart flag from previous run
    try:
        import sys
        if getattr(sys, 'frozen', False):
            flag_file = os.path.join(os.path.dirname(sys.executable), ".restart_pending")
            if os.path.exists(flag_file):
                os.remove(flag_file)
    except:
        pass
    
    try:
        # The Windows installer and ZIP put the database and presets in place themselves
        if getattr(sys, 'frozen', False) and sys.platform != 'win32':
            data_dir = os.path.join(get_app_data_dir(), "data")
            seed_user_database(data_dir)
            seed_ship_presets(data_dir, get_ship_presets_dir())
        app = App()
        # Splash is now created inside App.__init__ and dismissed via after() + click.
        # If splash failed to load, restore geometry immediately.
        if not app._splash:
            app._restore_window_geometry()
            app.after(500, app._apply_stay_on_top_after_init)

        # Force dark title bar after window is fully created
        app.after(200, app._set_dark_title_bar)

        app.mainloop()
    except KeyboardInterrupt:
        # Graceful exit on Ctrl+C or stale terminal interrupt signal
        sys.exit(0)
    except Exception as e:
        # Show error dialog with full traceback
        import traceback
        error_details = traceback.format_exc()
        
        # Log to file
        try:
            with open(os.path.join(app_dir, "crash_log.txt"), "w") as f:
                f.write(f"EliteMining Crash Report\n")
                f.write(f"Time: {dt.datetime.now()}\n")
                f.write(f"Error: {str(e)}\n\n")
                f.write(error_details)
        except:
            pass
        
        # Show error to user
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "EliteMining - Critical Error",
            f"EliteMining failed to start:\n\n{str(e)}\n\n"
            f"A crash log has been saved to:\n{os.path.join(app_dir, 'crash_log.txt')}\n\n"
            f"Please report this error to the developer."
        )
        sys.exit(1)
