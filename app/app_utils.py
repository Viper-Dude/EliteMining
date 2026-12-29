"""
Centralized Application Utilities for EliteMining
Handles paths, icons, and other common functions for both development and installer environments
"""
from ui.theme import modern_color

import os
import sys
import logging
import tkinter as tk
from typing import Optional
from typing import Any
import datetime as dt
from tkinter import ttk, messagebox
import tkinter as tk


def bind_mousewheel_recursive(widget, callback):
    widget.bind('<MouseWheel>', callback)
    for child in widget.winfo_children():
        bind_mousewheel_recursive(child, callback)


def enable_x11_mousewheel(root):
    """Tk 8.6 on Linux reports the wheel as buttons 4 and 5; pass it on as <MouseWheel>."""
    if root.tk.call('tk', 'windowingsystem') != 'x11':
        return

    def forward(event, delta):
        widget = event.widget
        if not isinstance(widget, tk.Misc):
            return
        cls = widget.winfo_class()
        # Text, lists and scrollbars already scroll themselves for both kinds of event.
        if widget.bind_class(cls, '<Button-4>') and widget.bind_class(cls, '<MouseWheel>'):
            return
        widget.event_generate('<MouseWheel>', delta=delta, x=event.x, y=event.y,
                              rootx=event.x_root, rooty=event.y_root, state=event.state)

    root.bind_all('<Button-4>', lambda e: forward(e, 120), add='+')
    root.bind_all('<Button-5>', lambda e: forward(e, -120), add='+')


# ==================== PATH UTILITIES ====================

def compact_classic_button(button) -> None:
    from config import load_theme, scaled_font, scaled_px
    if load_theme() in ("elite_orange", "dark_gray"):
        button.configure(font=scaled_font(8), padx=scaled_px(6), pady=scaled_px(2), width=0)


def create_action_button(parent, primary=False, **kwargs):
    from config import load_theme, scaled_font, scaled_px
    if load_theme() in ("modern", "modern_slate", "modern_orange"):
        from ui.modern_widgets import RoundedButton
        text = kwargs.get("text", "")
        if primary:
            text = text.lstrip("".join(char for char in text if not char.isalnum())).strip()
        return RoundedButton(parent, text=text, command=kwargs.get("command"), primary=primary,
                             font=scaled_font(9, "bold" if primary else "normal"),
                             padx=scaled_px(11), pady=scaled_px(3))
    kwargs.setdefault('font', scaled_font(8))
    kwargs.setdefault('padx', scaled_px(15 if primary else 8))
    kwargs.setdefault('pady', scaled_px(4))
    kwargs.setdefault('bg', '#2a4a2a' if primary else '#4a3a2a')
    kwargs.setdefault('fg', '#e0e0e0')
    kwargs.setdefault('activebackground', '#3a5a3a' if primary else '#5a4a3a')
    kwargs.setdefault('activeforeground', '#ffffff')
    kwargs.setdefault('relief', 'ridge')
    kwargs.setdefault('bd', 1)
    kwargs.setdefault('cursor', 'hand2')
    return tk.Button(parent, **kwargs)


def get_app_data_dir() -> str:
    """
    Get the writable app data directory for both dev and installer.
    
    This is the CANONICAL function for app directory resolution.
    All other code should use this function for consistent path handling.
    
    Returns:
        Path to the app data directory
    """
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


def get_ship_presets_dir() -> str:
    """Get ship presets directory"""
    if getattr(sys, 'frozen', False):
        # Installer version - use VA root
        va_root = os.environ.get('VA_ROOT')
        if va_root:
            return os.path.join(va_root, "app", "Ship Presets")
    else:
        # Development version - use local folder
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "Ship Presets")
    
    # Fallback
    return os.path.join(get_app_data_dir(), "Ship Presets")


def get_reports_dir() -> str:
    """Get reports directory"""
    return os.path.join(get_app_data_dir(), "Reports", "Mining Session")


def get_data_dir() -> str:
    """Get the data directory for databases and static files"""
    return os.path.join(get_app_data_dir(), "data")


