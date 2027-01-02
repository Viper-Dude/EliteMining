"""Mining Session > Reports tab (moved from prospector_panel.py)."""

import csv
import datetime as dt
import json
import logging
import os
import re
import sys
import tkinter as tk
from tkinter import filedialog, ttk

import asteroid_log
from app_utils import get_reports_dir
from column_visibility_helper import displayed_column
from core.constants import MINING_COMMODITY_ORDER
from config import _atomic_write_text, _load_cfg, _save_cfg, scaled_font, scaled_px
from mining_statistics import read_session_report, session_date
from report_details_view import (
    CSV_FIELDS, _remove_section, _replace_section, delete_session_reports, read_csv_rows, remove_report_backup,
    write_csv_rows,
)
from ui.content_width import OPTIONAL_ATTR
from ui.dialogs import centered_info_dialog
from ui.striped_treeview import StripedTreeview
from ui.tooltip import build_tooltip_label
from ui.theme import get_theme_colors, modern_color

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

# Only cracked cores yield these; laser-mined minerals such as Low Temperature Diamonds are left out
CORE_ONLY_MINERALS = ('Alexandrite', 'Benitoite', 'Grandidierite', 'Monazite', 'Musgravite',
                      'Rhodplumsite', 'Serendibite', 'Void Opals')


