# -*- coding: utf-8 -*-
"""
Hotspot Finder Module for EliteMining
Provides mining hotspot location services with live API data integration
"""
from ui.search_control import SearchControl

import tkinter as tk
from tkinter import ttk, messagebox
import json
import logging
import os
import glob
import threading
import requests
import time
import zlib
import datetime
from typing import Dict, List, Optional, Tuple
import math
import re
from local_database import LocalSystemsDatabase
from user_database import UserDatabase
from edsm_integration import EDSMIntegration
# Localization
try:
    from localization import t, get_ring_types, get_abbr, get_material, to_english
except Exception:
    # Fallback stubs if localization not initialized
    def t(key, **kwargs):
        return key
    def get_ring_types():
        return {'All':'All','Metallic':'Metallic','Rocky':'Rocky','Icy':'Icy','Metal Rich':'Metal Rich'}
    def get_abbr(name):
        return name
    def get_material(name):
        return name
    def to_english(name):
        return name

log = logging.getLogger(__name__)

from ring_finder_search import RingFinderSearchMixin, translate_reserve_level, translate_ring_type
from best_minerals_view import BestMineralsMixin
from acquisition_view import AcquisitionMixin
from merit_miner_view import MeritMinerMixin
from best_mining_view import BestMiningMixin
from ring_edit_dialogs import RingEditDialogsMixin
from ring_finder_actions import RingFinderActionsMixin
from ring_finder_ui import RingFinderUiMixin
from ring_finder_auto import RingFinderAutoMixin
from ring_finder_save import RingFinderSaveMixin

# ToolTip class for showing helpful information
class ToolTip:
    tooltips_enabled = True
    _tooltip_instances = {}
    
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tooltip_window = None
        self.tooltip_timer = None
        
        if widget in ToolTip._tooltip_instances:
            old_tooltip = ToolTip._tooltip_instances[widget]
            try:
                widget.unbind("<Enter>")
                widget.unbind("<Leave>")
                if old_tooltip.tooltip_timer:
                    widget.after_cancel(old_tooltip.tooltip_timer)
            except:
                pass
        
        ToolTip._tooltip_instances[widget] = self
        self.widget.bind("<Enter>", self.on_enter)
        self.widget.bind("<Leave>", self.on_leave)

    def on_enter(self, event=None):
        if self.tooltip_window or not self.text or not ToolTip.tooltips_enabled:
            return
        
        if self.tooltip_timer:
            self.widget.after_cancel(self.tooltip_timer)
        
        self.tooltip_timer = self.widget.after(700, self._show_tooltip)

    def _show_tooltip(self):
        if self.tooltip_window or not self.text or not ToolTip.tooltips_enabled:
            return
            
        try:
            from config import scaled_font
            widget_x = self.widget.winfo_rootx()
            widget_y = self.widget.winfo_rooty()
            widget_height = self.widget.winfo_height()

            x = widget_x + 10
            y = widget_y + widget_height + 8

            self.tooltip_window = tw = tk.Toplevel(self.widget)
            tw.wm_overrideredirect(True)
            tw.wm_geometry(f"+{x}+{y}")
            tw.wm_attributes("-topmost", True)
            tw.lift()

            from ui.tooltip import build_tooltip_label
            build_tooltip_label(tw, self.text, scaled_font(8), 340)
            tw.update()
        except Exception as e:
            self.tooltip_window = None

    def on_leave(self, event=None):
        if self.tooltip_timer:
            self.widget.after_cancel(self.tooltip_timer)
            self.tooltip_timer = None
            
        if self.tooltip_window:
            self.tooltip_window.destroy()
            self.tooltip_window = None

# Ring finder module - searches for ring compositions in Elite Dangerous systems


from column_visibility_helper import ColumnVisibilityMixin