def get_variables_dir() -> str:
    """
    Get the Variables directory for VoiceAttack integration.
    
    In installer mode: Uses VA_ROOT from environment (VoiceAttack installation)
    In dev mode: Uses local Variables folder in dev directory
    
    Returns:
        Path to the Variables directory
    """
    if getattr(sys, 'frozen', False):
        # Installer version - use VA root from environment
        va_root = os.environ.get('VA_ROOT')
        if va_root:
            return os.path.join(va_root, "Variables")
        # Fallback: construct from app dir
        return os.path.join(os.path.dirname(get_app_data_dir()), "Variables")
    else:
        # Development version - use local Variables folder
        app_dir = os.path.dirname(os.path.abspath(__file__))
        return os.path.join(app_dir, "Variables")


# ==================== ICON UTILITIES ====================

def get_app_icon_path() -> Optional[str]:
    """
    Get the path to the application icon, handling both development and compiled environments.
    
    This is the CANONICAL function for icon path resolution. All other code should use this
    function to ensure consistent icon handling across development and installer modes.
    
    Returns:
        Path to icon file if found, None otherwise
    """
    # Try multiple approaches to find the icon
    search_paths = []
    
    # Method 1: Use __file__ if available (development) or _MEIPASS (PyInstaller)
    try:
        if hasattr(sys, '_MEIPASS'):
            # PyInstaller compiled executable
            search_paths.append(sys._MEIPASS)
        elif '__file__' in globals():
            # Development environment
            search_paths.append(os.path.dirname(os.path.abspath(__file__)))
    except:
        pass
    
    # Method 2: Current working directory
    search_paths.append(os.getcwd())
    
    # Method 3: Directory containing the executable
    try:
        if getattr(sys, 'frozen', False):
            search_paths.append(os.path.dirname(sys.executable))
    except:
        pass
    
    # Method 4: App data directory and parent directories
    try:
        app_dir = get_app_data_dir()
        search_paths.extend([
            app_dir,
            os.path.dirname(app_dir),  # Parent of app dir
            os.path.join(app_dir, "Images"),
            os.path.join(os.path.dirname(app_dir), "Images")
        ])
    except:
        pass
    
    # Method 5: Hardcoded relative paths (for various deployment scenarios)
    search_paths.extend(['.', 'app', '..', '../app'])
    
    # Try each path with different icon names and subdirectories
    icon_names = ['logo.ico', 'logo_multi.ico', 'logo.png']
    subdirectories = ['Images', 'images', 'img', '']  # Empty string for base path
    
    for base_path in search_paths:
        for subdir in subdirectories:
            for icon_name in icon_names:
                if subdir:
                    icon_path = os.path.join(base_path, subdir, icon_name)
                else:
                    icon_path = os.path.join(base_path, icon_name)
                    
                if os.path.exists(icon_path):
                    return icon_path
    
    return None


def set_window_icon(window: tk.Tk | tk.Toplevel) -> bool:
    """
    Set the icon for a Tkinter window using the standard app icon.
    
    This function should be used by ALL windows and dialogs to ensure consistent
    icon handling. It automatically handles .ico vs .png files and fallbacks.
    
    Args:
        window: The Tkinter window or dialog to set the icon for
        
    Returns:
        True if icon was set successfully, False otherwise
    """
    try:
        icon_path = get_app_icon_path()
        if not icon_path:
            return False
            
        if icon_path.endswith('.ico'):
            # Use iconbitmap for .ico files (Windows standard)
            window.iconbitmap(icon_path)
        else:
            # Use iconphoto for .png files (cross-platform)
            icon_image = tk.PhotoImage(file=icon_path)
            window.iconphoto(False, icon_image)
        
        return True
        
    except Exception:
        # Icon setting failed, but don't crash the application
        return False


