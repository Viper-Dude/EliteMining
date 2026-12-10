from ui.table_sort import TableSorter
from ui.themed_checkbox import ThemedCheckbutton
from ui.theme import modern_color
from ui.tooltip import build_tooltip_label
from session_tab import SessionTabMixin
from ring_refill import REFILL_LABEL_EVENTS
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
import threading
import datetime as dt
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import subprocess
from typing import Dict, Any, Optional, List, Tuple
from pathlib import Path
from PIL import ImageGrab
from core.constants import MENU_COLORS
from app_utils import get_app_data_dir, get_reports_dir, get_variables_dir, centered_message, _center_child_over_parent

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
from mining_statistics import SessionAnalytics

from config import _load_cfg, _save_cfg, _atomic_write_text, VA_TTS_ANNOUNCEMENT, CONFIG_FILE, scaled_font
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
from bookmarks_panel import BookmarksPanelMixin
from prospector_overlay import ProspectorOverlayMixin
from session_lifecycle import SessionLifecycleMixin
from session_reports import SessionReportsMixin


class ProspectorPanel(ttk.Frame, ColumnVisibilityMixin, MiningCardMixin, ReportsTabMixin, ReportDetailsMixin,
                      SessionTabMixin, BookmarksPanelMixin,
                      ProspectorOverlayMixin, SessionLifecycleMixin, SessionReportsMixin):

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
        self.cargo_full_eta = tk.StringVar(value="—")
        self.cargo_full_eta_text = None  # None while there is no estimate to show
        self.cargo_value_var = tk.StringVar(value="—")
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
        
        # Link cargo monitor back to this panel for its dialogs and journal folder lookup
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

    def get_last_mined_lookup(self, system_names) -> dict:
        """Bulk lookup of the most recent mining report per (system, body) ring.

        Returns {(system, body): (display_date, timestamp_raw)} using the same
        system/body strings and date formatting as the Reports tab, so callers
        can match against Ring Finder's System / Planet-Ring columns and pass
        the result straight to open_report_by_system_body_timestamp().
        system_names=None returns every mined ring.
        """
        result = {}
        if system_names is not None and not system_names:
            return result
        wanted = None if system_names is None else {s.lower() for s in system_names if s}
        csv_path = self._get_csv_path()
        if not os.path.exists(csv_path):
            return result
        try:
            with open(csv_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    system = row.get('system', '')
                    if not system or (wanted is not None and system.lower() not in wanted):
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

        self._build_session_tab(nb)
        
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


    def _clear_prospector_reports(self):
        """Clear the prospector reports table for new session"""
        try:
            if hasattr(self, 'tree') and self.tree:
                # Clear all items from prospector reports table
                for item in self.tree.get_children():
                    self.tree.delete(item)
            
            # Also clear the history data so only current session asteroids show up
            self.history = []
        except Exception as e:
            log.error(f"Failed to clear prospector reports: {e}")
    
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
                    "quality_rate": t('tooltips.mineral_quality_rate'),
                    "est_value": t('tooltips.mineral_est_value')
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
            self._update_cargo_full_eta()
            self._update_cargo_value()
            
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
            self._refresh_live_tph_cells()
        except Exception:
            log.exception("Live session summary update failed")

    def _refresh_live_tph_cells(self):
        """The table otherwise refreshes only on new data, so its T/hr would lag the per-second summary"""
        cargo = getattr(self.main_app, 'cargo_monitor', None)
        get_materials = getattr(cargo, 'get_live_session_materials', None)
        elapsed_str = self.session_elapsed.get()
        if not get_materials or not elapsed_str or elapsed_str == "00:00:00":
            return
        tp = elapsed_str.split(":")
        hours = int(tp[0]) + int(tp[1]) / 60 + int(tp[2]) / 3600
        if hours <= 0:
            return
        for mat, tons in (get_materials() or {}).items():
            if tons and tons > 0 and self.stats_tree.exists(mat):
                self.stats_tree.set(mat, "tph", f"{tons / hours:.1f}")

    def _summary_colors(self):
        """Normal and muted text colours of the active theme for the session summary line"""
        from config import load_theme
        from ui.theme import get_theme_colors
        colors = get_theme_colors(load_theme())
        return colors["fg"], colors["fg_muted"]

    def _summary_text(self, asteroids, tracked, hits, tons=0.0, tph=0.0):
        parts = [t('mining_session.summary_asteroids').format(asteroids=asteroids, tracked=tracked, hits=hits)]
        if tons > 0:
            parts.append(t('mining_session.summary_tons').format(tons=f"{tons:.1f}", tph=f"{tph:.1f}"))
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
        refill = getattr(self, 'ring_refill', None)
        if refill is not None and any(evt.get("event") in REFILL_LABEL_EVENTS for evt in events):
            for evt in events:
                refill.add_event(evt, self._current_ring())
            # Runs after this batch has updated the current ring
            self.after(0, self._refresh_refill_label)
        for evt in events:
            ev = evt.get("event")

            # Auto-start session on first prospector limpet launch
            if ev == "LaunchDrone" and evt.get("Type") == "Prospector":
                if self.session_active:
                    self._session_prospector_launches = getattr(self, '_session_prospector_launches', 0) + 1
                elif self.auto_start_on_prospector:
                    # This launch starts the session, so it counts as its first
                    self._pending_prospector_launches = 1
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
                    and not self.startup_processing):
                self.after(100, lambda: self._session_stop(silent=True))

            if ev == "FSDJump" and self.main_app:
                # A hyperspace jump arrives in supercruise without a SupercruiseEntry event
                self.main_app._in_supercruise = True
            elif ev in ("Docked", "Resurrect") and self.main_app:
                # Respawning after death in supercruise writes no SupercruiseExit
                self.main_app._in_supercruise = False
            elif ev in ("LoadGame", "Location") and self.main_app:
                # A new game session can start anywhere without a supercruise event: re-read Status.json on the next cycle
                self.main_app._sc_seeded = False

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

            # Settings are keyed by English names; the internal Name is English in every client
            name_for_lookup = JournalParser.normalize_material_name(_clean_name(m.get("Name") or "") or name)
            eff_th = float(self.min_pct_map.get(name_for_lookup, self.min_pct_map.get(name, th)))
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
            self._stats_sorter.reapply()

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
                summary_text = self._summary_text(total_asteroids, tracked_materials, total_hits,
                                                  live_tons, live_tph)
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
        prices = self._mineral_price_lookup()

        def _value_str(mat, tons):
            return self._format_est_value(self._est_value({mat: tons}, prices))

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
            return t('mining_session.mineral_min_label').format(name=display, pct=f"{thr:g}")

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
                    _quality_str(q_hits, all_hits), _value_str(mat, m_tons)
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
                "0", core_hits_str, _hits_str(all_hits, total_asteroids), "—",
                _value_str(mat, m_tons)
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

    def _mineral_price_lookup(self):
        """{full mineral name: price per ton} from the prices set in Mineral Prices"""
        from config import load_mineral_prices, load_mineral_prices_scope
        from report_analysis import effective_prices
        return effective_prices(load_mineral_prices(), load_mineral_prices_scope())

    def _est_value(self, tons_by_mineral, prices=None):
        """Estimated credits for {mineral: tons}; minerals without a price (and limpets) count as 0"""
        from report_analysis import expand_material_name
        prices = self._mineral_price_lookup() if prices is None else prices
        return sum(tons * prices.get(expand_material_name(to_english(mat)), 0)
                   for mat, tons in (tons_by_mineral or {}).items() if tons and tons > 0)

    def _session_mined_tons(self):
        """{mineral: tons} mined in the current session, or in the last one once it has ended"""
        if self.session_active:
            cargo = getattr(self.main_app, 'cargo_monitor', None)
            try:
                return (cargo.get_live_session_materials() or {}) if cargo else {}
            except Exception:
                return {}
        return {mat: data.get('tons', 0.0) for mat, data in getattr(self, 'last_session_data', {}).items()}

    def _format_est_value(self, value):
        if not value:
            return "—"
        if value >= 1e6:
            return t('report_details.est_value_millions', value=f"{value / 1e6:,.1f}")
        return f"{value:,.0f} cr"

    def _update_cargo_value(self) -> None:
        cargo = getattr(self.main_app, 'cargo_monitor', None)
        items = getattr(cargo, 'cargo_items', None) or {}
        self.cargo_value_credits = self._est_value(items)
        self.cargo_value_var.set(self._format_est_value(self.cargo_value_credits))

    def _open_session_mineral_prices(self):
        cargo = getattr(self.main_app, 'cargo_monitor', None)
        held = [name for name in (getattr(cargo, 'cargo_items', None) or {}) if "limpet" not in name.lower()]
        names = list(self._session_mined_tons().keys()) + held
        self._open_mineral_prices(extra_minerals=[to_english(name) for name in names])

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
    
    def _cargo_full_minutes(self):
        """Minutes until the hold is full at this session's rate, or None if it can't be estimated"""
        if not self.session_active or self.session_paused:
            return None
        cargo = getattr(self.main_app, 'cargo_monitor', None)
        if not cargo:
            return None
        # Limpets count as free room: players launch or dump them to fit more minerals
        free = cargo.max_cargo - (cargo.current_cargo - cargo._get_prospector_count())
        seconds = self._active_seconds()
        tons = cargo.get_live_session_tons()
        # Early rates swing too much to be worth showing
        if free <= 0 or seconds <= 0 or tons <= 0 or (tons < 20 and seconds < 300):
            return None
        return max(1, round(free / (tons / seconds) / 60))

    def _update_cargo_full_eta(self) -> None:
        minutes = self._cargo_full_minutes()
        self.cargo_full_eta_text = None if minutes is None else t('mining_session.eta_minutes').format(minutes=minutes)
        self.cargo_full_eta.set(self.cargo_full_eta_text or "—")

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

    # --- VA file write ---
    def _write_var_text(self, base_without_txt: str, text: str) -> None:
        path = os.path.join(self.vars_dir, base_without_txt + ".txt")
        try:
            _atomic_write_text(path, text)
        except Exception as e:
            log.error("Write failed for %s: %s", path, e)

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

    def _create_statistics_panel(self, parent: ttk.Widget) -> None:
        from session_statistics_panel import SessionStatisticsPanel
        self.session_statistics_panel = SessionStatisticsPanel(parent, self)
