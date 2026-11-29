from ui.striped_treeview import StripedTreeview
from ui.themed_checkbox import ThemedCheckbutton
from ui.theme import modern_color
from ui.tooltip import build_tooltip_label
# ================================================================
# Mining Analytics Panel - Final Baseline Version
# Stable with the following fixes:
# - Looping fixed with startup skip + deduplication
# - Files cleared at startup
# - 'Core' hidden in Minimal % column (UI only)
# - Announcements and toggles working
# ================================================================

import os
import sys
import json
import glob
import re
import csv
import logging
import time
import threading
import datetime as dt
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import subprocess
from typing import Dict, Any, Optional, List, Tuple
from pathlib import Path
import tempfile
from PIL import ImageGrab
from core.constants import MENU_COLORS
from app_utils import get_app_data_dir, get_reports_dir, get_variables_dir, centered_message, centered_askyesno, _center_child_over_parent

def get_app_icon_path() -> str:
    """Get the path to the application icon, handling both development and compiled environments"""
    # Try multiple approaches to find the icon
    search_paths = []
    
    # Method 1: Use __file__ if available (development)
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
    
    # Method 4: Hardcoded relative paths
    search_paths.extend(['.', 'app', '..', '../app'])
    
    # Try each path with different icon names
    icon_names = ['logo.ico', 'logo_multi.ico', 'logo.png']
    
    for base_path in search_paths:
        for subdir in ['Images', 'images', 'img']:
            for icon_name in icon_names:
                icon_path = os.path.join(base_path, subdir, icon_name)
                if os.path.exists(icon_path):
                    return icon_path
                    
        # Also try directly in the base path
        for icon_name in icon_names:
            icon_path = os.path.join(base_path, icon_name)
            if os.path.exists(icon_path):
                return icon_path
    
    return None
from mining_statistics import SessionAnalytics, read_session_report, session_date

from config import _load_cfg, _save_cfg, _atomic_write_text, VA_TTS_ANNOUNCEMENT, CONFIG_FILE, scaled_font, scaled_px
import announcer

# Import normalization from journal_parser for consistent material name handling
from journal_parser import JournalParser

# Import mining missions tracker
try:
    from mining_missions import get_mission_tracker
    MISSIONS_AVAILABLE = True
except ImportError:
    MISSIONS_AVAILABLE = False
    def get_mission_tracker():
        return None

# Localization
try:
    from localization import t, get_material, get_abbr, to_english
except Exception:
    def t(key, **kwargs):
        return key
    def get_material(name):
        return name
    def get_abbr(name):
        return name

# Import graphs module for graphical analytics
try:
    from mining_charts import MiningChartsPanel
    CHARTS_AVAILABLE = True
except ImportError:
    CHARTS_AVAILABLE = False

# --- Announcement Toggles ---
# Note: Core/Non-Core asteroids use config.json ONLY, no txt files
ANNOUNCEMENT_TOGGLES = {
    "Core Asteroids": (None, "Speak only when a core (motherlode) is detected."),
    "Non-Core Asteroids": (None, "Speak for regular (non-core) prospector results."),
}

log = logging.getLogger(__name__)

RING_FINDER_SWITCH_DELAY_MS = 3000
# Short enough to appear before a typical supercruise exit, which triggers Auto-end
CARGO_FULL_IDLE_SECS = 15

# ToolTip class will be provided by main application to ensure consistency

# ProspectorPanel and helpers extracted

_paren_re = re.compile(r"\s*\([^)]*\)")

def _clean_name(name: str) -> str:
    name = (name or "").replace("_", " ").strip()
    name = _paren_re.sub("", name).strip()
    return name

def _fmt_pct(pct: Optional[float]) -> str:
    if pct is None:
        return "—"
    s = f"{pct:.1f}"
    if s.endswith(".0"):
        s = s[:-2]
    return f"{s}%"

def _extract_content(evt: Dict[str, Any]) -> str:
    loc = evt.get("Content_Localised")
    if isinstance(loc, str) and loc.strip():
        t = loc.strip()
        if t.lower().startswith("material content"):
            return t[len("Material Content:"):].strip()
        return t
    raw = evt.get("Content")
    if not isinstance(raw, str):
        return ""
    s = raw.strip().strip(";").lstrip("$")
    if "_" in s:
        s = s.split("_")[-1]
    if s and s.lower().startswith("material content"):
        s = s[len("Material Content:"):].strip()
    return s or ""

def _clean_name(name: str) -> str:
    """Clean and format material names."""
    if not name:
        return ""
    s = name.strip().strip(";").lstrip("$")
    if "_" in s:
        s = s.split("_")[-1]
    if s and s.lower().startswith("material content"):
        s = s[len("Material Content:"):].strip()
    
    # Normalize "Low Temp. Diamonds" to "Low Temperature Diamonds"
    if s.lower() in ['low temp. diamonds', 'low temp diamonds']:
        return "Low Temperature Diamonds"
    
    # Normalize "Opal" variants to "Void Opals"
    if s.lower() in ['opal', 'void opal']:
        return "Void Opals"
    
    return s.title() if s else ""

def _extract_material_name(m: Dict[str, Any]) -> str:
    return _clean_name(
        m.get("Name_Localised")
        or m.get("Material_Localised")
        or m.get("Name")
        or m.get("Material")
        or ""
    )

def _extract_material_percent(m: Dict[str, Any]) -> Optional[float]:
    if "Percent" in m:
        try:
            return float(m["Percent"])
        except Exception:
            return None
    if "Proportion" in m:
        try:
            val = float(m["Proportion"])
            return val * 100.0 if val <= 1.0 else val
        except Exception:
            return None
    return None

def _extract_location_display(full_body_name: str, body_type: str = "", station_name: str = "", carrier_name: str = "", system_name: str = "") -> str:
    """Extract contextual location information for the Body/Ring field.
    
    Shows different information based on context:
    - Asteroid rings: '2 A Ring', '3 B Ring', etc.
    - Planets: 'Earth', 'Mars', etc. (planet name only)
    - Fleet carriers: 'X7B-55P' (carrier callsign)
    - Stations: 'Jameson Memorial', 'Freeport', etc.
    - Other bodies: Just the body name
    
    Args:
        full_body_name: The full body name from Elite Dangerous
        body_type: Optional body type (e.g., 'PlanetaryRing', 'Planet', 'Star')
        station_name: Optional station name if docked
        carrier_name: Optional fleet carrier name/callsign
        system_name: Optional current system name to strip from body name
    
    Returns:
        Appropriate display name for the location context
    """
    import re
    
    # Priority 1: Fleet carrier name/callsign if provided
    if carrier_name:
        # Filter out placeholder/localization keys
        if carrier_name.startswith('$') and carrier_name.endswith(';'):
            # Skip placeholder text, fall through to next priority
            pass
        else:
            # Return the full fleet carrier name (e.g., "[MMCO] Pandoras BOX V0W-W7T")
            return carrier_name

    # Priority 2: Station name if docked
    if station_name:
        # Filter out placeholder/localization keys
        if station_name.startswith('$') and station_name.endswith(';'):
            # Skip placeholder text, fall through to next priority
            pass
        else:
            return station_name
    
    if not full_body_name:
        return ""
    
    # Strip system name prefix from body name if provided
    # "HIP 72681 A" with system "HIP 72681" -> "A"
    # "HIP 72681 2 A Ring" with system "HIP 72681" -> "2 A Ring"
    body_name = full_body_name
    if system_name and full_body_name.startswith(system_name):
        body_name = full_body_name[len(system_name):].strip()
        if not body_name:
            body_name = full_body_name  # Keep original if nothing left
    
    # Priority 3: Asteroid rings (mining context)
    if body_type == "PlanetaryRing" or "Ring" in body_name:
        # First try to match patterns like "AB 2 B Ring" (planet letters + number + ring letter)
        # Use [A-Z]+ to match one or more uppercase letters (A, B, AB, ABC, etc.)
        ring_match = re.search(r'\b([A-Z]+\s+\d+\s+[A-Za-z]\s+Ring)$', body_name)
        if ring_match:
            return ring_match.group(1)
        # Fallback for simpler patterns like "2 A Ring" - match number at start
        ring_match = re.search(r'\b(\d+\s+[A-Za-z]\s+Ring)$', body_name)
        if ring_match:
            return ring_match.group(1)
        # If body_name already looks like a clean ring name, return it
        if re.match(r'^[A-Z]?\s*\d*\s*[A-Za-z]?\s*Ring$', body_name.strip()):
            return body_name.strip()
    
    # Priority 4: If we already stripped system name, the remaining body_name is likely clean
    if system_name and body_name != full_body_name:
        # body_name is already the extracted part (e.g., "A", "2", "2 A Ring")
        if body_name:
            # Single letter planet (A, B, C, etc.)
            if len(body_name) == 1 and body_name.isalpha():
                return body_name.upper()
            # Number only (planet 1, 2, 3, etc.)
            if body_name.isdigit():
                return body_name
            # Number + letter (2 A, 3 B, etc.) - likely a moon or ring
            parts = body_name.split()
            if len(parts) == 2 and parts[0].isdigit() and len(parts[1]) == 1 and parts[1].isalpha():
                if body_type == "PlanetaryRing" or "Ring" in full_body_name:
                    return f"{parts[0]} {parts[1].upper()} Ring"
                else:
                    return f"{parts[0]} {parts[1].upper()}"
            # Otherwise return as-is
            return body_name
    
    # Priority 5: Extract just the body designation from system + body names (fallback)
    # Remove system name prefix to show just the body part
    # Examples: 
    # "Col 285 Sector WP-E c12-17 3 a" -> "3A" or "3A Ring" (if it's a ring)
    # "Sol Earth" -> "Earth"
    # "Wolf 359 B" -> "B"  
    # "Paesia 2" -> "2"
    
    parts = full_body_name.split()
    if len(parts) >= 2:
        last_part = parts[-1]
        
        # Pattern: ends with single letter (like "3 a" -> "3A Ring")
        if len(last_part) == 1 and last_part.isalpha() and len(parts) >= 2:
            second_last = parts[-2]
            if second_last.isdigit():
                body_designation = f"{second_last}{last_part.upper()}"
                # For mining contexts, always add "Ring" suffix for number+letter patterns
                # since these are almost always planetary rings in Elite Dangerous
                return f"{body_designation} Ring"
        
        # Pattern: ends with number (like "System 2" -> "2" or "2 Ring")
        elif last_part.isdigit():
            if body_type == "PlanetaryRing" or "Ring" in full_body_name.lower():
                return f"{last_part} Ring"
            else:
                return last_part
            
        # Pattern: ends with single letter only (like "System B" -> "B" or "B Ring") 
        elif len(last_part) == 1 and last_part.isalpha():
            body_designation = last_part.upper()
            if body_type == "PlanetaryRing" or "Ring" in full_body_name.lower():
                return f"{body_designation} Ring"
            else:
                return body_designation
            
        # Pattern: named bodies (like "Sol Earth" -> "Earth")
        elif last_part.lower() in ['earth', 'mars', 'venus', 'jupiter', 'saturn', 'neptune', 'uranus', 'mercury', 'pluto']:
            return last_part.title()
            
        # Pattern: complex designations - try to extract the meaningful part
        else:
            # For complex names, take the last 2 parts if they look like body designations
            if len(parts) >= 2:
                last_two = f"{parts[-2]} {parts[-1]}"
                # If it looks like "number letter" pattern
                if re.match(r'^\d+\s+[A-Za-z]$', last_two):
                    body_designation = last_two.upper().replace(' ', '')
                    if body_type == "PlanetaryRing" or "Ring" in full_body_name.lower():
                        return f"{body_designation} Ring"
                    else:
                        return body_designation
    
    # Default: Show the full body name if we can't parse it
    return full_body_name

    if "Proportion" in m:
        try:
            val = float(m["Proportion"])
            return val * 100.0 if val <= 1.0 else val
        except Exception:
            return None
    return None

def _extract_remaining(evt: Dict[str, Any]) -> Optional[float]:
    if "Remaining" not in evt:
            return None  # No remaining value present
    try:
        val = float(evt["Remaining"])
        return val * 100.0 if val <= 1.0 else val
    except Exception:
        return None

KNOWN_MATERIALS = [
    "Alexandrite",
    "Bauxite",
    "Benitoite",
    "Bertrandite",
    "Bromellite",
    "Cobalt",
    "Coltan",
    "Gallite",
    "Gold",
    "Goslarite",
    "Grandidierite",
    "Haematite",
    "Hydrogen Peroxide",
    "Indite",
    "Lepidolite",
    "Liquid Oxygen",
    "Lithium Hydroxide",
    "Low Temperature Diamonds",
    "Methane Clathrate",
    "Methanol Monohydrate Crystals",
    "Monazite",
    "Musgravite",
    "Osmium",
    "Painite",
    "Palladium",
    "Platinum",
    "Praseodymium",
    "Rhodplumsite",
    "Rutile",
    "Samarium",
    "Serendibite",
    "Silver",
    "Tritium",
    "Uraninite",
    "Void Opals",
    "Water"
]

CORE_ONLY = [
    "Alexandrite", "Benitoite", "Grandidierite", "Monazite", "Musgravite", "Rhodplumsite", "Serendibite",
    "Taaffeite", "Void Opals"
]

# -------------------- Mining Analytics Panel --------------------
from column_visibility_helper import ColumnVisibilityMixin, displayed_column
from mining_card_mixin import MiningCardMixin
from reports_tab import ReportsTabMixin
from report_details_view import ReportDetailsMixin


class ProspectorPanel(ttk.Frame, ColumnVisibilityMixin, MiningCardMixin, ReportsTabMixin, ReportDetailsMixin):

    def _ensure_comment_and_eng_cells(self, tree, session_lookup):
        """Ensure the comment emoji and engineering materials are placed in the correct named columns.

        This is a defensive sweep to handle any column reordering or saved layouts: it writes
        the values directly into the named columns for every row after the tree has been populated.
        """
        try:
            if tree is None:
                return
            cols = list(tree["columns"]) if "columns" in tree.keys() else []
            has_comment = 'comment' in cols
            # Some views use 'eng_materials' or 'engineering_materials' column name
            has_eng = 'eng_materials' in cols or 'engineering_materials' in cols

            for item in tree.get_children(''):
                sess = session_lookup.get(item) if session_lookup else None
                if not sess:
                    continue
                try:
                    if has_eng:
                        eng_col = 'eng_materials' if 'eng_materials' in cols else 'engineering_materials'
                        tree.set(item, eng_col, sess.get('engineering_materials', '') or sess.get('eng_materials', ''))
                    if has_comment:
                        tree.set(item, 'comment', '💬' if sess.get('comment', '').strip() else '')
                except Exception:
                    # Ignore individual cell failures
                    pass
        except Exception:
            pass

    def _deselect_on_empty_click(self, event, tree: ttk.Treeview) -> None:
        """Deselect all items when clicking on empty space in a treeview"""
        item = tree.identify_row(event.y)
        if not item:
            # Clicked on empty space - deselect all
            tree.selection_remove(*tree.selection())

    def _on_stats_tree_double_click(self, event) -> None:
        """Handle double-click on Mineral Analysis table to edit Hits column"""
        # Identify which column was clicked
        region = self.stats_tree.identify_region(event.x, event.y)
        if region != "cell":
            return
        
        column = self.stats_tree.identify_column(event.x)
        item = self.stats_tree.identify_row(event.y)
        
        if not item:
            return
        
        if displayed_column(self.stats_tree, column) != 'count':
            return

        # Get current values
        values = self.stats_tree.item(item, "values")
        if not values or len(values) < 9:
            return

        current_hits = values[8]  # Hits column

        # The tree iid is the exact material_stats/material_stats_all key
        material_name_full = item

        # Create edit dialog
        self._show_hits_edit_dialog(material_name_full, current_hits, item)
    
    def _show_hits_edit_dialog(self, material_name: str, current_hits: str, tree_item: str) -> None:
        """Show a themed dialog to edit the hits count for a material"""
        try:
            current_value = int(current_hits) if current_hits and current_hits != "—" else 0
        except ValueError:
            current_value = 0
        
        # Get theme colors
        from config import load_theme
        theme = load_theme()
        if theme == "elite_orange":
            bg_color = "#000000"
            fg_color = "#ff9900"
            text_color = "#ffffff"
            entry_bg = "#1a1a1a"
            btn_bg = "#1a1a1a"
            btn_fg = "#ff9900"
            btn_active_bg = "#2a2a2a"
            btn_border = "#ff6600"
        else:
            bg_color = "#1e1e1e"
            fg_color = "#e0e0e0"
            text_color = "#ffffff"
            entry_bg = "#2d2d2d"
            btn_bg = "#2a3a4a"
            btn_fg = "#e0e0e0"
            btn_active_bg = "#3a4a5a"
            btn_border = "#555555"
        
        # Create dialog window
        dialog = tk.Toplevel(self)
        dialog.withdraw()  # Hide immediately to prevent blinking on wrong monitor
        dialog.title("Edit Hits Count")
        dialog.configure(bg=bg_color)
        dialog.resizable(False, False)
        
        # Set app icon
        try:
            from icon_utils import get_app_icon_path
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                dialog.iconbitmap(icon_path)
        except:
            pass
        
        # Main frame
        main_frame = tk.Frame(dialog, bg=bg_color, padx=20, pady=15)
        main_frame.pack(fill="both", expand=True)
        
        # Title
        tk.Label(main_frame, text=f"Edit hits count for {material_name}:", 
                bg=bg_color, fg=fg_color, font=scaled_font(10, "bold")).pack(anchor="w", pady=(0, 10))

        # Current value
        tk.Label(main_frame, text=f"Current: {current_value}",
                bg=bg_color, fg=text_color, font=scaled_font(10)).pack(anchor="w", pady=(0, 3))

        # Hint text
        tk.Label(main_frame, text="(Reduce to fix accidental double prospects)",
                bg=bg_color, fg="#888888", font=scaled_font(8, "italic")).pack(anchor="w", pady=(0, 10))
        
        # Entry frame
        entry_frame = tk.Frame(main_frame, bg=bg_color)
        entry_frame.pack(fill="x", pady=(5, 15))
        
        tk.Label(entry_frame, text="New value:", bg=bg_color, fg=text_color,
                font=scaled_font(10)).pack(side="left")
        
        value_var = tk.StringVar(value=str(current_value))
        entry = tk.Entry(entry_frame, textvariable=value_var, width=8,
                        bg=entry_bg, fg=text_color, 
                        insertbackground=text_color,
                        selectbackground="#404040",
                        selectforeground=text_color,
                        font=scaled_font(11),
                        relief="solid", bd=1,
                        highlightbackground=btn_border,
                        highlightthickness=1)
        entry.pack(side="left", padx=(10, 10))
        
        # Result variable
        result = [None]
        
        def on_ok():
            try:
                new_val = int(value_var.get())
                if new_val < 0:
                    messagebox.showwarning("Invalid value", "Value cannot be negative", parent=dialog)
                    return
                result[0] = new_val
                dialog.destroy()
            except ValueError:
                messagebox.showwarning("Invalid value", "Please enter a valid number", parent=dialog)
        
        def on_cancel():
            dialog.destroy()
        
        # Buttons
        btn_frame = tk.Frame(main_frame, bg=bg_color)
        btn_frame.pack(pady=(5, 0))
        
        ok_btn = tk.Button(btn_frame, text="OK", command=on_ok, width=10,
                          bg=btn_bg, fg=btn_fg, 
                          activebackground=btn_active_bg, activeforeground=btn_fg,
                          relief="solid", bd=1,
                          highlightbackground=btn_border, highlightthickness=1,
                          font=scaled_font(9))
        ok_btn.pack(side="left", padx=(0, 10))
        
        cancel_btn = tk.Button(btn_frame, text="Cancel", command=on_cancel, width=10,
                              bg=btn_bg, fg=btn_fg,
                              activebackground=btn_active_bg, activeforeground=btn_fg,
                              relief="solid", bd=1,
                              highlightbackground=btn_border, highlightthickness=1,
                              font=scaled_font(9))
        cancel_btn.pack(side="left")
        
        # Bind Enter and Escape
        entry.bind("<Return>", lambda e: on_ok())
        dialog.bind("<Escape>", lambda e: on_cancel())
        
        # Center on parent, then show
        dialog.update_idletasks()
        main_parent = self.winfo_toplevel()
        main_parent._center_dialog_on_parent(dialog)
        dialog.deiconify()
        
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()
        
        try:
            dialog.grab_set()
        except:
            pass

        # Focus the entry AFTER focus_force/grab_set so the user can type immediately
        # without clicking. Deferred via after() to win against any late focus events.
        def _focus_entry():
            try:
                entry.focus_set()
                entry.select_range(0, tk.END)
                entry.icursor(tk.END)
            except Exception:
                pass
        dialog.after(50, _focus_entry)

        # Keep dialog on top while open
        def keep_on_top():
            try:
                if dialog.winfo_exists():
                    dialog.lift()
                    dialog.after(100, keep_on_top)
            except:
                pass
        dialog.after(100, keep_on_top)
        
        # Wait for dialog
        dialog.wait_window()
        
        # Process result
        if result[0] is not None and result[0] != current_value:
            if self._apply_hits_adjustment(material_name, current_value, result[0]):
                self._refresh_statistics_display()
            else:
                messagebox.showerror("Error", f"Could not adjust hits for {material_name}")
    
    def _apply_hits_adjustment(self, material_name: str, old_count: int, new_count: int) -> bool:
        """Apply hits adjustment - can reduce or increase within reason"""
        if new_count < old_count:
            # Reducing - use existing method
            return self.session_analytics.adjust_material_hits(material_name, new_count)
        elif new_count > old_count:
            # Increasing - need to add fake finds
            # This handles the case where user reduced too much and wants to restore
            stats = self.session_analytics.material_stats.get(material_name)
            stats_all = self.session_analytics.material_stats_all.get(material_name)
            
            # Create stats entry if it doesn't exist yet
            from mining_statistics import MaterialStatistics
            from datetime import datetime
            
            if not stats:
                stats = MaterialStatistics(material_name)
                self.session_analytics.material_stats[material_name] = stats
            
            adds_needed = new_count - old_count
            
            # Get a reasonable percentage to use (from existing finds or default)
            avg_pct = 15.0  # Default
            if stats.finds:
                avg_pct = sum(f.percentage for f in stats.finds) / len(stats.finds)
            elif stats_all and stats_all.finds:
                avg_pct = sum(f.percentage for f in stats_all.finds) / len(stats_all.finds)
            
            for _ in range(adds_needed):
                stats.add_find(avg_pct, datetime.now())
                if stats_all:
                    stats_all.add_find(avg_pct, datetime.now())
            
            return True
        return True  # No change needed
    
    def _reverse_abbreviate_material(self, display_name: str) -> str:
        """Reverse the abbreviation used in _abbreviate_material_for_stats to get original name"""
        # These are the abbreviations used in _abbreviate_material_for_stats
        reverse_map = {
            'Methanol Cryst': 'Methanol Monohydrate Crystals',
            'LTD': 'Low Temperature Diamonds',
            'Lithium Hydro': 'Lithium Hydroxide',
            'H. Peroxide': 'Hydrogen Peroxide',
            'Methane Clath': 'Methane Clathrate',
            'Liq Oxygen': 'Liquid Oxygen',
        }
        return reverse_map.get(display_name, display_name)

    def __init__(self, master: tk.Widget, va_root: str, status_cb, toggle_vars, text_overlay=None, main_app=None, announcement_vars=None, main_announcement_enabled=None, tooltip_class=None) -> None:
        self.toggle_vars = toggle_vars
        self.announcement_vars = announcement_vars or {}  # Add announcement vars
        super().__init__(master, padding=8)
        self.status_cb = status_cb
        self.text_overlay = text_overlay
        self.main_app = main_app  # Reference to main app for cargo monitor
        
        # Use the ToolTip class provided by main app for consistent tooltip behavior
        self.ToolTip = tooltip_class if tooltip_class is not None else (lambda w, t: None)  # Fallback to no-op if not provided
        
        # Use the main announcement toggle from Interface Options panel
        self.enabled = main_announcement_enabled if main_announcement_enabled is not None else tk.IntVar(value=1)

        # Create a custom style for smaller session buttons
        style = ttk.Style()
        style.configure("SmallDark.TButton",
                       font=scaled_font(8),  # Smaller font size
                       background="#444444",
                       foreground="#ffffff")
        style.map("SmallDark.TButton",
                 background=[("active", "#555555")])

        # Folders
        self.va_root = va_root
        
        # Use centralized path utilities for consistent dev/installer handling
        self.vars_dir = get_variables_dir()  # Variables folder (dev-aware)
        os.makedirs(self.vars_dir, exist_ok=True)
        
        # Get reports directory using centralized path utilities
        self.reports_dir = get_reports_dir()
        try:
            os.makedirs(self.reports_dir, exist_ok=True)
        except PermissionError as e:
            import tkinter.messagebox as mb
            mb.showerror(
                "Permission Error",
                f"Cannot create Reports folder:\n{self.reports_dir}\n\n"
                f"Error: {e}\n\n"
                f"Please run EliteMining as Administrator or manually create the folder."
            )
            raise
        
        # Clear any cached session data to prevent stale data issues
        self.reports_tab_session_lookup = {}

        

        # Initialize bookmarks system - use centralized path utility
        from path_utils import get_bookmarks_file
        self.bookmarks_file = get_bookmarks_file()
        print(f"[BOOKMARKS PATH] Using bookmarks file: {self.bookmarks_file}")
        self.bookmarks_data = []
        self._load_bookmarks()
        print(f"[BOOKMARKS PATH] Loaded {len(self.bookmarks_data)} bookmarks")

        # Load journal directory from config or detect default
        from config import _load_cfg
        cfg = _load_cfg()
        saved_dir = cfg.get("journal_dir", None)
        
        if saved_dir and os.path.exists(saved_dir):
            self.journal_dir = saved_dir
        else:
            self.journal_dir = self._detect_journal_dir_default() or ""
        
        # Status.json file path for real-time game state
        self.status_json_path = os.path.join(self.journal_dir, "Status.json")

        # Watcher state
        self._journal_attached = False

        # Last known system/body and location context
        self.last_system: str = ""
        self.last_body: str = ""
        self.last_body_type: str = ""  # e.g., "PlanetaryRing", "Planet", "Star"
        self.last_station_name: str = ""  # When docked at a station
        self.last_carrier_name: str = ""  # When near/docked at fleet carrier
        
        # Track whether we're processing startup events or real-time events
        self.startup_processing: bool = True
        
        # Defer journal scanning to prevent startup freeze
        # Will be called after UI is built
        self._initial_scan_pending = True

        # Prospector history view
        self.history: List[Tuple[str, str, str]] = []
        
        # Mining statistics tracker
        self.session_analytics = SessionAnalytics()

        # Announce config
        self.announce_map: Dict[str, bool] = self._load_announce_map()
        self.min_pct_map: Dict[str, float] = self._load_min_pct_map()
        self.threshold = tk.DoubleVar(value=self._load_threshold()) 
        self._startup_skip: bool = True
        

        # Session tracking
        self.session_active = False
        self.session_paused = False
        self.session_start: Optional[dt.datetime] = None
        self.session_pause_started: Optional[dt.datetime] = None
        self.session_paused_seconds: float = 0.0
        
        # Auto-switch tabs: pending switch to ring finder after session ends
        self._pending_ring_finder_switch = False
        self.session_system = tk.StringVar(value="")
        self.session_body = tk.StringVar(value="")
        self.session_mining_system = ""
        self.session_mining_body = ""  # Preserved mining location (won't be overwritten by docking events)
        self.session_elapsed = tk.StringVar(value="00:00:00")
        self.live_tph_var = tk.StringVar(value="")
        self.session_totals: Dict[str, float] = {}
        
        # Auto-start session on first prospector
        # Auto-start session - load from toggle file
        self.auto_start_on_prospector = False
        try:
            auto_start_file = os.path.join(self.vars_dir, "autoStartSession.txt")
            print(f"[DEBUG] Loading auto-start from: {auto_start_file}")
            if os.path.exists(auto_start_file):
                with open(auto_start_file, 'r') as f:
                    content = f.read().strip()
                    self.auto_start_on_prospector = content == "1"
                    print(f"[DEBUG] Auto-start file exists, content: '{content}', result: {self.auto_start_on_prospector}")
            else:
                print(f"[DEBUG] Auto-start file does not exist, defaulting to False")
        except Exception as e:
            log.error(f"[DEBUG] Error loading auto-start file: {e}")
            pass
        
        self.auto_end_session = False
        try:
            auto_end_file = os.path.join(self.vars_dir, "autoEndSession.txt")
            if os.path.exists(auto_end_file):
                with open(auto_end_file, 'r') as f:
                    self.auto_end_session = f.read().strip() == "1"
        except Exception:
            pass

        # Prompt when cargo full - load from toggle file
        self.prompt_on_cargo_full = False
        self.cargo_full_start_time = None  # Track when cargo became full
        self.cargo_full_prompted = False  # Track if we already prompted
        self._dialog_in_progress = False  # Guard flag to prevent concurrent modal dialogs (race condition fix)
        try:
            prompt_full_file = os.path.join(self.vars_dir, "promptWhenFull.txt")
            print(f"[DEBUG] Loading prompt-when-full from: {prompt_full_file}")
            if os.path.exists(prompt_full_file):
                with open(prompt_full_file, 'r') as f:
                    content = f.read().strip()
                    self.prompt_on_cargo_full = content == "1"
                    print(f"[DEBUG] Prompt-when-full file exists, content: '{content}', result: {self.prompt_on_cargo_full}")
            else:
                print(f"[DEBUG] Prompt-when-full file does not exist, defaulting to False")
        except Exception as e:
            log.error(f"[DEBUG] Error loading prompt-when-full file: {e}")
            pass
        
        # Multi-session mode - load from toggle file
        self.multi_session_mode = False  # Accumulate stats across multiple cargo loads
        try:
            multi_session_file = os.path.join(self.vars_dir, "multiSessionMode.txt")
            print(f"[DEBUG] Loading multi-session from: {multi_session_file}")
            if os.path.exists(multi_session_file):
                with open(multi_session_file, 'r') as f:
                    content = f.read().strip()
                    self.multi_session_mode = content == "1"
                    print(f"[DEBUG] Multi-session file exists, content: '{content}', result: {self.multi_session_mode}")
            else:
                print(f"[DEBUG] Multi-session file does not exist, defaulting to False")
        except Exception as e:
            log.error(f"[DEBUG] Error loading multi-session file: {e}")
            pass
        
        # Note: Multi-session and prompt-when-full are incompatible features
        # This will be handled in the UI initialization
        print(f"[DEBUG] After loading - auto_start: {self.auto_start_on_prospector}, prompt_on_cargo_full: {self.prompt_on_cargo_full}, multi_session: {self.multi_session_mode}")
        
        # Multi-session cumulative tracking (only used when multi_session_mode=True)
        self.session_total_mined = 0  # Total tons mined in session (cumulative)
        self.session_sold_transferred = 0  # Tons sold or transferred to carrier
        self.session_ejected = 0  # Tons lost by dumping/abandoning

        # UI
        self._build_ui()
        
        # Load last settings after UI is built
        self._load_last_material_settings()
        
        # Defer journal scanning to prevent blocking UI initialization
        if self._initial_scan_pending:
            self.after(100, self._deferred_initial_scan)
        
        # Automatically rebuild CSV on startup to ensure data is current
        self.after(500, self._auto_rebuild_csv_on_startup)
        
        self.after(1000, self._tick)
        
        # Link cargo monitor back to this prospector panel for multi-session mode detection
        if self.main_app and hasattr(self.main_app, 'cargo_monitor'):
            self.main_app.cargo_monitor.prospector_panel = self
            self.main_app.cargo_monitor.add_journal_listener(self._handle_journal_events)
        
        # Switch to real-time mode after startup processing is complete
        self.after(2000, self._enable_realtime_mode)
        
        # Check Status.json once after startup to get current location and override stale journal data
        self.after(2500, self._startup_sync_with_status)
        
        # Update ship info display every 2 seconds for first 10 seconds after startup
        for delay in [2000, 4000, 6000, 8000, 10000]:
            self.after(delay, self._update_ship_info_display)

        

    def _get_current_system(self) -> str:
        """Get current system from centralized app source or fallback to local tracking"""
        if self.main_app and hasattr(self.main_app, 'get_current_system'):
            system = self.main_app.get_current_system()
            if system:
                return system
        # Fallback to locally tracked system
        return self.last_system or ""

    # --- CFG passthrough ---
    def _load_cfg(self) -> Dict[str, Any]:
        return _load_cfg()

    def _save_cfg(self, cfg: Dict[str, Any]) -> None:
        _save_cfg(cfg)

    def _load_announce_map(self) -> Dict[str, bool]:
        cfg = self._load_cfg()
        raw = cfg.get("announce_map", {})
        out: Dict[str, bool] = {}
        for k in KNOWN_MATERIALS:
            if k in raw:
                out[k] = bool(raw[k])
            else:
                out[k] = True  # Default to enabled for new materials
        return out

    def _save_announce_map(self) -> None:
        cfg = self._load_cfg()
        cfg["announce_map"] = self.announce_map
        self._save_cfg(cfg)
        self._save_last_material_settings()
    
    def _get_current_docked_status(self) -> bool:
        """Get real-time docked status from Status.json file"""
        try:
            if os.path.exists(self.status_json_path):
                with open(self.status_json_path, 'r') as f:
                    status_data = json.load(f)
                    return status_data.get("Docked", False)
        except Exception as e:
            log.error(f"Error reading Status.json: {e}")
        return False
    
    def _get_current_status_data(self) -> dict:
        """Get all real-time status data from Status.json file for debugging"""
        try:
            if os.path.exists(self.status_json_path):
                with open(self.status_json_path, 'r') as f:
                    status_data = json.load(f)
                    return status_data
        except Exception as e:
            log.error(f"Error reading Status.json: {e}")
        return {}
    
    def _check_status_location_fields(self) -> None:
        """Check Status.json for location-relevant fields and update display if needed"""
        try:
            if os.path.exists(self.status_json_path):
                with open(self.status_json_path, 'r') as f:
                    status_data = json.load(f)
                    
                # Extract location-relevant fields
                docked = status_data.get("Docked", False)
                landed = status_data.get("Landed", False)
                destination_name = status_data.get("DestinationName", "")
                destination_body = status_data.get("DestinationBody", "")
                body_name = status_data.get("BodyName", "")
                
                # Check for nested Destination field (for fleet carriers)
                destination_info = status_data.get("Destination", {})
                destination_full_name = destination_info.get("Name", "") if destination_info else ""
                
                # Only show debug info for critical events
                # Removed excessive debug logging
                
                # Check if we have a destination AND we're actually at it (docked/landed)
                current_location = ""
                
                if destination_full_name and (docked or landed):
                    # Only use destination info if we're actually docked/landed, not just navigating to it
                    # Filter out placeholder/localization keys that Elite Dangerous sometimes generates
                    if destination_full_name.startswith('$') and destination_full_name.endswith(';'):
                        pass  # Ignore placeholder text
                    else:
                        # We have a valid destination and we're actually there
                        import re
                        # Check if this looks like a fleet carrier (contains callsign format)
                        carrier_match = re.search(r'([A-Z0-9]{3}-[A-Z0-9]{3})', destination_full_name)
                        if carrier_match:
                            # Use the full fleet carrier name instead of just the callsign
                            current_location = destination_full_name
                            if self.last_carrier_name != current_location:
                                self.last_carrier_name = current_location
                                self.last_station_name = ""
                                self._update_location_display()
                        else:
                            # Not a carrier format, might be a station
                            current_location = destination_full_name
                            if self.last_station_name != current_location:
                                self.last_station_name = current_location
                                self.last_carrier_name = ""
                                self._update_location_display()
                # Removed: Don't use destination as location when not docked/landed
                # This was causing fleet carrier destinations to override ring locations
                            
                elif docked and destination_name:
                    # Fallback to old DestinationName field if available (planetary stations, etc.)
                    current_location = destination_name
                    if self.last_station_name != current_location:
                        self.last_station_name = current_location
                        self.last_carrier_name = ""
                        self._update_location_display()
                        
                elif docked and body_name:
                    # We're docked somewhere but no specific destination name - might be a planetary outpost
                    # Use the body name as context
                    if self.last_body != body_name:
                        self.last_body = body_name
                        self.last_body_type = "Planet"  # Assume planet if docked but no station name
                        # Keep any existing station context, but update body
                        self._update_location_display()
                        
                elif landed and body_name:
                    # We're landed on a planet surface
                    if self.last_body != body_name:
                        # Debug removed - landed on planet
                        self.last_body = body_name
                        self.last_body_type = "Planet"  # Assume planet when landed
                        # Clear docked context since we're on planet surface, not docked
                        self.last_carrier_name = ""
                        self.last_station_name = ""
                        self._update_location_display()
                        
                elif not destination_full_name and not destination_name and not landed:
                    # No destination and not landed - clear docked context
                    if self.last_carrier_name or self.last_station_name:
                        self.last_carrier_name = ""
                        self.last_station_name = ""
                        self._update_location_display()
                        
        except Exception as e:
            log.error(f"Error checking status location fields: {e}")
    
    def _update_location_display(self) -> None:
        """Update the location display with current context"""
        # Update system field if we have one and it's empty
        current_system = self._get_current_system()
        if current_system and not self.session_system.get():
            self.session_system.set(current_system)
        
        # Update body field - pass system name for better filtering
        body_display = _extract_location_display(
            self.last_body or "", 
            self.last_body_type, 
            self.last_station_name, 
            self.last_carrier_name,
            current_system or self.session_system.get() or ""
        )
        self.session_body.set(body_display)
        
        # Update distance display using Ring Finder's calculator
        self._update_distance_display()
    
    def _update_distance_display(self) -> None:
        """Update distance display using centralized Distance Calculator"""
        try:
            # Get distance info from main app's Distance Calculator (already calculated)
            if self.main_app and hasattr(self.main_app, 'get_distance_info_text'):
                distance_text = self.main_app.get_distance_info_text()
                self.distance_info_label.config(text=distance_text)
            else:
                self.distance_info_label.config(text=f"➤ {t('mining_session.sol')} --- | {t('mining_session.home')} --- | {t('mining_session.fleet_carrier')} ---")
        except Exception as e:
            self.distance_info_label.config(text=f"➤ {t('mining_session.sol')} --- | {t('mining_session.home')} --- | {t('mining_session.fleet_carrier')} ---")
    
    def _update_ship_info_display(self) -> None:
        """Update the ship info display with current ship data from cargo monitor"""
        try:
            if (self.main_app and 
                hasattr(self.main_app, 'cargo_monitor') and 
                hasattr(self.main_app.cargo_monitor, 'get_ship_info_string')):
                ship_info = self.main_app.cargo_monitor.get_ship_info_string()
                
                if ship_info:
                    self.ship_info_label.config(text=ship_info)
                else:
                    self.ship_info_label.config(text="No ship data")
            else:
                self.ship_info_label.config(text="")
        except Exception as e:
            log.error(f"Error updating ship info: {e}")
            self.ship_info_label.config(text="")
    
    def _startup_sync_with_status(self) -> None:
        """Sync with Status.json on startup to override stale journal data with current game state"""
        self._check_status_location_fields()
        
        # If Status.json doesn't provide clear location info, the journal data might be stale
        # Force an update to show what we currently think the location is
        self._update_location_display()
    
    def _deferred_initial_scan(self) -> None:
        """Deferred journal scan - runs after UI is initialized to prevent startup freeze"""
        self._initial_scan_pending = False
        self._read_initial_location_from_journal()
        
        # Update location display with any data found during journal scan
        if self.last_system or self.last_body:
            self._update_location_display()
            print(f"[STARTUP] UI updated - System: '{self.session_system.get()}', Body: '{self.session_body.get()}'")
            
            # Notify main app of current system (single source of truth)
            # This is startup - NOT a visit (just loading saved location)
            if self.main_app and hasattr(self.main_app, 'update_current_system'):
                self.main_app.update_current_system(self.last_system, count_visit=False)
    
    def _read_initial_location_from_journal(self) -> None:
        """Read the most recent journal file to populate initial system/body location on startup
        
        Uses timestamp comparison to find the LATEST system event (handles CarrierJump after Location)
        """
        if not self.journal_dir or not os.path.isdir(self.journal_dir):
            return
        
        try:
            # Find the most recent journal file
            journal_files = [f for f in os.listdir(self.journal_dir) if f.startswith("Journal.") and f.endswith(".log")]
            if not journal_files:
                return
            
            # Sort by filename (date/time in name) to get most recent
            journal_files.sort(reverse=True)
            latest_journal = os.path.join(self.journal_dir, journal_files[0])
            
            # Read journal backwards to find most recent location event
            with open(latest_journal, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            
            # Scan more lines to handle cases where CarrierJump comes after Location
            latest_event = None
            latest_timestamp = None
            
            for line in reversed(lines):
                try:
                    entry = json.loads(line.strip())
                    event_type = entry.get("event", "")
                    
                    # Look for system-changing events
                    if event_type in ('FSDJump', 'Location', 'SupercruiseExit', 'SupercruiseEntry', 'Docked', 'CarrierJump'):
                        system = entry.get("StarSystem", "")
                        if not system:
                            continue
                        
                        timestamp_str = entry.get("timestamp", "")
                        
                        # Track the latest event by timestamp
                        if timestamp_str:
                            try:
                                from datetime import datetime
                                event_time = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                                
                                if latest_timestamp is None or event_time > latest_timestamp:
                                    latest_timestamp = event_time
                                    
                                    # For body info, prefer SupercruiseExit or Location
                                    body_name = entry.get("Body", "")
                                    body_type = entry.get("BodyType", "")
                                    
                                    latest_event = {
                                        'system': system,
                                        'body': body_name,
                                        'body_type': body_type,
                                        'star_pos': entry.get('StarPos')
                                    }
                            except Exception:
                                # Fallback: just use first system event if timestamp parsing fails
                                if latest_event is None:
                                    latest_event = {
                                        'system': system,
                                        'body': entry.get("Body", ""),
                                        'body_type': entry.get("BodyType", ""),
                                        'star_pos': entry.get('StarPos')
                                    }
                        else:
                            # No timestamp, use if we haven't found anything
                            if latest_event is None:
                                latest_event = {
                                    'system': system,
                                    'body': entry.get("Body", ""),
                                    'body_type': entry.get("BodyType", ""),
                                    'star_pos': entry.get('StarPos')
                                }
                            
                except (json.JSONDecodeError, KeyError):
                    continue
            
            # If we found system/body, save them (UI widgets don't exist yet)
            if latest_event:
                self.last_system = latest_event['system']
                self.last_system_star_pos = latest_event.get('star_pos')
                body_name = latest_event['body']
                body_type = latest_event['body_type']
                
                # Only set last_body if it's not just the system name (i.e., we're at a ring/planet, not a star)
                is_star = body_type == "Star" or body_name == self.last_system
                if body_name and not is_star:
                    self.last_body = body_name
                    self.last_body_type = body_type
                else:
                    self.last_body = ""
                    self.last_body_type = ""
                
                print(f"[STARTUP] Found system from journal: {self.last_system}")
                if self.last_body:
                    print(f"[STARTUP] Found body from journal: {self.last_body} (type: {self.last_body_type})")
                else:
                    print(f"[STARTUP] No body found in journal (at star or system)")
                    
        except Exception as e:
            log.error(f"Error reading initial location from journal: {e}")

    def _load_min_pct_map(self) -> Dict[str, float]:
        cfg = self._load_cfg()
        raw = cfg.get("min_pct_map", {})
        out: Dict[str, float] = {}
        for k in KNOWN_MATERIALS:
            try:
                # Use .get with a fallback value to simplify logic
                v = float(raw.get(k, 20.0))
                out[k] = max(0.0, min(100.0, v))
            except Exception:
                # Fallback to a default if parsing fails
                out[k] = 20.0
        return out

    def _save_min_pct_map(self) -> None:
        cfg = self._load_cfg()
        cfg["min_pct_map"] = self.min_pct_map
        self._save_cfg(cfg)
        self._save_last_material_settings()

    def _load_threshold(self) -> float:
        cfg = self._load_cfg()
        try:
            v = float(cfg.get("announce_threshold", 20.0))
            return max(0.0, v)
        except Exception:
            return 20.0

    def _save_threshold_value(self) -> None:
        try:
            cfg = self._load_cfg()
            cfg["announce_threshold"] = float(self.threshold.get())
            self._save_cfg(cfg)
            self._save_last_material_settings()  # Save material settings
        except Exception as e:
            log.exception("Saving threshold failed: %s", e)

    # --- Preset save/load methods ---


    def _load_last_material_settings(self):
        """Load the last used material settings on startup"""
        cfg = self._load_cfg()
        last_settings = cfg.get('last_material_settings', {})
        if last_settings:
            self.announce_map = last_settings.get('announce_map', {}).copy()  # Load announcement preferences
            self.min_pct_map = last_settings.get('min_pct_map', {}).copy()
            self.threshold.set(last_settings.get('announce_threshold', 20.0))
            
            # Restore Core/Non-Core settings from last_material_settings
            if hasattr(self, 'announcement_vars') and self.announcement_vars:
                if "Core Asteroids" in self.announcement_vars and "Core Asteroids" in last_settings:
                    self.announcement_vars["Core Asteroids"].set(last_settings["Core Asteroids"])
                if "Non-Core Asteroids" in self.announcement_vars and "Non-Core Asteroids" in last_settings:
                    self.announcement_vars["Non-Core Asteroids"].set(last_settings["Non-Core Asteroids"])
            
    def _save_last_material_settings(self):
        """Save current material settings as last used"""
        cfg = self._load_cfg()
        last_settings = {
            'announce_map': self.announce_map.copy(),
            'min_pct_map': self.min_pct_map.copy(),
            'announce_threshold': float(self.threshold.get()),
        }
        
        # Save Core/Non-Core asteroid settings if available
        if hasattr(self, 'announcement_vars') and self.announcement_vars:
            if "Core Asteroids" in self.announcement_vars:
                last_settings['Core Asteroids'] = self.announcement_vars["Core Asteroids"].get()
            if "Non-Core Asteroids" in self.announcement_vars:
                last_settings['Non-Core Asteroids'] = self.announcement_vars["Non-Core Asteroids"].get()
        
        cfg['last_material_settings'] = last_settings
        self._save_cfg(cfg)

    def _detect_journal_dir_default(self) -> Optional[str]:
        """Detect Elite Dangerous journal directory - works on all Windows languages"""
        home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
        
        # Try to get Saved Games folder using Windows Shell API (works on all languages)
        try:
            import ctypes
            from ctypes import wintypes
            
            # FOLDERID_SavedGames = {4C5C32FF-BB9D-43b0-B5B4-2D72E54EAAA4}
            FOLDERID_SavedGames = ctypes.c_char_p(b'{4C5C32FF-BB9D-43b0-B5B4-2D72E54EAAA4}')
            
            # Try SHGetKnownFolderPath (Vista+)
            SHGetKnownFolderPath = ctypes.windll.shell32.SHGetKnownFolderPath
            SHGetKnownFolderPath.argtypes = [ctypes.c_char_p, wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(wintypes.LPWSTR)]
            
            path_ptr = wintypes.LPWSTR()
            result = SHGetKnownFolderPath(FOLDERID_SavedGames, 0, 0, ctypes.byref(path_ptr))
            
            if result == 0:
                saved_games_path = path_ptr.value
                ctypes.windll.ole32.CoTaskMemFree(path_ptr)
                path = os.path.join(saved_games_path, "Frontier Developments", "Elite Dangerous")
                if os.path.isdir(path):
                    return path
        except Exception as e:
            log.debug(f"Shell API method failed: {e}")
        
        # Fallback: try common language variants
        for saved_games_name in ["Saved Games", "Gespeicherte Spiele", "Opgeslagen spellen", "Guardado juegos"]:
            path = os.path.join(home, saved_games_name, "Frontier Developments", "Elite Dangerous")
            if os.path.isdir(path):
                return path
        
        return None

    def _get_csv_path(self) -> str:
        """Get the consistent path to sessions_index.csv"""
        return os.path.join(self.reports_dir, "sessions_index.csv")

    def get_last_mined_lookup(self, system_names: list) -> dict:
        """Bulk lookup of the most recent mining report per (system, body) ring.

        Returns {(system, body): (display_date, timestamp_raw)} using the same
        system/body strings and date formatting as the Reports tab, so callers
        can match against Ring Finder's System / Planet-Ring columns and pass
        the result straight to open_report_by_system_body_timestamp().
        """
        result = {}
        if not system_names:
            return result
        wanted = {s.lower() for s in system_names if s}
        csv_path = self._get_csv_path()
        if not os.path.exists(csv_path):
            return result
        try:
            with open(csv_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    system = row.get('system', '')
                    if not system or system.lower() not in wanted:
                        continue
                    body = row.get('body', '')
                    timestamp_raw = row.get('timestamp_utc', '')
                    if not timestamp_raw:
                        continue
                    key = (system, body)
                    existing = result.get(key)
                    if existing is None or timestamp_raw > existing[1]:
                        try:
                            if timestamp_raw.endswith('Z'):
                                timestamp = dt.datetime.fromisoformat(timestamp_raw.replace('Z', '+00:00'))
                                timestamp = timestamp.replace(tzinfo=dt.timezone.utc).astimezone()
                            else:
                                timestamp = dt.datetime.fromisoformat(timestamp_raw)
                            display_date = timestamp.strftime("%m/%d/%y %H:%M")
                        except Exception:
                            display_date = timestamp_raw
                        result[key] = (display_date, timestamp_raw)
        except Exception as e:
            log.error(f"Error building last-mined lookup: {e}")
        return result

    def _resolve_session_ring(self, system: str, body: str) -> str:
        """Turn a planet location into the ring being mined.

        The game names only the planet when you drop at it or undock from a carrier
        parked in its ring, so the report would otherwise have no ring type.
        """
        if not system or not body or "ring" in body.lower():
            return body
        parts = body.split()
        parents = [body]
        # A moon such as "2 a" sits inside planet 2's rings ("2 A Ring")
        if len(parts) > 1 and len(parts[-1]) == 1 and parts[-1].isalpha() and parts[-2][-1:].isdigit():
            parents.append(" ".join(parts[:-1]))

        def on_planet(ring: str) -> bool:
            ring_l = ring.lower()
            return "ring" in ring_l and any(ring_l.startswith(p.lower() + " ") for p in parents)

        # Prefer the ring last mined around this planet
        mined = [(ts, ring) for (sys_name, ring), (_, ts) in self.get_last_mined_lookup([system]).items()
                 if sys_name.lower() == system.lower() and on_planet(ring)]
        if mined:
            return max(mined)[1]

        user_db = getattr(getattr(self.main_app, 'cargo_monitor', None), 'user_db', None)
        if user_db:
            rings = {h.get('body_name', '') for h in user_db.get_system_hotspots(system)}
            rings = [r for r in rings if on_planet(r)]
            if len(rings) == 1:
                return rings[0]
        return body

    def _clear_reports_cache(self):
        """Clear all cached report data to prevent stale data issues"""
        self.reports_tab_session_lookup = {}
    
    def _validate_csv_consistency(self) -> dict:
        """Validate CSV file consistency and return debug info"""
        csv_path = self._get_csv_path()
        info = {
            'csv_path': csv_path,
            'csv_exists': os.path.exists(csv_path),
            'reports_dir': self.reports_dir,
            'is_frozen': getattr(sys, 'frozen', False),
            'session_count': 0,
            'text_files_count': 0
        }
        
        # Count CSV sessions
        if info['csv_exists']:
            try:
                import csv
                with open(csv_path, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    info['session_count'] = sum(1 for row in reader)
            except Exception as e:
                info['csv_error'] = str(e)
        
        # Count text files
        try:
            text_files = [f for f in os.listdir(self.reports_dir) 
                         if f.lower().endswith('.txt') and f.startswith('Session')]
            info['text_files_count'] = len(text_files)
            if text_files:
                info['sample_text_files'] = text_files[:3]  # Show first 3 files
        except Exception as e:
            info['text_files_error'] = str(e)
        
        return info
    
    def _force_rebuild_and_refresh(self):
        """Force rebuild CSV and refresh reports tab with cache clearing"""
        try:
            # Clear all cached data
            self._clear_reports_cache()
            
            # Rebuild CSV from text files
            csv_path = self._get_csv_path()
            self._rebuild_csv_from_files_tab(csv_path, silent=False)
            
            # Force refresh the reports tab
            self._refresh_reports_tab()
            
            # Refresh statistics after rebuilding
            self._refresh_session_statistics()
            
        except Exception as e:
            log.error(f"[ERROR] Force rebuild failed: {e}")
            from tkinter import messagebox
            from ui.dialogs import center_window
            import tkinter as tk
            main_parent = self.winfo_toplevel()
            dialog = tk.Toplevel(main_parent)
            dialog.title("Rebuild Error")
            dialog.resizable(False, False)
            label = tk.Label(dialog, text=f"Failed to rebuild CSV and refresh: {str(e)}", padx=20, pady=20, fg="red")
            label.pack()
            center_window(dialog, main_parent)
            tk.Button(dialog, text="OK", command=dialog.destroy).pack(pady=10)
            # dialog.transient(main_parent)  # Disabled - causes focus issues
            
            # Force dialog to stay on top and have focus
            dialog.attributes('-topmost', True)
            dialog.lift()
            dialog.focus_force()
            
            try:
                dialog.grab_set()
            except:
                pass
            
            # Keep dialog on top while open
            def keep_on_top():
                try:
                    if dialog.winfo_exists():
                        dialog.lift()
                        dialog.after(100, keep_on_top)
                except:
                    pass
            dialog.after(100, keep_on_top)
            
            dialog.wait_window()
    
    def _clear_cache_and_refresh(self):
        """Clear all cached data and refresh reports tab without rebuilding CSV"""
        try:
            # Clear all cached data
            self._clear_reports_cache()
            
            # Force refresh the reports tab to reload from CSV
            self._refresh_reports_tab()
            
            # Refresh statistics after clearing cache
            self._refresh_session_statistics()
            
            # Show a brief status message
            self._set_status("Cache cleared and reports refreshed")
            
        except Exception as e:
            log.error(f"[ERROR] Clear cache failed: {e}")
            from tkinter import messagebox
            from ui.dialogs import center_window
            import tkinter as tk
            main_parent = self.winfo_toplevel()
            dialog = tk.Toplevel(main_parent)
            dialog.title("Clear Cache Error")
            dialog.resizable(False, False)
            label = tk.Label(dialog, text=f"Failed to clear cache: {str(e)}", padx=20, pady=20, fg="red")
            label.pack()
            center_window(dialog, main_parent)
            tk.Button(dialog, text="OK", command=dialog.destroy).pack(pady=10)
            # dialog.transient(main_parent)  # Disabled - causes focus issues
            
            # Force dialog to stay on top and have focus
            dialog.attributes('-topmost', True)
            dialog.lift()
            dialog.focus_force()
            
            try:
                dialog.grab_set()
            except:
                pass
            
            # Keep dialog on top while open
            def keep_on_top():
                try:
                    if dialog.winfo_exists():
                        dialog.lift()
                        dialog.after(100, keep_on_top)
                except:
                    pass
            dialog.after(100, keep_on_top)
            
            dialog.wait_window()
    
    def _validate_ui_csv_consistency(self):
        """Check if UI data matches CSV data and offer to fix inconsistencies"""
        try:
            if not hasattr(self, 'reports_tree_tab') or not self.reports_tree_tab:
                return
            
            csv_path = self._get_csv_path()
            if not os.path.exists(csv_path):
                return
            
            # Load CSV data
            import csv
            csv_data = {}
            with open(csv_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    # Use system+body+duration as key for matching
                    key = f"{row['system']}|{row['body']}|{row['elapsed']}"
                    csv_data[key] = {
                        'comment': row.get('comment', '').strip(),
                        'timestamp': row['timestamp_utc']
                    }
            
            # Check UI data against CSV
            inconsistencies = []
            for item in self.reports_tree_tab.get_children():
                # Use named column lookups to avoid index errors when columns change
                cols = list(self.reports_tree_tab['columns'])
                if not all(k in cols for k in ('system', 'body', 'duration', 'comment')):
                    continue

                ui_system = self.reports_tree_tab.set(item, 'system')
                ui_body = self.reports_tree_tab.set(item, 'body')
                ui_duration = self.reports_tree_tab.set(item, 'duration')
                ui_comment = self.reports_tree_tab.set(item, 'comment') or ''

                key = f"{ui_system}|{ui_body}|{ui_duration}"

                if key in csv_data:
                    csv_comment = csv_data[key]['comment']
                    if (ui_comment or '').strip() != (csv_comment or '').strip():
                        inconsistencies.append({
                            'key': key,
                            'ui_comment': ui_comment,
                            'csv_comment': csv_comment,
                            'system': ui_system,
                            'body': ui_body,
                            'item': item,
                            'values': list(self.reports_tree_tab.item(item, 'values'))
                        })
            
            # If inconsistencies found, offer to fix them  
            if inconsistencies:
                log.warning(f"[WARNING] Found {len(inconsistencies)} comment inconsistencies between UI and CSV")
                for inc in inconsistencies:
                    log.warning(f"[WARNING] {inc['system']} {inc['body']}: UI='{inc['ui_comment']}' vs CSV='{inc['csv_comment']}'")
                
                from ui.dialogs import centered_yesno_dialog
                result = centered_yesno_dialog(
                    self.winfo_toplevel(),
                    "Data Inconsistency Detected",
                    f"Found {len(inconsistencies)} sessions where the UI comment doesn't match the CSV file.\n\n"
                    f"Example: {inconsistencies[0]['system']} {inconsistencies[0]['body']}\n"
                    f"UI shows: '{inconsistencies[0]['ui_comment']}'\n"
                    f"CSV has: '{inconsistencies[0]['csv_comment']}'\n\n"
                    f"Click 'Yes' to update UI from CSV (recommended)\n"
                    f"Click 'No' to update CSV from UI\n"
                )
                
                if result is True:  # Update UI from CSV
                    for inc in inconsistencies:
                        try:
                            self.reports_tree_tab.set(inc['item'], 'comment', inc['csv_comment'])
                        except Exception:
                            # Fallback to replacing values list if set fails
                            new_values = list(inc['values'])
                            try:
                                comment_idx = list(self.reports_tree_tab['columns']).index('comment')
                                new_values[comment_idx] = inc['csv_comment']
                                self.reports_tree_tab.item(inc['item'], values=new_values)
                            except Exception:
                                pass
                    print(f"[INFO] Updated UI comments from CSV for {len(inconsistencies)} sessions")
                    
                elif result is False:  # Update CSV from UI
                    for inc in inconsistencies:
                        # Find the raw timestamp for CSV update
                        session_data = self.reports_tab_session_lookup.get(inc['item'])
                        raw_timestamp = session_data.get('timestamp_raw') if session_data else inc['values'][0]
                        self._update_comment_in_csv(raw_timestamp, inc['ui_comment'])
                    print(f"[INFO] Updated CSV comments from UI for {len(inconsistencies)} sessions")
                    
            else:
                print("[INFO] UI and CSV comment data is consistent")
                
        except Exception as e:
            log.error(f"[ERROR] Failed to validate UI/CSV consistency: {e}")

    # --- UI ---
    def _build_ui(self) -> None:
        nb = ttk.Notebook(self)
        self.nb = nb  # Store reference for tab switching
        nb.grid(row=0, column=0, sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        # Help link - positioned next to the last sub-tab (Reference) once all tabs exist
        from config import load_theme
        from ui.theme import get_theme_colors
        from ui.help_link import create_help_link
        _ms_theme = get_theme_colors(load_theme())
        self._session_help_link = create_help_link(
            nb, lambda: self._mining_help_sections.get(nb.select(), "mining-session-tab"),
            t('common.help_tooltip'), self.ToolTip,
            bg=_ms_theme["bg_accent"], fg=_ms_theme["tip_fg"])

        # Reports tab (live prospector readouts)
        rep = ttk.Frame(nb, padding=8)
        rep.columnconfigure(0, weight=1)
        rep.columnconfigure(1, weight=0)
        rep.rowconfigure(4, weight=1)  # PanedWindow gets the weight
        nb.add(rep, text=t('mining_session.mining_analytics'))
        self._mining_help_sections = {str(rep): "mining-session"}

        # --- Distance and Ship Info Row ---
        distance_ship_row = ttk.Frame(rep)
        distance_ship_row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(2, 4))
        distance_ship_row.columnconfigure(1, weight=1)  # Allow middle to expand
        
        # Distance info on the left - will be populated from Ring Finder's distance calculator
        from config import load_theme
        _pp_theme = load_theme()
        _pp_bg = "#0a0a0a" if _pp_theme == "elite_orange" else "#1e1e1e"
        
        ttk.Label(distance_ship_row, text=t('mining_session.distances'), font=scaled_font(9, "bold")).pack(side="left", padx=(0, 5))
        self.distance_info_label = tk.Label(distance_ship_row, text=f"➤ {t('mining_session.sol')} --- | {t('mining_session.home')} --- | {t('mining_session.fleet_carrier')} ---",
                                font=scaled_font(9), foreground="#ffcc00", bg=_pp_bg)
        self.distance_info_label.pack(side="left")

        # Ship info on the right side of the same row
        ship_info_frame = ttk.Frame(distance_ship_row)
        ship_info_frame.pack(side="right", padx=(20, 0))
        ttk.Label(ship_info_frame, text=t('mining_session.ship'), font=scaled_font(9, "bold")).pack(side="left", padx=(0, 5))
        self.ship_info_label = ttk.Label(ship_info_frame, text="", font=scaled_font(9, "bold"), foreground="#ffcc00")
        self.ship_info_label.pack(side="left")

        # --- System and Location Name Entry Row ---
        sysbody_row = ttk.Frame(rep)
        sysbody_row.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        sysbody_row.columnconfigure(0, weight=0, minsize=50)
        sysbody_row.columnconfigure(1, weight=0, minsize=120)
        sysbody_row.columnconfigure(2, weight=0, minsize=80)
        sysbody_row.columnconfigure(3, weight=1)

        ttk.Label(sysbody_row, text=t('mining_session.system'), font=scaled_font(9)).grid(row=0, column=0, sticky="w", padx=(0, 2))
        self.system_entry = ttk.Entry(sysbody_row, textvariable=self.session_system, width=40)
        self.system_entry.grid(row=0, column=1, sticky="w", padx=(0, 5))
        self.ToolTip(self.system_entry, t('tooltips.system_entry'))
        # Prevent unwanted text selection when tab switching or focus changes
        self.system_entry.bind('<FocusOut>', lambda e: self.system_entry.selection_clear())
        self.system_entry.bind('<Map>', lambda e: self.after(10, self.system_entry.selection_clear))

        ttk.Label(sysbody_row, text=t('mining_session.planet_ring'), font=scaled_font(9)).grid(row=0, column=2, sticky="w", padx=(0, 2))
        self.body_entry = ttk.Entry(sysbody_row, textvariable=self.session_body, width=15)
        self.body_entry.grid(row=0, column=3, sticky="w")
        self.ToolTip(self.body_entry, t('tooltips.body_entry'))
        # Prevent unwanted text selection when tab switching or focus changes
        self.body_entry.bind('<FocusOut>', lambda e: self.body_entry.selection_clear())
        self.body_entry.bind('<Map>', lambda e: self.after(10, self.body_entry.selection_clear))

        # --- Remove VA Variables path row ---
        # vrow = ttk.Frame(rep)
        # vrow.grid(row=2, column=0, sticky="w", pady=(6, 0))
        # ttk.Label(vrow, text="VA Variables:").pack(side="left")
        # self.va_lbl = tk.Label(vrow, text=self.vars_dir, fg="gray", font=("Segoe UI", 9))
        # self.va_lbl.pack(side="left", padx=(6, 0))

        # Create PanedWindow for adjustable table heights
        self.tables_paned = ttk.PanedWindow(rep, orient=tk.VERTICAL)
        self.tables_paned.grid(row=3, column=0, rowspan=2, columnspan=2, sticky="nsew", pady=(6, 0))
        
        # Prospector Reports pane
        prospector_pane = ttk.Frame(self.tables_paned)
        self.tables_paned.add(prospector_pane, weight=1)
        prospector_pane.columnconfigure(0, weight=1)
        prospector_pane.rowconfigure(1, weight=1)
        
        prospector_header = ttk.Frame(prospector_pane)
        prospector_header.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        ttk.Label(prospector_header, text=t('mining_session.prospector_reports'),
                  font=scaled_font(10, "bold")).pack(side="left")
        self._cv_add_columns_button(prospector_header, 'prospector_report')

        # Configure Prospector Reports Treeview style based on theme
        from config import load_theme
        pp_theme = load_theme()
        style = ttk.Style()
        
        if pp_theme == "elite_orange":
            tree_bg = "#1e1e1e"
            tree_fg = "#ff8c00"
            header_bg = "#1a1a1a"
            selection_bg = "#ff6600"
            selection_fg = "#000000"
            alt_row_bg = "#252525"
        elif pp_theme in ("modern", "modern_slate", "modern_orange"):
            tree_bg = modern_color("#1D2228")
            tree_fg = modern_color("#E6EAF0")
            header_bg = modern_color("#14171B")
            selection_bg = modern_color("#4A3520")
            selection_fg = "#FFFFFF"
            alt_row_bg = modern_color("#232A31")
        else:
            tree_bg = "#1e1e1e"
            tree_fg = "#e6e6e6"
            header_bg = "#2a2a2a"
            selection_bg = "#0078d7"
            selection_fg = "#ffffff"
            alt_row_bg = "#282828"
        
        style.configure("ProspectorReports.Treeview",
                       rowheight=scaled_px(25),
                       borderwidth=1,
                       relief="solid",
                       bordercolor="#333333",
                       background=tree_bg,
                       foreground=tree_fg,
                       fieldbackground=tree_bg,
                       font=scaled_font(9))
        style.configure("ProspectorReports.Treeview.Heading",
                       borderwidth=1,
                       relief="groove",
                       background=header_bg,
                       foreground=tree_fg,
                       padding=[5, 5],
                       anchor="w",
                       font=scaled_font(9, "bold"))
        style.map("ProspectorReports.Treeview",
                 background=[('selected', selection_bg)],
                 foreground=[('selected', selection_fg)])
        
        style.layout("ProspectorReports.Treeview.Heading", [
            ('Treeheading.cell', {'sticky': 'nswe'}),
            ('Treeheading.border', {'sticky':'nswe', 'children': [
                ('Treeheading.padding', {'sticky':'nswe', 'children': [
                    ('Treeheading.image', {'side':'right', 'sticky':''}),
                    ('Treeheading.text', {'sticky':'we'})
                ]})
            ]})
        ])

        # Create wrapper frame for bordered table
        tree_frame_prospector = ttk.Frame(prospector_pane, relief="solid", borderwidth=1)
        tree_frame_prospector.grid(row=1, column=0, sticky="nsew")

        self.tree = StripedTreeview(tree_frame_prospector, columns=("materials", "content", "time"), show="headings", height=4, style="ProspectorReports.Treeview")
        self.tree.tag_configure('oddrow', background=tree_bg, foreground=tree_fg)
        self.tree.tag_configure('evenrow', background=alt_row_bg, foreground=tree_fg)
        self.tree.heading("materials", text=t('mining_session.minerals'), anchor="w")
        self.tree.heading("content", text=t('mining_session.asteroid_content'), anchor="w")
        self.tree.heading("time", text=t('mining_session.time'), anchor="w")
        self.tree.column("materials", width=400, minwidth=150, anchor="w", stretch=False)
        self.tree.column("content", width=180, minwidth=100, anchor="w", stretch=False)
        self.tree.column("time", width=80, minwidth=60, anchor="w", stretch=True)
        
        # Setup column visibility for prospector reports
        self.setup_column_visibility(
            tree=self.tree,
            columns=("materials", "content", "time"),
            default_widths={"materials": 400, "content": 180, "time": 80},
            config_key='prospector_report',
            allow_reorder=True,
            use_displaycolumns=True
        )
        
        # Load saved column widths from config
        try:
            from config import load_prospector_report_column_widths
            saved_widths = load_prospector_report_column_widths()
            if saved_widths:
                for col_name, width in saved_widths.items():
                    if col_name == "time":
                        continue
                    try:
                        self.tree.column(col_name, width=width)
                    except:
                        pass
        except Exception as e:
            print(f"[DEBUG] Could not load Prospector Report column widths: {e}")

        # Bind column resize event to save widths
        def save_prospector_report_widths(event=None):
            try:
                from config import save_prospector_report_column_widths
                widths = {}
                for col in ["materials", "content"]:
                    try:
                        widths[col] = self.tree.column(col, "width")
                    except:
                        pass
                save_prospector_report_column_widths(widths)
            except Exception as e:
                print(f"[DEBUG] Could not save Prospector Report column widths: {e}")
        
        def keep_time_column_visible(event=None):
            room = self.tree.winfo_width() - self.tree.column("time", "minwidth")
            over = self.tree.column("materials", "width") + self.tree.column("content", "width") - room
            if over <= 0:
                return
            content_w = self.tree.column("content", "width")
            cut = min(over, content_w - self.tree.column("content", "minwidth"))
            self.tree.column("content", width=content_w - cut)
            over -= cut
            if over > 0:
                mat_w = self.tree.column("materials", "width")
                self.tree.column("materials", width=max(mat_w - over, self.tree.column("materials", "minwidth")))
        self.tree.bind("<Configure>", keep_time_column_visible, add="+")

        def on_prospector_columns_released(event=None):
            keep_time_column_visible()
            save_prospector_report_widths()
        self.tree.bind("<ButtonRelease-1>", on_prospector_columns_released)
        # Deselect when clicking empty space
        self.tree.bind("<Button-1>", lambda e: self._deselect_on_empty_click(e, self.tree))
        
        self.tree.grid(row=0, column=0, sticky="nsew")
        yscroll = ttk.Scrollbar(tree_frame_prospector, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscroll=yscroll.set)
        yscroll.grid(row=0, column=1, sticky="ns")
        
        tree_frame_prospector.grid_columnconfigure(0, weight=1)
        tree_frame_prospector.grid_rowconfigure(0, weight=1)
        
        # Add column header tooltips for Prospector Reports table
        def prospector_motion_handler(event):
            self._show_prospector_header_tooltip(event, self.tree)
        
        self.tree.bind("<Motion>", prospector_motion_handler)
        
        def hide_prospector_tooltip(event):
            if hasattr(self, '_prospector_tooltip_window') and self._prospector_tooltip_window:
                self._prospector_tooltip_window.destroy()
                self._prospector_tooltip_window = None
                self._current_prospector_tooltip_column = None
        
        self.tree.bind("<Leave>", hide_prospector_tooltip)

        # --- Live Mining Statistics Section ---
        # Material Analysis pane
        material_pane = ttk.Frame(self.tables_paned)
        self.tables_paned.add(material_pane, weight=1)
        material_pane.columnconfigure(0, weight=1)
        material_pane.rowconfigure(1, weight=1)
        
        # Restore saved sash position once the widget is mapped and visible
        def restore_sash_position(event=None, retries=5):
            try:
                from config import load_prospector_tables_sash_position
                saved_pos = load_prospector_tables_sash_position()
                if saved_pos is not None and saved_pos > 0:
                    self.tables_paned.update_idletasks()
                    self.tables_paned.sashpos(0, saved_pos)
                    actual = self.tables_paned.sashpos(0)
                    if abs(actual - saved_pos) > 10 and retries > 0:
                        self.after(500, lambda: restore_sash_position(retries=retries - 1))
                    else:
                        print(f"[DEBUG] Restored sash position: {actual} (target: {saved_pos})")
            except Exception as e:
                if retries > 0:
                    self.after(500, lambda: restore_sash_position(retries=retries - 1))
                else:
                    print(f"[DEBUG] Could not restore sash position: {e}")
        
        # Bind to <Map> event so restore happens when widget becomes visible
        def on_paned_map(event):
            self.tables_paned.unbind("<Map>")
            self.after(500, restore_sash_position)
        
        self.tables_paned.bind("<Map>", on_paned_map)
        
        # Save sash position when it changes
        def save_sash_position(event=None):
            try:
                from config import save_prospector_tables_sash_position
                pos = self.tables_paned.sashpos(0)
                save_prospector_tables_sash_position(pos)
            except Exception as e:
                print(f"[DEBUG] Could not save prospector tables sash position: {e}")
        
        self.tables_paned.bind("<ButtonRelease-1>", save_sash_position)
        
        mineral_header_frame = ttk.Frame(material_pane)
        mineral_header_frame.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        mineral_header_frame.columnconfigure(1, weight=1)
        
        ttk.Label(mineral_header_frame, text=t('mining_session.material_analysis'), font=scaled_font(10, "bold")).grid(row=0, column=0, sticky="w")
        material_info = ttk.Label(mineral_header_frame, text="\u24d8", foreground=modern_color("#8A94A3"),
                                  cursor="hand2", font=scaled_font(10))
        material_info.grid(row=0, column=1, sticky="w", padx=(6, 2))
        self.ToolTip(material_info, t('mining_session.double_click_hint'))
        
        self._cv_add_columns_button(mineral_header_frame, 'mineral_analysis',
                                    row=0, column=2, sticky="e", padx=(8, 0))

        stats_frame = ttk.Frame(material_pane)
        stats_frame.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(0, 0))
        stats_frame.columnconfigure(0, weight=1)
        stats_frame.rowconfigure(0, weight=1)
        
        # Configure Mineral Analysis Treeview style (theme-aware - uses same vars from ProspectorReports)
        style.configure("MineralAnalysis.Treeview",
                       rowheight=scaled_px(25),
                       borderwidth=1,
                       relief="solid",
                       bordercolor="#333333",
                       background=tree_bg,
                       foreground=tree_fg,
                       fieldbackground=tree_bg,
                       font=scaled_font(9))
        style.configure("MineralAnalysis.Treeview.Heading",
                       borderwidth=1,
                       relief="groove",
                       background=header_bg,
                       foreground=tree_fg,
                       padding=[5, 5],
                       anchor="w",
                       font=scaled_font(9, "bold"))
        style.map("MineralAnalysis.Treeview",
                 background=[('selected', selection_bg)],
                 foreground=[('selected', selection_fg)])
        
        style.layout("MineralAnalysis.Treeview.Heading", [
            ('Treeheading.cell', {'sticky': 'nswe'}),
            ('Treeheading.border', {'sticky':'nswe', 'children': [
                ('Treeheading.padding', {'sticky':'nswe', 'children': [
                    ('Treeheading.image', {'side':'right', 'sticky':''}),
                    ('Treeheading.text', {'sticky':'we'})
                ]})
            ]})
        ])
        
        # Create wrapper frame for bordered table
        tree_frame_mineral = ttk.Frame(stats_frame, relief="solid", borderwidth=1)
        tree_frame_mineral.grid(row=0, column=0, sticky="nsew")
        
        # Statistics tree for live percentage yields
        self.stats_tree = StripedTreeview(tree_frame_mineral, columns=("material", "tons", "tph", "tons_per", "avg_all", "avg_pct", "best_pct", "latest_pct", "count", "core_hits", "all_hits", "quality_rate", "_spacer"),
                           show="headings", height=7, style="MineralAnalysis.Treeview")
        self.stats_tree.tag_configure('oddrow', background=tree_bg, foreground=tree_fg)
        self.stats_tree.tag_configure('evenrow', background=alt_row_bg, foreground=tree_fg)
        self.stats_tree.heading("material", text=t('mining_session.mineral_thr'), anchor="w")
        self.stats_tree.heading("tons", text=t('mining_session.tons'), anchor="w")
        self.stats_tree.heading("tph", text=t('mining_session.tph'), anchor="w")
        self.stats_tree.heading("tons_per", text=t('mining_session.t_ast'), anchor="w")
        self.stats_tree.heading("avg_all", text=t('mining_session.avg_all'), anchor="w")
        self.stats_tree.heading("avg_pct", text=t('mining_session.avg_thr'), anchor="w")
        self.stats_tree.heading("best_pct", text=t('mining_session.best_pct'), anchor="w")
        self.stats_tree.heading("latest_pct", text=t('mining_session.latest_pct'), anchor="w")
        self.stats_tree.heading("count", text=t('mining_session.hits'), anchor="w")
        self.stats_tree.heading("core_hits", text=t('mining_session.core_hits'), anchor="w")
        self.stats_tree.heading("all_hits", text=t('mining_session.all_hits'), anchor="w")
        self.stats_tree.heading("quality_rate", text=t('mining_session.quality_rate'), anchor="w")
        self.stats_tree.heading("_spacer", text="", anchor="w")

        # minwidth is derived from the actual rendered header text width (at the
        # scaled heading font) rather than a fixed guess, so headers can never be
        # squeezed below what their own label needs, at any UI scale or language.
        import tkinter.font as _tkfont
        _heading_font = _tkfont.Font(font=scaled_font(9, "bold"))
        _base_widths = {"material": 135, "tons": 65, "tph": 65, "tons_per": 85, "avg_all": 95,
                        "avg_pct": 130, "best_pct": 80, "latest_pct": 80, "count": 100,
                        "core_hits": 80, "all_hits": 95, "quality_rate": 125}
        _header_pad = scaled_px(24)  # header cell padding + sort-arrow space

        def _min_for(col_name):
            header_text = self.stats_tree.heading(col_name, "text")
            text_width = _heading_font.measure(header_text) + _header_pad
            return max(text_width, scaled_px(50))

        _minwidths = {col: _min_for(col) for col in _base_widths}

        for col_name, base_width in _base_widths.items():
            self.stats_tree.column(col_name, width=max(scaled_px(base_width), _minwidths[col_name]),
                                   minwidth=_minwidths[col_name], anchor="w", stretch=False)
        self.stats_tree.column("material", anchor="w")
        for _c in ("tons", "tph", "tons_per", "avg_all", "avg_pct", "best_pct", "latest_pct",
                   "count", "core_hits", "all_hits", "quality_rate"):
            self.stats_tree.column(_c, anchor="center")
            self.stats_tree.heading(_c, anchor="center")
        self.stats_tree.column("_spacer", width=scaled_px(20), minwidth=scaled_px(20), anchor="w", stretch=True)

        # Setup column visibility for material analysis
        self.setup_column_visibility(
            tree=self.stats_tree,
            columns=("material", "tons", "tph", "tons_per", "avg_all", "avg_pct", "best_pct", "latest_pct", "count", "core_hits", "all_hits", "quality_rate"),
            default_widths={col: max(scaled_px(w), _minwidths[col]) for col, w in _base_widths.items()},
            config_key='mineral_analysis',
            use_displaycolumns=True,
            allow_reorder=True
        )

        # Load saved column widths from config — but never let an old (pre-scale)
        # saved width sit below the current scaled minwidth, or headers get squeezed.
        try:
            from config import load_mineral_analysis_column_widths
            saved_widths = load_mineral_analysis_column_widths()
            if saved_widths:
                for col_name, width in saved_widths.items():
                    try:
                        current_minwidth = self.stats_tree.column(col_name, "minwidth")
                        self.stats_tree.column(col_name, width=max(width, current_minwidth))
                    except:
                        pass
        except Exception as e:
            print(f"[DEBUG] Could not load Mineral Analysis column widths: {e}")

        # Bind column resize event to save widths
        def save_mineral_analysis_widths(event=None):
            try:
                from config import save_mineral_analysis_column_widths
                widths = {}
                for col in ["material", "tons", "tph", "tons_per", "avg_all", "avg_pct", "best_pct", "latest_pct", "count", "core_hits", "all_hits", "quality_rate"]:
                    try:
                        widths[col] = self.stats_tree.column(col, "width")
                    except:
                        pass
                save_mineral_analysis_column_widths(widths)
            except Exception as e:
                print(f"[DEBUG] Could not save Mineral Analysis column widths: {e}")
        
        self.stats_tree.bind("<ButtonRelease-1>", save_mineral_analysis_widths)
        # Deselect when clicking empty space
        self.stats_tree.bind("<Button-1>", lambda e: self._deselect_on_empty_click(e, self.stats_tree))
        
        # Double-click on Hits column to edit (for correcting accidental double prospects)
        self.stats_tree.bind("<Double-1>", self._on_stats_tree_double_click)
        
        self.stats_tree.grid(row=0, column=0, sticky="ew")
        
        # Add vertical scrollbar for Material Analysis
        stats_yscrollbar = ttk.Scrollbar(tree_frame_mineral, orient="vertical", command=self.stats_tree.yview)
        stats_yscrollbar.grid(row=0, column=1, sticky="ns")
        self.stats_tree.configure(yscroll=stats_yscrollbar.set)
        
        tree_frame_mineral.grid_columnconfigure(0, weight=1)
        tree_frame_mineral.grid_rowconfigure(0, weight=1)
        
        # Add horizontal scrollbar for Material Analysis
        stats_xscrollbar = ttk.Scrollbar(stats_frame, orient="horizontal", command=self.stats_tree.xview)
        stats_xscrollbar.grid(row=1, column=0, sticky="ew")
        self.stats_tree.configure(xscrollcommand=stats_xscrollbar.set)
        
        # Add column header tooltips for Material Analysis table
        def mineral_motion_handler(event):
            self._show_mineral_header_tooltip(event, self.stats_tree)
        
        self.stats_tree.bind("<Motion>", mineral_motion_handler)
        
        def hide_mineral_tooltip(event):
            if hasattr(self, '_mineral_tooltip_window') and self._mineral_tooltip_window:
                self._mineral_tooltip_window.destroy()
                self._mineral_tooltip_window = None
                self._current_mineral_tooltip_column = None
        
        self.stats_tree.bind("<Leave>", hide_mineral_tooltip)
        
        # Session summary labels (below PanedWindow)
        summary_frame = ttk.Frame(rep)
        summary_frame.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        summary_frame.columnconfigure(1, weight=1)
        
        ttk.Label(summary_frame, text=t('mining_session.session_summary'), font=scaled_font(9, "bold")).grid(row=0, column=0, sticky="w")
        self.stats_summary_label = ttk.Label(summary_frame, text=t('mining_session.no_data_yet'),
                                             foreground=self._summary_colors()[1])
        self.stats_summary_label.grid(row=0, column=1, sticky="w", padx=(10, 0))
        
        # Session controls (moved from Session tab)
        controls_frame = ttk.Frame(rep)
        controls_frame.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        controls_frame.columnconfigure(0, weight=0)  # Left: session controls
        controls_frame.columnconfigure(1, weight=1, minsize=140)  # Center: elapsed time (expandable with min width)
        controls_frame.columnconfigure(2, weight=0)  # Right: export button
        
        # Left side: Session start/stop controls
        session_controls = ttk.Frame(controls_frame)
        session_controls.grid(row=0, column=0, sticky="w")
        
        self.start_btn = tk.Button(session_controls, text=t('mining_session.start'), command=self._session_start, 
                                 bg="#2a5a2a", fg="#ffffff", 
                                 activebackground="#3a6a3a", activeforeground="#ffffff",
                                 relief="solid", bd=1, cursor="hand2", width=10,
                                 highlightbackground="#1a3a1a", highlightcolor="#1a3a1a")
        self.start_btn.pack(side="left")
        self.ToolTip(self.start_btn, t('tooltips.start_session'))
        
        self.pause_resume_btn = tk.Button(session_controls, text=t('mining_session.pause'), command=self._toggle_pause_resume, state="disabled", 
                                        bg="#5a4a2a", fg="#ffffff", 
                                        activebackground="#6a5a3a", activeforeground="#ffffff",
                                        relief="solid", bd=1, cursor="hand2", width=10,
                                        highlightbackground="#3a2a1a", highlightcolor="#3a2a1a")
        self.pause_resume_btn.pack(side="left", padx=(4, 0))
        self.ToolTip(self.pause_resume_btn, t('tooltips.pause_session'))
        
        self.stop_btn = tk.Button(session_controls, text=t('mining_session.end'), command=self._session_stop, state="disabled", 
                                bg="#5a2a2a", fg="#ffffff", 
                                activebackground="#6a3a3a", activeforeground="#ffffff",
                                relief="solid", bd=1, cursor="hand2", width=10,
                                highlightbackground="#3a1a1a", highlightcolor="#3a1a1a")
        self.stop_btn.pack(side="left", padx=(4, 0))
        self.ToolTip(self.stop_btn, t('tooltips.stop_session'))
        
        self.cancel_btn = tk.Button(session_controls, text=t('mining_session.cancel'), command=self._session_cancel, state="disabled", 
                                  bg="#4a4a4a", fg="#ffffff", 
                                  activebackground="#5a5a5a", activeforeground="#ffffff",
                                  relief="solid", bd=1, cursor="hand2", width=10,
                                  highlightbackground="#2a2a2a", highlightcolor="#2a2a2a")
        self.cancel_btn.pack(side="left", padx=(4, 0))
        self.ToolTip(self.cancel_btn, t('tooltips.cancel_session'))
        
        # Session options frame (below buttons for checkboxes)
        options_frame = ttk.Frame(controls_frame)
        options_frame.grid(row=1, column=0, sticky="w", pady=(4, 0))
        
        # Get theme for checkbox styling
        from config import load_theme
        _opt_theme = load_theme()
        if _opt_theme == "elite_orange":
            _opt_bg = "#000000"  # Black background for orange theme
            _opt_select = "#000000"
        else:
            _opt_bg = "#1e1e1e"
            _opt_select = "#1e1e1e"
        
        # Auto-start session checkbox
        auto_start_ui_value = 1 if self.auto_start_on_prospector else 0
        print(f"[DEBUG] UI Init - auto_start boolean: {self.auto_start_on_prospector}, UI value: {auto_start_ui_value}")
        self.auto_start_var = tk.IntVar()  # Initialize without value first
        auto_start_cb = ThemedCheckbutton(
            options_frame, 
            text=t('mining_session.auto_start'), 
            variable=self.auto_start_var,
            # Don't set command yet - will add after setting value
            bg=_opt_bg, 
            fg="#ffffff", 
            selectcolor=_opt_select, 
            activebackground=_opt_bg,
            activeforeground="#ffffff", 
            highlightthickness=0, 
            bd=0,
            font=scaled_font(9),
            padx=8,
            pady=0,
            anchor="w",
            relief="flat"
        )
        auto_start_cb.pack(side="left")
        self.auto_start_var.set(auto_start_ui_value)  # Set value without callback
        auto_start_cb.config(command=self._on_auto_start_checkbox_toggle)  # Now add callback
        print(f"[DEBUG] Auto-start checkbox created and value set to: {auto_start_ui_value}")
        self.ToolTip(auto_start_cb, t('tooltips.auto_start'))

        self.auto_end_var = tk.IntVar(value=1 if self.auto_end_session else 0)
        auto_end_cb = ThemedCheckbutton(
            options_frame,
            text=t('mining_session.auto_end'),
            variable=self.auto_end_var,
            command=self._on_auto_end_checkbox_toggle,
            bg=_opt_bg,
            fg="#ffffff",
            selectcolor=_opt_select,
            activebackground=_opt_bg,
            activeforeground="#ffffff",
            highlightthickness=0,
            bd=0,
            font=scaled_font(9),
            padx=8,
            pady=0,
            anchor="w",
            relief="flat"
        )
        auto_end_cb.pack(side="left", padx=(10, 0))
        self.auto_end_cb = auto_end_cb
        if self.multi_session_mode:
            auto_end_cb.config(state="disabled", fg="#666666")
        self.ToolTip(auto_end_cb, t('tooltips.auto_end'))

        # Prompt when cargo full checkbox - preserve user's saved setting
        # If both multi-session and prompt-when-full are enabled, we'll disable prompt UI but keep the setting
        initial_prompt_value = 1 if self.prompt_on_cargo_full else 0
        print(f"[DEBUG] UI Init - prompt_on_cargo_full boolean: {self.prompt_on_cargo_full}, UI value: {initial_prompt_value}")
        self.prompt_on_full_var = tk.IntVar()  # Initialize without value first
        self.prompt_on_full_cb = ThemedCheckbutton(
            options_frame, 
            text=t('mining_session.prompt_when_full'), 
            variable=self.prompt_on_full_var,
            # Don't set command yet - will add after setting value
            bg=_opt_bg, 
            fg="#ffffff", 
            selectcolor=_opt_select, 
            activebackground=_opt_bg,
            activeforeground="#ffffff", 
            highlightthickness=0, 
            bd=0,
            font=scaled_font(9),
            padx=8,
            pady=0,
            anchor="w",
            relief="flat"
        )
        self.prompt_on_full_cb.pack(side="left", padx=(10, 0))
        self.prompt_on_full_var.set(initial_prompt_value)  # Set value without callback
        self.prompt_on_full_cb.config(command=self._on_prompt_on_full_checkbox_toggle)  # Now add callback
        print(f"[DEBUG] Prompt-when-full checkbox created and value set to: {initial_prompt_value}")
        
        # Disable prompt checkbox if multi-session is active (incompatible features)
        if self.multi_session_mode:
            self.prompt_on_full_cb.config(state="disabled", fg="#666666")
            self.prompt_on_full_var.set(0)  # Uncheck when multi-session is active
            print(f"[DEBUG] Prompt-when-full checkbox disabled and unchecked due to multi-session mode")
        else:
            self.prompt_on_full_cb.config(state="normal", fg="#ffffff")
            print(f"[DEBUG] Prompt-when-full checkbox enabled (single session mode)")
        
        self.ToolTip(self.prompt_on_full_cb, t('tooltips.prompt_full'))
        
        # Multi-session mode checkbox
        multi_session_ui_value = 1 if self.multi_session_mode else 0
        print(f"[DEBUG] UI Init - multi_session_mode boolean: {self.multi_session_mode}, UI value: {multi_session_ui_value}")
        self.multi_session_var = tk.IntVar()  # Initialize without value first
        multi_session_cb = ThemedCheckbutton(
            options_frame, 
            text=t('mining_session.multi_session'), 
            variable=self.multi_session_var,
            # Don't set command yet - will add after setting value
            bg=_opt_bg, 
            fg="#ffffff", 
            selectcolor=_opt_select, 
            activebackground=_opt_bg,
            activeforeground="#ffffff", 
            highlightthickness=0, 
            bd=0,
            font=scaled_font(9),
            padx=8,
            pady=0,
            anchor="w",
            relief="flat"
        )
        multi_session_cb.pack(side="left", padx=(10, 0))
        self.multi_session_var.set(multi_session_ui_value)  # Set value without callback
        multi_session_cb.config(command=self._on_multi_session_checkbox_toggle)  # Now add callback
        print(f"[DEBUG] Multi-session checkbox created and value set to: {multi_session_ui_value}")
        self.ToolTip(multi_session_cb, t('tooltips.multi_session'))
        
        # Apply initial state: If multi-session is already enabled (loaded from file), disable "Prompt when full"
        if self.multi_session_mode:
            self.prompt_on_full_cb.config(state="disabled", fg="#666666")
        
        print(f"[DEBUG] After UI creation - auto_start: {self.auto_start_on_prospector}, prompt_on_cargo_full: {self.prompt_on_cargo_full}, multi_session: {self.multi_session_mode}")
        
        # Center: Elapsed time display
        elapsed_frame = ttk.Frame(controls_frame)
        elapsed_frame.grid(row=0, column=1, sticky="ew", padx=(10, 10))
        
        ttk.Label(elapsed_frame, text=t('mining_session.elapsed') + ":").pack(side="left")
        self.elapsed_lbl = ttk.Label(elapsed_frame, textvariable=self.session_elapsed, font=scaled_font(9, "bold"))
        self.elapsed_lbl.pack(side="left", padx=(6, 0))
        
        # Right side: Export button (Reports moved to dedicated tab)
        buttons_frame = ttk.Frame(controls_frame)
        buttons_frame.grid(row=0, column=2, sticky="e")
        
        # Graphs tab - Analytics visualization (Session tab removed and merged into Prospector)
        # COMBINED: Analytics tab with Graphs and Statistics sub-sections
        analytics = ttk.Frame(nb, padding=8)
        nb.add(analytics, text=t('mining_session.analytics'))
        self._mining_help_sections[str(analytics)] = "mining-analytics"
        analytics.columnconfigure(0, weight=1)
        analytics.rowconfigure(0, weight=1)
        
        # Create internal notebook for Graphs and Statistics
        analytics_nb = ttk.Notebook(analytics)
        analytics_nb.pack(fill="both", expand=True)
        
        # Graphs sub-tab
        if CHARTS_AVAILABLE:
            charts = ttk.Frame(analytics_nb, padding=8)
            analytics_nb.add(charts, text=t('mining_session.graphs'))
            charts.columnconfigure(0, weight=1)
            charts.rowconfigure(0, weight=1)
            
            # Create graphs panel
            self.charts_panel = MiningChartsPanel(charts, self.session_analytics, self.main_app)
            self.charts_panel.ToolTip = self.ToolTip  # Pass ToolTip function to charts panel
            self.charts_panel.setup_tooltips()  # Setup tooltips after ToolTip is assigned
            self.charts_panel.grid(row=0, column=0, sticky="nsew")
        else:
            self.charts_panel = None
        
        # Statistics sub-tab
        statistics = ttk.Frame(nb, padding=8)
        self._statistics_tab_frame = statistics
        nb.add(statistics, text=t('mining_session.statistics'))
        self._mining_help_sections[str(statistics)] = "mining-statistics"
        statistics.columnconfigure(0, weight=1)
        statistics.rowconfigure(0, weight=1)
        
        # Create the statistics panel content
        self._create_statistics_panel(statistics)

        # Reports tab - Session reports and management
        reports = ttk.Frame(nb, padding=8)
        self._reports_tab_frame = reports
        nb.insert(statistics, reports, text=t('mining_session.reports'))
        self._mining_help_sections[str(reports)] = "reports"
        reports.columnconfigure(0, weight=1)
        reports.rowconfigure(0, weight=1)
        
        # Create the reports panel content
        self._create_reports_panel(reports)

        # Mining Missions tab - Track active mining missions
        try:
            from mining_missions_tab import MiningMissionsTab
            missions_frame = ttk.Frame(nb, padding=8)
            nb.add(missions_frame, text=t('mining_missions.title'))
            self._mining_help_sections[str(missions_frame)] = "mining-missions"
            missions_frame.columnconfigure(0, weight=1)
            missions_frame.rowconfigure(0, weight=1)
            
            # Create missions tab content
            self.missions_tab = MiningMissionsTab(missions_frame)
            self.missions_tab.pack(fill="both", expand=True)
            self._missions_tab_frame = missions_frame
            
            # Pass references after main app is set
            if self.main_app:
                self.missions_tab.set_main_app(self.main_app)
                if hasattr(self.main_app, 'ring_finder'):
                    self.missions_tab.set_ring_finder(self.main_app.ring_finder)
                if hasattr(self.main_app, 'cargo_monitor'):
                    self.missions_tab.set_cargo_monitor(self.main_app.cargo_monitor)
        except Exception as e:
            print(f"[DEBUG] Could not create Mining Missions sub-tab: {e}")
            self.missions_tab = None
        
        # Ring Guide/Reference tab - Show minerals by ring type
        try:
            from ring_guide_tab import RingGuideTab
            reference_frame = ttk.Frame(nb, padding=8)
            nb.add(reference_frame, text=t('ring_guide.tab_title'))
            self._mining_help_sections[str(reference_frame)] = "ring-mining-reference"
            reference_frame.columnconfigure(0, weight=1)
            reference_frame.rowconfigure(0, weight=1)
            
            # Create reference tab content
            self.ring_guide_tab = RingGuideTab(reference_frame)
            self.ring_guide_tab.pack(fill="both", expand=True)
        except Exception as e:
            print(f"[DEBUG] Could not create Ring Guide sub-tab: {e}")
            self.ring_guide_tab = None

        # Now that all sub-tabs exist, place the help link right after the last one (Reference).
        # ttk.Notebook has no working bbox-for-tab API, so find the tab strip's right edge by
        # scanning identify() (a real ttk command) for where it stops reporting a tab/label.
        def _tab_strip_right_edge():
            nb.update_idletasks()
            width = nb.winfo_width()
            if width <= 1:
                return None
            last_x = None
            for x in range(0, width, 4):
                if nb.identify(x, 10):
                    last_x = x
            return last_x

        def _position_session_help_link(event=None):
            end_x = _tab_strip_right_edge()
            if end_x is not None:
                self._session_help_link.place(x=end_x + 10, y=4, anchor="nw")
                return True
            return False

        def _poll_position():
            if not _position_session_help_link():
                nb.after(150, _poll_position)

        nb.bind("<Map>", _position_session_help_link, add="+")
        nb.bind("<Configure>", _position_session_help_link, add="+")
        _poll_position()
        nb.after(50, _position_session_help_link)



    # --- Reports window (reads from CSV index) ---

    def _is_summary_entry(self, material_name: str) -> bool:
        """Check if material name is a summary entry that should be filtered out"""
        return material_name.lower() in ['total cargo collected', 'total', 'cargo collected', 'total refined']

    def _normalize_material_key(self, material_name: str) -> str:
        """Collapse known name variants (e.g. "Low Temp. Diamonds") to their canonical
        form so CSV rebuild doesn't split the same material into two entries."""
        if material_name.lower() in ('low temp. diamonds', 'low temp diamonds'):
            return 'Low Temperature Diamonds'
        return material_name


    def _rebuild_csv_from_files_tab(self, csv_path: str, silent: bool = False) -> None:
        """Rebuild the CSV index from existing text files for Reports tab - PARSES TPH FROM TEXT"""
        print("[REBUILD] === STARTING CSV REBUILD (tab version) ===")
        try:
            import csv
            import re
            if not silent:
                from app_utils import centered_askyesno
            
            # First, try to read existing Material Analysis data from current CSV (excluding comments)
            existing_analysis_data = {}
            if os.path.exists(csv_path):
                print(f"[REBUILD] CSV exists, reading timestamps and TPH data...")
                try:
                    with open(csv_path, 'r', encoding='utf-8') as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            # Use timestamp as key to preserve Material Analysis data (but not comments)
                            timestamp = row.get('timestamp_utc', '')
                            if timestamp:
                                print(f"[REBUILD CSV READ] Timestamp from CSV: '{timestamp}'")
                                tph_data = row.get('material_tph_breakdown', '')
                                print(f"[REBUILD CSV READ] TPH data: '{tph_data}'")
                                existing_analysis_data[timestamp] = {
                                    'asteroids_prospected': row.get('asteroids_prospected', ''),
                                    'materials_tracked': row.get('materials_tracked', ''),
                                    'hit_rate_percent': row.get('hit_rate_percent', ''),
                                    'avg_quality_percent': row.get('avg_quality_percent', ''),
                                    'total_average_yield': row.get('total_average_yield', ''),
                                    'best_material': row.get('best_material', ''),
                                    'materials_breakdown': row.get('materials_breakdown', ''),  # Preserve tonnage
                                    'material_tph_breakdown': row.get('material_tph_breakdown', ''),  # Preserve TPH
                                    'prospectors_used': row.get('prospectors_used', ''),
                                    'engineering_materials': row.get('engineering_materials', ''),  # Preserve engineering materials
                                    'comment': row.get('comment', '')  # Preserve comments
                                }
                except Exception as e:
                    log.warning(f"Warning: Could not read existing analysis data: {e}")
            else:
                print(f"[REBUILD] CSV does not exist at: {csv_path}")
            
            # Parse all text files
            sessions = []
            print(f"[REBUILD] Parsing text files from: {self.reports_dir}")
            
            for fn in os.listdir(self.reports_dir):
                if not (fn.lower().endswith(".txt") and fn.startswith("Session")):
                    continue
                    
                try:
                    file_path = os.path.join(self.reports_dir, fn)
                    
                    # Extract timestamp from filename: Session_YYYY-MM-DD_HH-MM-SS_...
                    timestamp_match = re.search(r'Session_(\d{4}-\d{2}-\d{2})_(\d{2}-\d{2}-\d{2})', fn)
                    if not timestamp_match:
                        continue
                        
                    date_part = timestamp_match.group(1)
                    time_part_raw = timestamp_match.group(2)
                    time_part = time_part_raw.replace('-', ':')  # Convert HH-MM-SS to HH:MM:SS
                    timestamp_local = f"{date_part}T{time_part}"
                    
                    # Read file content
                    with open(file_path, 'r', encoding='utf-8') as f:
                        content = f.read().strip()
                    
                    # Parse header line: "Session: System — Body — Duration — Total XYt"
                    first_line = content.split('\n')[0]
                    if not first_line.startswith("Session:"):
                        continue
                    
                    parts = first_line.split("—")
                    if len(parts) < 4:
                        continue
                    
                    system = parts[0].replace("Session:", "").strip()
                    body = parts[1].strip()
                    duration = parts[2].strip()
                    total_part = parts[3].strip()
                    
                    # Extract total tons from "Total XXt"
                    total_match = re.search(r'Total (\d+(?:\.\d+)?)t', total_part)
                    total_tons = float(total_match.group(1)) if total_match else 0.0
                    
                    # Calculate TPH from duration and total
                    duration_seconds = 0
                    try:
                        # Parse duration HH:MM:SS
                        time_parts = duration.split(':')
                        if len(time_parts) == 3:
                            duration_seconds = int(time_parts[0]) * 3600 + int(time_parts[1]) * 60 + int(time_parts[2])
                    except:
                        duration_seconds = 0
                    
                    # For manual entries with zero duration, set TPH to 0 instead of calculating
                    if duration_seconds == 0:
                        overall_tph = 0.0
                    else:
                        duration_hours = duration_seconds / 3600.0
                        overall_tph = total_tons / duration_hours
                    
                    # Parse additional data from session content
                    asteroids_prospected = ''
                    materials_tracked = ''
                    hit_rate_percent = ''
                    avg_quality_percent = ''
                    best_material = ''
                    materials_breakdown = ''
                    prospectors_used = ''
                    
                    # Extract asteroids prospected
                    asteroids_match = re.search(r'Asteroids Prospected:\s*(\d+)', content)
                    if asteroids_match:
                        asteroids_prospected = asteroids_match.group(1)
                    
                    # Extract Minerals tracked  
                    materials_match = re.search(r'Minerals Tracked:\s*(\d+)', content)
                    if materials_match:
                        materials_tracked = materials_match.group(1)
                    
                    # Extract hit rate
                    hit_rate_match = re.search(r'Hit Rate:\s*([\d.]+)%', content)
                    if hit_rate_match:
                        hit_rate_percent = hit_rate_match.group(1)
                    
                    # Extract overall quality
                    quality_match = re.search(r'Overall Quality:\s*([\d.]+)%', content)
                    if quality_match:
                        avg_quality_percent = quality_match.group(1)
                    
                    # Extract best performer
                    best_match = re.search(r'Best Performer:\s*([^\(]+)', content)
                    if best_match:
                        best_material = best_match.group(1).strip()
                    
                    # Extract prospector limpets used
                    prospector_match = re.search(r'Prospector Limpets Used:\s*(\d+)', content)
                    if prospector_match:
                        prospectors_used = prospector_match.group(1)
                    
                    # Extract materials breakdown AND TPH - merge from multiple sources for complete data
                    materials_dict = {}
                    material_tph_breakdown = ""  # Will be parsed from CARGO section
                    
                    if not materials_breakdown:
                        # First, get data from CARGO MATERIAL BREAKDOWN (WITH TPH if available)
                        cargo_section = re.search(r'=== CARGO MATERIAL BREAKDOWN ===(.*?)(?:===|\Z)', content, re.DOTALL)
                        if cargo_section:
                            cargo_text = cargo_section.group(1)
                            # Try to parse WITH TPH: "Platinum: 1.0t (80.3 t/hr)"
                            material_lines_with_tph = re.findall(r'^([A-Za-z.\s]+):\s*([\d.]+)t\s*\(([\d.]+)\s*t/hr\)', cargo_text, re.MULTILINE)
                            if material_lines_with_tph:
                                # Successfully parsed TPH from text file
                                tph_pairs = []
                                for mat, tons, tph in material_lines_with_tph:
                                    mat_clean = self._normalize_material_key(mat.strip())
                                    if not self._is_summary_entry(mat_clean):
                                        is_new = mat_clean not in materials_dict
                                        materials_dict[mat_clean] = materials_dict.get(mat_clean, 0.0) + float(tons)
                                        if is_new:
                                            tph_pairs.append(f"{mat_clean}: {tph}")
                                if tph_pairs:
                                    material_tph_breakdown = ", ".join(tph_pairs)
                                    print(f"[REBUILD TAB] ✓ Parsed TPH from text: {material_tph_breakdown}")
                            else:
                                # No TPH in text, parse basic format
                                material_lines = re.findall(r'^([A-Za-z.\s]+):\s*([\d.]+)t\s*$', cargo_text, re.MULTILINE)
                                for mat, tons in material_lines:
                                    mat_clean = self._normalize_material_key(mat.strip())
                                    if not self._is_summary_entry(mat_clean):
                                        materials_dict[mat_clean] = materials_dict.get(mat_clean, 0.0) + float(tons)

                        # Then, merge with REFINED CARGO TRACKING (manually added materials during session)
                        refined_cargo_section = re.search(r'=== REFINED CARGO TRACKING ===(.*?)(?:===|\Z)', content, re.DOTALL)
                        if refined_cargo_section:
                            refined_cargo_text = refined_cargo_section.group(1)
                            refined_material_lines = re.findall(r'^([A-Za-z.\s]+):\s*([\d.]+)t\s*$', refined_cargo_text, re.MULTILINE)
                            for mat, tons in refined_material_lines:
                                mat_clean = self._normalize_material_key(mat.strip())
                                if not self._is_summary_entry(mat_clean):
                                    if mat_clean in materials_dict:
                                        # Add to existing quantity
                                        materials_dict[mat_clean] += float(tons)
                                    else:
                                        # New material from refinery
                                        materials_dict[mat_clean] = float(tons)

                        # Fallback to REFINED MINERALS section if no cargo data found
                        if not materials_dict:
                            refined_section = re.search(r'=== REFINED MINERALS ===(.*?)(?:===|\Z)', content, re.DOTALL)
                            if refined_section:
                                refined_text = refined_section.group(1)
                                material_lines = re.findall(r'- ([A-Za-z.\s]+) ([\d.]+)t', refined_text)
                                for mat, tons in material_lines:
                                    mat_clean = self._normalize_material_key(mat.strip())
                                    if not self._is_summary_entry(mat_clean):
                                        materials_dict[mat_clean] = materials_dict.get(mat_clean, 0.0) + float(tons)

                        # Convert dictionary to string format
                        if materials_dict:
                            materials_breakdown = ', '.join([f"{mat}: {tons:.1f}t" for mat, tons in materials_dict.items()])

                    # If materials_tracked is empty but we have materials_breakdown, count the materials
                    if not materials_tracked and materials_breakdown:
                        # Count comma-separated materials in breakdown
                        material_count = len([m.strip() for m in materials_breakdown.split(',') if m.strip()])
                        materials_tracked = str(material_count) if material_count > 0 else ''
                    
                    # Extract session comment from text file content
                    session_comment = ""
                    comment_match = re.search(r'=== SESSION COMMENT ===\s*\n(.+?)(?:\n===|$)', content, re.DOTALL)
                    if comment_match:
                        session_comment = comment_match.group(1).strip()
                    
                    # Extract engineering materials from text file
                    engineering_materials_str = ""
                    eng_section = re.search(r'=== ENGINEERING MATERIALS COLLECTED ===(.*?)(?:===|\Z)', content, re.DOTALL)
                    if eng_section:
                        eng_text = eng_section.group(1)
                        # Parse materials like "Iron: 45" and convert to "Iron:45" format
                        material_lines = re.findall(r'^\s+([A-Za-z]+):\s*(\d+)\s*$', eng_text, re.MULTILINE)
                        if material_lines:
                            engineering_materials_str = ",".join([f"{mat}:{qty}" for mat, qty in material_lines])
                    
                    # Get preserved data for this timestamp (prioritize CSV data for analysis fields)
                    existing_data = existing_analysis_data.get(timestamp_local, {})

                    # Compute total finds/hits from the TXT (support both 'Total Material Hits' and legacy 'Total Material Finds')
                    try:
                        tf_match = re.search(r'Total Material Hits:\s*(\d+)', content)
                        if not tf_match:
                            tf_match = re.search(r'Total Material Finds:\s*(\d+)', content)
                        if tf_match:
                            total_finds_val = int(tf_match.group(1))
                        else:
                            per_hits = re.findall(r'•\s*(?:Hits|Finds):\s*(\d+)', content)
                            total_finds_val = sum(int(x) for x in per_hits) if per_hits else 0
                    except Exception:
                        total_finds_val = 0

                    sessions.append({
                        'timestamp_utc': timestamp_local,
                        'system': system,
                        'body': body,
                        'elapsed': duration,
                        'total_tons': total_tons,
                        'overall_tph': overall_tph,
                        # Prioritize existing CSV data for analysis fields, fall back to parsed text
                        'asteroids_prospected': existing_data.get('asteroids_prospected', '') or asteroids_prospected,
                        'materials_tracked': existing_data.get('materials_tracked', '') or materials_tracked,
                        'hit_rate_percent': existing_data.get('hit_rate_percent', '') or hit_rate_percent,
                        'avg_quality_percent': existing_data.get('avg_quality_percent', '') or avg_quality_percent,
                        'total_average_yield': existing_data.get('total_average_yield', ''),
                        'best_material': existing_data.get('best_material', '') or best_material,
                        'total_finds': existing_data.get('total_finds', '') or total_finds_val,
                        'materials_breakdown': existing_data.get('materials_breakdown', '') or materials_breakdown,
                        'material_tph_breakdown': existing_data.get('material_tph_breakdown', '') or material_tph_breakdown,  # Add TPH data
                        'prospectors_used': existing_data.get('prospectors_used', '') or prospectors_used,
                        'engineering_materials': engineering_materials_str,  # Add engineering materials
                        'comment': session_comment  # Extract comment from text file content
                    })
                    
                except Exception as e:
                    log.error(f"Error parsing {fn}: {e}")
                    continue
            
            if not sessions:
                # If no session files exist, create empty CSV with headers
                with open(csv_path, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.DictWriter(f, fieldnames=['timestamp_utc', 'system', 'body', 'elapsed', 'total_tons', 'overall_tph', 'asteroids_prospected', 'materials_tracked', 'hit_rate_percent', 'avg_quality_percent', 'total_average_yield', 'best_material', 'materials_breakdown', 'material_tph_breakdown', 'prospectors_used', 'engineering_materials', 'comment'])
                    writer.writeheader()
                if not silent:
                    self._set_status("Created new CSV file - ready for first session")
                return
            
            # Sort by timestamp
            sessions.sort(key=lambda x: x['timestamp_utc'])
            
            # Write new CSV
            with open(csv_path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=['timestamp_utc', 'system', 'body', 'elapsed', 'total_tons', 'overall_tph', 'asteroids_prospected', 'materials_tracked', 'hit_rate_percent', 'avg_quality_percent', 'total_average_yield', 'best_material', 'materials_breakdown', 'material_tph_breakdown', 'prospectors_used', 'engineering_materials', 'comment'])
                writer.writeheader()
                for _r in sessions:
                    if 'total_finds' in _r:
                        _r.pop('total_finds', None)
                writer.writerows(sessions)
            
            # Refresh the Reports tab instead of opening new window
            self._refresh_reports_tab()
            
            # Refresh the Statistics tab to show updated Top 3 Systems
            self._refresh_session_statistics()
            
            if not silent:
                self._set_status(f"CSV rebuilt with {len(sessions)} sessions.")
            
        except Exception as e:
            if not silent:
                messagebox.showerror("Rebuild Failed", f"Failed to rebuild CSV: {e}")
                self._set_status(f"CSV rebuild failed: {e}")

    def _auto_rebuild_csv_on_startup(self) -> None:
        """Automatically rebuild CSV on startup (silent operation)"""
        try:
            # Clear any cached data first
            self._clear_reports_cache()
            
            csv_path = self._get_csv_path()
            
            # Only rebuild if there are actual report files but CSV is missing or inconsistent
            if os.path.exists(self.reports_dir):
                report_files = [f for f in os.listdir(self.reports_dir) 
                              if f.lower().endswith('.txt') and f.startswith('Session')]
                
                # Check if rebuild is needed
                csv_info = self._validate_csv_consistency()
                rebuild_needed = False
                if not csv_info['csv_exists']:
                    rebuild_needed = True
                elif csv_info['session_count'] != csv_info['text_files_count']:
                    rebuild_needed = True
                
                if report_files and rebuild_needed:
                    # Silent rebuild - no status messages or dialogs
                    self._rebuild_csv_from_files_tab(csv_path, silent=True)
                
                # Always refresh reports tab AND statistics on startup (regardless of rebuild)
                if hasattr(self, 'reports_tree_tab') and self.reports_tree_tab:
                    self._refresh_reports_tab()
                    self._refresh_statistics_display()  # Reload stats to show rebuilt TPH data
                
                # Set ready status
                self._set_status("EliteMining ready")
        except Exception as e:
            # Log error but don't show to user on startup
            log.error(f"[STARTUP ERROR] Auto rebuild failed: {e}")

    def _export_csv(self, csv_path: str) -> None:
        """Copy the CSV file to a user-selected location"""
        try:
            # Prevent re-entrant exports which may cause duplicate files if called twice
            if getattr(self, '_export_in_progress', False):
                print("Export already in progress - aborting duplicate call")
                self._set_status("Export already in progress")
                return
            self._export_in_progress = True
            # Check if CSV file exists
            if not os.path.exists(csv_path):
                self._set_status("Export failed: CSV file not found. Try rebuilding the CSV first.")
                return
                
            from tkinter import filedialog, messagebox
            dest_path = filedialog.asksaveasfilename(
                title="Export Session Data",
                defaultextension=".csv",
                filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
                initialfile="mining_sessions.csv"
            )
            
            if dest_path:
                import shutil
                print(f"Exporting CSV from {csv_path} to {dest_path}")
                shutil.copy2(csv_path, dest_path)
                self._set_status(f"Session data exported to {dest_path}")
                from ui.dialogs import center_window
                import tkinter as tk
                main_parent = self.winfo_toplevel()
                dialog = tk.Toplevel(main_parent)
                dialog.title("Export Complete")
                dialog.resizable(False, False)
                label = tk.Label(dialog, text=f"Session data successfully exported to:\n{dest_path}", padx=20, pady=20)
                label.pack()
                btn = tk.Button(dialog, text="OK", command=dialog.destroy)
                btn.pack(pady=10)
                center_window(dialog, main_parent)
                # dialog.transient(main_parent)  # Disabled - causes focus issues
                
                # Force dialog to stay on top and have focus
                dialog.attributes('-topmost', True)
                dialog.lift()
                dialog.focus_force()
                
                try:
                    dialog.grab_set()
                except:
                    pass
                
                # Keep dialog on top while open
                def keep_on_top():
                    try:
                        if dialog.winfo_exists():
                            dialog.lift()
                            dialog.after(100, keep_on_top)
                    except:
                        pass
                dialog.after(100, keep_on_top)
                
                dialog.wait_window()
            else:
                self._set_status("Export cancelled by user.")
                
        except Exception as e:
            error_msg = f"Export failed: {e}"
            self._set_status(error_msg)
            from tkinter import messagebox
            from ui.dialogs import center_window
            import tkinter as tk
            main_parent = self.winfo_toplevel()
            dialog = tk.Toplevel(main_parent)
            dialog.title("Export Failed")
            dialog.resizable(False, False)
            label = tk.Label(dialog, text=error_msg, padx=20, pady=20, fg="red")
            label.pack()
            btn = tk.Button(dialog, text="OK", command=dialog.destroy)
            btn.pack(pady=10)
            center_window(dialog, main_parent)
            # dialog.transient(main_parent)  # Disabled - causes focus issues
            
            # Force dialog to stay on top and have focus
            dialog.attributes('-topmost', True)
            dialog.lift()
            dialog.focus_force()
            
            try:
                dialog.grab_set()
            except:
                pass
            
            # Keep dialog on top while open
            def keep_on_top():
                try:
                    if dialog.winfo_exists():
                        dialog.lift()
                        dialog.after(100, keep_on_top)
                except:
                    pass
            dialog.after(100, keep_on_top)
            
            dialog.wait_window()
        finally:
            # Clear export-in-progress flag
            try:
                self._export_in_progress = False
            except Exception:
                pass

    def _finish_discord_share(self, success, message):
        self._discord_share_in_progress = False
        if not self.winfo_exists() or getattr(self.winfo_toplevel(), '_network_closing', False):
            return
        from app_utils import centered_message
        if success:
            centered_message(self.winfo_toplevel(), "Discord Share", message)
            self._set_status("Report shared to Discord successfully!")
        else:
            centered_message(self.winfo_toplevel(), "Discord Error", message)
            self._set_status(f"Discord share failed: {message}")

    def _share_selected_to_discord(self):
        """Share the currently selected session to Discord (for context menu)"""
        try:
            # Check if a session is selected
            selected = self.reports_tree_tab.selection()
            if not selected:
                from tkinter import messagebox
                messagebox.showwarning("No Selection", "Please select a mining session to share to Discord.")
                return
            
            # Use the existing _share_to_discord method which handles the rest
            self._share_to_discord()
                
        except Exception as e:
            error_msg = f"Failed to share to Discord: {e}"
            self._set_status(error_msg)
            from tkinter import messagebox
            messagebox.showerror("Error", error_msg)

    def _open_path(self, path: str) -> None:
        try:
            if os.name == 'nt':  # Windows
                os.startfile(path)
            elif sys.platform == 'darwin':  # macOS
                subprocess.Popen(['open', path])
            else:  # Linux and other Unix-like systems
                subprocess.Popen(['xdg-open', path])
        except Exception as e:
            log.exception("Open path failed for %s: %s", path, e)
            messagebox.showerror("Error", f"Could not open path: {e}")

    # --- UI helpers ---
    def _set_status(self, msg: str) -> None:
        """Log the message and show it next to the Reports buttons; no global status bar exists."""
        try:
            self.status_cb(msg)
        except Exception:
            pass
        try:
            label = getattr(self, '_reports_notice_label', None)
            if label is not None and label.winfo_exists():
                label.config(text=msg)
                self._reports_notice_token = token = object()
                label.after(8000, lambda: label.winfo_exists() and getattr(self, '_reports_notice_token', None) is token
                            and label.config(text=""))
        except Exception:
            pass

    def _change_journal_dir(self) -> None:
        sel = filedialog.askdirectory(title="Select Elite Dangerous Journal folder",
                                      initialdir=self.journal_dir or os.path.expanduser("~"))
        if sel and os.path.isdir(sel):
            self.journal_dir = sel
            self.journal_lbl.config(text=sel)
            self._journal_attached = False
            
            # Save to config.json so it persists across restarts
            from config import update_config_value
            update_config_value("journal_dir", sel)
            
            self._set_status("Journal folder updated and saved.")


    # --- Report saving on Stop & Compute ---
    def _save_session_report(self, header: str, lines: List[str], overall_tph: float, cargo_session_data: dict = None, comment: str = "") -> str:
        """Save session report with auto-generated timestamp"""
        ts = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        return self._save_session_report_with_timestamp(header, lines, overall_tph, cargo_session_data, comment, ts)
    
    def _save_session_report_with_timestamp(self, header: str, lines: List[str], overall_tph: float, cargo_session_data: dict = None, comment: str = "", timestamp: str = None, active_minutes: float = None) -> str:
        """Save session report with specified timestamp"""
        if timestamp is None:
            timestamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        
        sysname = self.session_mining_system or self.session_system.get().strip() or self._get_current_system() or "Unknown"
        body = self.session_mining_body or self.session_body.get().strip() or self.last_body or "Unknown"
        fname = f"Session_{timestamp}_{sysname.replace(' ', '_')}_{body.replace(' ', '_')}.txt"
        os.makedirs(self.reports_dir, exist_ok=True)
        fpath = os.path.join(self.reports_dir, fname)

        parts = [header]
        
        # Add ship name if available
        if hasattr(self, 'session_ship_name') and self.session_ship_name:
            parts.append(f"Ship: {self.session_ship_name}")

        if self.main_app and hasattr(self.main_app, 'cargo_monitor'):
            ring_type = self.main_app.cargo_monitor.user_db.get_ring_type(sysname, body)
            if ring_type:
                parts.append(f"Ring Type: {ring_type}")
        
        # Add refined materials section
        if lines:
            parts.append("\n=== REFINED MINERALS ===")
            parts += [f" - {line}" for line in lines]
        else:
            parts.append("\n=== REFINED MINERALS ===")
            parts.append(" - No refined minerals.")
        
        # Add Mineral Analysis section if we have prospecting data
        material_summary = self.session_analytics.get_live_summary()
        session_info = self.session_analytics.get_session_info()
        
        if material_summary and session_info['asteroids_prospected'] > 0:
            parts.append("\n=== MINERAL ANALYSIS ===")
            
            # Prospecting summary
            asteroids_count = session_info['asteroids_prospected']
            materials_tracked = len(material_summary)
            total_finds = session_info['total_finds']
            core_asteroids = session_info.get('core_asteroids', 0)
            
            parts.append(f"Asteroids Prospected: {asteroids_count}")
            if core_asteroids > 0:
                parts.append(f"Core Asteroids Found: {core_asteroids}")
            parts.append(f"Minerals Tracked: {materials_tracked}")
            parts.append(f"Total Material Hits: {total_finds}")
            
            if asteroids_count > 0:
                # Hit rate = percentage of asteroids that contained tracked materials
                asteroids_with_materials = session_info.get('asteroids_with_materials', 0)
                hit_rate = (asteroids_with_materials / asteroids_count) * 100.0
                parts.append(f"Hit Rate: {hit_rate:.1f}% (asteroids with valuable minerals)")
            
            # Session efficiency
            if active_minutes is None:
                active_minutes = self._active_seconds() / 60.0
            # Under a minute of tracked time gives absurd rates (e.g. 380/min), so leave the line out
            if active_minutes >= 1:
                parts.append(f"Prospecting Speed: {asteroids_count / active_minutes:.1f} asteroids/minute")
            
            # Mineral performance details
            parts.append("\n--- Mineral Performance ---")
            
            # Sort materials by average percentage (best first)
            sorted_materials = sorted(material_summary.items(),
                                    key=lambda x: x[1]['avg_percentage'] or 0.0, reverse=True)
            
            for material_name, stats in sorted_materials:
                avg_pct = stats['avg_percentage'] or 0.0
                best_pct = stats['best_percentage'] or 0.0
                count = stats['find_count']
                core_hits = stats.get('core_hits', 0)

                parts.append(f"{material_name}:")
                parts.append(f"  • Average: {avg_pct:.1f}%")
                parts.append(f"  • Best: {best_pct:.1f}%")
                parts.append(f"  • Hits: {count}")
                if core_hits:
                    parts.append(f"  • Core Hits: {core_hits}")

                # Add tons and tons-per-hit (if cargo session data available)
                mat_tons = 0.0
                if cargo_session_data and cargo_session_data.get('materials_mined'):
                    try:
                        mat_tons = float(cargo_session_data['materials_mined'].get(material_name, 0.0))
                    except Exception:
                        mat_tons = 0.0

                if mat_tons and mat_tons > 0:
                    parts.append(f"  • Tons: {mat_tons:.1f}t")
                    if count > 0:
                        tons_per_hit = mat_tons / count
                        parts.append(f"  • Tons/Hit: {tons_per_hit:.2f}t/hit")
                elif mat_tons == 0.0:
                    # Still emit a line to make report consistent
                    parts.append(f"  • Tons: 0.0t")
            
            # Overall quality assessment - use same yield calculation as CSV
            try:
                # Try to use prospector reports yield calculation first
                raw_yields = self._calculate_yield_from_prospector_reports()
                if raw_yields:
                    # Use prospector reports calculation
                    overall_avg = sum(raw_yields.values()) / len(raw_yields)
                    yield_source = "prospector reports"
                else:
                    # Fallback to Material Analysis
                    all_percentages = []
                    for stats in material_summary.values():
                        if stats['find_count'] > 0 and stats['avg_percentage'] is not None:
                            all_percentages.extend([stats['avg_percentage']] * stats['find_count'])

                    if all_percentages:
                        overall_avg = sum(all_percentages) / len(all_percentages)
                        yield_source = "material analysis"
                    else:
                        overall_avg = 0.0
                        yield_source = "no data"
            except:
                # Final fallback to Material Analysis
                all_percentages = []
                for stats in material_summary.values():
                    if stats['find_count'] > 0:
                        all_percentages.extend([stats['avg_percentage']] * stats['find_count'])
                
                if all_percentages:
                    overall_avg = sum(all_percentages) / len(all_percentages)
                    yield_source = "material analysis"
                else:
                    overall_avg = 0.0
                    yield_source = "no data"

            if overall_avg > 0:
                parts.append(f"\nOverall Quality: {overall_avg:.1f}% average yield")
                
                # Best performer
                best_material = sorted_materials[0]
                best_avg = best_material[1]['avg_percentage'] or 0.0
                parts.append(f"Best Performer: {best_material[0]} ({best_avg:.1f}% avg, {best_material[1]['find_count']}x finds)")
        
        # Add material breakdown from cargo tracking if available
        if cargo_session_data and cargo_session_data.get('materials_mined'):
            parts.append("\n=== CARGO MATERIAL BREAKDOWN ===")
            materials_mined = cargo_session_data['materials_mined']
            prospectors_used = cargo_session_data.get('prospectors_used', 0)
            
            parts.append(f"Prospector Limpets Used: {prospectors_used}")
            parts.append(f"Materials Collected: {len(materials_mined)} types")
            parts.append("")
            
            # Calculate session duration for TPH
            session_duration_hours = cargo_session_data.get('session_duration', 0) / 3600.0
            
            # Sort materials by quantity (highest first)
            sorted_materials = sorted(materials_mined.items(), key=lambda x: x[1], reverse=True)
            
            for material_name, quantity in sorted_materials:
                if session_duration_hours > 0:
                    mat_tph = quantity / session_duration_hours
                    parts.append(f"{material_name}: {quantity:.1f}t ({mat_tph:.1f} t/hr)")
                else:
                    parts.append(f"{material_name}: {quantity:.1f}t")
            
            # Note: Total cargo collected is calculated from individual materials above
            # Don't add a separate "Total Cargo Collected" line as it's redundant
        
        # Add engineering materials section if available (Option 2: Grouped by grade)
        if cargo_session_data and cargo_session_data.get('engineering_materials'):
            eng_materials = cargo_session_data['engineering_materials']
            
            if eng_materials:
                parts.append("\n=== ENGINEERING MATERIALS COLLECTED ===")
                parts.append("")
                
                # Get material grades from cargo monitor
                material_grades = {}
                if self.main_app and hasattr(self.main_app, 'cargo_monitor'):
                    material_grades = self.main_app.cargo_monitor.MATERIAL_GRADES
                
                # Group materials by grade
                materials_by_grade = {}
                for material_name, quantity in eng_materials.items():
                    grade = material_grades.get(material_name, 0)
                    if grade not in materials_by_grade:
                        materials_by_grade[grade] = []
                    materials_by_grade[grade].append((material_name, quantity))
                
                # Grade descriptions
                grade_names = {
                    1: "Grade 1 (Very Common)",
                    2: "Grade 2 (Common)",
                    3: "Grade 3 (Standard)",
                    4: "Grade 4 (Rare)"
                }
                
                # Output grouped by grade
                total_pieces = 0
                for grade in sorted(materials_by_grade.keys()):
                    parts.append(grade_names.get(grade, f"Grade {grade}") + ":")
                    
                    # Sort materials alphabetically within each grade
                    for material_name, quantity in sorted(materials_by_grade[grade]):
                        parts.append(f"  {material_name}: {quantity}")
                        total_pieces += quantity
                    parts.append("")  # Empty line between grades
                
                parts.append(f"Total Engineering Materials: {total_pieces} pieces")
        
        # Add comment if provided
        if comment.strip():
            parts.append(f"\n=== SESSION COMMENT ===")
            parts.append(comment.strip())
        
        _atomic_write_text(fpath, "\n".join(parts) + "\n")
        return fpath

    def _update_csv_with_session(self, system: str, body: str, elapsed: str, total_tons: float, overall_tph: float, cargo_session_data: dict = None, comment: str = "", session_timestamp: str = None) -> None:
        """Add new session data to the CSV index"""
        try:
            import csv
            csv_path = os.path.join(self.reports_dir, "sessions_index.csv")
            
            # Use provided timestamp or generate new one (normalize format for consistency)
            if session_timestamp:
                # Convert filename format (2025-01-15_14-30-00) to CSV format (2025-01-15T14:30:00)
                # Replace first underscore with T, then replace hyphens in time part with colons
                parts = session_timestamp.split('_')
                if len(parts) == 2:
                    date_part = parts[0]
                    time_part = parts[1].replace('-', ':')
                    timestamp_local = f"{date_part}T{time_part}"
                else:
                    timestamp_local = dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            else:
                # Fallback for backward compatibility
                timestamp_local = dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            
            # Get Material Analysis data
            material_summary = self.session_analytics.get_live_summary()
            session_info = self.session_analytics.get_session_info()
            
            asteroids_prospected = session_info.get('asteroids_prospected', 0)
            
            # Count materials from either Material Analysis or prospector reports
            if material_summary:
                materials_tracked = len(material_summary)
            elif hasattr(self, 'session_yield_data') and self.session_yield_data:
                materials_tracked = len(self.session_yield_data)
            else:
                materials_tracked = 0
            
            # Calculate hit rate and quality metrics
            hit_rate = 0.0
            avg_quality = 0.0
            best_material = ""
            yield_display_string = "0.0"  # Initialize to prevent undefined variable error
            total_avg_yield = 0.0  # Initialize total average yield
            
            raw_yields = {}
            if material_summary and asteroids_prospected > 0:
                # Hit rate: percentage of asteroids with valuable minerals
                session_info = self.session_analytics.get_session_info()
                asteroids_with_materials = session_info.get('asteroids_with_materials', 0)
                hit_rate = (asteroids_with_materials / asteroids_prospected) * 100.0
                
                # NEW: Calculate yield from prospector reports data using selected materials only
                raw_yields = {}
                yield_display_string = "0.0"  # Always initialize to valid default
                total_avg_yield = 0.0
                try:
                    raw_yields = self._calculate_yield_from_prospector_reports()
                    if raw_yields:
                        # Create display string for yield column
                        yield_display_string = self._format_yield_display(raw_yields)
                        # Use weighted average for numerical sorting
                        avg_quality = sum(raw_yields.values()) / len(raw_yields)
                    else:
                        avg_quality = 0.0
                        yield_display_string = "0.0"
                    
                    # Calculate total average yield across all asteroids
                    total_avg_yield = self._calculate_total_average_yield()
                except Exception as e:
                    # Fallback to old method if new calculation fails
                    raw_yields = {}  # Initialize raw_yields to prevent UnboundLocalError
                    all_percentages = []
                    for stats in material_summary.values():
                        if stats['find_count'] > 0 and stats['avg_percentage'] is not None:
                            all_percentages.extend([stats['avg_percentage']] * stats['find_count'])
                    if all_percentages:
                        avg_quality = sum(all_percentages) / len(all_percentages)
                        yield_display_string = f"{avg_quality:.1f}"
                    else:
                        avg_quality = 0.0
                        yield_display_string = "0.0"

                # Best material
                best_performer = max(material_summary.items(), key=lambda x: x[1]['avg_percentage'] or 0.0)
                best_performer_avg = best_performer[1]['avg_percentage'] or 0.0
                best_material = f"{best_performer[0]} ({best_performer_avg:.1f}%)"
            
            # Add cargo tracking data if available
            materials_breakdown = ""
            material_tph_breakdown = ""  # New field for per-material TPH
            prospectors_used = 0
            engineering_materials_str = ""  # New field for engineering materials
            if cargo_session_data:
                materials_mined = cargo_session_data.get('materials_mined', {})
                prospectors_used = cargo_session_data.get('prospectors_used', 0)
                
                # Format materials_breakdown from materials_mined (with yields if available)
                if materials_mined:
                    breakdown_pairs = []
                    for mat_name, mat_tons in sorted(materials_mined.items(), key=lambda x: x[1], reverse=True):
                        # Add yield % if available from raw_yields
                        if raw_yields and mat_name in raw_yields:
                            breakdown_pairs.append(f"{mat_name}: {mat_tons:.1f}t ({raw_yields[mat_name]:.1f}%)")
                        else:
                            breakdown_pairs.append(f"{mat_name}: {mat_tons:.1f}t")
                    materials_breakdown = "; ".join(breakdown_pairs)
                
                # Calculate per-material TPH
                session_duration_seconds = cargo_session_data.get('session_duration', 0)
                print(f"[DEBUG CSV] session_duration from cargo: {session_duration_seconds}")
                print(f"[DEBUG CSV] materials_mined: {materials_mined}")
                session_duration_hours = session_duration_seconds / 3600.0
                if session_duration_hours > 0 and materials_mined:
                    tph_pairs = []
                    for mat_name, mat_tons in sorted(materials_mined.items()):
                        mat_tph = mat_tons / session_duration_hours
                        tph_pairs.append(f"{mat_name}: {mat_tph:.1f}")
                    material_tph_breakdown = ", ".join(tph_pairs)
                    print(f"[DEBUG CSV] material_tph_breakdown: {material_tph_breakdown}")
                else:
                    print(f"[DEBUG CSV] No TPH calculated - duration_hours={session_duration_hours}, has_materials={bool(materials_mined)}")
                
                # Format engineering materials as "Iron:45,Nickel:23,Carbon:89"
                eng_materials = cargo_session_data.get('engineering_materials', {})
                if eng_materials:
                    engineering_materials_str = ",".join([f"{mat}:{qty}" for mat, qty in sorted(eng_materials.items())])
            
            # Get ship name for this session
            ship_name_for_session = ""
            if hasattr(self, 'session_ship_name'):
                ship_name_for_session = self.session_ship_name
            
            # New session data with Material Analysis metrics and cargo data (ship_name is NOT in CSV - only in TXT/HTML reports)
            new_session = {
                'timestamp_utc': timestamp_local,  # Keep field name for compatibility but use local time
                'system': system,
                'body': body,
                'elapsed': elapsed,
                'total_tons': total_tons,
                'overall_tph': overall_tph,
                'asteroids_prospected': asteroids_prospected,
                'materials_tracked': materials_tracked,
                'hit_rate_percent': round(hit_rate, 1),
                'avg_quality_percent': yield_display_string,  # Store formatted string for display
                'total_average_yield': round(total_avg_yield, 1) if total_avg_yield > 0 else 0.0,
                'best_material': best_material,
                'materials_breakdown': materials_breakdown,
                'material_tph_breakdown': material_tph_breakdown,  # Add per-material TPH
                'prospectors_used': prospectors_used,
                'engineering_materials': engineering_materials_str,  # Add engineering materials
                'comment': comment
            }
            
            # Read existing data
            sessions = []
            if os.path.exists(csv_path):
                with open(csv_path, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    sessions = list(reader)
            
            # Ensure old sessions have the engineering_materials and material_tph_breakdown fields (backward compatibility)
            # Also REMOVE ship_name if it exists in old CSV files
            for session in sessions:
                if 'engineering_materials' not in session:
                    session['engineering_materials'] = ''
                if 'material_tph_breakdown' not in session:
                    session['material_tph_breakdown'] = ''
                # Remove ship_name from old data - it's no longer stored in CSV
                if 'ship_name' in session:
                    del session['ship_name']
            
            # Add new session
            sessions.append(new_session)
            
            # Write back to CSV with enhanced fields including cargo data (ship_name is NOT in CSV - only in TXT/HTML reports)
            with open(csv_path, 'w', newline='', encoding='utf-8') as f:
                fieldnames = ['timestamp_utc', 'system', 'body', 'elapsed', 'total_tons', 'overall_tph',
                            'asteroids_prospected', 'materials_tracked', 'hit_rate_percent', 
                            'avg_quality_percent', 'total_average_yield', 'best_material', 'materials_breakdown', 'material_tph_breakdown', 'prospectors_used', 'engineering_materials', 'comment']
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for _r in sessions:
                    if 'total_finds' in _r:
                        _r.pop('total_finds', None)
                writer.writerows(sessions)
                
        except Exception as e:
            log.error(f"Failed to update CSV: {e}")

    def _clear_prospector_reports(self):
        """Clear the prospector reports table for new session"""
        try:
            if hasattr(self, 'tree') and self.tree:
                # Clear all items from prospector reports table
                for item in self.tree.get_children():
                    self.tree.delete(item)
            
            # Also clear the history data so only current session asteroids show up
            # BUT: In multi-session mode, keep history to accumulate across cargo runs
            if not self.multi_session_mode:
                self.history = []
        except Exception as e:
            log.error(f"Failed to clear prospector reports: {e}")
    
    def _on_cargo_event(self, event_type: str, count: int):
        """Handle cargo events for multi-session tracking
        
        Args:
            event_type: 'MarketSell', 'CargoTransfer', or 'EjectCargo'
            count: Number of tons sold/transferred/ejected
        """
        if not self.multi_session_mode:
            return  # Only track in multi-session mode
        
        try:
            if event_type in ["MarketSell", "CargoTransfer"]:
                # Success - sold or transferred to carrier
                self.session_sold_transferred += count
                print(f"[Multi-Session] {event_type}: +{count}t (Total sold/transferred: {self.session_sold_transferred}t)")
            elif event_type == "EjectCargo":
                # Loss - dumped/abandoned
                self.session_ejected += count
                print(f"[Multi-Session] Ejected: +{count}t (Total lost: {self.session_ejected}t)")
            
            # Update display to show new totals
            self._refresh_statistics_display()
        except Exception as e:
            log.error(f"Error tracking cargo event: {e}")

    def _track_session_yield_data(self, materials_txt: str):
        """Extract and store yield data from prospector report during session"""
        import re
        
        if not hasattr(self, 'session_yield_data'):
            self.session_yield_data = {}
        
        # Parse materials text: "Bertrandite 16.2%, Indite 13.7%, Gold 14.6%"
        pattern = r'([A-Za-z][A-Za-z0-9\s]*?)\s+(\d+(?:\.\d+)?)%'
        matches = re.findall(pattern, materials_txt)
        
        for material_name, percentage_str in matches:
            material_name = material_name.strip()
            try:
                percentage = float(percentage_str)
                
                # Only include if material is selected in announcement panel
                if self.announce_map.get(material_name, False):
                    if material_name not in self.session_yield_data:
                        self.session_yield_data[material_name] = []
                    self.session_yield_data[material_name].append(percentage)
                    
            except ValueError:
                continue
    
    def _show_prospector_overlay_or_standard(self, standard_msg: str, panel_summary: str, materials_txt: str, content_txt: str, core_material: str = ""):
        """
        Show overlay based on mode setting.
        
        STANDARD MODE: Shows simple text only when TTS triggers
        ENHANCED MODE: Shows game-style format every prospector fire
        
        Args:
            standard_msg: TTS message (may be empty if nothing triggered)
            panel_summary: Filtered materials (above threshold only)
            materials_txt: ALL materials (unfiltered)
            content_txt: Content and remaining text
            core_material: Core/motherlode material name if detected (empty string if not)
        """
        from config import _load_cfg
        cfg = _load_cfg()
        overlay_mode = cfg.get("overlay_mode", "enhanced")
        show_all = cfg.get("prospector_show_all", False)
        log.debug(f"[OVERLAY] prospector overlay request: mode={overlay_mode}, show_all={show_all}, "
                 f"overlay_enabled={getattr(self.text_overlay, 'overlay_enabled', None)}")

        try:
            self._dispatch_prospector_overlay(overlay_mode, show_all, standard_msg, panel_summary, materials_txt, content_txt, core_material)
        except Exception:
            log.exception("[OVERLAY] prospector overlay failed")

    def _dispatch_prospector_overlay(self, overlay_mode, show_all, standard_msg, panel_summary, materials_txt, content_txt, core_material):
        if overlay_mode == "enhanced":
            # ENHANCED MODE: Always show overlay with game-style format
            # Pass materials and content separately to formatter
            if show_all:
                # Show ALL materials (unfiltered)
                enhanced_msg = self._format_enhanced_overlay_ex(materials_txt, content_txt, core_material)
            else:
                # Show only materials above threshold (filtered) - use panel_summary
                enhanced_msg = self._format_enhanced_overlay(panel_summary, core_material)
            
            self.text_overlay.show_message(enhanced_msg)
        else:
            # STANDARD MODE: Only show when TTS triggered
            if standard_msg:
                self.text_overlay.show_message(standard_msg)
    
    def _format_enhanced_overlay(self, panel_summary: str, core_material: str = "") -> str:
        """
        Format panel_summary text in Elite Dangerous game style.
        Input: "Low — Bertrandite 16.2%, Indite 13.7% — Remaining 100.00%"
        Output format matching game:
        LIMPET (PROSPECTOR)
        
        MINERALS REMAINING: 100%
        METHANOL MONOHYDRATE CRYSTALS 18%
        METHANE CLATHRATE 10.2%
        LIQUID OXYGEN 1.8%
        
        MATERIAL CONTENT: LOW
        CORE DETECTED: ALEXANDRITE  (if core asteroid)
        
        Args:
            panel_summary: Filtered materials summary string
            core_material: Core/motherlode material name if detected
        """
        import re
        
        log.debug(f"[Enhanced Overlay] Input: {panel_summary}")
        
        lines = [t('settings.overlay_limpet_prospector')]
        
        # Parse panel_summary by splitting on " — "
        parts = [p.strip() for p in panel_summary.split(" — ")]
        log.debug(f"[Enhanced Overlay] Parts: {parts}")
        
        content = ""
        materials_text = ""
        remaining = "100%"
        
        # Identify parts
        for part in parts:
            if "Remaining" in part:
                remaining = part.replace("Remaining ", "").strip()
            elif part.lower() in ["low", "medium", "high"]:  # Exact match only, not substring
                content = part
            else:
                materials_text = part
        
        print(f"[Enhanced Overlay] Materials text: {materials_text}")
        print(f"[Enhanced Overlay] Content: {content}")
        print(f"[Enhanced Overlay] Remaining: {remaining}")
        
        # Add remaining first
        if "Depleted" in remaining:
            lines.append(f"{t('settings.overlay_minerals_remaining')} {t('settings.overlay_depleted')}")
        else:
            lines.append(f"{t('settings.overlay_minerals_remaining')} {remaining}")
        
        # Parse materials: "Bertrandite 16.2%, Indite 13.7%"
        # Materials are separated by ", " (comma space)
        # Split by ", " then parse each material entry
        if materials_text and "No materials" not in materials_text:
            # Split by comma to get individual materials
            material_entries = materials_text.split(", ")
            log.debug(f"[Enhanced Overlay] Material entries: {material_entries}")
            
            for entry in material_entries:
                # Each entry is like "Bertrandite 16.2%" or "Methanol Monohydrate Crystals 18%"
                # Split from the right to get the percentage
                match = re.match(r'^(.+?)\s+(\d+(?:\.\d+)?)%$', entry.strip())
                if match:
                    material_name = match.group(1)
                    percentage = match.group(2)
                    # Translate material name to current language
                    localized_name = get_material(material_name)
                    lines.append(f"{localized_name.upper()} {percentage}%")
                    log.debug(f"[Enhanced Overlay] Added: {localized_name.upper()} {percentage}%")
        
        # Add content at the end
        if content:
            lines.append(f"{t('settings.overlay_material_content')} {content.upper()}")
        
        # Add core detected line if motherlode present (matching game format)
        if core_material:
            localized_core = get_material(core_material)
            lines.append(f"{t('settings.overlay_core_detected')} {localized_core.upper()}")
        
        result = "\n".join(lines)
        print(f"[Enhanced Overlay] Output lines count: {len(lines)}")
        print(f"[Enhanced Overlay] Output repr: {repr(result)}")
        return result
    
    def _format_enhanced_overlay_ex(self, materials_txt: str, content_txt: str, core_material: str = "") -> str:
        """
        Format materials and content separately for enhanced overlay (show_all mode).
        
        Args:
            materials_txt: "Water 5.8%, Liquid Oxygen 7.1%, Lithium Hydroxide 4.9%"
            content_txt: "Low — Remaining 100.00%"
            core_material: Core/motherlode material name if detected
        """
        import re
        
        log.debug(f"[Enhanced Overlay EX] Materials: {materials_txt}")
        log.debug(f"[Enhanced Overlay EX] Content: {content_txt}")
        
        lines = [t('settings.overlay_limpet_prospector')]
        
        # Parse content_txt to extract content and remaining
        content = ""
        remaining = "100%"
        
        if content_txt:
            parts = [p.strip() for p in content_txt.split(" — ")]
            for part in parts:
                if "Remaining" in part:
                    remaining = part.replace("Remaining ", "").strip()
                elif part.lower() in ["low", "medium", "high"]:  # Exact match only, not substring
                    content = part
        
        # Add remaining first
        if "Depleted" in remaining:
            lines.append(f"{t('settings.overlay_minerals_remaining')} {t('settings.overlay_depleted')}")
        else:
            lines.append(f"{t('settings.overlay_minerals_remaining')} {remaining}")
        
        # Parse materials
        if materials_txt and "No materials" not in materials_txt:
            material_entries = materials_txt.split(", ")
            
            for entry in material_entries:
                match = re.match(r'^(.+?)\s+(\d+(?:\.\d+)?)%$', entry.strip())
                if match:
                    material_name = match.group(1)
                    percentage = match.group(2)
                    # Translate material name to current language
                    localized_name = get_material(material_name)
                    lines.append(f"{localized_name.upper()} {percentage}%")
        
        # Add content at the end
        if content:
            lines.append(f"{t('settings.overlay_material_content')} {content.upper()}")
        
        # Add core detected line if motherlode present (matching game format)
        if core_material:
            localized_core = get_material(core_material)
            lines.append(f"{t('settings.overlay_core_detected')} {localized_core.upper()}")
        
        result = "\n".join(lines)
        log.debug(f"[Enhanced Overlay EX] Output:\n{result}")
        return result

    def _calculate_yield_from_prospector_reports(self) -> Dict[str, float]:
        """
        Calculate yield percentages from stored session yield data.
        Returns dict of {material_name: average_percentage} for selected materials only.
        """
        if not hasattr(self, 'session_yield_data') or not self.session_yield_data:
            return {}
        
        # Calculate average for each material from session data
        yield_results = {}
        for material_name, percentages in self.session_yield_data.items():
            if percentages:
                yield_results[material_name] = sum(percentages) / len(percentages)
        
        return yield_results
    
    def _calculate_total_average_yield(self) -> float:
        """
        Calculate total average yield % across all prospected asteroids for all mined minerals.
        This gives the overall prospecting efficiency.
        """
        if not hasattr(self, 'session_yield_data') or not self.session_yield_data:
            return 0.0
        
        # Collect all individual yield percentages from all asteroids
        all_yields = []
        for material_name, percentages in self.session_yield_data.items():
            all_yields.extend(percentages)
        
        if not all_yields:
            return 0.0
        
        return sum(all_yields) / len(all_yields)

    def _format_yield_display(self, raw_yields: Dict[str, float]) -> str:
        """Format raw yields for display in reports"""
        if not raw_yields:
            return "0.0"
        
        if len(raw_yields) == 1:
            # Single material - show just the percentage
            return f"{next(iter(raw_yields.values())):.1f}"
        else:
            # Multiple materials - show abbreviated format: "Pt: 15.2%, Os: 12.8%"
            material_abbreviations = {
                'Platinum': 'Pt', 'Osmium': 'Os', 'Painite': 'Pain', 'Rhodium': 'Rh',
                'Palladium': 'Pd', 'Gold': 'Au', 'Silver': 'Ag', 'Bertrandite': 'Bert',
                'Indite': 'Ind', 'Gallium': 'Ga', 'Praseodymium': 'Pr', 'Samarium': 'Sm',
                'Bromellite': 'Brom', 'Low Temperature Diamonds': 'LTD', 'Void Opals': 'VO',
                'Alexandrite': 'Alex', 'Benitoite': 'Beni', 'Monazite': 'Monaz',
                'Musgravite': 'Musg', 'Serendibite': 'Ser', 'Taaffeite': 'Taaf'
            }
            
            formatted_parts = []
            for material, percentage in sorted(raw_yields.items(), key=lambda x: x[1], reverse=True):
                abbrev = material_abbreviations.get(material, material[:4])
                formatted_parts.append(f"{abbrev}: {percentage:.1f}%")
            
            return ", ".join(formatted_parts)

    def _update_existing_csv_row(self, timestamp_local: str, updated_data: dict) -> bool:
        """Update an existing CSV row with new data after manual materials are added"""
        try:
            csv_path = os.path.join(self.reports_dir, "sessions_index.csv")
            
            # If CSV doesn't exist, nothing to update
            if not os.path.exists(csv_path):
                return False
                
            # Read existing CSV data
            sessions = []
            with open(csv_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                sessions = list(reader)
            
            # Find and update the matching row by timestamp
            updated = False
            for session in sessions:
                if session.get('timestamp_utc') == timestamp_local:
                    # Update the session with new data
                    session.update(updated_data)
                    updated = True
                    break
            
            if updated:
                # Write back to CSV with updated data
                with open(csv_path, 'w', newline='', encoding='utf-8') as f:
                    fieldnames = ['timestamp_utc', 'system', 'body', 'elapsed', 'total_tons', 'overall_tph', 
                                'asteroids_prospected', 'materials_tracked', 'hit_rate_percent', 
                                'avg_quality_percent', 'total_average_yield', 'best_material', 'materials_breakdown', 'prospectors_used', 'comment']
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()
                    for _r in sessions:
                        if 'total_finds' in _r:
                            _r.pop('total_finds', None)
                    writer.writerows(sessions)
                
                print(f"Updated CSV row for session {timestamp_local}")
                return True
            else:
                print(f"No matching CSV row found for timestamp {timestamp_local}")
                return False
                
        except Exception as e:
            log.error(f"Failed to update existing CSV row: {e}")
            return False

    def _enhance_materials_with_yields(self, materials_breakdown_raw: str, avg_quality_percent: str) -> str:
        """Enhance materials display by adding yield percentages in parentheses"""
        if not materials_breakdown_raw or materials_breakdown_raw == '—':
            return materials_breakdown_raw
            
        try:
            # Parse individual yields from avg_quality_percent field
            individual_yields = {}
            if avg_quality_percent and isinstance(avg_quality_percent, str) and ':' in avg_quality_percent:
                # Parse format like "Pt: 59.0%, Pain: 29.1%"
                pairs = [pair.strip() for pair in avg_quality_percent.split(',')]
                for pair in pairs:
                    if ':' in pair:
                        parts = pair.split(':')
                        if len(parts) >= 2:
                            # Expand abbreviations back to full names
                            abbreviations = {
                                'Pt': 'Platinum', 'Os': 'Osmium', 'Pain': 'Painite', 'Rh': 'Rhodium',
                                'Pd': 'Palladium', 'Au': 'Gold', 'Ag': 'Silver', 'Bert': 'Bertrandite',
                                'Ind': 'Indite', 'Ga': 'Gallium', 'Pr': 'Praseodymium', 'Sm': 'Samarium',
                                'Brom': 'Bromellite', 'LTD': 'Low Temperature Diamonds', 'VO': 'Void Opals',
                                'Alex': 'Alexandrite', 'Beni': 'Benitoite', 'Monaz': 'Monazite',
                                'Musg': 'Musgravite', 'Ser': 'Serendibite', 'Taaf': 'Taaffeite'
                            }
                            abbrev = parts[0].strip()
                            percentage_str = parts[1].strip().replace('%', '')
                            material_name = abbreviations.get(abbrev, abbrev)
                            individual_yields[material_name] = float(percentage_str)
            
            # Parse materials_breakdown and add yields
            enhanced_materials = []
            # Handle both semicolon and comma separators
            separators = [';', ',']
            pairs = [materials_breakdown_raw]
            for sep in separators:
                if sep in materials_breakdown_raw:
                    pairs = [p.strip() for p in materials_breakdown_raw.split(sep)]
                    break
            
            for pair in pairs:
                if ':' in pair:
                    parts = pair.split(':')
                    if len(parts) >= 2:
                        material_name = parts[0].strip()
                        tonnage_text = parts[1].strip()
                        
                        # Add yield percentage if available
                        if material_name in individual_yields:
                            yield_percent = individual_yields[material_name]
                            enhanced_materials.append(f"{material_name}: {tonnage_text} ({yield_percent:.1f}%)")
                        else:
                            # Keep original format if no yield data
                            enhanced_materials.append(f"{material_name}: {tonnage_text}")
                else:
                    # Keep original format if no colon found
                    enhanced_materials.append(pair)
            
            return '; '.join(enhanced_materials) if enhanced_materials else materials_breakdown_raw
            
        except Exception as e:
            # If parsing fails, return original
            log.warning(f"Warning: Could not enhance materials with yields: {e}")
            return materials_breakdown_raw

    def _enhance_materials_with_yields_and_tph(self, materials_breakdown_raw: str, avg_quality_percent: str, material_tph_breakdown: str) -> str:
        """Enhance materials display by adding yield percentages and TPH in brackets
        
        Uses centralized abbreviations from material_utils for consistency.
        Supports multiple languages based on game settings.
        Note: Exports (CSV, TXT, HTML) keep full names - abbreviations are UI-only.
        """
        if not materials_breakdown_raw or materials_breakdown_raw == '—':
            return materials_breakdown_raw
            
        try:
            # Get language-aware abbreviations from centralized module
            from material_utils import get_display_abbreviations
            display_abbreviations = get_display_abbreviations()
            # Parse individual yields from avg_quality_percent field
            individual_yields = {}
            if avg_quality_percent and isinstance(avg_quality_percent, str) and ':' in avg_quality_percent:
                # Parse format like "Pt: 59.0%, Pain: 29.1%"
                pairs = [pair.strip() for pair in avg_quality_percent.split(',')]
                for pair in pairs:
                    if ':' in pair:
                        parts = pair.split(':')
                        if len(parts) >= 2:
                            # Expand abbreviations back to full names
                            abbreviations = {
                                'Pt': 'Platinum', 'Os': 'Osmium', 'Pain': 'Painite', 'Rh': 'Rhodium',
                                'Pd': 'Palladium', 'Au': 'Gold', 'Ag': 'Silver', 'Bert': 'Bertrandite',
                                'Ind': 'Indite', 'Ga': 'Gallium', 'Pr': 'Praseodymium', 'Sm': 'Samarium',
                                'Brom': 'Bromellite', 'LTD': 'Low Temperature Diamonds', 'VO': 'Void Opals',
                                'Alex': 'Alexandrite', 'Beni': 'Benitoite', 'Monaz': 'Monazite',
                                'Musg': 'Musgravite', 'Ser': 'Serendibite', 'Taaf': 'Taaffeite'
                            }
                            abbrev = parts[0].strip()
                            percentage_str = parts[1].strip().replace('%', '')
                            material_name = abbreviations.get(abbrev, abbrev)
                            individual_yields[material_name] = float(percentage_str)
            
            # Parse TPH breakdown
            material_tph = {}
            if material_tph_breakdown and isinstance(material_tph_breakdown, str):
                # Parse format like "Platinum: 12.5, Painite: 6.4"
                tph_pairs = [pair.strip() for pair in material_tph_breakdown.split(',')]
                for pair in tph_pairs:
                    if ':' in pair:
                        parts = pair.split(':')
                        if len(parts) >= 2:
                            mat_name = parts[0].strip()
                            tph_value = parts[1].strip()
                            try:
                                material_tph[mat_name] = float(tph_value)
                            except:
                                pass
            
            # Parse materials_breakdown and add yields + TPH
            enhanced_materials = []
            # Handle both semicolon and comma separators
            separators = [';', ',']
            pairs = [materials_breakdown_raw]
            for sep in separators:
                if sep in materials_breakdown_raw:
                    pairs = [p.strip() for p in materials_breakdown_raw.split(sep)]
                    break
            
            for pair in pairs:
                if ':' in pair:
                    parts = pair.split(':')
                    if len(parts) >= 2:
                        material_name = parts[0].strip()
                        tonnage_text = parts[1].strip()
                        
                        # Get localized material name, then abbreviate for display
                        canonical_name = self._canonical_material_name(material_name)
                        localized_name = get_material(canonical_name)
                        # Use abbreviated name for display (compact UI)
                        display_name = display_abbreviations.get(canonical_name, localized_name)
                        
                        # Build enhanced display with abbreviated name
                        display_parts = [f"{display_name}: {tonnage_text}"]
                        
                        # Add yield percentage if available AND not already in tonnage_text
                        if material_name in individual_yields and '(' not in tonnage_text:
                            yield_percent = individual_yields[material_name]
                            display_parts.append(f"({yield_percent:.1f}%)")
                        
                        # Add TPH if available
                        if material_name in material_tph:
                            tph_value = material_tph[material_name]
                            display_parts.append(f"[{tph_value:.1f} t/hr]")
                        
                        enhanced_materials.append(' '.join(display_parts))
                else:
                    # Keep original format if no colon found
                    enhanced_materials.append(pair)

            return '; '.join(enhanced_materials) if enhanced_materials else materials_breakdown_raw

        except Exception as e:
            # If parsing fails, return original
            log.warning(f"Warning: Could not enhance materials with yields and TPH: {e}")
            return materials_breakdown_raw


    def _setup_stats_tree_tooltips(self, tree: ttk.Treeview) -> None:
        """Setup tooltip for Material Analysis table header"""
        tooltip_window = None
        
        def show_tooltip(event):
            nonlocal tooltip_window
            
            # Hide existing tooltip first
            if tooltip_window:
                tooltip_window.destroy()
                tooltip_window = None
            
            # Check if hovering over header
            region = tree.identify_region(event.x, event.y)
            if region == "heading":
                column = tree.identify_column(event.x)
                
                tooltips = {
                    "#1": "Shows material name with your announcement threshold\nExample: Platinum (27%) means you're only alerted when\nasteroids have 27% or higher Platinum content",
                    "#2": "Total tons of this material collected this session",
                    "#3": "Mining rate: Tons per hour for this material",
                    "#4": "Average % across ALL asteroids you prospected\n(includes low-quality asteroids below threshold)",
                    "#5": "Average % only for asteroids AT OR ABOVE threshold\n(your quality finds that triggered announcements)",
                    "#6": "Highest % found this session for this material",
                    "#7": "Most recent prospector scan result for this material",
                    "#8": "Number of asteroids that met your threshold\n(quality finds that triggered announcements)"
                }

                tooltip_text = tooltips.get(column)
                if tooltip_text:
                    
                    x = event.x_root + 10
                    y = event.y_root + 10
                    
                    tooltip_window = tk.Toplevel(tree)
                    tooltip_window.wm_overrideredirect(True)
                    tooltip_window.wm_geometry(f"+{x}+{y}")
                    label = build_tooltip_label(tooltip_window, tooltip_text, scaled_font(9), 300, padx=5, pady=3)
        
        def hide_tooltip(event):
            nonlocal tooltip_window
            if tooltip_window:
                tooltip_window.destroy()
                tooltip_window = None
        
        tree.bind("<Motion>", show_tooltip)
        tree.bind("<Leave>", hide_tooltip)
        tree.bind("<Button-1>", hide_tooltip)


    def _show_header_tooltip(self, event, tree):
        """Show tooltip for reports tab column headers"""
        try:
            # Don't show if tooltips are disabled (check the class variable)
            if not hasattr(self, 'ToolTip') or not self.ToolTip or not self.ToolTip.tooltips_enabled:
                # Hide any existing tooltip
                if hasattr(self, '_reports_tooltip_window') and self._reports_tooltip_window:
                    self._reports_tooltip_window.destroy()
                    self._reports_tooltip_window = None
                    self._current_tooltip_column = None
                return
            
            # Check if hovering over column header
            region = tree.identify_region(event.x, event.y)
            column = tree.identify_column(event.x)
            
            # If not over a heading, hide tooltip and return
            if region != "heading" or not column:
                if hasattr(self, '_reports_tooltip_window') and self._reports_tooltip_window:
                    self._reports_tooltip_window.destroy()
                    self._reports_tooltip_window = None
                    self._current_tooltip_column = None
                return
            
            # Only recreate tooltip if we're over a different column
            if hasattr(self, '_current_tooltip_column') and self._current_tooltip_column == column:
                return
            
            # Hide existing tooltip before creating new one
            if hasattr(self, '_reports_tooltip_window') and self._reports_tooltip_window:
                self._reports_tooltip_window.destroy()
                self._reports_tooltip_window = None
            
            if region == "heading" and column:
                column_tooltips = {
                    "date": t('tooltips.reports_datetime'),
                    "duration": t('tooltips.reports_duration'),
                    "session_type": t('tooltips.reports_type'),
                    "ship": t('tooltips.reports_ship'),
                    "system": t('tooltips.reports_system'),
                    "body": t('tooltips.reports_body'),
                    "tons": t('tooltips.reports_tons'),
                    "tph": t('tooltips.reports_tph'),
                    "tons_per": t('tooltips.reports_tpa'),
                    "asteroids": t('tooltips.reports_asteroids'),
                    "materials": t('tooltips.reports_minerals'),
                    "total_hits": t('tooltips.reports_hits'),
                    "hit_rate": t('tooltips.reports_hitrate'),
                    "quality": t('tooltips.reports_yield'),
                    "cargo": t('tooltips.reports_minerals_detail'),
                    "prospects": t('tooltips.reports_limpets'),
                    "eng_materials": t('tooltips.reports_engineering'),
                    "comment": t('tooltips.reports_notes')
                }

                tooltip_text = column_tooltips.get(displayed_column(tree, column))
                if tooltip_text:
                    x = event.x_root + 10
                    y = event.y_root + 10

                    self._reports_tooltip_window = tk.Toplevel(tree)
                    self._reports_tooltip_window.wm_overrideredirect(True)
                    self._reports_tooltip_window.wm_geometry(f"+{x}+{y}")
                    # Make sure tooltip stays on top
                    self._reports_tooltip_window.wm_attributes("-topmost", True)

                    label = build_tooltip_label(self._reports_tooltip_window, tooltip_text, scaled_font(9), 300, padx=5, pady=3)
                    
                    # Track which column we're showing tooltip for
                    self._current_tooltip_column = column
        except Exception as e:
            log.error(f"Tooltip error: {e}")

    def _show_prospector_header_tooltip(self, event, tree):
        """Show tooltip for Prospector Reports column headers"""
        try:
            region = tree.identify_region(event.x, event.y)
            column = tree.identify_column(event.x)
            
            if region != "heading" or not column:
                if hasattr(self, '_prospector_tooltip_window') and self._prospector_tooltip_window:
                    self._prospector_tooltip_window.destroy()
                    self._prospector_tooltip_window = None
                    self._current_prospector_tooltip_column = None
                return
            
            if hasattr(self, '_current_prospector_tooltip_column') and self._current_prospector_tooltip_column == column:
                return
            
            if hasattr(self, '_prospector_tooltip_window') and self._prospector_tooltip_window:
                self._prospector_tooltip_window.destroy()
                self._prospector_tooltip_window = None
            
            if region == "heading" and column:
                column_tooltips = {
                    "materials": t('tooltips.prospector_minerals'),
                    "content": t('tooltips.prospector_content'),
                    "time": t('tooltips.prospector_time')
                }
                
                tooltip_text = column_tooltips.get(displayed_column(tree, column))
                if tooltip_text:
                    x = event.x_root + 10
                    y = event.y_root + 10
                    
                    self._prospector_tooltip_window = tk.Toplevel(tree)
                    self._prospector_tooltip_window.wm_overrideredirect(True)
                    self._prospector_tooltip_window.wm_geometry(f"+{x}+{y}")
                    self._prospector_tooltip_window.wm_attributes("-topmost", True)

                    label = build_tooltip_label(self._prospector_tooltip_window, tooltip_text, scaled_font(9), 300, padx=5, pady=3)
                    
                    self._current_prospector_tooltip_column = column
        except Exception as e:
            log.error(f"Prospector tooltip error: {e}")

    def _show_mineral_header_tooltip(self, event, tree):
        """Show tooltip for Mineral Analysis column headers"""
        try:
            region = tree.identify_region(event.x, event.y)
            column = tree.identify_column(event.x)
            
            if region != "heading" or not column:
                if hasattr(self, '_mineral_tooltip_window') and self._mineral_tooltip_window:
                    self._mineral_tooltip_window.destroy()
                    self._mineral_tooltip_window = None
                    self._current_mineral_tooltip_column = None
                return
            
            if hasattr(self, '_current_mineral_tooltip_column') and self._current_mineral_tooltip_column == column:
                return
            
            if hasattr(self, '_mineral_tooltip_window') and self._mineral_tooltip_window:
                self._mineral_tooltip_window.destroy()
                self._mineral_tooltip_window = None
            
            if region == "heading" and column:
                column_tooltips = {
                    "material": t('tooltips.mineral_name'),
                    "tons": t('tooltips.mineral_tons'),
                    "tph": t('tooltips.mineral_tph'),
                    "tons_per": t('tooltips.mineral_tpa'),
                    "avg_all": t('tooltips.mineral_avg_all'),
                    "avg_pct": t('tooltips.mineral_avg_thr'),
                    "best_pct": t('tooltips.mineral_best'),
                    "latest_pct": t('tooltips.mineral_current'),
                    "count": t('tooltips.mineral_hits'),
                    "core_hits": t('tooltips.mineral_core_hits'),
                    "all_hits": t('tooltips.mineral_all_hits'),
                    "quality_rate": t('tooltips.mineral_quality_rate')
                }

                tooltip_text = column_tooltips.get(displayed_column(tree, column))
                if tooltip_text:
                    x = event.x_root + 10
                    y = event.y_root + 10
                    
                    self._mineral_tooltip_window = tk.Toplevel(tree)
                    self._mineral_tooltip_window.wm_overrideredirect(True)
                    self._mineral_tooltip_window.wm_geometry(f"+{x}+{y}")
                    self._mineral_tooltip_window.wm_attributes("-topmost", True)

                    label = build_tooltip_label(self._mineral_tooltip_window, tooltip_text, scaled_font(9), 350, padx=5, pady=3)
                    
                    self._current_mineral_tooltip_column = column
        except Exception as e:
            log.error(f"Mineral tooltip error: {e}")

    # --- Polling ---
    def _enable_realtime_mode(self) -> None:
        """Switch from startup processing mode to real-time event processing"""
        self.startup_processing = False
        # Clear startup skip flag - from now on, all events are real-time
        self._startup_skip = False
        
    def _tick(self) -> None:
        try:
            if self.journal_dir and os.path.isdir(self.journal_dir):
                self._attach_journal()
            if self.session_active and not self.session_paused:
                self._update_elapsed()
                self._update_live_session_summary()
            
            # Status.json checking is now event-driven, not time-based
                
        except Exception as e:
            if getattr(self, '_tick_last_error', None) != repr(e):
                self._tick_last_error = repr(e)
                log.exception("Prospector tick failed")
        finally:
            if self.winfo_exists():  # Check if widget still exists
                self.after(1000, self._tick)

    def _update_live_session_summary(self):
        """Update session summary with live data during active sessions"""
        try:
            total_asteroids = self.session_analytics.get_total_asteroids()
            tracked_materials = len([mat for mat in self.session_analytics.get_tracked_materials() 
                                   if self.session_analytics.get_material_statistics(mat) and 
                                   self.session_analytics.get_material_statistics(mat).get_find_count() > 0])
            
            # Calculate total hits across all materials
            total_hits = sum(self.session_analytics.get_material_statistics(mat).get_find_count() 
                           for mat in self.session_analytics.get_tracked_materials() 
                           if self.session_analytics.get_material_statistics(mat))
            
            # Get live cargo data
            live_tons = 0.0
            live_tph = 0.0
            if (self.main_app and 
                hasattr(self.main_app, 'cargo_monitor') and 
                hasattr(self.main_app.cargo_monitor, 'get_live_session_tons')):
                try:
                    live_tons = self.main_app.cargo_monitor.get_live_session_tons()
                    
                    # Multi-session mode: live_tons already includes ALL mined materials
                    # (session_minerals_mined tracks cumulative total including sold/transferred)
                    # DO NOT add sold/transferred again - it would be double counting!
                    
                    # Calculate TPH based on elapsed time
                    elapsed_str = self.session_elapsed.get()
                    if elapsed_str and elapsed_str != "00:00:00":
                        time_parts = elapsed_str.split(":")
                        hours = int(time_parts[0]) + int(time_parts[1])/60 + int(time_parts[2])/3600
                        if hours > 0:
                            live_tph = live_tons / hours
                except:
                    pass
            self.live_tph = live_tph if self.session_active else 0.0
            normal_fg, muted_fg = self._summary_colors()
            if total_asteroids > 0 or live_tons > 0:
                summary_text = self._summary_text(total_asteroids, tracked_materials, total_hits, live_tons, live_tph)
                self.stats_summary_label.config(text=summary_text, foreground=normal_fg)
            else:
                self.stats_summary_label.config(text=t('mining_session.no_data_yet'), foreground=muted_fg)
        except Exception:
            log.exception("Live session summary update failed")

    def _summary_colors(self):
        """Normal and muted text colours of the active theme for the session summary line"""
        from config import load_theme
        from ui.theme import get_theme_colors
        colors = get_theme_colors(load_theme())
        return colors["fg"], colors["fg_muted"]

    def _summary_text(self, asteroids, tracked, hits, tons=0.0, tph=0.0, extra_parts=()):
        parts = [t('mining_session.summary_asteroids').format(asteroids=asteroids, tracked=tracked, hits=hits)]
        if tons > 0:
            parts.append(t('mining_session.summary_tons').format(tons=f"{tons:.1f}", tph=f"{tph:.1f}"))
            parts.extend(extra_parts)
        return " | ".join(parts)

    def _attach_journal(self) -> None:
        if self._journal_attached:
            return
        self._journal_attached = True
        self._read_initial_location_from_journal()
        if self.last_system or self.last_body:
            self._update_location_display()

    def _handle_journal_events(self, events) -> None:
        """Live journal events, delivered on the main thread by the cargo monitor's shared reader"""
        if not self._journal_attached:
            return
        for evt in events:
            ev = evt.get("event")
            
            # Auto-start session on first prospector limpet launch
            if ev == "LaunchDrone" and evt.get("Type") == "Prospector":
                if self.auto_start_on_prospector and self.session_active and self.session_paused:
                    print(f"[AUTO-RESUME] Prospector launched - resuming paused session")
                    self.after(100, self._toggle_pause_resume)
                elif self.auto_start_on_prospector and not self.session_active:
                    # Auto-start session on first prospector
                    print(f"[AUTO-START] Prospector launched - auto-starting session")
                    self.after(100, self._session_start)  # Delay slightly to ensure UI is ready
                    
                    # Auto-switch to Mining Session tab when launching prospector (same as entering ring)
                    self._auto_switch_to_mining_tab()

            if (ev in ("SupercruiseEntry", "FSDJump") and self.auto_end_session and self.session_active
                    and not self.multi_session_mode and not self.startup_processing):
                self.after(100, lambda: self._session_stop(silent=True))

            if ev == "FSDJump" and self.main_app:
                # A hyperspace jump arrives in supercruise without a SupercruiseEntry event
                self.main_app._in_supercruise = True

            if ev in ("Location", "FSDJump"):
                # Update system from events that contain StarSystem data
                if evt.get("StarSystem"):
                    self.last_system = evt.get("StarSystem")
                    self.last_system_star_pos = evt.get("StarPos")
                    self.session_system.set(self.last_system)

                    # Get coordinates if available
                    coords = None
                    if "StarPos" in evt:
                        coords = tuple(evt["StarPos"])
                    
                    # Notify main app - centralized system update
                    # Location is NOT a visit (game startup), FSDJump IS a visit
                    should_count = (ev == "FSDJump")
                    if self.main_app and hasattr(self.main_app, 'update_current_system'):
                        self.main_app.update_current_system(self.last_system, coords, count_visit=should_count)
                        # Update distances in background (non-blocking)
                        if hasattr(self.main_app, '_update_home_fc_distances'):
                            self.main_app.after(100, self.main_app._update_home_fc_distances)
                
                    # Update location context
                    self.last_body_type = evt.get("BodyType", "")
                
                    # Auto-switch to Hotspots Finder on FSD jump (not during startup)
                    if ev == "FSDJump" and not self.startup_processing:
                        self._sc_tab_switched = False  # Each new system gets its own switch
                        self._pending_ring_finder_switch = False
                        self._schedule_ring_finder_switch()
            
            # Track Fleet Carrier location changes
            if ev == "CarrierLocation":
                carrier_system = evt.get("StarSystem")
                if carrier_system:
                    print(f"[FLEET CARRIER] CarrierLocation: system={carrier_system}")
                    
                    # Update fleet carrier system in distance calculator
                    if hasattr(self.main_app, 'distance_fc_system'):
                        self.main_app.distance_fc_system.set(carrier_system)
                    
                    # ALSO UPDATE PLAYER'S CURRENT SYSTEM since CarrierLocation indicates where the player is
                    if carrier_system != self.last_system:
                        self.last_system_star_pos = None
                    self.last_system = carrier_system
                    self.session_system.set(self.last_system)
                    
                    # Get coordinates if available
                    coords = None
                    if "StarPos" in evt:
                        coords = tuple(evt["StarPos"])
                    
                    # Notify main app - centralized system update
                    # CarrierLocation is NOT a visit - it's position info, not arrival
                    # The actual arrival was recorded by CarrierJump event
                    if self.main_app and hasattr(self.main_app, 'update_current_system'):
                        self.main_app.update_current_system(self.last_system, coords, count_visit=False)
                    
                    # Update distances in Distance Calculator (non-blocking)
                    if self.main_app and hasattr(self.main_app, '_update_home_fc_distances'):
                        self.main_app.after(100, self.main_app._update_home_fc_distances)
                
                # Handle station/carrier context - use real-time Status.json for docked state
                journal_docked_status = evt.get("Docked", False)
                real_time_docked_status = self._get_current_docked_status()
                # Debug removed
                
                # Use real-time docked status from Status.json, but get station info from journal
                if real_time_docked_status and journal_docked_status:
                    # Both journal and Status.json agree we're docked - use station info from journal
                    station_name = evt.get("StationName", "")
                    station_type = evt.get("StationType", "")
                    
                    if station_type == "FleetCarrier":
                        self.last_carrier_name = station_name
                        self.last_station_name = ""
                    else:
                        self.last_station_name = station_name
                        self.last_carrier_name = ""
                elif not real_time_docked_status:
                    # Status.json shows we're not docked - clear station/carrier context
                    self.last_station_name = ""
                    self.last_carrier_name = ""
                # else: Journal/Status.json mismatch - trust Status.json
                    self.last_station_name = ""
                    self.last_carrier_name = ""
                
                # Update body from events that contain Body data  
                body_name = evt.get("Body") or evt.get("BodyName")
                body_type = evt.get("BodyType", "")
                system_name = evt.get("StarSystem") or self.last_system or ""
                
                # Only set last_body if it's not just the system name (i.e., we're at a ring/planet, not a star)
                # Stars have BodyType "Star" and their name often matches or is very similar to system name
                if body_name:
                    # Skip if body is exactly the system name or body is a Star type
                    is_star = body_type == "Star" or body_name == system_name
                    if not is_star:
                        self.last_body = body_name
                        self.last_body_type = body_type
                    elif ev == "FSDJump":
                        # Clear body when jumping to a new system (we're at the arrival star)
                        self.last_body = ""
                        self.last_body_type = ""
                
                # Check Status.json for real-time location after Location/FSDJump events
                self._check_status_location_fields()
                
                # Only update location display if we have meaningful context
                # Priority: Fleet Carrier > Station > Body (only if body is not empty)
                if self.last_carrier_name or self.last_station_name or self.last_body:
                    body_display = _extract_location_display(
                        self.last_body or "", 
                        self.last_body_type, 
                        self.last_station_name, 
                        self.last_carrier_name,
                        self.last_system or self.session_system.get() or ""
                    )
                    self.session_body.set(body_display)
                else:
                    # No meaningful body context - clear the field
                    self.session_body.set("")
                    
            elif ev in ("ApproachBody",):
                # Body-only events - but don't override fleet carrier context while navigating
                if not self.startup_processing:
                    body_name = evt.get("Body") or evt.get("BodyName")
                    if body_name:
                        self.last_body = body_name
                        self.last_body_type = evt.get("BodyType", "")
                        
                        # Only update display if we don't have carrier/station context (avoid overriding navigation targets)
                        if not self.last_carrier_name and not self.last_station_name:
                            body_display = _extract_location_display(
                                body_name, 
                                self.last_body_type, 
                                self.last_station_name, 
                                self.last_carrier_name,
                                self.last_system or self.session_system.get() or ""
                            )
                            self.session_body.set(body_display)
                    
            elif ev in ("SupercruiseEntry", "SupercruiseExit"):
                # Update supercruise state on the main app for overlay suppression
                if self.main_app:
                    self.main_app._in_supercruise = (ev == "SupercruiseEntry")
                # Handle SupercruiseExit during startup to get accurate BodyType for rings
                if ev == "SupercruiseExit":
                    self._sc_tab_switched = False  # Allow switch again on next entry
                    self._cancel_ring_finder_switch()
                    body_name = evt.get("Body") or evt.get("BodyName")
                    if body_name:
                        self.last_body = body_name
                        self.last_body_type = evt.get("BodyType", "")
                        # During startup, just update the data without display changes
                        if not self.startup_processing:
                            # Clear carrier/station context since we've dropped into normal space
                            self.last_carrier_name = ""
                            self.last_station_name = ""
                            # Update display immediately with the new body info
                            body_display = _extract_location_display(
                                self.last_body, 
                                self.last_body_type, 
                                self.last_station_name, 
                                self.last_carrier_name,
                                self.last_system or self.session_system.get() or ""
                            )
                            self.session_body.set(body_display)
                            if self.main_app and self.last_body_type == "PlanetaryRing":
                                self.main_app.after(500, self.main_app.refresh_overlays)

                            # Note: Auto-switch to Mining Session happens on prospector launch, not ring entry
                
                # Handle SupercruiseEntry - auto-switch to Hotspots Finder
                if ev == "SupercruiseEntry" and not self.startup_processing:
                    self._pending_ring_finder_switch = False
                    self._schedule_ring_finder_switch()
                            
                # Real-time supercruise events (not during startup)
                if not self.startup_processing:
                    # Real-time supercruise events - check Status.json first
                    self._check_status_location_fields()
                    
                    # Update system info if available
                    if evt.get("StarSystem"):
                        if evt.get("StarSystem") != self.last_system:
                            self.last_system_star_pos = None
                        self.last_system = evt.get("StarSystem")
                        self.session_system.set(self.last_system)

                    # SupercruiseExit is already handled above (both startup and real-time)
                    
                    # For other supercruise events, clear docked context if Status.json doesn't show we're at a destination
                    elif not self.last_carrier_name and not self.last_station_name:
                        # Update display with current location info
                        body_display = _extract_location_display(
                            self.last_body or "", 
                            self.last_body_type, 
                            self.last_station_name, 
                            self.last_carrier_name,
                            self.last_system or self.session_system.get() or ""
                        )
                        self.session_body.set(body_display)
                    
            elif ev in ("Docked",):
                # Check Status.json for real-time location when docking occurs
                self._check_status_location_fields()
                
                # Also check real-time docked status for consistency
                real_time_docked_status = self._get_current_docked_status()
                journal_station_name = evt.get("StationName", "")
                journal_station_type = evt.get("StationType", "")
                
                # Debug removed
                
                # Status.json check should have already updated location, but validate with journal data
                if real_time_docked_status:
                    if journal_station_type == "FleetCarrier":
                        if not self.last_carrier_name:  # Only update if Status.json didn't already set it
                            self.last_carrier_name = journal_station_name
                            self.last_station_name = ""
                    else:
                        if not self.last_station_name:  # Only update if Status.json didn't already set it
                            self.last_station_name = journal_station_name
                            self.last_carrier_name = ""
                    
                    # Update display with docking context
                    body_display = _extract_location_display(
                        self.last_body or "", 
                        self.last_body_type, 
                        self.last_station_name, 
                        self.last_carrier_name,
                        self.last_system or self.session_system.get() or ""
                    )
                    self.session_body.set(body_display)
                    # Debug removed
                else:
                    # Debug removed - ignoring journal docking event when Status.json shows not docked
                    pass
                    
            elif ev in ("CarrierJump", "CarrierLocation"):
                # Fleet carrier jump - update carrier context
                print(f"[DEBUG] Processing {ev} event: {evt.get('StarSystem', 'NO_SYSTEM')}")  # Debug
                carrier_name = evt.get("StationName", "") or evt.get("CarrierName", "")
                if carrier_name:
                    self.last_carrier_name = carrier_name
                    self.last_station_name = ""
                    
                    # Update body info from carrier event
                    body_name = evt.get("Body") or evt.get("BodyName")
                    if body_name:
                        self.last_body = body_name
                        self.last_body_type = evt.get("BodyType", "")
                        
                        body_display = _extract_location_display(
                            body_name, 
                            self.last_body_type, 
                            self.last_station_name, 
                            self.last_carrier_name,
                            self.last_system or self.session_system.get() or ""
                        )
                        self.session_body.set(body_display)
                        
            elif ev in ("Touchdown",):
                # Planetary landing event - check Status.json for current state
                if not self.startup_processing:
                    self._check_status_location_fields()
                    
                    # Update body info from the event
                    body_name = evt.get("Body") or evt.get("BodyName")
                    if body_name:
                        self.last_body = body_name
                        self.last_body_type = "Planet"
                        # Debug removed - touchdown event
                        self._update_location_display()
                        
            elif ev in ("Liftoff", "Undocked"):
                # During startup, ignore historical undock events to preserve current state
                if not self.startup_processing:
                    # Real-time undock events - clear station/carrier context
                    self.last_station_name = ""
                    self.last_carrier_name = ""
                    
                    # Update display with current body
                    if self.last_body:
                        body_display = _extract_location_display(
                            self.last_body, 
                            self.last_body_type, 
                            self.last_station_name, 
                            self.last_carrier_name,
                            self.last_system or self.session_system.get() or ""
                        )
                        self.session_body.set(body_display)

            if ev == "ProspectedAsteroid":
                # Check if this is a startup skip (old event from before app started)
                if self._startup_skip:
                    self._startup_skip = False  # Clear flag immediately to process first event
                    
                    # Check timestamp - if event is more than 10 seconds old, skip it
                    event_time = evt.get("timestamp", "")
                    
                    if event_time:
                        try:
                            from datetime import datetime, timezone
                            event_dt = datetime.fromisoformat(event_time.replace('Z', '+00:00'))
                            now_dt = datetime.now(timezone.utc)
                            time_diff = (now_dt - event_dt).total_seconds()
                            
                            print(f"[STARTUP DEBUG] First ProspectedAsteroid - Age: {time_diff:.1f}s")
                            
                            if time_diff > 30:  # Event is older than 30 seconds (increased to handle app restart delays)
                                print(f"[STARTUP DEBUG] Skipping old event (>{30}s old)")
                                continue  # Skip only old events
                            else:
                                print(f"[STARTUP DEBUG] Processing fresh event (<{30}s old)")
                        except Exception as e:
                            log.error(f"[STARTUP DEBUG] Timestamp parse error: {e}, processing anyway")
                            pass  # If timestamp parsing fails, process the event
                materials_txt, content_txt, time_txt, panel_summary, speak_summary, triggered = self._summaries_from_event(evt)
                self.history.insert(0, (materials_txt, content_txt, time_txt))
                
                # Track yield data and update statistics ONLY if session is active AND not paused
                # This prevents counting prospector events when session is paused
                if self.session_active and not self.session_paused:
                    # Track yield data during session for later CSV calculation
                    self._track_session_yield_data(materials_txt)
                    
                    # Update mining statistics with the prospector result
                    self._update_mining_statistics(evt)
                elif self.session_paused:
                    print("[PROSPECTOR] Session paused - skipping statistics tracking")
                
                self._refresh_table()
                # Remove old enabled check - announcements now controlled by core/non-core toggles

                # Always update the full on-screen readout
                self._write_var_text("prospectReadout", panel_summary)

                # Only write a filtered, short line to the TTS file when rules are met
                core_toggle = bool(self.announcement_vars["Core Asteroids"].get())
                noncore_toggle = bool(self.announcement_vars["Non-Core Asteroids"].get())
                
                mother = evt.get("MotherlodeMaterial_Localised") or evt.get("MotherlodeMaterial")
                mother = _clean_name(mother) if isinstance(mother, str) else ""
                
                # Track if any announcement was made
                announcement_made = False
                
                # Prepare announcement components
                core_msg = ""
                noncore_msg = ""
                
                # Prepare core announcement if toggle is enabled and motherlode present
                # Normalize motherlode name to English for lookup in announce_map
                if mother:
                    mother_for_lookup = JournalParser.normalize_material_name(mother)
                    if core_toggle and self.announce_map.get(mother_for_lookup, True):
                        if "Remaining Depleted" not in panel_summary:
                            core_msg = f"Motherlode: {mother}"
                
                # Prepare non-core announcement if toggle is enabled
                if noncore_toggle and triggered and speak_summary:
                    if "Remaining Depleted" not in panel_summary:
                        # Create a clean list of non-core materials only
                        non_core_materials = []
                        
                        # Split speak_summary and filter out motherlode (motherlode should never appear in non-core)
                        for part in speak_summary.split(", "):
                            part = part.strip()
                            # Always filter out motherlode from non-core announcements
                            if not (mother and part.startswith(f"Motherlode: {mother}")):
                                non_core_materials.append(part)
                        
                        if non_core_materials:
                            # Reorder the materials (percentage first, then material name)
                            # Handle multi-word material names by splitting at the LAST space (percentage is always last word)
                            reordered_materials = []
                            for p in non_core_materials:
                                if p.startswith("Motherlode:"):
                                    reordered_materials.append(p)
                                else:
                                    parts = p.rsplit(' ', 1)  # Split at last space only
                                    if len(parts) == 2:
                                        # Swap: "Material Name 18.7%" -> "18.7 percent Material Name"
                                        # Remove % sign and add "percent" for better TTS pronunciation
                                        pct_part = parts[1].replace('%', '').strip()
                                        material_name = parts[0].strip()
                                        # Format for TTS: "point nine eight percent" for better clarity
                                        reordered_materials.append(f"{pct_part} percent {material_name}")
                                    else:
                                        reordered_materials.append(p)
                            
                            # Join materials with "and" before the last item
                            if len(reordered_materials) == 1:
                                noncore_msg = reordered_materials[0]
                            elif len(reordered_materials) == 2:
                                noncore_msg = f"{reordered_materials[0]} and {reordered_materials[1]}"
                            else:
                                # Multiple materials: "A, B, C and D"
                                noncore_msg = ", ".join(reordered_materials[:-1]) + f" and {reordered_materials[-1]}"
                            

                
                # ALWAYS show overlay (even if below threshold)
                # The overlay shows the full panel_summary data regardless of announcement settings
                if self.text_overlay:
                    # Determine what message to use for TTS (may be empty if nothing triggered)
                    if core_msg and noncore_msg:
                        tts_msg = f"Prospector Reports: {core_msg} and {noncore_msg}"
                    elif core_msg:
                        tts_msg = f"Prospector Reports: {core_msg}"
                    elif noncore_msg:
                        tts_msg = f"Prospector Reports: {noncore_msg}"
                    else:
                        tts_msg = ""  # No TTS, but still show overlay
                    
                    # Show overlay with both filtered and unfiltered data
                    # Pass mother (core material) for enhanced overlay display
                    self._show_prospector_overlay_or_standard(tts_msg, panel_summary, materials_txt, content_txt, mother)
                
                # TTS announcement (only if triggered)
                if core_msg and noncore_msg:
                    # Both core and non-core - combine with "and"
                    msg = f"Prospector Reports: {core_msg} and {noncore_msg}"
                    announcer.say(msg)
                    announcement_made = True
                    self._set_status("Combined core and non-core announcement triggered.")
                elif core_msg:
                    # Only core
                    msg = f"Prospector Reports: {core_msg}"
                    announcer.say(msg)
                    announcement_made = True
                    self._set_status("Core announcement triggered.")
                elif noncore_msg:
                    # Only non-core
                    msg = f"Prospector Reports: {noncore_msg}"
                    announcer.say(msg)
                    announcement_made = True
                    self._set_status("Non-core announcement triggered.")

            if self.session_active and ev == "MiningRefined":
                name = _clean_name(evt.get("Type_Localised") or evt.get("Type") or "")
                if name:
                    self.session_totals[name] = self.session_totals.get(name, 0.0) + 1.0  # 1 ton per refine
                    
                    # Update session location from actual mining location (not carrier/station where session started)
                    if not self.session_location_captured_from_mining:
                        if self.last_system:
                            self.session_system.set(self.last_system)
                            print(f"[Session Location] Updated system from mining: {self.last_system}")
                        if self.last_body:
                            body_display = _extract_location_display(
                                self.last_body, 
                                self.last_body_type, 
                                self.last_station_name, 
                                self.last_carrier_name,
                                self.last_system or self.session_system.get() or ""
                            )
                            self.session_body.set(body_display)
                            # PRESERVE mining location for report (won't be overwritten by docking)
                            self.session_mining_system = self.last_system or self.session_system.get().strip()
                            self.session_mining_body = body_display
                            print(f"[Session Location] Updated body from mining: {body_display}")
                            print(f"[Session Location] PRESERVED mining body: {self.session_mining_body}")
                        self.session_location_captured_from_mining = True

            # Mining mission tracking
            if MISSIONS_AVAILABLE:
                mission_tracker = get_mission_tracker()
                if mission_tracker:
                    if ev == "MissionAccepted":
                        mission_tracker.handle_mission_accepted(evt)
                    elif ev == "MissionCompleted":
                        mission_tracker.handle_mission_completed(evt)
                    elif ev == "MissionAbandoned":
                        mission_tracker.handle_mission_abandoned(evt)
                    elif ev == "MissionFailed":
                        mission_tracker.handle_mission_failed(evt)
                    elif ev == "CargoDepot":
                        mission_tracker.handle_cargo_depot(evt)

    def _summaries_from_event(self, evt: Dict[str, Any]) -> Tuple[str, str, str, str, str, bool]:
        t = evt.get("timestamp")
        try:
            time_str = dt.datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone().strftime("%H:%M:%S") if t else "--:--:--"
        except Exception:
            time_str = "--:--:--"

        content_str = _extract_content(evt)

        rem_val = _extract_remaining(evt)
        if rem_val is None:
            remaining_text = ""
        else:
            if rem_val <= 0.0:
                remaining_text = " — Remaining Depleted"
            elif rem_val >= 100.0:
                remaining_text = " — Remaining 100%"
            else:
                remaining_text = f" — Remaining {_fmt_pct(rem_val)}"

        materials = evt.get("Materials") or []
        all_parts: List[str] = []        # for panel (everything)
        speak_parts: List[str] = []      # for TTS (filtered)
        triggered = False
        th = float(self.threshold.get())

        # Abbreviations for long material names in Prospector Reports table
        material_abbreviations = {
            'Methanol Monohydrate Crystals': 'Methanol Cryst',
            'Lithium Hydroxide': 'Lithium Hydro',
            'Hydrogen Peroxide': 'H. Peroxide',
            'Methane Clathrate': 'Methane Clath',
            'Liquid Oxygen': 'Liq Oxygen',
        }

        for m in materials:
            name = _extract_material_name(m)
            pct_val = _extract_material_percent(m)
            pct_text = _fmt_pct(pct_val)
            if not name:
                continue
            # Use abbreviated name for display in Prospector Reports table
            display_name = material_abbreviations.get(name, name)
            entry = f"{display_name} {pct_text}".strip()
            all_parts.append(entry)

            eff_th = float(self.min_pct_map.get(name, th))
            # Normalize material name to English for lookup in announce_map
            # This ensures German/French/Spanish names match English settings
            name_for_lookup = JournalParser.normalize_material_name(name)
            is_enabled = self.announce_map.get(name_for_lookup, False)
            if not is_enabled and name_for_lookup != name_for_lookup.title():
                is_enabled = self.announce_map.get(name_for_lookup.title(), False)
            if pct_val is not None and is_enabled and pct_val >= eff_th:
                # For TTS, use friendly name for proper pronunciation
                tts_name = name
                if name in ['Low Temperature Diamonds', 'Low-Temperature Diamonds']:
                    tts_name = 'Low Temperature Diamonds'
                speak_entry = f"{tts_name} {pct_text}".strip()
                speak_parts.append(speak_entry)
                triggered = True

        mother = evt.get("MotherlodeMaterial_Localised") or evt.get("MotherlodeMaterial")
        mother = _clean_name(mother) if isinstance(mother, str) else ""
        if mother:
            all_parts.insert(0, f"Motherlode: {mother}")
            # Normalize motherlode name to English for lookup in announce_map
            mother_for_lookup = JournalParser.normalize_material_name(mother)
            # Only add to speak_parts if Core Asteroids toggle is enabled
            core_toggle = bool(self.announcement_vars["Core Asteroids"].get())
            if self.announce_map.get(mother_for_lookup, True):   # Default to True (same as _load_announce_map)
                speak_parts.insert(0, f"Motherlode: {mother}")
                triggered = True

        materials_txt = ", ".join(all_parts) if all_parts else "No materials reported"
        content_with_remaining = (content_str or "") + remaining_text

        # Full line for the on-screen panel
        panel_summary = f"{content_str + ' — ' if content_str else ''}{materials_txt}"
        if rem_val is not None:
            panel_summary += (" — Remaining Depleted" if rem_val <= 0.0 else f" — Remaining {_fmt_pct(rem_val)}")

        # Short, filtered line for TTS (no 'Material Content', no 'Remaining')
        speak_summary = ", ".join(speak_parts)

        return materials_txt, content_with_remaining, time_str, panel_summary, speak_summary, triggered
    def _refresh_table(self) -> None:
        for i in self.tree.get_children():
            self.tree.delete(i)
        for idx, (materials_txt, content_txt, time_txt) in enumerate(self.history):
            tag = "evenrow" if idx % 2 == 0 else "oddrow"
            self.tree.insert("", "end", values=(materials_txt, content_txt, time_txt), tags=(tag,))

    def _update_mining_statistics(self, evt: Dict[str, Any]) -> None:
        """Update mining statistics with prospector result and refresh display"""

        try:
            # Get selected materials from announcements panel using announce_map
            selected_materials = []
            
            # Get materials that are checked for announcements in the announcements panel
            for material_name, is_enabled in self.announce_map.items():
                if is_enabled:
                    selected_materials.append(material_name)
            
            # Also check announcement_vars for backward compatibility (Core/Non-Core toggles)
            if hasattr(self, 'announcement_vars') and self.announcement_vars:
                for mat_name, var in self.announcement_vars.items():
                    if mat_name not in ["Core Asteroids", "Non-Core Asteroids"] and var.get():
                        if mat_name not in selected_materials:
                            selected_materials.append(mat_name)
            
            # Add the prospector result to analytics with properly selected materials and thresholds
            self.session_analytics.add_prospector_event(evt, selected_materials, self.min_pct_map)
            
            # Refresh the statistics display
            self._refresh_statistics_display()
            
        except Exception as e:
            # Show errors for debugging
            log.error(f"ERROR in _update_mining_statistics: {e}")
            import traceback
            traceback.print_exc()

    def _abbreviate_material_for_stats(self, material_name: str) -> str:
        """Abbreviate long material names for Mineral Analysis table display, with localization"""
        # First get localized name
        localized_name = get_material(material_name)

        # Then abbreviate for display
        if material_name in ('Low Temperature Diamonds', 'Low-Temperature Diamonds'):
            return get_abbr('Low Temperature Diamonds')
        abbreviations = {
            'Methanol Monohydrate Crystals': 'Methanol Cryst',
            'Lithium Hydroxide': 'Lithium Hydro',
            'Hydrogen Peroxide': 'H. Peroxide',
            'Methane Clathrate': 'Methane Clath',
            'Liquid Oxygen': 'Liq Oxygen',
        }
        # Try English abbreviation first, fall back to localized name
        return abbreviations.get(material_name, localized_name)

    def _refresh_statistics_display(self) -> None:
        """Refresh the live statistics display"""
        # ── REVERT FLAG ─────────────────────────────────────────────────────────
        # Set to False to go back to the original delete-all / reinsert behaviour
        _STATS_INPLACE = True
        # ────────────────────────────────────────────────────────────────────────
        try:
            # Build the ordered list of rows we want to display
            rows = self._build_stats_rows()

            if _STATS_INPLACE:
                try:
                    self._apply_stats_rows_inplace(rows)
                except Exception as _e:
                    log.error(f"[stats] in-place update failed, falling back: {_e}")
                    self._apply_stats_rows_full(rows)
            else:
                self._apply_stats_rows_full(rows)

            # ── summary label & graphs (unchanged) ──────────────────────────────
            summary_data     = self.session_analytics.get_quality_summary(self.min_pct_map)
            total_asteroids  = self.session_analytics.get_total_asteroids()
            tracked_materials = len(summary_data) if summary_data else 0
            total_hits = sum(
                self.session_analytics.get_material_statistics(mat).get_find_count()
                for mat in self.session_analytics.get_tracked_materials()
                if self.session_analytics.get_material_statistics(mat)
            )
            live_tons = 0.0
            live_tph  = 0.0
            if not self.session_active and hasattr(self, 'last_session_data'):
                live_tons = sum(saved.get('tons', 0.0) for saved in self.last_session_data.values())
                live_tph  = sum(saved.get('tph', 0.0) for saved in self.last_session_data.values())
            elif (self.main_app and
                    hasattr(self.main_app, 'cargo_monitor') and
                    hasattr(self.main_app.cargo_monitor, 'get_live_session_tons')):
                try:
                    live_tons = self.main_app.cargo_monitor.get_live_session_tons()
                    elapsed_str = self.session_elapsed.get()
                    if elapsed_str and elapsed_str != "00:00:00":
                        tp = elapsed_str.split(":")
                        hours = int(tp[0]) + int(tp[1])/60 + int(tp[2])/3600
                        if hours > 0:
                            live_tph = live_tons / hours
                except Exception:
                    pass
            self.live_tph = live_tph if self.session_active else 0.0
            normal_fg, muted_fg = self._summary_colors()
            if total_asteroids > 0 or live_tons > 0:
                extra_parts = []
                if self.multi_session_mode and (self.session_sold_transferred > 0 or self.session_ejected > 0):
                    extra_parts.append(t('mining_session.summary_sold').format(tons=f"{self.session_sold_transferred:.0f}"))
                    if self.session_ejected > 0:
                        extra_parts.append(t('mining_session.summary_lost').format(tons=f"{self.session_ejected:.0f}"))
                summary_text = self._summary_text(total_asteroids, tracked_materials, total_hits,
                                                  live_tons, live_tph, extra_parts)
                self.stats_summary_label.config(text=summary_text, foreground=normal_fg)
            else:
                self.stats_summary_label.config(text=t('mining_session.no_data_yet'), foreground=muted_fg)
            if self.charts_panel:
                self.charts_panel.update_charts()

        except Exception as e:
            log.error(f"ERROR in _refresh_statistics_display: {e}")
            import traceback; traceback.print_exc()
            try:
                normal_fg, muted_fg = self._summary_colors()
                total_asteroids = self.session_analytics.get_total_asteroids()
                if total_asteroids > 0:
                    self.stats_summary_label.config(text=self._summary_text(total_asteroids, 0, 0),
                                                    foreground=normal_fg)
                else:
                    self.stats_summary_label.config(text=t('mining_session.no_data_yet'), foreground=muted_fg)
            except Exception:
                self.stats_summary_label.config(text=t('mining_session.no_data_yet'))

    # ------------------------------------------------------------------
    # Stats table helpers
    # ------------------------------------------------------------------

    def _build_stats_rows(self):
        """Return ordered list of (iid, values_tuple, tag_suffix) for the stats table."""
        summary_data    = self.session_analytics.get_quality_summary(self.min_pct_map)
        total_asteroids = self.session_analytics.get_total_asteroids()
        live_materials  = {}
        if (self.main_app and
                hasattr(self.main_app, 'cargo_monitor') and
                hasattr(self.main_app.cargo_monitor, 'get_live_session_materials')):
            try:
                live_materials = self.main_app.cargo_monitor.get_live_session_materials() or {}
            except Exception:
                pass
        elapsed_hours = 0.0
        elapsed_str = self.session_elapsed.get()
        if elapsed_str and elapsed_str != "00:00:00":
            tp = elapsed_str.split(":")
            elapsed_hours = int(tp[0]) + int(tp[1])/60 + int(tp[2])/3600

        rows = []
        displayed = set()

        def _hits_str(all_hits, total_ast):
            if total_ast > 0 and all_hits > 0:
                return f"{all_hits}/{total_ast} ({(all_hits/total_ast)*100:.0f}%)"
            elif total_ast > 0:
                return f"0/{total_ast} (0%)"
            return str(all_hits)

        def _quality_str(q_hits, all_hits):
            if all_hits > 0 and q_hits > 0:
                return f"{q_hits}/{all_hits} ({(q_hits/all_hits)*100:.0f}%)"
            elif all_hits > 0:
                return f"0/{all_hits} (0%)"
            return "—"

        def _material_label(mat, display):
            if mat in CORE_ONLY:
                return display
            thr = self.min_pct_map.get(mat, self.threshold.get())
            return f"{display} ({thr:.1f}%)"

        # Pass 1 — threshold-meeting materials
        if summary_data:
            for mat in sorted(summary_data.keys()):
                displayed.add(mat)
                stats = summary_data[mat]
                stats_all = (self.session_analytics.material_stats_all.get(mat)
                             if hasattr(self.session_analytics, 'material_stats_all') else None)
                avg_all = stats_all.get_average_percentage() if stats_all else None
                avg_all_pct = f"{avg_all:.1f}%" if avg_all and avg_all > 0 else "0.0%"
                avg_pct    = f"{stats['avg_percentage']:.1f}%" if stats and stats['avg_percentage'] else "0.0%"
                best_pct   = f"{stats['best_percentage']:.1f}%" if stats and stats['best_percentage'] else "0.0%"
                latest_pct = f"{stats['latest_percentage']:.1f}%" if stats and stats['latest_percentage'] else "0.0%"
                q_hits = int(float(stats['quality_hits'])) if stats and stats.get('quality_hits') is not None else 0
                core_hits = int(stats['core_hits']) if stats and stats.get('core_hits') is not None else 0
                core_hits_str = str(core_hits) if core_hits > 0 else "—"
                display_name  = self._abbreviate_material_for_stats(mat)
                mat_label     = _material_label(mat, display_name)
                if not self.session_active and hasattr(self, 'last_session_data'):
                    saved  = self.last_session_data.get(mat, {})
                    m_tons = saved.get('tons', 0.0)
                    m_tph  = saved.get('tph', 0.0)
                else:
                    m_tons = live_materials.get(mat, 0.0)
                    m_tph  = m_tons / elapsed_hours if elapsed_hours > 0 and m_tons > 0 else 0.0
                tons_str    = f"{m_tons:.1f}" if m_tons > 0 else "—"
                tph_str     = f"{m_tph:.1f}"  if m_tph  > 0 else "—"
                tons_per    = (m_tons / q_hits) if q_hits > 0 and m_tons > 0 else None
                tons_per_str= f"{tons_per:.1f}" if tons_per is not None else "—"
                all_hits    = stats_all.get_find_count() if stats_all else 0
                rows.append((mat, (
                    mat_label, tons_str, tph_str, tons_per_str,
                    avg_all_pct, avg_pct, best_pct, latest_pct,
                    str(q_hits), core_hits_str, _hits_str(all_hits, total_asteroids),
                    _quality_str(q_hits, all_hits)
                )))

        # Pass 2 — cargo-only materials (below threshold but mined)
        for mat, m_tons in live_materials.items():
            if mat in displayed or m_tons <= 0:
                continue
            displayed.add(mat)
            stats_all    = (self.session_analytics.material_stats_all.get(mat)
                            if hasattr(self.session_analytics, 'material_stats_all') else None)
            display_name = self._abbreviate_material_for_stats(mat)
            mat_label    = _material_label(mat, display_name)
            m_tph        = m_tons / elapsed_hours if elapsed_hours > 0 else 0.0
            tph_str      = f"{m_tph:.1f}" if m_tph > 0 else "—"
            core_hits    = stats_all.get_core_hit_count() if stats_all else 0
            core_hits_str = str(core_hits) if core_hits > 0 else "—"
            if stats_all and stats_all.get_find_count() > 0:
                avg_all  = stats_all.get_average_percentage()
                avg_all_pct = f"{avg_all:.1f}%" if avg_all and avg_all > 0 else "0.0%"
                best     = stats_all.get_best_percentage()
                best_pct = f"{best:.1f}%" if best and best > 0 else "0.0%"
                latest   = stats_all.get_latest_percentage()
                latest_pct = f"{latest:.1f}%" if latest and latest > 0 else "0.0%"
            else:
                avg_all_pct = best_pct = latest_pct = "—"
            all_hits = stats_all.get_find_count() if stats_all else 0
            rows.append((mat, (
                mat_label, f"{m_tons:.1f}", tph_str, "—",
                avg_all_pct, "—", best_pct, latest_pct,
                "0", core_hits_str, _hits_str(all_hits, total_asteroids), "—"
            )))

        # Pass 3 — selected-but-not-yet-mined materials with prospector hits
        if hasattr(self.session_analytics, 'material_stats_all'):
            for mat, mat_stats in self.session_analytics.material_stats_all.items():
                if mat in displayed:
                    continue
                if not mat_stats or mat_stats.get_find_count() <= 0:
                    continue
                if not self.announce_map.get(mat, False):
                    continue
                displayed.add(mat)
                display_name = self._abbreviate_material_for_stats(mat)
                mat_label    = _material_label(mat, display_name)
                avg_all  = mat_stats.get_average_percentage()
                avg_all_pct = f"{avg_all:.1f}%" if avg_all and avg_all > 0 else "0.0%"
                best     = mat_stats.get_best_percentage()
                best_pct = f"{best:.1f}%" if best and best > 0 else "0.0%"
                latest   = mat_stats.get_latest_percentage()
                latest_pct = f"{latest:.1f}%" if latest and latest > 0 else "0.0%"
                all_hits = mat_stats.get_find_count()
                core_hits = mat_stats.get_core_hit_count()
                core_hits_str = str(core_hits) if core_hits > 0 else "—"
                rows.append((mat, (
                    mat_label, "—", "—", "—",
                    avg_all_pct, "—", best_pct, latest_pct,
                    "0", core_hits_str, _hits_str(all_hits, total_asteroids), "—"
                )))

        return rows

    def _apply_stats_rows_inplace(self, rows):
        """Update stats_tree in-place — no flicker. Adds/removes/reorders only when needed."""
        tree       = self.stats_tree
        wanted_ids = [iid for iid, _ in rows]
        existing   = list(tree.get_children())

        # Remove rows no longer needed
        for iid in existing:
            if iid not in wanted_ids:
                tree.delete(iid)

        # Insert or update, then move to correct position
        for idx, (iid, values) in enumerate(rows):
            tag = "evenrow" if idx % 2 == 0 else "oddrow"
            if tree.exists(iid):
                tree.item(iid, values=values, tags=(tag,))
            else:
                tree.insert("", idx, iid=iid, values=values, tags=(tag,))
            tree.move(iid, "", idx)

    def _apply_stats_rows_full(self, rows):
        """Original delete-all / reinsert (fallback / revert path)."""
        tree = self.stats_tree
        for item in tree.get_children():
            tree.delete(item)
        for idx, (iid, values) in enumerate(rows):
            tag = "evenrow" if idx % 2 == 0 else "oddrow"
            tree.insert("", "end", iid=iid, values=values, tags=(tag,))


    def _quick_export_analytics(self) -> None:
        """Quick export of analytics data from the statistics panel"""
        try:
            if not self.charts_panel:
                messagebox.showwarning("Export Unavailable", "Charts module not available for export.")
                return
            
            # Check if we have data to export
            summary_data = self.session_analytics.get_live_summary()
            if not summary_data:
                messagebox.showwarning("No Data", "No mining data available to export.\nStart mining to collect data first.")
                return
            
            # Use the charts panel's export all functionality
            self.charts_panel.export_all()
            
        except Exception as e:
            messagebox.showerror("Export Error", f"Failed to export analytics:\n{str(e)}")

    # --- Session handling ---
    def _active_seconds(self) -> float:
        if not (self.session_active and self.session_start):
            return 0.0
        now = dt.datetime.utcnow()
        paused = self.session_paused_seconds
        if self.session_paused and self.session_pause_started:
            paused += (now - self.session_pause_started).total_seconds()
        return max((now - self.session_start).total_seconds() - paused, 0.0)

    def _update_elapsed(self) -> None:
        secs = int(self._active_seconds())
        h, rem = divmod(secs, 3600)
        m, s = divmod(rem, 60)
        self.session_elapsed.set(f"{h:02d}:{m:02d}:{s:02d}")
        
        # Check for cargo full + idle condition if feature is enabled
        self._check_cargo_full_idle()
    
    def _auto_switch_to_mining_tab(self) -> None:
        """Auto-switch to Mining Session tab if the setting is enabled"""
        try:
            if self.main_app and hasattr(self.main_app, 'auto_switch_tabs'):
                if not self.main_app._can_auto_switch_tabs():
                    return
                if self.main_app.auto_switch_tabs.get():
                    if hasattr(self.main_app, 'switch_to_tab'):
                        self.main_app.switch_to_tab('mining_session')
                    # Also select the Mining Analytics sub-tab (index 0)
                    if hasattr(self, 'nb') and self.nb:
                        self.nb.select(0)
        except Exception as e:
            log.error(f"[AUTO-TAB] Error switching to mining tab: {e}")
    
    def _auto_switch_to_ring_finder_tab(self) -> None:
        """Auto-switch to Hotspots Finder tab if the setting is enabled

        Note: Will NOT switch if a mining session is active (user is still mining)
        Only switches once per supercruise entry or new system — reset by SupercruiseExit and FSDJump.
        """
        try:
            if self.main_app and not self.main_app._can_auto_switch_tabs():
                return

            # Only switch once per supercruise entry or new system
            if getattr(self, '_sc_tab_switched', False):
                print("[AUTO-TAB] Already switched for this supercruise entry or system, skipping")
                return

            # Don't switch if a mining session is active
            if self.session_active:
                print("[AUTO-TAB] Skipping switch to ring finder - mining session is active")
                return

            if self.main_app and hasattr(self.main_app, 'auto_switch_tabs'):
                if self.main_app.auto_switch_tabs.get():
                    if hasattr(self.main_app, 'switch_to_tab'):
                        self.main_app.switch_to_tab('hotspots_finder')
                        self._sc_tab_switched = True
        except Exception as e:
            log.error(f"[AUTO-TAB] Error switching to hotspots finder tab: {e}")

    def _schedule_ring_finder_switch(self) -> None:
        # Switching the moment supercruise starts feels abrupt; the guards are re-checked when it fires
        self._cancel_ring_finder_switch()
        self._ring_finder_switch_job = self.after(RING_FINDER_SWITCH_DELAY_MS, self._run_ring_finder_switch)

    def _cancel_ring_finder_switch(self) -> None:
        job = getattr(self, '_ring_finder_switch_job', None)
        if job:
            self.after_cancel(job)
        self._ring_finder_switch_job = None

    def _run_ring_finder_switch(self) -> None:
        self._ring_finder_switch_job = None
        self._auto_switch_to_ring_finder_tab()

    def _set_pending_ring_finder_switch(self) -> None:
        """Set a flag to switch to Ring Finder on next supercruise/FSD event
        
        Called when session ends. If already in supercruise, checks the idle
        guard immediately. Otherwise waits for SupercruiseEntry or FSDJump event.
        """
        try:
            if self.main_app and hasattr(self.main_app, 'auto_switch_tabs'):
                if self.main_app.auto_switch_tabs.get():
                    # Check if already in supercruise via Status.json
                    status_data = self._get_current_status_data()
                    flags = status_data.get("Flags", 0)
                    # Flag 16 = Supercruise (bit 4)
                    in_supercruise = bool(flags & 16)
                    
                    if in_supercruise:
                        self._schedule_ring_finder_switch()
                    else:
                        # Not in supercruise - wait for next supercruise/FSD event
                        self._pending_ring_finder_switch = True
                        print("[AUTO-TAB] Session ended - will switch to ring finder on next supercruise/FSD jump")
        except Exception as e:
            log.error(f"[AUTO-TAB] Error setting pending switch: {e}")

    def _find_hotspot_for_commodity(self, commodity: str) -> None:
        """Open Ring Finder with pre-selected commodity from mining mission"""
        try:
            # Switch to Hotspots Finder tab in main app
            if self.main_app and hasattr(self.main_app, 'nb') and hasattr(self.main_app, 'ring_finder'):
                # Find the Ring Finder tab index
                for i, tab_id in enumerate(self.main_app.nb.tabs()):
                    tab_text = self.main_app.nb.tab(tab_id, "text")
                    if "Hotspot" in tab_text or "Ring" in tab_text:
                        self.main_app.nb.select(i)
                        break
                
                # Set the commodity in Ring Finder if possible
                ring_finder = self.main_app.ring_finder
                if hasattr(ring_finder, 'mineral_var'):
                    # Map commodity to Ring Finder mineral name
                    ring_finder.mineral_var.set(commodity)
                    print(f"[MISSIONS] Opened Ring Finder for: {commodity}")
                    
                    # Trigger search if possible
                    if hasattr(ring_finder, '_on_search'):
                        self.main_app.after(100, ring_finder._on_search)
        except Exception as e:
            log.error(f"[MISSIONS] Error opening Ring Finder: {e}")

    def _session_start(self) -> None:
        if self.session_active:
            return
        if not self.last_body and not self.session_body.get():
            self._read_initial_location_from_journal()
        current_system = self._get_current_system()
        if current_system and not self.session_system.get():
            self.session_system.set(current_system)
        if self.last_body and not self.session_body.get():
            body_display = _extract_location_display(
                self.last_body, 
                self.last_body_type, 
                self.last_station_name, 
                self.last_carrier_name,
                current_system or self.session_system.get() or ""
            )
            self.session_body.set(body_display)
        
        # Update ship info display at session start
        self._update_ship_info_display()
        
        # Capture ship name for session report
        self.session_ship_name = ""
        if self.main_app and hasattr(self.main_app, 'cargo_monitor'):
            self.session_ship_name = self.main_app.cargo_monitor.get_ship_info_string()
            print(f"[DEBUG] Session ship name captured: '{self.session_ship_name}'")

        self.session_active = True
        self.session_paused = False
        self.session_start = dt.datetime.utcnow()
        self.session_pause_started = None
        self.session_paused_seconds = 0.0
        self.session_totals = {}
        self.session_elapsed.set("00:00:00")

        # Immediately show cargo text overlay if "only during session" is enabled
        # (don't wait up to 2s for the next periodic cycle)
        if self.main_app and hasattr(self.main_app, 'cargo_text_overlay'):
            try:
                overlay = self.main_app.cargo_text_overlay
                if overlay.overlay_enabled and getattr(self.main_app, 'text_overlay_enabled', None) and self.main_app.text_overlay_enabled.get():
                    overlay._session_hidden = False
                    overlay._game_hidden = False
                    overlay.update_cargo(self.main_app.cargo_monitor)
            except Exception:
                log.exception("[OVERLAY] cargo overlay start-of-session refresh failed")

        # Also reset the prospector/announcement overlay's session-hidden gate —
        # it can get stuck True if session ended while no message was showing
        # (the periodic loop only clears it reactively based on _is_showing)
        if self.main_app and hasattr(self.main_app, 'text_overlay'):
            try:
                self.main_app.text_overlay._session_hidden = False
                self.main_app.text_overlay._game_hidden = False
            except Exception:
                log.exception("[OVERLAY] resetting text overlay hide flags failed")
        self.live_tph_var.set("")
        self.session_screenshots = []  # Initialize screenshots list for this session
        self.session_yield_data = {}  # Track yield data during session {material: [percentages]}
        self.session_location_captured_from_mining = False  # Flag to update location on first material collected
        self.session_mining_system = ""
        self.session_mining_body = ""  # Reset preserved mining location for new session
        
        # Reset and start mining statistics for new session
        self.session_analytics.start_session()
        self._refresh_statistics_display()
        
        # Clear prospector reports for clean session-specific yield calculation
        self._clear_prospector_reports()
        
        # Start cargo tracking for material breakdown
        if self.main_app and hasattr(self.main_app, 'cargo_monitor'):
            self.main_app.cargo_monitor.start_session_tracking()
            # Reset engineering materials counter for new session (unless multi-session mode)
            if hasattr(self.main_app.cargo_monitor, 'reset_materials'):
                if not self.multi_session_mode:
                    self.main_app.cargo_monitor.reset_materials()
        
        # ALWAYS reset multi-session cumulative tracking when starting a NEW session
        # Multi-session mode means "accumulate during THIS session", not "accumulate forever"
        self.session_total_mined = 0
        self.session_sold_transferred = 0
        self.session_ejected = 0

        self.start_btn.config(state="disabled")
        self.pause_resume_btn.config(state="normal", text=t('mining_session.pause'))
        self.stop_btn.config(state="normal")
        self.cancel_btn.config(state="normal")
        self._set_status("Mining session started.")
    
    def _on_auto_start_checkbox_toggle(self) -> None:
        """Called when auto-start checkbox in Mining Analytics tab is toggled"""
        import traceback
        print(f"[DEBUG] _on_auto_start_checkbox_toggle called!")
        print(f"[DEBUG] Stack trace:")
        traceback.print_stack()
        
        enabled = bool(self.auto_start_var.get())
        self.auto_start_on_prospector = enabled
        
        # Save to toggle file
        try:
            auto_start_file = os.path.join(self.vars_dir, "autoStartSession.txt")
            value_to_write = "1" if enabled else "0"
            print(f"[DEBUG] Saving auto-start to: {auto_start_file}, value: '{value_to_write}'")
            with open(auto_start_file, 'w') as f:
                f.write(value_to_write)
            print(f"[DEBUG] Auto-start file saved successfully")
        except Exception as e:
            log.error(f"[DEBUG] Error saving auto-start file: {e}")
            pass
        
        self._set_status(f"Auto-start session on first prospector {'enabled' if enabled else 'disabled'}")

    def _on_auto_end_checkbox_toggle(self) -> None:
        enabled = bool(self.auto_end_var.get())
        self.auto_end_session = enabled
        try:
            with open(os.path.join(self.vars_dir, "autoEndSession.txt"), 'w') as f:
                f.write("1" if enabled else "0")
        except Exception:
            pass
        self._set_status(f"Auto-end session {'enabled' if enabled else 'disabled'}")

    def _on_prompt_on_full_checkbox_toggle(self) -> None:
        """Called when prompt on cargo full checkbox in Mining Analytics tab is toggled"""
        import traceback
        print(f"[DEBUG] _on_prompt_on_full_checkbox_toggle called!")
        print(f"[DEBUG] Stack trace:")
        traceback.print_stack()
        
        enabled = bool(self.prompt_on_full_var.get())
        self.prompt_on_cargo_full = enabled
        
        # Save to toggle file
        try:
            prompt_full_file = os.path.join(self.vars_dir, "promptWhenFull.txt")
            value_to_write = "1" if enabled else "0"
            print(f"[DEBUG] Saving prompt-when-full to: {prompt_full_file}, value: '{value_to_write}'")
            with open(prompt_full_file, 'w') as f:
                f.write(value_to_write)
            print(f"[DEBUG] Prompt-when-full file saved successfully")
        except Exception as e:
            log.error(f"[DEBUG] Error saving prompt-when-full file: {e}")
            pass
        
        self._set_status(f"Prompt when cargo full {'enabled' if enabled else 'disabled'}")
    
    def _on_multi_session_checkbox_toggle(self) -> None:
        """Called when multi-session checkbox is toggled"""
        enabled = bool(self.multi_session_var.get())
        self.multi_session_mode = enabled
        
        self.auto_end_cb.config(state="disabled" if enabled else "normal", fg="#666666" if enabled else "#ffffff")

        # Handle UI interaction between multi-session and prompt-when-full
        if enabled:
            # Disable the prompt checkbox widget and uncheck it (incompatible features)
            if hasattr(self, 'prompt_on_full_cb'):
                self.prompt_on_full_cb.config(state="disabled", fg="#666666")
                self.prompt_on_full_var.set(0)  # Uncheck the box when multi-session is enabled
            self._set_status("Multi-session mode enabled - Cargo full prompt disabled")
        else:
            # Re-enable the prompt checkbox widget and restore its saved state
            if hasattr(self, 'prompt_on_full_cb'):
                self.prompt_on_full_cb.config(state="normal", fg="#ffffff")
                # Restore the checkbox to match the saved boolean value
                self.prompt_on_full_var.set(1 if self.prompt_on_cargo_full else 0)
            self._set_status("Multi-session mode disabled")
        
        # Save to toggle file
        try:
            multi_session_file = os.path.join(self.vars_dir, "multiSessionMode.txt")
            value_to_write = "1" if enabled else "0"
            print(f"[DEBUG] Saving multi-session to: {multi_session_file}, value: '{value_to_write}'")
            with open(multi_session_file, 'w') as f:
                f.write(value_to_write)
            print(f"[DEBUG] Multi-session file saved successfully")
        except Exception as e:
            log.error(f"[DEBUG] Error saving multi-session file: {e}")
            pass

    def _check_cargo_full_idle(self) -> None:
        """Check if cargo is 100% full and has been idle for 1 minute, then prompt to end session"""
        # Only check if feature is enabled and session is active
        if not self.prompt_on_cargo_full or not self.session_active:
            return
        
        # Skip in multi-session mode (cargo will be emptied and session continues)
        if self.multi_session_mode:
            return
        
        # Get cargo monitor from main app
        if not self.main_app or not hasattr(self.main_app, 'cargo_monitor'):
            return
        
        cargo_monitor = self.main_app.cargo_monitor
        
        # Check if cargo is 100% full
        if cargo_monitor.max_cargo > 0:
            percentage = (cargo_monitor.current_cargo / cargo_monitor.max_cargo * 100)
            current_cargo = cargo_monitor.current_cargo
            
            if percentage >= 100:
                # Cargo is full - check if we have limpets vs minerals
                limpet_cargo = sum(qty for item, qty in cargo_monitor.cargo_items.items() 
                                  if "limpet" in item.lower())
                mineral_cargo = sum(qty for item, qty in cargo_monitor.cargo_items.items() 
                                   if "limpet" not in item.lower())
                
                if limpet_cargo > 0:
                    # We have limpets in cargo - don't prompt for session end
                    print(f"[CARGO FULL] Cargo full but contains {limpet_cargo}t limpets - no prompt needed")
                    return
                
                import time
                current_time = time.time()
                
                # Check if cargo amount changed (player jettisoned something)
                if hasattr(self, '_last_cargo_amount') and self._last_cargo_amount != current_cargo:
                    # Cargo changed - reset tracking
                    print(f"[CARGO FULL] Cargo changed from {self._last_cargo_amount} to {current_cargo}, resetting idle timer...")
                    self.cargo_full_start_time = current_time  # Restart timer
                    self.cargo_full_prompted = False
                    self._last_cargo_amount = current_cargo
                    return
                
                # Store current cargo amount for next check
                self._last_cargo_amount = current_cargo
                
                # Start tracking if not already
                if self.cargo_full_start_time is None:
                    self.cargo_full_start_time = current_time
                    self.cargo_full_prompted = False  # Reset prompt flag
                    print(f"[CARGO FULL] Cargo is 100% full with {mineral_cargo}t minerals - started tracking idle time...")
                    return
                
                # Check if 60 seconds have passed
                elapsed = current_time - self.cargo_full_start_time
                if elapsed >= CARGO_FULL_IDLE_SECS and not self.cargo_full_prompted:
                    # Set prompted flag BEFORE showing dialog to prevent re-entry race condition
                    self.cargo_full_prompted = True
                    # Show prompt (but don't auto-end in multi-session mode)
                    # Also check dialog guard to prevent showing while another modal is active
                    if not self.multi_session_mode and not self._dialog_in_progress:
                        self._prompt_end_session_cargo_full()
            else:
                # Cargo not full - reset tracking
                if self.cargo_full_start_time is not None:
                    print("[CARGO FULL] Cargo no longer full, resetting tracking...")
                self.cargo_full_start_time = None
                self.cargo_full_prompted = False
                self._last_cargo_amount = current_cargo

    def _prompt_end_session_cargo_full(self) -> None:
        """Show dialog prompting user to end session when cargo is full and idle"""
        # Guard against concurrent dialogs - prevents race condition freeze
        if self._dialog_in_progress:
            print("[CARGO FULL] Dialog already in progress, skipping prompt")
            return
        
        self._dialog_in_progress = True
        print("[CARGO FULL] Showing cargo full dialog (dialog guard set)")
        
        # Play discreet warning sound
        try:
            import winsound
            # Play Windows notification sound (SystemAsterisk is a gentle sound)
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception as e:
            log.warning(f"[DEBUG] Could not play warning sound: {e}")
        
        # Create a non-modal dialog that doesn't block TTS announcements
        import tkinter as tk
        from tkinter import ttk
        from config import load_theme
        from localization import t
        
        # Load theme colors
        theme = load_theme()
        if theme == "elite_orange":
            bg_color = "#000000"
            fg_color = "#ff8c00"
            btn_bg = "#1a1a1a"
            btn_fg = "#ff9900"
            btn_active_bg = "#2a2a2a"
            btn_active_fg = "#ffcc00"
            yes_btn_bg = "#2a3a1a"  # Darker green tint
            yes_btn_active = "#3a4a2a"
        else:
            bg_color = "#1e1e1e"
            fg_color = "#e0e0e0"
            btn_bg = "#2a3a4a"
            btn_fg = "#e0e0e0"
            btn_active_bg = "#3a4a5a"
            btn_active_fg = "#ffffff"
            yes_btn_bg = "#2a4a2a"
            yes_btn_active = "#3a5a3a"
        
        # Create toplevel window - use main_app as parent to ensure correct monitor
        parent_window = self.main_app if self.main_app else self.winfo_toplevel()
        dialog = tk.Toplevel(parent_window)
        dialog.withdraw()  # CRITICAL: Hide immediately to prevent blinking on wrong monitor
        self._cargo_full_dialog = dialog
        dialog.title(t('tooltips.cargo_full_title'))
        dialog.configure(bg=bg_color)
        dialog.resizable(False, False)
        # Don't use transient - it can cause dialog to hide behind parent
        # dialog.transient(self.winfo_toplevel())
        
        # Set app icon
        try:
            from app_utils import get_app_icon_path
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                dialog.iconbitmap(icon_path)
        except Exception as e:
            print(f"[DEBUG] Could not set dialog icon: {e}")
        
        # Main content frame
        msg_frame = tk.Frame(dialog, bg=bg_color, padx=20, pady=20)
        msg_frame.pack(fill="both", expand=True)
        
        # Message text with localization
        msg_line1 = t('tooltips.cargo_full_message').format(percent=100, seconds=CARGO_FULL_IDLE_SECS)
        msg_line2 = "\n" + t('tooltips.cargo_full_question')
        msg_line3 = "\n\n" + t('tooltips.cargo_full_warning')
        msg = msg_line1 + msg_line2 + msg_line3
        
        tk.Label(msg_frame, text=msg, bg=bg_color, fg=fg_color,
                font=scaled_font(10), justify="left", wraplength=400).pack()
        
        # Buttons frame
        btn_frame = tk.Frame(dialog, bg=bg_color)
        btn_frame.pack(pady=(0, 20))
        
        def on_yes():
            # Clear dialog guard FIRST before any other operations
            self._dialog_in_progress = False
            print("[CARGO FULL] User chose Yes - dialog guard cleared")
            # Release grab before destroying to prevent orphaned grab state
            try:
                dialog.grab_release()
            except:
                pass
            dialog.destroy()
            self._session_stop()
            self._set_status("Session ended (cargo full)")
        
        def on_no():
            # Clear dialog guard
            self._dialog_in_progress = False
            print("[CARGO FULL] User chose No - dialog guard cleared")
            # Release grab before destroying to prevent orphaned grab state
            try:
                dialog.grab_release()
            except:
                pass
            dialog.destroy()
        
        # Yes button
        tk.Button(btn_frame, text=t('tooltips.cargo_full_yes'), command=on_yes,
                 bg=yes_btn_bg, fg=btn_fg, font=scaled_font(9, "bold"),
                 padx=20, pady=8, cursor="hand2", relief="raised", bd=2,
                 activebackground=yes_btn_active, activeforeground=btn_active_fg).pack(side="left", padx=5)
        
        # No button  
        tk.Button(btn_frame, text=t('tooltips.cargo_full_no'), command=on_no,
                 bg=btn_bg, fg=btn_fg, font=scaled_font(9),
                 padx=20, pady=8, cursor="hand2", relief="raised", bd=2,
                 activebackground=btn_active_bg, activeforeground=btn_active_fg).pack(side="left", padx=5)
        
        # Handle dialog close (X button) - same as No
        dialog.protocol("WM_DELETE_WINDOW", on_no)
        
        # Center dialog on parent window (CRITICAL per DIALOG_GUIDELINES.md)
        dialog.update_idletasks()
        if self.main_app and hasattr(self.main_app, '_center_dialog_on_parent'):
            self.main_app._center_dialog_on_parent(dialog)
        else:
            # Fallback centering if main_app not available
            dialog_width = dialog.winfo_reqwidth()
            dialog_height = dialog.winfo_reqheight()
            if dialog_width < 50:
                dialog_width = 450
            if dialog_height < 50:
                dialog_height = 250
            
            try:
                # Use parent_window for centering (same as toplevel parent)
                parent_x = parent_window.winfo_x()
                parent_y = parent_window.winfo_y()
                parent_width = parent_window.winfo_width()
                parent_height = parent_window.winfo_height()
                
                x = parent_x + (parent_width - dialog_width) // 2
                y = parent_y + (parent_height - dialog_height) // 2
                dialog.geometry(f"{dialog_width}x{dialog_height}+{x}+{y}")
            except:
                # Final fallback
                screen_width = dialog.winfo_screenwidth()
                screen_height = dialog.winfo_screenheight()
                x = (screen_width - dialog_width) // 2
                y = (screen_height - dialog_height) // 2
                dialog.geometry(f"{dialog_width}x{dialog_height}+{x}+{y}")
        
        # Show dialog after centering (prevents blinking on wrong monitor)
        dialog.deiconify()
        
        # Set focus and modal behavior
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()
        try:
            dialog.grab_set()
        except:
            pass  # grab_set can fail if another grab is active
        
        # Keep dialog on top during wait
        def keep_on_top():
            try:
                if dialog.winfo_exists():
                    dialog.lift()
                    dialog.after(100, keep_on_top)
            except:
                pass
        dialog.after(100, keep_on_top)

    
    def _show_comment_dialog(self) -> str:
        """Show dialog to get session comment from user"""
        comment = self._show_custom_comment_dialog(
            t('dialogs.session_comment_title'),
            t('dialogs.session_comment_add'),
            "",
            use_textbox=True
        )
        return comment or ""
    
    def _show_custom_comment_dialog(self, title: str, prompt: str, initial_value: str = "", use_textbox: bool = False) -> str:
        """Show custom comment dialog with app logo"""
        import tkinter as tk
        from tkinter import ttk
        import os

        # Use main_app as parent to ensure dialog appears on correct monitor
        parent_window = self.main_app if self.main_app else self.winfo_toplevel()
        dialog = tk.Toplevel(parent_window)
        dialog.withdraw()  # Hide immediately to prevent blinking on wrong monitor
        dialog.title(title)
        dialog_height = 220 if use_textbox else 150
        dialog.geometry(f"400x{dialog_height}")
        dialog.resizable(False, False)
        dialog.configure(bg="#2d2d2d")
        
        # Set app icon
        try:
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                dialog.iconbitmap(icon_path)
            elif icon_path and icon_path.endswith('.png'):
                dialog.iconphoto(False, tk.PhotoImage(file=icon_path))
        except:
            pass  # Continue without icon if there's an issue
        
        # Position dialog centered on parent window
        parent_window.update_idletasks()
        dialog.update_idletasks()
        
        # Get parent window geometry
        parent_x = parent_window.winfo_x()
        parent_y = parent_window.winfo_y()
        parent_width = parent_window.winfo_width()
        parent_height = parent_window.winfo_height()
        
        # Get dialog dimensions
        dialog_width = 400  # Fixed from geometry setting

        # Calculate center position
        x = parent_x + (parent_width - dialog_width) // 2
        y = parent_y + (parent_height - dialog_height) // 2
        y = max(0, y)
        
        dialog.geometry(f"{dialog_width}x{dialog_height}+{x}+{y}")
        
        # Show dialog after centering, then set focus
        dialog.deiconify()
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()
        try:
            dialog.grab_set()
        except:
            pass
        
        result = [None]  # Use list to store result for closure
        
        # Create dialog content
        main_frame = ttk.Frame(dialog)
        main_frame.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Prompt label
        prompt_label = ttk.Label(main_frame, text=prompt, foreground="#ffffff", background="#2d2d2d")
        prompt_label.pack(pady=(0, 10))
        
        # Entry field - multi-line textbox or single-line entry
        if use_textbox:
            entry_field = tk.Text(main_frame, width=35, height=4, insertbackground="#ffffff")
            entry_field.pack(pady=(0, 10), fill="x")
            if initial_value:
                entry_field.insert("1.0", initial_value)
            entry_field.focus_set()
            entry_field.mark_set("insert", "end")
        else:
            entry_var = tk.StringVar(value=initial_value)
            entry_field = ttk.Entry(main_frame, textvariable=entry_var, width=50)
            entry_field.pack(pady=(0, 10), fill="x")
            entry_field.focus_set()
            entry_field.select_range(0, tk.END)

        # Button frame
        button_frame = ttk.Frame(main_frame)
        button_frame.pack(fill="x")

        def on_ok():
            if use_textbox:
                result[0] = entry_field.get("1.0", "end-1c").strip()
            else:
                result[0] = entry_var.get()
            dialog.destroy()
        
        def on_cancel():
            result[0] = None
            dialog.destroy()
        
        # OK button
        ok_button = tk.Button(button_frame, text="OK", command=on_ok,
                             bg="#444444", fg="#ffffff", 
                             activebackground="#555555", activeforeground="#ffffff",
                             relief="solid", bd=1, width=10)
        ok_button.pack(side="right", padx=(5, 0))
        
        # Cancel button
        cancel_button = tk.Button(button_frame, text="Cancel", command=on_cancel,
                                 bg="#444444", fg="#ffffff", 
                                 activebackground="#555555", activeforeground="#ffffff",
                                 relief="solid", bd=1, width=10)
        cancel_button.pack(side="right")
        
        # Bind Enter and Escape keys
        def on_enter(event):
            on_ok()
        
        def on_escape(event):
            on_cancel()
        
        dialog.bind('<Return>', on_enter)
        dialog.bind('<Escape>', on_escape)
        if use_textbox:
            # Let Enter insert a newline in the textbox instead of submitting
            entry_field.bind('<Return>', lambda event: "break")
        else:
            entry_field.bind('<Return>', on_enter)
        
        # Keep dialog on top while open
        def keep_on_top():
            try:
                if dialog.winfo_exists():
                    dialog.lift()
                    dialog.after(100, keep_on_top)
            except:
                pass
        dialog.after(100, keep_on_top)
        
        # Wait for dialog to close
        dialog.wait_window()
        
        return result[0]  # Return None if cancelled, actual value if OK
    
    def _session_stop(self, silent: bool = False) -> None:
        if not self.session_active or not self.session_start:
            return

        if silent:
            stale_dialog = getattr(self, '_cargo_full_dialog', None)
            if stale_dialog is not None:
                try:
                    stale_dialog.grab_release()
                    stale_dialog.destroy()
                except Exception:
                    pass
                self._cargo_full_dialog = None
                self._dialog_in_progress = False
            cm = getattr(self.main_app, 'cargo_monitor', None)
            live = cm.get_live_session_materials() if cm and hasattr(cm, 'get_live_session_materials') else {}
            if sum(live.values()) < 1:
                self._session_cancel()
                return

        # Ask about refinery materials first so Cancel can return to the running session untouched
        add_refinery = False
        if (not silent and self.main_app and hasattr(self.main_app, 'cargo_monitor')
                and not bool(self.multi_session_var.get())):
            from ui.dialogs import centered_yesno_dialog
            add_refinery = centered_yesno_dialog(
                self.main_app,
                t('dialogs.refinery_materials_title'),
                t('dialogs.refinery_materials_question'),
                allow_cancel=True
            )
            if add_refinery is None:
                return

        # Handle paused session - resume calculations
        if self.session_paused and self.session_pause_started:
            import datetime as dt
            self.session_paused_seconds += (dt.datetime.utcnow() - self.session_pause_started).total_seconds()
            self.session_paused = False
            self.session_pause_started = None

        active_hours = max(self._active_seconds() / 3600.0, 1e-9)

        # Save TPH and tons for each material before ending session
        self.last_session_data = {}
        if (self.main_app and hasattr(self.main_app, 'cargo_monitor') and 
            hasattr(self.main_app.cargo_monitor, 'get_live_session_materials')):
            live_materials = self.main_app.cargo_monitor.get_live_session_materials()
            for material, tons in live_materials.items():
                if tons > 0:
                    self.last_session_data[material] = {
                        'tons': tons,
                        'tph': tons / active_hours if active_hours > 0 else 0
                    }

        self.session_active = False
        
        # Reset cargo full tracking
        self.cargo_full_start_time = None
        self.cargo_full_prompted = False
        if hasattr(self, '_last_cargo_amount'):
            delattr(self, '_last_cargo_amount')
        
        # Stop mining analytics
        self.session_analytics.stop_session()
        
        # Wrap dialog section in try-except to ensure button states are always restored
        cargo_session_data = None
        session_comment = ""
        
        # Set dialog guard to prevent cargo full dialog from triggering during session end
        self._dialog_in_progress = True
        print("[SESSION STOP] Dialog guard set - preventing concurrent dialogs")
        
        try:
            # Ask if user wants to add refinery materials BEFORE ending session tracking
            # Skip for multi-session mode (refinery already captured after each transfer/sale)
            from tkinter import messagebox
            parent_window = self.main_app if self.main_app else self.winfo_toplevel()

            if add_refinery:
                try:
                    # Import here to avoid circular import
                    from ui.refinery_dialog import RefineryDialog
                    dialog = RefineryDialog(
                        parent=parent_window,
                        cargo_monitor=self.main_app.cargo_monitor,
                        current_cargo_items=self.main_app.cargo_monitor.cargo_items.copy()
                    )
                    refinery_result = dialog.show()
                    
                    if refinery_result:  # User added refinery contents
                        # Store refinery materials in cargo monitor for session tracking
                        if not hasattr(self.main_app.cargo_monitor, 'refinery_contents'):
                            self.main_app.cargo_monitor.refinery_contents = {}
                        for material_name, quantity in refinery_result.items():
                            if material_name in self.main_app.cargo_monitor.refinery_contents:
                                self.main_app.cargo_monitor.refinery_contents[material_name] += quantity
                            else:
                                self.main_app.cargo_monitor.refinery_contents[material_name] = quantity
                        
                        # DON'T add to cargo_items - refinery materials are tracked separately
                        # This prevents double-counting in end_session_tracking()
                        
                        # Trigger update callback to refresh integrated cargo display
                        if self.main_app.cargo_monitor.update_callback:
                            self.main_app.cargo_monitor.update_callback()
                        
                        print(f"Added refinery materials before session end: {refinery_result}")
                        
                except Exception as e:
                    log.error(f"Error showing refinery dialog: {e}")
            
            # Get cargo tracking data for material breakdown (NOW with refinery materials included)
            if self.main_app and hasattr(self.main_app, 'cargo_monitor'):
                cargo_session_data = self.main_app.cargo_monitor.end_session_tracking()
                
            # Ask if user wants to add a comment
            # Use main_app as parent to ensure dialog appears on correct monitor
            main_parent = self.main_app if self.main_app else self.winfo_toplevel()
            if silent or (cargo_session_data and cargo_session_data.get('total_tons_mined', 0) <= 0):
                pass
            elif centered_yesno_dialog(
                main_parent,
                t('dialogs.session_comment_title'),
                t('dialogs.session_comment_question')
            ):
                session_comment = self._show_comment_dialog()
            
            # NOTE: session_totals from MiningRefined events is NOT used for totals
            # We use cargo_session_data which compares actual cargo at end vs start
            # This ensures ejected materials don't count - only what you bring home matters
        
        except Exception as e:
            log.error(f"Error during session end dialogs: {e}")
            import traceback
            traceback.print_exc()
        
        finally:
            # ALWAYS clear dialog guard, even if there was an error
            self._dialog_in_progress = False
            print("[SESSION STOP] Dialog guard cleared in finally block")
        
        # ALWAYS restore button states, even if there was an error above
        self._set_status("Session ended.")
        
        self.start_btn.config(state="normal")
        self.pause_resume_btn.config(state="disabled", text=t('mining_session.pause'))
        self.stop_btn.config(state="disabled")
        self.cancel_btn.config(state="disabled")

        # Session summary (removed yield table functionality)
        lines = []
        # Calculate actual mined tons from CARGO data only (not MiningRefined events)
        # This ensures ejected materials don't count - only what you bring home matters
        
        if cargo_session_data and 'total_tons_mined' in cargo_session_data:
            total_tons = cargo_session_data['total_tons_mined']
            print(f"[SESSION] Total tons from cargo: {total_tons}t (cargo-based)")
        else:
            # Fallback if cargo tracking wasn't available
            total_tons = 0.0
            log.warning(f"[SESSION] Warning: No cargo_session_data available, total_tons = 0")

        # Generate lines using actual mined materials from cargo data
        if cargo_session_data and 'materials_mined' in cargo_session_data:
            materials_mined = cargo_session_data['materials_mined']
            for mat in sorted(materials_mined.keys(), key=str.casefold):
                tons = materials_mined[mat]
                tph = tons / active_hours
                lines.append(f"{mat} {tons:.0f}t ({tph:.2f} t/hr)")
        else:
            # No cargo data available - empty session
            log.warning(f"[SESSION] Warning: No materials_mined in cargo data")

        if cargo_session_data and total_tons <= 0:
            self._set_status("Session ended with nothing mined; no report saved.")
            self._set_pending_ring_finder_switch()
            return

        sysname = self.session_mining_system or self.session_system.get().strip() or self.last_system or "Unknown System"
        # Keep the mining system and body paired when the current location changes.
        body = self.session_mining_body or self.session_body.get().strip() or self.last_body or "Unknown Body"
        body = self._resolve_session_ring(sysname, body)
        self.session_mining_system, self.session_mining_body = sysname, body
        elapsed_txt = self.session_elapsed.get()
        
        # Determine session type for report
        is_multi_session = bool(self.multi_session_var.get())
        session_type_suffix = " (Multi-Session)" if is_multi_session else " (Single Session)"
        
        # Build header line with session type and ship line (ship name will be parsed from TXT for Reports tab)
        header = f"Session: {sysname} — {body} — {elapsed_txt} — Total {total_tons:.0f}t{session_type_suffix}"
        
        # Add ship name on second line if available
        ship_line = ""
        if hasattr(self, 'session_ship_name') and self.session_ship_name:
            ship_line = f"\nShip: {self.session_ship_name}"
            print(f"[DEBUG] Adding ship line to TXT: '{ship_line}'")
        else:
            print(f"[DEBUG] No ship name available. Has attr: {hasattr(self, 'session_ship_name')}, Value: {getattr(self, 'session_ship_name', 'N/A')}")
        
        # Build complete text with materials
        materials_text = "; ".join(lines) if lines else "No refined materials."
        file_text = header + ship_line + " | " + materials_text
        print(f"[DEBUG] Final TXT file_text: {file_text[:200]}...")
        self._write_var_text("miningSessionSummary", file_text)
        self._set_status("Mining session stopped and summary written.")

        # Save report file and auto-open it
        try:
            overall_tph = total_tons / active_hours if active_hours > 0 else 0.0
            
            # Generate timestamp for consistent naming between report and graphs
            import datetime as dt
            session_timestamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            
            report_path = self._save_session_report_with_timestamp(header, lines, overall_tph, cargo_session_data, session_comment, session_timestamp, active_minutes=active_hours * 60.0)
            
            # Update CSV index with new session data (pass timestamp for consistency)
            self._update_csv_with_session(sysname, body, elapsed_txt, total_tons, overall_tph, cargo_session_data, session_comment, session_timestamp)
            
            # Auto-save graphs if data exists
            if CHARTS_AVAILABLE and self.charts_panel:
                try:
                    self.charts_panel.auto_save_graphs(
                        session_system=sysname, 
                        session_body=body,
                        session_timestamp=session_timestamp
                    )
                except Exception as graph_error:
                    log.warning(f"Warning: Could not auto-save graphs: {graph_error}")
            
            # Refresh saved-session views once.
            try:
                self._refresh_reports_tab()  # Always refresh the main reports tab
                # Refresh statistics after session completion
                self._refresh_session_statistics()
            except Exception as window_error:
                pass  # Silently handle refresh errors
            
            # Set pending switch to Ring Finder (will trigger on next supercruise/FSD jump)
            self._set_pending_ring_finder_switch()
            
        except Exception as e:
            log.error("Report save/open failed: %s", e)
            messagebox.showerror("Error", f"Report save/open failed: {e}")

    def _toggle_pause_resume(self) -> None:
        """Toggle between pause and resume states"""
        if not self.session_active:
            return
            
        if self.session_paused:
            # Currently paused, so resume
            if self.session_pause_started:
                self.session_paused_seconds += (dt.datetime.utcnow() - self.session_pause_started).total_seconds()
            self.session_paused = False
            self.session_pause_started = None
            self.pause_resume_btn.config(text=t('mining_session.pause'))
            self._set_status("Session resumed.")
        else:
            # Currently running, so pause
            self.session_paused = True
            self.session_pause_started = dt.datetime.utcnow()
            self.pause_resume_btn.config(text=t('mining_session.resume'))
            self._set_status("Session paused.")
            self._blink_resume_btn(True)

    def _blink_resume_btn(self, on: bool) -> None:
        """Blink the RESUME button until the session is resumed, stopped or cancelled"""
        if not (self.session_active and self.session_paused):
            self.pause_resume_btn.config(bg="#5a4a2a", activebackground="#6a5a3a")
            return
        self.pause_resume_btn.config(bg="#d08a00" if on else "#5a4a2a")
        self.after(600, lambda: self._blink_resume_btn(not on))

    def _session_cancel(self) -> None:
        """Cancel the current session without saving any data"""
        if not self.session_active:
            return

        # Reset session state
        self.session_active = False
        self.session_paused = False
        self.session_start = None
        self.session_pause_started = None
        self.session_paused_seconds = 0.0
        self.session_totals = {}
        self.session_elapsed.set("00:00:00")
        self.live_tph_var.set("")

        # Reset button states
        self.start_btn.config(state="normal")
        self.pause_resume_btn.config(state="disabled", text=t('mining_session.pause'))
        self.stop_btn.config(state="disabled")
        self.cancel_btn.config(state="disabled")

        self._set_status("Session cancelled.")
    
    # --- VA file write ---
    def _write_var_text(self, base_without_txt: str, text: str) -> None:
        path = os.path.join(self.vars_dir, base_without_txt + ".txt")
        try:
            _atomic_write_text(path, text)
        except Exception as e:
            log.error("Write failed for %s: %s", path, e)

    # --- Mining Bookmarks System ---
    def _load_bookmarks(self) -> None:
        """Load bookmarks from JSON file"""
        try:
            if os.path.exists(self.bookmarks_file):
                with open(self.bookmarks_file, 'r', encoding='utf-8') as f:
                    self.bookmarks_data = json.load(f)
            else:
                self.bookmarks_data = []
        except Exception as e:
            log.error(f"Error loading bookmarks: {e}")
            self.bookmarks_data = []

    def _save_bookmarks(self, bookmarks=None) -> bool:
        temp_path = None
        try:
            folder = os.path.dirname(self.bookmarks_file) or '.'
            os.makedirs(folder, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=folder,
                                             delete=False) as f:
                temp_path = f.name
                json.dump(self.bookmarks_data if bookmarks is None else bookmarks,
                          f, indent=2, ensure_ascii=False)
            os.replace(temp_path, self.bookmarks_file)
            return True
        except Exception as e:
            log.exception("Error saving bookmarks")
            centered_message(self.winfo_toplevel(), t('dialogs.error'),
                             t('bookmarks.save_failed').format(error=e), icon='error')
            return False
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    log.warning("Could not remove temporary bookmarks file: %s", temp_path)

    def _bookmark_location_key(self, system, body):
        from user_database import UserDatabase
        system = ' '.join(system.split())
        body = UserDatabase._normalize_body_name(' '.join(body.split()), system)
        return system.casefold(), body.casefold()

    def _find_bookmark(self, system, body, exclude=None):
        key = self._bookmark_location_key(system, body)
        for index, bookmark in enumerate(self.bookmarks_data):
            if index != exclude and self._bookmark_location_key(bookmark.get('system', ''), bookmark.get('body', '')) == key:
                return index
        return None

    def _bookmark_ring_type(self, value):
        aliases = {'metallisch': 'Metallic', 'felsig': 'Rocky', 'eisig': 'Icy', 'metallreich': 'Metal Rich'}
        aliases.update({value.casefold(): value for value in ('Metallic', 'Rocky', 'Icy', 'Metal Rich')})
        return aliases.get(value.strip().casefold(), value.strip())

    def _bookmark_material_key(self, value):
        canonical = JournalParser.normalize_material_name(to_english(value).replace('-', ' '))
        return get_abbr(canonical).casefold()

    @staticmethod
    def _canonical_material_name(value):
        """Map any saved spelling (old abbreviations, other languages) to the English key.
        Unknown names pass through unchanged, unlike normalize_material_name's capitalize()."""
        english = to_english(value.strip())
        name_map = JournalParser.MATERIAL_NAME_MAP
        for candidate in (english, english.replace('-', ' ')):
            canonical = name_map.get(candidate) or name_map.get(candidate.lower())
            if canonical:
                return canonical
        return english

    def _bookmark_materials_display(self, materials):
        names = []
        for name in materials.split(','):
            if not name.strip():
                continue
            canonical = self._canonical_material_name(name)
            names.append(get_abbr(canonical) if canonical == 'Low Temperature Diamonds' else get_material(canonical))
        return ', '.join(names)

    def _bookmark_yield(self, bookmark, mineral=''):
        value = bookmark.get('avg_yield', '')
        if mineral:
            value = next((rate for name, rate in bookmark.get('mineral_tph', {}).items()
                          if self._bookmark_material_key(name) == self._bookmark_material_key(mineral)), None)
        try:
            import math
            value = float(str(value).replace(' T/hr', '').replace(',', '').strip())
            return value if math.isfinite(value) else None
        except (ValueError, TypeError):
            return None

    def _bookmark_screenshot_folder(self, bookmark):
        from path_utils import get_bookmark_screenshots_dir
        folder = bookmark.get('screenshot_folder') or re.sub(r'[\\/:*?"<>|]', '_',
                     f"{bookmark.get('system', '')}_{bookmark.get('body', '')}")
        return os.path.join(get_bookmark_screenshots_dir(), folder)

    def _bookmark_screenshot_paths(self, bookmark):
        folder = self._bookmark_screenshot_folder(bookmark)
        return [os.path.join(folder, name) for name in bookmark.get('screenshots', [])]

    def _cleanup_bookmark_screenshots(self, paths):
        referenced = {os.path.normcase(os.path.abspath(path)) for bookmark in self.bookmarks_data
                      for path in self._bookmark_screenshot_paths(bookmark)}
        for path in set(paths):
            if os.path.normcase(os.path.abspath(path)) in referenced:
                continue
            try:
                if os.path.isfile(path):
                    os.remove(path)
                folder = os.path.dirname(path)
                if os.path.isdir(folder) and not os.listdir(folder):
                    os.rmdir(folder)
            except OSError:
                log.exception("Could not remove bookmark screenshot: %s", path)

    def _commit_bookmark(self, bookmark, bookmark_index, screenshots):
        import shutil
        import uuid
        previous = self.bookmarks_data[bookmark_index] if bookmark_index is not None else None
        conflict = self._find_bookmark(bookmark['system'], bookmark['body'], exclude=bookmark_index)
        if conflict is not None and (previous is None or
                self._bookmark_location_key(previous['system'], previous['body']) !=
                self._bookmark_location_key(bookmark['system'], bookmark['body'])):
            centered_message(self.winfo_toplevel(), t('dialogs.error'), t('bookmarks.location_exists'), icon='error')
            return False
        bookmark = dict(bookmark)
        bookmark['screenshot_folder'] = (os.path.basename(self._bookmark_screenshot_folder(previous))
                                         if previous else uuid.uuid4().hex)
        folder = self._bookmark_screenshot_folder(bookmark)
        copied = []
        filenames = []
        try:
            reserved = {entry['filename'].casefold() for entry in screenshots}
            for entry in screenshots:
                name = entry['filename']
                if entry['is_pending_add']:
                    os.makedirs(folder, exist_ok=True)
                    base, ext = os.path.splitext(name)
                    counter = 1
                    while os.path.exists(os.path.join(folder, name)) or name.casefold() in {n.casefold() for n in filenames}:
                        name = f"{base}_{counter}{ext}"
                        counter += 1
                        while name.casefold() in reserved:
                            name = f"{base}_{counter}{ext}"
                            counter += 1
                    dest = os.path.join(folder, name)
                    copied.append(dest)
                    shutil.copy2(entry['path'], dest)
                filenames.append(name)
            bookmark['screenshots'] = filenames
            updated = list(self.bookmarks_data)
            if bookmark_index is None:
                updated.append(bookmark)
            else:
                updated[bookmark_index] = bookmark
            if not self._save_bookmarks(updated):
                self._cleanup_bookmark_screenshots(copied)
                return False
        except Exception as e:
            self._cleanup_bookmark_screenshots(copied)
            log.exception("Could not save bookmark screenshots")
            centered_message(self.winfo_toplevel(), t('dialogs.error'),
                             t('bookmarks.save_failed').format(error=e), icon='error')
            return False
        self.bookmarks_data = updated
        if previous:
            self._cleanup_bookmark_screenshots(self._bookmark_screenshot_paths(previous))
        return True

    def _create_bookmarks_panel(self, parent: ttk.Widget) -> None:
        """Create the bookmarks panel interface"""
        from config import load_theme
        _bm_theme = load_theme()
        _bm_modern = _bm_theme in ("modern", "modern_slate", "modern_orange")
        table_row = 3 if _bm_modern else 2
        # Create main frame with proper grid configuration
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)

        main_frame = ttk.Frame(parent)
        main_frame.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(0, weight=0)  # Title row
        main_frame.rowconfigure(1, weight=0)  # Filter frame
        main_frame.rowconfigure(table_row, weight=1)  # Treeview
        main_frame.rowconfigure(table_row + 1, weight=0)  # Horizontal scrollbar
        main_frame.rowconfigure(table_row + 2, weight=0)  # Buttons

        # Title row with help link
        title_row = ttk.Frame(main_frame)
        title_row.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 5))
        ttk.Label(title_row, text=t('bookmarks.title'), font=scaled_font(9, "bold")).pack(side="left")
        from ui.help_link import create_help_link
        create_help_link(title_row, "bookmarks", t('bookmarks.help_tooltip'), self.ToolTip).pack(side="left", padx=(6, 0))

        # Filter frame
        filter_frame = ttk.Frame(main_frame)
        filter_frame.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 4) if _bm_modern else (0, 24))
        
        ttk.Label(filter_frame, text=t('bookmarks.filter')).pack(side="left", padx=(0, 5))
        
        # Build localized filter options with internal keys
        self._bookmark_filter_options = [
            ("all_locations", t('bookmarks.all_locations')),
            ("high_yield", t('bookmarks.high_yield')),
            ("medium_yield", t('bookmarks.medium_yield')),
            ("low_yield", t('bookmarks.low_yield')),
            ("recent", t('bookmarks.recent')),
            ("visited_recent", t('bookmarks.visited_recent')),
            ("hotspot_locations", t('bookmarks.hotspot_locations')),
            ("no_overlap", t('bookmarks.no_overlap')),
            ("overlap_2x", t('bookmarks.overlap_2x')),
            ("overlap_3x", t('bookmarks.overlap_3x')),
        ]
        self._bookmark_filter_display_to_key = {display: key for key, display in self._bookmark_filter_options}
        bookmark_filter_display_values = [display for key, display in self._bookmark_filter_options]
        
        self.bookmark_filter_var = tk.StringVar(value=t('bookmarks.all_locations'))
        filter_combo = ttk.Combobox(filter_frame, textvariable=self.bookmark_filter_var, 
                                   values=bookmark_filter_display_values, 
                                   state="readonly", width=28)
        filter_combo.pack(side="left", padx=(0, 10))
        filter_combo.bind("<<ComboboxSelected>>", self._on_bookmark_filter_changed)
        filter_combo.bind("<<ComboboxSelected>>", lambda e: e.widget.selection_clear(), add='+')
        
        # Mineral filter
        from core.constants import MINING_COMMODITY_ORDER
        ttk.Label(filter_frame, text=t('bookmarks.mineral')).pack(side="left", padx=(10, 5))
        self.bookmark_mineral_var = tk.StringVar(value=t('bookmarks.all_minerals'))
        mineral_combo = ttk.Combobox(filter_frame, textvariable=self.bookmark_mineral_var,
                                     values=[t('bookmarks.all_minerals')] + [self._bookmark_materials_display(m) for m in MINING_COMMODITY_ORDER],
                                     state="readonly", width=16)
        mineral_combo.pack(side="left", padx=(0, 10))
        mineral_combo.bind("<<ComboboxSelected>>", self._on_bookmark_filter_changed)
        mineral_combo.bind("<<ComboboxSelected>>", lambda e: e.widget.selection_clear(), add='+')

        # Ring type filter
        ttk.Label(filter_frame, text=t('bookmarks.type')).pack(side="left", padx=(10, 5))
        self.bookmark_ring_type_var = tk.StringVar(value=t('bookmarks.all_types'))
        ring_type_combo = ttk.Combobox(filter_frame, textvariable=self.bookmark_ring_type_var,
                                       values=[t('bookmarks.all_types')] + [t('ring_finder.' + key) for key in ('metallic', 'icy', 'rocky', 'metal_rich')],
                                       state="readonly", width=12)
        ring_type_combo.pack(side="left", padx=(0, 10))
        ring_type_combo.bind("<<ComboboxSelected>>", self._on_bookmark_filter_changed)
        ring_type_combo.bind("<<ComboboxSelected>>", lambda e: e.widget.selection_clear(), add='+')

        # Search box
        ttk.Label(filter_frame, text=t('bookmarks.search')).pack(side="left", padx=(10, 5))
        self.bookmark_search_var = tk.StringVar()
        search_entry = ttk.Entry(filter_frame, textvariable=self.bookmark_search_var, width=20)
        search_entry.pack(side="left", padx=(0, 5))
        search_entry.bind("<KeyRelease>", self._on_bookmark_search_changed)
        search_entry.bind("<FocusOut>", lambda e: e.widget.selection_clear())
        
        columns_parent = filter_frame
        if _bm_modern:
            columns_parent = ttk.Frame(main_frame)
            columns_parent.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 5))
        self._cv_add_columns_button(columns_parent, 'bookmarks')

        self.ToolTip(filter_combo, t('tooltips.bookmark_filter'))
        self.ToolTip(search_entry, t('tooltips.bookmark_search'))

        # Configure Bookmarks Treeview style (theme-aware)
        style = ttk.Style()
        
        if _bm_theme == "elite_orange":
            _bm_bg = "#1e1e1e"
            _bm_fg = "#ff8c00"
            _bm_hdr = "#1a1a1a"
            _bm_sel_bg = "#ff6600"
            _bm_sel_fg = "#000000"
            _bm_alt = "#252525"
        else:
            _bm_bg = "#1e1e1e"
            _bm_fg = "#e6e6e6"
            _bm_hdr = "#2a2a2a"
            _bm_sel_bg = "#0078d7"
            _bm_sel_fg = "#ffffff"
            _bm_alt = "#282828"
        
        style.configure("Bookmarks.Treeview",
                       rowheight=scaled_px(25),
                       borderwidth=1,
                       relief="solid",
                       bordercolor="#333333",
                       background=_bm_bg,
                       foreground=_bm_fg,
                       fieldbackground=_bm_bg)
        style.configure("Bookmarks.Treeview.Heading",
                       borderwidth=1,
                       relief="groove",
                       background=_bm_hdr,
                       foreground=_bm_fg,
                       padding=[5, 5],
                       anchor="w")
        style.map("Bookmarks.Treeview",
                 background=[('selected', _bm_sel_bg)],
                 foreground=[('selected', _bm_sel_fg)])
        
        style.layout("Bookmarks.Treeview.Heading", [
            ('Treeheading.cell', {'sticky': 'nswe'}),
            ('Treeheading.border', {'sticky':'nswe', 'children': [
                ('Treeheading.padding', {'sticky':'nswe', 'children': [
                    ('Treeheading.image', {'side':'right', 'sticky':''}),
                    ('Treeheading.text', {'sticky':'we'})
                ]})
            ]})
        ])

        # Create wrapper frame for bordered table
        tree_frame_bookmarks = ttk.Frame(main_frame, relief="solid", borderwidth=1)
        tree_frame_bookmarks.grid(row=table_row, column=0, sticky="nsew")
        tree_frame_bookmarks.grid_columnconfigure(0, weight=1)
        tree_frame_bookmarks.grid_rowconfigure(0, weight=1)

        # Create bookmarks treeview with multiple selection enabled
        self.bookmarks_tree = StripedTreeview(tree_frame_bookmarks, columns=("last_visited", "last_mined", "system", "body", "distance", "sol_dist", "hotspot", "reserve", "density", "materials", "avg_yield", "overlap", "res_site", "visits", "rating", "notes"), show="headings", height=16, selectmode="extended", style="Bookmarks.Treeview")
        self.bookmarks_tree.grid(row=0, column=0, sticky="nsew")
        
        # Configure row tags for alternating colors (theme-aware)
        self.bookmarks_tree.tag_configure('oddrow', background=_bm_bg, foreground=_bm_fg)
        self.bookmarks_tree.tag_configure('evenrow', background=_bm_alt, foreground=_bm_fg)
        
        # Force focus to ensure selection behavior works properly
        self.bookmarks_tree.focus_set()
        
        # Configure column headings
        self.bookmarks_tree.heading("last_visited", text=t('bookmarks.last_visited'), anchor="w")
        self.bookmarks_tree.heading("last_mined", text=t('bookmarks.last_mined'), anchor="w")
        self.bookmarks_tree.heading("system", text=t('bookmarks.system'), anchor="w")
        self.bookmarks_tree.heading("body", text=t('bookmarks.location'), anchor="w")
        self.bookmarks_tree.heading("distance", text=t('bookmarks.distance'), anchor="w")
        self.bookmarks_tree.heading("sol_dist", text=t('bookmarks.sol_distance'), anchor="w")
        self.bookmarks_tree.heading("hotspot", text=t('bookmarks.type'), anchor="w")
        self.bookmarks_tree.heading("reserve", text=t('bookmarks.reserve'), anchor="w")
        self.bookmarks_tree.heading("density", text=t('ring_finder.col_density'), anchor="w")
        self.bookmarks_tree.heading("visits", text=t('bookmarks.visits'), anchor="w")
        self.bookmarks_tree.heading("materials", text=t('bookmarks.minerals_found'), anchor="w")
        self.bookmarks_tree.heading("avg_yield", text=t('bookmarks.avg_yield'), anchor="w")
        self.bookmarks_tree.heading("overlap", text=t('bookmarks.overlap'), anchor="w")
        self.bookmarks_tree.heading("res_site", text=t('bookmarks.res_site'), anchor="w")
        self.bookmarks_tree.heading("rating", text=t('bookmarks.rating'), anchor="w")
        self.bookmarks_tree.heading("notes", text=t('bookmarks.notes'), anchor="w")
        
        from ui.tooltip import add_header_tooltips
        add_header_tooltips(self.bookmarks_tree, lambda col: t('tooltips.bookmark_avg_yield') if col == 'avg_yield' else '')

        # Configure column widths

        # minwidth is derived from the actual rendered header text width (at the
        # scaled heading font) rather than a fixed guess, so headers can never be
        # squeezed below what their own label needs, at any UI scale or language.
        import tkinter.font as _tkfont
        _bm_heading_font = _tkfont.Font(font=scaled_font(9, "bold"))
        _bm_base_widths = {"last_visited": 100, "last_mined": 100, "system": 180, "body": 120, "distance": 90, "sol_dist": 90,
                        "hotspot": 100, "reserve": 80, "density": 90,
                        "materials": 200, "avg_yield": 80, "overlap": 80, "res_site": 80, "visits": 60,
                        "rating": 70, "notes": 60}
        _bm_header_pad = scaled_px(24)  # header cell padding + sort-arrow space

        def _bm_min_for(col_name):
            header_text = self.bookmarks_tree.heading(col_name, "text")
            text_width = _bm_heading_font.measure(header_text) + _bm_header_pad
            return max(text_width, scaled_px(50))

        _bm_minwidths = {col: _bm_min_for(col) for col in _bm_base_widths}

        for col_name, base_width in _bm_base_widths.items():
            self.bookmarks_tree.column(col_name, width=max(scaled_px(base_width), _bm_minwidths[col_name]),
                                   minwidth=_bm_minwidths[col_name], stretch=False,
                                   anchor="w")

        # Setup column visibility for bookmarks
        self.setup_column_visibility(
            tree=self.bookmarks_tree,
            columns=("last_visited", "last_mined", "system", "body", "distance", "sol_dist", "hotspot", "reserve", "density", "materials", "avg_yield", "overlap", "res_site", "visits", "rating", "notes"),
            default_widths={col: max(scaled_px(w), _bm_minwidths[col]) for col, w in _bm_base_widths.items()},
            config_key='bookmarks',
            use_displaycolumns=True,
            allow_reorder=True
        )

        # Load saved column widths from config — but never let an old (pre-scale)
        # saved width sit below the current scaled minwidth, or headers get squeezed.
        try:
            from config import load_bookmarks_column_widths
            saved_widths = load_bookmarks_column_widths()
            if saved_widths:
                for col_name, width in saved_widths.items():
                    try:
                        current_minwidth = self.bookmarks_tree.column(col_name, "minwidth")
                        self.bookmarks_tree.column(col_name, width=max(width, current_minwidth))
                    except:
                        pass
        except Exception as e:
            print(f"[DEBUG] Could not load Bookmarks column widths: {e}")

        # Bind column resize event to save widths
        def save_bookmarks_widths(event=None):
            if not getattr(self, '_bookmark_resizing', False):
                return
            self._bookmark_resizing = False
            try:
                from config import save_bookmarks_column_widths
                widths = {}
                for col in ["last_visited", "last_mined", "system", "body", "distance", "sol_dist", "hotspot", "reserve", "density", "materials", "avg_yield", "overlap", "res_site", "visits", "rating", "notes"]:
                    try:
                        widths[col] = self.bookmarks_tree.column(col, "width")
                    except:
                        pass
                save_bookmarks_column_widths(widths)
            except Exception as e:
                print(f"[DEBUG] Could not save Bookmarks column widths: {e}")
        
        self.bookmarks_tree.bind("<ButtonRelease-1>", save_bookmarks_widths)
        # Deselect when clicking empty space
        self.bookmarks_tree.bind("<Button-1>", lambda e: self._deselect_on_empty_click(e, self.bookmarks_tree))

        # Add vertical scrollbar
        v_scrollbar = ttk.Scrollbar(tree_frame_bookmarks, orient="vertical", command=self.bookmarks_tree.yview)
        v_scrollbar.grid(row=0, column=1, sticky="ns")
        self.bookmarks_tree.configure(yscrollcommand=v_scrollbar.set)

        # Add horizontal scrollbar
        h_scrollbar = ttk.Scrollbar(main_frame, orient="horizontal", command=self.bookmarks_tree.xview)
        h_scrollbar.grid(row=table_row + 1, column=0, sticky="ew")
        self.bookmarks_tree.configure(xscrollcommand=h_scrollbar.set)

        # Add sorting functionality — persist sort state so refreshes re-apply it
        if not hasattr(self, '_bookmark_sort_dirs'):
            self._bookmark_sort_dirs = {}
        if not hasattr(self, '_bookmark_sort_col'):
            self._bookmark_sort_col = None
        for col in self.bookmarks_tree['columns']:
            self.bookmarks_tree.heading(col, command=lambda c=col: self._sort_bookmarks(c))

        # Buttons frame
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=table_row + 2, column=0, columnspan=2, pady=(8, 0), sticky="ew")
        
        # Add Bookmark button
        add_btn = tk.Button(button_frame, text=t('bookmarks.add_bookmark'), 
                           command=self._add_bookmark_dialog, 
                           bg="#2a5a2a", fg="#ffffff", 
                           activebackground="#3a6a3a", activeforeground="#ffffff",
                           relief="solid", bd=1, cursor="hand2", pady=3,
                           highlightbackground="#1a3a1a", highlightcolor="#1a3a1a")
        add_btn.pack(side="left", padx=(0, 6))
        self.ToolTip(add_btn, t('tooltips.add_bookmark'))
        
        # Edit Bookmark button
        edit_btn = tk.Button(button_frame, text=t('bookmarks.edit_bookmark'), 
                            command=self._edit_bookmark_dialog, 
                            bg="#4a4a2a", fg="#ffffff",
                            activebackground="#5a5a3a", activeforeground="#ffffff",
                            relief="solid", bd=1, cursor="hand2", pady=3,
                            highlightbackground="#2a2a1a", highlightcolor="#2a2a1a")
        edit_btn.pack(side="left", padx=(0, 6))
        self.ToolTip(edit_btn, t('tooltips.edit_bookmark'))
        
        # Delete Bookmark button
        delete_btn = tk.Button(button_frame, text=t('bookmarks.delete_bookmark'), 
                              command=self._delete_bookmark, 
                              bg="#5a2a2a", fg="#ffffff", 
                              activebackground="#6a3a3a", activeforeground="#ffffff",
                              relief="solid", bd=1, cursor="hand2", pady=3,
                              highlightbackground="#3a1a1a", highlightcolor="#3a1a1a")
        delete_btn.pack(side="left", padx=(0, 6))
        self.ToolTip(delete_btn, t('tooltips.delete_bookmark'))

        # Double-click to edit
        self.bookmarks_tree.bind("<Double-1>", self._on_bookmark_double_click)
        
        # Single-click handler for Notes column
        self.bookmarks_tree.bind("<Button-1>", self._on_bookmark_single_click, add="+")

        # Hover tooltip showing the note text
        from ui.cell_tooltip import attach_cell_tooltip
        attach_cell_tooltip(self.bookmarks_tree, "notes", self._bookmark_note_text)
        
        # Right-click context menu
        self._setup_bookmark_context_menu()
        
        # Load and display bookmarks
        self._sync_bookmark_last_mined()
        self._refresh_bookmarks()

    def _on_bookmark_filter_changed(self, event=None) -> None:
        self._refresh_bookmarks(reuse_derived=True)

    def _on_bookmark_search_changed(self, event=None) -> None:
        pending = getattr(self, '_bookmark_search_after', None)
        if pending:
            self.after_cancel(pending)
        def refresh():
            self._bookmark_search_after = None
            self._refresh_bookmarks(reuse_derived=True)
        self._bookmark_search_after = self.after(200, refresh)

    def _sort_bookmarks(self, col, toggle=True):
        reverse = self._bookmark_sort_dirs.get(col, False)
        if not toggle:
            reverse = not reverse
        def sort_key(item):
            value = self.bookmarks_tree.set(item, col)
            if col in ('last_mined', 'last_visited'):
                try:
                    return dt.datetime.strptime(value, '%Y-%m-%d')
                except ValueError:
                    return dt.datetime.min
            if col in ('avg_yield', 'distance', 'sol_dist', 'visits'):
                try:
                    return float(str(value).replace(' T/hr', '').replace(',', '').strip())
                except (ValueError, TypeError):
                    return float('-inf')
            return str(value).casefold()
        items = sorted(self.bookmarks_tree.get_children(''), key=sort_key, reverse=reverse)
        for index, item in enumerate(items):
            self.bookmarks_tree.move(item, '', index)
            self.bookmarks_tree.item(item, tags=('evenrow' if index % 2 == 0 else 'oddrow',))
        if toggle:
            self._bookmark_sort_dirs[col] = not reverse
        self._bookmark_sort_col = col
        from ui.sort_indicator import apply_sort_arrow
        apply_sort_arrow(self.bookmarks_tree, col, reverse)

    def _sync_bookmark_last_mined(self) -> None:
        """Advance each bookmark's Last Mined to its newest mining report date."""
        try:
            systems = list({b.get('system', '') for b in self.bookmarks_data if b.get('system')})
            lookup = self.get_last_mined_lookup(systems)
            if not lookup:
                return
            latest = {}
            for (system, body), (_display, ts_raw) in lookup.items():
                stamp = session_date(ts_raw)
                if stamp:
                    key = self._bookmark_location_key(system, body)
                    latest[key] = max(latest.get(key, ''), stamp.astimezone().strftime('%Y-%m-%d'))
            updated = [dict(bookmark) for bookmark in self.bookmarks_data]
            changed = False
            for bookmark in updated:
                report_date = latest.get(self._bookmark_location_key(bookmark.get('system', ''), bookmark.get('body', '')))
                if report_date and report_date > bookmark.get('last_mined', ''):
                    bookmark['last_mined'] = report_date
                    changed = True
            if changed and self._save_bookmarks(updated):
                self.bookmarks_data = updated
        except Exception as e:
            log.error(f"Bookmark last-mined sync failed: {e}")

    def _refresh_bookmarks(self, reuse_derived=False) -> None:
        """Refresh the bookmarks display with current filter/search"""
        pending = getattr(self, '_bookmark_search_after', None)
        if pending:
            self.after_cancel(pending)
            self._bookmark_search_after = None
        # Clear existing items
        for item in self.bookmarks_tree.get_children():
            self.bookmarks_tree.delete(item)
        
        # Get filter and search values
        filter_display = self.bookmark_filter_var.get() if hasattr(self, 'bookmark_filter_var') else t('bookmarks.all_locations')
        # Convert display value to internal key for filter logic
        filter_value = self._bookmark_filter_display_to_key.get(filter_display, "all_locations") if hasattr(self, '_bookmark_filter_display_to_key') else "all_locations"
        search_text = self.bookmark_search_var.get().lower() if hasattr(self, 'bookmark_search_var') else ""
        mineral_sel = self.bookmark_mineral_var.get() if hasattr(self, 'bookmark_mineral_var') else ""
        mineral_filter = "" if mineral_sel == t('bookmarks.all_minerals') else self._canonical_material_name(mineral_sel)

        yield_header = t('bookmarks.avg_yield_mineral').format(mineral=mineral_sel) if mineral_filter else t('bookmarks.avg_yield_best')
        self.bookmarks_tree.heading("avg_yield", text=yield_header)
        import tkinter.font as _tkfont
        yield_header_width = _tkfont.Font(font=scaled_font(9, "bold")).measure(yield_header) + scaled_px(24)
        self.bookmarks_tree.column("avg_yield", minwidth=yield_header_width,
                                   width=max(self.bookmarks_tree.column("avg_yield", "width"), yield_header_width))

        ring_type_sel = self.bookmark_ring_type_var.get() if hasattr(self, 'bookmark_ring_type_var') else ""
        ring_type_filter = "" if ring_type_sel == t('bookmarks.all_types') else self._bookmark_ring_type(ring_type_sel)

        from ring_finder import translate_reserve_level, translate_ring_type
        user_db = getattr(getattr(self.main_app, 'cargo_monitor', None), 'user_db', None)
        ring_finder = getattr(self.main_app, 'ring_finder', None)
        bookmark_systems = sorted({b.get('system', '') for b in self.bookmarks_data if b.get('system')})
        current_system = self.main_app.get_current_system()
        cache_key = (tuple(bookmark_systems), current_system)
        cached = getattr(self, '_bookmark_derived', None) if reuse_derived else None
        if cached and cached[0] == cache_key:
            last_visit_dates, visit_counts, density_lookup, reserves, system_coords, current_coords = cached[1]
        else:
            last_visit_dates, visit_counts, density_lookup, reserves, system_coords, current_coords = {}, {}, {}, {}, {}, None
            if user_db:
                last_visit_dates = user_db.bulk_get_last_visit_dates(bookmark_systems)
                visit_counts = user_db.bulk_get_visit_counts(bookmark_systems)
                density_lookup = user_db.bulk_get_ring_density_for_rings(bookmark_systems)
                reserves = user_db.bulk_get_reserve_levels_for_rings(bookmark_systems)
            if ring_finder:
                def coords(system_name):
                    value = ring_finder.systems_data.get(system_name.lower()) or ring_finder._get_system_coords_from_galaxy_db(system_name)
                    if not value and user_db:
                        visited = user_db._get_coordinates_from_visited_systems(system_name)
                        value = dict(zip(('x', 'y', 'z'), visited)) if visited else None
                    return value
                system_coords = {name: coords(name) for name in bookmark_systems}
                current_coords = system_coords[current_system] if current_system in system_coords else (coords(current_system) if current_system else None)
            self._bookmark_derived = (cache_key, (last_visit_dates, visit_counts, density_lookup, reserves, system_coords, current_coords))

        row_index = 0
        for bookmark_index, bookmark in enumerate(self.bookmarks_data):
            yield_value = self._bookmark_yield(bookmark, mineral_filter)
            if filter_value in ('high_yield', 'medium_yield', 'low_yield'):
                if yield_value is None:
                    continue
                if filter_value == 'high_yield' and yield_value < 1000:
                    continue
                if filter_value == 'medium_yield' and not 500 <= yield_value < 1000:
                    continue
                if filter_value == 'low_yield' and not 100 <= yield_value < 500:
                    continue
            elif filter_value == "recent":
                last_mined = bookmark.get('last_mined', '')
                if last_mined:
                    try:
                        mined_date = dt.datetime.strptime(last_mined, '%Y-%m-%d')
                        days_ago = (dt.datetime.now() - mined_date).days
                        if days_ago > 30:
                            continue
                    except:
                        continue
                else:
                    continue
            elif filter_value == "visited_recent":
                last_visited = last_visit_dates.get(bookmark.get('system', ''), '')
                if not last_visited:
                    continue
                try:
                    if (dt.datetime.now() - dt.datetime.strptime(last_visited, '%Y-%m-%d')).days > 30:
                        continue
                except ValueError:
                    continue
            elif filter_value == "hotspot_locations":
                if not bookmark.get('materials', '').strip():
                    continue
            elif filter_value == "no_overlap":
                overlap_type = bookmark.get('overlap_type', '')
                if overlap_type != '':
                    continue
            elif filter_value == "overlap_2x":
                overlap_type = bookmark.get('overlap_type', '')
                if overlap_type != '2x':
                    continue
            elif filter_value == "overlap_3x":
                overlap_type = bookmark.get('overlap_type', '')
                if overlap_type != '3x':
                    continue
            
            if ring_type_filter and self._bookmark_ring_type(bookmark.get('hotspot', '')) != ring_type_filter:
                continue

            if mineral_filter:
                materials = {self._bookmark_material_key(name.strip()) for name in bookmark.get('materials', '').split(',')}
                if self._bookmark_material_key(mineral_filter) not in materials:
                    continue

            materials_display = self._bookmark_materials_display(bookmark.get('materials', ''))

            # Apply search filter
            if search_text:
                searchable_text = f"{bookmark.get('system', '')} {bookmark.get('body', '')} {bookmark.get('hotspot', '')} {bookmark.get('materials', '')} {materials_display} {bookmark.get('last_mined', '')} {bookmark.get('notes', '')}".lower()
                if search_text not in searchable_text:
                    continue
            
            # Add to tree
            notes = bookmark.get('notes', '')
            # Combined notes + screenshots indicator is computed below after rating
            
            # Format overlap display as "Material Type" (e.g., "Plat 2x")
            target_material = bookmark.get('target_material', '')
            overlap_type = bookmark.get('overlap_type', '')
            if target_material and overlap_type:
                # Abbreviate material name for display
                mat_abbr = get_abbr(target_material)
                overlap_display = f"{mat_abbr} {overlap_type}"
            else:
                overlap_display = ''
            
            # Format RES site display as "Type Material" (e.g., "HAZ Plat")
            res_site = bookmark.get('res_site', '')
            res_material = bookmark.get('res_material', '')
            if res_site and res_material:
                mat_abbr = get_abbr(res_material)
                res_abbr = {'Hazardous': 'HAZ', 'High': 'High', 'Low': 'Low'}.get(res_site, res_site)
                res_display = f"{res_abbr} {mat_abbr}"
            elif res_site:
                res_display = res_site
            else:
                res_display = ''
            
            # Format rating as stars
            rating = bookmark.get('rating', 0)
            try:
                rating = int(rating)
            except:
                rating = 0
            rating_display = '★' * rating if rating > 0 else ''
            
            # Combined notes + screenshots indicator
            has_notes = bool(notes.strip())
            screenshots = bookmark.get('screenshots', [])
            has_screenshots = bool(screenshots)
            if has_notes and has_screenshots:
                notes_display = '💬📷'
            elif has_notes:
                notes_display = '💬'
            elif has_screenshots:
                notes_display = '📷'
            else:
                notes_display = ''

            yield_display = f"{yield_value:.1f} T/hr" if yield_value is not None else ''

            distance_display = sol_display = ''
            bm_coords = system_coords.get(bookmark.get('system', ''))
            if bm_coords:
                sol_display = f"{ring_finder._calculate_distance(bm_coords, {'x': 0, 'y': 0, 'z': 0}):.1f}"
                if current_coords:
                    distance_display = f"{ring_finder._calculate_distance(bm_coords, current_coords):.1f}"

            reserve_display = translate_reserve_level(reserves.get((bookmark.get('system', ''), user_db._normalize_body_name(bookmark.get('body', ''), bookmark.get('system', ''))), '')) if user_db else ''
            visits_display = visit_counts.get(bookmark.get('system', ''), 0) or ''
            _bm_sys, _bm_body = bookmark.get('system', ''), bookmark.get('body', '')
            density_key = density_lookup.get((_bm_sys, user_db._normalize_body_name(_bm_body, _bm_sys))) if user_db else None
            density_display = t(f'ring_finder.density_{density_key}') if density_key else ''

            tag = "evenrow" if row_index % 2 == 0 else "oddrow"
            self.bookmarks_tree.insert("", "end", iid=str(bookmark_index), values=(
                last_visit_dates.get(bookmark.get('system', ''), ''),
                bookmark.get('last_mined', ''),
                bookmark.get('system', ''),
                bookmark.get('body', ''),
                distance_display,
                sol_display,
                translate_ring_type(self._bookmark_ring_type(bookmark.get('hotspot', ''))),
                reserve_display,
                density_display,
                materials_display,
                yield_display,
                overlap_display,
                res_display,
                visits_display,
                rating_display,
                notes_display
            ), tags=(tag,))
            row_index += 1

        if not self._bookmark_sort_col:
            self._bookmark_sort_col = 'last_mined'
            self._bookmark_sort_dirs['last_mined'] = False
        self._sort_bookmarks(self._bookmark_sort_col, toggle=False)

    def _on_bookmark_double_click(self, event) -> None:
        """Handle double-click on bookmark tree - only edit if clicking on an item, not header"""
        # Check if click is on an actual item, not header
        item = self.bookmarks_tree.identify('item', event.x, event.y)
        if item:
            self.bookmarks_tree.selection_set(item)
            self._edit_bookmark_dialog()

    def _bookmark_note_text(self, item) -> str:
        return self.bookmarks_data[int(item)].get('notes', '')

    def _on_bookmark_single_click(self, event) -> None:
        """Handle single-click on bookmark tree - open edit dialog if clicking on Notes column"""
        self._bookmark_resizing = self.bookmarks_tree.identify_region(event.x, event.y) == 'separator'
        # Identify what was clicked
        item = self.bookmarks_tree.identify('item', event.x, event.y)
        column = self.bookmarks_tree.identify('column', event.x, event.y)
        
        # Check if clicking on Notes column and there's a valid item
        if item and displayed_column(self.bookmarks_tree, column) == 'notes':
            # Select the clicked item first
            self.bookmarks_tree.selection_set(item)
            self.bookmarks_tree.focus(item)
            
            # Open the edit bookmark dialog
            self._edit_bookmark_dialog()

    def _add_bookmark_dialog(self) -> None:
        """Show dialog to add new bookmark"""
        self._show_bookmark_dialog()

    def _edit_bookmark_dialog(self) -> None:
        """Show dialog to edit selected bookmark"""
        selection = self.bookmarks_tree.selection()
        if not selection:
            return
        
        bookmark_index = int(selection[0])
        self._show_bookmark_dialog(self.bookmarks_data[bookmark_index], bookmark_index)

    def _show_bookmark_dialog(self, bookmark_data=None, bookmark_index=None) -> None:
        """Show add/edit bookmark dialog"""
        if bookmark_index is None and bookmark_data:
            existing_index = self._find_bookmark(bookmark_data.get('system', ''), bookmark_data.get('body', ''))
            if existing_index is not None:
                if not centered_askyesno(self.winfo_toplevel(), t('bookmarks.edit_bookmark'),
                                        t('bookmarks.update_existing')):
                    return
                existing = self.bookmarks_data[existing_index]
                incoming = bookmark_data
                bookmark_data = dict(existing)
                for key in ('hotspot', 'materials', 'target_material', 'overlap_type', 'res_site', 'res_material'):
                    if incoming.get(key):
                        bookmark_data[key] = incoming[key]
                if incoming.get('avg_yield'):
                    bookmark_data['avg_yield'] = incoming['avg_yield']
                    bookmark_data['mineral_tph'] = incoming.get('mineral_tph', {})
                bookmark_data['last_mined'] = max(existing.get('last_mined', ''), incoming.get('last_mined', ''))
                bookmark_index = existing_index

        dialog = tk.Toplevel(self)
        dialog.withdraw()
        dialog.title(t('bookmarks.add_new_bookmark') if bookmark_index is None else t('bookmarks.edit_bookmark'))

        # Set app icon while withdrawn (avoid visual flicker)
        try:
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                dialog.iconbitmap(icon_path)
            elif icon_path and icon_path.endswith('.png'):
                dialog.iconphoto(False, tk.PhotoImage(file=icon_path))
        except Exception:
            pass

        dialog.resizable(False, False)
        
        frame = ttk.Frame(dialog, padding=10)
        frame.grid(row=0, column=0, sticky="nsew")
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(0, weight=1)
        
        # Add help text at the top
        help_frame = tk.Frame(frame, bg="#3a3a2a", relief="solid", bd=1)
        help_frame.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        
        help_text = tk.Label(help_frame, text="ℹ " + t('bookmarks.dialog_help'),
                            bg="#3a3a2a", fg="#e0e0e0",
                            font=scaled_font(8), wraplength=450, justify="left", padx=8, pady=6)
        help_text.pack(fill="x")
        
        # System field
        ttk.Label(frame, text=t('bookmarks.system') + ":").grid(row=1, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        system_var = tk.StringVar(value=bookmark_data.get('system', '') if bookmark_data else '')
        system_entry = ttk.Entry(frame, textvariable=system_var, width=35)
        system_entry.grid(row=1, column=1, sticky="w", pady=(0, 5))
        
        # Body field
        ttk.Label(frame, text=t('bookmarks.body_ring')).grid(row=2, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        body_var = tk.StringVar(value=bookmark_data.get('body', '') if bookmark_data else '')
        body_entry = ttk.Entry(frame, textvariable=body_var, width=35)
        body_entry.grid(row=2, column=1, sticky="w", pady=(0, 5))
        
        # Hotspot field - Ring Type dropdown
        ttk.Label(frame, text=t('bookmarks.ring_type')).grid(row=3, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        from ring_finder import translate_ring_type
        hotspot_var = tk.StringVar(value=translate_ring_type(self._bookmark_ring_type(bookmark_data.get('hotspot', ''))) if bookmark_data else '')
        hotspot_combo = ttk.Combobox(frame, textvariable=hotspot_var, width=32, state="readonly")
        hotspot_combo['values'] = ("", t('ring_finder.metallic'), t('ring_finder.rocky'), t('ring_finder.icy'), t('ring_finder.metal_rich'))
        hotspot_combo.grid(row=3, column=1, sticky="w", pady=(0, 5))
        
        # Density dropdown - stored per ring in the user database (shared with Ring Finder)
        ttk.Label(frame, text=t('ring_finder.col_density')).grid(row=4, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        _density_user_db = self.main_app.cargo_monitor.user_db if self.main_app and hasattr(self.main_app, 'cargo_monitor') else None
        _density_displays = {k: t(f'ring_finder.density_{k}') for k in ('low', 'medium', 'high', 'very_dense')}
        _density_by_display = {v: k for k, v in _density_displays.items()}
        _current_density = ''
        if bookmark_data and _density_user_db:
            _current_density = _density_user_db.get_ring_density(bookmark_data.get('system', ''), bookmark_data.get('body', '')) or ''
        density_var = tk.StringVar(value=_density_displays.get(_current_density, ''))
        density_combo = ttk.Combobox(frame, textvariable=density_var, width=32, state="readonly")
        density_combo['values'] = ("",) + tuple(_density_displays.values())
        density_combo.grid(row=4, column=1, sticky="w", pady=(0, 5))

        # Materials field - convert stored English names to localized display names
        ttk.Label(frame, text=t('bookmarks.minerals_found_label')).grid(row=5, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        stored_materials = bookmark_data.get('materials', '') if bookmark_data else ''
        # Convert each mineral name to localized version
        if stored_materials:
            materials_list = [m.strip() for m in stored_materials.split(',')]
            localized_materials = [get_material(m) for m in materials_list]
            display_materials = ', '.join(localized_materials)
        else:
            display_materials = ''
        materials_var = tk.StringVar(value=display_materials)
        materials_entry = ttk.Entry(frame, textvariable=materials_var, width=35)
        materials_entry.grid(row=5, column=1, sticky="w", pady=(0, 5))
        
        # Average Yield field
        ttk.Label(frame, text=t('bookmarks.average_yield')).grid(row=6, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        yield_var = tk.StringVar(value=bookmark_data.get('avg_yield', '') if bookmark_data else '')
        yield_entry = ttk.Entry(frame, textvariable=yield_var, width=35)
        yield_entry.grid(row=6, column=1, sticky="w", pady=(0, 5))
        
        # Last Mined Date field
        ttk.Label(frame, text=t('bookmarks.last_mined') + ":").grid(row=7, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        last_mined_var = tk.StringVar(value=bookmark_data.get('last_mined', '') if bookmark_data else '')
        last_mined_frame = ttk.Frame(frame)
        last_mined_frame.grid(row=7, column=1, sticky="w", pady=(0, 5))
        
        last_mined_entry = ttk.Entry(last_mined_frame, textvariable=last_mined_var, width=15)
        last_mined_entry.pack(side="left", padx=(0, 5))
        
        # Button to set to today's date
        def set_today():
            last_mined_var.set(dt.datetime.now().strftime('%Y-%m-%d'))
        
        today_btn = tk.Button(last_mined_frame, text=t('bookmarks.set_today'), command=set_today,
                            bg="#2a4a2a", fg="#ffffff", 
                            activebackground="#3a5a3a", activeforeground="#ffffff",
                            relief="solid", bd=1, cursor="hand2",
                            pady=2, padx=8, font=scaled_font(8))
        today_btn.pack(side="left", padx=(0, 5))
        
        # Button to clear date
        def clear_date():
            last_mined_var.set('')
        
        clear_btn = tk.Button(last_mined_frame, text=t('bookmarks.clear_date'), command=clear_date,
                            bg="#4a2a2a", fg="#ffffff", 
                            activebackground="#5a3a3a", activeforeground="#ffffff",
                            relief="solid", bd=1, cursor="hand2",
                            pady=2, padx=8, font=scaled_font(8))
        clear_btn.pack(side="left")

        ttk.Label(last_mined_frame, text="  " + t('bookmarks.date_format_hint'),
                 foreground="#888888", font=scaled_font(8)).pack(side="left")
        
        # Target Material dropdown field
        ttk.Label(frame, text=t('bookmarks.overlap_minerals')).grid(row=8, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        
        # English names for internal storage
        target_materials_en = ['', 'Alexandrite', 'Benitoite', 'Bromellite', 'Grandidierite', 'Low-Temperature Diamonds', 
                              'Monazite', 'Musgravite', 'Painite', 'Platinum', 'Void Opals', 'Tritium']
        # Localized names for display
        target_materials_display = [get_material(m) if m else '' for m in target_materials_en]
        
        # Get current value and convert to display name
        current_value = bookmark_data.get('target_material', '') if bookmark_data else ''
        current_display = get_material(current_value) if current_value else ''
        target_material_var = tk.StringVar(value=current_display)
        
        target_material_combo = ttk.Combobox(frame, textvariable=target_material_var, width=32, state="readonly")
        target_material_combo['values'] = tuple(target_materials_display)
        target_material_combo.grid(row=8, column=1, sticky="w", pady=(0, 5))
        
        # Overlap field
        ttk.Label(frame, text=t('bookmarks.overlap_type_label')).grid(row=9, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        overlap_var = tk.StringVar(value=bookmark_data.get('overlap_type', '') if bookmark_data else '')
        overlap_combo = ttk.Combobox(frame, textvariable=overlap_var, width=32, state="readonly")
        overlap_combo['values'] = ('', '2x', '3x')
        overlap_combo.grid(row=9, column=1, sticky="w", pady=(0, 5))
        
        # RES Site field
        ttk.Label(frame, text=t('bookmarks.res_site_label')).grid(row=10, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        res_var = tk.StringVar(value=bookmark_data.get('res_site', '') if bookmark_data else '')
        res_combo = ttk.Combobox(frame, textvariable=res_var, width=32, state="readonly")
        res_combo['values'] = ('', 'Hazardous', 'High', 'Normal', 'Low')
        res_combo.grid(row=10, column=1, sticky="w", pady=(0, 5))
        
        # RES Minerals dropdown field (separate from Overlap Minerals)
        ttk.Label(frame, text=t('bookmarks.res_minerals')).grid(row=11, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        
        # Get current RES material value and convert to display name
        current_res_value = bookmark_data.get('res_material', '') if bookmark_data else ''
        current_res_display = get_material(current_res_value) if current_res_value else ''
        res_material_var = tk.StringVar(value=current_res_display)
        
        res_material_combo = ttk.Combobox(frame, textvariable=res_material_var, width=32, state="readonly")
        res_material_combo['values'] = tuple(target_materials_display)  # Same materials list
        res_material_combo.grid(row=11, column=1, sticky="w", pady=(0, 5))
        
        # Rating field (1-5 stars)
        ttk.Label(frame, text=t('bookmarks.rating_label')).grid(row=12, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        rating_var = tk.IntVar(value=bookmark_data.get('rating', 0) if bookmark_data else 0)
        rating_frame = ttk.Frame(frame)
        rating_frame.grid(row=12, column=1, sticky="w", pady=(0, 5))
        rating_combo = ttk.Combobox(rating_frame, textvariable=rating_var, width=10, state="readonly")
        rating_combo['values'] = (0, 1, 2, 3, 4, 5)
        rating_combo.pack(side="left")
        ttk.Label(rating_frame, text="  " + t('bookmarks.rating_hint')).pack(side="left")
        
        # Notes field
        ttk.Label(frame, text=t('bookmarks.notes_label')).grid(row=13, column=0, sticky="nw", pady=(0, 5), padx=(0, 10))
        notes_text = tk.Text(frame, width=35, height=4, insertbackground="#ffffff")  # White cursor for visibility
        notes_text.grid(row=13, column=1, sticky="w", pady=(0, 10))
        if bookmark_data:
            notes_text.insert("1.0", bookmark_data.get('notes', ''))

        # ---- Screenshots section ----
        screenshots_state = []
        if bookmark_data:
            for path in self._bookmark_screenshot_paths(bookmark_data):
                screenshots_state.append({'filename': os.path.basename(path), 'path': path, 'is_pending_add': False})

        ttk.Label(frame, text=t('bookmarks.screenshots_label')).grid(row=14, column=0, sticky="nw", pady=(0, 5), padx=(0, 10))
        ss_outer = ttk.Frame(frame)
        ss_outer.grid(row=14, column=1, sticky="w", pady=(0, 5))

        # Listbox + scrollbar
        ss_list_frame = ttk.Frame(ss_outer)
        ss_list_frame.pack(side="top", fill="x")
        ss_listbox = tk.Listbox(ss_list_frame, width=36, height=4,
                               bg="#1e1e1e", fg="#e0e0e0", selectbackground="#0078d7",
                               selectforeground="#ffffff", relief="solid", bd=1,
                               font=scaled_font(9))
        ss_listbox.pack(side="left", fill="x", expand=True)
        ss_scrollbar = ttk.Scrollbar(ss_list_frame, orient="vertical", command=ss_listbox.yview)
        ss_scrollbar.pack(side="right", fill="y")
        ss_listbox.configure(yscrollcommand=ss_scrollbar.set)

        def _refresh_ss_listbox():
            ss_listbox.delete(0, "end")
            for entry in screenshots_state:
                prefix = "⏳ " if entry['is_pending_add'] else "📷 "
                ss_listbox.insert("end", prefix + entry['filename'])

        _refresh_ss_listbox()

        ss_btn_frame = ttk.Frame(ss_outer)
        ss_btn_frame.pack(side="top", fill="x", pady=(4, 0))

        def _ss_add():
            from tkinter import filedialog
            src = filedialog.askopenfilename(
                title=t('bookmarks.select_screenshot'),
                filetypes=[(t('bookmarks.image_files'), '*.png *.jpg *.jpeg *.bmp *.gif')],
                parent=dialog
            )
            if not src:
                return
            fname = os.path.basename(src)
            # Avoid duplicate filenames in current state
            existing_names = [e['filename'] for e in screenshots_state]
            base, ext = os.path.splitext(fname)
            counter = 1
            while fname in existing_names:
                fname = f"{base}_{counter}{ext}"
                counter += 1
            screenshots_state.append({'filename': fname, 'path': src, 'is_pending_add': True})
            _refresh_ss_listbox()

        def _ss_view():
            sel = ss_listbox.curselection()
            if not sel:
                return
            entry = screenshots_state[sel[0]]
            path = entry['path']
            if os.path.exists(path):
                os.startfile(path)
            else:
                from ui.dialogs import centered_info_dialog
                centered_info_dialog(dialog, t('dialogs.warning'),
                                     t('bookmarks.screenshot_file_not_found') + f"\n{path}")

        def _ss_open_location():
            sel = ss_listbox.curselection()
            if not sel:
                return
            entry = screenshots_state[sel[0]]
            path = entry['path']
            if os.path.exists(path):
                import subprocess
                subprocess.Popen(f'explorer /select,"{path}"')
            else:
                from ui.dialogs import centered_info_dialog
                centered_info_dialog(dialog, t('dialogs.warning'),
                                     t('bookmarks.screenshot_file_not_found') + f"\n{path}")

        def _ss_remove():
            sel = ss_listbox.curselection()
            if not sel:
                return
            entry = screenshots_state[sel[0]]
            from ui.dialogs import centered_yesno_dialog
            if not centered_yesno_dialog(dialog, t('dialogs.confirm_delete'),
                                         t('bookmarks.remove_screenshot_confirm')):
                return
            screenshots_state.pop(sel[0])
            _refresh_ss_listbox()

        # Right-click context menu on listbox (theme-aware)
        from config import load_theme as _load_theme_ss
        _ss_theme = _load_theme_ss()
        if _ss_theme == "elite_orange":
            _ss_menu_bg = "#1e1e1e"; _ss_menu_fg = "#ff8c00"
            _ss_menu_active_bg = "#ff6600"; _ss_menu_active_fg = "#000000"
        else:
            _ss_menu_bg = "#2d2d2d"; _ss_menu_fg = "#ffffff"
            _ss_menu_active_bg = "#404040"; _ss_menu_active_fg = "#ffffff"

        ss_context_menu = tk.Menu(dialog, tearoff=0,
                                  bg=_ss_menu_bg, fg=_ss_menu_fg,
                                  activebackground=_ss_menu_active_bg,
                                  activeforeground=_ss_menu_active_fg,
                                  font=scaled_font(9))
        ss_context_menu.add_command(label=t('bookmarks.view_screenshot'), command=_ss_view)
        ss_context_menu.add_command(label=t('bookmarks.open_file_location'), command=_ss_open_location)
        ss_context_menu.add_separator()
        ss_context_menu.add_command(label=t('bookmarks.remove_screenshot'), command=_ss_remove)

        def _ss_right_click(event):
            idx = ss_listbox.nearest(event.y)
            if idx >= 0:
                ss_listbox.selection_clear(0, "end")
                ss_listbox.selection_set(idx)
            try:
                ss_context_menu.tk_popup(event.x_root, event.y_root)
            finally:
                ss_context_menu.grab_release()

        ss_listbox.bind("<Button-3>", _ss_right_click)

        tk.Button(ss_btn_frame, text=t('bookmarks.add_screenshot'), command=_ss_add,
                  bg="#2a4a2a", fg="#ffffff", activebackground="#3a5a3a", activeforeground="#ffffff",
                  relief="solid", bd=1, cursor="hand2", pady=2, padx=8,
                  font=scaled_font(8)).pack(side="left", padx=(0, 5))
        tk.Button(ss_btn_frame, text=t('bookmarks.view_screenshot'), command=_ss_view,
                  bg="#2a2a4a", fg="#ffffff", activebackground="#3a3a5a", activeforeground="#ffffff",
                  relief="solid", bd=1, cursor="hand2", pady=2, padx=8,
                  font=scaled_font(8)).pack(side="left", padx=(0, 5))
        tk.Button(ss_btn_frame, text=t('bookmarks.remove_screenshot'), command=_ss_remove,
                  bg="#4a2a2a", fg="#ffffff", activebackground="#5a3a3a", activeforeground="#ffffff",
                  relief="solid", bd=1, cursor="hand2", pady=2, padx=8,
                  font=scaled_font(8)).pack(side="left")
        # ---- End screenshots section ----

        # Pre-load overlap/RES from database if editing existing bookmark with system/body
        def load_from_database():
            """Load overlap and RES values from database for current system/body/material"""
            try:
                system = system_var.get().strip()
                body = body_var.get().strip()
                material_display = target_material_var.get()
                # Convert display name back to English for database lookup
                material = to_english(material_display) if material_display else ''
                
                if not system or not body or not material:
                    return
                
                if self.main_app and hasattr(self.main_app, 'cargo_monitor') and hasattr(self.main_app.cargo_monitor, 'user_db'):
                    user_db = self.main_app.cargo_monitor.user_db
                    
                    # Load overlap from database
                    db_overlap = user_db.get_overlap_tag(system, body, material)
                    if db_overlap and not overlap_var.get():
                        overlap_var.set(db_overlap)
                    
                    # Load RES from database
                    db_res = user_db.get_res_tag(system, body, material)
                    if db_res and not res_var.get():
                        res_var.set(db_res)
            except Exception as e:
                log.error(f"Error loading from database: {e}")
        
        # Bind material change to reload from database
        def on_material_change(*args):
            try:
                if dialog.winfo_exists():
                    load_from_database()
            except:
                pass  # Dialog was closed
        
        target_material_var.trace_add('write', on_material_change)
        
        # Initial load from database if editing existing bookmark
        if bookmark_data:
            load_from_database()
        
        # Buttons
        button_frame = ttk.Frame(frame)
        button_frame.grid(row=15, column=0, columnspan=2, pady=(10, 0))
        
        def save_bookmark():
            system = system_var.get().strip()
            body = body_var.get().strip()
            
            if not system or not body:
                tk.messagebox.showerror(t('dialogs.error'), t('bookmarks.error_required_fields'))
                return
            
            # Convert display names back to English for storage
            target_mat_display = target_material_var.get()
            target_mat_en = to_english(target_mat_display) if target_mat_display else ''
            res_mat_display = res_material_var.get()
            res_mat_en = to_english(res_mat_display) if res_mat_display else ''
            
            # Convert localized materials back to English for storage
            materials_display = materials_var.get().strip()
            if materials_display:
                materials_list = [m.strip() for m in materials_display.split(',')]
                materials_en_list = [to_english(m) for m in materials_list]
                materials_en = ', '.join(materials_en_list)
            else:
                materials_en = ''
            
            bookmark = dict(bookmark_data or {})
            bookmark.update({
                'system': system,
                'body': body,
                'hotspot': self._bookmark_ring_type(hotspot_var.get()),
                'materials': materials_en,
                'avg_yield': yield_var.get().strip(),
                'mineral_tph': bookmark_data.get('mineral_tph', {}) if bookmark_data else {},
                'target_material': target_mat_en,
                'overlap_type': overlap_var.get(),
                'res_site': res_var.get(),
                'res_material': res_mat_en,
                'rating': rating_var.get(),
                'last_mined': last_mined_var.get().strip(),
                'notes': notes_text.get("1.0", "end-1c").strip(),
                'date_added': bookmark_data.get('date_added', dt.datetime.now().strftime('%Y-%m-%d')) if bookmark_data else dt.datetime.now().strftime('%Y-%m-%d')
            })

            if not self._commit_bookmark(bookmark, bookmark_index, screenshots_state):
                return

            try:
                if _density_user_db:
                    _density_user_db.set_ring_density(system, body, _density_by_display.get(density_var.get(), ''))
            except Exception as e:
                log.error(f"Error saving density: {e}")

            # Sync overlap/RES to database for Ring Finder integration
            try:
                if self.main_app and hasattr(self.main_app, 'cargo_monitor') and hasattr(self.main_app.cargo_monitor, 'user_db'):
                    user_db = self.main_app.cargo_monitor.user_db
                    target_mat = target_mat_en
                    overlap_type = overlap_var.get()
                    res_site = res_var.get()
                    res_mat = res_mat_en
                    
                    # Get previous values to clear if changed
                    prev_target_mat = bookmark_data.get('target_material', '') if bookmark_data else ''
                    prev_res_mat = bookmark_data.get('res_material', '') if bookmark_data else ''
                    
                    # Sync overlap to database if both material and overlap type are set
                    if target_mat and overlap_type:
                        user_db.set_overlap_tag(system, body, target_mat, overlap_type)
                    elif target_mat and not overlap_type:
                        # Clear overlap if material set but no overlap type
                        user_db.set_overlap_tag(system, body, target_mat, None)
                    # Clear previous overlap if material changed
                    if prev_target_mat and prev_target_mat != target_mat:
                        user_db.set_overlap_tag(system, body, prev_target_mat, None)
                    
                    # Sync RES to database if both RES material and RES site are set
                    if res_mat and res_site:
                        user_db.set_res_tag(system, body, res_mat, res_site)
                    elif res_mat and not res_site:
                        # Clear RES if material set but no RES site
                        user_db.set_res_tag(system, body, res_mat, None)
                    # Clear previous RES if material changed or cleared
                    if prev_res_mat and prev_res_mat != res_mat:
                        user_db.set_res_tag(system, body, prev_res_mat, None)
            except Exception as e:
                log.error(f"Error syncing bookmark to database: {e}")
            
            self._refresh_bookmarks()
            dialog.destroy()
        
        def cancel():
            dialog.destroy()
        
        # Save button with proper styling - bigger size
        save_btn = tk.Button(button_frame, text=t('dialogs.save'), command=save_bookmark,
                            bg="#2a5a2a", fg="#ffffff", 
                            activebackground="#3a6a3a", activeforeground="#ffffff",
                            relief="solid", bd=1, cursor="hand2", 
                            pady=8, padx=20, font=scaled_font(10, "normal"),
                            highlightbackground="#1a3a1a", highlightcolor="#1a3a1a")
        save_btn.pack(side="left", padx=(0, 8))
        
        # Cancel button with proper styling - bigger size
        cancel_btn = tk.Button(button_frame, text=t('dialogs.cancel'), command=cancel,
                              bg="#5a2a2a", fg="#ffffff", 
                              activebackground="#6a3a3a", activeforeground="#ffffff",
                              relief="solid", bd=1, cursor="hand2", 
                              pady=8, padx=20, font=scaled_font(10, "normal"),
                              highlightbackground="#3a1a1a", highlightcolor="#3a1a1a")
        cancel_btn.pack(side="left")
        
        # Focus on system entry
        system_entry.focus()
        
        from ui.dialogs import center_window
        dialog.update_idletasks()
        center_window(dialog, self.winfo_toplevel())
        dialog.deiconify()
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()
        try:
            dialog.grab_set()
        except tk.TclError:
            pass

    def _delete_bookmark(self) -> None:
        """Delete selected bookmark(s)"""
        selection = self.bookmarks_tree.selection()
        
        if not selection:
            return
        
        # Get count of selected bookmarks for confirmation message
        bookmark_count = len(selection)
        if bookmark_count == 1:
            confirm_message = t('dialogs.delete_bookmark_single')
        else:
            confirm_message = t('dialogs.delete_bookmark_multi').format(count=bookmark_count)
        
        # Confirm deletion using centered dialog
        from ui.dialogs import centered_yesno_dialog
        main_parent = self.winfo_toplevel()
        
        if not centered_yesno_dialog(main_parent, t('dialogs.confirm_delete'), confirm_message):
            return
        
        indices = {int(item) for item in selection}
        removed = [bookmark for index, bookmark in enumerate(self.bookmarks_data) if index in indices]
        updated = [bookmark for index, bookmark in enumerate(self.bookmarks_data) if index not in indices]
        if not self._save_bookmarks(updated):
            return
        self.bookmarks_data = updated
        self._cleanup_bookmark_screenshots([path for bookmark in removed
                                           for path in self._bookmark_screenshot_paths(bookmark)])
        self._refresh_bookmarks()

    def _create_location_menu(self, parent) -> tk.Menu:
        from config import load_theme

        theme = load_theme()
        if theme == "elite_orange":
            colors = dict(bg="#1e1e1e", fg="#ff8c00",
                          activebackground="#ff6600", activeforeground="#000000")
        elif theme in ("modern", "modern_slate", "modern_orange"):
            colors = {key: MENU_COLORS[key] for key in ("bg", "fg", "activebackground", "activeforeground")}
        else:
            colors = dict(bg="#2d2d2d", fg="#ffffff",
                          activebackground="#404040", activeforeground="#ffffff")
        return tk.Menu(parent, tearoff=0, font=scaled_font(9), **colors)

    def _add_location_actions(self, menu, system, source_view, copy_system) -> None:
        from app_utils import open_system_website

        system = system.strip()
        has_system = system.casefold() not in ("", "unknown", "unknown system", "-", "—")
        route_tab = getattr(self.main_app, 'route_tab', None)
        menu.add_command(label=t('context_menu.plot_route'),
                         state="normal" if has_system and route_tab is not None else "disabled",
                         command=lambda: route_tab.plot_to_system(system, source_view=source_view))
        menu.add_command(label=t('context_menu.copy_system'), command=copy_system)

        submenu = tk.Menu(menu, tearoff=0, **{
            key: menu.cget(key) for key in ("bg", "fg", "activebackground", "activeforeground", "font")
        })
        for site in ('inara', 'edsm', 'spansh'):
            submenu.add_command(label=t(f'context_menu.open_{site}'),
                                command=lambda site=site: open_system_website(system, site))
        menu.add_cascade(label=t('context_menu.submenu_open_in') + "  ▸", menu=submenu,
                         state="normal" if has_system else "disabled")

    def _setup_bookmark_context_menu(self) -> None:
        self.bookmark_context_menu = None
        if not hasattr(self, '_context_handlers'):
            self._context_handlers = {}
        self._context_handlers['bookmarks'] = self._show_bookmark_context_menu

    def _show_bookmark_context_menu(self, event) -> None:
        item = self.bookmarks_tree.identify('item', event.x, event.y)
        if not item:
            return
        if item not in self.bookmarks_tree.selection():
            self.bookmarks_tree.selection_set(item)
        self.bookmarks_tree.focus(item)

        if self.bookmark_context_menu is not None:
            self.bookmark_context_menu.destroy()
        menu = self._create_location_menu(self.bookmarks_tree)
        self.bookmark_context_menu = menu
        system = self.bookmarks_tree.set(item, 'system')
        self._add_location_actions(menu, system, 'bookmarks', self._copy_system_to_clipboard)
        menu.add_separator()
        menu.add_command(label=t('context_menu.edit_bookmark'), command=self._edit_bookmark_dialog)
        menu.add_command(label=t('context_menu.delete_selected'), command=self._delete_bookmark)

        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _copy_system_to_clipboard(self) -> None:
        """Copy selected system name to clipboard"""
        selection = self.bookmarks_tree.selection()
        if not selection:
            return
        
        # Get selected bookmark data
        item = selection[0]
        values = self.bookmarks_tree.item(item, 'values')
        if not values or len(values) < 3:
            return

        system_name = values[2]
        if system_name:
            # Copy to clipboard
            self.clipboard_clear()
            self.clipboard_append(system_name)
            self.update()  # Required to ensure clipboard is updated
            
            # Show brief status message
            self._set_status(f"Copied '{system_name}' to clipboard")
        else:
            self._set_status("No system name to copy")


    def _create_statistics_panel(self, parent: ttk.Widget) -> None:
        from session_statistics_panel import SessionStatisticsPanel
        self.session_statistics_panel = SessionStatisticsPanel(parent, self)

    # -------------------- Session Statistics Functions --------------------
    
    def _calculate_session_statistics(self, sessions=None) -> dict:
        """Calculate comprehensive statistics from all mining sessions"""
        csv_path = os.path.join(self.reports_dir, "sessions_index.csv")
        
        if sessions is None:
            if not os.path.exists(csv_path):
                # Try to rebuild CSV from existing session files
                try:
                    self._rebuild_csv_from_files_tab(csv_path, silent=True)
                except Exception as e:
                    print(f"Could not rebuild CSV: {e}")
                    return {}
            
                # Check again after rebuild attempt
                if not os.path.exists(csv_path):
                    return {}
        
        try:
            import csv
            from collections import defaultdict, Counter
            from datetime import datetime
            
            if sessions is None:
                with open(csv_path, 'r', encoding='utf-8') as f:
                    sessions = list(csv.DictReader(f))

            if not sessions:
                return {}
            
            # Initialize statistics
            stats = {
                'total_sessions': len(sessions),
                'total_time_hours': 0,
                'total_tonnage': 0,
                'systems_visited': set(),
                'material_totals': defaultdict(float),
                'system_stats': defaultdict(lambda: {'sessions': 0, 'tonnage': 0, 'time_hours': 0}),
                'location_stats': defaultdict(lambda: {'sessions': 0, 'tonnage': 0, 'time_hours': 0}),
                'best_session': {'tph': 0, 'tonnage': 0, 'session': None},
                'avg_tph': 0,
                'unique_systems': 0,
                'most_mined_system': '',
                'most_mined_location': '',
                'most_collected_material': '',
                'total_asteroids': 0,
                'avg_hit_rate': 0
            }
            
            # Process each session
            total_tph_sum = 0
            total_hit_rate_sum = 0
            valid_tph_sessions = 0
            valid_hit_rate_sessions = 0
            
            for session in sessions:
                try:
                    # Parse session data
                    system = session.get('system', '')
                    body = session.get('body', '')
                    elapsed = session.get('elapsed', '0h 0m')
                    tonnage = float(session.get('total_tons', 0) or 0)
                    tph = float(session.get('overall_tph', 0) or 0)
                    asteroids = int(session.get('asteroids_prospected', 0) or 0)
                    hit_rate = float(session.get('hit_rate_percent', 0) or 0)
                    materials_breakdown = session.get('materials_breakdown', '')
                    
                    # Convert elapsed time to hours
                    time_hours = self._parse_elapsed_to_hours(elapsed)
                    
                    # Update totals
                    stats['total_time_hours'] += time_hours
                    stats['total_tonnage'] += tonnage
                    stats['total_asteroids'] += asteroids
                    stats['systems_visited'].add(system)
                    
                    # Track TPH for average
                    if tph > 0:
                        total_tph_sum += tph
                        valid_tph_sessions += 1
                    
                    # Track hit rate for average
                    if hit_rate > 0:
                        total_hit_rate_sum += hit_rate
                        valid_hit_rate_sessions += 1
                    
                    # System statistics
                    stats['system_stats'][system]['sessions'] += 1
                    stats['system_stats'][system]['tonnage'] += tonnage
                    stats['system_stats'][system]['time_hours'] += time_hours
                    
                    # Location statistics (system + body)
                    location = f"{system} - {body}"
                    stats['location_stats'][location]['sessions'] += 1
                    stats['location_stats'][location]['tonnage'] += tonnage
                    stats['location_stats'][location]['time_hours'] += time_hours
                    
                    # Best session tracking
                    if tph > stats['best_session']['tph']:
                        stats['best_session']['tph'] = tph
                        stats['best_session']['session'] = f"{system} - {body}"
                    
                    if tonnage > stats['best_session']['tonnage']:
                        stats['best_session']['tonnage'] = tonnage
                    
                    # Parse materials breakdown - handle both formats
                    if materials_breakdown:
                        # Remove quotes if present
                        materials_breakdown = materials_breakdown.strip('"')
                        
                        # Check if it's the new format (with 't' units) or old format (semicolon separated)
                        if 't' in materials_breakdown:
                            # New format: "Platinum:6t" or "Osmium:3t, Platinum:280t" or "Bromellite: 81.0t (40.5%)"
                            materials = materials_breakdown.split(',') if ',' in materials_breakdown else [materials_breakdown]
                            for material_entry in materials:
                                if ':' in material_entry:
                                    material_name, amount_str = material_entry.split(':', 1)
                                    try:
                                        # Remove 't' and handle optional yield percentage "(XX.X%)"
                                        amount_str = amount_str.strip().replace('t', '')
                                        # Remove anything in parentheses (yield percentage)
                                        if '(' in amount_str:
                                            amount_str = amount_str.split('(')[0].strip()
                                        amount = float(amount_str)
                                        stats['material_totals'][material_name.strip()] += amount
                                    except ValueError:
                                        continue
                        else:
                            # Old format: "Bertrandite: 10; Bauxite: 43; Painite: 6"
                            materials = materials_breakdown.split(';')
                            for material_entry in materials:
                                if ':' in material_entry:
                                    material_name, amount_str = material_entry.split(':', 1)
                                    try:
                                        amount = float(amount_str.strip())
                                        stats['material_totals'][material_name.strip()] += amount
                                    except ValueError:
                                        continue
                    
                except (ValueError, TypeError) as e:
                    continue  # Skip invalid sessions
            
            # Calculate derived statistics
            stats['unique_systems'] = len(stats['systems_visited'])
            stats['avg_tph'] = total_tph_sum / valid_tph_sessions if valid_tph_sessions > 0 else 0
            stats['avg_hit_rate'] = total_hit_rate_sum / valid_hit_rate_sessions if valid_hit_rate_sessions > 0 else 0
            
            # Calculate average tons per asteroid from all sessions
            total_tons_per = 0
            valid_tpa_sessions = 0
            for session in sessions:
                try:
                    total_tons = float(session.get('total_tons', 0) or 0)
                    asteroids = int(session.get('asteroids_prospected', 0) or 0)
                    if asteroids > 0 and total_tons > 0:
                        tons_per = total_tons / asteroids
                        total_tons_per += tons_per
                        valid_tpa_sessions += 1
                except (ValueError, TypeError):
                    continue
            stats['avg_tons_per_asteroid'] = total_tons_per / valid_tpa_sessions if valid_tpa_sessions > 0 else 0
            
            # Find most mined system (by tonnage)
            if stats['system_stats']:
                most_mined = max(stats['system_stats'].items(), key=lambda x: x[1]['tonnage'])
                stats['most_mined_system'] = most_mined[0]
                stats['most_mined_system_tonnage'] = most_mined[1]['tonnage']
            
            # Find most mined location (by tonnage)
            if stats['location_stats']:
                most_mined_location = max(stats['location_stats'].items(), key=lambda x: x[1]['tonnage'])
                stats['most_mined_location'] = most_mined_location[0]
                stats['most_mined_location_tonnage'] = most_mined_location[1]['tonnage']
            
            # Find most collected material
            if stats['material_totals']:
                # Filter out summary entries like "Total Cargo Collected"
                actual_materials = {k: v for k, v in stats['material_totals'].items() 
                                  if k.lower() not in ['total cargo collected', 'total', 'cargo collected']}
                
                if actual_materials:
                    most_material = max(actual_materials.items(), key=lambda x: x[1])
                    stats['most_collected_material'] = most_material[0]
                    stats['most_collected_material_amount'] = most_material[1]
                else:
                    stats['most_collected_material'] = 'None'
                    stats['most_collected_material_amount'] = 0
                
                # Add material count (only actual materials)
                stats['material_count'] = len(actual_materials)
            else:
                stats['material_count'] = 0
            
            return stats
            
        except Exception as e:
            log.error(f"Error calculating session statistics: {e}")
            return {}
    
    def _parse_elapsed_to_hours(self, elapsed_str: str) -> float:
        """Convert elapsed time string to hours as float. Handles both formats:
        - '2h 21m' (old format)
        - '00:34:43' (new HH:MM:SS format)
        """
        try:
            import re
            
            # Check if it's HH:MM:SS format
            if ':' in elapsed_str and len(elapsed_str.split(':')) >= 2:
                # New format: HH:MM:SS or HH:MM
                time_parts = elapsed_str.split(':')
                hours = int(time_parts[0])
                minutes = int(time_parts[1])
                seconds = int(time_parts[2]) if len(time_parts) > 2 else 0
                
                return hours + (minutes / 60.0) + (seconds / 3600.0)
            else:
                # Old format: 2h 21m
                hours = 0
                minutes = 0
                
                # Extract hours
                hour_match = re.search(r'(\d+)h', elapsed_str)
                if hour_match:
                    hours = int(hour_match.group(1))
                
                # Extract minutes
                min_match = re.search(r'(\d+)m', elapsed_str)
                if min_match:
                    minutes = int(min_match.group(1))
                
                return hours + (minutes / 60.0)
        except:
            return 0.0
    
    
    
    def _refresh_session_statistics(self):
        if hasattr(self, 'session_statistics_panel'):
            self.session_statistics_panel.reload()

    def _add_screenshots_to_report_internal(self, parent, report_id):
        """Pick screenshots, copy them next to the reports and link them to report_id; True if any were added."""
        try:
            # Get default screenshots folder from main app settings
            default_folder = os.path.join(os.path.expanduser("~"), "Pictures")
            if self.main_app and hasattr(self.main_app, 'screenshots_folder_path'):
                default_folder = self.main_app.screenshots_folder_path.get() or default_folder
            
            # Open file dialog to select image files
            file_types = [
                ("Image files", "*.png *.jpg *.jpeg *.gif *.bmp *.tiff"),
                ("PNG files", "*.png"),
                ("JPEG files", "*.jpg *.jpeg"),
                ("All files", "*.*")
            ]
            
            selected_files = filedialog.askopenfilenames(
                title=t('report_details.select_screenshots'),
                initialdir=default_folder,
                filetypes=file_types,
                parent=parent
            )
            
            if selected_files:
                # Create screenshots directory if it doesn't exist - use consistent app_dir logic
                screenshots_dir = os.path.join(get_reports_dir(), "Detailed Reports", "Screenshots")
                os.makedirs(screenshots_dir, exist_ok=True)
                
                # Copy selected files to screenshots directory
                copied_files = []
                for file_path in selected_files:
                    try:
                        filename = os.path.basename(file_path)
                        dest_path = os.path.join(screenshots_dir, filename)
                        
                        # Add timestamp if file already exists
                        if os.path.exists(dest_path):
                            name, ext = os.path.splitext(filename)
                            timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
                            filename = f"{name}_{timestamp}{ext}"
                            dest_path = os.path.join(screenshots_dir, filename)
                        
                        # Copy the file
                        import shutil
                        shutil.copy2(file_path, dest_path)
                        copied_files.append(dest_path)
                        
                    except Exception as e:
                        log.error(f"Error copying {file_path}: {e}")
                
                if copied_files:
                    self._store_report_screenshots(report_id, copied_files)
                    return True

        except Exception as e:
            log.error(f"Error in internal screenshot function: {e}")
        return False
    
    def _store_report_screenshots(self, report_id, screenshot_paths):
        """Store screenshot associations for a specific report"""
        try:
            import json
            # Use centralized path utility for screenshots mapping file
            screenshots_map_file = os.path.join(get_reports_dir(), "Detailed Reports", "screenshot_mappings.json")
            
            # Load existing mappings
            mappings = {}
            if os.path.exists(screenshots_map_file):
                try:
                    with open(screenshots_map_file, 'r') as f:
                        mappings = json.load(f)
                except:
                    mappings = {}
            
            # Add new screenshots to this report (append to existing)
            if report_id not in mappings:
                mappings[report_id] = []
            
            # Add only new screenshots (avoid duplicates)
            for path in screenshot_paths:
                if path not in mappings[report_id]:
                    mappings[report_id].append(path)
            
            # Save updated mappings
            with open(screenshots_map_file, 'w') as f:
                json.dump(mappings, f, indent=2)
                
        except Exception as e:
            log.error(f"Error storing screenshot mappings: {e}")
    
    def _get_report_screenshots(self, report_id):
        """Get screenshots associated with a specific report"""
        try:
            import json
            # Use centralized path utility for screenshots mapping file
            screenshots_map_file = os.path.join(get_reports_dir(), "Detailed Reports", "screenshot_mappings.json")
            
            if not os.path.exists(screenshots_map_file):
                return []
                
            with open(screenshots_map_file, 'r') as f:
                mappings = json.load(f)
                
            return mappings.get(report_id, [])
            
        except Exception as e:
            log.error(f"Error loading screenshot mappings: {e}")
            return []
    
    def _load_enhanced_report_mappings(self):
        """Load detailed report mappings from JSON file"""
        try:
            mappings_file = os.path.join(self.reports_dir, "Detailed Reports", "detailed_report_mappings.json")
            if os.path.exists(mappings_file):
                with open(mappings_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            return {}
        except Exception as e:
            log.error(f"Error loading detailed report mappings: {e}")
            return {}
    
    def _get_report_filenames(self, report_id):
        """Get HTML filename for a report_id"""
        try:
            mappings = self._load_enhanced_report_mappings()
            if report_id in mappings:
                mapping = mappings[report_id]
                # Handle both new dict format and legacy string format
                if isinstance(mapping, dict):
                    # Backward compatibility for existing dict format
                    return mapping.get('html_filename')
                else:
                    # Simple string format
                    return mapping
            return None
        except Exception as e:
            log.error(f"Error getting report filenames: {e}")
            return None

    def _open_enhanced_report(self, report_id):
        """Open the detailed HTML report for the given report_id"""
        try:
            # Get HTML filename
            html_filename = self._get_report_filenames(report_id)
            
            if html_filename:
                html_path = os.path.join(self.reports_dir, "Detailed Reports", html_filename)
                
                if os.path.exists(html_path):
                    # Open the HTML file in the default browser
                    import webbrowser
                    webbrowser.open(f"file:///{html_path.replace(os.sep, '/')}")
                else:
                    from app_utils import centered_message
                    centered_message(self.winfo_toplevel(), t('context_menu.file_not_found'), 
                                   f"{t('context_menu.file_not_found_msg')}\n{html_path}")
            else:
                # Extract session info from report_id for better user feedback
                parts = report_id.split('_', 2)  # Split into max 3 parts: date, system, body
                display_date = parts[0] if len(parts) > 0 else "Unknown"
                system = parts[1] if len(parts) > 1 else "Unknown"
                body = parts[2] if len(parts) > 2 else "Unknown"
                
                from app_utils import centered_message
                centered_message(self.winfo_toplevel(), t('context_menu.no_detailed_report_title'),
                                 f"{t('context_menu.no_detailed_report_msg')}\n\n"
                                 f"{t('context_menu.session_info', date=display_date, system=system, body=body)}\n\n"
                                 f"{t('context_menu.create_report_hint')}")
                
        except Exception as e:
            log.error(f"Error opening detailed report: {e}")
            from app_utils import centered_message
            centered_message(self.winfo_toplevel(), t('common.error'), f"Failed to open detailed report: {e}")
    
    def _extract_session_type_from_data(self, session_data):
        """Extract session type from session data (header or other fields)"""
        # First check if session_type is already in data (new sessions)
        if 'session_type' in session_data and session_data['session_type']:
            session_type = session_data['session_type']
            # Clean up (remove parentheses if present)
            return session_type.replace("(", "").replace(")", "")
        
        # Try to parse from header field (for old sessions stored in TXT files)
        header = session_data.get('header', '')
        if header:
            if "(Multi-Session)" in header:
                return "Multi-Session"
            elif "(Single Session)" in header:
                return "Single Session"
        
        # Try to read the TXT file if file_path is available
        file_path = session_data.get('file_path', '')
        
        if file_path and os.path.exists(file_path):
            try:
                first_line = read_session_report(file_path).split('\n', 1)[0].strip()
                if "(Multi-Session)" in first_line:
                    return "Multi-Session"
                elif "(Single Session)" in first_line:
                    return "Single Session"
            except Exception as e:
                pass
        
        # Fallback: Single Session (default for old reports without type info)
        return "Single Session"