# ==================== Centered Dialog Helpers ====================
def _center_child_over_parent(child: tk.Toplevel, parent: Optional[tk.Widget]) -> None:
    try:
        if parent:
            parent.update_idletasks()
            child.update_idletasks()
            pw = parent.winfo_width()
            ph = parent.winfo_height()
            px = parent.winfo_rootx()
            py = parent.winfo_rooty()
            cw = child.winfo_width()
            ch = child.winfo_height()
            x = px + (pw - cw) // 2
            y = py + (ph - ch) // 2
        else:
            child.update_idletasks()
            sw = child.winfo_screenwidth()
            sh = child.winfo_screenheight()
            cw = child.winfo_width()
            ch = child.winfo_height()
            x = (sw - cw) // 2
            y = (sh - ch) // 2
        child.geometry(f"+{x}+{y}")
    except Exception:
        try:
            # Best-effort fallback
            child.geometry(f"+{(child.winfo_screenwidth() // 2) - 200}+{(child.winfo_screenheight() // 2) - 100}")
        except Exception:
            pass


def centered_message(parent: Optional[tk.Widget], title: str, message: str, icon: str = 'info') -> None:
    """Show a centered info/warning/error dialog with proper theme colors. Icon can be 'info', 'warning', or 'error'."""
    try:
        from localization import t
    except ImportError:
        t = lambda key, **kw: key
    
    # Get theme from config (following DIALOG_GUIDELINES.md)
    try:
        from config import load_theme
        theme = load_theme()
    except:
        theme = "elite_orange"
    
    # Set colors based on theme (following DIALOG_GUIDELINES.md)
    if theme == "elite_orange":
        bg_color = "#000000"  # Black for elite_orange
        fg_color = "#ff8c00"  # Orange text
        btn_bg = "#1a1a1a"
        btn_fg = "#ff9900"
    elif theme in ("modern", "modern_slate", "modern_orange"):
        bg_color = modern_color("#14171B")
        fg_color = modern_color("#E6EAF0")
        btn_bg = modern_color("#FF9A32")
        btn_fg = modern_color("#14171B")
    else:  # dark_gray
        bg_color = "#1e1e1e"
        fg_color = "#e0e0e0"
        btn_bg = "#2a3a4a"
        btn_fg = "#e0e0e0"
    
    dialog = tk.Toplevel(parent)
    dialog.withdraw()  # Hide immediately to prevent blinking on wrong monitor
    dialog.title(title)
    dialog.resizable(False, False)
    dialog.configure(bg=bg_color)
    # Don't use transient - it can cause dialog to hide behind parent
    # dialog.transient(parent)
    
    # Set icon (following DIALOG_GUIDELINES.md)
    try:
        icon_path = get_app_icon_path()
        if icon_path and icon_path.endswith('.ico'):
            dialog.iconbitmap(icon_path)
    except:
        pass
    
    # Main frame with themed background
    frame = tk.Frame(dialog, bg=bg_color, padx=20, pady=20)
    frame.pack(fill="both", expand=True)
    
    # Message label with themed text
    tk.Label(frame, text=message, font=("Segoe UI", 10), wraplength=420, justify="left",
            bg=bg_color, fg=fg_color).pack(pady=(0, 15))
    
    btn_frame = tk.Frame(frame, bg=bg_color)
    btn_frame.pack()
    
    def on_ok():
        dialog.destroy()
    
    ok_btn = tk.Button(btn_frame, text=t('common.ok'), width=12, command=on_ok,
                      bg=btn_bg, fg=btn_fg, font=("Segoe UI", 10),
                      activebackground="#2a2a2a" if theme == "elite_orange" else (modern_color("#FFB05A") if theme in ("modern", "modern_slate", "modern_orange") else "#3a4a5a"),
                      activeforeground="#ffcc00" if theme == "elite_orange" else (modern_color("#14171B") if theme in ("modern", "modern_slate", "modern_orange") else "#ffffff"),
                      cursor="hand2", relief="raised", bd=2)
    ok_btn.pack()
    
    # Keyboard binding
    dialog.bind("<Return>", lambda e: on_ok())
    dialog.bind("<Escape>", lambda e: on_ok())
    
    # Center on parent window (following DIALOG_GUIDELINES.md)
    dialog.update_idletasks()
    
    # Use _center_dialog_on_parent if available
    if parent and hasattr(parent, '_center_dialog_on_parent'):
        parent._center_dialog_on_parent(dialog)
    else:
        # Fallback centering
        dialog_width = dialog.winfo_reqwidth()
        dialog_height = dialog.winfo_reqheight()
        
        if dialog_width < 50:
            dialog_width = dialog.winfo_width()
        if dialog_height < 50:
            dialog_height = dialog.winfo_height()
        if dialog_width < 50:
            dialog_width = 450
        if dialog_height < 50:
            dialog_height = 250
        
        if parent:
            try:
                parent.update_idletasks()
                parent_x = parent.winfo_x()
                parent_y = parent.winfo_y()
                parent_width = parent.winfo_width()
                parent_height = parent.winfo_height()
                x = parent_x + (parent_width - dialog_width) // 2
                y = parent_y + (parent_height - dialog_height) // 2
            except:
                x = (dialog.winfo_screenwidth() - dialog_width) // 2
                y = (dialog.winfo_screenheight() - dialog_height) // 2
        else:
            x = (dialog.winfo_screenwidth() - dialog_width) // 2
            y = (dialog.winfo_screenheight() - dialog_height) // 2
        
        dialog.geometry(f"{dialog_width}x{dialog_height}+{x}+{y}")
    
    dialog.deiconify()  # Show dialog after centering to prevent blinking
    dialog.attributes('-topmost', True)
    dialog.lift()
    dialog.focus_force()
    try:
        dialog.grab_set()
    except:
        pass
    ok_btn.focus_set()
    
    # Keep dialog on top during wait
    def keep_on_top():
        try:
            if dialog.winfo_exists():
                dialog.lift()
                dialog.after(100, keep_on_top)
        except:
            pass
    dialog.after(100, keep_on_top)
    
    dialog.wait_window()


