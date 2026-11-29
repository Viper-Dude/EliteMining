"""Mining Session > Reports tab (moved from prospector_panel.py)."""

import csv
import datetime as dt
import json
import logging
import os
import re
import sys
import tkinter as tk
from tkinter import ttk, messagebox

from app_utils import centered_askyesno, centered_message, get_reports_dir
from column_visibility_helper import displayed_column
from config import _load_cfg, _save_cfg, scaled_font, scaled_px
from mining_statistics import read_session_report, session_date
from report_details_view import remove_report_backup
from ui.striped_treeview import StripedTreeview
from ui.theme import modern_color

try:
    from localization import t, get_material, get_abbr, to_english
except Exception:
    def t(key, **kwargs):
        return key
    def get_material(name):
        return name
    def get_abbr(name):
        return name

log = logging.getLogger("prospector_panel")


class ReportsTabMixin:
    def open_report_file_by_timestamp(self, system: str, body: str, timestamp_raw: str) -> bool:
        """Open the Session_*.txt report matching the given timestamp.

        Shared by the Reports tab's open_selected() and Ring Finder's
        "Open Mining Report" context menu item so both use identical
        file-lookup/open behavior.
        """
        self._set_status(f"Looking for report: {system} - {body}")
        try:
            from datetime import datetime
            timestamp = datetime.fromisoformat(timestamp_raw.replace('Z', ''))
            filename_timestamp = timestamp.strftime("%Y-%m-%d_%H-%M-%S")

            if os.path.exists(self.reports_dir):
                for filename in os.listdir(self.reports_dir):
                    if (filename.startswith('Session_') and
                            filename.endswith('.txt') and
                            filename_timestamp in filename):
                        fpath = os.path.join(self.reports_dir, filename)
                        self._set_status(f"Opening report: {filename}")
                        self._open_path(fpath)
                        return True

            self._set_status(f"Report file not found for {system} - {body}")
            self._open_path(self.reports_dir)
            return False
        except Exception as e:
            self._set_status(f"Error opening report: {e}")
            self._open_path(self.reports_dir)
            return False

    def _create_reports_panel(self, parent: ttk.Widget) -> None:
        """Create the reports panel interface within the provided parent widget."""
        # Create main frame with proper grid configuration
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)

        main_frame = ttk.Frame(parent)
        main_frame.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        self._reports_main_frame = main_frame
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(0, weight=0)  # Date filter
        main_frame.rowconfigure(1, weight=0)  # Hint text
        main_frame.rowconfigure(2, weight=0)  # Separator
        main_frame.rowconfigure(3, weight=1)  # Treeview
        main_frame.rowconfigure(4, weight=0)  # Horizontal scrollbar
        main_frame.rowconfigure(5, weight=0)  # Buttons

        # Filter frame with 3 independent dropdowns: Time, Performance, Source
        filter_frame = ttk.Frame(main_frame)
        filter_frame.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        
        # --- TIME filter ---
        self._time_filter_options = [
            ("all_time", t('reports.all_time')),
            ("last_1_day", t('reports.last_1_day')),
            ("last_2_days", t('reports.last_2_days')),
            ("last_3_days", t('reports.last_3_days')),
            ("last_7_days", t('reports.last_7_days')),
            ("last_30_days", t('reports.last_30_days')),
            ("last_90_days", t('reports.last_90_days')),
            ("last_180_days", t('reports.last_180_days')),
            ("this_year", t('reports.this_year')),
        ]
        self._time_display_to_key = {display: key for key, display in self._time_filter_options}
        time_display_values = [display for key, display in self._time_filter_options]
        
        ttk.Label(filter_frame, text=t('reports.time_label')).pack(side="left", padx=(0, 3))
        initial_time = t('reports.all_time')
        self._time_filter_var = tk.StringVar(value=initial_time)
        time_combo = ttk.Combobox(filter_frame, textvariable=self._time_filter_var,
                                  values=time_display_values, state="readonly", width=14)
        time_combo.pack(side="left", padx=(0, 10))
        time_combo.bind("<<ComboboxSelected>>", self._on_filter_changed)
        
        # --- PERFORMANCE filter ---
        self._perf_filter_options = [
            ("all", t('reports.all')),
            ("high_yield", t('reports.high_yield')),
            ("medium_yield", t('reports.medium_yield')),
            ("low_yield", t('reports.low_yield')),
            ("high_hit_rate", t('reports.high_hit_rate')),
            ("medium_hit_rate", t('reports.medium_hit_rate')),
            ("low_hit_rate", t('reports.low_hit_rate')),
            ("core_mining", t('reports.core_mining')),
        ]
        self._perf_display_to_key = {display: key for key, display in self._perf_filter_options}
        perf_display_values = [display for key, display in self._perf_filter_options]
        
        ttk.Label(filter_frame, text=t('reports.performance_label')).pack(side="left", padx=(0, 3))
        initial_perf = t('reports.all')
        self._perf_filter_var = tk.StringVar(value=initial_perf)
        perf_combo = ttk.Combobox(filter_frame, textvariable=self._perf_filter_var,
                                  values=perf_display_values, state="readonly", width=28)
        perf_combo.pack(side="left", padx=(0, 10))
        perf_combo.bind("<<ComboboxSelected>>", self._on_filter_changed)
        
        # --- SOURCE filter ---
        self._source_filter_options = [
            ("all", t('reports.all')),
            ("by_commodity", t('reports.by_commodity')),
            ("with_engineering_mats", t('reports.with_engineering_mats')),
            ("by_system", t('reports.by_system')),
            ("by_ship", t('reports.by_ship')),
        ]
        # All minable commodities for the By Commodity sub-filter (English keys)
        self._mining_commodities_english = [
            'Alexandrite', 'Bauxite', 'Benitoite', 'Bertrandite', 'Bromellite',
            'Coltan', 'Gallite', 'Gold', 'Grandidierite', 'Indite',
            'Lepidolite', 'Low Temperature Diamonds', 'Monazite', 'Musgravite',
            'Osmium', 'Painite', 'Palladium', 'Platinum', 'Rhodplumsite',
            'Rutile', 'Serendibite', 'Silver', 'Tritium', 'Uraninite', 'Void Opals',
        ]
        # Localized display names for dropdown (abbreviate long names like LTD)
        def _display_name(m):
            if m == 'Low Temperature Diamonds':
                return get_abbr(m)
            return get_material(m)
        self._mining_commodities_display = [_display_name(m) for m in self._mining_commodities_english]
        # Reverse map: localized display name → English key
        self._commodity_display_to_english = {_display_name(m): m for m in self._mining_commodities_english}
        self._source_display_to_key = {display: key for key, display in self._source_filter_options}
        source_display_values = [display for key, display in self._source_filter_options]
        
        ttk.Label(filter_frame, text=t('reports.source_label')).pack(side="left", padx=(0, 3))
        initial_source = t('reports.all')
        self._source_filter_var = tk.StringVar(value=initial_source)
        source_combo = ttk.Combobox(filter_frame, textvariable=self._source_filter_var,
                                    values=source_display_values, state="readonly", width=18)
        source_combo.pack(side="left", padx=(0, 5))
        source_combo.bind("<<ComboboxSelected>>", self._on_filter_changed)
        self.ToolTip(source_combo, t('reports.tooltip_source_filter'))
        
        # Dynamic sub-dropdown for By System / By Ship (hidden by default)
        self._sub_filter_var = tk.StringVar()
        self._sub_filter_combo = ttk.Combobox(filter_frame, textvariable=self._sub_filter_var,
                                               state="normal", width=32)
        self._sub_filter_all = []
        self._sub_filter_last = ''
        self._sub_suggest_popup = None
        self._sub_suggest_list = None
        self._sub_filter_combo.bind("<Down>", lambda e: self._on_sub_suggest_move(e, 1))
        self._sub_filter_combo.bind("<Up>", lambda e: self._on_sub_suggest_move(e, -1))
        self._sub_filter_combo.bind("<FocusOut>", lambda e: self._sub_filter_combo.after(200, self._hide_sub_suggestions))
        self._sub_filter_combo.bind("<<ComboboxSelected>>", self._on_sub_filter_changed)
        self._sub_filter_combo.bind("<KeyRelease>", self._on_sub_filter_typed)
        self._sub_filter_combo.bind("<Return>", self._on_sub_filter_commit)
        self._sub_filter_combo.bind("<Escape>", self._on_sub_filter_reset)
        self.ToolTip(self._sub_filter_combo, t('reports.tooltip_sub_filter'))

        # --- SEARCH box (right-aligned) ---
        self._reports_page_size = 100
        self._reports_limit = self._reports_page_size
        self._search_var = tk.StringVar()
        self._search_label = ttk.Label(filter_frame, text=t('reports.search_label'))
        self._search_label.pack(side="left", padx=(10, 3))
        search_entry = ttk.Entry(filter_frame, textvariable=self._search_var, width=22)
        search_entry.pack(side="left")
        search_entry.bind("<KeyRelease>", self._on_search_changed)
        self.ToolTip(search_entry, t('reports.tooltip_search'))

        # Hint text on a new line below filters
        hint_frame = ttk.Frame(main_frame)
        hint_frame.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 2))
        from config import load_theme
        reports_info = ttk.Label(hint_frame, text="\u24d8", foreground=modern_color("#8A94A3"),
                                 cursor="hand2", font=scaled_font(10))
        reports_info.pack(side="left")
        self.ToolTip(reports_info, t('reports.right_click_options'))
        self._cv_add_columns_button(hint_frame, 'reports_tab')
        self._reports_showing_label = ttk.Label(hint_frame, text="", foreground="#888888")
        self._reports_load_more_btn = ttk.Button(hint_frame, text=t('reports.load_more'), width=0, command=self._load_more_reports)

        # Spacing between filter and table
        ttk.Frame(main_frame, height=6).grid(row=2, column=0, columnspan=2)

        # Configure Reports tab Treeview style (theme-aware)
        from config import load_theme
        _tab_theme = load_theme()
        style = ttk.Style()
        
        if _tab_theme == "elite_orange":
            _tab_bg = "#1e1e1e"
            _tab_fg = "#ff8c00"
            _tab_hdr = "#1a1a1a"
            _tab_sel_bg = "#ff6600"
            _tab_sel_fg = "#000000"
            _tab_alt = "#252525"
        else:
            _tab_bg = "#1e1e1e"
            _tab_fg = "#e6e6e6"
            _tab_hdr = "#2a2a2a"
            _tab_sel_bg = "#0078d7"
            _tab_sel_fg = "#ffffff"
            _tab_alt = "#282828"
        
        style.configure("ReportsTab.Treeview",
                       rowheight=scaled_px(25),
                       borderwidth=1,
                       relief="solid",
                       bordercolor="#333333",
                       background=_tab_bg,
                       foreground=_tab_fg,
                       fieldbackground=_tab_bg,
                       font=scaled_font(9))
        style.configure("ReportsTab.Treeview.Heading",
                       borderwidth=1,
                       relief="groove",
                       background=_tab_hdr,
                       foreground=_tab_fg,
                       padding=[5, 5],
                       anchor="w",
                       font=scaled_font(9, "bold"))
        style.map("ReportsTab.Treeview",
                 background=[('selected', _tab_sel_bg)],
                 foreground=[('selected', _tab_sel_fg)])
        
        style.layout("ReportsTab.Treeview.Heading", [
            ('Treeheading.cell', {'sticky': 'nswe'}),
            ('Treeheading.border', {'sticky':'nswe', 'children': [
                ('Treeheading.padding', {'sticky':'nswe', 'children': [
                    ('Treeheading.image', {'side':'right', 'sticky':''}),
                    ('Treeheading.text', {'sticky':'we'})
                ]})
            ]})
        ])

        # Create wrapper frame for bordered table
        tree_frame_reports = ttk.Frame(main_frame, relief="solid", borderwidth=1)
        tree_frame_reports.grid(row=3, column=0, sticky="nsew")
        tree_frame_reports.grid_columnconfigure(0, weight=1)
        tree_frame_reports.grid_rowconfigure(0, weight=1)

        # Create sortable treeview with Material Analysis columns (Ship column added - parsed from journal files)
        self.reports_tree_tab = StripedTreeview(tree_frame_reports, columns=("date", "duration", "session_type", "ship", "system", "body", "ring_type", "tons", "tph", "tons_per", "asteroids", "materials", "total_hits", "core_hits", "hit_rate", "quality", "cargo", "prospects", "eng_materials", "comment", "_spacer"), show="headings", height=16, selectmode="extended", style="ReportsTab.Treeview")
        self.reports_tree_tab.grid(row=0, column=0, sticky="nsew")
        
        # Configure row tags for alternating colors (theme-aware)
        self.reports_tree_tab.tag_configure('oddrow', background=_tab_bg, foreground=_tab_fg)
        self.reports_tree_tab.tag_configure('evenrow', background=_tab_alt, foreground=_tab_fg)
        
        # Configure column headings
        self.reports_tree_tab.heading("date", text=t('reports.date_time'), anchor="w")
        self.reports_tree_tab.heading("duration", text=t('reports.duration'), anchor="w")
        self.reports_tree_tab.heading("session_type", text=t('reports.type'), anchor="w")
        self.reports_tree_tab.heading("ship", text=t('reports.ship'), anchor="w")
        self.reports_tree_tab.heading("system", text=t('reports.system'), anchor="w")
        self.reports_tree_tab.heading("body", text=t('reports.planet_ring'), anchor="w")
        self.reports_tree_tab.heading("ring_type", text=t('reports.ring_type'), anchor="w")
        self.reports_tree_tab.heading("tons", text=t('reports.total_tons'), anchor="w")
        self.reports_tree_tab.heading("tph", text=t('reports.tph'), anchor="w")
        self.reports_tree_tab.heading("tons_per", text=t('reports.tons_per_asteroid'), anchor="w")
        self.reports_tree_tab.heading("asteroids", text=t('reports.prospected'), anchor="w")
        self.reports_tree_tab.heading("materials", text=t('reports.mat_types'), anchor="w")
        # New column: Total Hits (number of asteroids that contained tracked materials)
        self.reports_tree_tab.heading("total_hits", text=t('reports.total_hits'), anchor="w")
        self.reports_tree_tab.heading("core_hits", text=t('reports.core_hits'), anchor="w")
        self.reports_tree_tab.heading("hit_rate", text=t('reports.hit_rate'), anchor="w")
        self.reports_tree_tab.heading("quality", text=t('reports.avg_yield'), anchor="w")
        self.reports_tree_tab.heading("cargo", text=t('reports.minerals_column'), anchor="w")
        self.reports_tree_tab.heading("prospects", text=t('reports.limpets'), anchor="w")
        self.reports_tree_tab.heading("eng_materials", text=t('reports.engineering_materials'), anchor="w")
        self.reports_tree_tab.heading("comment", text=t('reports.comment'), anchor="w")
        
        # Add sorting to tab treeview
        tab_sort_dirs = {}
        def sort_tab_col(col):
            try:
                reverse = tab_sort_dirs.get(col, False)
                items = [(self.reports_tree_tab.set(item, col), item) for item in self.reports_tree_tab.get_children('')]
                
                # Smart sorting based on column type  
                numeric_cols = {"tons", "tph", "tons_per", "hit_rate", "quality", "materials", "asteroids", "prospects", "total_hits"}
                if col == 'cargo':
                    # Sort by T/hr of the first (primary) material listed in the cargo column
                    import re as _re
                    def first_material_tph(x):
                        try:
                            # Matches "[961.5 t/hr]" or "(961.5 t/hr)"
                            m = _re.search(r'[\[\(]([\d.]+)\s*t/hr[\]\)]', str(x), _re.IGNORECASE)
                            return float(m.group(1)) if m else 0.0
                        except:
                            return 0.0
                    items.sort(key=lambda x: first_material_tph(x[0]), reverse=reverse)
                elif col in numeric_cols:
                    # Numeric sorting - handle "—", empty values, and percentages
                    def safe_float(x):
                        try:
                            val = str(x).replace("—", "0").replace("%", "").strip()
                            return float(val) if val else 0.0
                        except:
                            return 0.0
                    items.sort(key=lambda x: safe_float(x[0]), reverse=reverse)
                elif col == 'date':
                    # Sort by raw ISO timestamp — display format mm/dd/yy sorts incorrectly as string
                    def date_sort_key(item_id):
                        try:
                            session = self.reports_tab_session_lookup.get(item_id, {})
                            raw = session.get('timestamp_raw', '')
                            if raw:
                                return raw
                            display = self.reports_tree_tab.set(item_id, 'date')
                            return dt.datetime.strptime(display, "%m/%d/%y %H:%M").strftime("%Y-%m-%dT%H:%M:%S")
                        except Exception:
                            return ''
                    items_with_ids = [(item, date_sort_key(item)) for item in self.reports_tree_tab.get_children('')]
                    items_with_ids.sort(key=lambda x: x[1], reverse=reverse)
                    for index, (item, _) in enumerate(items_with_ids):
                        self.reports_tree_tab.move(item, '', index)
                    tab_sort_dirs[col] = not reverse
                    return
                else:
                    # String sorting for text columns
                    items.sort(key=lambda x: str(x[0]).lower(), reverse=reverse)

                for index, (val, item) in enumerate(items):
                    self.reports_tree_tab.move(item, '', index)
                tab_sort_dirs[col] = not reverse
            except Exception as e:
                log.error(f"Tab sorting error for column {col}: {e}")
                import traceback
                traceback.print_exc()
                # Fallback to simple string sort
                try:
                    items = [(self.reports_tree_tab.set(item, col), item) for item in self.reports_tree_tab.get_children('')]
                    items.sort(key=lambda x: str(x[0]).lower(), reverse=tab_sort_dirs.get(col, False))
                    for index, (val, item) in enumerate(items):
                        self.reports_tree_tab.move(item, '', index)
                    tab_sort_dirs[col] = not tab_sort_dirs.get(col, False)
                except Exception as e2:
                    log.error(f"Tab fallback sorting failed: {e2}")
            
            # CRITICAL: Rebuild tab session_lookup after sorting
            if hasattr(self, 'reports_tab_session_lookup') and hasattr(self, 'reports_tab_original_sessions'):
                # Create backup of original lookup data
                original_sessions_backup = list(self.reports_tab_session_lookup.values())
                new_tab_lookup = {}
                
                for item_id in self.reports_tree_tab.get_children(''):
                    values = self.reports_tree_tab.item(item_id, 'values')
                    # Find the original session data that matches these values using backup
                    for orig_session in original_sessions_backup:
                        if (orig_session.get('date') == values[0] and 
                                    orig_session.get('duration') == values[1] and 
                                    orig_session.get('system') == values[4] and
                                    orig_session.get('body') == values[5]):
                            new_tab_lookup[item_id] = orig_session
                            break
                
                self.reports_tab_session_lookup.clear()
                self.reports_tab_session_lookup.update(new_tab_lookup)
        
        from ui.sort_indicator import apply_sort_arrow
        _sort_tab_col_rows = sort_tab_col
        def sort_tab_col(col):
            if len(self.reports_tree_tab.get_children('')) < len(getattr(self, '_reports_filtered_sessions', ())):
                # Sort must cover every report, not just the loaded page
                self._reports_limit = None
                self._refresh_reports_tab()
            _sort_tab_col_rows(col)
            apply_sort_arrow(self.reports_tree_tab, col, not tab_sort_dirs.get(col, False))

        # Set commands for all tab treeview columns
        self.reports_tree_tab.heading("date", command=lambda: sort_tab_col("date"))
        self.reports_tree_tab.heading("duration", command=lambda: sort_tab_col("duration"))
        self.reports_tree_tab.heading("system", command=lambda: sort_tab_col("system"))
        self.reports_tree_tab.heading("body", command=lambda: sort_tab_col("body"))
        self.reports_tree_tab.heading("ring_type", command=lambda: sort_tab_col("ring_type"))
        self.reports_tree_tab.heading("tons", command=lambda: sort_tab_col("tons"))
        self.reports_tree_tab.heading("tph", command=lambda: sort_tab_col("tph"))
        self.reports_tree_tab.heading("tons_per", command=lambda: sort_tab_col("tons_per"))
        self.reports_tree_tab.heading("materials", command=lambda: sort_tab_col("materials"))
        self.reports_tree_tab.heading("asteroids", command=lambda: sort_tab_col("asteroids"))
        self.reports_tree_tab.heading("hit_rate", command=lambda: sort_tab_col("hit_rate"))
        self.reports_tree_tab.heading("quality", command=lambda: sort_tab_col("quality"))
        self.reports_tree_tab.heading("cargo", command=lambda: sort_tab_col("cargo"))
        self.reports_tree_tab.heading("prospects", command=lambda: sort_tab_col("prospects"))
        self.reports_tree_tab.heading("eng_materials", command=lambda: sort_tab_col("eng_materials"))
        self.reports_tree_tab.heading("comment", command=lambda: sort_tab_col("comment"))

        
        # Configure column widths - locked at startup size, no resizing allowed

        # minwidth is derived from the actual rendered header text width (at the
        # scaled heading font) rather than a fixed guess, so headers can never be
        # squeezed below what their own label needs, at any UI scale or language.
        import tkinter.font as _tkfont
        _reports_heading_font = _tkfont.Font(font=scaled_font(9, "bold"))
        _reports_base_widths = {"date": 161, "duration": 80, "session_type": 90, "ship": 250,
                        "system": 230, "body": 125, "ring_type": 100, "tons": 95, "tph": 60, "tons_per": 110,
                        "materials": 90, "total_hits": 90, "core_hits": 85, "asteroids": 95,
                        "hit_rate": 100, "quality": 140, "cargo": 350, "prospects": 80,
                        "eng_materials": 250, "comment": 90}
        _reports_header_pad = scaled_px(24)  # header cell padding + sort-arrow space

        def _reports_min_for(col_name):
            header_text = self.reports_tree_tab.heading(col_name, "text")
            text_width = _reports_heading_font.measure(header_text) + _reports_header_pad
            return max(text_width, scaled_px(50))

        _reports_minwidths = {col: _reports_min_for(col) for col in _reports_base_widths}

        _reports_anchors = {"date": "w", "duration": "w", "session_type": "w", "ship": "w",
                        "system": "w", "body": "w", "ring_type": "w", "tons": "w", "tph": "w",
                        "tons_per": "w", "materials": "w", "total_hits": "w",
                        "core_hits": "w", "asteroids": "w", "hit_rate": "w",
                        "quality": "w", "cargo": "w", "prospects": "w",
                        "eng_materials": "w", "comment": "w"}

        for col_name, base_width in _reports_base_widths.items():
            self.reports_tree_tab.column(col_name, width=max(scaled_px(base_width), _reports_minwidths[col_name]),
                                   minwidth=_reports_minwidths[col_name], stretch=False,
                                   anchor=_reports_anchors[col_name])
        # Spacer column — always last, gives every real column a draggable right border
        self.reports_tree_tab.heading("_spacer", text="", anchor="w")
        self.reports_tree_tab.column("_spacer", width=scaled_px(20), minwidth=scaled_px(20), stretch=True, anchor="w")

        # Setup column visibility for reports tab
        self.setup_column_visibility(
            tree=self.reports_tree_tab,
            columns=("date", "duration", "session_type", "ship", "system", "body", "ring_type", "tons", "tph", "tons_per", "asteroids", "materials", "total_hits", "core_hits", "hit_rate", "quality", "cargo", "prospects", "eng_materials", "comment"),
            default_widths={col: max(scaled_px(w), _reports_minwidths[col]) for col, w in _reports_base_widths.items()},
            config_key='reports_tab',
            use_displaycolumns=True,
            allow_reorder=True
        )

        # Load saved column widths from config — but never let an old (pre-scale)
        # saved width sit below the current scaled minwidth, or headers get squeezed.
        try:
            from config import load_mining_analysis_column_widths
            saved_widths = load_mining_analysis_column_widths()
            if saved_widths:
                for col_name, width in saved_widths.items():
                    try:
                        current_minwidth = self.reports_tree_tab.column(col_name, "minwidth")
                        self.reports_tree_tab.column(col_name, width=max(width, current_minwidth))
                    except Exception as e:
                        pass
            else:
                pass
        except Exception as e:
            pass

        # Bind column resize event to save widths
        def save_column_widths_tab(event=None):
            try:
                print("[DEBUG] ButtonRelease-1 triggered on Reports Tab, attempting to save column widths...")
                from config import save_mining_analysis_column_widths
                widths = {}
                for col in ["date", "duration", "session_type", "ship", "system", "body", "ring_type", "tons", "tph", "tons_per", "asteroids", "materials", "total_hits", "hit_rate", "quality", "cargo", "prospects", "eng_materials", "comment"]:
                    try:
                        widths[col] = self.reports_tree_tab.column(col, "width")
                    except:
                        pass
                print(f"[DEBUG] Saving Reports Tab column widths: {widths}")
                save_mining_analysis_column_widths(widths)
                print("[DEBUG] Reports Tab column widths saved successfully")
            except Exception as e:
                print(f"[DEBUG] Could not save Reports Tab column widths: {e}")
        
        self.reports_tree_tab.bind("<ButtonRelease-1>", save_column_widths_tab)
        # Deselect when clicking empty space
        self.reports_tree_tab.bind("<Button-1>", lambda e: self._deselect_on_empty_click(e, self.reports_tree_tab))

        # Add vertical scrollbar
        v_scrollbar = ttk.Scrollbar(tree_frame_reports, orient="vertical", command=self.reports_tree_tab.yview)
        v_scrollbar.grid(row=0, column=1, sticky="ns")
        self.reports_tree_tab.configure(yscrollcommand=v_scrollbar.set)

        # Add horizontal scrollbar
        h_scrollbar = ttk.Scrollbar(main_frame, orient="horizontal", command=self.reports_tree_tab.xview)
        h_scrollbar.grid(row=4, column=0, sticky="ew")
        self.reports_tree_tab.configure(xscrollcommand=h_scrollbar.set)

        # Word wrap toggle variable for reports tab
        self.reports_tab_word_wrap_enabled = tk.BooleanVar(value=False)

        # Add buttons at the bottom
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=5, column=0, columnspan=2, pady=(8, 0), sticky="ew")
        self._reports_summary_label = ttk.Label(button_frame, text="", foreground="#888888")
        self._reports_summary_label.pack(side="right", padx=(10, 5))

        # CSV file path for button commands
        csv_path = os.path.join(self.reports_dir, "sessions_index.csv")
        
        # Theme-aware button colors
        if _tab_theme == "elite_orange":
            _btn_bg = "#1a1a1a"
            _btn_fg = "#ff8c00"
            _btn_active_bg = "#333333"
            _btn_active_fg = "#ffa500"
        else:
            _btn_bg = "#444444"
            _btn_fg = "#ffffff"
            _btn_active_bg = "#555555"
            _btn_active_fg = "#ffffff"
        
        # Rebuild CSV button
        rebuild_btn = tk.Button(button_frame, text=t('reports.rebuild_csv'), 
                               command=lambda: self._force_rebuild_and_refresh(), 
                               bg=_btn_bg, fg=_btn_fg, 
                               activebackground=_btn_active_bg, activeforeground=_btn_active_fg, 
                               relief="solid", bd=1, 
                               highlightbackground="#666666", highlightcolor="#666666")
        rebuild_btn.pack(side="left", padx=(0, 5))
        self.ToolTip(rebuild_btn, t('tooltips.rebuild_csv'))
        
        # Open Folder button
        folder_btn = tk.Button(button_frame, text=t('reports.open_folder'), 
                              command=lambda: self._open_path(self.reports_dir), 
                              bg=_btn_bg, fg=_btn_fg, 
                              activebackground=_btn_active_bg, activeforeground=_btn_active_fg, 
                              relief="solid", bd=1, 
                              highlightbackground="#666666", highlightcolor="#666666")
        folder_btn.pack(side="left", padx=(0, 5))
        self.ToolTip(folder_btn, t('tooltips.open_folder'))
        
        # Export CSV button  
        export_btn = tk.Button(button_frame, text=t('reports.export_csv'), 
                              command=lambda: self._export_csv(csv_path), 
                              bg=_btn_bg, fg=_btn_fg, 
                              activebackground=_btn_active_bg, activeforeground=_btn_active_fg, 
                              relief="solid", bd=1, 
                              highlightbackground="#666666", highlightcolor="#666666")
        export_btn.pack(side="left", padx=(0, 5))
        self.ToolTip(export_btn, t('tooltips.export_csv'))
        
        # Share to Discord button (Discord brand color #5865F2)
        discord_btn = tk.Button(button_frame, text=t('reports.share_discord'), 
                               command=self._share_to_discord, 
                               bg="#5865F2", fg="#ffffff", 
                               activebackground="#4752C4", activeforeground="#ffffff", 
                               relief="solid", bd=1, 
                               highlightbackground="#666666", highlightcolor="#666666")
        discord_btn.pack(side="left", padx=(0, 5))
        self.ToolTip(discord_btn, t('tooltips.discord_share'))
        
        # Mining Card button (orange accent)
        card_btn = tk.Button(button_frame, text=t('reports.mining_card'), 
                            command=self._on_mining_card_button,
                            bg="#ff6600", fg="#ffffff",
                            activebackground="#cc5500", activeforeground="#ffffff",
                            relief="solid", bd=1,
                            highlightbackground="#666666", highlightcolor="#666666")
        card_btn.pack(side="left", padx=(0, 5))
        self.ToolTip(card_btn, t('tooltips.mining_card'))
        self._card_btn = card_btn
        for _b in (rebuild_btn, folder_btn, export_btn, discord_btn, card_btn):
            _b.configure(font=scaled_font(8), padx=scaled_px(6))
        self._reports_summary_label.configure(font=scaled_font(8))
        self._reports_notice_label = ttk.Label(button_frame, text="", foreground="#888888", font=scaled_font(8))
        self._reports_notice_label.pack(side="left", padx=(8, 0))
        self.reports_tree_tab.bind("<<TreeviewSelect>>", lambda e: self._update_card_button(), add='+')
        
        # Add double-click functionality for opening report files
        def open_selected():
            selected = self.reports_tree_tab.selection()
            if not selected:
                return
            
            # Use the session lookup for exact data
            item_id = selected[0]
            if item_id not in self.reports_tab_session_lookup:
                self._set_status("Session data not found for selected item")
                self._open_path(self.reports_dir)
                return
            
            session = self.reports_tab_session_lookup[item_id]
            system = session['system']
            body = session['body']
            timestamp_raw = session['timestamp_raw']

            self.open_report_file_by_timestamp(system, body, timestamp_raw)

        def bookmark_selected():
            """Bookmark the selected mining location from reports"""
            try:
                selected = self.reports_tree_tab.selection()
                if not selected:
                    self._set_status("No session selected to bookmark")
                    return
                
                # Get session data from selected item
                item = selected[0]
                values = self.reports_tree_tab.item(item, 'values')
                if len(values) < 6:
                    self._set_status("Invalid session data for bookmarking")
                    return
                
                # Extract system and body from session
                # Column order: date(0), duration(1), session_type(2), ship(3), system(4), body(5)
                system = values[4]  # System column
                body = values[5]    # Body column
                
                if system in ["Unknown", ""] or body in ["Unknown", ""]:
                    self._set_status("Cannot bookmark location with unknown system or body")
                    return
                
                # Get materials and yield data from session lookup if available
                materials = ""
                avg_yield = ""
                last_mined = ""
                mineral_tph = {}

                if hasattr(self, 'reports_tab_session_lookup') and item in self.reports_tab_session_lookup:
                    session_data = self.reports_tab_session_lookup[item]
                    
                    # Extract materials from breakdown data
                    materials_breakdown = session_data.get('materials_breakdown_raw', '')
                    if not materials_breakdown:
                        # Try alternative fields
                        materials_breakdown = session_data.get('cargo_raw', session_data.get('cargo', ''))
                    
                    if materials_breakdown and materials_breakdown != '—':
                        # Extract just material names from "Material: quantity" format
                        material_names = []
                        
                        # Try different separators - could be ';' or '\n' or other
                        separators = [';', '\n', ',']
                        parts = [materials_breakdown]  # Start with the whole string
                        
                        for sep in separators:
                            if sep in materials_breakdown:
                                parts = materials_breakdown.split(sep)
                                break
                        
                        for part in parts:
                            part = part.strip()
                            if ':' in part:
                                material_name = part.split(':')[0].strip()
                                if material_name:
                                    material_names.append(material_name)
                            elif part and not part.isdigit():  # If no colon, might be just material name
                                material_names.append(part)
                        
                        if material_names:
                            materials = ', '.join(material_names)
                    
                    # Per-mineral T/hr ("Platinum: 12.5, Painite: 6.4")
                    for pair in session_data.get('material_tph_breakdown', '').split(','):
                        if ':' in pair:
                            mat, _, val = pair.partition(':')
                            try:
                                mineral_tph[mat.strip()] = float(val)
                            except ValueError:
                                pass

                    # Extract yield information (tons per hour)
                    tph = session_data.get('overall_tph', session_data.get('tph', 0))
                    if tph and tph != '—':
                        try:
                            tph_val = float(tph) if isinstance(tph, (int, float)) else float(tph.replace(' T/hr', ''))
                            if tph_val > 0:
                                avg_yield = f"{tph_val:.1f} T/hr"
                        except (ValueError, AttributeError):
                            pass
                    
                    # Extract session date for last mined
                    timestamp_raw = session_data.get('timestamp_raw', '')
                    if timestamp_raw:
                        try:
                            # Parse the timestamp and format as YYYY-MM-DD
                            if timestamp_raw.endswith('Z'):
                                # UTC format
                                timestamp = dt.datetime.fromisoformat(timestamp_raw.replace('Z', '+00:00'))
                                timestamp = timestamp.replace(tzinfo=dt.timezone.utc).astimezone()
                            else:
                                # Local time format
                                timestamp = dt.datetime.fromisoformat(timestamp_raw)
                            last_mined = timestamp.strftime('%Y-%m-%d')
                        except:
                            # Fallback: try to extract date from the session display date
                            display_date = session_data.get('date', '')
                            if display_date:
                                try:
                                    # Parse MM/DD/YY HH:MM format and convert to YYYY-MM-DD
                                    parsed_date = dt.datetime.strptime(display_date, '%m/%d/%y %H:%M')
                                    last_mined = parsed_date.strftime('%Y-%m-%d')
                                except:
                                    pass
                
                ring_type = ''
                try:
                    from ring_finder import translate_ring_type
                    ring_type = translate_ring_type(self.main_app.cargo_monitor.user_db.get_ring_type(system, body) or '')
                except Exception:
                    pass

                # Show bookmark dialog with pre-filled data
                self._show_bookmark_dialog({
                    'system': system,
                    'body': body,
                    'hotspot': ring_type,
                    'materials': materials,
                    'avg_yield': avg_yield,
                    'mineral_tph': mineral_tph,
                    'last_mined': last_mined,
                    'notes': ''
                })
                
            except Exception as e:
                self._set_status(f"Error bookmarking location: {e}")

        def copy_system_name_tab():
            """Copy selected system name to clipboard from reports tab"""
            try:
                selected_items = self.reports_tree_tab.selection()
                if not selected_items:
                    self._set_status("No report selected")
                    return
                
                # Get selected report data
                item = selected_items[0]
                values = self.reports_tree_tab.item(item, 'values')
                if not values or len(values) < 3:
                    self._set_status("Invalid report data")
                    return
                
                # System name is in column index 4 (date, duration, session_type, ship, system...)
                system_name = values[4]
                if system_name:
                    # Copy to clipboard
                    self.clipboard_clear()
                    self.clipboard_append(system_name)
                    self.update()  # Required to ensure clipboard is updated
                    
                    # Show brief status message
                    self._set_status(f"Copied '{system_name}' to clipboard")
                else:
                    self._set_status("No system name found")
                    
            except Exception as e:
                self._set_status(f"Error copying system name: {e}")

        def handle_double_click(event):
            """Handle double-click on reports tree - open file or edit comment"""
            # Identify which column was clicked
            item = self.reports_tree_tab.identify('item', event.x, event.y)
            column = self.reports_tree_tab.identify('column', event.x, event.y)
            
            if not item:
                return
            
            clicked_column = displayed_column(self.reports_tree_tab, column)

            if clicked_column == 'comment':
                self._edit_comment_popup_reports(event)
                return
            self._show_report_details(item)

        def open_details_from_key(_event=None):
            selected = self.reports_tree_tab.selection()
            if len(selected) == 1:
                self._show_report_details(selected[0])
            return 'break'

        self._reports_bookmark_selected = bookmark_selected
        self.reports_tree_tab.bind("<Double-1>", handle_double_click)
        self.reports_tree_tab.bind("<Return>", open_details_from_key)
        
        def handle_single_click(event):
            item = self.reports_tree_tab.identify_row(event.y)
            column = self.reports_tree_tab.identify_column(event.x)
            if item and column and displayed_column(self.reports_tree_tab, column) == "comment":
                self._edit_comment(self.reports_tree_tab, item)
                return "break"
            return None

        self.reports_tree_tab.bind("<Button-1>", handle_single_click)
        self.reports_tree_tab.bind("<Motion>", lambda e: self._show_header_tooltip(e, self.reports_tree_tab))
        
        # Bind tooltip directly to heading events
        def show_heading_tooltip(event):
            region = self.reports_tree_tab.identify_region(event.x, event.y)
            if region == "heading":
                self._show_header_tooltip(event, self.reports_tree_tab)
        
        self.reports_tree_tab.bind("<Enter>", show_heading_tooltip)

        from ui.cell_tooltip import attach_cell_tooltip
        attach_cell_tooltip(self.reports_tree_tab, "comment", lambda item: self.reports_tab_session_lookup.get(item, {}).get('comment', ''))
        
        # Hide tooltip when mouse leaves the tree
        def hide_tooltip(event):
            if hasattr(self, '_reports_tooltip_window') and self._reports_tooltip_window:
                self._reports_tooltip_window.destroy()
                self._reports_tooltip_window = None
                self._current_tooltip_column = None
        
        self.reports_tree_tab.bind("<Leave>", hide_tooltip)
        
        # Initialize tooltip window for reports tab
        self._reports_tooltip_window = None
        
        # Context menu for right-click delete functionality
        def show_context_menu(event):
            try:
                # Clear existing selection and select the item under cursor
                item = self.reports_tree_tab.identify_row(event.y)
                if item:
                    # If item is not already selected, clear selection and select it
                    selected_items = self.reports_tree_tab.selection()
                    if item not in selected_items:
                        self.reports_tree_tab.selection_set(item)
                    
                    context_menu = self._create_location_menu(self.reports_tree_tab)
                    context_menu.add_command(label=t('report_details.open_details'), command=lambda: self._show_report_details(item))
                    context_menu.add_command(label=t('context_menu.open_report_txt'), command=lambda: open_selected())
                    context_menu.add_separator()
                    context_menu.add_command(label=t('context_menu.bookmark_location'), command=lambda: bookmark_selected())
                    context_menu.add_separator()
                    system = self.reports_tree_tab.set(item, 'system')
                    self._add_location_actions(context_menu, system, 'reports', copy_system_name_tab)
                    context_menu.add_separator()
                    context_menu.add_command(label=t('context_menu.share_discord'), command=lambda: self._share_selected_to_discord())
                    _sel = self.reports_tree_tab.selection()
                    _sel_session = self.reports_tab_session_lookup.get(_sel[0]) if len(_sel) == 1 else None
                    if _sel_session and os.path.exists(self._get_card_path(_sel_session)):
                        context_menu.add_command(label=t('context_menu.open_mining_card'), command=lambda: self._open_mining_card_from_report())
                    else:
                        context_menu.add_command(label=t('context_menu.create_mining_card'), command=lambda: self._create_mining_card_from_report())
                    context_menu.add_separator()
                    context_menu.add_command(label=t('context_menu.delete_complete_session'), command=lambda: delete_selected())
                    
                    # Show the menu at cursor position
                    context_menu.tk_popup(event.x_root, event.y_root)
                    
            except Exception as e:
                self._set_status(f"Error showing context menu: {e}")
        
        def delete_selected():
            try:
                selected_items = self.reports_tree_tab.selection()
                if not selected_items:
                    self._set_status("No report selected for deletion")
                    return
                
                # Get report info for confirmation using the session lookup
                item_count = len(selected_items)
                if item_count == 1:
                    item_id = selected_items[0]
                    if item_id in self.reports_tab_session_lookup:
                        session = self.reports_tab_session_lookup[item_id]
                        system = session['system']
                        body = session['body']
                        date_str = session['date']
                        duration = session.get('elapsed', 'Unknown')
                        tons = session.get('tons', 'Unknown')
                        msg = (t('context_menu.delete_session_confirm') + "\n\n"
                              f"{t('context_menu.session_details')}\n"
                              f"• {t('context_menu.date_label')} {date_str}\n"
                              f"• {t('context_menu.system_label')} {system}\n"
                              f"• {t('context_menu.body_label')} {body}\n"
                              f"• {t('context_menu.duration_label')} {duration}\n"
                              f"• {t('context_menu.tons_mined_label')} {tons}\n\n"
                              f"{t('context_menu.will_delete')}\n"
                              f"• {t('context_menu.csv_entry')}\n"
                              f"• {t('context_menu.report_file')}\n"
                              f"• {t('context_menu.graph_files')}\n"
                              f"• {t('context_menu.html_report')}\n"
                              f"• {t('context_menu.mining_card')}\n"
                              f"• {t('context_menu.screenshots')}\n\n"
                              f"{t('context_menu.cannot_undone')}")
                        title = t('context_menu.delete_session_title')
                    else:
                        self._set_status("Session data not found for selected item")
                        return
                else:
                    # Build list of sessions to be deleted for display
                    sessions_to_delete = []
                    for item_id in selected_items:
                        if item_id in self.reports_tab_session_lookup:
                            session = self.reports_tab_session_lookup[item_id]
                            sessions_to_delete.append(session)
                    
                    msg = t('context_menu.delete_sessions_confirm', count=item_count) + "\n\n"
                    msg += t('context_menu.sessions_to_delete') + "\n"
                    for i, session in enumerate(sessions_to_delete[:5], 1):  # Show max 5 items
                        msg += f"  {i}. {session['date']} - {session['system']}/{session['body']}\n"
                    if len(sessions_to_delete) > 5:
                        msg += t('context_menu.and_more', count=len(sessions_to_delete) - 5) + "\n"
                    msg += f"\n{t('context_menu.will_delete')}\n"
                    msg += f"• {t('context_menu.all_csv_entries')}\n"
                    msg += f"• {t('context_menu.all_report_files')}\n\n"
                    msg += t('context_menu.cannot_undone')
                    title = t('context_menu.delete_sessions_title')
                
                # Confirm deletion
                from ui.dialogs import centered_yesno_dialog
                if centered_yesno_dialog(
                    self.winfo_toplevel(),
                    title,
                    msg
                ):
                    deleted_files = []
                    
                    for item_id in selected_items:
                        if item_id not in self.reports_tab_session_lookup:
                            self._set_status(f"Session data not found for item {item_id}")
                            continue
                            
                        session = self.reports_tab_session_lookup[item_id]
                        system = session['system']
                        body = session['body']
                        timestamp_raw = session['timestamp_raw']
                        
                        self._set_status(f"Deleting {system}-{body}")
                        
                        try:
                            # Find and delete CSV entry by exact timestamp match
                            csv_path = os.path.join(self.reports_dir, "sessions_index.csv")
                            if os.path.exists(csv_path):
                                import csv
                                rows_to_keep = []
                                
                                with open(csv_path, 'r', encoding='utf-8') as f:
                                    reader = csv.reader(f)
                                    for row in reader:
                                        if len(row) > 0 and row[0] != timestamp_raw:
                                            rows_to_keep.append(row)
                                        # Skip the row with matching timestamp (delete it)
                                
                                # Write updated CSV
                                with open(csv_path, 'w', newline='', encoding='utf-8') as f:
                                    writer = csv.writer(f)
                                    writer.writerows(rows_to_keep)
                            
                            # Find and delete the report file by timestamp
                            try:
                                from datetime import datetime
                                dt = datetime.fromisoformat(timestamp_raw.replace('Z', ''))
                                filename_timestamp = dt.strftime("%Y-%m-%d_%H-%M-%S")
                                
                                file_deleted = False
                                for filename in os.listdir(self.reports_dir):
                                    if (filename.startswith('Session_') and 
                                        filename.endswith('.txt') and
                                        filename_timestamp in filename):
                                        file_path = os.path.join(self.reports_dir, filename)
                                        os.remove(file_path)
                                        remove_report_backup(self.reports_dir, filename)
                                        deleted_files.append(filename)
                                        file_deleted = True
                                        break
                                
                                if file_deleted:
                                    self._set_status(f"Deleted: {system}-{body}")
                                else:
                                    self._set_status(f"CSV updated for {system}-{body} (file not found)")
                                    
                            except Exception as e:
                                self._set_status(f"Error deleting file: {e}")
                            
                            # Delete corresponding graph files
                            try:
                                # Get graphs directory using centralized path utility
                                graphs_dir = os.path.join(get_reports_dir(), "Graphs")
                                
                                if os.path.exists(graphs_dir):
                                    # Create session prefix using same logic as auto_save_graphs
                                    try:
                                        dt = datetime.fromisoformat(timestamp_raw.replace('Z', ''))
                                        timestamp = dt.strftime("%Y-%m-%d_%H-%M-%S")
                                        session_prefix = f"Session_{timestamp}"
                                        
                                        if system:
                                            clean_system = "".join(c for c in system if c.isalnum() or c in (' ', '-', '_')).strip()
                                            clean_system = clean_system.replace(' ', '_')
                                            session_prefix += f"_{clean_system}"
                                        
                                        if body:
                                            clean_body = "".join(c for c in body if c.isalnum() or c in (' ', '-', '_')).strip()
                                            clean_body = clean_body.replace(' ', '_')
                                            session_prefix += f"_{clean_body}"
                                        
                                        # Delete graph files
                                        deleted_graphs = []
                                        for graph_file in os.listdir(graphs_dir):
                                            if graph_file.startswith(session_prefix) and graph_file.endswith('.png'):
                                                graph_path = os.path.join(graphs_dir, graph_file)
                                                os.remove(graph_path)
                                                deleted_graphs.append(graph_file)
                                        
                                        # Update graph mappings JSON
                                        mappings_file = os.path.join(graphs_dir, "graph_mappings.json")
                                        if os.path.exists(mappings_file):
                                            try:
                                                with open(mappings_file, 'r', encoding='utf-8') as f:
                                                    mappings = json.load(f)
                                                if session_prefix in mappings:
                                                    del mappings[session_prefix]
                                                    with open(mappings_file, 'w', encoding='utf-8') as f:
                                                        json.dump(mappings, f, indent=2)
                                            except Exception as map_error:
                                                log.exception("Updating graph mappings after report delete failed")
                                                
                                            if deleted_graphs:
                                                pass  # Graphs deleted successfully
                                            
                                    except Exception as graph_error:
                                        log.exception("Deleting report graphs failed")
                            except Exception as graph_error:
                                log.exception("Deleting report graphs failed")
                            
                            # Delete corresponding mining card (v4.4.3+)
                            try:
                                cards_dir = os.path.join(get_reports_dir(), "Cards")
                                
                                if os.path.exists(cards_dir):
                                    try:
                                        # Build expected card filename from session data
                                        from datetime import datetime
                                        dt = datetime.fromisoformat(timestamp_raw.replace('Z', ''))
                                        timestamp_str = dt.strftime("%Y-%m-%d_%H-%M-%S")
                                        
                                        clean_system = system.replace(' ', '_')
                                        clean_body = body.replace(' ', '_')
                                        
                                        expected_card = f"Session_{timestamp_str}_{clean_system}_{clean_body}_Card.png"
                                        card_path = os.path.join(cards_dir, expected_card)
                                        
                                        if os.path.exists(card_path):
                                            os.remove(card_path)
                                    except Exception as e:
                                        log.error(f"[DELETE] Error deleting mining card: {e}")
                                        import traceback
                                        traceback.print_exc()
                            except Exception as e:
                                log.error(f"[DELETE] Error in card deletion: {e}")
                            
                            # Delete screenshots and HTML report
                            try:
                                values = self.reports_tree_tab.item(item_id, 'values')
                                if values and len(values) >= 6:
                                    display_date = values[0]  # Date column
                                    # Columns: date, duration, session_type, ship, system, body...
                                    system_val = values[4] if len(values) > 4 else system  # System is column 4
                                    body_val = values[5] if len(values) > 5 else body      # Body is column 5
                                    report_id = f"{display_date}_{system_val}_{body_val}"
                                    
                                    # Delete HTML file
                                    html_filename = self._get_report_filenames(report_id)
                                    if html_filename:
                                        html_path = os.path.join(self.reports_dir, "Detailed Reports", html_filename)
                                        if os.path.exists(html_path):
                                            os.remove(html_path)
                                        
                                        # Remove from mappings
                                        mappings_file = os.path.join(self.reports_dir, "Detailed Reports", "detailed_report_mappings.json")
                                        if os.path.exists(mappings_file):
                                            try:
                                                with open(mappings_file, 'r', encoding='utf-8') as f:
                                                    mappings = json.load(f)
                                                if report_id in mappings:
                                                    del mappings[report_id]
                                                    with open(mappings_file, 'w', encoding='utf-8') as f:
                                                        json.dump(mappings, f, indent=2)
                                            except Exception as e:
                                                log.exception("Updating detailed report mappings after delete failed")
                                    
                                    # Delete screenshots - try multiple report_id formats for compatibility
                                    screenshots = self._get_report_screenshots(report_id)
                                    
                                    # If not found, try alternate formats for older screenshots
                                    if not screenshots:
                                        session_type = values[2] if len(values) > 2 else ""  # Session type is column 2
                                        ship_name = values[3] if len(values) > 3 else ""     # Ship is column 3
                                        
                                        # Try old format 1: date_sessiontype_ship (old screenshot bug)
                                        if session_type and ship_name:
                                            old_format1 = f"{display_date}_{session_type}_{ship_name}"
                                            screenshots = self._get_report_screenshots(old_format1)
                                            if screenshots:
                                                report_id = old_format1
                                        
                                        # Try old format 2: date_ship_system (alternate format)
                                        if not screenshots and ship_name:
                                            old_format2 = f"{display_date}_{ship_name}_{system_val}"
                                            screenshots = self._get_report_screenshots(old_format2)
                                            if screenshots:
                                                report_id = old_format2
                                    
                                    for screenshot_path in screenshots:
                                        if os.path.exists(screenshot_path):
                                            os.remove(screenshot_path)
                                    
                                    # Remove screenshots from mapping file
                                    screenshots_map_file = os.path.join(self.reports_dir, "Detailed Reports", "screenshot_mappings.json")
                                    if os.path.exists(screenshots_map_file):
                                        try:
                                            with open(screenshots_map_file, 'r', encoding='utf-8') as f:
                                                screenshot_mappings = json.load(f)
                                            if report_id in screenshot_mappings:
                                                del screenshot_mappings[report_id]
                                                with open(screenshots_map_file, 'w', encoding='utf-8') as f:
                                                    json.dump(screenshot_mappings, f, indent=2)
                                        except Exception as e:
                                            log.exception("Updating screenshot mappings after report delete failed")
                            except Exception as e:
                                log.exception("Deleting report files failed")
                        except Exception as e:
                            self._set_status(f"Error deleting {system}-{body}: {e}")
                    
                    # Refresh the display
                    self._refresh_reports_tab()
                    
                    if deleted_files:
                        self._set_status(f"Deleted {len(deleted_files)} report file(s)")
                    else:
                        self._set_status("Deletion completed")
                        
            except Exception as e:
                self._set_status(f"Error during deletion: {e}")
        
        # Register context menu handler for this specific tree
        if not hasattr(self, '_context_handlers'):
            self._context_handlers = {}
        self._context_handlers['reports_tab'] = show_context_menu
        
        # Note: Right-click binding handled by column visibility mixin
        
        # Add tooltip functionality for reports tab column headers and cells
        # This must be done AFTER all other bindings to avoid conflicts
        # Removed for now - will be re-implemented
        
        # Load and display initial data
        self._refresh_reports_tab()

    def _on_filter_changed(self, event=None) -> None:
        """Handle any of the 3 filter dropdowns changing"""
        if event and hasattr(event, 'widget'):
            event.widget.selection_clear()
        
        # Persist all 3 filter selections
        try:
            from config import update_config_value
            time_display = self._time_filter_var.get() if hasattr(self, '_time_filter_var') else ''
            time_key = getattr(self, '_time_display_to_key', {}).get(time_display)
            if time_key:
                update_config_value('reports_time_filter_key', time_key)
            
            perf_display = self._perf_filter_var.get() if hasattr(self, '_perf_filter_var') else ''
            perf_key = getattr(self, '_perf_display_to_key', {}).get(perf_display)
            if perf_key:
                update_config_value('reports_perf_filter_key', perf_key)
            
            source_display = self._source_filter_var.get() if hasattr(self, '_source_filter_var') else ''
            source_key = getattr(self, '_source_display_to_key', {}).get(source_display)
            if source_key:
                update_config_value('reports_source_filter_key', source_key)
        except Exception:
            log.exception("Saving report filters failed")
        
        # Show/hide dynamic sub-filter for By System / By Ship
        source_display = self._source_filter_var.get() if hasattr(self, '_source_filter_var') else ''
        source_key = getattr(self, '_source_display_to_key', {}).get(source_display, '')
        
        if source_key == 'by_commodity':
            commodities = getattr(self, '_mining_commodities_display', [])
            self._set_sub_filter_values(commodities)
            if commodities and self._sub_filter_var.get() not in commodities:
                self._sub_filter_var.set(commodities[0])
            self._sub_filter_last = self._sub_filter_var.get()
            self._sub_filter_combo.pack(side="left", padx=(5, 0), before=self._search_label)
        elif source_key == 'by_system':
            systems = self._get_unique_systems_from_csv()
            self._set_sub_filter_values(systems)
            if systems and self._sub_filter_var.get() not in systems:
                self._sub_filter_var.set(systems[0])
            self._sub_filter_last = self._sub_filter_var.get()
            self._sub_filter_combo.pack(side="left", padx=(5, 0), before=self._search_label)
        elif source_key == 'by_ship':
            ships = self._get_unique_ships_from_csv()
            self._set_sub_filter_values(ships)
            if ships and self._sub_filter_var.get() not in ships:
                self._sub_filter_var.set(ships[0])
            self._sub_filter_last = self._sub_filter_var.get()
            self._sub_filter_combo.pack(side="left", padx=(5, 0), before=self._search_label)
        else:
            self._sub_filter_combo.pack_forget()
            self._sub_filter_var.set('')

        self._reports_limit = self._reports_page_size
        self._refresh_reports_tab()

    def _on_date_filter_changed(self, event=None) -> None:
        """Legacy compatibility — redirects to new combined filter handler"""
        self._on_filter_changed(event)

    def _on_sub_filter_changed(self, event=None) -> None:
        """Handle sub-filter dropdown change (By System / By Ship value selection)"""
        if event and hasattr(event, 'widget'):
            event.widget.selection_clear()
        self._sub_filter_last = self._sub_filter_var.get()
        self._set_sub_filter_values(self._sub_filter_all)
        self._reports_limit = self._reports_page_size
        self._refresh_reports_tab()

    def _on_search_changed(self, event=None) -> None:
        if getattr(self, '_search_after_id', None):
            self.after_cancel(self._search_after_id)
        self._search_after_id = self.after(250, self._apply_search)

    def _apply_search(self) -> None:
        self._search_after_id = None
        self._reports_limit = self._reports_page_size
        self._refresh_reports_tab()

    def _load_more_reports(self) -> None:
        self._reports_limit += self._reports_page_size
        self._refresh_reports_tab()

    def _set_sub_filter_values(self, values) -> None:
        self._sub_filter_all = list(values)
        self._sub_filter_combo.configure(values=self._sub_filter_all)

    def _on_sub_filter_typed(self, event=None) -> None:
        """Narrow the dropdown list to entries containing the typed text"""
        if event and event.keysym in ('Return', 'Escape', 'Tab', 'Up', 'Down', 'Left', 'Right'):
            return
        text = self._sub_filter_var.get().strip().lower()
        matches = [v for v in self._sub_filter_all if text in v.lower()] if text else self._sub_filter_all
        self._sub_filter_combo.configure(values=matches)
        self._show_sub_suggestions(matches if text else [])

    def _show_sub_suggestions(self, matches) -> None:
        """Focus-free suggestion list under the sub-filter field (ttk popdown would steal typing focus)"""
        if not matches:
            self._hide_sub_suggestions()
            return
        combo = self._sub_filter_combo
        if self._sub_suggest_popup is None:
            from config import load_theme
            if load_theme() == "elite_orange":
                bg, fg, sel_bg, sel_fg = "#1e1e1e", "#ff8c00", "#ff6600", "#000000"
            else:
                bg, fg, sel_bg, sel_fg = "#2d2d2d", "#ffffff", "#404040", "#ffffff"
            popup = tk.Toplevel(combo)
            popup.withdraw()
            popup.overrideredirect(True)
            popup.attributes('-topmost', True)
            lb = tk.Listbox(popup, bg=bg, fg=fg, selectbackground=sel_bg, selectforeground=sel_fg,
                            activestyle='none', exportselection=False, highlightthickness=0,
                            borderwidth=1, relief='solid', font=scaled_font(9))
            lb.pack(fill='both', expand=True)
            lb.bind('<ButtonRelease-1>', self._on_sub_suggest_click)
            self._sub_suggest_popup, self._sub_suggest_list = popup, lb
        popup, lb = self._sub_suggest_popup, self._sub_suggest_list
        lb.delete(0, 'end')
        for m in matches:
            lb.insert('end', m)
        lb.selection_set(0)
        lb.configure(height=min(len(matches), 10))
        popup.update_idletasks()
        popup.geometry(f"{combo.winfo_width()}x{lb.winfo_reqheight()}+{combo.winfo_rootx()}+{combo.winfo_rooty() + combo.winfo_height()}")
        popup.deiconify()
        popup.lift()

    def _hide_sub_suggestions(self) -> None:
        if self._sub_suggest_popup is not None:
            self._sub_suggest_popup.withdraw()

    def _sub_suggestions_visible(self) -> bool:
        return self._sub_suggest_popup is not None and self._sub_suggest_popup.state() == 'normal'

    def _on_sub_suggest_move(self, event, step):
        if not self._sub_suggestions_visible():
            return None
        lb = self._sub_suggest_list
        cur = lb.curselection()
        idx = max(0, min(lb.size() - 1, (cur[0] if cur else -1) + step))
        lb.selection_clear(0, 'end')
        lb.selection_set(idx)
        lb.see(idx)
        return "break"

    def _on_sub_suggest_click(self, event) -> None:
        lb = self._sub_suggest_list
        self._choose_sub_suggestion(lb.get(lb.nearest(event.y)))

    def _choose_sub_suggestion(self, value) -> None:
        self._sub_filter_var.set(value)
        self._hide_sub_suggestions()
        self._on_sub_filter_changed(None)
        self._sub_filter_combo.icursor('end')

    def _on_sub_filter_commit(self, event=None):
        """Apply typed/pasted text: exact match, else first entry containing it"""
        if self._sub_suggestions_visible():
            cur = self._sub_suggest_list.curselection()
            if cur:
                self._choose_sub_suggestion(self._sub_suggest_list.get(cur[0]))
                return "break"
        text = self._sub_filter_var.get().strip().lower()
        choice = next((v for v in self._sub_filter_all if v.lower() == text), None)
        if choice is None:
            choice = next((v for v in self._sub_filter_all if text in v.lower()), None)
        if choice is None:
            self._on_sub_filter_reset()
            return "break"
        self._sub_filter_var.set(choice)
        self._on_sub_filter_changed(event)
        self._sub_filter_combo.icursor('end')
        return "break"

    def _on_sub_filter_reset(self, event=None) -> None:
        """Discard uncommitted text and restore the full list"""
        self._hide_sub_suggestions()
        if self._sub_filter_last and self._sub_filter_var.get() != self._sub_filter_last:
            self._sub_filter_var.set(self._sub_filter_last)
        self._set_sub_filter_values(self._sub_filter_all)
        self._sub_filter_combo.selection_clear()

    def _get_unique_systems_from_csv(self) -> list:
        """Get sorted list of unique systems from session CSV"""
        systems = set()
        try:
            import csv
            csv_path = self._get_csv_path()
            if os.path.exists(csv_path):
                with open(csv_path, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        system = row.get('system', '').strip()
                        if system and system != 'Unknown':
                            systems.add(system)
        except Exception:
            pass
        return sorted(systems)

    def _get_unique_ships_from_csv(self) -> list:
        """Get sorted list of unique ships from session text files"""
        ships = set()
        try:
            import csv
            csv_path = self._get_csv_path()
            if os.path.exists(csv_path):
                with open(csv_path, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        ship_name, _ = self._get_ship_name_from_session(
                            row.get('system', ''), row.get('body', ''), row.get('timestamp_utc', ''))
                        if ship_name and ship_name != 'Unknown Ship':
                            # Extract just the ship type (after " - ") for cleaner filtering
                            if ' - ' in ship_name:
                                ship_type = ship_name.split(' - ', 1)[1].strip()
                                ships.add(ship_type)
                            else:
                                ships.add(ship_name)
        except Exception:
            pass
        return sorted(ships)

    def _edit_comment_inline(self, item, event) -> None:
        """Edit comment inline for a report item"""
        try:
            # Get the current comment using dynamic column lookup
            values = list(self.reports_tree_tab.item(item, 'values'))
            try:
                cols = list(self.reports_tree_tab['columns'])
                comment_idx = cols.index('comment')
            except Exception:
                comment_idx = None

            current_comment = ''
            if comment_idx is not None and len(values) > comment_idx:
                current_comment = values[comment_idx]

            # Get the bounding box of the comment cell using dynamic index
            bbox = None
            if comment_idx is not None:
                bbox = self.reports_tree_tab.bbox(item, f'#{comment_idx+1}')
            if not bbox:
                return
            
            # Create an entry widget over the cell
            entry = tk.Entry(self.reports_tree_tab, font=scaled_font(9))
            entry.insert(0, current_comment)
            entry.select_range(0, tk.END)
            entry.place(x=bbox[0], y=bbox[1], width=bbox[2], height=bbox[3])
            entry.focus()
            
            def save_comment(event=None):
                new_comment = entry.get()
                entry.destroy()
                
                # Update the treeview at comment column
                if comment_idx is not None and len(values) > comment_idx:
                    values[comment_idx] = new_comment
                    self.reports_tree_tab.item(item, values=values)
                
                # Determine raw timestamp for CSV/text updates
                raw_timestamp = None
                try:
                    if hasattr(self, 'reports_tab_session_lookup') and item in self.reports_tab_session_lookup:
                        raw_timestamp = self.reports_tab_session_lookup[item].get('timestamp_raw')
                except Exception:
                    raw_timestamp = None

                # Fallback to display timestamp if raw timestamp not found
                if not raw_timestamp:
                    raw_timestamp = values[0]

                # Update the CSV file and the corresponding text file
                csv_ok = self._update_comment_in_csv(raw_timestamp, new_comment)
                text_ok = self._update_comment_in_text_file(raw_timestamp, new_comment)

                # If either update failed, offer to revert UI change (consistent with body editor behavior)
                if not csv_ok or not text_ok:
                    from tkinter import messagebox
                    if not csv_ok and not text_ok:
                        error_msg = "Failed to update comment in both CSV and text files."
                    elif not csv_ok:
                        error_msg = "Failed to update comment in CSV file.\nText file was updated successfully."
                    else:
                        error_msg = "Failed to update comment in text file.\nCSV file was updated successfully."

                    result = centered_askyesno(
                        self.winfo_toplevel(),
                        "Update Failed",
                        f"{error_msg}\n\n"
                        f"The comment change is only visible in the UI but may not persist.\n"
                        f"This may cause data inconsistency.\n\n"
                        f"Would you like to revert the UI change?"
                    )
                    if result:
                        # Revert UI
                        if comment_idx is not None and len(values) > comment_idx:
                            values[comment_idx] = current_comment
                            self.reports_tree_tab.item(item, values=values)
                
            def cancel_edit(event=None):
                entry.destroy()
            
            # Bind events
            entry.bind('<Return>', save_comment)
            entry.bind('<Escape>', cancel_edit)
            entry.bind('<FocusOut>', save_comment)
            
        except Exception as e:
            self._set_status(f"Error editing comment: {e}")

    def _edit_comment_popup_reports(self, event) -> None:
        """Edit comment popup for reports tab"""
        # Get the clicked item
        item = self.reports_tree_tab.identify('item', event.x, event.y)
        if not item:
            return
        
        # Use the existing popup comment editor
        self._edit_comment(self.reports_tree_tab, item)

    def _get_ship_name_from_session(self, system: str, body: str, timestamp_raw: str) -> tuple:
        """
        Parse ship name from session TXT file.
        Returns: (ship_name, file_path) tuple
        """
        try:
            # Build the filename from session metadata
            # Format: Session_YYYY-MM-DD_HH-MM-SS_System_Body.txt
            # NOTE: Spaces in system/body names are replaced with underscores in filenames
            if not timestamp_raw:
                return ("", "")
            
            # Parse timestamp to get date/time parts for filename
            import datetime as dt
            try:
                session_time = session_date(timestamp_raw).astimezone()
                
                # Format timestamp for filename: YYYY-MM-DD_HH-MM-SS
                date_str = session_time.strftime("%Y-%m-%d")
                time_str = session_time.strftime("%H-%M-%S")
            except Exception:
                return ("", "")
            
            # Replace spaces with underscores in system and body names to match filename format
            system_filename = system.replace(" ", "_")
            body_filename = body.replace(" ", "_")
            
            # Build filename pattern
            filename_base = f"Session_{date_str}_{time_str}_{system_filename}_{body_filename}.txt"
            txt_path = os.path.join(self.reports_dir, filename_base)
            
            # If exact filename doesn't exist, search for files matching timestamp and system
            # This handles cases where body name in CSV differs from filename (e.g., carrier vs ring location)
            if not os.path.exists(txt_path):
                import glob
                
                # Search pattern: Session_YYYY-MM-DD_HH-MM-SS_System_*.txt
                search_pattern = f"Session_{date_str}_{time_str}_{system_filename}_*.txt"
                search_path = os.path.join(self.reports_dir, search_pattern)
                
                matching_files = glob.glob(search_path)
                if matching_files:
                    # Use the first match (should only be one file per timestamp+system)
                    txt_path = matching_files[0]
                else:
                    return ("", "")
            
            # Read the TXT file
            content = read_session_report(txt_path).strip()
            
            # Format: "Session: SYSTEM — BODY — DURATION — Total XXXt\nShip: SHIP_NAME | materials..."
            ship_match = content.find("\nShip: ")
            
            if ship_match != -1:
                ship_start = ship_match + 7  # Length of "\nShip: "
                ship_end = content.find(" |", ship_start)
                if ship_end == -1:
                    ship_end = content.find("\n", ship_start)
                if ship_end == -1:
                    ship_end = len(content)
                
                ship_name = content[ship_start:ship_end].strip()
                
                # Remove ship ID in parentheses (e.g., "(VIPD68)") from display
                # Example: "Mega Bumper (VIPD68) - Type-11 Prospector" → "Mega Bumper - Type-11 Prospector"
                import re
                ship_name_cleaned = re.sub(r'\s*\([A-Z0-9-]+\)\s*', ' ', ship_name).strip()
                
                return (ship_name_cleaned if ship_name_cleaned else "", txt_path)
            
            return ("", txt_path)
        except Exception:
            return ("", "")

    def _refresh_reports_tab(self) -> None:
        """Refresh the reports tab data"""
        try:
            if not hasattr(self, 'reports_tree_tab') or not self.reports_tree_tab:
                return
            
            
            # Clear all cached data to prevent stale data issues
            self._clear_reports_cache()
                
            # Clear existing data from tree
            for item in self.reports_tree_tab.get_children():
                self.reports_tree_tab.delete(item)
            
            # Load data from CSV
            csv_path = self._get_csv_path()
            sessions_data = []
            
            try:
                import csv
                with open(csv_path, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        # Format the timestamp for display (compact format with year)
                        try:
                            timestamp = session_date(row['timestamp_utc']).astimezone()
                            date_str = timestamp.strftime("%m/%d/%y %H:%M")  # Compact format with year
                        except:
                            date_str = row['timestamp_utc']
                        
                        # Format TPH (same pattern as other numeric columns)
                        try:
                            tph_val = float(row['overall_tph']) if row['overall_tph'] and row['overall_tph'].strip() != '0' else 0
                            tph_str = f"{tph_val:.1f}" if tph_val > 0 else "0.0"
                        except:
                            tph_str = "0.0"
                        
                        # Format tons (same pattern as other numeric columns) 
                        try:
                            tons_val = float(row['total_tons']) if row['total_tons'] and row['total_tons'].strip() != '0' else 0
                            tons_str = f"{tons_val:.1f}" if tons_val > 0 else "0.0"
                        except:
                            tons_str = "0.0"
                        # Compute total finds (hits) and Tons/Hit for this CSV row
                        try:
                            total_finds = int(str(row.get('total_finds', '')).strip() or 0)
                        except Exception:
                            total_finds = 0

                        try:
                            asteroids_count = int(str(row.get('asteroids_prospected', '')).strip() or 0)
                        except Exception:
                            asteroids_count = 0

                        try:
                            total_tons_val = float(row.get('total_tons', 0.0) or 0.0)
                        except Exception:
                            try:
                                total_tons_val = float(tons_str)
                            except Exception:
                                total_tons_val = 0.0

                        if total_finds > 0:
                            try:
                                tons_per_str = f"{total_tons_val / total_finds:.1f}"
                            except Exception:
                                tons_per_str = "—"
                        elif asteroids_count > 0:
                            try:
                                tons_per_str = f"{total_tons_val / asteroids_count:.1f}"
                            except Exception:
                                tons_per_str = "—"
                        else:
                            tons_per_str = "—"
                        
                        # Format Material Analysis fields (with fallback for old data)
                        asteroids = row.get('asteroids_prospected', '').strip() or '—'
                        materials = row.get('materials_tracked', '').strip() or '—'
                        hit_rate = row.get('hit_rate_percent', '').strip() or '—'
                        avg_quality = row.get('avg_quality_percent', '').strip() or '—'
                        
                        # Get new cargo tracking fields
                        materials_breakdown_raw = row.get('materials_breakdown', '').strip() or '—'
                        material_tph_breakdown = row.get('material_tph_breakdown', '').strip() or ''
                        prospectors_used = row.get('prospectors_used', '').strip() or '—'
                        
                        # Enhanced materials display with yield percentages and TPH
                        materials_breakdown = self._enhance_materials_with_yields_and_tph(materials_breakdown_raw, avg_quality, material_tph_breakdown)
                        
                        # Format asteroids and materials columns
                        try:
                            asteroids_val = int(asteroids) if asteroids and asteroids != '0' else 0
                            asteroids_str = str(asteroids_val) if asteroids_val > 0 else "—"
                        except:
                            asteroids_str = "—"
                        
                        try:
                            materials_val = int(materials) if materials and materials != '0' else 0
                            materials_str = str(materials_val) if materials_val > 0 else "—"
                        except:
                            materials_str = "—"
                        
                        # Format hit rate
                        try:
                            hit_rate_val = float(hit_rate) if hit_rate and hit_rate != '0' else 0
                            hit_rate_str = f"{hit_rate_val:.1f}" if hit_rate_val > 0 else "—"
                        except:
                            hit_rate_str = "—"
                        
                        # Format quality (yield %) - convert to average yield instead of individual percentages for display
                        # BUT keep the original detailed string for report generation
                        quality_str = "—"
                        quality_detailed = avg_quality  # Keep original for report generation
                        try:
                            # Check if it's already a formatted string with individual materials (contains letters and colons)
                            if any(c.isalpha() for c in avg_quality) and ':' in avg_quality:
                                # Parse individual material yields: "Pt: 59.0%, Pain: 29.1%" 
                                individual_yields = []
                                pairs = [pair.strip() for pair in avg_quality.split(',')]
                                for pair in pairs:
                                    if ':' in pair:
                                        parts = pair.split(':')
                                        if len(parts) >= 2:
                                            percentage_str = parts[1].strip().replace('%', '')
                                            try:
                                                individual_yields.append(float(percentage_str))
                                            except ValueError:
                                                continue
                                
                                # Calculate simple average (same as HTML report logic) for display
                                if individual_yields:
                                    avg_yield = sum(individual_yields) / len(individual_yields)
                                    quality_str = f"{avg_yield:.1f}%"
                                else:
                                    quality_str = "—"
                            else:
                                # Old numerical format - keep as is
                                quality_val = float(avg_quality) if avg_quality and avg_quality != '0' else 0
                                quality_str = f"{quality_val:.1f}%" if quality_val > 0 else "—"
                                quality_detailed = quality_str  # No detailed data available
                        except:
                            quality_str = "—"
                            quality_detailed = ""
                        
                        # Get comment data from CSV
                        comment_from_csv = row.get('comment', '').strip()
                        
                        # Get engineering materials from CSV
                        engineering_materials = row.get('engineering_materials', '').strip()
                        
                        try:
                            total_finds_val = int(str(row.get('total_finds', '')).strip() or 0)
                        except Exception:
                            total_finds_val = 0

                        sessions_data.append({
                            'date': date_str,
                            'system': row['system'],
                            'body': row['body'],
                            'duration': row['elapsed'],
                            'tons': tons_str,
                            'tph': tph_str,
                            'tons_per': tons_per_str,
                            'asteroids': asteroids_str,
                            'materials': materials_str,
                            'hit_rate': hit_rate_str,
                            'quality': quality_str,
                            'quality_detailed': quality_detailed,  # Keep detailed breakdown for reports
                            'avg_quality_percent': quality_detailed,  # Also store as avg_quality_percent for compatibility
                            'cargo': materials_breakdown,
                            'cargo_raw': materials_breakdown_raw,  # Store original for tooltip
                            'material_tph_breakdown': material_tph_breakdown,
                            'prospects': prospectors_used,
                            'engineering_materials': engineering_materials,  # Add engineering materials field
                            'comment': comment_from_csv,
                            'total_finds': total_finds_val,
                            'total_hits': total_finds_val,
                            'timestamp_raw': row['timestamp_utc']
                        })
                            
            except Exception as e:
                log.error(f"Loading CSV failed: {e}")
                # Fallback to old file listing method
                try:
                    for fn in os.listdir(self.reports_dir):
                        if fn.lower().endswith(".txt") and fn.startswith("Session"):
                            mtime = os.path.getmtime(os.path.join(self.reports_dir, fn))
                            date_str = dt.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
                            sessions_data.append({
                                'date': date_str,
                                'system': 'Unknown',
                                'body': 'Unknown',
                                'duration': 'Unknown',
                                'tons': '0.0',
                                'tph': '0.0',
                                'asteroids': '—',
                                'materials': '—',
                                'hit_rate': '—',
                                'quality': '—',
                                'cargo': '—',
                                'prospects': '—',
                                'timestamp_raw': date_str
                            })
                except:
                    pass

            # Sort by timestamp (newest first) by default
            sessions_data.sort(key=lambda x: session_date(x['timestamp_raw']) or
                               dt.datetime.min.replace(tzinfo=dt.timezone.utc), reverse=True)
            
            # Pre-resolve ship names for By Ship filtering
            for session in sessions_data:
                if '_ship_display' not in session:
                    ship_name, file_path = self._get_ship_name_from_session(
                        session.get('system', ''), session.get('body', ''), session.get('timestamp_raw', ''))
                    session['_ship_display'] = ship_name or ''
                    session['_ship_file_path'] = file_path or ''
            
            # Apply 3 independent filters (Time, Performance, Source) — they stack
            from datetime import datetime, timedelta
            
            # --- TIME filter ---
            time_display = self._time_filter_var.get() if hasattr(self, '_time_filter_var') else ''
            time_key = getattr(self, '_time_display_to_key', {}).get(time_display, 'all_time')
            
            if time_key != 'all_time':
                time_cutoffs = {
                    'last_1_day': 1, 'last_2_days': 2, 'last_3_days': 3,
                    'last_7_days': 7, 'last_30_days': 30, 'last_90_days': 90, 'last_180_days': 180
                }
                days = time_cutoffs.get(time_key)
                if days or time_key == 'this_year':
                    now = dt.datetime.now()
                    cutoff = session_date((dt.datetime(now.year, 1, 1) if time_key == 'this_year'
                                           else now - timedelta(days=days)).isoformat())
                    filtered = []
                    for session in sessions_data:
                        try:
                            session_time = session_date(session['timestamp_raw'])
                            if session_time >= cutoff:
                                filtered.append(session)
                        except:
                            filtered.append(session)
                    sessions_data = filtered
            
            # --- PERFORMANCE filter ---
            perf_display = self._perf_filter_var.get() if hasattr(self, '_perf_filter_var') else ''
            perf_key = getattr(self, '_perf_display_to_key', {}).get(perf_display, 'all')
            
            if perf_key != 'all':
                filtered = []
                for session in sessions_data:
                    try:
                        if perf_key == 'high_yield':
                            tph_val = float(session['tph']) if session['tph'] not in ('—', '0.0') else 0
                            if tph_val >= 1000:
                                filtered.append(session)
                        elif perf_key == 'medium_yield':
                            tph_val = float(session['tph']) if session['tph'] not in ('—', '0.0') else 0
                            if 500 <= tph_val < 1000:
                                filtered.append(session)
                        elif perf_key == 'low_yield':
                            tph_val = float(session['tph']) if session['tph'] not in ('—', '0.0') else 0
                            if 100 <= tph_val < 500:
                                filtered.append(session)
                        elif perf_key == 'high_hit_rate':
                            hit_val = float(session['hit_rate']) if session['hit_rate'] != '—' else 0
                            if hit_val > 40:
                                filtered.append(session)
                        elif perf_key == 'medium_hit_rate':
                            hit_val = float(session['hit_rate']) if session['hit_rate'] != '—' else 0
                            if 20 <= hit_val <= 40:
                                filtered.append(session)
                        elif perf_key == 'low_hit_rate':
                            hit_val = float(session['hit_rate']) if session['hit_rate'] != '—' else 0
                            if 0 < hit_val < 20:
                                filtered.append(session)
                        elif perf_key == 'core_mining':
                            core_mats = ['alexandrite', 'benitoite', 'grandidierite', 'monazite', 'musgravite',
                                        'rhodplumsite', 'serendibite', 'taaffeite', 'void opals',
                                        'low temperature diamonds', 'low temp. diamonds', 'low temp diamonds']
                            cargo_data = session.get('cargo_raw', session.get('cargo', '')).lower()
                            if any(m in cargo_data for m in core_mats):
                                filtered.append(session)
                    except:
                        continue
                sessions_data = filtered
            
            # --- SOURCE filter ---
            source_display = self._source_filter_var.get() if hasattr(self, '_source_filter_var') else ''
            source_key = getattr(self, '_source_display_to_key', {}).get(source_display, 'all')
            
            if source_key != 'all':
                filtered = []
                for session in sessions_data:
                    try:
                        cargo_data = session.get('cargo_raw', session.get('cargo', '')).lower()
                        
                        if source_key == 'by_commodity':
                            selected_display = self._sub_filter_var.get() if hasattr(self, '_sub_filter_var') else ''
                            # Convert localized name back to English for cargo matching
                            selected = getattr(self, '_commodity_display_to_english', {}).get(selected_display, selected_display)
                            if selected:
                                cargo_raw = session.get('cargo_raw', '')
                                _core_minerals = {'alexandrite', 'benitoite', 'grandidierite', 'monazite',
                                                  'musgravite', 'rhodplumsite', 'serendibite', 'taaffeite',
                                                  'void opals', 'low temperature diamonds'}
                                _is_core = selected.lower() in _core_minerals
                                if _is_core:
                                    # Core minerals are rarely the primary by tonnage — use presence check
                                    # Also handle "LTD" abbreviation for Low Temperature Diamonds
                                    _sel_lower = selected.lower()
                                    _cargo_lower = cargo_raw.lower()
                                    _match = _sel_lower in _cargo_lower
                                    if not _match and _sel_lower == 'low temperature diamonds':
                                        _match = 'ltd' in _cargo_lower or 'low temp' in _cargo_lower
                                    if _match:
                                        filtered.append(session)
                                else:
                                    # For regular minerals, match only sessions where it is the PRIMARY (highest tonnage) material
                                    primary_material = ''
                                    primary_tons = -1.0
                                    if cargo_raw and cargo_raw != '—':
                                        import re as _re
                                        for part in cargo_raw.split(';'):
                                            part = part.strip()
                                            m = _re.match(r'^([A-Za-z.\s]+):\s*([\d.]+)t', part)
                                            if m:
                                                mat_name = m.group(1).strip()
                                                mat_tons = float(m.group(2))
                                                if mat_tons > primary_tons:
                                                    primary_tons = mat_tons
                                                    primary_material = mat_name
                                    if primary_material.lower() == selected.lower():
                                        filtered.append(session)
                        elif source_key == 'with_engineering_mats':
                            eng_data = session.get('engineering_materials', '').strip()
                            if eng_data and eng_data != '—':
                                filtered.append(session)
                        elif source_key == 'by_system':
                            selected = self._sub_filter_var.get() if hasattr(self, '_sub_filter_var') else ''
                            if selected and session.get('system', '').strip().lower() == selected.lower():
                                filtered.append(session)
                        elif source_key == 'by_ship':
                            selected = self._sub_filter_var.get() if hasattr(self, '_sub_filter_var') else ''
                            if selected and selected.lower() in session.get('_ship_display', '').lower():
                                filtered.append(session)
                    except:
                        continue
                sessions_data = filtered
            
            from ring_finder import translate_ring_type
            ring_types = {}
            try:
                ring_types = self.main_app.cargo_monitor.user_db.bulk_get_ring_types(
                    list({(sess.get('system', ''), sess.get('body', '')) for sess in sessions_data}))
            except Exception:
                pass

            # --- SEARCH filter (date, system, ring, ring type, ship, type, minerals, eng. materials, comment) ---
            search_text = self._search_var.get().strip().lower() if hasattr(self, '_search_var') else ''
            if search_text:
                sessions_data = [
                    s for s in sessions_data
                    if search_text in ' '.join((
                        s.get('date', ''), s.get('system', ''), s.get('body', ''), s.get('_ship_display', ''),
                        s.get('cargo_raw', ''), s.get('engineering_materials', ''), s.get('comment', ''),
                        'Multi' if 'Multi' in self._extract_session_type_from_data(
                            {**s, 'file_path': s.get('_ship_file_path', '')}) else 'Single',
                        translate_ring_type(ring_types.get((s.get('system', ''), s.get('body', '')), '')),
                    )).lower()]

            # Totals cover every filtered row; only the newest N are shown in the tree
            self._reports_filtered_sessions = sessions_data
            total_filtered = len(sessions_data)
            if self._reports_limit is not None:
                sessions_data = sessions_data[:self._reports_limit]

            # Populate treeview and store session data for tooltips
            self.reports_tab_session_lookup = {}  # Store for tooltip access
            self.reports_tab_original_sessions = sessions_data.copy()  # Store backup for sorting
            for i, session in enumerate(sessions_data):
                # Apply alternating row tags
                tag = "evenrow" if i % 2 == 0 else "oddrow"
                # Check if this report has screenshots
                # Check if this report has detailed reports (keep screenshots functionality but don't show column)
                # Use tree values for consistent report_id matching
                
                # Format engineering materials for display: "Iron (45) G1, Nickel (23) G1"
                eng_materials_display = ""
                eng_materials_raw = session.get('engineering_materials', '')
                if eng_materials_raw and eng_materials_raw.strip():
                    try:
                        # Parse "Iron:45,Nickel:23" format and show ALL materials (no limit)
                        mat_pairs = [p for p in eng_materials_raw.split(',') if ':' in p]
                        formatted_mats = []
                        for pair in mat_pairs:  # Show ALL materials
                            mat_name, qty = pair.split(':', 1)
                            # Get grade from cargo monitor
                            grade = 0
                            if self.main_app and hasattr(self.main_app, 'cargo_monitor'):
                                grade = self.main_app.cargo_monitor.MATERIAL_GRADES.get(mat_name.strip(), 0)
                            formatted_mats.append(f"{mat_name.strip()} ({qty}) G{grade}")
                        
                        # Show all materials without "+X more"
                        eng_materials_display = ", ".join(formatted_mats)
                    except Exception as e:
                        eng_materials_display = eng_materials_raw  # Fallback to raw string
                
                # Get ship name and file path (pre-resolved during filtering)
                ship_name = session.get('_ship_display', '')
                file_path = session.get('_ship_file_path', '')
                if not ship_name and not file_path:
                    ship_name, file_path = self._get_ship_name_from_session(
                        session['system'],
                        session['body'],
                        session['timestamp_raw']
                    )
                
                # Extract session type from TXT file (or use existing field if available)
                session['file_path'] = file_path  # Store for later use
                session_type = self._extract_session_type_from_data(session)
                # Shorten for display: "Multi-Session" → "Multi", "Single Session" → "Single"
                session_type_display = "Multi" if "Multi" in session_type else "Single"

                # Compute Tons/Asteroid for this session using TXT 'Total Material Finds' if available
                # Per request: Tons/Asteroid = Total Tons / Total Material Finds
                try:
                    # total_tons may be under multiple keys depending on parsing: try a few fallbacks
                    total_raw = session.get('total_tons') if session.get('total_tons') is not None else session.get('tons') if session.get('tons') is not None else session.get('total') if session.get('total') is not None else session.get('cargo_total') if session.get('cargo_total') is not None else '0'
                    total_tons_val = float(str(total_raw).replace('—', '0').replace(',', ''))
                except Exception:
                    total_tons_val = 0.0

                try:
                    total_finds_val = int(str(session.get('total_finds', '')).strip() or 0)
                except Exception:
                    total_finds_val = 0

                txt_content = read_session_report(file_path) if file_path else ''
                if not total_finds_val:
                    hit_match = re.search(r'Total Material (?:Hits|Finds):\s*(\d+)', txt_content)
                    total_finds_val = int(hit_match.group(1)) if hit_match else 0
                core_hits_val = sum(int(value) for value in re.findall(r'•\s*Core Hits:\s*(\d+)', txt_content))
                if not core_hits_val:
                    for block in re.finditer(r'^(.+?) \(Core\):\n((?:[ \t]+.+\n?)*)', txt_content, re.MULTILINE):
                        hit_match = re.search(r'•\s*Hits:\s*(\d+)', block.group(2))
                        if hit_match:
                            core_hits_val += int(hit_match.group(1))
                core_hits_display = str(core_hits_val) if core_hits_val > 0 else "—"

                if total_finds_val > 0 and total_tons_val > 0:
                    try:
                        tons_per_session_val = total_tons_val / total_finds_val
                        tons_per_session_display = f"{tons_per_session_val:.1f}"
                    except Exception:
                        tons_per_session_display = '—'
                else:
                    # If we couldn't get explicit total_finds, try to derive from hit_rate and asteroids_prospected
                    try:
                        if total_finds_val == 0:
                            # Possible hit rate fields in session: 'hit_rate', 'hit_rate_percent'
                            hr_raw = session.get('hit_rate') or session.get('hit_rate_percent') or ''
                            if isinstance(hr_raw, str):
                                hr_str = hr_raw.replace('%', '').strip()
                            else:
                                hr_str = str(hr_raw)

                            ap_raw = session.get('asteroids_prospected') or session.get('asteroids') or ''
                            try:
                                ap_int = int(str(ap_raw).strip() or 0)
                            except Exception:
                                ap_int = 0

                            try:
                                hr_val = float(hr_str) if hr_str not in ('', '—') else 0.0
                            except Exception:
                                hr_val = 0.0

                            if ap_int > 0 and hr_val > 0:
                                derived_hits = int(round(ap_int * (hr_val / 100.0)))
                                if derived_hits > 0:
                                    total_finds_val = derived_hits
                    except Exception:
                        pass

                    if total_finds_val > 0:
                        try:
                            tons_per_session_val = total_tons_val / total_finds_val
                            tons_per_session_display = f"{tons_per_session_val:.1f}"
                        except Exception:
                            tons_per_session_display = '—'
                    else:
                        tons_per_session_display = session.get('tons_per', '—')

                # Build values list dynamically from the tab tree's columns to avoid ordering mismatches
                # If filtering by commodity or core mining, reorder cargo display so selected mineral appears first
                cargo_display = session.get('cargo', '')
                if source_key == 'by_commodity' and cargo_display and cargo_display != '—':
                    try:
                        selected_display = self._sub_filter_var.get() if hasattr(self, '_sub_filter_var') else ''
                        selected_en = getattr(self, '_commodity_display_to_english', {}).get(selected_display, selected_display).lower()
                        sep = '\n' if '\n' in cargo_display else '; '
                        parts = [p for p in cargo_display.replace('\n', '; ').split('; ') if p.strip()]
                        primary = [p for p in parts if p.lower().startswith(selected_en[:4])]
                        others = [p for p in parts if not p.lower().startswith(selected_en[:4])]
                        if primary:
                            cargo_display = sep.join(primary + others)
                    except Exception:
                        pass
                elif perf_key == 'core_mining' and cargo_display and cargo_display != '—':
                    try:
                        core_mats = ['alexandrite', 'benitoite', 'grandidierite', 'monazite', 'musgravite',
                                     'rhodplumsite', 'serendibite', 'taaffeite', 'void opal', 'low temp', 'ltd']
                        sep = '\n' if '\n' in cargo_display else '; '
                        parts = [p for p in cargo_display.replace('\n', '; ').split('; ') if p.strip()]
                        primary = [p for p in parts if any(p.lower().startswith(m[:4]) for m in core_mats)]
                        others = [p for p in parts if not any(p.lower().startswith(m[:4]) for m in core_mats)]
                        if primary:
                            cargo_display = sep.join(primary + others)
                    except Exception:
                        pass
                cols = list(self.reports_tree_tab["columns"])
                vals = []
                for col in cols:
                    if col == 'date':
                        vals.append(session.get('date', ''))
                    elif col == 'duration':
                        vals.append(session.get('duration', ''))
                    elif col == 'session_type':
                        vals.append(session_type_display)
                    elif col == 'ship':
                        vals.append(ship_name)
                    elif col == 'system':
                        vals.append(session.get('system', ''))
                    elif col == 'body':
                        vals.append(session.get('body', ''))
                    elif col == 'ring_type':
                        vals.append(translate_ring_type(ring_types.get((session.get('system', ''), session.get('body', '')), '')))
                    elif col == 'tons':
                        vals.append(session.get('tons', ''))
                    elif col == 'tph':
                        vals.append(session.get('tph', ''))
                    elif col == 'tons_per':
                        # Use session-level Tons/Asteroid computed from TXT Total Material Finds when available
                        vals.append(tons_per_session_display)
                    elif col == 'asteroids':
                        vals.append(session.get('asteroids', ''))
                    elif col == 'materials':
                        vals.append(session.get('materials', ''))
                    elif col == 'total_hits':
                        # Prefer parsed/derived total_finds_val, fall back to session field
                        try:
                            hits_display = str(total_finds_val) if total_finds_val and int(total_finds_val) > 0 else (str(session.get('total_finds', '')) or '—')
                        except Exception:
                            hits_display = str(session.get('total_finds', '')) or '—'
                        vals.append(hits_display)
                    elif col == 'core_hits':
                        vals.append(core_hits_display)
                    elif col == 'hit_rate':
                        vals.append(session.get('hit_rate', ''))
                    elif col == 'quality':
                        vals.append(session.get('quality', ''))
                    elif col == 'cargo':
                        vals.append(cargo_display)
                    elif col in ('prospects', 'prospectors'):
                        vals.append(session.get('prospects', session.get('prospectors', '—')))
                    elif col == 'eng_materials':
                        vals.append(eng_materials_display)
                    elif col == 'comment':
                        vals.append('💬' if session.get('comment', '').strip() else '')
                    else:
                        vals.append(session.get(col, ''))

                item_id = self.reports_tree_tab.insert("", "end", values=tuple(vals), tags=(tag,))

                # Explicitly set important columns to avoid any column-ordering shifts
                try:
                    # Engineering materials should go in the eng_materials column
                    self.reports_tree_tab.set(item_id, 'eng_materials', eng_materials_display)

                    # Comment emoji should always be placed in the comment column
                    self.reports_tree_tab.set(item_id, 'comment', '💬' if session.get('comment', '').strip() else '')

                    # Ensure Tons/Asteroid displays the TXT-derived/session computed value (UI-only override)
                    try:
                        self.reports_tree_tab.set(item_id, 'tons_per', tons_per_session_display)
                    except Exception:
                        pass
                    # Ensure Total Hits column displays parsed/derived total_finds
                    try:
                        hits_display = str(total_finds_val) if total_finds_val and int(total_finds_val) > 0 else (str(session.get('total_finds', '')) or '')
                        if hits_display:
                            self.reports_tree_tab.set(item_id, 'total_hits', hits_display)
                    except Exception:
                        pass
                    # Ensure Core Hits column displays parsed/derived core_hits
                    try:
                        self.reports_tree_tab.set(item_id, 'core_hits', core_hits_display)
                    except Exception:
                        pass

                except Exception:
                    pass

                # Store the full session data for tooltip lookup (including ship name and file path)
                session['ship_name'] = ship_name  # Add ship name to session data for HTML report generation
                session['file_path'] = file_path  # Add file path for session type extraction
                self.reports_tab_session_lookup[item_id] = session
            
            # Apply initial word wrap state for reports tab
            if self.reports_tab_word_wrap_enabled.get():
                max_lines = 1
                for item in self.reports_tree_tab.get_children():
                    item_data = self.reports_tab_session_lookup.get(item)
                    if item_data:
                        lines = item_data.get('cargo_raw', '').count(';') + 1
                        max_lines = max(max_lines, min(lines, 3))
                new_height = max_lines * scaled_px(20) + scaled_px(10)
                style = ttk.Style()
                style.configure("ReportsTab.Treeview", rowheight=new_height)
                self.reports_tree_tab.configure(style="ReportsTab.Treeview")

            # Defensive pass: ensure comment and engineering materials are pinned to correct columns
            try:
                self._ensure_comment_and_eng_cells(self.reports_tree_tab, self.reports_tab_session_lookup)
            except Exception:
                pass

            self._update_reports_summary()
            self._update_reports_paging(len(sessions_data), total_filtered)

        except Exception as e:
            log.error(f"Failed to refresh reports tab: {e}")

    def _update_reports_paging(self, shown: int, total: int) -> None:
        """Show 'Showing N of M' + Load more only while rows are hidden"""
        if shown < total:
            self._reports_showing_label.configure(text=t('reports.showing_of').format(shown=shown, total=total))
            self._reports_load_more_btn.pack(side="right")
            self._reports_showing_label.pack(side="right", padx=(10, 8))
        else:
            self._reports_showing_label.pack_forget()
            self._reports_load_more_btn.pack_forget()

    def _update_reports_summary(self) -> None:
        """Totals for all rows matching the current filters (not just the loaded page)"""
        count = 0
        total_tons = 0.0
        total_hours = 0.0
        best_tph = 0.0
        for session in getattr(self, '_reports_filtered_sessions', []):
            count += 1
            try:
                total_tons += float(str(session.get('tons', '')).replace(',', ''))
            except ValueError:
                pass
            try:
                h, m, s = (int(p) for p in str(session.get('duration', '')).split(':'))
                total_hours += (h * 3600 + m * 60 + s) / 3600
            except ValueError:
                pass
            try:
                best_tph = max(best_tph, float(str(session.get('tph', '')).replace(',', '')))
            except ValueError:
                pass
        if not count:
            self._reports_summary_label.configure(text='')
            return
        avg_tph = total_tons / total_hours if total_hours > 0 else 0.0
        self._reports_summary_label.configure(text=t('reports.summary_line').format(
            count=count, tons=f"{total_tons:,.0f}", avg=f"{avg_tph:.0f}", best=f"{best_tph:.0f}"))

    def _edit_cell_tab(self, event):
        """Edit Body or Comment column in reports tab"""
        item = self.reports_tree_tab.selection()[0] if self.reports_tree_tab.selection() else None
        if not item:
            return
            
        column = displayed_column(self.reports_tree_tab, self.reports_tree_tab.identify_column(event.x))
        if column == 'body':
            self._edit_body(self.reports_tree_tab, item)
        elif column == 'comment':
            self._edit_comment(self.reports_tree_tab, item)

    def _edit_comment_tab(self, event):
        """Edit comment in reports tab"""
        item = self.reports_tree_tab.selection()[0] if self.reports_tree_tab.selection() else None
        if not item:
            return
            
        # Get clicked column
        column = self.reports_tree_tab.identify_column(event.x)
        if displayed_column(self.reports_tree_tab, column) != 'comment':
            return
            
        self._edit_comment(self.reports_tree_tab, item)
    
    def _edit_comment(self, tree, item):
        """Edit comment for selected session"""
        
        # Get actual comment from session data, not from tree display (which shows emoji)
        current_comment = ""
        
        # Get the actual comment from session lookup data
        if tree == self.reports_tree_tab and hasattr(self, 'reports_tab_session_lookup'):
            session_data = self.reports_tab_session_lookup.get(item)
            if session_data:
                current_comment = session_data.get('comment', '')
        
        # Fallback: if no session data found, try to find comment by timestamp
        if not current_comment:
            values = tree.item(item, 'values')
            timestamp = values[0] if len(values) > 0 else ""
            current_comment = self._get_comment_by_timestamp(timestamp)
        
        # Show custom edit dialog with app logo
        new_comment = self._show_custom_comment_dialog(
            t('dialogs.session_comment_title'),
            t('dialogs.edit_session_comment'),
            current_comment,
            use_textbox=True
        )
        
        if new_comment is not None:  # User didn't cancel
            # Update tree display: set the comment cell by column name (robust to column order)
            comment_display = '💬' if new_comment.strip() else ''  # Show emoji if comment exists
            try:
                # Prefer named column set to avoid positional mismatches
                tree.set(item, 'comment', comment_display)
            except Exception:
                # Fallback: if set by name fails (older tree), update entire values list safely
                values = tree.item(item, 'values')
                new_values = list(values)
                # Try to find comment index dynamically from tree columns if possible
                try:
                    cols = list(tree['columns'])
                    if 'comment' in cols:
                        idx = cols.index('comment')
                    else:
                        idx = 15
                except Exception:
                    idx = 15
                # Ensure list long enough
                while len(new_values) <= idx:
                    new_values.append('')
                new_values[idx] = comment_display
                tree.item(item, values=new_values)
            
            # Get the raw timestamp for CSV update from session lookup
            raw_timestamp = None
            if tree == self.reports_tree_tab and hasattr(self, 'reports_tab_session_lookup'):
                session_data = self.reports_tab_session_lookup.get(item)
                if session_data:
                    raw_timestamp = session_data.get('timestamp_raw')
            
            # Fallback to display timestamp if raw timestamp not found
            if not raw_timestamp:
                raw_timestamp = values[0]
            
            # Update both CSV file and text file for data consistency
            csv_updated = self._update_comment_in_csv(raw_timestamp, new_comment)
            text_updated = self._update_comment_in_text_file(raw_timestamp, new_comment)
            
            # Update the session lookup cache with the new comment
            if csv_updated and text_updated:
                if tree == self.reports_tree_tab and hasattr(self, 'reports_tab_session_lookup'):
                    session_data = self.reports_tab_session_lookup.get(item)
                    if session_data:
                        session_data['comment'] = new_comment
            
            # Check if updates were successful
            if not csv_updated or not text_updated:
                from app_utils import centered_askyesno
                # Determine error message based on what failed
                if not csv_updated and not text_updated:
                    error_msg = "Failed to update comment in both CSV and text files."
                elif not csv_updated:
                    error_msg = "Failed to update comment in CSV file.\nText file was updated successfully."
                else:
                    error_msg = "Failed to update comment in text file.\nCSV file was updated successfully."
                
                result = centered_askyesno(
                    self.winfo_toplevel(),
                    "Update Failed",
                    f"{error_msg}\n\n"
                    f"The comment change is only visible in the UI but may not persist.\n"
                    f"This may cause data inconsistency.\n\n"
                    f"Would you like to revert the UI change?"
                )
                if result:  # User chose to revert
                    # Revert the UI change to show original comment emoji state
                    original_comment_display = '💬' if current_comment.strip() else ''
                    try:
                        tree.set(item, 'comment', original_comment_display)
                    except Exception:
                        # Fallback to positional revert if named set fails
                        try:
                            values = tree.item(item, 'values')
                            vals = list(values)
                            # find comment index
                            cols = list(tree['columns']) if 'columns' in tree.keys() else []
                            if 'comment' in cols:
                                idx = cols.index('comment')
                            else:
                                idx = 15
                            while len(vals) <= idx:
                                vals.append('')
                            vals[idx] = original_comment_display
                            tree.item(item, values=vals)
                        except Exception:
                            pass
    
    def _get_comment_by_timestamp(self, timestamp):
        """Get comment by timestamp from CSV file as fallback"""
        try:
            import csv
            csv_path = self._get_csv_path()
            if os.path.exists(csv_path):
                with open(csv_path, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        raw_timestamp = row['timestamp_utc']
                        
                        # Try direct match first
                        if raw_timestamp == timestamp:
                            return row.get('comment', '')
                        
                        # Try display format match
                        try:
                            if raw_timestamp.endswith('Z'):
                                csv_dt = dt.datetime.fromisoformat(raw_timestamp.replace('Z', '+00:00'))
                                csv_dt = csv_dt.replace(tzinfo=dt.timezone.utc).astimezone()
                            else:
                                csv_dt = dt.datetime.fromisoformat(raw_timestamp)
                            
                            display_time = csv_dt.strftime("%Y-%m-%d %H:%M")
                            if display_time == timestamp:
                                return row.get('comment', '')
                        except:
                            continue
        except Exception as e:
            log.warning(f"Error getting comment by timestamp: {e}")
        return ""
    
    def _edit_body(self, tree, item):
        """Edit body name for selected session"""
        
        # Get current body name
        values = tree.item(item, 'values')
        current_body = values[3] if len(values) > 3 else ""
        
        # Show custom edit dialog with app logo
        new_body = self._show_custom_comment_dialog(
            "Edit Body Name", 
            "Edit body/ring name:",
            current_body
        )
        
        if new_body is not None:  # User didn't cancel
            # Update tree display
            new_values = list(values)
            new_values[3] = new_body
            tree.item(item, values=new_values)
            
            # Get the raw timestamp for CSV update from session lookup
            raw_timestamp = None
            if tree == self.reports_tree_tab and hasattr(self, 'reports_tab_session_lookup'):
                session_data = self.reports_tab_session_lookup.get(item)
                if session_data:
                    raw_timestamp = session_data.get('timestamp_raw')
            
            # Fallback to display timestamp if raw timestamp not found
            if not raw_timestamp:
                raw_timestamp = values[0]
            
            # Update both CSV file and text file for data consistency
            csv_updated = self._update_body_in_csv(raw_timestamp, new_body)
            text_updated = self._update_body_in_text_file(raw_timestamp, new_body)
            
            # Check if updates were successful
            if not csv_updated or not text_updated:
                from tkinter import messagebox
                
                # Determine error message based on what failed
                if not csv_updated and not text_updated:
                    error_msg = "Failed to update body name in both CSV and text files."
                elif not csv_updated:
                    error_msg = "Failed to update body name in CSV file.\nText file was updated successfully."
                else:
                    error_msg = "Failed to update body name in text file.\nCSV file was updated successfully."
                
                result = centered_askyesno(
                    self.winfo_toplevel(),
                    "Update Failed",
                    f"{error_msg}\n\n"
                    f"The body name change is only visible in the UI but may not persist.\n"
                    f"This may cause data inconsistency.\n\n"
                    f"Would you like to revert the UI change?"
                )
                if result:  # User chose to revert
                    # Revert the UI change
                    new_values[3] = current_body
                    tree.item(item, values=new_values)
    
    def _update_comment_in_csv(self, timestamp, new_comment):
        """Update comment in CSV file. Returns True if successful, False otherwise."""
        import csv
        csv_path = self._get_csv_path()
        
        if not os.path.exists(csv_path):
            return False
            
        # Read all sessions
        sessions = []
        updated = False
        with open(csv_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                # Find matching session by comparing timestamps
                raw_timestamp = row['timestamp_utc']
                
                # Try direct match first (for raw ISO format timestamps)
                if raw_timestamp == timestamp:
                    row['comment'] = new_comment
                    updated = True
                    sessions.append(row)
                    continue
                
                # If direct match fails, try parsing display format comparison
                try:
                    # Parse the CSV timestamp
                    if raw_timestamp.endswith('Z'):
                        csv_dt = dt.datetime.fromisoformat(raw_timestamp.replace('Z', '+00:00'))
                        csv_dt = csv_dt.replace(tzinfo=dt.timezone.utc).astimezone()
                    else:
                        csv_dt = dt.datetime.fromisoformat(raw_timestamp)
                    
                    # Convert CSV timestamp to display format (YYYY-MM-DD HH:MM)
                    display_time = csv_dt.strftime("%Y-%m-%d %H:%M")
                    
                    # Compare with the display timestamp (e.g., "2025-10-10 18:20")
                    if display_time == timestamp:
                        row['comment'] = new_comment
                        updated = True
                except Exception as e:
                    pass  # Continue with next row if timestamp parsing fails
                    
                sessions.append(row)
        
        # Write back only if we found and updated a session
        if updated:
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
            log.debug(f"Successfully updated comment in CSV for timestamp: {timestamp}")
            return True
        else:
            log.warning(f"Failed to find matching session in CSV for timestamp: {timestamp}")
            return False
    
    

    def _update_comment_in_text_file(self, timestamp, new_comment):
        """Update comment in the corresponding session text file. Returns True if successful, False otherwise."""
        import re
        import csv
        
        # Strategy 1: If timestamp is ISO format, convert directly to filename
        if 'T' in timestamp:
            try:
                dt_obj = dt.datetime.fromisoformat(timestamp.replace('Z', ''))
                filename_prefix = dt_obj.strftime("Session_%Y-%m-%d_%H-%M-%S")
            except Exception as e:
                filename_prefix = None
        else:
            filename_prefix = None
        
        # Strategy 2: If display format or ISO parsing failed, search through CSV to find matching raw timestamp
        if not filename_prefix:
            csv_path = self._get_csv_path()
            if os.path.exists(csv_path):
                try:
                    with open(csv_path, 'r', encoding='utf-8') as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            # Convert raw timestamp to display format for comparison
                            raw_timestamp = row['timestamp_utc']
                            try:
                                if raw_timestamp.endswith('Z'):
                                    csv_dt = dt.datetime.fromisoformat(raw_timestamp.replace('Z', '+00:00'))
                                    csv_dt = csv_dt.replace(tzinfo=dt.timezone.utc).astimezone()
                                else:
                                    csv_dt = dt.datetime.fromisoformat(raw_timestamp)
                                
                                display_time = csv_dt.strftime("%Y-%m-%d %H:%M")
                                if display_time == timestamp:
                                    # Found matching CSV entry, use its raw timestamp
                                    dt_obj = dt.datetime.fromisoformat(raw_timestamp.replace('Z', ''))
                                    filename_prefix = dt_obj.strftime("Session_%Y-%m-%d_%H-%M-%S")
                                    break
                            except Exception as e:
                                continue
                except Exception as e:
                    pass
        
        if not filename_prefix:
            return False
        
        # Find matching text file
        reports_dir = self.reports_dir
        matching_file = None
        
        for filename in os.listdir(reports_dir):
            if filename.startswith(filename_prefix) and filename.endswith('.txt'):
                matching_file = os.path.join(reports_dir, filename)
                break
        
        if not matching_file:
            return False
        
        try:
            # Read the text file
            with open(matching_file, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Update or add the SESSION COMMENT section
            if '=== SESSION COMMENT ===' in content:
                # Replace existing comment
                pattern = r'=== SESSION COMMENT ===\s*\n.*?(?=\n===|\n\n|\Z)'
                replacement = f'=== SESSION COMMENT ===\n{new_comment}'
                updated_content = re.sub(pattern, replacement, content, flags=re.DOTALL)
            else:
                # Add new comment section at the end
                if content.endswith('\n'):
                    updated_content = content + f'=== SESSION COMMENT ===\n{new_comment}\n'
                else:
                    updated_content = content + f'\n\n=== SESSION COMMENT ===\n{new_comment}\n'
            
            # Write back the updated content
            with open(matching_file, 'w', encoding='utf-8') as f:
                f.write(updated_content)
            
            return True
            
        except Exception as e:
            return False

    def _update_body_in_csv(self, timestamp, new_body):
        """Update body name in CSV file. Returns True if successful, False otherwise."""
        import csv
        csv_path = self._get_csv_path()
        
        if not os.path.exists(csv_path):
            return False
            
        # Read all sessions
        sessions = []
        updated = False
        with open(csv_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                # Find matching session by comparing timestamps
                raw_timestamp = row['timestamp_utc']
                
                # Try direct match first (for raw ISO format timestamps)
                if raw_timestamp == timestamp:
                    row['body'] = new_body
                    updated = True
                else:
                    # Try comparing display format timestamps
                    try:
                        if raw_timestamp.endswith('Z'):
                            csv_dt = dt.datetime.fromisoformat(raw_timestamp.replace('Z', '+00:00'))
                            csv_dt = csv_dt.replace(tzinfo=dt.timezone.utc).astimezone()
                        else:
                            csv_dt = dt.datetime.fromisoformat(raw_timestamp)
                        
                        display_time = csv_dt.strftime("%Y-%m-%d %H:%M")
                        if display_time == timestamp:
                            row['body'] = new_body
                            updated = True
                    except Exception:
                        continue
                        
                sessions.append(row)
        
        if not updated:
            return False
            
                # Write back updated sessions
        try:
            with open(csv_path, 'w', newline='', encoding='utf-8') as f:
                if sessions:
                    keys = list(sessions[0].keys())
                    writer = csv.DictWriter(f, fieldnames=keys)
                    writer.writeheader()
                    writer.writerows(sessions)
            return True
        except Exception:
            return False

    def _update_body_in_text_file(self, timestamp, new_body):
        """Update body name in the corresponding session text file. Returns True if successful, False otherwise."""
        import re
        import csv
        
        # Strategy 1: If timestamp is ISO format, convert directly to filename
        if 'T' in timestamp:
            try:
                dt_obj = dt.datetime.fromisoformat(timestamp.replace('Z', ''))
                filename_prefix = dt_obj.strftime("Session_%Y-%m-%d_%H-%M-%S")
            except Exception as e:
                filename_prefix = None
        else:
            filename_prefix = None
        
        # Strategy 2: If display format or ISO parsing failed, search through CSV to find matching raw timestamp
        if not filename_prefix:
            csv_path = self._get_csv_path()
            if os.path.exists(csv_path):
                try:
                    with open(csv_path, 'r', encoding='utf-8') as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            # Convert raw timestamp to display format for comparison
                            raw_timestamp = row['timestamp_utc']
                            try:
                                if raw_timestamp.endswith('Z'):
                                    csv_dt = dt.datetime.fromisoformat(raw_timestamp.replace('Z', '+00:00'))
                                    csv_dt = csv_dt.replace(tzinfo=dt.timezone.utc).astimezone()
                                else:
                                    csv_dt = dt.datetime.fromisoformat(raw_timestamp)
                                
                                display_time = csv_dt.strftime("%Y-%m-%d %H:%M")
                                if display_time == timestamp:
                                    # Found matching CSV entry, use its raw timestamp
                                    dt_obj = dt.datetime.fromisoformat(raw_timestamp.replace('Z', ''))
                                    filename_prefix = dt_obj.strftime("Session_%Y-%m-%d_%H-%M-%S")
                                    break
                            except Exception as e:
                                continue
                except Exception as e:
                    pass
        
        if not filename_prefix:
            return False
        
        # Find matching text file
        reports_dir = self.reports_dir
        matching_file = None
        
        for filename in os.listdir(reports_dir):
            if filename.startswith(filename_prefix) and filename.endswith('.txt'):
                matching_file = os.path.join(reports_dir, filename)
                break
        
        if not matching_file:
            return False
        
        try:
            # Read the text file
            with open(matching_file, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Update the first line which contains the session header
            # Format: "Session: System — Body — Duration — Total XXt"
            lines = content.split('\n')
            if lines and lines[0].startswith("Session:"):
                # Parse the current header
                parts = lines[0].split("—")
                if len(parts) >= 2:
                    # Update the body part (index 1)
                    parts[1] = f" {new_body} "
                    lines[0] = "—".join(parts)
                    
                    # Write back the updated content
                    updated_content = '\n'.join(lines)
                    with open(matching_file, 'w', encoding='utf-8') as f:
                        f.write(updated_content)
                    
                    return True
            
            return False
            
        except Exception as e:
            return False
