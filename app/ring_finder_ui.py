# -*- coding: utf-8 -*-
"""
Hotspots Finder layout builder (setup_ui). Mixed into RingFinder (ring_finder.py).
"""
import logging
import tkinter as tk
from tkinter import ttk

from ui.stepper import Stepper
from ui.striped_treeview import StripedTreeview
from ui.theme import modern_color
from ui.themed_checkbox import ThemedCheckbutton, ThemedRadiobutton
from ui.themed_slider import slider_colors

try:
    from localization import t
except Exception:
    def t(key, **kwargs):
        return key

# Same logger name as ring_finder.py so log lines keep their source
log = logging.getLogger('ring_finder')


def ToolTip(*args, **kwargs):
    # RingFinder.__init__ swaps ring_finder.ToolTip for the app's tooltip class, so look it up per call.
    import ring_finder
    return ring_finder.ToolTip(*args, **kwargs)


class RingFinderUiMixin:
    def setup_ui(self):
        """Create hotspot finder UI following EliteMining patterns"""
        from config import scaled_font, scaled_px, load_ui_scale
        # Configure parent frame to expand
        self.parent.grid_columnconfigure(0, weight=1)
        self.parent.grid_rowconfigure(0, weight=1)
        
        # Main container with scrollable frame
        from config import load_theme as _lt_canvas
        _modern_canvas = _lt_canvas() in ("modern", "modern_slate", "modern_orange")
        # Modern: no default highlight border (it draws a bright line around the page)
        canvas = tk.Canvas(self.parent, bg=modern_color('#14171B') if _modern_canvas else '#2b2b2b',
                           **({"highlightthickness": 0} if _modern_canvas else {}))
        scrollbar = ttk.Scrollbar(self.parent, orient="vertical", command=canvas.yview)
        self.scrollable_frame = ttk.Frame(canvas)
        
        # Configure scrollable frame to expand
        self.scrollable_frame.grid_columnconfigure(0, weight=1)
        
        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        
        canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        if _modern_canvas:
            def _page_scroll_set(first, last):
                scrollbar.set(first, last)
                if float(first) <= 0.0 and float(last) >= 1.0:
                    scrollbar.grid_remove()
                else:
                    scrollbar.grid()
            canvas.configure(yscrollcommand=_page_scroll_set)
        else:
            canvas.configure(yscrollcommand=scrollbar.set)

        # Bind canvas resize to make scrollable frame fill width
        canvas.bind('<Configure>', self._on_canvas_configure)

        canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        
        # Store canvas reference for resize handling
        self.canvas = canvas
        
        # Search section with database status
        search_header = ttk.Frame(self.scrollable_frame)
        from config import load_theme as _load_theme_for_header
        _sh_theme = _load_theme_for_header()
        if _sh_theme not in ("modern", "modern_slate", "modern_orange"):  # Modern drops this row; the help link moves to the Distances row
            search_header.pack(fill="x", padx=10, pady=5)
        _sh_bg = "#0a0a0a" if _sh_theme == "elite_orange" else (modern_color("#14171B") if _sh_theme in ("modern", "modern_slate", "modern_orange") else "#1e1e1e")
        
        # Search frame title and help text
        search_title = ttk.Label(search_header, text=t('ring_finder.title'), font=scaled_font(9, "bold"))
        if _sh_theme not in ("modern", "modern_slate", "modern_orange"):
            search_title.pack(side="left")

        # Help link - opens Hotspot Finder section of README on GitHub
        from ui.help_link import create_help_link
        if _sh_theme not in ("modern", "modern_slate", "modern_orange"):
            help_link = create_help_link(search_header, "hotspot-finder", t('ring_finder.help_tooltip'), ToolTip)
            help_link.pack(side="left", padx=(6, 0))

        # Database status on the right
        self.status_var = tk.StringVar(value="Loading...")
        status_label = ttk.Label(search_header, textvariable=self.status_var,
                                font=scaled_font(8), foreground="#888888")
        if _sh_theme not in ("modern", "modern_slate", "modern_orange"):  # Modern shows this text above the results table instead
            status_label.pack(side="right")

        # EDDN/Spansh connectivity status, right-aligned just left of the status label
        self.spansh_status_label = tk.Label(search_header, text="⚫ Spansh: checking...",
                                            font=scaled_font(8), fg="#888888", bg=_sh_bg)
        if _sh_theme not in ("modern", "modern_slate", "modern_orange"):
            self.spansh_status_label.pack(side="right", padx=(0, 15))

        self.eddn_status_label = tk.Label(search_header, text="⚫ EDDN: checking...",
                                          font=scaled_font(8), fg="#888888", bg=_sh_bg)
        if _sh_theme not in ("modern", "modern_slate", "modern_orange"):
            self.eddn_status_label.pack(side="right", padx=(0, 10))
        
        # Distance info (below title on separate line) - label in white, values in yellow
        distance_header = ttk.Frame(self.scrollable_frame)
        distance_header.pack(fill="x", padx=10, pady=((10, 5) if _modern_canvas else (0, 5)))
        
        # Get theme colors
        from config import load_theme
        rf_theme = load_theme()
        rf_bg = "#0a0a0a" if rf_theme == "elite_orange" else (modern_color("#14171B") if rf_theme in ("modern", "modern_slate", "modern_orange") else "#1e1e1e")
        rf_value_fg = "#ffcc00"  # Yellow for values in both themes
        
        ttk.Label(distance_header, text=t('ring_finder.distances'), font=scaled_font(9, "bold")).pack(side="left", padx=(0, 5))
        
        self.distance_info_var = tk.StringVar(value="➤ Sol: --- | Home: --- | Fleet Carrier: ---")
        distance_info_label = tk.Label(distance_header, textvariable=self.distance_info_var,
                                font=scaled_font(9), foreground=rf_value_fg, bg=rf_bg)
        distance_info_label.pack(side="left")
        
        # Database info on same line, right-aligned
        self.db_info_var = tk.StringVar(value=t('ring_finder.total_hotspots_in_systems').format(hotspots="...", systems="..."))
        db_info_label = tk.Label(distance_header, textvariable=self.db_info_var,
                                font=scaled_font(8, "italic"), foreground="#888888", bg=rf_bg)
        if _sh_theme in ("modern", "modern_slate", "modern_orange"):
            create_help_link(distance_header, "hotspot-finder", t('ring_finder.help_tooltip'), ToolTip).pack(
                side="right", padx=(8, 0))
        db_info_label.pack(side="right")

        search_frame = ttk.Frame(self.scrollable_frame)
        search_frame.pack(fill="x", padx=10, pady=0)
        
        # Configure grid columns - prevent column 2 from expanding
        search_frame.grid_columnconfigure(0, weight=0)
        search_frame.grid_columnconfigure(1, weight=0)
        search_frame.grid_columnconfigure(2, weight=0)
        search_frame.grid_columnconfigure(3, weight=0)
        search_frame.grid_columnconfigure(4, weight=0)
        search_frame.grid_columnconfigure(5, weight=0)
        search_frame.grid_columnconfigure(6, weight=1)  # Let column 6 take remaining space

        from config import load_theme as _lt_form
        _modern_form = _lt_form() in ("modern", "modern_slate", "modern_orange")
        if _modern_form:
            # Containers re-gridded into the Modern layout after the form is built
            self._rf_primary = tk.Frame(search_frame, bg=modern_color("#14171B"))
            self._rf_more = tk.Frame(search_frame, bg=modern_color("#14171B"))
            self._rf_flags = tk.Frame(search_frame, bg=modern_color("#14171B"))
            self._rf_dist = tk.Frame(search_frame, bg=modern_color("#14171B"))
            self._rf_actions = tk.Frame(search_frame, bg=modern_color("#14171B"))
            self._more_open = False
        
        # Single smart search input
        ttk.Label(search_frame, text=t('ring_finder.reference_system')).grid(row=0, column=0, sticky="w", padx=5, pady=5)
        self.system_var = tk.StringVar()
        self.system_entry = ttk.Entry(search_frame, textvariable=self.system_var, width=24)
        self.system_entry.grid(row=0, column=1, sticky="w", padx=(5, 10), pady=5)
        # Clear selection only on focus out to prevent unwanted text selection
        self.system_entry.bind('<FocusOut>', lambda e: (self.system_entry.selection_clear(), self._save_filter_settings()))
        self.system_entry.bind('<Return>', lambda e: (self._system_ac.hide(), self._save_filter_settings(),
                                                      self._show_results_view('hotspots'), self.search_hotspots()))

        # --- Autocomplete (shared module) ---
        from system_autocomplete import SystemAutocomplete
        self._system_ac = SystemAutocomplete(self.system_entry, self.system_var, self.parent)
        
        # For compatibility, current_system_var points to the same system_var
        self.current_system_var = self.system_var
        
        # Get theme for checkbox/spinner styling
        from config import load_theme
        _cb_theme = load_theme()
        if _cb_theme == "elite_orange":
            _cb_bg = "#000000"  # Black background for orange theme
            _cb_select = "#000000"
        elif _cb_theme in ("modern", "modern_slate", "modern_orange"):
            _cb_bg = modern_color("#14171B")
            _cb_select = modern_color("#262C34")
        else:
            _cb_bg = "#1e1e1e"
            _cb_select = "#1e1e1e"

        # Create frame for buttons (to pack them tightly)
        buttons_frame = ttk.Frame(search_frame)
        buttons_frame.grid(row=0, column=2, sticky="w", padx=(0, 0))

        # Auto-detect button (fills current system automatically) - with app color scheme
        auto_btn = self._rf_button(buttons_frame, text=t('ring_finder.use_current_system'), command=self._auto_detect_system,
                            bg="#4a3a2a", fg="#e0e0e0", 
                            activebackground="#5a4a3a", activeforeground="#ffffff",
                            relief="ridge", bd=1, padx=scaled_px(8), pady=scaled_px(4),
                            font=scaled_font(8, "normal"), cursor="hand2")
        auto_btn.pack(side="left", padx=(0, 5))

        # Search button - with app color scheme. Toggles to "Stop" while a search is
        # running; clicking it then cancels the in-flight search instead of starting a new one.
        self._search_in_progress = False
        self.search_btn = self._rf_button(buttons_frame, primary=True, text=t('ring_finder.search'), command=self._on_search_btn_clicked,
                                   bg="#2a4a2a", fg="#e0e0e0",
                                   activebackground="#3a5a3a", activeforeground="#ffffff",
                                   relief="ridge", bd=1, padx=scaled_px(15), pady=scaled_px(4),
                                   font=scaled_font(8, "normal"), cursor="hand2")
        self.search_btn.pack(side="left", padx=(0, 5))

        # Auto Options dropdown: Auto-Search, Auto Switch and Auto Prices checkboxes
        self.auto_search_var = tk.BooleanVar(value=self._load_auto_search_state())
        self.auto_switch_tabs_var = tk.BooleanVar(value=False)
        self._load_auto_switch_tabs_state()
        self.prefetch_prices_var = tk.BooleanVar(value=self._load_prefetch_prices_state())
        # Shown on the in-game text overlay instead of the popup; set from the Auto Prices Options submenu (and General Settings).
        self.prices_overlay_var = tk.BooleanVar(value=self._load_prices_overlay_state())
        from config import _load_cfg
        self.prices_return_var = tk.BooleanVar(value=bool(_load_cfg().get("auto_prices_return_to_hotspots", True)))

        self.auto_options_btn = self._rf_button(buttons_frame, text=t('ring_finder.auto_options') + " ▾",
                                   command=self._show_auto_options_menu,
                                   bg="#3a3a3a", fg="#e0e0e0",
                                   activebackground="#4a4a4a", activeforeground="#ffffff",
                                   relief="ridge", bd=1, padx=scaled_px(10), pady=scaled_px(4),
                                   font=scaled_font(8, "normal"), cursor="hand2")
        self.auto_options_btn.pack(side="left", padx=(10, 0))
        ToolTip(self.auto_options_btn, t('ring_finder.auto_options_tooltip'))

        # Auto Prices depends on hotspot data that Auto-Search writes to the local DB
        # on jump - it's non-functional without Auto-Search, so keep it locked to it.
        self._apply_auto_search_lock()

        # Ring Type filter
        ttk.Label(search_frame, text=t('ring_finder.ring_type')).grid(row=1, column=0, sticky="w", padx=5, pady=5)
        # Default to localized 'All'
        self.material_var = tk.StringVar(value=self._ring_type_map.get('All', 'All'))
        self.material_combo = ttk.Combobox(search_frame, textvariable=self.material_var, width=15, state="readonly")
        self.material_combo['values'] = tuple(self._ring_type_map[k] for k in self._ring_type_order)
        self.material_combo.grid(row=1, column=1, sticky="w", padx=5, pady=5)
        self.material_combo.bind('<<ComboboxSelected>>', self._on_ring_type_changed)
        # Clear selection after choosing to avoid persistent highlight
        self.material_combo.bind('<<ComboboxSelected>>', lambda e: e.widget.selection_clear(), add='+')
        
        # Reserve filter (new row between Ring Type and Mineral)
        ttk.Label(search_frame, text=t('ring_finder.reserve')).grid(row=2, column=0, sticky="w", padx=5, pady=5)
        self.reserve_var = tk.StringVar(value=t('ring_finder.reserve_pristine'))
        self.reserve_combo = ttk.Combobox(search_frame, textvariable=self.reserve_var, width=15, state="readonly")
        # Reserve options: All, Pristine, Major, Common, Low, Depleted (all localized)
        reserve_options = [
            t('ring_finder.all_reserves'),
            t('ring_finder.reserve_pristine'),
            t('ring_finder.reserve_major'),
            t('ring_finder.reserve_common'),
            t('ring_finder.reserve_low'),
            t('ring_finder.reserve_depleted')
        ]
        self.reserve_combo['values'] = tuple(reserve_options)
        self.reserve_combo.grid(row=2, column=1, sticky="w", padx=5, pady=5)
        self.reserve_combo.bind('<<ComboboxSelected>>', self._save_filter_settings)
        self.reserve_combo.bind('<<ComboboxSelected>>', lambda e: e.widget.selection_clear(), add='+')
        ToolTip(self.reserve_combo, t('ring_finder.tooltip_reserve'))
        
        # Material filter (new - specific materials) - dynamically populated from database
        ttk.Label(search_frame, text=t('ring_finder.mineral')).grid(row=3, column=0, sticky="w", padx=5, pady=5)
        self.specific_material_var = tk.StringVar(value=t('ring_finder.all_minerals'))
        self.specific_material_combo = ttk.Combobox(search_frame, textvariable=self.specific_material_var, width=16, state="readonly")
        
        # Get materials from database and sort alphabetically (localized display)
        available_materials = self._get_available_materials()
        self.specific_material_combo['values'] = available_materials
        self.specific_material_combo.grid(row=3, column=1, sticky="w", padx=5, pady=5)
        
        # Add tooltips for the filters
        ToolTip(self.material_combo, t('ring_finder.tooltip_ring_type'))
        ToolTip(self.specific_material_combo, t('ring_finder.tooltip_mineral'))

        # Configure grid weights to ensure all rows are visible
        search_frame.grid_rowconfigure(0, weight=0)  # Reference System
        search_frame.grid_rowconfigure(1, weight=0)  # Ring Type
        search_frame.grid_rowconfigure(2, weight=0)  # Reserve
        search_frame.grid_rowconfigure(3, weight=0)  # Mineral
        search_frame.grid_rowconfigure(4, weight=0)  # PowerPlay + Unvisited/Data Source

        # Power/Power State sit in the same grid columns as Mineral above them
        # (row=4, column=0/1) so alignment holds at any UI scale, instead of
        # relying on a fixed pack() padx offset tuned for one font size.
        from system_finder_api import POWER_FILTER_OPTIONS, PP_STATE_OPTIONS

        ttk.Label(search_frame, text=t('ring_finder.pp_power') + ":").grid(row=4, column=0, sticky="nw", padx=5, pady=5)
        self.pp_power_var = tk.StringVar(value='Any')
        self.pp_power_combo = ttk.Combobox(search_frame, textvariable=self.pp_power_var, values=POWER_FILTER_OPTIONS, width=22, state="readonly")
        self.pp_power_combo.grid(row=4, column=1, sticky="nw", padx=5, pady=5)
        self.pp_power_combo.bind('<<ComboboxSelected>>', self._on_pp_power_changed)
        self.pp_power_combo.bind('<<ComboboxSelected>>', lambda e: e.widget.selection_clear(), add='+')
        ToolTip(self.pp_power_combo, t('ring_finder.pp_power_tooltip'))

        # Remaining controls for this row (Power State, Reset, status labels)
        row3_container = tk.Frame(search_frame, bg=_cb_bg)
        row3_container.grid(row=4, column=2, columnspan=5, sticky="new", padx=5, pady=2)

        # --- Inner row 1: Power State + Reset ---
        pp_inner_row = tk.Frame(row3_container, bg=_cb_bg)
        pp_inner_row.pack(side="top", fill="x", pady=(0, 2))

        ttk.Label(pp_inner_row, text=t('ring_finder.pp_state') + ":").pack(side="left", padx=(0, 5))
        self.pp_state_var = tk.StringVar(value='Any')
        self.pp_state_combo = ttk.Combobox(pp_inner_row, textvariable=self.pp_state_var, values=PP_STATE_OPTIONS, width=18, state="readonly")
        self.pp_state_combo.pack(side="left", padx=(5, 0))
        self.pp_state_combo.bind('<<ComboboxSelected>>', self._on_pp_state_changed)
        self.pp_state_combo.bind('<<ComboboxSelected>>', lambda e: e.widget.selection_clear(), add='+')
        ToolTip(self.pp_state_combo, t('ring_finder.pp_state_tooltip'))

        reset_btn_fg = "#ff8c00" if _cb_theme == "elite_orange" else "#ffffff"
        reset_btn_active_fg = "#ffa500" if _cb_theme == "elite_orange" else "#ffffff"
        if _modern_form:
            # Created first so it sits just before Reset Filters; its label is set once the filters exist
            self._more_btn = self._rf_button(self._rf_actions, text=t('ring_finder.more_filters'),
                                             command=self._toggle_more_filters)
        reset_btn = self._rf_button(self._rf_actions if _modern_form else pp_inner_row, text=t('ring_finder.reset_filters'),
                             command=lambda: self._reset_filters(reset_powerplay=True),
                             bg="#3a3a3a", fg=reset_btn_fg,
                             activebackground="#4a4a4a", activeforeground=reset_btn_active_fg,
                             relief="raised", bd=1, cursor="hand2",
                             padx=15, pady=2, font=scaled_font(8, "normal"))
        reset_btn.pack(side="left", padx=(15, 0))
        ToolTip(reset_btn, t('ring_finder.reset_filters_tooltip'))

        # --- Row 2: Unvisited Only + Favourites Only + Data Source ---
        # Gridded directly in search_frame (not row3_container) so it starts
        # flush at column 0, aligned under "Power:" instead of under Power State.
        search_frame.grid_rowconfigure(5, weight=0)  # Unvisited/Favourites/Data Source
        misc_inner_row = tk.Frame(search_frame, bg=_cb_bg)
        misc_inner_row.grid(row=5, column=0, columnspan=7, sticky="ew", padx=5, pady=(2, 5))

        if _cb_theme == "elite_orange":
            unvisited_fg = "#FF8C00"
        else:
            unvisited_fg = "#FFFFFF"

        _flag_parent = self._rf_flags if _modern_form else misc_inner_row
        ttk.Label(_flag_parent, text=t('ring_finder.unvisited_only') + ":", foreground=unvisited_fg).pack(side="left")
        self.unvisited_only_var = tk.BooleanVar(value=False)
        self.unvisited_only_cb = ThemedCheckbutton(_flag_parent,
                                                variable=self.unvisited_only_var,
                                                command=self._save_filter_settings,
                                                bg=_cb_bg,
                                                activebackground="#2e2e2e",
                                                selectcolor=_cb_select, relief="flat")
        self.unvisited_only_cb.pack(side="left", padx=(5, 30))
        ToolTip(self.unvisited_only_cb, t('ring_finder.tooltip_unvisited'))

        ttk.Label(_flag_parent, text=t('ring_finder.favourites_only') + ":", foreground=unvisited_fg).pack(side="left")
        self.favourites_only_var = tk.BooleanVar(value=False)
        self.favourites_only_cb = ThemedCheckbutton(_flag_parent,
                                                variable=self.favourites_only_var,
                                                command=self._on_favourites_only_changed,
                                                bg=_cb_bg,
                                                activebackground="#2e2e2e",
                                                selectcolor=_cb_select, relief="flat")
        self.favourites_only_cb.pack(side="left", padx=(5, 30))
        ToolTip(self.favourites_only_cb, t('ring_finder.tooltip_favourites'))

        ttk.Label(_flag_parent, text=t('ring_finder.mined_only') + ":", foreground=unvisited_fg).pack(side="left")
        self.mined_only_var = tk.BooleanVar(value=False)
        self.mined_only_cb = ThemedCheckbutton(_flag_parent,
                                               variable=self.mined_only_var,
                                               command=self._on_mined_only_changed,
                                               bg=_cb_bg,
                                               activebackground="#2e2e2e",
                                               selectcolor=_cb_select, relief="flat")
        self.mined_only_cb.pack(side="left", padx=(5, 30))
        ToolTip(self.mined_only_cb, t('ring_finder.tooltip_mined_only'))

        # Max Distance stacks directly above Max Results (same column) like before
        right_filters_frame_row1 = ttk.Frame(search_frame)
        _filters_row_padx = 22  # flat, for measurement
        right_filters_frame_row1.grid(row=1, column=2, columnspan=2, sticky="w", padx=(_filters_row_padx, 0))

        right_filters_frame_row2 = ttk.Frame(search_frame)
        right_filters_frame_row2.grid(row=2, column=2, columnspan=2, sticky="w", padx=(_filters_row_padx, 0))

        # Distance filter (now a dropdown) - fixed pixel-width label so it doesn't
        # snap to different widths than the row above at odd UI scale percentages
        _dist_parent = self._rf_dist if _modern_form else right_filters_frame_row1
        _distance_label_frame = tk.Frame(_dist_parent, width=scaled_px(120), height=scaled_px(24), bg=_sh_bg)
        _distance_label_frame.pack(side="left", padx=(0, 5))
        _distance_label_frame.pack_propagate(bool(_modern_form))
        ttk.Label(_distance_label_frame, text=t('ring_finder.max_distance') + ":", anchor="e", font=scaled_font(9)).pack(side="right", fill="y")
        self.distance_var = tk.StringVar(value="50")
        _distance_combo_frame = tk.Frame(_dist_parent, width=scaled_px(70), height=scaled_px(24), bg=_sh_bg)
        _distance_combo_frame.pack(side="left")
        _distance_combo_frame.pack_propagate(False)
        self.distance_combo = ttk.Combobox(_distance_combo_frame, textvariable=self.distance_var, state="readonly", font=scaled_font(9))
        self.distance_combo['values'] = ("10", "20", "30", "50", "100", "150", "200")
        self.distance_combo.pack(side="left", fill="both", expand=True)
        self.distance_combo.bind('<<ComboboxSelected>>', lambda e: e.widget.selection_clear(), add='+')

        # Overlaps/RES/Ring Search checkboxes sit to the right of Max Distance.
        # Spacer's width is set after layout (below) so Overlaps Only lines up
        # under Auto-Search regardless of button text width / UI scale.
        _overlaps_align_spacer = tk.Frame(right_filters_frame_row1, width=1, height=1, bg=_cb_bg)
        _overlaps_align_spacer.pack(side="left")
        _overlaps_align_spacer.pack_propagate(False)

        self.overlaps_only_var = tk.BooleanVar(value=False)
        self.overlaps_only_cb = ThemedCheckbutton(right_filters_frame_row1, text=t('ring_finder.overlaps_only'),
                                               variable=self.overlaps_only_var,
                                               command=self._on_overlaps_only_changed,
                                               bg=_cb_bg, fg="#e0e0e0",
                                               activebackground="#2e2e2e", activeforeground="#ffffff",
                                               selectcolor=_cb_select, relief="flat",
                                               font=scaled_font(9))
        self.overlaps_only_cb.pack(side="left", padx=(scaled_px(4), 0))
        ToolTip(self.overlaps_only_cb, t('ring_finder.tooltip_overlaps'))

        # RES Only checkbox - filters to show only RES site entries
        self.res_only_var = tk.BooleanVar(value=False)
        self.res_only_cb = ThemedCheckbutton(right_filters_frame_row1, text=t('ring_finder.res_only'),
                                          variable=self.res_only_var,
                                          command=self._on_res_only_changed,
                                          bg=_cb_bg, fg="#e0e0e0",
                                          activebackground="#2e2e2e", activeforeground="#ffffff",
                                          selectcolor=_cb_select, relief="flat",
                                          font=scaled_font(9))
        self.res_only_cb.pack(side="left", padx=(8, 0))
        ToolTip(self.res_only_cb, t('ring_finder.tooltip_res'))

        # Ring Type Only checkbox - searches for ring types regardless of hotspot data (Spansh only)
        self.ring_type_only_var = tk.BooleanVar(value=False)
        self.ring_type_only_cb = ThemedCheckbutton(right_filters_frame_row1, text=t('ring_finder.ring_search_spansh'),
                                                 variable=self.ring_type_only_var,
                                                 command=self._on_ring_type_only_changed,
                                                 bg=_cb_bg, fg="#e0e0e0",
                                                 activebackground="#2e2e2e", activeforeground="#ffffff",
                                                 selectcolor=_cb_select, relief="flat",
                                                 font=scaled_font(9))
        self.ring_type_only_cb.pack(side="left", padx=(8, 0))
        ToolTip(self.ring_type_only_cb, t('ring_finder.ring_search_spansh_tooltip'))
        
        # Initialize Ring Type Only state based on current ring type selection
        self._on_ring_type_changed()

        # Align Overlaps Only under Auto-Search (and RES Only under Auto-Switch
        # Tabs) by sizing the spacer to the actual rendered gap between the two
        # rows, rather than a hardcoded padx - button/checkbox widths vary with
        # UI scale and don't scale at the same rate as the fixed-width combos.
        def _align_overlaps_row():
            search_frame.update_idletasks()
            target_x = buttons_frame.winfo_x() + self.auto_options_btn.winfo_x()
            current_x = right_filters_frame_row1.winfo_x() + _overlaps_align_spacer.winfo_x()
            # Checkbutton indicator/border offsets differ slightly between the
            # two rows' widgets, so nudge left a hair to line up the ticked boxes.
            gap = target_x - current_x - scaled_px(3)
            if gap > 0:
                _overlaps_align_spacer.configure(width=gap)
        if not _modern_form:
            self.parent.after_idle(_align_overlaps_row)

        # Max Results filter - fixed pixel-width label to match Max Distance above
        _max_results_label_frame = tk.Frame(right_filters_frame_row2, width=scaled_px(120), height=scaled_px(24), bg=_sh_bg)
        _max_results_label_frame.pack(side="left", padx=(0, 5))
        _max_results_label_frame.pack_propagate(False)
        ttk.Label(_max_results_label_frame, text=t('ring_finder.max_results') + ":", anchor="e", font=scaled_font(9)).pack(side="right", fill="y")
        self.max_results_var = tk.StringVar(value="100")
        _max_results_combo_frame = tk.Frame(right_filters_frame_row2, width=scaled_px(70), height=scaled_px(24), bg=_sh_bg)
        _max_results_combo_frame.pack(side="left", padx=(0, 10))
        _max_results_combo_frame.pack_propagate(False)
        self.max_results_combo = ttk.Combobox(_max_results_combo_frame, textvariable=self.max_results_var, state="readonly", font=scaled_font(9))
        self.max_results_combo['values'] = ("10", "20", "30", "50", "100", "200")
        self.max_results_combo.pack(side="left", fill="both", expand=True)
        self.max_results_combo.bind('<<ComboboxSelected>>', lambda e: e.widget.selection_clear(), add='+')
        
        # Min Hotspots filter (only active for specific materials) - in sub-frame
        ttk.Label(right_filters_frame_row2, text=t('ring_finder.min_hotspots') + ":", width=12, anchor="e").pack(side="left", padx=(0, 5))
        self.min_hotspots_var = tk.IntVar(value=1)  # Changed to IntVar for spinbox
        # Determine spinbox text color based on theme
        _spinbox_fg = "#ff8c00" if _cb_theme == "elite_orange" else "#ffffff"
        self.min_hotspots_spinbox = Stepper(right_filters_frame_row2, 1, 20, self.min_hotspots_var, bg=_cb_bg,
                                            fg=_spinbox_fg, font=scaled_font(9), scale=scaled_px(100) / 100,
                                            accent=slider_colors(_cb_theme)["accent"])
        self.min_hotspots_spinbox.pack(side="left")
        self.min_hotspots_spinbox.configure(state="disabled")  # enabled when a specific mineral is chosen
        ToolTip(self.min_hotspots_spinbox.entry, t('tooltips.min_hotspots'))
        
        # NOW bind material selection to enable/disable min hotspots filter (after spinbox exists!)
        self.specific_material_combo.bind('<<ComboboxSelected>>', self._on_material_changed)
        self.specific_material_combo.bind('<<ComboboxSelected>>', lambda e: e.widget.selection_clear(), add='+')
        
        # Data Source selection — second inner row of row3_container
        ttk.Label(misc_inner_row, text=t('ring_finder.data_source'), font=scaled_font(9, "bold")).pack(side="left", padx=(8, 10))

        # Frame for radio buttons
        source_frame = tk.Frame(misc_inner_row, bg=_cb_bg)
        source_frame.pack(side="left")
        
        self.data_source_var = tk.StringVar(value="database")  # Default: database (faster startup)
        
        # Radio button styling
        rb_style = {"bg": _cb_bg, "fg": "#e0e0e0", "activebackground": "#2e2e2e", 
                    "activeforeground": "#ffffff", "selectcolor": _cb_select, 
                    "relief": "flat", "font": scaled_font(9)}
        
        # Database radio button - white for dark theme, orange for orange theme
        rb_style_db = rb_style.copy()
        if _cb_theme == "elite_orange":
            rb_style_db["fg"] = "#FF8C00"  # Orange color for Database (orange theme)
        else:
            rb_style_db["fg"] = "#FFFFFF"  # White color for Database (dark theme)
        
        # Spansh radio button with cyan color (works for both themes)
        rb_style_spansh = rb_style.copy()
        rb_style_spansh["fg"] = "#00CED1"  # Cyan color for Spansh
        
        self.data_source_db_rb = ThemedRadiobutton(source_frame, text=t('ring_finder.data_source_database'), variable=self.data_source_var, 
                      value="database", command=self._on_data_source_changed, **rb_style_db)
        self.data_source_db_rb.pack(side="left", padx=(0, 15))
        
        self.data_source_spansh_rb = ThemedRadiobutton(source_frame, text=t('ring_finder.data_source_spansh'), variable=self.data_source_var, 
                      value="spansh", command=self._on_data_source_changed, **rb_style_spansh)
        self.data_source_spansh_rb.pack(side="left", padx=(0, 15))
        
        self.auto_save_var = tk.BooleanVar(value=False)
        self.auto_save_cb = ThemedCheckbutton(source_frame, text=t('ring_finder.auto_save'), variable=self.auto_save_var,
                      command=self._save_filter_settings, **rb_style)
        self.auto_save_cb.pack(side="left", padx=(0, 15))
        self.auto_save_cb.configure(state="disabled")  # enabled by _on_data_source_changed for Spansh/Both
        ToolTip(self.auto_save_cb, t('ring_finder.auto_save_tooltip'))

        self.data_source_both_rb = ThemedRadiobutton(source_frame, text=t('ring_finder.data_source_both'), variable=self.data_source_var,
                      value="both", command=self._on_data_source_changed, **rb_style)
        self.data_source_both_rb.pack(side="left", padx=(0, 15))

        self.spansh_pp_var = tk.BooleanVar(value=False)
        self._spansh_pp_stashed = False
        self.spansh_pp_cb = ThemedCheckbutton(source_frame, text=t('ring_finder.spansh_pp_lookup'), variable=self.spansh_pp_var,
                      command=self._save_filter_settings, **rb_style)
        self.spansh_pp_cb.pack(side="left")
        ToolTip(self.spansh_pp_cb, t('ring_finder.spansh_pp_lookup_tooltip'))
        
        # Tooltips for data sources
        for _rb in (self.data_source_db_rb, self.data_source_spansh_rb, self.data_source_both_rb):
            ToolTip(_rb, t('ring_finder.data_source_tooltip'))

        # Second mineral: beside Mineral in Classic, its own row below Mineral in Modern
        self._rf_second = tk.Frame(search_frame, bg=_cb_bg)
        self._rf_second.grid(row=3, column=2, columnspan=5, sticky="w", padx=5, pady=5)
        self._second_mineral_lbl = ttk.Label(self._rf_second, text=t('ring_finder.second_mineral'))
        self._second_mineral_lbl.pack(side="left", padx=(0, 5))
        self.second_material_var = tk.StringVar(value=t('ring_finder.second_mineral_none'))
        self.second_material_combo = ttk.Combobox(self._rf_second, textvariable=self.second_material_var,
                                                  width=16, state="readonly")
        self.second_material_combo.pack(side="left", padx=(0, 14))
        self.second_material_combo.bind('<<ComboboxSelected>>', lambda e: e.widget.selection_clear(), add='+')
        self.second_scope_var = tk.StringVar(value="system")
        self.same_system_rb = ThemedRadiobutton(self._rf_second, text=t('ring_finder.same_system'),
                                                variable=self.second_scope_var, value="system",
                                                command=self._save_filter_settings, **rb_style)
        self.same_system_rb.pack(side="left", padx=(0, 15))
        self.same_ring_rb = ThemedRadiobutton(self._rf_second, text=t('ring_finder.same_ring'),
                                              variable=self.second_scope_var, value="ring",
                                              command=self._save_filter_settings, **rb_style)
        self.same_ring_rb.pack(side="left")
        self.second_material_var.trace_add('write', self._update_second_mineral_state)
        self.second_material_var.trace_add('write', lambda *_: self._save_filter_settings())
        self.specific_material_var.trace_add('write', self._update_second_mineral_state)
        for _var in (self.overlaps_only_var, self.res_only_var, self.ring_type_only_var):
            _var.trace_add('write', self._update_second_mineral_state)
        self._update_second_mineral_state()

        # Start Spansh and EDDN status checks after a short delay
        self.parent.after(1000, self._check_spansh_status)
        self.parent.after(1200, self._check_eddn_status)
        
        # Confirmed hotspots only checkbox - DISABLED FOR TESTING
        # try:
        #     self.confirmed_only_var = tk.BooleanVar(value=False)
        #     self.confirmed_checkbox = ThemedCheckbutton(search_frame, 
        #                                       text="Confirmed hotspots only",
        #                                       variable=self.confirmed_only_var,
        #                                       fg="#cccccc", bg="#1e1e1e", 
        #                                       selectcolor="#333333",
        #                                       activeforeground="#ffffff",
        #                                       activebackground="#1e1e1e")
        #     self.confirmed_checkbox.grid(row=3, column=0, columnspan=2, sticky="w", padx=5, pady=5)
        #     ToolTip(self.confirmed_checkbox, "Show only rings with confirmed mining hotspots\n(automatically enabled when material filter is used)")
        # except Exception as e:
        #     print(f"Error creating confirmed hotspots checkbox: {e}")
        #     # Create fallback variables
        self.confirmed_only_var = tk.BooleanVar(value=False)
        self.confirmed_checkbox = None
        
        # Initialize checkbox state based on default material selection (with error handling)
        try:
            self._on_material_changed()  # Use the unified callback
        except Exception as e:
            log.warning(f"Warning: Failed to initialize material change handler: {e}")
        
        # Add tooltip for distance limitation
        ToolTip(self.distance_combo, t('tooltips.max_distance'))

        if _modern_form:
            self._build_modern_search_layout(
                search_frame,
                ring_lbl=search_frame.grid_slaves(row=1, column=0)[0],
                reserve_lbl=search_frame.grid_slaves(row=2, column=0)[0],
                mineral_lbl=search_frame.grid_slaves(row=3, column=0)[0],
                power_lbl=search_frame.grid_slaves(row=4, column=0)[0],
                row3=row3_container, rf1=right_filters_frame_row1, rf2=right_filters_frame_row2,
                misc=misc_inner_row)
        
        # Results section with help text in header
        results_header = ttk.Frame(self.scrollable_frame)
        results_header.pack(fill="x", padx=(10, 15), pady=(10, 0))
        
        ttk.Label(results_header, text=t('ring_finder.search_results'), font=scaled_font(9, "bold")).pack(side="left")
        results_info = ttk.Label(results_header, text="\u24d8", foreground=modern_color("#8A94A3"),
                                 cursor="hand2", font=scaled_font(10))
        results_info.pack(side="left", padx=(6, 2))
        ToolTip(results_info, t('ring_finder.right_click_help'))
        from ui.segmented_selector import SegmentedSelector, view_switch_style
        self._results_view_var = tk.StringVar(value='hotspots')
        results_view_switch = SegmentedSelector(
            results_header,
            [('hotspots', t('ring_finder.view_hotspots')), ('best_prices', t('ring_finder.view_best_prices')),
             ('best_mining', t('ring_finder.view_where_to_mine')),
             ('acquisition', t('ring_finder.view_acquisition')),
             ('merit_miner', t('ring_finder.view_merit_miner'))],
            self._results_view_var, bg=_cb_bg, **view_switch_style(_cb_theme, scaled_font, scaled_px),
            scale=scaled_px(100) / 100, gap=scaled_px(4))
        results_view_switch.pack(side="left", padx=(10, 0))
        from ui.tooltip import add_segment_tooltips
        add_segment_tooltips(results_view_switch, {
            'hotspots': t('ring_finder.view_hotspots_tooltip'),
            'best_prices': t('ring_finder.view_best_prices_tooltip'),
            'best_mining': t('ring_finder.view_where_to_mine_tooltip'),
            'acquisition': t('ring_finder.view_acquisition_tooltip'),
            'merit_miner': t('ring_finder.view_merit_miner_tooltip')})
        # Runs after the switch's own click handler has set the view
        results_view_switch.bind('<Button-1>', lambda e: self._on_results_view_click(), add='+')
        # Modern: status text, More filters and Columns get their own row under the view switch
        tools_row = results_header
        self._results_header = results_header
        self._results_tools_row = None
        if _modern_form:
            tools_row = ttk.Frame(self.scrollable_frame)
            tools_row.pack(fill="x", padx=(10, 15), pady=(6, 0))
            self._results_tools_row = tools_row  # only shown with the Hotspots view
        # The other views put their Columns button in their own control row
        self._columns_btn = self._cv_add_columns_button(tools_row, 'ring_finder')
        if _modern_form:
            self._results_status_label = ttk.Label(tools_row, textvariable=self.status_var, font=scaled_font(9, "bold"),
                                                   foreground=modern_color("#E6EAF0"))
            self._results_status_label.pack(side="left")

        results_frame = ttk.Frame(self.scrollable_frame)
        results_frame.pack(fill="both", expand=True, padx=10, pady=(2, 2))
        
        # Create frame for treeview with scrollbars
        tree_frame = ttk.Frame(results_frame, relief="solid", borderwidth=1)
        tree_frame.pack(fill="both", expand=True, padx=5, pady=(5, 2))
        self._hotspots_tree_frame = tree_frame
        
        # Configure RingFinder Treeview style based on theme
        from config import load_theme, scaled_px
        current_theme = load_theme()
        style = ttk.Style()
        
        if current_theme == "elite_orange":
            tree_bg = "#1e1e1e"
            tree_fg = "#ff8c00"
            header_bg = "#1a1a1a"
            selection_bg = "#ff6600"
            selection_fg = "#000000"
        elif current_theme in ("modern", "modern_slate", "modern_orange"):
            tree_bg = modern_color("#1D2228")
            tree_fg = modern_color("#E6EAF0")
            header_bg = modern_color("#14171B")
            selection_bg = modern_color("#4A3520")
            selection_fg = "#FFFFFF"
        else:
            tree_bg = "#1e1e1e"
            tree_fg = "#e6e6e6"
            header_bg = "#2a2a2a"
            selection_bg = "#0078d7"
            selection_fg = "#ffffff"
        
        # Main treeview styling
        style.configure("RingFinder.Treeview",
                       rowheight=scaled_px(25),
                       borderwidth=1,
                       relief="solid",
                       bordercolor="#333333",
                       background=tree_bg,
                       foreground=tree_fg,
                       fieldbackground=tree_bg,
                       font=scaled_font(9))

        # Column header styling with borders
        style.configure("RingFinder.Treeview.Heading",
                       borderwidth=1,
                       relief="groove",
                       background=header_bg,
                       foreground=tree_fg,
                       padding=[5, 5],
                       anchor="w",
                       font=scaled_font(9, "bold"))
        
        # Row selection styling
        style.map("RingFinder.Treeview",
                 background=[('selected', selection_bg)],
                 foreground=[('selected', selection_fg)])

        # Disable the dotted keyboard-focus indicator ttk draws on the last-clicked cell
        style.configure("RingFinder.Treeview", focuscolor=style.lookup("RingFinder.Treeview", "background"))
        
        # Combobox styling for orange theme - make arrow button visible
        if current_theme == "elite_orange":
            style.configure("TCombobox",
                           fieldbackground="#1e1e1e",
                           background="#4a3000",  # Dark orange for dropdown button
                           foreground="#ff8c00",
                           arrowcolor="#ff8c00")
            style.map("TCombobox",
                     fieldbackground=[('disabled', '#1e1e1e'), ('readonly', '#1e1e1e')],
                     background=[('disabled', '#2a2a2a'), ('readonly', '#4a3000')],
                     foreground=[('disabled', '#666666'), ('readonly', '#ff8c00')],
                     arrowcolor=[('disabled', '#666666'), ('readonly', '#ff8c00')])
            
            # Spinbox styling for orange theme - make arrow buttons visible
            style.configure("TSpinbox",
                           fieldbackground="#1e1e1e",
                           background="#4a3000",  # Dark orange for arrow buttons
                           foreground="#ff8c00",
                           arrowcolor="#ff8c00")
            style.map("TSpinbox",
                     fieldbackground=[('readonly', '#1e1e1e')],
                     background=[('readonly', '#4a3000')],
                     foreground=[('readonly', '#ff8c00')],
                     arrowcolor=[('readonly', '#ff8c00')])
        
        # Results treeview with enhanced columns including source
        columns = ("Distance", "LS", "System", "Planet/Ring", "Sol Dist", "Visits", "Ring Type", "Reserve", "Hotspots", "Overlap", "RES Site", "PowerPlay", "Source", "Favourite", "Last Mined", "Comment", "Density", "_spacer")
        self.results_tree = StripedTreeview(tree_frame, columns=columns, show="headings", style="RingFinder.Treeview", selectmode='extended')
        self.results_tree.stripe_group = self._results_stripe_group
        
        # Track column visibility and default widths
        self.column_default_widths = {
            "Distance": 60,
            "LS": 80,
            "System": 170,
            "Sol Dist": 70,
            "Planet/Ring": 100,
            "Ring Type": 120,
            "Hotspots": 150,
            "Overlap": 80,
            "RES Site": 80,
            "Visits": 60,
            "Reserve": 110,
            "Source": 70,
            "PowerPlay": 170,
            "Favourite": 70,
            "Last Mined": 110,
            "Comment": 150,
            "Density": 100
        }
        self.column_visible = {col: True for col in columns}  # All visible by default
        
        # Set column widths - similar to EDTOOLS layout
        column_widths = self.column_default_widths
        
        # Map internal column names to localized display names
        column_display_names = {
            "Distance": t('ring_finder.col_dist'),
            "LS": t('ring_finder.col_ls'),
            "System": t('ring_finder.col_system'),
            "Sol Dist": t('ring_finder.col_sol_dist'),
            "Visits": t('ring_finder.col_visits'),
            "Planet/Ring": t('ring_finder.col_location'),
            "Ring Type": t('ring_finder.col_type'),
            "Hotspots": t('ring_finder.col_hotspots'),
            "Overlap": t('ring_finder.col_overlap'),
            "RES Site": t('ring_finder.col_res'),
            "Reserve": t('ring_finder.col_reserve'),
            "Source": t('ring_finder.col_source'),
            "PowerPlay": t('ring_finder.col_powerplay'),
            "Favourite": t('ring_finder.col_favourite'),
            "Last Mined": t('ring_finder.col_last_mined'),
            "Comment": t('ring_finder.col_comment'),
            "Density": t('ring_finder.col_density')
        }
        
        for col in columns:
            # Left-align headers - use display name if mapped, otherwise use column name
            display_name = column_display_names.get(col, col)
            self.results_tree.heading(col, text=display_name, anchor="center" if col in ("Favourite", "Visits") else "w", command=lambda c=col: self._sort_column(c, self.sort_reverse.get(c, False)))

            # Bind right-click on header to show column menu
            # Note: This binds to the entire tree, we'll check if click is on header in handler

            # Configure columns - all left-aligned for consistency
            if col == "Distance":
                self.results_tree.column(col, width=column_widths[col], minwidth=50, anchor="w", stretch=False)
            elif col == "System":
                self.results_tree.column(col, width=column_widths[col], minwidth=100, anchor="w", stretch=False)
            elif col == "Planet/Ring":
                self.results_tree.column(col, width=column_widths[col], minwidth=100, anchor="w", stretch=False)
            elif col == "Ring Type":
                self.results_tree.column(col, width=column_widths[col], minwidth=80, anchor="w", stretch=False)
            elif col == "Hotspots":
                self.results_tree.column(col, width=column_widths[col], minwidth=100, anchor="w", stretch=False)
            elif col == "Overlap":
                self.results_tree.column(col, width=column_widths[col], minwidth=60, anchor="w", stretch=False)
            elif col == "RES Site":
                self.results_tree.column(col, width=column_widths[col], minwidth=60, anchor="w", stretch=False)
            elif col == "Visits":
                self.results_tree.column(col, width=column_widths[col], minwidth=60, anchor="center", stretch=False)
            elif col == "LS":
                self.results_tree.column(col, width=column_widths[col], minwidth=60, anchor="w", stretch=False)
            elif col == "Sol Dist":
                self.results_tree.column(col, width=column_widths[col], minwidth=50, anchor="w", stretch=False)
            elif col == "Source":
                self.results_tree.column(col, width=column_widths[col], minwidth=60, anchor="w", stretch=False)
            elif col == "Reserve":
                # Reserve column - visible and showing reserve level
                self.results_tree.column(col, width=column_widths[col], minwidth=60, anchor="w", stretch=False)
            elif col == "PowerPlay":
                self.results_tree.column(col, width=column_widths.get(col, 170), minwidth=80, anchor="w", stretch=False)
            elif col == "Favourite":
                self.results_tree.column(col, width=column_widths[col], minwidth=60, anchor="center", stretch=False)
            elif col == "Last Mined":
                self.results_tree.column(col, width=column_widths[col], minwidth=80, anchor="w", stretch=False)
            elif col == "Comment":
                self.results_tree.column(col, width=column_widths[col], minwidth=60, anchor="w", stretch=False)
            elif col == "Density":
                self.results_tree.column(col, width=column_widths[col], minwidth=60, anchor="w", stretch=False)
            elif col == "_spacer":
                # Spacer column — always last, gives every real column a draggable right border
                self.results_tree.heading(col, text="", anchor="w")
                self.results_tree.column(col, width=20, minwidth=20, anchor="w", stretch=True)

        # minwidth is derived from the actual rendered header text width (at the
        # scaled heading font) rather than a fixed guess, so headers can never be
        # squeezed below what their own label needs, at any UI scale or language.
        import tkinter.font as _tkfont
        _heading_font = _tkfont.Font(font=scaled_font(9, "bold"))
        _base_widths = {col: w for col, w in self.column_default_widths.items()}
        _header_pad = scaled_px(24)  # header cell padding + sort-arrow space

        def _min_for(col_name):
            header_text = self.results_tree.heading(col_name, "text")
            text_width = _heading_font.measure(header_text) + _header_pad
            return max(text_width, scaled_px(50))

        _minwidths = {col: _min_for(col) for col in _base_widths}

        for col_name, base_width in _base_widths.items():
            anchor = self.results_tree.column(col_name, "anchor")
            self.results_tree.column(col_name, width=max(scaled_px(base_width), _minwidths[col_name]),
                                     minwidth=_minwidths[col_name], anchor=anchor, stretch=False)

        # Load saved column widths FIRST so visibility (applied next) wins for hidden cols.
        # Never let an old (pre-scale) saved width sit below the current scaled minwidth,
        # or headers get squeezed.
        try:
            from config import load_ring_finder_column_widths
            saved_widths = load_ring_finder_column_widths()
            if saved_widths:
                for col_name, width in saved_widths.items():
                    try:
                        if width > 0:
                            current_minwidth = self.results_tree.column(col_name, "minwidth")
                            self.results_tree.column(col_name, width=max(width, current_minwidth))
                    except:
                        pass
        except Exception as e:
            print(f"[DEBUG] Could not load Ring Finder column widths: {e}")

        # Setup column visibility using mixin (exclude _spacer from menu)
        visibility_columns = tuple(c for c in columns if c != "_spacer")
        self.setup_column_visibility(
            tree=self.results_tree,
            columns=visibility_columns,
            default_widths={col: max(scaled_px(w), _minwidths[col]) for col, w in self.column_default_widths.items()},
            config_key='ring_finder',
            use_displaycolumns=True,
            allow_reorder=True
        )

        # Bind column resize event to save widths
        def save_ring_finder_widths(event=None):
            try:
                from config import save_ring_finder_column_widths, load_ring_finder_column_widths
                widths = load_ring_finder_column_widths() or {}
                for col in columns:
                    try:
                        w = self.results_tree.column(col, "width")
                        if w > 0:
                            widths[col] = w
                    except:
                        pass
                save_ring_finder_column_widths(widths)
            except Exception as e:
                print(f"[DEBUG] Could not save Ring Finder column widths: {e}")
        
        self.results_tree.bind("<ButtonRelease-1>", save_ring_finder_widths)
        # Deselect when clicking empty space
        self.results_tree.bind("<Button-1>", self._deselect_on_empty_click)
        # Ctrl+A to select all results
        self.results_tree.bind("<Control-a>", self._select_all_results)
        # Double-click a row with no PP data to open Inara
        self.results_tree.bind("<Double-1>", self._on_double_click)

        from ui.cell_tooltip import attach_cell_tooltip
        attach_cell_tooltip(self.results_tree, "Comment", self._ring_comment_text)
        
        # Bind right-click on tree to show column visibility menu
        # Note: This will be replaced by the context menu binding below - we'll handle both in _show_context_menu
        
        # Configure row tags for alternating colors (theme-aware)
        if current_theme == "elite_orange":
            self.results_tree.tag_configure('oddrow', background='#1e1e1e', foreground='#ff8c00')
            self.results_tree.tag_configure('evenrow', background='#252525', foreground='#ff8c00')
            # Only color Spansh results - keep database with normal orange theme colors
            self.results_tree.tag_configure('oddrow_spansh', background='#1e1e1e', foreground='#00ddff')  # Bright cyan
            self.results_tree.tag_configure('evenrow_spansh', background='#252525', foreground='#00ddff')
        elif current_theme in ("modern", "modern_slate", "modern_orange"):
            self.results_tree.tag_configure('oddrow', background=modern_color('#1D2228'), foreground=modern_color('#E6EAF0'))
            self.results_tree.tag_configure('evenrow', background=modern_color('#232A31'), foreground=modern_color('#E6EAF0'))
            self.results_tree.tag_configure('oddrow_spansh', background=modern_color('#1D2228'), foreground='#7CC4F0')
            self.results_tree.tag_configure('evenrow_spansh', background=modern_color('#232A31'), foreground='#7CC4F0')
        else:
            self.results_tree.tag_configure('oddrow', background='#1e1e1e', foreground='#e6e6e6')
            self.results_tree.tag_configure('evenrow', background='#282828', foreground='#e6e6e6')
            # Only color Spansh results - keep database with normal theme colors
            self.results_tree.tag_configure('oddrow_spansh', background='#1e1e1e', foreground='#66ccff')  # Bright blue
            self.results_tree.tag_configure('evenrow_spansh', background='#282828', foreground='#66ccff')
        
        # Vertical scrollbar
        v_scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=self.results_tree.yview)
        self.results_tree.configure(yscrollcommand=v_scrollbar.set)
        
        # Horizontal scrollbar
        h_scrollbar = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.results_tree.xview)
        self.results_tree.configure(xscrollcommand=h_scrollbar.set)
        
        # Grid layout for treeview and scrollbars
        self.results_tree.grid(row=0, column=0, sticky="nsew")
        v_scrollbar.grid(row=0, column=1, sticky="ns")
        h_scrollbar.grid(row=1, column=0, sticky="ew")

        # Configure grid weights
        tree_frame.grid_columnconfigure(0, weight=1)
        tree_frame.grid_rowconfigure(0, weight=1)

        # "Searching new system..." overlay - shown over the results tree while an
        # auto-search jump is in flight, so stale rows from the previous system don't
        # look like the current answer. Hidden by default (raised above the tree only
        # while active), same grid cell as the tree so it covers it exactly.
        self._search_overlay = tk.Frame(tree_frame, bg=tree_bg)
        self._search_overlay_label = tk.Label(self._search_overlay, text="", bg=tree_bg, fg=tree_fg,
                                              font=scaled_font(14, "bold"))
        self._search_overlay_label.place(relx=0.5, rely=0.5, anchor="center")
        self._search_overlay.grid(row=0, column=0, sticky="nsew")
        self._search_overlay.grid_remove()
        self._search_overlay_chars = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏']
        self._search_overlay_index = 0
        self._search_overlay_active = False

        self._build_best_prices_view(results_frame, _cb_bg, _cb_select, tree_bg, tree_fg)
        self._build_acquisition_view(results_frame, _cb_bg, tree_bg, tree_fg)
        self._build_merit_miner_view(results_frame, _cb_bg, tree_bg, tree_fg)
        self._build_best_mining_view(results_frame, _cb_bg, _cb_select, tree_bg, tree_fg)
        self._results_view_var.trace_add('write', lambda *_: self._apply_results_view())
        
        # Configure style for the treeview to allow tag colors
        style = ttk.Style()
        style.map('Treeview', background=[('selected', '#4a4a4a')])  # Keep selection color
        
        # Configure tag for highlighting new entries with both background and foreground
        self.results_tree.tag_configure('new_entry', background='#4d7d4d', foreground='#ffffff')  # Light green with white text
        
        # Update database info immediately and schedule a delayed update (use parent window's after method)
        self._update_database_info()
        if hasattr(self.parent, 'after'):
            self.parent.after(100, self._update_database_info)
        
        # Store sort state
        self.sort_reverse = {}
        
        # Create context menu for results
        self._create_context_menu()
        
        # Register context menu handler with mixin (so it knows about it)
        self._original_context_menu = self._show_context_menu
        
        # Bind right-click to show context menu (mixin will intercept and route appropriately)
        # Note: Mixin already bound Button-3 in setup_column_visibility
        # self.results_tree.bind("<Button-3>", self._show_context_menu)

        def _debug_align():
            from config import load_ui_scale
            a = self.auto_options_btn.winfo_rootx() - search_frame.winfo_rootx()
            o = self.overlaps_only_cb.winfo_rootx() - search_frame.winfo_rootx()
            print(f"DEBUG ui_scale={load_ui_scale()} auto_search_x={a} overlaps_x={o} diff={o-a}")
        self.parent.after(500, _debug_align)