class RingFinder(RingFinderSearchMixin, BestMineralsMixin, AcquisitionMixin, MeritMinerMixin, BestMiningMixin, RingEditDialogsMixin, RingFinderActionsMixin, RingFinderUiMixin, RingFinderAutoMixin, RingFinderSaveMixin,
                 ColumnVisibilityMixin):
    """Mining hotspot finder with EDDB API integration"""
    
    ALL_MINERALS = "All Minerals"  # Constant for "All Minerals" filter (internal key)

    # Minerals present in each ring type but with no hotspot signal of their own (e.g.
    # Osmium in Metal Rich) - hotspot-based ranking can never surface these on its own,
    # since there's no hotspot row to parse. Used by the "Also check" mineral picker in
    # the system-wide Rank Minerals popup to offer only minerals actually mineable
    # somewhere in the target system, based on that system's known ring types.
    NON_HOTSPOT_RING_MINERALS = {
        'Icy': ['Lithium Hydroxide', 'Methanol Monohydrate Crystals', 'Water', 'Liquid Oxygen',
                'Hydrogen Peroxide', 'Methane Clathrate'],
        'Metallic': ['Platinum', 'Osmium', 'Samarium', 'Palladium', 'Gold', 'Praseodymium', 'Silver',
                     'Bertrandite', 'Indite', 'Gallite'],
        'Metal Rich': ['Platinum', 'Osmium', 'Samarium', 'Gold', 'Praseodymium', 'Silver', 'Bertrandite',
                       'Indite', 'Gallite', 'Coltan', 'Uraninite', 'Lepidolite'],
        'Rocky': ['Samarium', 'Indite', 'Gallite', 'Coltan', 'Uraninite', 'Cobalt', 'Lepidolite',
                  'Rutile', 'Bauxite'],
    }

    # Mining method per mineral, keyed by which ring type it's actually being mined in -
    # some minerals (e.g. Platinum) are laser-mineable in one ring type but core-only in
    # another, so a single static "is this mineral core or laser" flag is wrong. Ring
    # types not listed for a mineral mean it isn't present there at all.
    MINING_METHOD_BY_RING = {
        'Void Opals': {'Icy': 'core'},
        'Low Temperature Diamonds': {'Icy': 'both'},
        'Benitoite': {'Rocky': 'core'},
        'Serendibite': {'Metallic': 'core', 'Metal Rich': 'core', 'Rocky': 'core'},
        'Painite': {'Metallic': 'both', 'Metal Rich': 'core'},
        'Musgravite': {'Rocky': 'core'},
        'Grandidierite': {'Icy': 'core'},
        'Alexandrite': {'Icy': 'core', 'Rocky': 'core', 'Metal Rich': 'core'},
        'Monazite': {'Metallic': 'core', 'Metal Rich': 'core', 'Rocky': 'core'},
        'Rhodplumsite': {'Metallic': 'core', 'Metal Rich': 'core'},
        'Platinum': {'Metallic': 'both', 'Metal Rich': 'core'},
        'Osmium': {'Metallic': 'laser', 'Metal Rich': 'laser'},
        'Samarium': {'Metallic': 'laser', 'Metal Rich': 'laser', 'Rocky': 'laser'},
        'Palladium': {'Metallic': 'laser'},
        'Gold': {'Metallic': 'laser', 'Metal Rich': 'laser'},
        'Praseodymium': {'Metallic': 'laser', 'Metal Rich': 'laser'},
        'Bromellite': {'Icy': 'both'},
        'Lithium Hydroxide': {'Icy': 'laser'},
        'Silver': {'Metallic': 'laser', 'Metal Rich': 'laser'},
        'Methanol Monohydrate Crystals': {'Icy': 'laser'},
        'Bertrandite': {'Metallic': 'laser', 'Metal Rich': 'laser'},
        'Indite': {'Metallic': 'laser', 'Metal Rich': 'laser', 'Rocky': 'laser'},
        'Gallite': {'Metallic': 'laser', 'Metal Rich': 'laser', 'Rocky': 'laser'},
        'Coltan': {'Metal Rich': 'laser', 'Rocky': 'laser'},
        'Water': {'Icy': 'laser'},
        'Uraninite': {'Metal Rich': 'laser', 'Rocky': 'laser'},
        'Liquid Oxygen': {'Icy': 'laser'},
        'Cobalt': {'Rocky': 'laser'},
        'Hydrogen Peroxide': {'Icy': 'laser'},
        'Lepidolite': {'Metal Rich': 'laser', 'Rocky': 'laser'},
        'Methane Clathrate': {'Icy': 'laser'},
        'Rutile': {'Rocky': 'laser'},
        'Bauxite': {'Rocky': 'laser'},
    }

    def _is_all_minerals(self, value: str) -> bool:
        """Check if the given value represents 'All Minerals' (handles localized values)"""
        from localization import t
        return value == RingFinder.ALL_MINERALS or value == t('ring_finder.all_minerals')

    def _second_mineral_usable(self) -> bool:
        """The second mineral only combines with a normal search for one specific first mineral."""
        return not (self._is_all_minerals(self.specific_material_var.get())
                    or self.overlaps_only_var.get() or self.res_only_var.get()
                    or self.ring_type_only_var.get())

    def _active_second_material(self):
        """English name of the second mineral for the next search, or None when it doesn't apply."""
        value = self.second_material_var.get()
        if value == t('ring_finder.second_mineral_none') or not self._second_mineral_usable():
            return None
        return self._to_english(value)

    def _update_second_mineral_state(self, *_):
        """Refresh the second mineral list and grey out the row when it can't be used."""
        if not hasattr(self, 'second_material_combo'):
            return
        none = t('ring_finder.second_mineral_none')
        first = self.specific_material_var.get()
        values = [none] + [m for m in self.specific_material_combo['values']
                           if not self._is_all_minerals(m) and m != first]
        self.second_material_combo['values'] = tuple(values)
        if self.second_material_var.get() not in values:
            self.second_material_var.set(none)
        usable = self._second_mineral_usable()
        self.second_material_combo.configure(state="readonly" if usable else "disabled")
        scope_state = "normal" if usable and self.second_material_var.get() != none else "disabled"
        for rb in (self.same_system_rb, self.same_ring_rb):
            rb.configure(state=scope_state)

    def _deselect_on_empty_click(self, event):
        """Deselect all items when clicking on empty space in the results treeview"""
        item = self.results_tree.identify_row(event.y)
        if not item:
            # Clicked on empty space - deselect all
            self.results_tree.selection_remove(*self.results_tree.selection())
            return
        return self._on_density_click(event)
    
    def _select_all_results(self, event=None) -> str:
        """Select all items in the results treeview (Ctrl+A)"""
        all_items = self.results_tree.get_children()
        if all_items:
            self.results_tree.selection_set(all_items)
        return "break"  # Prevent default behavior
    
    def __init__(self, parent_frame: ttk.Frame, prospector_panel=None, app_dir: Optional[str] = None, tooltip_class=None, distance_calculator=None, user_db=None):
        self.parent = parent_frame
        self.prospector_panel = prospector_panel  # Reference to get current system
        self.systems_data = {}  # System coordinates cache
        self.current_system_coords = None
        self.app_dir = app_dir  # Store app_dir for galaxy database access
        self.db_ready = False  # Track database initialization status
        self.distance_calculator = distance_calculator  # Distance calculator for Sol distance
        
        # Use main app's ToolTip class if provided, otherwise use local one
        global ToolTip
        if tooltip_class:
            ToolTip = tooltip_class
        
        # Prepare ring type localization maps (English <-> Localized)
        try:
            ring_map = get_ring_types()
        except Exception:
            ring_map = {'All':'All','Metallic':'Metallic','Rocky':'Rocky','Icy':'Icy','Metal Rich':'Metal Rich'}
        # Ensure deterministic order
        self._ring_type_order = ['All','Metallic','Rocky','Icy','Metal Rich']
        self._ring_type_map = {k: ring_map.get(k, k) for k in self._ring_type_order}
        # Reverse mapping localized->english
        self._ring_type_rev_map = {v:k for k,v in self._ring_type_map.items()}

        # Helper to map localized material display back to English
        self._to_english = to_english
        
        # Initialize local database manager
        self.local_db = LocalSystemsDatabase()
        
        # Initialize user database for hotspot data
        # If user_db is provided (from main app), reuse it to avoid duplicate initialization
        if user_db:
            self.user_db = user_db
            
            # Initialize EDSM integration with the shared database path
            self.edsm = EDSMIntegration(self.user_db.db_path)
        elif app_dir:
            # Use provided app directory to construct database path
            data_dir = os.path.join(app_dir, "data")
            db_path = os.path.join(data_dir, "user_data.db")
            self.user_db = UserDatabase(db_path)
            
            # Initialize EDSM integration for automatic metadata fallback
            self.edsm = EDSMIntegration(db_path)
        else:
            # Fall back to default path resolution
            self.user_db = UserDatabase()
            
            # Initialize EDSM integration with default path
            self.edsm = EDSMIntegration(self.user_db.db_path)
        
        # Verify database is accessible
        self._verify_database_ready()
        
        # Always use local database since it's now bundled with the application
        self.use_local_db = True
        
        # Auto-search monitoring variables
        self.last_monitored_system = None
        self.status_json_path = None
        
        # Cache for search results to avoid unnecessary API calls on refresh
        self._search_cache = None
        
        # Cache for Spansh results to reuse on refresh after save
        self._cached_spansh_results = None
        self._use_cached_spansh = False  # Flag to use cached Spansh instead of API call
        
        # Search generation counter for cancellation (incremented each new search)
        self._search_generation = 0
        
        # Track previous search results for highlighting new entries
        self.previous_results = set()  # Set of (system_name, body_name) tuples
        self.highlight_timer = None  # Timer for fade-out
        self.initial_load = True  # Skip highlighting on first search
        
        # Variables directory for persistence
        from app_utils import get_variables_dir
        self.vars_dir = get_variables_dir()
        
        self.setup_ui()
        
        # Setup status monitoring AFTER UI is created (auto_search_var exists)
        self._setup_status_monitoring()
        
        # Pre-warm Spansh API connection to make first search faster
        self._warmup_spansh_connection()
        
        # Load initial data in background
        threading.Thread(target=self._preload_data, daemon=True).start()
        
        # Note: Auto-search is triggered from main.py at startup
        # Journal scan will refresh results when it completes
    
    def _format_pp_age(self, updated_at: str) -> str:
        """Format an EDDN system_powerplay 'updated_at' timestamp as a short age suffix (e.g. '3d')."""
        from app_utils import format_relative_age
        return format_relative_age(updated_at)

    def _powerplay_display(self, pp_entry: Dict, hotspot: Dict) -> str:
        """PowerPlay cell text for a result row; falls back to the row's own Spansh fields."""
        pp_power = pp_entry.get('controlling_power', '')
        pp_state = pp_entry.get('power_state', '')
        # Age suffix only applies to EDDN cache data (Spansh data has no matching timestamp)
        pp_age = self._format_pp_age(pp_entry.get('updated_at')) if (pp_power or pp_state) else ''
        pp_age_suffix = f" ({pp_age})" if pp_age else ''
        if pp_power == '~none~':
            return (pp_state or t('common.pp_no_power')) + pp_age_suffix
        if not pp_power:
            pp_power = hotspot.get('spansh_pp', '')
        if not pp_state:
            pp_state = hotspot.get('spansh_pp_state', '')
        if pp_power and pp_state:
            return f"{pp_power} / {pp_state}{pp_age_suffix}"
        if pp_power:
            return f"{pp_power}{pp_age_suffix}"
        if pp_state:
            # Known state with confirmed-blank controlling_power (e.g. Unoccupied) -
            # this is real data, not a missing lookup.
            return f"{pp_state}{pp_age_suffix}"
        return t('common.pp_no_data')

    def _sort_hotspots_display(self, hotspot_text: str) -> str:
        """Sort hotspot display string by count (descending), then alphabetically
        
        Args:
            hotspot_text: String like "Sere (1), Beni (2), Mona (3), Musg (2)"
            
        Returns:
            Sorted string like "Mona (3), Beni (2), Musg (2), Sere (1)"
        """
        if not hotspot_text or hotspot_text == "-":
            return hotspot_text
        
        try:
            # Split by comma
            materials = [m.strip() for m in hotspot_text.split(',')]
            
            # Sort by count (descending), then alphabetically
            def sort_key(m):
                try:
                    # Extract count from "Material (X)" format
                    count = int(m.split('(')[1].rstrip(')'))
                    name = m.split(' (')[0]
                    return (-count, name)  # Negative count for descending order
                except:
                    return (0, m)  # Fallback
            
            materials.sort(key=sort_key)
            return ', '.join(materials)
        except:
            return hotspot_text  # Return original if parsing fails
        
    def _results_stripe_group(self, item):
        """Two-mineral results are shaded per system, so each system's rings read as one block."""
        hotspot = getattr(self, '_result_row_hotspots', {}).get(item)
        if hotspot and 'pair_order' in hotspot:
            return hotspot.get('systemName', hotspot.get('system', '')).lower()
        return None

    def _searched_mineral_rank(self, name: str, searched) -> int:
        """Position of name among the searched minerals (len(searched) if not one of them).

        Rows mix full names (Spansh) and short names (local), so both sides are compared shortened too.
        """
        short = self._abbreviate_material_for_display(name)
        for i, mineral in enumerate(searched):
            if self._material_matches(mineral, name) or self._abbreviate_material_for_display(mineral) == short:
                return i
        return len(searched)

    def _abbreviate_material_for_display(self, hotspot_text: str) -> str:
        """Abbreviate material names in hotspot display text for Ring Finder column
        
        Uses centralized abbreviations from material_utils for consistency.
        Supports multiple languages based on game settings.
        """
        from material_utils import abbreviate_material_text
        return abbreviate_material_text(hotspot_text)
    
    def _localize_hotspot_display(self, text: str) -> str:
        """Localize material names in hotspot display text.
        
        Converts English material names to localized versions.
        Handles formats like 'Void Opals (1)' or 'Platinum (2), Painite (1)'
        """
        if not text or text == "-":
            return text
        import re
        # Pattern to match material name with optional count: "Material Name (X)" or just "Material Name"
        pattern = r'([A-Za-z][A-Za-z\s]+?)(\s*\(\d+\))?(?:,\s*|$)'
        
        def replace_material(match):
            material = match.group(1).strip()
            count = match.group(2) or ""
            localized = get_material(material)
            if localized == material:
                # Try abbreviation lookup for short forms
                localized = get_abbr(material)
                if localized == material:
                    return match.group(0)  # No translation found
            return f"{localized}{count}, " if match.group(0).endswith(", ") else f"{localized}{count}"
        
        result = re.sub(pattern, replace_material, text)
        return result.rstrip(", ")
        
    def _sort_column(self, col, reverse):
        """Sort treeview column"""
        # Get all rows
        data = [(self.results_tree.set(child, col), child) for child in self.results_tree.get_children('')]
        
        # Sort data - handle numeric columns specially
        if col in ["Distance", "LS", "Sol Dist", "Visits"]:
            # Numeric sort - handle N/A values
            def sort_key(item):
                val = item[0]
                if val == "No data" or val == "" or val == "-":
                    return float('inf') if not reverse else float('-inf')
                # Remove commas and convert to float
                try:
                    return float(val.replace(',', ''))
                except:
                    return float('inf') if not reverse else float('-inf')
            data.sort(key=sort_key, reverse=reverse)
        elif col == "Reserve":
            # Reserve level sort - custom order
            reserve_order = {"Pristine": 5, "Major": 4, "Common": 3, "Low": 2, "Depleted": 1, "-": 0, "No data": 0, "": 0}
            def sort_key(item):
                val = item[0]
                return reserve_order.get(val, 0)
            data.sort(key=sort_key, reverse=reverse)
        elif col == "PowerPlay":
            # No data / not fetched should sort to the top in ascending order
            no_data_str = t('common.pp_no_data')
            def sort_key(item):
                val = item[0]
                if not val or val == no_data_str:
                    return (0, "")
                return (1, val.lower())
            data.sort(key=sort_key, reverse=reverse)
        elif col == "Density":
            # Unset sorts lowest, then Low < Medium < High < Very Dense
            density_order = {self._density_label(k): i + 1 for i, k in enumerate(self.DENSITY_KEYS)}
            data.sort(key=lambda item: density_order.get(item[0], 0), reverse=reverse)
        elif col == "Last Mined":
            # Chronological sort on "mm/dd/yy HH:MM" display strings; blanks sort last
            import datetime as _dt
            def sort_key(item):
                val = item[0]
                if not val:
                    return _dt.datetime.min if not reverse else _dt.datetime.max
                try:
                    return _dt.datetime.strptime(val, "%m/%d/%y %H:%M")
                except Exception:
                    return _dt.datetime.min if not reverse else _dt.datetime.max
            data.sort(key=sort_key, reverse=reverse)
        elif col == "Hotspots":
            # Hotspots column - extract number from formats like "Plat (2)" or "LTD (3), Plat (2)"
            import re
            def sort_key(item):
                val = item[0]
                if val == "No data" or val == "" or val == "-":
                    return float('inf') if not reverse else float('-inf')
                # Try to extract first number in parentheses
                match = re.search(r'\((\d+)\)', val)
                if match:
                    return int(match.group(1))
                # Fallback: try direct number parse
                try:
                    return float(val.replace(',', ''))
                except:
                    return float('inf') if not reverse else float('-inf')
            data.sort(key=sort_key, reverse=reverse)
        else:
            # String sort
            data.sort(key=lambda x: x[0].lower(), reverse=reverse)
        
        # Rearrange items in sorted order
        for index, (val, child) in enumerate(data):
            self.results_tree.move(child, '', index)
        
        # Update sort direction for next click
        self.sort_reverse[col] = not reverse
        
        # Show the sort arrow on the sorted column only (▲ ascending, ▼ descending)
        from ui.sort_indicator import apply_sort_arrow
        apply_sort_arrow(self.results_tree, col, reverse)
        
    def _update_database_info(self):
        """Update the database info label with total hotspots and systems count"""
        try:
            import sqlite3
            import logging
            logging.getLogger(__name__).debug("[DB INFO] Updating database info from: %s", self.user_db.db_path)
            with sqlite3.connect(self.user_db.db_path) as conn:
                cursor = conn.cursor()
                
                # Count total hotspots (sum of all hotspot counts across all materials)
                cursor.execute("SELECT SUM(hotspot_count) FROM hotspot_data")
                total_hotspots = cursor.fetchone()[0] or 0
                
                # Count unique systems
                cursor.execute("SELECT COUNT(DISTINCT system_name) FROM hotspot_data")
                total_systems = cursor.fetchone()[0]
                
                # Format with thousand separators
                hotspots_str = f"{total_hotspots:,}"
                systems_str = f"{total_systems:,}"
                
                info_text = t('ring_finder.total_hotspots_in_systems').format(hotspots=hotspots_str, systems=systems_str)
                logging.getLogger(__name__).debug("[DB INFO] Setting text: %s", info_text)
                self.db_info_var.set(info_text)
        except Exception as e:
            import logging
            logging.getLogger(__name__).debug("[DB INFO] Error updating database info: %s", e)
            import traceback
            traceback.print_exc()
            self.db_info_var.set(t('ring_finder.total_hotspots_in_systems').format(hotspots="...", systems="..."))
    
    def _on_canvas_configure(self, event):
        """Handle canvas resize to make scrollable frame fill canvas dimensions"""
        canvas_width = event.width
        canvas_height = event.height
        # Make scrollable frame fill entire canvas area
        self.canvas.itemconfig(self.canvas.find_all()[0], width=canvas_width, height=canvas_height)
    
    def _get_available_materials(self):
        """Get alphabetically sorted list of available materials from database"""
        from localization import t
        try:
            import sqlite3
            materials = [t('ring_finder.all_minerals')]  # Always start with localized "All Minerals"
            
            with sqlite3.connect(self.user_db.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT DISTINCT material_name FROM hotspot_data")
                db_materials = cursor.fetchall()
                
                # Convert database materials to display names and collect them
                display_materials = set()  # Use set to automatically deduplicate
                for (material,) in db_materials:
                    display_name = self._format_material_for_display(material)
                    display_materials.add(display_name)
                
                # Convert to sorted list
                display_materials = sorted(display_materials)
                
                # Add sorted materials to the list
                materials.extend(display_materials)
            
            return tuple(materials)
            
        except Exception as e:
            log.warning(f"Warning: Could not load materials from database: {e}")
            # Fallback to hardcoded sorted list
            from localization import t
            return (t('ring_finder.all_minerals'), "Alexandrite", "Benitoite", "Bromellite", "Grandidierite", 
                   "Low Temp.Diamonds", "Monazite", "Musgravite", "Painite", 
                   "Platinum", "Rhodplumsite", "Serendibite", "Tritium", "Void Opals")
    
    def _on_material_changed(self, event=None):
        """Enable/disable min hotspots filter AND update confirmed checkbox based on material selection"""
        selected_material = self.specific_material_var.get()
        
        print(f"[DEBUG] Material changed to: '{selected_material}'")
        
        if self._is_all_minerals(selected_material):
            # Disable min hotspots filter for "All Minerals" - disabled state prevents interaction
            self.min_hotspots_spinbox.configure(state="disabled")
            self.min_hotspots_var.set(1)  # Reset to default (IntVar)
            
            # Enable confirmed checkbox for user control
            if hasattr(self, 'confirmed_checkbox') and self.confirmed_checkbox:
                self.confirmed_checkbox.configure(state="normal", fg="#cccccc")
        else:
            # Enable for specific materials - normal state allows arrow clicks and typing
            self.min_hotspots_spinbox.configure(state="normal")
            
            # Material selected - force confirmed hotspots and disable checkbox
            if hasattr(self, 'confirmed_only_var'):
                self.confirmed_only_var.set(True)
            if hasattr(self, 'confirmed_checkbox') and self.confirmed_checkbox:
                self.confirmed_checkbox.configure(state="disabled", fg="#888888")
    
    def _on_ring_type_changed(self, event=None):
        """Handle Ring Type filter change - disable Ring Type Only checkbox when 'All' is selected"""
        ring_type = self.material_var.get()
        ring_type_english = self._ring_type_rev_map.get(ring_type, ring_type)
        
        if ring_type_english == 'All':
            # Disable "Ring Type Only" checkbox when "All" ring types selected
            # (Ring Type Only doesn't make sense with "All")
            if hasattr(self, 'ring_type_only_var'):
                self.ring_type_only_var.set(False)  # Uncheck it
            if hasattr(self, 'ring_type_only_cb'):
                self.ring_type_only_cb.configure(state="disabled")
            
            # Re-enable Database and Both radio buttons (in case they were disabled by Ring Type Only)
            if hasattr(self, 'data_source_db_rb'):
                self.data_source_db_rb.configure(state="normal")
            if hasattr(self, 'data_source_both_rb'):
                self.data_source_both_rb.configure(state="normal")
        else:
            # Enable "Ring Type Only" checkbox for specific ring types
            if hasattr(self, 'ring_type_only_cb'):
                self.ring_type_only_cb.configure(state="normal")
        if getattr(self, 'mined_only_var', None) is not None and self.mined_only_var.get():
            self._update_mined_only_controls()

    def _update_favourites_only_controls(self):
        """Max Distance / Max Results are ignored in Favourites Only and Mined Only modes, so grey them out."""
        if self.favourites_only_var.get() or self.mined_only_var.get():
            self.distance_combo.configure(state="disabled")
            self.max_results_combo.configure(state="disabled")
            return
        self.max_results_combo.configure(state="readonly")
        distance_locked = self.data_source_var.get() == 'database' and self.pp_state_var.get() != 'Any'
        if not distance_locked:
            self.distance_combo.configure(state="readonly")

    def _on_favourites_only_changed(self):
        self._update_favourites_only_controls()
        self._save_filter_settings()

    def _update_mined_only_controls(self):
        """Mined Only searches local data only, so Spansh, Both and Ring Search are greyed out."""
        if not hasattr(self, 'mined_only_var'):
            return
        if self.mined_only_var.get():
            if self.ring_type_only_var.get():
                self.ring_type_only_var.set(False)
                self._on_ring_type_only_changed()
            if self.data_source_var.get() != 'database':
                self.data_source_var.set('database')
                self._on_data_source_changed()
            for widget in (self.data_source_spansh_rb, self.data_source_both_rb, self.ring_type_only_cb):
                widget.configure(state="disabled")
        else:
            self.data_source_spansh_rb.configure(state="normal")
            if not self.ring_type_only_var.get():
                self.data_source_both_rb.configure(state="normal")
            ring_type = self._ring_type_rev_map.get(self.material_var.get(), self.material_var.get())
            self.ring_type_only_cb.configure(state="disabled" if ring_type == 'All' else "normal")
        self._update_favourites_only_controls()

    def _on_mined_only_changed(self):
        if self.mined_only_var.get():
            source = self.data_source_var.get()
            self._mined_only_stashed_source = source if source != 'database' else None
            self._update_mined_only_controls()
        else:
            self._update_mined_only_controls()
            stashed = getattr(self, '_mined_only_stashed_source', None)
            self._mined_only_stashed_source = None
            if stashed and self.data_source_var.get() == 'database':
                self.data_source_var.set(stashed)
                self._on_data_source_changed()
        self._save_filter_settings()

    def _show_search_overlay(self, system_name: str):
        """Blank the results tree and show a big 'Searching new system...' spinner -
        the small search-button spinner alone was too easy to miss when jumping,
        making stale results from the previous system look current."""
        if not hasattr(self, '_search_overlay'):
            return
        self._search_overlay_index = 0
        self._search_overlay_active = True
        self._search_overlay_system = system_name
        self._search_overlay.grid()
        self._search_overlay.tkraise()
        self._update_search_overlay()

    def _hide_search_overlay(self):
        """Hide the searching overlay, revealing the (now updated) results tree."""
        self._search_overlay_active = False
        if hasattr(self, '_search_overlay') and self._search_overlay.winfo_exists():
            self._search_overlay.grid_remove()

    def _update_search_overlay(self):
        """Advance the overlay's spinner animation frame."""
        if not self._search_overlay_active:
            return
        try:
            char = self._search_overlay_chars[self._search_overlay_index]
            self._search_overlay_label.configure(
                text=t('ring_finder.searching_new_system').format(system=self._search_overlay_system) + f"\n\n{char}")
            self._search_overlay_index = (self._search_overlay_index + 1) % len(self._search_overlay_chars)
            if hasattr(self, 'parent') and self.parent.winfo_exists():
                self.parent.after(100, self._update_search_overlay)
        except Exception:
            self._search_overlay_active = False

    def _format_material_for_display(self, material_name: str) -> str:
        """Format material name for display in dropdown"""
        # Normalize database names to canonical English names first
        normalize_map = {
            'LowTemperatureDiamond': 'Low Temperature Diamonds',
            'Low Temp Diamonds': 'Low Temperature Diamonds',
            'Opal': 'Void Opals',
        }
        canonical_name = normalize_map.get(material_name, material_name)
        
        # Abbreviate long names for dropdown display
        if canonical_name == 'Low Temperature Diamonds':
            return get_abbr(canonical_name)
        
        # Get localized display name
        try:
            display_name = get_material(canonical_name)
        except Exception:
            display_name = canonical_name
        
        return display_name
    
    def _on_pp_power_changed(self, event=None):
        """Keep Power/PP State a valid pair: picking a specific Power with State still on
        'Any' would otherwise query Spansh for that power's entire territory (thousands of
        systems with no state filter), which is far too slow — so auto-pick Fortified for
        them instead of leaving an invalid/slow combination in place. Contested/Expansion
        systems have no controlling power, so picking a Power while one of those is selected
        resets State back to 'Any' instead."""
        if self.pp_power_var.get() != 'Any':
            if self.pp_state_var.get() in ('Contested', 'Expansion'):
                self.pp_state_var.set('Any')
            elif self.pp_state_var.get() == 'Any':
                self.pp_state_var.set('Fortified')
        self._sync_max_distance_for_pp_state()
        self._save_filter_settings()

    def _on_pp_state_changed(self, event=None):
        """Mirror of _on_pp_power_changed: if the user manually resets State back to 'Any'
        while a specific Power is still selected, reset Power too rather than leaving the
        same invalid/slow combination in place. Contested/Expansion have no controlling
        power, so selecting either always forces Power back to 'Any'."""
        if self.pp_state_var.get() in ('Contested', 'Expansion'):
            self.pp_power_var.set('Any')
        elif self.pp_state_var.get() == 'Any' and self.pp_power_var.get() != 'Any':
            self.pp_power_var.set('Any')
        self._sync_max_distance_for_pp_state()
        self._save_filter_settings()

    def _sync_max_distance_for_pp_state(self):
        """Grey out Max Distance and show the real 500 LY search radius whenever a specific
        Power State is selected (_search_worker overrides max_distance to 500 regardless of
        the dropdown for any state) - otherwise the dropdown would keep showing the user's
        picked value (e.g. 200) while a different distance is actually used.
        Only applies for Local Database - Spansh/Both already disable Power State entirely."""
        if not hasattr(self, 'distance_combo') or not hasattr(self, 'data_source_var'):
            return
        if self.data_source_var.get() == 'database' and self.pp_state_var.get() != 'Any':
            if getattr(self, '_pp_distance_override_saved', None) is None:
                self._pp_distance_override_saved = self.distance_var.get()
            self.distance_var.set("500")
            self.distance_combo.configure(state="disabled")
        else:
            self.distance_combo.configure(state="readonly")
            saved = getattr(self, '_pp_distance_override_saved', None)
            if saved is not None:
                self.distance_var.set(saved)
                self._pp_distance_override_saved = None

    def _on_data_source_changed(self):
        """Handle data source radio button change - disable Overlaps/RES for non-database sources"""
        source = self.data_source_var.get()
        if source in ("spansh", "both"):
            # Untick and disable - only applicable for local database
            self.overlaps_only_var.set(False)
            self.res_only_var.set(False)
            self.overlaps_only_cb.configure(state="disabled")
            self.res_only_cb.configure(state="disabled")
            # Remove 300 LY option and cap distance at 200 for Spansh
            if hasattr(self, 'distance_combo'):
                self.distance_combo['values'] = ("10", "20", "30", "50", "100", "150", "200")
                if hasattr(self, 'distance_var') and int(self.distance_var.get() or 200) > 200:
                    self.distance_var.set("200")
            # PowerPlay filtering only works against the local EDDN cache - not available
            # for Spansh/Both, so reset and grey it out, and hide the PowerPlay column.
            self.pp_power_var.set('Any')
            self.pp_state_var.set('Any')
            self.pp_power_combo.configure(state="disabled")
            self.pp_state_combo.configure(state="disabled")
            self._cv_set_force_hidden('ring_finder', 'PowerPlay', True)
            if str(self.spansh_pp_cb.cget('state')) != 'disabled':
                self._spansh_pp_stashed = self.spansh_pp_var.get()
            self.spansh_pp_var.set(False)
            self.spansh_pp_cb.configure(state="disabled")
            self.auto_save_cb.configure(state="normal")
        else:
            # Re-enable for database
            self.auto_save_cb.configure(state="disabled")
            if str(self.spansh_pp_cb.cget('state')) == 'disabled':
                self.spansh_pp_var.set(self._spansh_pp_stashed)
            self.spansh_pp_cb.configure(state="normal")
            self.overlaps_only_cb.configure(state="normal")
            self.res_only_cb.configure(state="normal")
            if hasattr(self, 'distance_combo'):
                self.distance_combo['values'] = ("10", "20", "30", "50", "100", "150", "200")
            self.pp_power_combo.configure(state="readonly")
            self.pp_state_combo.configure(state="readonly")
            self._cv_set_force_hidden('ring_finder', 'PowerPlay', False)

        self._sync_max_distance_for_pp_state()
        self._save_filter_settings()

    def _on_overlaps_only_changed(self):
        """Handle Overlaps Only checkbox change - disable RES Only if enabled"""
        if self.overlaps_only_var.get():
            self.res_only_var.set(False)
    
    def _on_res_only_changed(self):
        """Handle RES Only checkbox change - disable Overlaps Only if enabled"""
        if self.res_only_var.get():
            self.overlaps_only_var.set(False)
    
    def _on_ring_type_only_changed(self):
        """Handle Ring Type Only checkbox change - disable mineral filter when checked"""
        if self.ring_type_only_var.get():
            # Automatically switch to Spansh (Ring Type Only only works with Spansh)
            self.data_source_var.set("spansh")
            self._on_data_source_changed()
            print("[DEBUG] Ring Type Only enabled - switched to Spansh data source")

            # Disable Database and Both radio buttons - only Spansh works with Ring Type Only
            self.data_source_db_rb.configure(state="disabled")
            self.data_source_both_rb.configure(state="disabled")
            
            # Set mineral dropdown to "All Minerals" before disabling
            self._ring_search_stashed_mineral = self.specific_material_var.get()
            self.specific_material_var.set(t('ring_finder.all_minerals'))
            
            # Disable mineral dropdown (specific material) when Ring Type Only is active
            self.specific_material_combo.configure(state="disabled")
            
            # Disable min hotspots filter (not relevant for ring type search)
            self.min_hotspots_spinbox.configure(state="disabled")
            print("[DEBUG] Disabled mineral dropdown and min hotspots")
        else:
            # Re-enable data source radio buttons
            self.data_source_db_rb.configure(state="normal")
            self.data_source_both_rb.configure(state="normal")
            
            # Re-enable mineral dropdown
            self.specific_material_combo.configure(state="readonly")
            print("[DEBUG] Ring Type Only disabled - re-enabled mineral dropdown")
            stashed = getattr(self, '_ring_search_stashed_mineral', None)
            self._ring_search_stashed_mineral = None
            if stashed and self._is_all_minerals(self.specific_material_var.get()):
                self.specific_material_var.set(stashed)
            # Re-enable min hotspots if specific material is selected
            current_material = self.specific_material_var.get()
            if not self._is_all_minerals(current_material):
                self.min_hotspots_spinbox.configure(state="normal")
                print(f"[DEBUG] Re-enabled min hotspots (specific material: {current_material})")
            else:
                self.min_hotspots_spinbox.configure(state="disabled")
                print(f"[DEBUG] Kept min hotspots disabled (All Minerals selected)")
        
    def _preload_data(self):
        """Preload systems data in background"""
        try:
            # winfo_exists() can raise "main thread is not in main loop" if the
            # mainloop hasn't started yet - treat that the same as "still fine, proceed"
            def safe_after(callback):
                try:
                    self.parent.after(0, callback)
                except RuntimeError:
                    pass

            safe_after(lambda: self.status_var.set(t('ring_finder.loading_database')))
            self._load_systems_cache()
            safe_after(lambda: self.status_var.set(t('ring_finder.database_ready')))
        except Exception as ex:
            error_msg = str(ex)
            try:
                self.parent.after(0, lambda msg=error_msg: self.status_var.set(f"Error loading database: {msg}"))
            except Exception:
                pass  # Window already destroyed

    def _warmup_spansh_connection(self):
        """Pre-establish connection to Spansh API to make first search faster"""
        def warmup():
            try:
                import requests
                # Make a minimal request to establish connection
                # Use system name search endpoint (lightweight)
                url = 'https://spansh.co.uk/api/systems/field_values/system_names'
                requests.get(url, params={'q': 'Sol'}, timeout=5)
                print("[SPANSH] Connection pre-warmed successfully")
            except Exception as e:
                # Silently fail - this is just optimization
                log.error(f"[SPANSH] Warmup failed (non-critical): {e}")
        
        # Run in background thread so it doesn't block UI
        threading.Thread(target=warmup, daemon=True).start()
    
    def _check_spansh_status(self, on_result=None):
        """Check Spansh API status in background and update indicator"""
        publish = on_result or self._update_spansh_status
        def _background_check():
            import requests
            def _schedule(status):
                try:
                    self.parent.after(0, lambda: publish(status))
                except (RuntimeError, tk.TclError):
                    pass  # Tkinter loop already stopped — app is shutting down
            try:
                # Test Spansh API with a minimal request
                url = 'https://spansh.co.uk/api/systems/field_values/system_names'
                response = requests.get(url, params={'q': 'Sol'}, timeout=10)
                if response.status_code == 200:
                    _schedule("online")
                else:
                    _schedule("offline")
            except Exception as e:
                log.error(f"[SPANSH STATUS] Check failed: {e}")
                _schedule("offline")
        
        threading.Thread(target=_background_check, daemon=True).start()
    
    def _update_spansh_status(self, status: str):
        """Update Spansh status label - called on UI thread"""
        if status == "online":
            status_text = "🟢 Spansh: Online"
            status_color = "#00ff00"
        else:
            status_text = "🔴 Spansh: Offline"
            status_color = "#ff4444"
        
        if hasattr(self, 'spansh_status_label'):
            self.spansh_status_label.config(text=status_text, fg=status_color)
        top = self.parent.winfo_toplevel()
        if hasattr(top, '_update_sysfinder_spansh_status'):
            top._update_sysfinder_spansh_status(status)
        elif hasattr(top, '_update_footer_indicator'):
            top._update_footer_indicator('spansh', status_text, status_color)

    def _check_eddn_status(self, on_result=None):
        """Check EDDN gateway status in background and update indicator"""
        publish = on_result or self._update_eddn_status
        def _background_check():
            import requests
            def _schedule(status):
                try:
                    self.parent.after(0, lambda: publish(status))
                except (RuntimeError, tk.TclError):
                    pass
            try:
                response = requests.get('https://eddn.edcd.io:4430/', timeout=10)
                # The host root isn't an API endpoint, so any reply below 500 means the gateway is up
                _schedule("offline" if response.status_code >= 500 else "online")
            except requests.exceptions.RequestException:
                _schedule("offline")
        threading.Thread(target=_background_check, daemon=True).start()

    def _update_eddn_status(self, status: str):
        """Update EDDN status label - called on UI thread"""
        if status == "online":
            status_text = "🟢 EDDN: Online"
            status_color = "#00ff00"
        else:
            status_text = "🔴 EDDN: Offline"
            status_color = "#ff4444"
        if hasattr(self, 'eddn_status_label'):
            self.eddn_status_label.config(text=status_text, fg=status_color)
        top = self.parent.winfo_toplevel()
        if hasattr(top, '_update_sysfinder_eddn_status'):
            top._update_sysfinder_eddn_status(status)
        elif hasattr(top, '_update_footer_indicator'):
            top._update_footer_indicator('eddn', status_text, status_color)

    def _update_sol_distance(self, system_name: str):
        """Update distance info label using centralized Distance Calculator"""
        try:
            # Get main app to access centralized distance info
            main_app = None
            if hasattr(self, 'prospector_panel') and hasattr(self.prospector_panel, 'main_app'):
                main_app = self.prospector_panel.main_app
            
            if main_app and hasattr(main_app, 'get_distance_info_text'):
                # Use centralized distance info (already calculated in Distance Calculator tab)
                distance_text = main_app.get_distance_info_text()
                self.distance_info_var.set(distance_text)
            else:
                self.distance_info_var.set("➤ Sol: --- | Home: --- | Fleet Carrier: ---")
        except Exception as e:
            self.distance_info_var.set("➤ Sol: --- | Home: --- | Fleet Carrier: ---")
    
    def _auto_detect_system(self):
        """Auto-detect current system from Elite Dangerous journal"""
        try:
            # Get current system from main app (centralized source)
            current_system = None
            if self.prospector_panel and hasattr(self.prospector_panel, 'main_app'):
                main_app = self.prospector_panel.main_app
                if hasattr(main_app, 'get_current_system'):
                    current_system = main_app.get_current_system()
            
            # Fallback to prospector panel directly
            if not current_system and self.prospector_panel and hasattr(self.prospector_panel, 'last_system'):
                current_system = self.prospector_panel.last_system
            
            if current_system:
                self._system_ac.suppress()
                self.current_system_var.set(current_system)
                self._system_ac.unsuppress()
                self._system_ac.hide()
                self._update_sol_distance(current_system)
                # Check if coordinates exist in cache
                coords = self.systems_data.get(current_system.lower())
                if not coords:
                    # Try StarPos from startup journal scan
                    star_pos = getattr(self.prospector_panel, 'last_system_star_pos', None) if self.prospector_panel else None
                    if star_pos and len(star_pos) == 3:
                        coords = {'x': star_pos[0], 'y': star_pos[1], 'z': star_pos[2]}
                        self.systems_data[current_system.lower()] = coords
                        print(f"[AUTO-DETECT] Cached coords from journal StarPos: {star_pos}")
                if not coords:
                    # Try galaxy database
                    coords = self._get_system_coords_from_galaxy_db(current_system)
                    if coords:
                        self.systems_data[current_system.lower()] = coords
                        print(f"[AUTO-DETECT] Cached coords from galaxy DB for '{current_system}'")
                if not coords:
                    # Try visited systems
                    try:
                        visited_coords = self.user_db._get_coordinates_from_visited_systems(current_system)
                        if visited_coords:
                            coords = {'x': visited_coords[0], 'y': visited_coords[1], 'z': visited_coords[2]}
                            self.systems_data[current_system.lower()] = coords
                            print(f"[AUTO-DETECT] Cached coords from visited systems for '{current_system}'")
                    except Exception:
                        pass
                if coords:
                    self.status_var.set(t('ring_finder.current_system').format(system=current_system))
                else:
                    self.status_var.set(t('ring_finder.coords_not_available').format(system=current_system))
                return
            
            # Fallback: read directly from Status.json
            ed_folder = os.path.expanduser("~\\Saved Games\\Frontier Developments\\Elite Dangerous")
            status_file = os.path.join(ed_folder, "Status.json")
            
            if os.path.exists(status_file):
                with open(status_file, 'r', encoding='utf-8') as f:
                    status_data = json.load(f)
                    if 'SystemName' in status_data:
                        system_name = status_data['SystemName']
                        self.current_system_var.set(system_name)
                        coords = self.systems_data.get(system_name.lower())
                        if not coords:
                            # Try galaxy database
                            coords = self._get_system_coords_from_galaxy_db(system_name)
                            if coords:
                                self.systems_data[system_name.lower()] = coords
                        if not coords:
                            # Try visited systems
                            try:
                                visited_coords = self.user_db._get_coordinates_from_visited_systems(system_name)
                                if visited_coords:
                                    coords = {'x': visited_coords[0], 'y': visited_coords[1], 'z': visited_coords[2]}
                                    self.systems_data[system_name.lower()] = coords
                            except Exception:
                                pass
                        if coords:
                            self.status_var.set(t('ring_finder.current_system').format(system=system_name))
                        else:
                            self.status_var.set(t('ring_finder.coords_not_available').format(system=system_name))
                        return
            
            # Last resort: check latest journal file
            journal_files = glob.glob(os.path.join(ed_folder, "Journal.*.log"))
            if journal_files:
                latest_journal = max(journal_files, key=os.path.getmtime)
                system_name = self._get_system_from_journal(latest_journal)
                if system_name:
                    self.current_system_var.set(system_name)
                    self.status_var.set(t('ring_finder.current_system').format(system=system_name))
                    return
            
            self.status_var.set(t('ring_finder.could_not_detect_system'))
            
        except Exception as e:
            self.status_var.set(f"Auto-detect failed: {e}")
    
    def _get_system_from_journal(self, journal_path: str) -> Optional[str]:
        """Extract current system from journal file"""
        try:
            # Read last few lines to find most recent system
            with open(journal_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
                
            # Check last 50 lines for system events
            for line in reversed(lines[-50:]):
                try:
                    event = json.loads(line.strip())
                    if event.get('event') in ['FSDJump', 'Location', 'StartJump']:
                        if 'StarSystem' in event:
                            return event['StarSystem']
                except:
                    continue
                    
        except Exception as e:
            log.error(f"Error reading journal: {e}")
        
        return None
    
    def _verify_database_ready(self, max_retries=3):
        """Verify database is accessible with retry logic"""
        import time
        
        for attempt in range(max_retries):
            try:
                # Test database connection
                import sqlite3
                with sqlite3.connect(self.user_db.db_path, timeout=5.0) as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT COUNT(*) FROM hotspot_data LIMIT 1")
                    cursor.fetchone()
                
                print(f"[OK] Database verification successful on attempt {attempt + 1}")
                self.db_ready = True
                return True
                
            except sqlite3.OperationalError as e:
                print(f"[WARN] Database not ready (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    time.sleep(0.5)  # Wait before retry
                else:
                    log.error(f"[ERROR] Database verification failed after {max_retries} attempts")
                    self.db_ready = False
                    return False
            except Exception as e:
                log.error(f"[ERROR] Unexpected database error: {e}")
                self.db_ready = False
                return False
    
    def _load_systems_cache(self):
        """Load the saved filter settings once the window is ready.

        systems_data is created in __init__ and kept as is: a journal jump may already have
        cached coordinates in it before this preload thread runs.
        """
        # Schedule tkinter operations on main thread to avoid "main thread is not in main loop" error
        # These operations involve tkinter variable .set() and trace_add() calls
        def _setup_filter_settings_on_main_thread():
            try:
                if not self.parent.winfo_exists():
                    return
                # Load saved filter settings (uses .set() on tkinter variables)
                self._load_filter_settings()

                # Update Ring Type Only checkbox state after loading settings
                # (checkbox might be disabled if ring type was "All" during load)
                self._on_ring_type_changed()

                # Add traces to save settings when they change
                self.material_var.trace_add('write', lambda *args: self._save_filter_settings())
                self.specific_material_var.trace_add('write', lambda *args: self._save_filter_settings())
                self.distance_var.trace_add('write', lambda *args: self._save_filter_settings())
                self.max_results_var.trace_add('write', lambda *args: self._save_filter_settings())
                self.min_hotspots_var.trace_add('write', lambda *args: self._save_filter_settings())
            except Exception as e:
                log.warning(f"Warning: Could not setup filter settings: {e}")
            finally:
                self._filters_loaded = True

        # Called from a background thread before mainloop may have started -
        # winfo_exists() can raise "main thread is not in main loop" here, so skip
        # the pre-check and just try to schedule; after() itself is safe to queue early.
        try:
            self.parent.after(0, _setup_filter_settings_on_main_thread)
        except Exception:
            pass
    
    def _on_material_change(self, event=None):
        """Update confirmed hotspots checkbox when material filter changes"""
        try:
            specific_material = self.specific_material_var.get()
            if not self._is_all_minerals(specific_material):
                # Material selected - force confirmed hotspots and disable checkbox
                self.confirmed_only_var.set(True)
                if self.confirmed_checkbox:
                    self.confirmed_checkbox.configure(state="disabled", fg="#888888")
            else:
                # All materials - enable checkbox for user control
                if self.confirmed_checkbox:
                    self.confirmed_checkbox.configure(state="normal", fg="#cccccc")
        except Exception as e:
            log.warning(f"Warning: Material change handler error: {e}")
    
    def _hotspot_contains_material(self, result, specific_material):
        """Check if a hotspot result contains the requested specific material"""
        if not result.get('has_hotspots', False) or not result.get('hotspot_data'):
            return False
            
        hotspot_data = result.get('hotspot_data', {})
        
        # Check the formatted hotspot display for the material
        system_name = hotspot_data.get('systemName', '')
        body_name = hotspot_data.get('bodyName', '')
        
        if hasattr(self, 'user_db'):
            hotspot_display = self.user_db.format_hotspots_for_display(system_name, body_name)
            
            # Create material abbreviation mapping for checking
            material_abbrevs = {
                'Platinum': ['Pt'],
                'Low Temperature Diamonds': ['LTDs', 'LTD'],
                'Painite': ['Pai'],
                'Alexandrite': ['Alex', 'Al'],
                'Benitoite': ['Ben'],
                'Monazite': ['Mon'],
                'Musgravite': ['Mus'],
                'Serendibite': ['Ser'],
                'Rhodplumsite': ['Rhd'],
                'Bromellite': ['Brom'],
                'Tritium': ['Tri'],
                'Void Opals': ['VO'],
                'Grandidierite': ['Grand']
            }
            
            # Check if the specific material or its abbreviation appears in the hotspot display
            if specific_material in material_abbrevs:
                for abbrev in material_abbrevs[specific_material]:
                    if abbrev in hotspot_display:
                        print(f" DEBUG: Found '{specific_material}' (as {abbrev}) in hotspot: {hotspot_display}")
                        return True
            
            # Also check for full material name (case insensitive)
            if specific_material.lower() in hotspot_display.lower():
                print(f" DEBUG: Found '{specific_material}' (full name) in hotspot: {hotspot_display}")
                return True
                
            print(f" DEBUG: '{specific_material}' not found in hotspot: {hotspot_display}")
            print(f" DEBUG: Looking for abbreviations: {material_abbrevs.get(specific_material, [])} in: {hotspot_display}")
        
        return False
    
    def _reset_filters(self, reset_powerplay=False, keep_data_source=False):
        """Reset all filters to default values. The PowerPlay lookup tick is only cleared
        when the user presses Reset Filters; the automatic resets (startup, each jump) keep it,
        and keep the Data Source too."""
        # Max Distance / Max Results - back to the 50/50 default (auto-search on jump
        # relies on this so it always searches a fixed radius, not whatever distance
        # was left over from a manual search).
        if hasattr(self, 'distance_var'):
            self.distance_var.set("50")
        if hasattr(self, 'max_results_var'):
            self.max_results_var.set("100")
        # A remembered pre-Power-State distance would otherwise overwrite the 50 below
        self._pp_distance_override_saved = None

        # Ring Type
        self.material_var.set(t('ring_finder.all'))
        
        # Reserve
        self.reserve_var.set(t('ring_finder.reserve_pristine'))
        
        # Mineral
        self.specific_material_var.set(t('ring_finder.all_minerals'))
        self.second_material_var.set(t('ring_finder.second_mineral_none'))
        self.second_scope_var.set("system")

        # Data Source - Local, unless kept; Mined Only's forced Local gives way to the source it replaced
        source = "database"
        if keep_data_source:
            source = ((self.mined_only_var.get() and getattr(self, '_mined_only_stashed_source', None))
                      or self.data_source_var.get())
        self.data_source_var.set(source)
        if reset_powerplay:
            # Switching back from Spansh/Both restores the stashed PowerPlay tick, so clear it too
            self._spansh_pp_stashed = False
        self._on_data_source_changed()
        if reset_powerplay:
            self.spansh_pp_var.set(False)
        
        # Unvisited Only
        if hasattr(self, 'unvisited_only_var'):
            self.unvisited_only_var.set(False)

        # Favourites Only
        if hasattr(self, 'favourites_only_var'):
            self.favourites_only_var.set(False)
            self.mined_only_var.set(False)
            self._mined_only_stashed_source = None
            self._update_mined_only_controls()

        # Overlaps Only
        if hasattr(self, 'overlaps_only_var'):
            self.overlaps_only_var.set(False)
        
        # RES Only
        if hasattr(self, 'res_only_var'):
            self.res_only_var.set(False)
        
        # Min Hotspots
        if hasattr(self, 'min_hotspots_var'):
            self.min_hotspots_var.set(1)
        
        # Ring Search (Spansh)
        if hasattr(self, 'ring_type_only_var'):
            self.ring_type_only_var.set(False)
            self._on_ring_type_only_changed()

        # PowerPlay filters
        if hasattr(self, 'pp_power_var'):
            self.pp_power_var.set('Any')
        if hasattr(self, 'pp_state_var'):
            self.pp_state_var.set('Any')
        self._sync_max_distance_for_pp_state()

        # Save the reset state
        self._save_filter_settings()
        
        # Update status
        self.status_var.set(t('ring_finder.filters_reset'))
    
    def _save_filter_settings(self, event=None):
        """Save current filter settings to config"""
        # Saves before the startup load would overwrite stored values with widget defaults
        if not getattr(self, '_filters_loaded', False):
            return
        try:
            from config import save_ring_finder_filters
            
            # Save canonical English identifiers to settings
            max_results_value = self.max_results_var.get()

            # Convert localized reserve level back to English for storage
            reserve_value = self.reserve_var.get()
            reserve_map_to_english = {
                t('ring_finder.all_reserves'): 'All',
                t('ring_finder.reserve_pristine'): 'Pristine',
                t('ring_finder.reserve_major'): 'Major',
                t('ring_finder.reserve_common'): 'Common',
                t('ring_finder.reserve_low'): 'Low',
                t('ring_finder.reserve_depleted'): 'Depleted'
            }
            reserve_english = reserve_map_to_english.get(reserve_value, 'Pristine')
            
            # Never persist the 500 LY PowerPlay-state override - save the user's real
            # picked distance (stashed by _sync_max_distance_for_pp_state while the
            # override is active), not whatever the greyed-out dropdown currently shows.
            distance_to_save = getattr(self, '_pp_distance_override_saved', None)
            if distance_to_save is None:
                distance_to_save = self.distance_var.get()

            settings = {
                "ring_type": self._ring_type_rev_map.get(self.material_var.get(), self.material_var.get()),
                "specific_material": self._to_english(self.specific_material_var.get()),
                "second_material": ("" if self.second_material_var.get() == t('ring_finder.second_mineral_none')
                                    else self._to_english(self.second_material_var.get())),
                "second_scope": self.second_scope_var.get(),
                "distance": distance_to_save,
                "max_results": max_results_value,
                "min_hotspots": self.min_hotspots_var.get(),
                # A jump's Local-only auto-search shows Local only while it runs
                "data_source": getattr(self, '_saved_data_source', None) or self.data_source_var.get(),
                "unvisited_only": self.unvisited_only_var.get(),  # Save unvisited filter
                "favourites_only": self.favourites_only_var.get(),  # Save favourites filter
                "mined_only": self.mined_only_var.get(),
                "reserve": reserve_english,  # Save reserve filter
                "reference_system": self.system_var.get(),  # Save last reference system
                "pp_power": self.pp_power_var.get() if hasattr(self, 'pp_power_var') else 'Any',
                "pp_state": self.pp_state_var.get() if hasattr(self, 'pp_state_var') else 'Any',
                "spansh_pp_lookup": self._spansh_pp_stashed if str(self.spansh_pp_cb.cget('state')) == 'disabled' else self.spansh_pp_var.get(),
                "auto_save_new": self.auto_save_var.get()
            }
            
            save_ring_finder_filters(settings)
            
        except Exception:
            log.exception("Saving Ring Finder filters failed")
    
    def _load_filter_settings(self):
        """Load filter settings from config"""
        try:
            from config import load_ring_finder_filters
            
            settings = load_ring_finder_filters()
            if not settings:
                return
            
            # Restore settings (convert stored English identifiers to localized display)
            if "ring_type" in settings:
                self.material_var.set(self._ring_type_map.get(settings["ring_type"], settings["ring_type"]))
            if "specific_material" in settings:
                try:
                    # Convert stored canonical name to display format (e.g., "Low Temperature Diamonds" -> "Low Temp.Diamonds")
                    display_name = self._format_material_for_display(settings["specific_material"])
                    self.specific_material_var.set(display_name)
                except Exception:
                    self.specific_material_var.set(settings["specific_material"])
            if settings.get("second_material"):
                # Unknown names fall back to None in _update_second_mineral_state
                self.second_material_var.set(self._format_material_for_display(settings["second_material"]))
            if settings.get("second_scope") in ("system", "ring"):
                self.second_scope_var.set(settings["second_scope"])
            if "distance" in settings:
                # Guard against a stale 500 saved by an earlier bug (the PowerPlay-state
                # override leaking into the saved distance) - fall back to a normal default
                # rather than restoring an option that isn't even in the dropdown's values.
                saved_distance = settings["distance"]
                if str(saved_distance) not in ("10", "20", "30", "50", "100", "150", "200"):
                    saved_distance = "50"
                self.distance_var.set(saved_distance)
            if "max_results" in settings:
                max_results_value = settings["max_results"]
                # "All" was replaced by a 200 cap - map old saved settings to it
                if max_results_value in ("All", t('common.all')):
                    max_results_value = "200"
                self.max_results_var.set(max_results_value)
            if "min_hotspots" in settings:
                self.min_hotspots_var.set(settings["min_hotspots"])
            self.spansh_pp_var.set(settings.get("spansh_pp_lookup", False))
            self.auto_save_var.set(settings.get("auto_save_new", False))
            if "data_source" in settings:
                # Restore data source preference (default to "both" if not saved)
                self.data_source_var.set(settings.get("data_source", "both"))
                self._on_data_source_changed()
            if "unvisited_only" in settings:
                self.unvisited_only_var.set(settings.get("unvisited_only", False))
            if "favourites_only" in settings or "mined_only" in settings:
                self.favourites_only_var.set(settings.get("favourites_only", False))
                self.mined_only_var.set(settings.get("mined_only", False))
                self._update_mined_only_controls()
            if "reserve" in settings:
                # Convert English reserve level back to localized display
                reserve_map_to_localized = {
                    'All': t('ring_finder.all_reserves'),
                    'Pristine': t('ring_finder.reserve_pristine'),
                    'Major': t('ring_finder.reserve_major'),
                    'Common': t('ring_finder.reserve_common'),
                    'Low': t('ring_finder.reserve_low'),
                    'Depleted': t('ring_finder.reserve_depleted')
                }
                reserve_localized = reserve_map_to_localized.get(settings["reserve"], t('ring_finder.reserve_pristine'))
                self.reserve_var.set(reserve_localized)
            if "pp_power" in settings and hasattr(self, 'pp_power_var'):
                self.pp_power_var.set(settings.get("pp_power", "Any"))
            if "pp_state" in settings and hasattr(self, 'pp_state_var'):
                self.pp_state_var.set(settings.get("pp_state", "Any"))
            # A saved combination from before Power required a real State is invalid now —
            # normalize it the same way the live dropdown handlers would.
            if hasattr(self, 'pp_power_var') and hasattr(self, 'pp_state_var'):
                if self.pp_power_var.get() != 'Any' and self.pp_state_var.get() == 'Any':
                    self.pp_state_var.set('Fortified')
                self._sync_max_distance_for_pp_state()
            # Restore last reference system only if journal hasn't already set one
            if "reference_system" in settings and settings["reference_system"]:
                if not self.system_var.get():
                    self.system_var.set(settings["reference_system"])
            
        except Exception:
            log.exception("Loading Ring Finder filters failed")
    
    def _get_all_overlaps_for_search(self, reference_system: str, reference_coords: Dict, specific_material: str) -> List[Dict]:
        """Get all overlap entries for Overlaps Only mode (no distance filter)
        
        Args:
            reference_system: Current reference system name
            reference_coords: Reference system coordinates for distance calculation
            specific_material: Material filter (or "All Minerals")
            
        Returns:
            List of all overlap hotspot entries sorted by distance
        """
        import sqlite3
        import math
        
        try:
            overlaps = []
            coord_cache = {}  # Cache for galaxy database lookups
            seen_rings = set()  # Track which rings we've already added
            
            with sqlite3.connect(self.user_db.db_path) as conn:
                cursor = conn.cursor()
                
                # Query overlap entries
                if self._is_all_minerals(specific_material):
                    cursor.execute('''
                        SELECT system_name, body_name, material_name, overlap_tag,
                               ring_type, ls_distance, reserve_level, x_coord, y_coord, z_coord, hotspot_count
                        FROM hotspot_data 
                        WHERE overlap_tag IS NOT NULL
                    ''')
                else:
                    cursor.execute('''
                        SELECT system_name, body_name, material_name, overlap_tag,
                               ring_type, ls_distance, reserve_level, x_coord, y_coord, z_coord, hotspot_count
                        FROM hotspot_data 
                        WHERE overlap_tag IS NOT NULL AND material_name = ?
                    ''', (specific_material,))
                
                rows = cursor.fetchall()
            
            for row in rows:
                system_name, body_name, material_name, overlap_tag, ring_type, ls_distance, reserve_level, x, y, z, hotspot_count = row
                
                # Skip if we've already added this ring (avoid duplicates when multiple materials have overlaps)
                ring_key = (system_name, body_name)
                if ring_key in seen_rings:
                    continue
                seen_rings.add(ring_key)
                
                # Try to get coordinates if missing
                if x is None or y is None or z is None:
                    # Check cache first
                    if system_name in coord_cache:
                        coords = coord_cache[system_name]
                    else:
                        # Try galaxy database
                        coords = self._get_system_coords_from_galaxy_db(system_name)
                        coord_cache[system_name] = coords
                    
                    if coords:
                        x, y, z = coords['x'], coords['y'], coords['z']
                
                # Calculate distance
                distance = 999.9
                if reference_coords and x is not None and y is not None and z is not None:
                    distance = math.sqrt((x - reference_coords['x'])**2 + (y - reference_coords['y'])**2 + (z - reference_coords['z'])**2)
                    distance = round(distance, 1)
                
                # Format LS distance
                ls_display = "No data"
                if ls_distance is not None and ls_distance != 0:
                    try:
                        ls_display = f"{int(float(ls_distance)):,}"
                    except:
                        pass
                else:
                    # Try to get LS from another hotspot entry for the same ring
                    try:
                        with sqlite3.connect(self.user_db.db_path) as conn2:
                            cursor2 = conn2.cursor()
                            cursor2.execute('''
                                SELECT ls_distance FROM hotspot_data 
                                WHERE system_name = ? AND body_name = ? AND ls_distance IS NOT NULL AND ls_distance > 0
                                LIMIT 1
                            ''', (system_name, body_name))
                            result = cursor2.fetchone()
                            if result and result[0]:
                                ls_display = f"{int(float(result[0])):,}"
                    except:
                        pass
                
                # Get ALL hotspots for this ring and format them for display
                # If a specific material is selected, filter hotspot display to that material only
                mat_filter = specific_material if not self._is_all_minerals(specific_material) else None
                hotspots_display = self._get_ring_hotspots_display(system_name, body_name, material_filter=mat_filter)
                
                overlaps.append({
                    'systemName': system_name,
                    'bodyName': body_name,
                    'type': hotspots_display,  # Use formatted hotspots display
                    'count': hotspot_count or 0,
                    'distance': distance,
                    'ring_type': translate_ring_type(ring_type) if ring_type else "No data",
                    'ls': ls_display,  # Display uses 'ls' key
                    'ls_distance': ls_distance,  # Keep raw value for EDSM compatibility
                    'reserve': translate_reserve_level(reserve_level) if reserve_level else '',  # Translate reserve level
                    'data_source': 'Overlap Database',
                    'overlap_tag': overlap_tag
                })
            
            # Sort by distance
            overlaps.sort(key=lambda x: x.get('distance', 999.9))
            
            return overlaps
            
        except Exception as e:
            log.error(f"Error getting overlaps for search: {e}")
            return []
    
    def _get_ring_hotspots_display(self, system_name: str, body_name: str, material_filter: str = None) -> str:
        """Get formatted hotspots display for a ring (e.g., 'Plat (3), Pain (2)')
        
        Args:
            system_name: Star system name
            body_name: Ring body name
            material_filter: Optional - only show this specific material in output
            
        Returns:
            Formatted string of all hotspots in the ring
        """
        import sqlite3
        try:
            with sqlite3.connect(self.user_db.db_path) as conn:
                cursor = conn.cursor()
                # Get all materials for this ring, including those with count 0
                # Also check for res_tag or overlap_tag to know if it's a known hotspot
                cursor.execute('''
                    SELECT material_name, hotspot_count, res_tag, overlap_tag 
                    FROM hotspot_data 
                    WHERE system_name = ? AND body_name = ?
                    ORDER BY hotspot_count DESC, material_name
                ''', (system_name, body_name))
                rows = cursor.fetchall()
            
            if not rows:
                return "-"
            
            parts = []
            for material_name, count, res_tag, overlap_tag in rows:
                # If a specific material filter is set, only show that material
                if material_filter and material_name != material_filter:
                    continue
                if count == 0:
                    # Explicitly edited to 0 - don't show this material at all
                    continue
                abbr = self._abbreviate_material_for_display(material_name)
                if count and count > 0:
                    parts.append(f"{abbr} ({count})")
                elif res_tag or overlap_tag:
                    # CSV-imported RES/Overlap entries - show (1) as minimum
                    parts.append(f"{abbr} (1)")
                else:
                    # Other entries without count - just show material
                    parts.append(abbr)
            
            return ", ".join(parts) if parts else "-"
            
        except Exception as e:
            log.error(f"Error getting ring hotspots display: {e}")
            return "-"
    
    def _get_all_res_for_search(self, reference_system: str, reference_coords: Dict, specific_material: str) -> List[Dict]:
        """Get all RES site entries for RES Only mode (no distance filter)
        
        Args:
            reference_system: Current reference system name
            reference_coords: Reference system coordinates for distance calculation
            specific_material: Material filter (or "All Minerals")
            
        Returns:
            List of all RES site hotspot entries sorted by distance
        """
        import sqlite3
        import math
        
        try:
            res_sites = []
            coord_cache = {}  # Cache for galaxy database lookups
            seen_rings = set()  # Track which rings we've already added
            
            with sqlite3.connect(self.user_db.db_path) as conn:
                cursor = conn.cursor()
                
                # Query RES entries
                if self._is_all_minerals(specific_material):
                    cursor.execute('''
                        SELECT system_name, body_name, material_name, res_tag, overlap_tag,
                               ring_type, ls_distance, reserve_level, x_coord, y_coord, z_coord, hotspot_count
                        FROM hotspot_data 
                        WHERE res_tag IS NOT NULL
                    ''')
                else:
                    cursor.execute('''
                        SELECT system_name, body_name, material_name, res_tag, overlap_tag,
                               ring_type, ls_distance, reserve_level, x_coord, y_coord, z_coord, hotspot_count
                        FROM hotspot_data 
                        WHERE res_tag IS NOT NULL AND material_name = ?
                    ''', (specific_material,))
                
                rows = cursor.fetchall()
            
            for row in rows:
                system_name, body_name, material_name, res_tag, overlap_tag, ring_type, ls_distance, reserve_level, x, y, z, hotspot_count = row
                
                # Skip if we've already added this ring (avoid duplicates when multiple materials have RES)
                ring_key = (system_name, body_name)
                if ring_key in seen_rings:
                    continue
                seen_rings.add(ring_key)
                
                # Try to get coordinates if missing
                if x is None or y is None or z is None:
                    # Check cache first
                    if system_name in coord_cache:
                        coords = coord_cache[system_name]
                    else:
                        # Try galaxy database
                        coords = self._get_system_coords_from_galaxy_db(system_name)
                        coord_cache[system_name] = coords
                    
                    if coords:
                        x, y, z = coords['x'], coords['y'], coords['z']
                
                # Calculate distance
                distance = 999.9
                if reference_coords and x is not None and y is not None and z is not None:
                    distance = math.sqrt((x - reference_coords['x'])**2 + (y - reference_coords['y'])**2 + (z - reference_coords['z'])**2)
                    distance = round(distance, 1)
                
                # Format LS distance
                ls_display = "No data"
                if ls_distance is not None and ls_distance != 0:
                    try:
                        ls_display = f"{int(float(ls_distance)):,}"
                    except:
                        pass
                else:
                    # Try to get LS from another hotspot entry for the same ring
                    try:
                        with sqlite3.connect(self.user_db.db_path) as conn2:
                            cursor2 = conn2.cursor()
                            cursor2.execute('''
                                SELECT ls_distance FROM hotspot_data 
                                WHERE system_name = ? AND body_name = ? AND ls_distance IS NOT NULL AND ls_distance > 0
                                LIMIT 1
                            ''', (system_name, body_name))
                            result = cursor2.fetchone()
                            if result and result[0]:
                                ls_display = f"{int(float(result[0])):,}"
                    except:
                        pass
                
                # Get ALL hotspots for this ring and format them for display
                # If a specific material is selected, filter hotspot display to that material only
                mat_filter = specific_material if not self._is_all_minerals(specific_material) else None
                hotspots_display = self._get_ring_hotspots_display(system_name, body_name, material_filter=mat_filter)
                
                # Abbreviate RES tag for display
                res_display = self._abbreviate_res_tag(res_tag)
                
                res_sites.append({
                    'systemName': system_name,
                    'bodyName': body_name,
                    'type': hotspots_display,  # Use formatted hotspots display
                    'count': hotspot_count or 0,
                    'distance': distance,
                    'ring_type': translate_ring_type(ring_type) if ring_type else "No data",
                    'ls': ls_display,
                    'ls_distance': ls_distance,
                    'reserve': translate_reserve_level(reserve_level) if reserve_level else '',  # Translate reserve level
                    'data_source': 'RES Database',
                    'overlap_tag': overlap_tag,
                    'res_tag': res_display
                })
            
            # Sort by distance
            res_sites.sort(key=lambda x: x.get('distance', 999.9))
            
            return res_sites
            
        except Exception as e:
            log.error(f"Error getting RES sites for search: {e}")
            return []
    
    def _abbreviate_res_tag(self, res_tag: str) -> str:
        """Abbreviate RES tag for display
        
        Args:
            res_tag: Full RES type (Hazardous, High, Low)
            
        Returns:
            Abbreviated string (Haz, High, Low)
        """
        if not res_tag:
            return ""
        
        abbreviations = {
            'Hazardous': 'HAZ',
            'hazardous': 'HAZ',
            'High': 'High',
            'high': 'High',
            'Low': 'Low',
            'low': 'Low'
        }
        
        return abbreviations.get(res_tag, res_tag)
    
    def _reset_search_button(self):
        """Restore the search button to its normal "Search" label/state after a search ends."""
        if not self.parent.winfo_exists():
            return
        self._search_in_progress = False
        self.search_btn.configure(text=t('ring_finder.search'))
        if getattr(self, '_saved_data_source', None):
            self.data_source_var.set(self._saved_data_source)
            self._saved_data_source = None
        self._hide_search_overlay()

    def _build_modern_search_layout(self, sf, ring_lbl, reserve_lbl, mineral_lbl, power_lbl,
                                    row3, rf1, rf2, misc):
        """Modern theme: primary filters on one row, secondary filters in a collapsible 'More filters' panel.
        Re-grids the widgets built by setup_ui; variables, callbacks and values are untouched."""
        from config import scaled_px
        for w in (ring_lbl, self.material_combo, mineral_lbl, self.specific_material_combo, reserve_lbl,
                  self.reserve_combo, power_lbl, self.pp_power_combo, row3, rf1, rf2, misc):
            w.grid_forget()
        pr = self._rf_primary
        pr.grid(row=1, column=0, columnspan=7, sticky="ew", padx=5, pady=(4, 2))
        mineral_lbl.pack(in_=pr, side="left", padx=(0, 5))
        self.specific_material_combo.pack(in_=pr, side="left", padx=(0, 14))
        ring_lbl.pack(in_=pr, side="left", padx=(0, 5))
        self.material_combo.pack(in_=pr, side="left", padx=(0, 14))
        self._rf_dist.pack(in_=pr, side="left", padx=(0, 6))
        self._rf_actions.pack(in_=pr, side="left", padx=(8, 0))
        for b in self._rf_actions.winfo_children():
            b.pack(side="left", padx=(0, 8))

        # Second mineral row directly under Mineral; equal label widths line the two boxes up
        label_chars = max(len(mineral_lbl.cget('text')), len(self._second_mineral_lbl.cget('text')))
        mineral_lbl.configure(width=label_chars)
        self._second_mineral_lbl.configure(width=label_chars)
        self._rf_second.grid(row=2, column=0, columnspan=7, sticky="w", padx=5, pady=(4, 2))

        misc.grid(row=3, column=0, columnspan=7, sticky="ew", padx=5, pady=(8, 2))

        more = self._rf_more
        reserve_lbl.grid(in_=more, row=0, column=0, sticky="w", padx=(0, 5), pady=3)
        self.reserve_combo.grid(in_=more, row=0, column=1, sticky="w", padx=(0, 18), pady=3)
        power_lbl.grid(in_=more, row=0, column=2, sticky="w", padx=(0, 5), pady=3)
        self.pp_power_combo.grid(in_=more, row=0, column=3, sticky="w", padx=(0, 18), pady=3)
        row3.grid(in_=more, row=0, column=4, sticky="w", pady=3)
        self._rf_flags.grid(in_=more, row=1, column=0, columnspan=2, sticky="w", pady=3)
        rf1.grid(in_=more, row=1, column=2, columnspan=3, sticky="w", pady=3)
        rf2.grid(in_=more, row=2, column=0, columnspan=5, sticky="w", pady=3)

        for var in (self.reserve_var, self.pp_power_var, self.pp_state_var, self.unvisited_only_var,
                    self.favourites_only_var, self.mined_only_var, self.overlaps_only_var, self.res_only_var,
                    self.ring_type_only_var, self.max_results_var):
            var.trace_add("write", self._refresh_more_btn)
        self._refresh_more_btn()

    def _active_filter_count(self):
        """Number of secondary filters currently differing from their defaults."""
        checks = (
            self.reserve_var.get() != t('ring_finder.reserve_pristine'),
            self.pp_power_var.get() != 'Any',
            self.pp_state_var.get() != 'Any',
            bool(self.unvisited_only_var.get()),
            bool(self.favourites_only_var.get()),
            bool(self.mined_only_var.get()),
            bool(self.overlaps_only_var.get()),
            bool(self.res_only_var.get()),
            bool(self.ring_type_only_var.get()),
            self.max_results_var.get() != "100",
        )
        return sum(checks)

    def _refresh_more_btn(self, *_):
        if not getattr(self, '_more_btn', None):
            return
        n = self._active_filter_count()
        text = t('ring_finder.more_filters') + (f" ({n})" if n else "")
        self._more_btn.configure(text=text + (" \u25b4" if self._more_open else " \u25be"))

    def _toggle_more_filters(self):
        self._more_open = not self._more_open
        if self._more_open:
            self._rf_more.grid(row=4, column=0, columnspan=7, sticky="w", padx=5, pady=(0, 2))
        else:
            self._rf_more.grid_remove()
        self._refresh_more_btn()


    def _rf_button(self, parent, primary=False, **kw):
        """tk.Button, or a rounded flat button when the Modern theme is active."""
        from app_utils import create_action_button
        return create_action_button(parent, primary=primary, **kw)

    def _on_search_btn_clicked(self):
        """Search button click handler. Starts a search normally; while a search is already
        running, the button doubles as Stop — clicking it cancels the in-flight search
        instead of starting another one."""
        if self._search_in_progress:
            print(f"[SEARCH] Stop clicked - cancelling search gen {self._search_generation}")
            self._stopped_generation = self._search_generation  # Marks this as a user Stop, not a superseding search
            self._search_generation += 1  # Any in-flight worker's generation check now fails
            self._reset_search_button()
        else:
            self._show_results_view('hotspots')
            self.search_hotspots()

    @staticmethod
    def _ring_location_display(system_name: str, ring_name: str) -> str:
        """Ring name without the system prefix, as shown in the Planet/Ring column."""
        location = ring_name
        if location.lower().startswith(system_name.lower()):
            location = location[len(system_name):].strip()
            if location and location[0] in ['-', ' ']:
                location = location[1:].strip()
        return location

    def _update_results(self, hotspots: List[Dict]):
        """Update results treeview with hotspot data"""
        generation = (self._search_generation, object())
        self._results_generation = generation
        import time
        print(f"[SEARCH] _update_results() starting NOW with {len(hotspots)} hotspots at {time.time():.1f}")
        # Store results in cache for future use (e.g., refresh after save to database)
        self._search_cache = hotspots

        # Bulk-prefetch visit counts for unvisited filter (avoids per-row DB connections)
        _all_systems_early = list({h.get('systemName', h.get('system', '')) for h in hotspots if h.get('systemName', h.get('system', ''))})
        _early_visit_counts = self.user_db.bulk_get_visit_counts(_all_systems_early) if _all_systems_early else {}

        # Filter for unvisited systems if checkbox is enabled
        if self.unvisited_only_var.get():
            hotspots = [h for h in hotspots
                        if _early_visit_counts.get(h.get('systemName', h.get('system', '')), 0) == 0]
            print(f"[FILTER] Unvisited Only: {len(hotspots)} systems with 0 visits")

        # Bulk-prefetch favourite flags for favourite indicator/filter (avoids per-row DB connections)
        _early_favourites = self.user_db.bulk_get_favourites_for_rings(_all_systems_early) if _all_systems_early else {}

        # Filter for favourite rings if checkbox is enabled
        if self.favourites_only_var.get():
            def _is_favourite_hotspot(h):
                sys_name = h.get('systemName', h.get('system', ''))
                ring_name = h.get('bodyName', h.get('ring', ''))
                norm_ring = self.user_db._normalize_body_name(ring_name, sys_name) if hasattr(self.user_db, '_normalize_body_name') else ring_name
                return _early_favourites.get((sys_name, norm_ring), False)
            hotspots = [h for h in hotspots if _is_favourite_hotspot(h)]
            print(f"[FILTER] Favourites Only: {len(hotspots)} favourite rings")

        # Mined Only: rings with a Last Mined date (mining report or manual date)
        if self.mined_only_var.get():
            mined = {}
            if _all_systems_early and self.prospector_panel and hasattr(self.prospector_panel, 'get_last_mined_lookup'):
                mined = self.prospector_panel.get_last_mined_lookup(_all_systems_early)
            manual = self.user_db.bulk_get_ring_last_mined() if _all_systems_early else {}

            def _is_mined_hotspot(h):
                sys_name = h.get('system', h.get('systemName', ''))
                ring_name = h.get('ring', h.get('bodyName', ''))
                norm_ring = self.user_db._normalize_body_name(ring_name, sys_name) if hasattr(self.user_db, '_normalize_body_name') else ring_name
                return ((sys_name, self._ring_location_display(sys_name, ring_name)) in mined
                        or bool(manual.get((sys_name, norm_ring))))
            hotspots = [h for h in hotspots if _is_mined_hotspot(h)]

        # Filter by Reserve level if not "All"
        reserve_filter = self.reserve_var.get()
        if reserve_filter and reserve_filter != t('ring_finder.all_reserves'):
            filtered_hotspots = []
            for hotspot in hotspots:
                # Get reserve level from hotspot data
                reserve = hotspot.get('reserve', '')
                
                # Match specific reserve level (Pristine, Major, Common, Low, Depleted)
                if reserve == reserve_filter:
                    filtered_hotspots.append(hotspot)
            
            hotspots = filtered_hotspots
            print(f"[FILTER] Reserve '{reserve_filter}': {len(hotspots)} results")
        
        # Limit only after all display filters so excluded rings don't consume slots.
        hotspots = self._limit_results_by_unique_rings(hotspots, getattr(self, '_search_result_limit', None))

        # Track current results to identify new entries
        current_results = set()
        for hotspot in hotspots:
            system_name = hotspot.get("systemName", hotspot.get("system", ""))
            body_name = hotspot.get("bodyName", hotspot.get("body", ""))
            current_results.add((system_name, body_name))
        
        # Identify entries to highlight - support multiple scanned rings
        pending_highlights = getattr(self, '_pending_highlights', set())
        
        # Only reset pending highlights if this is a manual search (no new highlights being added)
        # This allows accumulating highlights when scanning multiple rings
        is_auto_scan = len(pending_highlights) > 0
        
        # Get or create sets for tracking highlights
        if not hasattr(self, '_active_highlights'):
            self._active_highlights = set()  # Rings that stay at top (position only)
        if not hasattr(self, '_green_highlights'):
            self._green_highlights = set()  # Rings that are currently green
        
        # If this is an auto-scan (has pending highlights), add them to active and green
        # If this is a manual search (no pending), clear everything
        if is_auto_scan:
            self._active_highlights.update(pending_highlights)
            self._green_highlights.update(pending_highlights)  # New scans get green
            self._pending_highlights = set()  # Clear pending after moving
        else:
            self._active_highlights = set()  # Manual search clears all
            self._green_highlights = set()
        
        self._is_auto_refresh = False  # Reset legacy flag
        
        # Build sets for position (top) and green highlighting
        top_entries = set()  # Entries that go to top
        green_entries = set()  # Entries that are green
        
        for highlight_system, highlight_body in self._active_highlights:
            # Normalize highlight_body to match database format (without system prefix)
            normalized_highlight = highlight_body
            if highlight_system and highlight_body.lower().startswith(highlight_system.lower()):
                normalized_highlight = highlight_body[len(highlight_system):].strip()
            normalized_highlight = ' '.join(normalized_highlight.split())
            
            for system_name, body_name in current_results:
                # Use flexible matching: exact match OR one starts with the other (for multi-star systems)
                system_match = (body_name == normalized_highlight and 
                               (system_name.lower() == highlight_system.lower() or
                                system_name.lower().startswith(highlight_system.lower()) or
                                highlight_system.lower().startswith(system_name.lower())))
                if system_match:
                    top_entries.add((system_name, body_name))
                    # Only add to green if still in green_highlights
                    if (highlight_system, highlight_body) in self._green_highlights:
                        green_entries.add((system_name, body_name))
        
        # Store for use in row insertion
        self._current_top_entries = top_entries
        self._current_green_entries = green_entries
        
        # Clear existing results completely
        for item in self.results_tree.get_children():
            self.results_tree.delete(item)
        self._result_row_hotspots = {}
        
        if hasattr(self, '_first_new_item'):
            delattr(self, '_first_new_item')

        # --- Bulk-prefetch DB data to avoid per-row DB connections ---
        all_system_names = list({h.get('system', h.get('systemName', '')) for h in hotspots if h.get('system', h.get('systemName', ''))})
        _visit_counts = _early_visit_counts

        _early_comments = self.user_db.bulk_get_ring_comments_for_rings(all_system_names) if all_system_names else {}
        _early_density = self.user_db.bulk_get_ring_density_for_rings(all_system_names) if all_system_names else {}
        _last_mined_lookup = {}
        if all_system_names and self.prospector_panel and hasattr(self.prospector_panel, 'get_last_mined_lookup'):
            _last_mined_lookup = self.prospector_panel.get_last_mined_lookup(all_system_names)
        self._last_mined_lookup = _last_mined_lookup
        _last_mined_overrides = self.user_db.bulk_get_ring_last_mined() if all_system_names else {}

        # Batch-fetch PowerPlay data for all systems from EDDN cache
        from system_finder_api import SystemFinderAPI
        _pp_data = SystemFinderAPI._batch_get_powerplay(all_system_names)
        # Fold in Spansh Fortified/Stronghold enrichment fetched during the PP filter step
        # (see _apply_powerplay_filter), so matched rows don't show "No data" when the
        # EDDN cache alone has nothing for them.
        for sys_name, entry in getattr(self, '_spansh_pp_enrichment', {}).items():
            if sys_name not in _pp_data:
                _pp_data[sys_name] = entry

        # Batch-fetch overlap and RES tags — 2 queries total instead of 2×N
        _overlap_bulk = self.user_db.bulk_get_overlaps_for_rings(all_system_names)
        _res_bulk = self.user_db.bulk_get_res_for_rings(all_system_names)

        # Collect (system, body) pairs for Spansh entries to check local DB existence
        spansh_pairs = []
        for h in hotspots:
            ds = h.get('data_source', '')
            if 'Spansh' in ds or 'spansh' in ds.lower():
                sys_n = h.get('system', h.get('systemName', ''))
                ring_n = h.get('ring', h.get('bodyName', ''))
                db_body = ring_n
                if db_body.lower().startswith(sys_n.lower()):
                    db_body = db_body[len(sys_n):].strip()
                    if db_body and db_body[0] in ['-', ' ']:
                        db_body = db_body[1:].strip()
                spansh_pairs.append((sys_n, db_body))
        _rings_in_db = self.user_db.bulk_check_rings_exist(spansh_pairs) if spansh_pairs else set()

        # Sort: green entries first, then other top entries, then rest by distance
        # (two-mineral results keep the grouped order they arrive in, via pair_order)
        try:
            hotspots.sort(key=lambda x: (
                0 if (x.get('system', x.get('systemName', '')), x.get('ring', x.get('bodyName', ''))) in green_entries else (
                    1 if (x.get('system', x.get('systemName', '')), x.get('ring', x.get('bodyName', ''))) in top_entries else 2
                ),  # Green first, then top, then rest
                x.get('pair_order', -1),
                float(x.get('distance', 999)),           # Then: Distance (closest first)
                x.get('systemName', x.get('system', '')).lower(),  # Then: System name (alphabetical)
                x.get('ls_distance') if x.get('ls_distance') is not None else 999999,  # Then: LS distance (closest first)
                # Normalize body name for grouping - strip system prefix if present
                (lambda body, sys: body[len(sys):].strip().lower() if body.lower().startswith(sys.lower()) else body.lower())(
                    x.get('bodyName', x.get('ring', '')), 
                    x.get('systemName', x.get('system', ''))
                ),  # Then: Ring name normalized (groups duplicates from different sources)
                x.get('source', '').lower()                        # Then: Source (database/spansh) - keeps duplicates together
            ))
        except:
            pass
            
        # Pre-compute all row display data (no treeview calls — avoids blocking the event loop)
        _pending_row_data = []
        for row_index, hotspot in enumerate(hotspots):
            system_name = hotspot.get("systemName", hotspot.get("system", ""))
            body_name = hotspot.get("bodyName", hotspot.get("body", ""))

            # Get hotspot data for this ring
            system_name = hotspot.get("system", hotspot.get("systemName", "Unknown"))
            ring_name = hotspot.get("ring", hotspot.get("bodyName", "Unknown Ring"))
            
            # Create the full ring body name (system + ring)
            full_ring_name = f"{system_name} {ring_name}"
            
            # Determine hotspot count display - check if EDSM result was enhanced with hotspot data
            data_source = hotspot.get("data_source", "")
            if hotspot.get('has_hotspots') and hotspot.get('hotspot_data'):
                # Enhanced EDSM result with hotspot data - use the hotspot format
                hotspot_data = hotspot['hotspot_data']
                system_name = hotspot_data.get('systemName', '')
                body_name = hotspot_data.get('bodyName', '')
                # DISABLED: Don't make additional database calls during UI display
                # hotspot_display = self.user_db.format_hotspots_for_display(system_name, body_name)
                # Show the full material name or abbreviated, depending on filter
                material_name = hotspot.get("type", "Unknown Material")
                
                # Convert database format to display format for special cases
                if material_name in ("LowTemperatureDiamond", "Low Temperature Diamonds"):
                    material_name = get_abbr("Low Temperature Diamonds")
                
                # Check if material_name already contains counts (from RingFinder.ALL_MINERALS GROUP_CONCAT)
                # Format: "Material (X)" or "Material1 (X), Material2 (Y)"
                already_formatted = bool(re.search(r'\(\d+\)$', material_name.strip()))
                
                if already_formatted:
                    # Already formatted with counts - show full names
                    hotspot_count_display = material_name
                else:
                    # Not formatted - add count wrapper
                    hotspot_count = hotspot.get("count", 1)
                    if hotspot_count and hotspot_count > 0:
                        hotspot_display = f"{material_name} ({hotspot_count})"
                    else:
                        # Count explicitly 0 - don't show this material at all
                        hotspot_display = ""

                    # Show full material names (no abbreviations)
                    hotspot_count_display = hotspot_display
            elif "EDTools" in data_source:
                # EDTools data - check if it's already formatted from GROUP_CONCAT
                material_name = hotspot.get("type", "")
                already_formatted = bool(re.search(r'\(\d+\)$', material_name.strip()))
                
                if already_formatted:
                    # Material name already contains counts from GROUP_CONCAT - use it directly
                    hotspot_count_display = material_name
                else:
                    # Regular count display
                    hotspot_count_display = str(hotspot.get("count", "-"))
            elif "Overlap" in data_source or "RES" in data_source:
                # Overlap/RES data - use the pre-formatted type field which has all materials
                hotspot_count_display = hotspot.get("type", "-")
            elif "Spansh" in data_source or "spansh" in data_source:
                # Spansh data - use the pre-formatted type field which has hotspot info
                # This contains abbreviated material names with counts: "Brom (3), Gran (2)"
                hotspot_count_display = hotspot.get("type", "-")
                if hotspot_count_display == t('ring_finder.no_hotspot_data') or hotspot_count_display == "":
                    hotspot_count_display = "-"
            elif "count" in hotspot:
                # User database hotspots - show the count  
                hotspot_count_display = str(hotspot.get("count", "-"))
            else:
                # Pure EDSM ring composition data - show "-"
                hotspot_count_display = "-"
            
            # Get visit count for this system (from prefetched bulk data)
            visit_count = _visit_counts.get(system_name, 0)
            visited_status = str(visit_count)
            
            # Format reserve level for display
            reserve_formatted = "No data"
            
            # Get reserve level from hotspot data
            reserve_value = hotspot.get("reserve", "")
            if reserve_value and reserve_value not in ("No data", ""):
                reserve_formatted = str(reserve_value)
            
            ui_ring_type = hotspot.get("ring_type", "No data")

            # Clean up None values before display
            ls_val = hotspot.get("ls", "No data")
            if ls_val is None or ls_val == "None":
                ls_val = "No data"
            
            ring_type_val = hotspot.get("ring_type", "No data")
            if ring_type_val is None or ring_type_val == "None":
                ring_type_val = "No data"
            
            # Check if this entry should be green (newly scanned, timer not expired)
            is_green = (system_name, ring_name) in green_entries
            
            # Determine data source type for coloring (when "Both" or "Spansh" is selected)
            data_source_selection = self.data_source_var.get()
            use_source_colors = data_source_selection in ["both", "spansh"]
            data_source_type = hotspot.get('data_source', '')
            is_spansh = 'Spansh' in data_source_type or 'spansh' in data_source_type.lower()
            
            # Apply row tags - color Spansh results in "Both" and "Spansh" modes
            if is_green:
                # Green highlighting takes priority
                tags = ('new_entry',)
            else:
                row_tag = 'evenrow' if row_index % 2 == 0 else 'oddrow'
                # Apply cyan color to Spansh results when appropriate
                if use_source_colors and is_spansh:
                    tags = (f'{row_tag}_spansh',)
                else:
                    # Database results keep normal colors
                    tags = (row_tag,)
            
            # Get overlap/RES display using pre-fetched bulk data (no per-row DB calls)
            current_material_filter = self._to_english(self.specific_material_var.get())
            _norm_ring = self.user_db._normalize_body_name(ring_name, system_name) if hasattr(self.user_db, '_normalize_body_name') else ring_name
            _bulk_key = (system_name, _norm_ring)
            overlap_display = self._get_overlap_display(system_name, ring_name, current_material_filter, prefetched=_overlap_bulk.get(_bulk_key))
            res_display = self._get_res_display(system_name, ring_name, current_material_filter, prefetched=_res_bulk.get(_bulk_key))
            
            # Sort, abbreviate and localize material names in hotspot display
            hotspot_count_display = self._sort_hotspots_display(hotspot_count_display)
            if not self._is_all_minerals(current_material_filter) and ',' in hotspot_count_display:
                _searched = [current_material_filter]
                _second = self._active_second_material()
                if _second:
                    _searched.append(_second)
                _parts = [p.strip() for p in hotspot_count_display.split(',')]
                _parts.sort(key=lambda p: self._searched_mineral_rank(p.split(' (')[0], _searched))
                hotspot_count_display = ', '.join(_parts)
            hotspot_count_display = self._abbreviate_material_for_display(hotspot_count_display)
            hotspot_count_display = self._localize_hotspot_display(hotspot_count_display)
            overlap_display = self._sort_hotspots_display(overlap_display)
            overlap_display = self._abbreviate_material_for_display(overlap_display)
            overlap_display = self._localize_hotspot_display(overlap_display)
            
            # Get source for this hotspot
            source_display = hotspot.get('data_source', 'Local')
            if 'Spansh' in source_display:
                # Check if also exists in local database (using prefetched bulk data)
                db_body_name = ring_name
                if db_body_name.lower().startswith(system_name.lower()):
                    db_body_name = db_body_name[len(system_name):].strip()
                    if db_body_name and db_body_name[0] in ['-', ' ']:
                        db_body_name = db_body_name[1:].strip()

                normalized_db_body = self.user_db._normalize_body_name(db_body_name, system_name) if hasattr(self.user_db, '_normalize_body_name') else db_body_name
                in_local_db = (system_name, normalized_db_body) in _rings_in_db

                if in_local_db:
                    source_display = "🌐🗄️"  # Both Spansh and Local
                else:
                    source_display = "🌐"  # Spansh only
            elif 'EDTools' in source_display or 'Community' in source_display:
                source_display = "🗄️"
            else:
                source_display = "🗄️"  # Default to Local
            
            location_display = self._ring_location_display(system_name, ring_name)

            # Calculate distance to Sol from coords (Sol = 0,0,0)
            sol_dist_display = "-"
            coords = hotspot.get('coords')
            if coords and isinstance(coords, dict) and 'x' in coords:
                # Verify these are actual system coords, not reference coords
                # For Spansh entries, coords may be reference_coords (player position)
                # so check if system_name matches the reference system
                ref_system = self.system_var.get().strip()
                is_reference_coords = (system_name.lower() == ref_system.lower())
                if is_reference_coords:
                    # These coords ARE for this system
                    try:
                        sol_dist = math.sqrt(coords['x']**2 + coords['y']**2 + coords['z']**2)
                        sol_dist_display = f"{sol_dist:.1f}"
                    except (TypeError, ValueError):
                        pass
                else:
                    # For non-reference systems, check if coords differ from current_system_coords
                    # If they match reference coords, we need to look up the actual system coords
                    ref_coords = self.current_system_coords
                    coords_match_ref = (ref_coords and 
                                       abs(coords.get('x', 0) - ref_coords.get('x', 1)) < 0.01 and
                                       abs(coords.get('y', 0) - ref_coords.get('y', 1)) < 0.01 and
                                       abs(coords.get('z', 0) - ref_coords.get('z', 1)) < 0.01)
                    if not coords_match_ref:
                        # These are the actual system coords
                        try:
                            sol_dist = math.sqrt(coords['x']**2 + coords['y']**2 + coords['z']**2)
                            sol_dist_display = f"{sol_dist:.1f}"
                        except (TypeError, ValueError):
                            pass
                    else:
                        # coords are reference coords, look up actual system coords
                        actual_coords = self.systems_data.get(system_name.lower())
                        if not actual_coords:
                            actual_coords = self._get_system_coords_from_galaxy_db(system_name)
                        if actual_coords and 'x' in actual_coords:
                            try:
                                sol_dist = math.sqrt(actual_coords['x']**2 + actual_coords['y']**2 + actual_coords['z']**2)
                                sol_dist_display = f"{sol_dist:.1f}"
                            except (TypeError, ValueError):
                                pass
            else:
                # No coords in hotspot, try galaxy DB lookup
                actual_coords = self.systems_data.get(system_name.lower())
                if not actual_coords:
                    actual_coords = self._get_system_coords_from_galaxy_db(system_name)
                if actual_coords and 'x' in actual_coords:
                    try:
                        sol_dist = math.sqrt(actual_coords['x']**2 + actual_coords['y']**2 + actual_coords['z']**2)
                        sol_dist_display = f"{sol_dist:.1f}"
                    except (TypeError, ValueError):
                        pass

            # Build PowerPlay display string — prefer EDDN cache, fall back to Spansh
            pp_str = self._powerplay_display(_pp_data.get(system_name, {}), hotspot)

            # Favourite indicator (using pre-fetched bulk data, no per-row DB calls)
            favourite_display = "⭐" if _early_favourites.get(_bulk_key, False) else ""

            # Last Mined date (using pre-fetched bulk data, no per-row CSV scans)
            last_mined_entry = _last_mined_lookup.get((system_name, location_display))
            last_mined_display = _last_mined_overrides.get(_bulk_key) or (last_mined_entry[0] if last_mined_entry else "")

            # Comment indicator (using pre-fetched bulk data, no per-row DB calls)
            comment_display = "💬" if _early_comments.get(_bulk_key) else ""

            _pending_row_data.append({
                'values': (
                    hotspot.get('distance', 'No data'),
                    ls_val,
                    system_name,
                    location_display,
                    sol_dist_display,
                    visited_status,
                    ring_type_val,
                    reserve_formatted,
                    hotspot_count_display,
                    overlap_display,
                    res_display,
                    pp_str,
                    source_display,
                    favourite_display,
                    last_mined_display,
                    comment_display,
                    self._density_label(_early_density.get(_bulk_key)),
                ),
                'tags': tags,
                'is_green': is_green,
                'hotspot': hotspot,
            })

        # Batch-insert rows so the event loop breathes between batches.
        # This prevents the cargo overlay from losing transparency during long inserts.
        count = len({(h.get('systemName', h.get('system', '')).lower(),
                      self.user_db._normalize_body_name(h.get('bodyName', h.get('ring', '')),
                                                        h.get('systemName', h.get('system', ''))))
                     for h in hotspots})
        search_term = self.system_var.get().strip()
        material_filter = self.material_var.get()
        self._insert_row_batch(_pending_row_data, 0, count, search_term, material_filter, green_entries, generation=generation)

    def _insert_row_batch(self, row_data, start, count, search_term, material_filter, green_entries, batch_size=25, generation=None):
        """Insert a batch of rows into the results treeview, then yield to the event loop."""
        if (not self.parent.winfo_exists() or generation != self._results_generation
                or generation[0] != self._search_generation):
            return
        end = min(start + batch_size, len(row_data))
        for entry in row_data[start:end]:
            item_id = self.results_tree.insert("", "end", values=entry['values'], tags=entry['tags'])
            self._result_row_hotspots[item_id] = entry.get('hotspot')
            if entry['is_green'] and not hasattr(self, '_first_new_item'):
                self._first_new_item = item_id
        if end < len(row_data):
            self.parent.after(1, self._insert_row_batch, row_data, end, count, search_term, material_filter, green_entries, batch_size, generation)
        else:
            self._finish_update_results(count, search_term, material_filter, green_entries, generation)

    def _finish_update_results(self, count, search_term, material_filter, green_entries, generation=None):
        """Finalise results display after all rows are inserted."""
        mineral = self.specific_material_var.get()
        if mineral != t('ring_finder.all_minerals'):
            material_filter = mineral
            if self._active_second_material():
                material_filter = f"{mineral} + {self.second_material_var.get()}"
            all_types = False
        else:
            all_types = self._ring_type_rev_map.get(material_filter, material_filter) == 'All'
        if search_term:
            if not all_types:
                if count > 0:
                    status_msg = t('ring_finder.found_material_locations_near').format(count=count, material=material_filter, system=search_term)
                else:
                    status_msg = t('ring_finder.no_material_rings_found_near').format(material=material_filter, system=search_term)
            else:
                if count > 0:
                    status_msg = t('ring_finder.found_locations_near').format(count=count, system=search_term)
                else:
                    status_msg = t('ring_finder.no_rings_found_near').format(system=search_term)
        else:
            if not all_types:
                if count > 0:
                    status_msg = t('ring_finder.found_material_rings').format(count=count, material=material_filter)
                else:
                    status_msg = t('ring_finder.no_material_rings_found').format(material=material_filter)
            else:
                if count > 0:
                    status_msg = t('ring_finder.found_rings').format(count=count)
                else:
                    status_msg = t('ring_finder.no_rings_found')

        hint = self._new_entries_hint()
        self.status_var.set(f"{status_msg} · {hint}" if hint else status_msg)

        if self.auto_save_var.get() and self.data_source_var.get() in ("spansh", "both"):
            self._save_items_to_database(self.results_tree.get_children(), new_only=True)

        if hasattr(self, '_first_new_item'):
            self.results_tree.see(self._first_new_item)
            delattr(self, '_first_new_item')

        if green_entries:
            if self.highlight_timer:
                self.parent.after_cancel(self.highlight_timer)
            self.highlight_timer = self.parent.after(20000, self._clear_highlights)

        if generation is not None:
            self._start_edsm_metadata_fill(generation)
            self._start_pp_backfill(generation)

    def _show_error(self, error_msg: str):
        """Show error message and reset UI"""
        self.status_var.set(t('ring_finder.search_failed'))
        log.error(f"Hotspot search error: {error_msg}")
        # Clear results on error
        self.results_tree.delete(*self.results_tree.get_children())
    
    def _clear_highlights(self):
        """Remove green highlight from all items (rows stay at top until manual search)"""
        # Clear the green highlights set so they don't come back
        self._green_highlights = set()
        
        for item in self.results_tree.get_children():
            # Remove the 'new_entry' tag from all items
            tags = list(self.results_tree.item(item, 'tags'))
            if 'new_entry' in tags:
                tags.remove('new_entry')
                # Apply alternating row color instead
                row_index = self.results_tree.index(item)
                row_tag = 'evenrow' if row_index % 2 == 0 else 'oddrow'
                tags.append(row_tag)
                self.results_tree.item(item, tags=tuple(tags))
        self.highlight_timer = None
        print("DEBUG: Highlights cleared")
    
    DENSITY_KEYS = ('low', 'medium', 'high', 'very_dense')

    def _density_label(self, key) -> str:
        return t(f'ring_finder.density_{key}') if key in self.DENSITY_KEYS else ""

    def _ring_comment_text(self, item) -> str:
        values = self.results_tree.item(item, 'values')
        if not values or len(values) < 4:
            return ""
        return self.user_db.get_ring_comment(values[2], values[3]) or ""

    @staticmethod
    def _format_station_type(api_type: str) -> str:
        from app_utils import format_market_station_type
        return format_market_station_type(api_type)

    @staticmethod
    def _format_pad_size(pad_size) -> str:
        """Map the marketplace API maxLandingPadSize (int 1/2/3 or letter) to S/M/L,
        same as the Commodity Market tab."""
        if isinstance(pad_size, int):
            return {1: 'S', 2: 'M', 3: 'L'}.get(pad_size, '?')
        if isinstance(pad_size, str) and pad_size:
            return pad_size.upper()
        return '?'

    @staticmethod
    def _format_data_age(updated_at: str) -> str:
        """Format an ISO updatedAt timestamp as a short relative age, same as the
        Commodity Market tab uses (main.py _search_marketplace)."""
        if not updated_at:
            return '-'
        try:
            from datetime import datetime, timezone
            updated_time = datetime.fromisoformat(updated_at.replace('Z', '+00:00'))
            total_minutes = (datetime.now(timezone.utc) - updated_time).total_seconds() / 60
            if total_minutes < 60:
                return f"{int(total_minutes)}m"
            elif total_minutes < 1440:
                return f"{int(total_minutes / 60)}h"
            else:
                return f"{int(total_minutes / 1440)}d"
        except Exception:
            return '-'

    def _has_unsaved_spansh_rows(self) -> bool:
        """Check if any row in the full result set is Spansh-only or Both (i.e. has new data to save).

        In Ring Search (Spansh) mode, rows can be placeholder rings with no
        hotspot data ("-") - those have nothing to save, so they're excluded.
        """
        is_ring_search_mode = self.ring_type_only_var.get()
        for item in self.results_tree.get_children():
            values = self.results_tree.item(item, 'values')
            if values and len(values) > 12:
                source = str(values[12])
                if '🌐' in source:
                    if not is_ring_search_mode:
                        return True
                    hotspots_col = values[8] if len(values) > 8 else ""
                    if hotspots_col and hotspots_col != "-" and hotspots_col.strip() != "":
                        return True
        return False

    def _new_entries_hint(self) -> str:
        """Return the 'N new / M systems not saved' text for the results status line, or ''.

        Hotspot count includes new materials from both globe-only AND "Both"
        rows (matches what _save_to_database_worker actually processes).
        "Systems not in database" is scoped tighter: only globe-only rows count,
        since a "Both" row's system already has some local data saved.
        """
        import re
        new_hotspots = 0
        new_systems = set()
        for item in self.results_tree.get_children():
            values = self.results_tree.item(item, 'values')
            if values and len(values) > 12:
                source = str(values[12])
                is_spansh = '🌐' in source
                is_local = '🗄️' in source
                if is_spansh:
                    system_name = values[2] if len(values) > 2 else ""
                    body_name = values[3] if len(values) > 3 else ""
                    hotspots_display = values[8] if len(values) > 8 else ""
                    if hotspots_display and hotspots_display not in ("-", "No data"):
                        for material_name, count_str in re.findall(r'([A-Za-z\s\.]+)(?:\s*\((\d+)\))?', hotspots_display):
                            material_name = material_name.strip()
                            if not material_name or material_name == ',':
                                continue
                            count = max(int(count_str), 1) if count_str else 1
                            material_full = self._expand_material_abbreviation(material_name)
                            existing_data = self.user_db.get_hotspot_data(system_name, body_name, material_full)
                            if not existing_data:
                                new_hotspots += count
                    if not is_local:
                        new_systems.add(system_name)

        if new_hotspots:
            return t('ring_finder.new_entries_hint').format(hotspots=new_hotspots, systems=len(new_systems))
        return ""

    PP_FETCH_MAX_BATCH = 10
    PP_FETCH_DELAY_SECS = 1.5

    def _expand_material_abbreviation(self, abbrev: str) -> str:
        """Expand material abbreviation to full name"""
        # Common abbreviations used in display
        abbrev_map = {
            "Plat": "Platinum",
            "Pain": "Painite",
            "Rhod": "Rhodplumsite",
            "Sere": "Serendibite",
            "Mona": "Monazite",
            "Musg": "Musgravite",
            "Beni": "Benitoite",
            "Gran": "Grandidierite",
            "Alex": "Alexandrite",
            "Brom": "Bromellite",
            "LTD": "Low Temperature Diamonds",
            "Opals": "Void Opals",
            "Trit": "Tritium"
        }
        
        return abbrev_map.get(abbrev, abbrev)
    
    def _copy_system_ring(self):
        """Copy the selected system + ring to clipboard"""
        selection = self.results_tree.selection()
        if selection:
            item = selection[0]
            values = self.results_tree.item(item, 'values')
            if values and len(values) > 4:
                system_name = values[2]  # System is column index 2
                ring_name = values[3]    # Ring is column index 3
                combined = f"{system_name} - {ring_name}"
                self.parent.clipboard_clear()
                self.parent.clipboard_append(combined)
                self.status_var.set(f"Copied '{combined}' to clipboard")
    
    def _copy_all_info(self):
        """Copy all information for the selected row to clipboard"""
        selection = self.results_tree.selection()
        if selection:
            item = selection[0]
            values = self.results_tree.item(item, 'values')
            if values:
                # Create formatted string with all information
                info_parts = []
                columns = ("Distance", "System", "Ring", "Ring Type", "LS")
                for i, (col, val) in enumerate(zip(columns, values)):
                    if val and val != "No data":
                        info_parts.append(f"{col}: {val}")
                
                all_info = " | ".join(info_parts)
                self.parent.clipboard_clear()
                self.parent.clipboard_append(all_info)
                self.status_var.set(f"Copied full info to clipboard")

    def _bookmark_selected(self):
        """Bookmark the selected ring location"""
        try:
            selection = self.results_tree.selection()
            if not selection:
                self.status_var.set("No ring selected to bookmark")
                return

            item = selection[0]
            values = self.results_tree.item(item, 'values')
            if not values or len(values) < 5:
                self.status_var.set("Invalid ring data for bookmarking")
                return

            # Extract data from columns: Distance, LS, System, Visited, Ring, Ring Type, Hotspots, Overlap, RES Site, Density
            system_name = values[2]  # System column
            ring_name = values[3]    # Ring column
            ring_type = values[6] if len(values) > 6 else ""  # Ring Type column
            hotspots = values[8] if len(values) > 8 else ""   # Hotspots column
            overlap_display = values[9] if len(values) > 9 else ""  # Overlap column
            res_display = values[10] if len(values) > 10 else ""  # RES Site column

            if not system_name or system_name in ["Unknown", ""]:
                self.status_var.set("Cannot bookmark location with unknown system")
                return

            if not ring_name or ring_name in ["Unknown", ""]:
                self.status_var.set("Cannot bookmark location with unknown ring")
                return

            # Parse materials from hotspots column (abbreviated materials like "Pt, Pai, Ale")
            materials = ""
            if hotspots and hotspots not in ["None", "No data", ""]:
                # Convert abbreviated materials back to full names for bookmark
                materials = self._expand_abbreviated_materials(hotspots)
            
            # Parse overlap info from display (e.g., "Plat 2x" -> material="Platinum", type="2x")
            target_material = ""
            overlap_type = ""
            if overlap_display and overlap_display not in ["None", "No data", ""]:
                # Parse first overlap entry (e.g., "Plat 2x" or "Plat 2x, Pain 3x")
                first_overlap = overlap_display.split(',')[0].strip()
                parts = first_overlap.rsplit(' ', 1)  # Split from right to get "Plat" and "2x"
                if len(parts) == 2:
                    abbr, otype = parts
                    target_material = self._expand_abbreviated_materials(abbr)
                    overlap_type = otype
            
            # Parse RES info from display (e.g., "HAZ Plat" -> res_site="Hazardous", res_material="Platinum")
            res_site = ""
            res_material = ""
            if res_display and res_display not in ["None", "No data", ""]:
                # Parse first RES entry (e.g., "HAZ Plat" or "HAZ Plat, High LTD")
                first_res = res_display.split(',')[0].strip()
                parts = first_res.split(' ', 1)  # Split from left to get "HAZ" and "Plat"
                if len(parts) >= 1:
                    res_abbr = parts[0]
                    # Expand RES abbreviation
                    res_map = {'HAZ': 'Hazardous', 'High': 'High', 'Low': 'Low'}
                    res_site = res_map.get(res_abbr, res_abbr)
                    # Extract RES material (separate from overlap material)
                    if len(parts) == 2:
                        res_material = self._expand_abbreviated_materials(parts[1])

            # Get access to the prospector panel's bookmark dialog
            if self.prospector_panel and hasattr(self.prospector_panel, '_show_bookmark_dialog'):
                # Show bookmark dialog with pre-filled ring data
                self.prospector_panel._show_bookmark_dialog({
                    'system': system_name,
                    'body': ring_name,  # Ring name as the body
                    'hotspot': ring_type,  # Ring type as hotspot info
                    'materials': materials,
                    'avg_yield': '',  # No yield data from ring finder
                    'target_material': target_material,
                    'overlap_type': overlap_type,
                    'res_site': res_site,
                    'res_material': res_material,
                    'last_mined': '',  # No mining date from ring finder
                    'notes': ''  # Empty notes by default
                })
                self.status_var.set(f"Bookmark dialog opened for {system_name} - {ring_name}")
            else:
                self.status_var.set("Bookmark functionality not available")

        except Exception as e:
            log.error(f"Error bookmarking ring location: {e}")
            self.status_var.set(f"Error bookmarking location: {e}")

    def _open_mining_report_selected(self):
        """Open the most recent mining report for the selected ring (Last Mined column)."""
        try:
            selection = self.results_tree.selection()
            if not selection:
                return

            values = self.results_tree.item(selection[0], 'values')
            if not values or len(values) < 5:
                return

            system_name = values[2]  # System column
            ring_name = values[3]    # Planet/Ring column

            entry = getattr(self, '_last_mined_lookup', {}).get((system_name, ring_name))
            if not entry:
                self.status_var.set(f"No mining report found for {system_name} - {ring_name}")
                return

            _, timestamp_raw = entry
            if not self.prospector_panel or not hasattr(self.prospector_panel, 'open_report_details_by_timestamp'):
                self.status_var.set("Mining report viewer not available")
                return

            self.prospector_panel.open_report_details_by_timestamp(system_name, ring_name, timestamp_raw)

        except Exception as e:
            log.error(f"Error opening mining report: {e}")
            self.status_var.set(f"Error opening mining report: {e}")

    def _toggle_favourite_selected(self, mark: Optional[bool] = None):
        """Toggle favourite flag for the selected ring(s).

        Args:
            mark: True to mark, False to unmark, None to toggle based on the
                  first selected row's current state (single-select context menu).
        """
        try:
            selection = self.results_tree.selection()
            if not selection:
                self.status_var.set(t('context_menu.no_selection_favourite'))
                return

            if mark is None:
                first_values = self.results_tree.item(selection[0], 'values')
                is_currently_favourite = len(first_values) > 13 and first_values[13] == "⭐"
                mark = not is_currently_favourite

            updated = 0
            for item in selection:
                values = self.results_tree.item(item, 'values')
                if not values or len(values) < 13:
                    continue
                source = values[12]
                if not source or '🗄️' not in str(source):
                    continue  # Only local database rows can be favourited

                system_name = values[2]
                ring_name = values[3]
                if not system_name or not ring_name:
                    continue

                if self.user_db.set_favourite(system_name, ring_name, mark):
                    self.results_tree.set(item, "Favourite", "⭐" if mark else "")
                    updated += 1

            if updated:
                self.status_var.set(t('context_menu.favourite_updated').format(count=updated) if mark
                                     else t('context_menu.favourite_removed').format(count=updated))
            else:
                self.status_var.set(t('context_menu.no_selection_favourite'))

        except Exception as e:
            log.error(f"Error toggling favourite: {e}")
            self.status_var.set(f"Error toggling favourite: {e}")

    def _expand_abbreviated_materials(self, hotspots_text: str) -> str:
        """Convert abbreviated materials back to full names for bookmarks and overlap tags"""
        # Reverse mapping of abbreviations to full names
        # Includes both 3-char and 4-char abbreviations
        expansions = {
            # 4-char abbreviations (from _abbreviate_material_for_display)
            'Alex': 'Alexandrite',
            'Beni': 'Benitoite',
            'Brom': 'Bromellite',
            'Gran': 'Grandidierite',
            'LTD': 'Low Temperature Diamonds',
            'Mona': 'Monazite',
            'Musg': 'Musgravite',
            'Pain': 'Painite',
            'Plat': 'Platinum',
            'Rhod': 'Rhodplumsite',
            'Sere': 'Serendibite',
            'Trit': 'Tritium',
            'Opals': 'Void Opals',
            # 3-char legacy abbreviations
            'Pt': 'Platinum', 'Pai': 'Painite', 'Ale': 'Alexandrite', 'Tri': 'Tritium',
            'VO': 'Void Opals', 'Rho': 'Rhodplumsite',
            'Ser': 'Serendibite', 'Mon': 'Monazite', 'Mur': 'Musgravite', 'Ben': 'Benitoite',
            'Jer': 'Jadeite', 'Red': 'Red Beryl', 'Tai': 'Taaffeite', 'Gra': 'Grandidierite',
            'Opa': 'Opal', 'Osm': 'Osmium', 'Pla': 'Platinum', 'Pal': 'Palladium',
            'Gol': 'Gold', 'Sil': 'Silver', 'Ber': 'Bertrandite', 'Ind': 'Indite',
            'Gal': 'Gallite', 'Col': 'Coltan', 'Uru': 'Uruinite', 'Lep': 'Lepidolite',
            'Cob': 'Cobalt', 'Cov': 'Covite'
        }
        
        if not hotspots_text:
            return ""
            
        # Split by comma and expand each material
        materials = []
        for material in hotspots_text.split(','):
            material = material.strip()
            if material in expansions:
                materials.append(expansions[material])
            else:
                materials.append(material)  # Keep as is if not in abbreviations
                
        return ', '.join(materials)

    def _get_overlap_display(self, system_name: str, body_name: str, material_filter: str = None, prefetched: list = None) -> str:
        """Get formatted overlap display string for a ring.
        Pass prefetched=[...] to avoid a DB round-trip (used by bulk display path).
        """
        try:
            if prefetched is not None:
                overlaps = prefetched
            else:
                overlaps = self.user_db.get_overlaps_for_ring(system_name, body_name)
            if not overlaps:
                return ""
            
            # If filtering by specific material, only show that material's overlap
            if material_filter and not self._is_all_minerals(material_filter):
                # Filter overlaps to only the selected material
                filtered_overlaps = []
                for overlap in overlaps:
                    mat_name = overlap['material_name'].lower()
                    filter_name = material_filter.lower()
                    # Match by name (handle variations like "Low Temp Diamonds" vs "Low Temperature Diamonds")
                    if mat_name == filter_name or filter_name in mat_name or mat_name in filter_name:
                        filtered_overlaps.append(overlap)
                overlaps = filtered_overlaps
            
            if not overlaps:
                return ""
            
            # Format each overlap with abbreviated material name
            display_parts = []
            for overlap in overlaps:
                material = overlap['material_name']
                tag = overlap['overlap_tag']
                # Abbreviate the material name
                abbr = self._abbreviate_material_for_display(material)
                # Handle case where abbreviation returns same string (not in dict)
                if abbr == material:
                    # Use first 4 chars as fallback abbreviation
                    abbr = material[:4] if len(material) > 4 else material
                display_parts.append(f"{abbr} {tag}")
            
            return ", ".join(display_parts)
        except Exception as e:
            log.error(f"Error getting overlap display: {e}")
            return ""

    def _get_res_display(self, system_name: str, body_name: str, material_filter: str = None, prefetched: list = None) -> str:
        """Get formatted RES display string for a ring.
        Pass prefetched=[...] to avoid a DB round-trip (used by bulk display path).
        """
        try:
            if prefetched is not None:
                res_sites = prefetched
            else:
                res_sites = self.user_db.get_res_for_ring(system_name, body_name)
            if not res_sites:
                return ""
            
            # If filtering by specific material, only show that material's RES
            if material_filter and not self._is_all_minerals(material_filter):
                # Filter RES to only the selected material
                filtered_res = []
                for res in res_sites:
                    mat_name = res['material_name'].lower()
                    filter_name = material_filter.lower()
                    # Match by name
                    if mat_name == filter_name or filter_name in mat_name or mat_name in filter_name:
                        filtered_res.append(res)
                res_sites = filtered_res
            
            if not res_sites:
                return ""
            
            # Format RES tags with material abbreviation (RES type first, then material)
            # Handles comma-separated tags for multiple RES per material
            display_parts = []
            for res in res_sites:
                material = res['material_name']
                tag = res['res_tag']
                # Abbreviate the material name
                abbr = self._abbreviate_material_for_display(material)
                # Handle case where abbreviation returns same string (not in dict)
                if abbr == material:
                    # Use first 4 chars as fallback abbreviation
                    abbr = material[:4] if len(material) > 4 else material
                
                # Handle comma-separated tags (e.g., "Hazardous, High")
                if tag and ',' in tag:
                    # Multiple RES types for this material
                    for single_tag in tag.split(','):
                        single_tag = single_tag.strip()
                        res_abbr = self._abbreviate_res_tag(single_tag)
                        if res_abbr:
                            display_parts.append(f"{res_abbr} {abbr}")
                else:
                    res_abbr = self._abbreviate_res_tag(tag)
                    if res_abbr:
                        display_parts.append(f"{res_abbr} {abbr}")
            
            return ", ".join(display_parts)
        except Exception as e:
            log.error(f"Error getting RES display: {e}")
            return ""

    def _parse_materials_from_hotspots(self, hotspots_str: str) -> List[str]:
        """Parse material names from hotspots display string
        
        Args:
            hotspots_str: String like "Plat(3), Pain(2), Alex(1)" or "Platinum (3)"
            
        Returns:
            List of material names
        """
        if not hotspots_str or hotspots_str in ["-", "No data", "None"]:
            return []
        
        materials = []
        # Split by comma
        parts = hotspots_str.split(',')
        for part in parts:
            part = part.strip()
            if not part:
                continue
            # Remove count suffix like "(3)"
            if '(' in part:
                mat = part.split('(')[0].strip()
            else:
                mat = part.strip()
            if mat:
                materials.append(mat)
        
        return materials