class ReportsTabMixin:
    def open_report_file_by_timestamp(self, system: str, body: str, timestamp_raw: str) -> bool:
        """Open the Session_*.txt report matching the given timestamp.

        Shared by the Reports tab's open_selected() and Ring Finder's
        "Open Mining Report" context menu item so both use identical
        file-lookup/open behavior.
        """
        self._set_status(t('reports.status_looking', system=system, body=body))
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
                        self._set_status(t('reports.status_opening', filename=filename))
                        self._open_path(fpath)
                        return True

            self._set_status(t('reports.status_not_found', system=system, body=body))
            self._open_path(self.reports_dir)
            return False
        except Exception as e:
            self._set_status(t('reports.status_open_error', error=e))
            self._open_path(self.reports_dir)
            return False

    def open_report_details_by_timestamp(self, system: str, body: str, timestamp_raw: str) -> None:
        """Show one report in Mining > Reports > Report Details (used by Hotspots and Statistics).

        Report Details steps through the tree rows, so a report hidden by the
        saved filters gets the filters reset to All instead of a detached view.
        """
        if not self._rd_confirm_discard():
            return

        def find_item():
            return next((item for item, session in getattr(self, 'reports_tab_session_lookup', {}).items()
                         if session.get('timestamp_raw') == timestamp_raw), None)

        def load_all_if_filtered():
            if any(s.get('timestamp_raw') == timestamp_raw for s in getattr(self, '_reports_filtered_sessions', ())):
                self._reports_limit = None
                self._refresh_reports_tab()
            return find_item()

        try:
            self.main_app.switch_to_tab('mining_session')
            self.nb.select(self._reports_tab_frame)
            item = find_item()
            if item is None:
                self._refresh_reports_tab()
                item = find_item() or load_all_if_filtered()
            reset = False
            if item is None:
                self._reset_report_filters(clear_search=True)
                reset = True
                item = find_item() or load_all_if_filtered()
            if item is None:
                self.open_report_file_by_timestamp(system, body, timestamp_raw)
                return
            self._show_report_details(item)
            if reset:
                self._rd_show_notice(t('reports.filters_reset_for_report'))
        except Exception:
            log.exception("Opening report details failed")
            self.open_report_file_by_timestamp(system, body, timestamp_raw)

    def _reset_report_filters(self, clear_search: bool = False) -> None:
        for var, options in ((self._time_filter_var, self._time_filter_options),
                             (self._perf_filter_var, self._perf_filter_options),
                             (self._source_filter_var, self._source_filter_options)):
            var.set(options[0][1])
        if clear_search:
            self._search_var.set('')
        self._on_filter_changed()

    def _update_reports_empty_message(self, message: str, show_all: bool) -> None:
        """Explain an empty table inside it; Show all resets the filters and keeps the search."""
        frame = getattr(self, '_reports_empty_frame', None)
        if not message:
            if frame is not None:
                frame.place_forget()
            return
        from config import load_theme
        colors = get_theme_colors(load_theme())
        bg = ttk.Style().lookup('ReportsTab.Treeview', 'fieldbackground') or colors['bg']
        muted = colors.get('fg_muted', '#888888')
        if frame is None:
            frame = self._reports_empty_frame = tk.Frame(self.reports_tree_tab)
            self._reports_empty_label = tk.Label(frame, font=scaled_font(10), justify='center')
            self._reports_empty_label.pack()
            self._reports_show_all = tk.Label(frame, text=t('reports.show_all'), cursor='hand2',
                                              font=scaled_font(10, 'underline'))
            self._reports_show_all.bind('<Button-1>', lambda e: self._reset_report_filters())
        frame.configure(bg=bg)
        self._reports_empty_label.configure(text=message, bg=bg, wraplength=scaled_px(500),
                                            fg='#888888' if muted == 'gray' else muted)
        self._reports_show_all.configure(bg=bg, fg=colors.get('value', '#ffcc00'))
        if show_all:
            self._reports_show_all.pack(pady=(scaled_px(6), 0))
        else:
            self._reports_show_all.pack_forget()
        frame.place(relx=0.5, rely=0.3, anchor='center')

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
        self._mining_commodities_english = list(MINING_COMMODITY_ORDER)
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
        # Rarely shown, and counting it would widen the whole window's minimum by its full width
        setattr(self._sub_filter_combo, OPTIONAL_ATTR, True)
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
        search_entry = ttk.Entry(filter_frame, textvariable=self._search_var, width=14)
        search_entry.pack(side="left")
        search_entry.bind("<KeyRelease>", self._on_search_changed)
        self.ToolTip(search_entry, t('reports.tooltip_search'))

        # Bring back the filters from last time; an unknown saved key means All
        saved_cfg = _load_cfg()
        for cfg_key, var, options in (('reports_time_filter_key', self._time_filter_var, self._time_filter_options),
                                      ('reports_perf_filter_key', self._perf_filter_var, self._perf_filter_options),
                                      ('reports_source_filter_key', self._source_filter_var, self._source_filter_options)):
            var.set(dict(options).get(saved_cfg.get(cfg_key), options[0][1]))
        self._sync_sub_filter()
        saved_sub = saved_cfg.get('reports_sub_filter_value')
        if isinstance(saved_sub, str) and saved_sub:
            if self._source_display_to_key.get(self._source_filter_var.get()) == 'by_commodity':
                saved_sub = dict(zip(self._mining_commodities_english, self._mining_commodities_display)).get(saved_sub, saved_sub)
            if saved_sub in self._sub_filter_all:
                self._sub_filter_var.set(saved_sub)
                self._sub_filter_last = saved_sub

        # Hint text on a new line below filters
        hint_frame = ttk.Frame(main_frame)
        hint_frame.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 2))
        from config import load_theme
        reports_info = ttk.Label(hint_frame, text="\u24d8", foreground=modern_color("#8A94A3"),
                                 cursor="hand2", font=scaled_font(10))
        reports_info.pack(side="left")
        self.ToolTip(reports_info, t('reports.right_click_options'))

        # What the Rank column ranks by
        from report_analysis import RANK_METRICS
        self._rank_by_options = [(key, t(f'reports.rank_by_{key}')) for key in RANK_METRICS]
        self._rank_by_display_to_key = {display: key for key, display in self._rank_by_options}
        saved_rank_key = _load_cfg().get('reports_rank_by', 'tph')
        if saved_rank_key not in RANK_METRICS:
            saved_rank_key = 'tph'
        ttk.Label(hint_frame, text=t('reports.rank_by_label')).pack(side="left", padx=(12, 3))
        self._rank_by_var = tk.StringVar(value=dict(self._rank_by_options)[saved_rank_key])
        rank_combo = ttk.Combobox(hint_frame, textvariable=self._rank_by_var, state="readonly",
                                  values=[display for _key, display in self._rank_by_options],
                                  width=max(len(display) for _key, display in self._rank_by_options) + 2)
        rank_combo.pack(side="left")
        rank_combo.bind("<<ComboboxSelected>>", self._on_rank_by_changed)
        self.ToolTip(rank_combo, t('reports.tooltip_rank_by'))
        prices_btn = ttk.Button(hint_frame, text=t('reports.mineral_prices'), command=self._open_mineral_prices)
        prices_btn.pack(side="left", padx=(8, 0))
        self.ToolTip(prices_btn, t('reports.tooltip_mineral_prices'))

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
        self.reports_tree_tab = StripedTreeview(tree_frame_reports, columns=("date", "duration", "session_type", "ship", "system", "body", "ring_type", "tons", "tph", "tons_per", "asteroids", "materials", "total_hits", "core_hits", "hit_rate", "quality", "cargo", "prospects", "eng_materials", "comment", "rank", "_spacer"), show="headings", height=16, selectmode="extended", style="ReportsTab.Treeview")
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
        self.reports_tree_tab.heading("rank", text=t('reports.rank'), anchor="w")

        # Add sorting to tab treeview
        tab_sort_dirs = {}
        def sort_tab_col(col):
            try:
                reverse = tab_sort_dirs.get(col, False)
                items = [(self.reports_tree_tab.set(item, col), item) for item in self.reports_tree_tab.get_children('')]
                
                # Smart sorting based on column type  
                numeric_cols = {"tons", "tph", "tons_per", "hit_rate", "quality", "materials", "asteroids", "prospects", "total_hits", "core_hits", "rank"}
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
                    # Rows with no value stay below the ones with a value in both directions
                    missing = [x for x in items if str(x[0]).strip() in ('—', '')]
                    items = [x for x in items if str(x[0]).strip() not in ('—', '')]
                    items.sort(key=lambda x: safe_float(x[0]), reverse=reverse)
                    items += missing
                elif col == 'date':
                    # Sort by raw ISO timestamp — display format mm/dd/yy sorts incorrectly as string
                    def date_sort_key(item_id):
                        try:
                            session = self.reports_tab_session_lookup.get(item_id, {})
                            raw = session.get('timestamp_raw', '')
                            if raw:
                                return raw
                            display = self.reports_tree_tab.set(item_id, 'date')
                            return dt.datetime.strptime(display, t('reports.date_format')).strftime("%Y-%m-%dT%H:%M:%S")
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
            
        from ui.sort_indicator import apply_sort_arrow
        _sort_tab_col_rows = sort_tab_col
        def sort_tab_col(col):
            if len(self.reports_tree_tab.get_children('')) < len(getattr(self, '_reports_filtered_sessions', ())):
                # Sort must cover every report, not just the loaded page
                self._reports_limit = None
                self._refresh_reports_tab()
            _sort_tab_col_rows(col)
            descending = not tab_sort_dirs.get(col, False)
            apply_sort_arrow(self.reports_tree_tab, col, descending)
            self._reports_sort = (col, descending)
            from config import update_config_value
            update_config_value('reports_sort', [col, descending])

        def reapply_sort():
            """A refresh lists newest first; put the rows back in the player's last header sort."""
            col, descending = self._reports_sort
            tab_sort_dirs[col] = descending
            _sort_tab_col_rows(col)
            apply_sort_arrow(self.reports_tree_tab, col, descending)
        self._reports_reapply_sort = reapply_sort
        saved_sort = _load_cfg().get('reports_sort')
        self._reports_sort = None
        if (isinstance(saved_sort, list) and len(saved_sort) == 2
                and saved_sort[0] in self.reports_tree_tab['columns'] and saved_sort[0] != '_spacer'):
            self._reports_sort = (saved_sort[0], bool(saved_sort[1]))

        # Set commands for all tab treeview columns
        self.reports_tree_tab.heading("date", command=lambda: sort_tab_col("date"))
        self.reports_tree_tab.heading("duration", command=lambda: sort_tab_col("duration"))
        self.reports_tree_tab.heading("session_type", command=lambda: sort_tab_col("session_type"))
        self.reports_tree_tab.heading("ship", command=lambda: sort_tab_col("ship"))
        self.reports_tree_tab.heading("system", command=lambda: sort_tab_col("system"))
        self.reports_tree_tab.heading("body", command=lambda: sort_tab_col("body"))
        self.reports_tree_tab.heading("ring_type", command=lambda: sort_tab_col("ring_type"))
        self.reports_tree_tab.heading("tons", command=lambda: sort_tab_col("tons"))
        self.reports_tree_tab.heading("tph", command=lambda: sort_tab_col("tph"))
        self.reports_tree_tab.heading("tons_per", command=lambda: sort_tab_col("tons_per"))
        self.reports_tree_tab.heading("materials", command=lambda: sort_tab_col("materials"))
        self.reports_tree_tab.heading("asteroids", command=lambda: sort_tab_col("asteroids"))
        self.reports_tree_tab.heading("total_hits", command=lambda: sort_tab_col("total_hits"))
        self.reports_tree_tab.heading("core_hits", command=lambda: sort_tab_col("core_hits"))
        self.reports_tree_tab.heading("hit_rate", command=lambda: sort_tab_col("hit_rate"))
        self.reports_tree_tab.heading("quality", command=lambda: sort_tab_col("quality"))
        self.reports_tree_tab.heading("cargo", command=lambda: sort_tab_col("cargo"))
        self.reports_tree_tab.heading("prospects", command=lambda: sort_tab_col("prospects"))
        self.reports_tree_tab.heading("eng_materials", command=lambda: sort_tab_col("eng_materials"))
        self.reports_tree_tab.heading("comment", command=lambda: sort_tab_col("comment"))
        self.reports_tree_tab.heading("rank", command=lambda: sort_tab_col("rank"))

        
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
                        "eng_materials": 250, "comment": 90, "rank": 60}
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
                        "eng_materials": "w", "comment": "w", "rank": "w"}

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
            columns=("date", "duration", "session_type", "ship", "system", "body", "ring_type", "tons", "tph", "tons_per", "asteroids", "materials", "total_hits", "core_hits", "hit_rate", "quality", "cargo", "prospects", "eng_materials", "comment", "rank"),
            default_widths={col: max(scaled_px(w), _reports_minwidths[col]) for col, w in _reports_base_widths.items()},
            config_key='reports_tab',
            use_displaycolumns=True,
            allow_reorder=True,
            # Rank is stored last because rows are read by position elsewhere, but shown first
            default_order=("rank", "date", "duration", "session_type", "ship", "system", "body", "ring_type", "tons", "tph", "tons_per", "asteroids", "materials", "total_hits", "core_hits", "hit_rate", "quality", "cargo", "prospects", "eng_materials", "comment"),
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

        from config import save_mining_analysis_column_widths
        width_columns = tuple(col for col in self.reports_tree_tab['columns'] if col != '_spacer')
        last_widths = {col: self.reports_tree_tab.column(col, "width") for col in width_columns}

        def save_column_widths_tab(event=None):
            nonlocal last_widths
            widths = {col: self.reports_tree_tab.column(col, "width") for col in width_columns}
            if widths != last_widths:
                save_mining_analysis_column_widths(widths)
                last_widths = widths

        self.reports_tree_tab.bind("<ButtonRelease-1>", save_column_widths_tab)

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

        def open_details_from_button():
            selected = self.reports_tree_tab.selection()
            if len(selected) == 1:
                self._show_report_details(selected[0])
            else:
                self._set_status(t('reports.details_select'))

        details_btn = tk.Button(button_frame, text=t('reports.details'),
                                command=open_details_from_button,
                                bg=_btn_bg, fg=_btn_fg,
                                activebackground=_btn_active_bg, activeforeground=_btn_active_fg,
                                relief="solid", bd=1,
                                highlightbackground="#666666", highlightcolor="#666666")
        details_btn.pack(side="left", padx=(0, 5))
        for _b in (rebuild_btn, folder_btn, export_btn, discord_btn, card_btn, details_btn):
            _b.configure(font=scaled_font(8), padx=scaled_px(6))
        self._reports_notice_label = ttk.Label(button_frame, text="", foreground="#888888", font=scaled_font(8))
        self._reports_notice_label.pack(side="left", padx=(8, 0))
        self._reports_summary_label = ttk.Label(button_frame, text="", foreground="#888888", font=scaled_font(8))
        self._reports_summary_label.pack(side="right", padx=(10, 0))
        # Their length changes while the app runs, so they must not widen the whole window's minimum
        for label in (self._reports_notice_label, self._reports_summary_label):
            setattr(label, OPTIONAL_ATTR, True)
        self.reports_tree_tab.bind("<<TreeviewSelect>>", lambda e: self._update_card_button(), add='+')
        
        # Add double-click functionality for opening report files
        def open_selected():
            selected = self.reports_tree_tab.selection()
            if not selected:
                return
            
            # Use the session lookup for exact data
            item_id = selected[0]
            if item_id not in self.reports_tab_session_lookup:
                self._set_status(t('reports.status_session_missing'))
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
                    self._set_status(t('reports.status_no_session_bookmark'))
                    return
                
                # Get session data from selected item
                item = selected[0]
                values = self.reports_tree_tab.item(item, 'values')
                if len(values) < 6:
                    self._set_status(t('reports.status_invalid_bookmark'))
                    return
                
                # Extract system and body from session
                # Column order: date(0), duration(1), session_type(2), ship(3), system(4), body(5)
                system = values[4]  # System column
                body = values[5]    # Body column
                
                if system in ["Unknown", ""] or body in ["Unknown", ""]:
                    self._set_status(t('reports.status_bookmark_unknown'))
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
                                    parsed_date = dt.datetime.strptime(display_date, t('reports.date_format'))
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
                self._set_status(t('reports.status_bookmark_error', error=e))

        def copy_system_name_tab():
            """Copy selected system name to clipboard from reports tab"""
            try:
                selected_items = self.reports_tree_tab.selection()
                if not selected_items:
                    self._set_status(t('reports.status_no_report'))
                    return
                
                # Get selected report data
                item = selected_items[0]
                values = self.reports_tree_tab.item(item, 'values')
                if not values or len(values) < 3:
                    self._set_status(t('reports.status_invalid_report'))
                    return
                
                # System name is in column index 4 (date, duration, session_type, ship, system...)
                system_name = values[4]
                if system_name:
                    # Copy to clipboard
                    self.clipboard_clear()
                    self.clipboard_append(system_name)
                    self.update()  # Required to ensure clipboard is updated
                    
                    # Show brief status message
                    self._set_status(t('reports.status_copied', system=system_name))
                else:
                    self._set_status(t('reports.status_no_system'))
                    
            except Exception as e:
                self._set_status(t('reports.status_copy_error', error=e))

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
            self._deselect_on_empty_click(event, self.reports_tree_tab)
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
        attach_cell_tooltip(self.reports_tree_tab, "rank", lambda item: self.reports_tab_session_lookup.get(item, {}).get('rank_tip', ''))
        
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
                    self._add_location_actions(context_menu, system, 'reports', copy_system_name_tab,
                                               len(self.reports_tree_tab.selection()))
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
                self._set_status(t('reports.status_menu_error', error=e))
        
        def delete_selected():
            try:
                selected_items = self.reports_tree_tab.selection()
                if not selected_items:
                    self._set_status(t('reports.status_no_report_delete'))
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
                        self._set_status(t('reports.status_session_missing'))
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
                    timestamps = {self.reports_tab_session_lookup[item]['timestamp_raw']
                                  for item in selected_items if item in self.reports_tab_session_lookup}
                    # Report file and index row go together; a locked file keeps both
                    try:
                        deleted, locked = delete_session_reports(self.reports_dir, self._get_csv_path(), timestamps)
                    except Exception as e:
                        log.exception("Could not remove selected sessions from the CSV")
                        self._set_status(t('reports.delete_failed', error=e))
                        return
                    asteroid_log.queue_unlink_sessions(deleted)

                    for item_id in selected_items:
                        if item_id not in self.reports_tab_session_lookup:
                            continue

                        session = self.reports_tab_session_lookup[item_id]
                        system = session['system']
                        body = session['body']
                        timestamp_raw = session['timestamp_raw']
                        if timestamp_raw not in deleted:
                            continue

                        try:
                            from datetime import datetime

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
                                                    _atomic_write_text(mappings_file, json.dumps(mappings, indent=2),
                                                                       allow_fallback=False)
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
                                                    _atomic_write_text(mappings_file, json.dumps(mappings, indent=2),
                                                                       allow_fallback=False)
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
                                                _atomic_write_text(screenshots_map_file,
                                                                   json.dumps(screenshot_mappings, indent=2),
                                                                   allow_fallback=False)
                                        except Exception as e:
                                            log.exception("Updating screenshot mappings after report delete failed")
                            except Exception as e:
                                log.exception("Deleting report files failed")
                        except Exception as e:
                            self._set_status(t('reports.status_delete_error_one', system=system, body=body, error=e))
                    
                    # Refresh the display, plus everything that counts sessions
                    self._refresh_reports_tab()
                    try:
                        self._refresh_session_statistics()
                        self._sync_bookmark_last_mined()
                    except Exception as e:
                        log.warning(f"Refreshing after a report delete failed: {e}")

                    if locked:
                        self._set_status(t('reports.delete_locked', count=len(locked)))
                    elif deleted:
                        self._set_status(t('reports.status_deleted', count=len(deleted)))
                    else:
                        self._set_status(t('reports.status_delete_done'))
                        
            except Exception as e:
                self._set_status(t('reports.status_delete_error', error=e))
        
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

    def _rank_by_key(self) -> str:
        var = getattr(self, '_rank_by_var', None)
        return getattr(self, '_rank_by_display_to_key', {}).get(var.get() if var else '', 'tph')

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
                    "comment": t('tooltips.reports_notes'),
                    "rank": self._rank_header_tip()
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

    def _rank_header_tip(self) -> str:
        """Rank heading tooltip, naming what Rank by is set to and the mineral when By Commodity is picked."""
        measure = dict(getattr(self, '_rank_by_options', ())).get(self._rank_by_key(), '')
        commodity = self._selected_commodity()
        if commodity:
            name = get_abbr(commodity) if commodity == 'Low Temperature Diamonds' else get_material(commodity)
            return t('tooltips.reports_rank_mineral', mineral=name, measure=measure)
        return t('tooltips.reports_rank', measure=measure)

    def _selected_commodity(self) -> str:
        """English name of the mineral picked under Source: By Commodity, or ''."""
        source_display = self._source_filter_var.get() if hasattr(self, '_source_filter_var') else ''
        if getattr(self, '_source_display_to_key', {}).get(source_display) != 'by_commodity':
            return ''
        selected_display = self._sub_filter_var.get() if hasattr(self, '_sub_filter_var') else ''
        return getattr(self, '_commodity_display_to_english', {}).get(selected_display, selected_display)

    def _matches_commodity(self, session, selected) -> bool:
        """The By Commodity rule: core minerals match when present, others only as the main mineral."""
        import report_analysis as ra

        cargo_raw = session.get('cargo_raw', '')
        core_minerals = {'alexandrite', 'benitoite', 'grandidierite', 'monazite', 'musgravite',
                         'rhodplumsite', 'serendibite', 'taaffeite', 'void opals', 'low temperature diamonds'}
        selected_lower = selected.lower()
        if selected_lower in core_minerals:
            # Core minerals are rarely the primary by tonnage, so presence is enough; names are
            # normalised so spellings like "Void Opal" or "Low Temp. Diamonds" still match
            return any(ra.expand_material_name(name).lower() == selected_lower
                       for name in ra.minerals_from_breakdown(cargo_raw))
        primary = ra.main_mineral(ra.minerals_from_breakdown(cargo_raw))
        return bool(primary and ra.expand_material_name(primary).lower() == selected_lower)

    def _rank_tip(self, rank_key, rank, mineral_rank, metrics, commodity='') -> str:
        """Hover text for a Rank cell: place among all sessions, plus among the same main mineral."""
        if not metrics:
            return ''
        if not rank:
            return t('reports.rank_tip_short') if metrics['short'] else ''
        measure = dict(getattr(self, '_rank_by_options', ())).get(rank_key, '')
        if commodity:
            name = get_abbr(commodity) if commodity == 'Low Temperature Diamonds' else get_material(commodity)
            return t('reports.rank_tip_filtered', rank=rank[0], count=rank[1], mineral=name, measure=measure)
        text = t('reports.rank_tip_all', rank=rank[0], count=rank[1], measure=measure)
        name = metrics['primary']
        if mineral_rank and name:
            name = get_abbr(name) if name == 'Low Temperature Diamonds' else get_material(name)
            text += "\n" + t('reports.rank_tip_mineral', rank=mineral_rank[0], count=mineral_rank[1], mineral=name)
        return text

    def _on_rank_by_changed(self, event=None) -> None:
        if event and hasattr(event, 'widget'):
            event.widget.selection_clear()
        from config import update_config_value
        update_config_value('reports_rank_by', self._rank_by_key())
        self._refresh_reports_tab()

    def _open_mineral_prices(self, on_saved=None, extra_minerals=()) -> None:
        from mineral_prices_dialog import open_mineral_prices_dialog
        csv_rows = []
        try:
            csv_rows = read_csv_rows(self._get_csv_path())[1]
        except (OSError, csv.Error):
            pass
        from report_analysis import minerals_from_breakdown, expand_material_name
        mined = sorted({expand_material_name(name) for row in csv_rows
                        for name in minerals_from_breakdown(row.get('materials_breakdown'))}
                       | {expand_material_name(name) for name in extra_minerals})
        system = ''
        try:
            system = self.main_app.get_current_system() or ''
        except Exception:
            pass

        def saved():
            (on_saved or self._refresh_reports_tab)()
            self._refresh_statistics_display()  # Mining Session values use the same prices

        open_mineral_prices_dialog(self.winfo_toplevel(), mined, system, on_saved=saved)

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
        
        self._sync_sub_filter()
        self._save_sub_filter_value()
        self._reports_limit = self._reports_page_size
        self._refresh_reports_tab()

    def _save_sub_filter_value(self) -> None:
        from config import update_config_value
        update_config_value('reports_sub_filter_value',
                            self._selected_commodity() or self._sub_filter_var.get())

    def _sync_sub_filter(self) -> None:
        """Show the second dropdown for By Commodity / By System / By Ship, hide it otherwise."""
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

    def _on_sub_filter_changed(self, event=None) -> None:
        """Handle sub-filter dropdown change (By System / By Ship value selection)"""
        if event and hasattr(event, 'widget'):
            event.widget.selection_clear()
        self._sub_filter_last = self._sub_filter_var.get()
        self._set_sub_filter_values(self._sub_filter_all)
        self._save_sub_filter_value()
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
        """Get sorted list of unique ships from session text files."""
        ship_by_ts = getattr(self, '_reports_ship_by_ts', None)
        if ship_by_ts is not None:
            names = ship_by_ts.values()
        else:
            names = []
            try:
                csv_path = self._get_csv_path()
                if os.path.exists(csv_path):
                    _, rows = read_csv_rows(csv_path)
                    for row in rows:
                        ship_name, _ = self._get_ship_name_from_session(
                            row.get('system', ''), row.get('body', ''), row.get('timestamp_utc', ''))
                        names.append(ship_name)
            except Exception:
                pass
        return sorted({name.split(' - ', 1)[-1].strip() for name in names if name and name != 'Unknown Ship'})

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
            csv_rows = []

            try:
                import csv
                with open(csv_path, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        csv_rows.append(row)
                        # Format the timestamp for display (compact format with year)
                        try:
                            timestamp = session_date(row['timestamp_utc']).astimezone()
                            date_str = timestamp.strftime(t('reports.date_format'))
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
                            hit_rate_str = f"{float(hit_rate):.1f}" if hit_rate != '—' and asteroids_val > 0 else "—"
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
            
            # All-time rank, set before filtering so it matches Report Details
            import report_analysis as ra
            rank_key = self._rank_by_key()
            prices = None
            if rank_key == 'value':
                from config import load_mineral_prices, load_mineral_prices_scope
                prices = ra.effective_prices(load_mineral_prices(), load_mineral_prices_scope())
            metrics = [ra.row_metrics(row, prices) for row in csv_rows]
            # The table ranks all sessions together (the hover adds the place among the same main mineral),
            # or only that mineral's sessions while By Commodity is picked
            commodity = self._selected_commodity()
            mineral_ranks = {}
            if commodity:
                keep = {s['timestamp_raw'] for s in sessions_data if self._matches_commodity(s, commodity)}
                ranks = ra.session_ranks([m for m in metrics if m['timestamp'] in keep], rank_key, per_mineral=False)
            else:
                ranks = ra.session_ranks(metrics, rank_key, per_mineral=False)
                if rank_key in ra.PER_MINERAL_METRICS:
                    mineral_ranks = ra.session_ranks(metrics, rank_key)
            metrics_by_ts = {m['timestamp']: m for m in metrics}
            for session in sessions_data:
                ts = session['timestamp_raw']
                session['rank'] = ranks.get(ts)
                session['rank_tip'] = self._rank_tip(rank_key, session['rank'], mineral_ranks.get(ts),
                                                     metrics_by_ts.get(ts), commodity)

            # Pre-resolve ship names for By Ship filtering
            for session in sessions_data:
                if '_ship_display' not in session:
                    ship_name, file_path = self._get_ship_name_from_session(
                        session.get('system', ''), session.get('body', ''), session.get('timestamp_raw', ''))
                    session['_ship_display'] = ship_name or ''
                    session['_ship_file_path'] = file_path or ''
            # Report Details compares T/hr with your other sessions in the same ship
            self._reports_ship_by_ts = {s['timestamp_raw']: s.get('_ship_display', '') for s in sessions_data}
            all_sessions = sessions_data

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
                cracked_sessions = asteroid_log.cracked_session_keys() if perf_key == 'core_mining' else set()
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
                            if 0 < tph_val < 500:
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
                            hit_val = float(session['hit_rate']) if session['hit_rate'] != '—' else -1
                            if 0 <= hit_val < 20:
                                filtered.append(session)
                        elif perf_key == 'core_mining':
                            import report_analysis as ra
                            cargo_data = session.get('cargo_raw', session.get('cargo', ''))
                            if (any(ra.expand_material_name(name) in CORE_ONLY_MINERALS
                                    for name in ra.minerals_from_breakdown(cargo_data))
                                    or session.get('timestamp_raw') in cracked_sessions):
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
                            selected = self._selected_commodity()
                            if selected and self._matches_commodity(session, selected):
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

            def get_ring_types(sessions):
                try:
                    return self.main_app.cargo_monitor.user_db.bulk_get_ring_types(
                        list({(sess.get('system', ''), sess.get('body', '')) for sess in sessions}))
                except Exception:
                    return {}

            ring_types = get_ring_types(sessions_data)

            def search_matches(sessions, types):
                return [
                    s for s in sessions
                    if search_text in ' '.join((
                        s.get('date', ''), s.get('system', ''), s.get('body', ''), s.get('_ship_display', ''),
                        s.get('cargo_raw', ''), s.get('engineering_materials', ''), s.get('comment', ''),
                        'Multi' if 'Multi' in self._extract_session_type_from_data(
                            {**s, 'file_path': s.get('_ship_file_path', '')}) else 'Single',
                        translate_ring_type(types.get((s.get('system', ''), s.get('body', '')), '')),
                    )).lower()]

            # --- SEARCH filter (date, system, ring, ring type, ship, type, minerals, eng. materials, comment) ---
            search_raw = self._search_var.get().strip() if hasattr(self, '_search_var') else ''
            search_text = search_raw.lower()
            if search_text:
                sessions_data = search_matches(sessions_data, ring_types)

            # An empty table says whether the filters hide reports the search would find
            empty_message, show_all = '', False
            if not sessions_data:
                hidden = search_matches(all_sessions, get_ring_types(all_sessions)) if search_text else all_sessions
                if hidden and (time_key != 'all_time' or perf_key != 'all' or source_key != 'all'):
                    show_all = True
                    empty_message = (t('reports.empty_filtered_search', search=search_raw, count=len(hidden))
                                     if search_text else t('reports.empty_filtered'))
                elif search_text:
                    empty_message = t('reports.empty_no_match', search=search_raw)
            self._update_reports_empty_message(empty_message, show_all)

            # Totals cover every filtered row; only the newest N are shown in the tree
            self._reports_filtered_sessions = sessions_data
            total_filtered = len(sessions_data)
            # A remembered sort other than newest first must cover every report, not just the first page
            custom_sort = getattr(self, '_reports_sort', None) not in (None, ('date', True))
            if self._reports_limit is not None and not custom_sort:
                sessions_data = sessions_data[:self._reports_limit]

            # Populate treeview and store session data for tooltips
            self.reports_tab_session_lookup = {}  # Store for tooltip access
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

                figures = metrics_by_ts.get(session['timestamp_raw'], {})
                hits = figures.get('hits')
                tpa = figures.get('tpa')
                hits_display = str(hits) if hits is not None else '—'
                tons_per_session_display = f"{tpa:.1f}" if tpa is not None else '—'

                txt_content = read_session_report(file_path) if file_path else ''
                core_hits_val = sum(int(value) for value in re.findall(r'•\s*Core Hits:\s*(\d+)', txt_content))
                if not core_hits_val:
                    for block in re.finditer(r'^(.+?) \(Core\):\n((?:[ \t]+.+\n?)*)', txt_content, re.MULTILINE):
                        hit_match = re.search(r'•\s*Hits:\s*(\d+)', block.group(2))
                        if hit_match:
                            core_hits_val += int(hit_match.group(1))
                core_hits_display = str(core_hits_val) if core_hits_val > 0 else "—"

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
                        core_mats = [m.lower() for m in CORE_ONLY_MINERALS]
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
                        vals.append(tons_per_session_display)
                    elif col == 'asteroids':
                        vals.append(session.get('asteroids', ''))
                    elif col == 'materials':
                        vals.append(session.get('materials', ''))
                    elif col == 'total_hits':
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
                    elif col == 'rank':
                        vals.append(str(session['rank'][0]) if session.get('rank') else '—')
                    else:
                        vals.append(session.get(col, ''))

                item_id = self.reports_tree_tab.insert("", "end", values=tuple(vals), tags=(tag,))

                # Explicitly set important columns to avoid any column-ordering shifts
                try:
                    # Engineering materials should go in the eng_materials column
                    self.reports_tree_tab.set(item_id, 'eng_materials', eng_materials_display)

                    # Comment emoji should always be placed in the comment column
                    self.reports_tree_tab.set(item_id, 'comment', '💬' if session.get('comment', '').strip() else '')

                    try:
                        self.reports_tree_tab.set(item_id, 'tons_per', tons_per_session_display)
                    except Exception:
                        pass
                    try:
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

            if getattr(self, '_reports_sort', None) and hasattr(self, '_reports_reapply_sort'):
                self._reports_reapply_sort()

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
        from report_analysis import MIN_RANK_SECONDS, duration_seconds

        count = 0
        total_tons = 0.0
        total_hours = 0.0
        timed_tons = 0.0
        best_tph = 0.0
        for session in getattr(self, '_reports_filtered_sessions', []):
            count += 1
            tons = 0.0
            try:
                tons = float(str(session.get('tons', '')).replace(',', ''))
                total_tons += tons
            except ValueError:
                pass
            try:
                h, m, s = (int(p) for p in str(session.get('duration', '')).split(':'))
                hours = (h * 3600 + m * 60 + s) / 3600
                if hours > 0:
                    total_hours += hours
                    timed_tons += tons
            except ValueError:
                pass
            if duration_seconds(session.get('duration')) < MIN_RANK_SECONDS:
                continue
            try:
                best_tph = max(best_tph, float(str(session.get('tph', '')).replace(',', '')))
            except ValueError:
                pass
        if not count:
            self._reports_summary_label.configure(text='')
            return
        avg_tph = timed_tons / total_hours if total_hours > 0 else 0.0
        self._reports_summary_label.configure(text=t('reports.summary_line_one' if count == 1 else 'reports.summary_line').format(
            count=count, tons=f"{total_tons:,.0f}", avg=f"{avg_tph:.0f}", best=f"{best_tph:.0f}"))

    def _edit_comment(self, tree, item):
        """Edit comment for selected session"""

        # Get actual comment from session data, not from tree display (which shows emoji)
        current_comment = ""
        session_data = None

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

        if new_comment is None:
            return

        raw_timestamp = (session_data or {}).get('timestamp_raw')
        if not raw_timestamp:
            values = tree.item(item, 'values')
            raw_timestamp = values[0] if values else ''

        try:
            report_path, original = self._update_comment_in_text_file(raw_timestamp, new_comment)
            try:
                if not self._update_comment_in_csv(raw_timestamp, new_comment):
                    raise OSError('No matching CSV row')
            except Exception:
                _atomic_write_text(report_path, original, allow_fallback=False, newline='')
                raise
        except Exception:
            log.exception("Could not save session comment for %s", raw_timestamp)
            centered_info_dialog(self.winfo_toplevel(), t('reports.comment_save_failed_title'),
                                 t('reports.comment_save_failed'))
            return

        if session_data:
            session_data['comment'] = new_comment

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
    
    def _update_comment_in_csv(self, timestamp, new_comment):
        """Update comment in CSV file. Returns True if successful, False otherwise."""
        csv_path = self._get_csv_path()

        if not os.path.exists(csv_path):
            return False

        _, sessions = read_csv_rows(csv_path)
        updated = False
        for row in sessions:
            # Find matching session by comparing timestamps
            raw_timestamp = row['timestamp_utc']

            # Try direct match first (for raw ISO format timestamps)
            if raw_timestamp == timestamp:
                row['comment'] = new_comment
                updated = True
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

        # Write back only if we found and updated a session
        if updated:
            write_csv_rows(csv_path, CSV_FIELDS, sessions)
            log.debug(f"Successfully updated comment in CSV for timestamp: {timestamp}")
            return True
        else:
            log.warning(f"Failed to find matching session in CSV for timestamp: {timestamp}")
            return False
    
    

    def _update_comment_in_text_file(self, timestamp, new_comment):
        """Write the report comment and return its path and previous contents."""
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
            raise FileNotFoundError(timestamp)
        
        # Find matching text file
        reports_dir = self.reports_dir
        matching_file = None
        
        for filename in os.listdir(reports_dir):
            if filename.startswith(filename_prefix) and filename.endswith('.txt'):
                matching_file = os.path.join(reports_dir, filename)
                break
        
        if not matching_file:
            raise FileNotFoundError(filename_prefix)

        with open(matching_file, 'r', encoding='utf-8', newline='') as f:
            original = f.read()
        content = original.replace('\r\n', '\n')
        if new_comment.strip():
            updated_content = _replace_section(content, 'SESSION COMMENT', new_comment.split('\n'))
        else:
            updated_content = _remove_section(content, 'SESSION COMMENT')
        if '\r\n' in original:
            updated_content = updated_content.replace('\n', '\r\n')
        _atomic_write_text(matching_file, updated_content, allow_fallback=False, newline='')
        return matching_file, original

    def _force_rebuild_and_refresh(self):
        """Rebuild the session index and refresh Reports and Statistics."""
        try:
            self._rebuild_csv_from_files_tab(self._get_csv_path(), silent=False)
        except Exception as e:
            log.error(f"[ERROR] Force rebuild failed: {e}")
            centered_info_dialog(self.winfo_toplevel(), t('reports.rebuild_failed_title'),
                                 t('reports.rebuild_failed', error=e))

    def _rebuild_csv_from_files_tab(self, csv_path: str, silent: bool = False) -> None:
        """Rebuild the CSV index from existing text files for Reports tab - PARSES TPH FROM TEXT"""
        try:
            import re

            # First, try to read existing Material Analysis data from current CSV (excluding comments)
            existing_analysis_data = {}
            if os.path.exists(csv_path):
                try:
                    _, rows = read_csv_rows(csv_path)
                    for row in rows:
                        # Whole rows: they hold exact tons and yields, and rows without a report file are kept
                        timestamp = row.get('timestamp_utc', '')
                        if timestamp:
                            existing_analysis_data[timestamp] = dict(row)
                except Exception as e:
                    log.warning(f"Warning: Could not read existing analysis data: {e}")

            # Parse all text files
            sessions = []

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

                    commander_match = re.search(r'^Commander: (.+)$', content.split('\n===', 1)[0], re.MULTILINE)
                    commander = commander_match.group(1).strip() if commander_match else ''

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
                        # The index keeps exact tons (the header has whole tons) and the mined ring
                        'body': existing_data.get('body') or body,
                        'elapsed': existing_data.get('elapsed') or duration,
                        'total_tons': existing_data.get('total_tons') or total_tons,
                        'overall_tph': existing_data.get('overall_tph') or overall_tph,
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
                        'comment': session_comment,  # Extract comment from text file content
                        'commander': existing_data.get('commander') or commander
                    })

                except Exception as e:
                    log.error(f"Error parsing {fn}: {e}")
                    continue

            # Keep sessions whose report file is missing or unreadable rather than losing them
            listed = {s['timestamp_utc'] for s in sessions}
            sessions += [row for ts, row in existing_analysis_data.items() if ts not in listed]

            # Sort by timestamp
            sessions.sort(key=lambda x: x['timestamp_utc'])

            # Write new CSV
            write_csv_rows(csv_path, CSV_FIELDS, sessions)
            if not sessions and silent:
                return

            # Refresh the Reports tab instead of opening new window
            self._refresh_reports_tab()

            # Refresh the Statistics tab to show updated Top 3 Systems
            self._refresh_session_statistics()

            if not silent:
                if sessions:
                    self._set_status(t('reports.status_csv_rebuilt', count=len(sessions)))
                else:
                    self._set_status(t('reports.status_csv_created'))

        except Exception as e:
            if not silent:
                centered_info_dialog(self.winfo_toplevel(), t('reports.rebuild_failed_title'),
                                     t('reports.rebuild_failed', error=e))
                self._set_status(t('reports.status_csv_rebuild_failed', error=e))

    def _export_csv(self, csv_path: str) -> None:
        """Copy the CSV file to a user-selected location"""
        try:
            # Prevent re-entrant exports which may cause duplicate files if called twice
            if getattr(self, '_export_in_progress', False):
                print("Export already in progress - aborting duplicate call")
                self._set_status(t('reports.status_export_running'))
                return
            self._export_in_progress = True
            # Check if CSV file exists
            if not os.path.exists(csv_path):
                self._set_status(t('reports.status_export_no_csv'))
                return

            dest_path = filedialog.asksaveasfilename(
                parent=self.winfo_toplevel(),
                title=t('reports.export_title'),
                defaultextension=".csv",
                filetypes=[(t('reports.export_csv_files'), '*.csv'),
                           (t('reports.export_all_files'), '*.*')],
                initialfile="mining_sessions.csv"
            )

            if dest_path:
                import shutil
                print(f"Exporting CSV from {csv_path} to {dest_path}")
                shutil.copy2(csv_path, dest_path)
                self._set_status(t('reports.status_exported', path=dest_path))
                centered_info_dialog(self.winfo_toplevel(), t('reports.export_complete_title'),
                                     t('reports.export_complete', path=dest_path))
            else:
                self._set_status(t('reports.status_export_cancelled'))

        except Exception as e:
            self._set_status(t('reports.status_export_failed', error=e))
            centered_info_dialog(self.winfo_toplevel(), t('reports.export_failed_title'),
                                 t('reports.export_failed', error=e))
        finally:
            # Clear export-in-progress flag
            try:
                self._export_in_progress = False
            except Exception:
                pass
