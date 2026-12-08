"""Mining > Session tab builder (moved from prospector_panel.py)."""

import math
import threading
import tkinter as tk
from datetime import datetime, timezone
from tkinter import ttk

from config import _load_cfg, scaled_font, scaled_px
from ring_refill import RingRefillTracker, refill_settings
from ui.striped_treeview import StripedTreeview
from ui.table_sort import TableSorter
from ui.themed_checkbox import ThemedCheckbutton
from ui.theme import modern_color

try:
    from localization import t
except Exception:
    def t(key, **kwargs):
        return key


class SessionTabMixin:
    def _build_session_tab(self, nb) -> None:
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
        sysbody_row.columnconfigure(3, weight=0)
        sysbody_row.columnconfigure(5, weight=1)

        ttk.Label(sysbody_row, text=t('mining_session.system'), font=scaled_font(9)).grid(row=0, column=0, sticky="w", padx=(0, 2))
        self.system_entry = ttk.Entry(sysbody_row, textvariable=self.session_system, width=40)
        self.system_entry.grid(row=0, column=1, sticky="w", padx=(0, 5))
        self.ToolTip(self.system_entry, t('tooltips.system_entry'))
        # Prevent unwanted text selection when tab switching or focus changes
        self.system_entry.bind('<FocusOut>', lambda e: self.system_entry.selection_clear())
        self.system_entry.bind('<Map>', lambda e: self.after(10, self.system_entry.selection_clear))

        ttk.Label(sysbody_row, text=t('mining_session.planet_ring'), font=scaled_font(9)).grid(row=0, column=2, sticky="w", padx=(0, 2))
        self.body_entry = ttk.Entry(sysbody_row, textvariable=self.session_body, width=12)
        self.body_entry.grid(row=0, column=3, sticky="w")
        self.ToolTip(self.body_entry, t('tooltips.body_entry'))
        # Prevent unwanted text selection when tab switching or focus changes
        self.body_entry.bind('<FocusOut>', lambda e: self.body_entry.selection_clear())
        self.body_entry.bind('<Map>', lambda e: self.after(10, self.body_entry.selection_clear))

        # Ring refill timer: shown only while the ring in the box has a timer running
        self.ring_refill = RingRefillTracker()
        self._refill_frame = ttk.Frame(sysbody_row)
        self._refill_frame.grid(row=0, column=4, sticky="w", padx=(14, 0))
        refill_caption = ttk.Label(self._refill_frame, text=t('mining_session.refill') + ":", font=scaled_font(9))
        refill_caption.pack(side="left")
        self._refill_value = ttk.Label(self._refill_frame, text="", font=scaled_font(9, "bold"))
        self._refill_value.pack(side="left", padx=(6, 0))
        for widget in (refill_caption, self._refill_value):
            self.ToolTip(widget, t('tooltips.ring_refill'))
        self._refill_frame.grid_remove()
        self.after(3000, self._start_refill_history)
        self._refill_tick()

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
        
        prices_btn = self._cv_header_button(mineral_header_frame, t('reports.mineral_prices'),
                                            self._open_session_mineral_prices,
                                            row=0, column=2, sticky="e", padx=(8, 0))
        self.ToolTip(prices_btn, t('mining_session.tooltip_mineral_prices'))
        self._cv_add_columns_button(mineral_header_frame, 'mineral_analysis',
                                    row=0, column=3, sticky="e", padx=(8, 0))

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
        self.stats_tree = StripedTreeview(tree_frame_mineral, columns=("material", "tons", "tph", "tons_per", "avg_all", "avg_pct", "best_pct", "latest_pct", "count", "core_hits", "all_hits", "quality_rate", "est_value", "_spacer"),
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
        self.stats_tree.heading("est_value", text=t('mining_session.est_value'), anchor="w")
        self.stats_tree.heading("_spacer", text="", anchor="w")

        # minwidth is derived from the actual rendered header text width (at the
        # scaled heading font) rather than a fixed guess, so headers can never be
        # squeezed below what their own label needs, at any UI scale or language.
        import tkinter.font as _tkfont
        _heading_font = _tkfont.Font(font=scaled_font(9, "bold"))
        _base_widths = {"material": 150,"tons": 65, "tph": 65, "tons_per": 85, "avg_all": 95,
                        "avg_pct": 130, "best_pct": 80, "latest_pct": 80, "count": 100,
                        "core_hits": 80, "all_hits": 95, "quality_rate": 125, "est_value": 110}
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
                   "count", "core_hits", "all_hits", "quality_rate", "est_value"):
            self.stats_tree.column(_c, anchor="center")
            self.stats_tree.heading(_c, anchor="center")
        self.stats_tree.column("_spacer", width=scaled_px(20), minwidth=scaled_px(20), anchor="w", stretch=True)

        # Setup column visibility for material analysis
        self.setup_column_visibility(
            tree=self.stats_tree,
            columns=("material", "tons", "tph", "tons_per", "avg_all", "avg_pct", "best_pct", "latest_pct", "count", "core_hits", "all_hits", "quality_rate", "est_value"),
            default_widths={col: max(scaled_px(w), _minwidths[col]) for col, w in _base_widths.items()},
            config_key='mineral_analysis',
            use_displaycolumns=True,
            allow_reorder=True,
            default_order=("material", "tons", "tph", "tons_per", "est_value", "avg_all", "avg_pct", "best_pct",
                           "latest_pct", "count", "core_hits", "all_hits", "quality_rate")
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
                for col in ["material", "tons", "tph", "tons_per", "avg_all", "avg_pct", "best_pct", "latest_pct", "count", "core_hits", "all_hits", "quality_rate", "est_value"]:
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
        self._stats_sorter = TableSorter(self.stats_tree)
        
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
            padx=1,  # Tk also puts padx between the box and the text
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
            padx=1,  # Tk also puts padx between the box and the text
            pady=0,
            anchor="w",
            relief="flat"
        )
        auto_end_cb.pack(side="left", padx=(16, 0))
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
            padx=1,  # Tk also puts padx between the box and the text
            pady=0,
            anchor="w",
            relief="flat"
        )
        self.prompt_on_full_cb.pack(side="left", padx=(16, 0))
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
            padx=1,  # Tk also puts padx between the box and the text
            pady=0,
            anchor="w",
            relief="flat"
        )
        multi_session_cb.pack(side="left", padx=(16, 0))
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

        # Right side: cargo value above time until full, captions right-aligned so the colons line up
        cargo_value_caption = ttk.Label(controls_frame, text=t('mining_session.cargo_value') + ":")
        cargo_value_caption.grid(row=0, column=2, sticky="e")
        ttk.Label(controls_frame, textvariable=self.cargo_value_var,
                  font=scaled_font(9, "bold")).grid(row=0, column=3, sticky="w", padx=(6, 12))
        self.ToolTip(cargo_value_caption, t('tooltips.cargo_value'))
        ttk.Label(controls_frame, text=t('mining_session.cargo_full_in') + ":").grid(row=1, column=2, sticky="e", pady=(4, 0))
        ttk.Label(controls_frame, textvariable=self.cargo_full_eta,
                  font=scaled_font(9, "bold")).grid(row=1, column=3, sticky="w", padx=(6, 12), pady=(4, 0))

    # --- Ring refill timer ---

    def _current_ring(self):
        """Full name of the ring shown in the Planet/Ring box, or None."""
        if getattr(self, 'last_body_type', '') != 'PlanetaryRing':
            return None
        if getattr(self, 'last_carrier_name', '') or getattr(self, 'last_station_name', ''):
            return None
        return getattr(self, 'last_body', '') or None

    def _start_refill_history(self, days=None):
        if days is None:
            days = max(refill_settings(_load_cfg())[1], 1)
        journal_dir = getattr(self, 'journal_dir', '')

        def work():
            self.ring_refill.load_history(journal_dir, days)
            try:
                self.after(0, self._refresh_refill_label)
            except Exception:
                pass
        threading.Thread(target=work, daemon=True, name="RingRefillHistory").start()

    def _refill_tick(self):
        self._refresh_refill_label()
        self._refill_job = self.after(30000, self._refill_tick)

    @staticmethod
    def _refill_time_text(seconds):
        minutes = max(1, math.ceil(seconds / 60))
        if minutes >= 24 * 60:
            days, hours = divmod(minutes // 60, 24)
            return t('mining_session.refill_time_dh').format(d=days, h=hours)
        if minutes >= 60:
            return t('mining_session.refill_time_hm').format(h=minutes // 60, m=minutes % 60)
        return t('mining_session.refill_time_m').format(m=minutes)

    def _refresh_refill_label(self):
        frame = getattr(self, '_refill_frame', None)
        if frame is None:
            return
        rock_hours, core_days = refill_settings(_load_cfg())
        now = datetime.now(timezone.utc)
        ring = self._current_ring()
        status = self.ring_refill.status(ring, now, rock_hours, core_days)
        ring_name = ""
        if ring is None:
            # Not in a ring (carrier, station, supercruise): the last ring you mined in this system
            system = getattr(self, 'last_system', '') or self.session_system.get().strip()
            for candidate in self.ring_refill.rings_in_system(system):
                status = self.ring_refill.status(candidate, now, rock_hours, core_days)
                if status:
                    ring_name = candidate[len(system):].strip()
                    break
        parts = [ring_name] if ring_name else []
        if status:
            if status['rocks_left']:
                parts.append(t('mining_session.refill_rocks').format(time=self._refill_time_text(status['rocks_left'])))
            elif status['rocks_ready']:
                parts.append(t('mining_session.refill_rocks_ready'))
            if status['cores'] == 1:
                parts.append(t('mining_session.refill_core_one').format(time=self._refill_time_text(status['next_core_left'])))
            elif status['cores'] > 1:
                parts.append(t('mining_session.refill_cores').format(
                    count=status['cores'], time=self._refill_time_text(status['next_core_left'])))
        if parts:
            self._refill_value.configure(text="  ·  ".join(parts))
            frame.grid()
        else:
            frame.grid_remove()