def centered_askyesno(parent: Optional[tk.Widget], title: str, message: str, yes_text: str = "Yes",
                      require_answer: bool = False) -> bool:
    """Show a centered Yes/No dialog and return True if Yes.
    With require_answer, the close button and Escape do nothing and a minimized dialog is restored,
    so only Yes or No closes it."""
    from tkinter import ttk
    
    dialog = tk.Toplevel(parent)
    dialog.withdraw()
    dialog.title(title)
    dialog.resizable(False, False)
    set_window_icon(dialog)
    
    # Use ttk frame for themed look
    frame = ttk.Frame(dialog, padding=20)
    frame.pack(fill="both", expand=True)
    
    ttk.Label(frame, text=message, font=("Segoe UI", 10), wraplength=420, justify="left").pack(pady=(0, 15))
    
    btn_frame = ttk.Frame(frame)
    btn_frame.pack()
    
    result = {'value': False}
    def on_yes():
        result['value'] = True
        try:
            dialog.destroy()
        except:
            pass
    def on_no():
        result['value'] = False
        try:
            dialog.destroy()
        except:
            pass
    
    yes_btn = ttk.Button(btn_frame, text=yes_text, width=max(10, len(yes_text) + 2), command=on_yes)
    yes_btn.pack(side=tk.LEFT, padx=(0, 10))
    no_btn = ttk.Button(btn_frame, text="No", width=10, command=on_no)
    no_btn.pack(side=tk.LEFT)
    
    # Keyboard bindings
    dialog.bind("<Return>", lambda e: on_yes())
    if require_answer:
        dialog.protocol("WM_DELETE_WINDOW", lambda: None)
    else:
        dialog.bind("<Escape>", lambda e: on_no())

    # Center on parent window manually
    try:
        dialog.update_idletasks()
        dialog_width = dialog.winfo_reqwidth()
        dialog_height = dialog.winfo_reqheight()
        
        if parent:
            parent.update_idletasks()
            parent_x = parent.winfo_x()
            parent_y = parent.winfo_y()
            parent_width = parent.winfo_width()
            parent_height = parent.winfo_height()
            x = parent_x + (parent_width - dialog_width) // 2
            y = parent_y + (parent_height - dialog_height) // 2
        else:
            x = (dialog.winfo_screenwidth() - dialog_width) // 2
            y = (dialog.winfo_screenheight() - dialog_height) // 2
        
        dialog.geometry(f"+{x}+{y}")
        dialog.deiconify()
        
        # Don't use transient - it can cause dialog to hide behind parent
        # dialog.transient(parent)
        
        # Set topmost BEFORE grab_set to ensure visibility
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()
        
        try:
            dialog.grab_set()
        except:
            pass  # grab_set can fail if another grab is active
        
        yes_btn.focus_set()
        
        # Keep dialog on top during wait
        def keep_on_top():
            try:
                if dialog.winfo_exists():
                    if require_answer and dialog.state() == 'iconic':
                        dialog.deiconify()
                        dialog.attributes('-topmost', True)
                    dialog.lift()
                    dialog.after(100, keep_on_top)
            except:
                pass
        dialog.after(100, keep_on_top)

        dialog.wait_window()
    except Exception as e:
        logging.error(f"[DIALOG] Error in centered_askyesno: {e}")
        try:
            dialog.destroy()
        except:
            pass
    return result['value']


# ==================== TIME UTILITIES ====================

def format_relative_age(updated_at: Optional[str]) -> str:
    """Format an ISO timestamp as a short age suffix (e.g. '5m', '3h', '2d'). Returns '' if unparseable."""
    if not updated_at:
        return ''
    try:
        updated_time = dt.datetime.fromisoformat(updated_at.replace('Z', '+00:00'))
        if updated_time.tzinfo is None:
            updated_time = updated_time.replace(tzinfo=dt.timezone.utc)
        total_minutes = (dt.datetime.now(dt.timezone.utc) - updated_time).total_seconds() / 60
        if total_minutes < 60:
            return f"{max(int(total_minutes), 0)}m"
        elif total_minutes < 1440:
            return f"{int(total_minutes / 60)}h"
        else:
            return f"{int(total_minutes / 1440)}d"
    except Exception:
        return ''


# ==================== LEGACY COMPATIBILITY ====================

# Keep old function names for backward compatibility during migration
def get_app_icon_path_legacy() -> str:
    """Legacy function name for backward compatibility"""
    return get_app_icon_path() or ""


# ==================== USAGE EXAMPLES ====================
"""
STANDARD USAGE PATTERNS:

1. For app data paths:
   ```python
   from app_utils import get_app_data_dir, get_data_dir
   
   config_path = os.path.join(get_app_data_dir(), "config.json")
   db_path = os.path.join(get_data_dir(), "user_data.db")
   ```

2. For new windows/dialogs (RECOMMENDED):
   ```python
   from app_utils import set_window_icon
   
   dialog = tk.Toplevel()
   dialog.title("My Dialog")
   dialog.geometry("400x300")
   set_window_icon(dialog)  # ← Add this line for consistent icons
   ```

3. For existing code that needs icon path:
   ```python
   from app_utils import get_app_icon_path
   
   icon_path = get_app_icon_path()
   if icon_path:
       window.iconbitmap(icon_path)  # For .ico files
   ```

COPY-PASTE TEMPLATE for new dialogs:
```python
from app_utils import set_window_icon

# Standard dialog setup with icon
dialog = tk.Toplevel(parent)
dialog.title("Dialog Title")
dialog.geometry("WIDTHxHEIGHT")
dialog.transient(parent)
dialog.grab_set()
set_window_icon(dialog)  # ← Handles icon automatically
```

MIGRATION CHECKLIST:
□ Replace custom path logic with get_app_data_dir()
□ Replace custom icon logic with get_app_icon_path() or set_window_icon()
□ Remove duplicate utility functions from individual modules
□ Test in both development and installer modes
□ Update imports to use app_utils instead of individual modules
"""

def can_plot_in_game():
    """Plotting in game goes through VoiceAttack. Its data folder shows that the player has it,
    wherever it is installed."""
    from va_profile_reader import voiceattack_data_dirs
    return sys.platform == 'win32' and bool(voiceattack_data_dirs())


def add_plot_in_game_item(menu, app, get_system, state='normal'):
    """Add "Plot in game" to a table menu."""
    if not can_plot_in_game():
        return
    from localization import t
    menu.add_command(label=t('context_menu.plot_in_game'), state=state,
                     command=lambda: app.route_tab.plot_in_game(get_system()))


def open_system_website(system, site='inara'):
    import webbrowser
    from urllib.parse import quote
    urls = {'inara': 'https://inara.cz/elite/starsystem/?search=',
            'edsm': 'https://www.edsm.net/en/system/id/0/name/',
            'spansh': 'https://spansh.co.uk/search/'}
    webbrowser.open(urls[site] + quote(system))


def format_market_station_type(api_type):
    if api_type is None or api_type == '':
        api_type = 'Unknown'

    # Alternate spellings from the journal and Spansh
    api_type = {'Bernal': 'Ocellus', 'Megaship': 'MegaShip', 'Mega ship': 'MegaShip',
                'Mega Ship': 'MegaShip', 'Asteroid base': 'AsteroidBase', 'Asteroid Base': 'AsteroidBase',
                'Dodec Starport': 'Dodec', 'Settlement': 'OnFootSettlement',
                'Stronghold Carrier': 'StrongholdCarrier'}.get(api_type, api_type)

    # Orbital starports - show as "Orbital/Type"
    # Exact known types first, then prefix-based fallback for new
    # Trailblazers/colonization types (OrbitalConstruction, SurfaceConstruction, etc.)
    if api_type == 'AsteroidBase':
        station_type = 'Orbital/Asteroid Base'
    elif api_type in ['Coriolis', 'Orbis', 'Ocellus', 'Outpost', 'Dodec']:
        station_type = f'Orbital/{api_type}'
    elif api_type == 'CraterOutpost':
        station_type = 'Surface/Crater Outpost'
    elif api_type == 'CraterPort':
        station_type = 'Surface/Crater Port'
    elif api_type in ('SurfaceStation', 'SurfacePort'):
        station_type = 'Surface/Port'
    elif api_type == 'OnFootSettlement':
        station_type = 'Surface/Settlement'
    elif api_type == 'FleetCarrier':
        station_type = 'Carrier'
    elif api_type == 'StrongholdCarrier':
        station_type = 'Stronghold'
    elif api_type == 'MegaShip':
        station_type = 'MegaShip'
    elif api_type == 'Unknown':
        station_type = 'Unknown'
    elif any(k in api_type for k in ('Surface', 'Crater', 'Ground', 'Planetary')):
        station_type = 'Surface/Station'
    elif 'Space' in api_type and 'Construction' in api_type:
        station_type = 'Orbital/Station'
    elif 'Carrier' in api_type or 'Drake' in api_type:
        station_type = 'Carrier'
    elif 'Settlement' in api_type or 'OnFoot' in api_type:
        station_type = 'Surface/Settlement'
    elif 'Outpost' in api_type:
        station_type = 'Orbital/Outpost'
    elif 'Orbital' in api_type or 'Port' in api_type or 'Station' in api_type:
        station_type = 'Orbital/Station'
    else:
        station_type = 'Orbital/Station'  # Safe default for any future types
    return station_type


def format_market_pad(size):
    if isinstance(size, int):
        return {0: '?', 1: 'S', 2: 'M', 3: 'L'}.get(size, '?')
    return size.upper() if isinstance(size, str) and size.upper() in ('S', 'M', 'L') else '?'


def format_market_source(row):
    """Where a market row's price came from, for the Updated column tooltip."""
    if row.get('_source'):
        return row['_source']
    if row.get('_saved'):
        from localization import t
        return t('marketplace.source_local')
    return ''


def format_market_powerplay(entry, include_age=False, no_data=None):
    from localization import t
    power, state = entry.get('controlling_power', ''), entry.get('power_state', '')
    if power == '~none~':
        text = state or t('common.pp_no_power')
    else:
        text = ' / '.join(x for x in (power, state) if x) or (no_data or t('common.no_data'))
    age = format_relative_age(entry.get('updated_at')) if include_age and (power or state) else ''
    return f'{text} ({age})' if age else text
