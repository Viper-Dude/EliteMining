# -*- coding: utf-8 -*-
"""
Best Prices view of the Hotspots Finder: live sell prices for a system's hotspot minerals,
filled by the right-click "Best Minerals to Mine" action and by Auto Prices.
Mixed into RingFinder (ring_finder.py).
"""
import logging
import threading
import time
import tkinter as tk
from tkinter import ttk
from typing import Dict, List

from app_utils import add_plot_in_game_item
from core.constants import MENU_COLORS
from carrier_names import station_display_name
from column_visibility_helper import displayed_column
from ui.striped_treeview import StripedTreeview
from ui.theme import modern_color
from ui.themed_checkbox import ThemedCheckbutton, ThemedRadiobutton

try:
    from localization import t
except Exception:
    def t(key, **kwargs):
        return key

# Same logger name as ring_finder.py so log lines keep their source
log = logging.getLogger('ring_finder')

PRICE_CACHE_SECS = 600


def ToolTip(*args, **kwargs):
    # RingFinder.__init__ swaps ring_finder.ToolTip for the app's tooltip class, so look it up per call.
    import ring_finder
    return ring_finder.ToolTip(*args, **kwargs)


class BestMineralsMixin:
    @staticmethod
    def _rank_overlay_prices(system_name: str, results: list, in_system_only: bool) -> list:
        """(mineral, best buyer) pairs, highest price first"""
        ranked = []
        for mat, best, priced_rows in results:
            if in_system_only:
                in_system = [r for r in priced_rows if r.get('systemName', '') == system_name]
                best = max(in_system, key=lambda r: r.get('sellPrice', 0)) if in_system else None
            if best and best.get('sellPrice', 0) > 0:
                ranked.append((mat, best))
        ranked.sort(key=lambda item: item[1].get('sellPrice', 0), reverse=True)
        return ranked

    def vr_price_rows(self, system_name: str, results: list, in_system_only: bool, limit: int):
        """Heading and rows for the VR window. Each row is (mineral and price, station, system), so a long
        station name can be shortened without losing the system."""
        header_key = 'ring_finder.prices_overlay_header_in_system' if in_system_only else 'ring_finder.prices_overlay_header'
        heading = t(header_key).format(system=system_name.upper())
        ranked = [(self._format_material_for_display(mat).upper(), row)
                  for mat, row in self._rank_overlay_prices(system_name, results, in_system_only)[:limit]]
        if not ranked:
            return heading, [t('ring_finder.no_data_in_system') if in_system_only else t('ring_finder.no_data')]
        name_width = max(len(name) for name, _row in ranked)
        rows = []
        for name, row in ranked:
            system = row.get('systemName', '')
            rows.append((f"{name:<{name_width}}  {row['sellPrice']:>9,} CR  ", station_display_name(row),
                         f" ({system})" if system != system_name else ""))
        return heading, rows

    def _build_prices_overlay_text(self, system_name: str, results: list) -> str:
        """All minerals by best sell price, one line each, honouring the in-system-only setting"""
        from config import load_pp_mode
        in_system_only = load_pp_mode()
        header_key = 'ring_finder.prices_overlay_header_in_system' if in_system_only else 'ring_finder.prices_overlay_header'
        lines = [t(header_key).format(system=system_name.upper())]
        ranked = self._rank_overlay_prices(system_name, results, in_system_only)
        for mat, row in ranked:
            station = station_display_name(row)
            if row.get('systemName', '') != system_name:
                station += f" ({row.get('systemName', '')})"
            pad = self._format_pad_size(row.get('maxLandingPadSize'))
            if pad != '?':
                station += f" [{pad}]"
            if in_system_only:
                ls = row.get('distanceToArrival')
                dist_text = f"  {ls:,.0f} LS" if ls else ""
            else:
                dist = row.get('distance')
                dist_text = f"  {dist:.1f} LY" if dist is not None else ""
            demand = row.get('demand')
            demand_text = f"  {t('ring_finder.col_demand')} {demand:,}" if isinstance(demand, (int, float)) else ""
            lines.append(f"{self._format_material_for_display(mat).upper()}  {row['sellPrice']:,} CR{demand_text}  {station}{dist_text}")
        if not ranked:
            lines.append(t('ring_finder.no_data_in_system') if in_system_only else t('ring_finder.no_data'))
        return "\n".join(lines)

    def _rank_minerals_inputs(self, scope: str, system_name: str = None):
        """Work out what to price for the selected row: (system_name, fetch_materials,
        extra_candidates, mineral_ring_types), or None (status set) if nothing to rank.

        scope 'ring' = only the clicked ring's hotspot minerals; 'system' = every hotspot
        mineral known anywhere in that row's system (same scope as Auto Prices).
        system_name prices that whole system without needing a selected row."""
        if not (scope == 'system' and system_name):
            selection = self.results_tree.selection()
            if not selection:
                self.status_var.set(t('ring_finder.no_selection'))
                return None

            values = self.results_tree.item(selection[0], 'values')
            if not values or len(values) < 9:
                return None

            system_name = values[2]

        if scope == 'ring':
            ring_type = self._ring_type_rev_map.get(values[6], values[6])
            materials = self._parse_materials_from_hotspots(values[8])
            if not materials:
                self.status_var.set(t('ring_finder.no_hotspot_minerals'))
                return None

            full_materials = list(dict.fromkeys(self._expand_abbreviated_materials(m) for m in materials))

            # Non-hotspot minerals (e.g. Osmium) mineable in this one ring's type - same
            # "Also check" picker as the system-wide ranking, just scoped to the single
            # ring type already sitting in this row instead of a whole-system DB query.
            extra_candidates = [mat for mat in self.NON_HOTSPOT_RING_MINERALS.get(ring_type, [])
                                if mat not in full_materials]

            # Every mineral here (hotspot or "also check") comes from this one row's ring
            # type - so mining method lookup only ever needs to consider that single type.
            mineral_ring_types = {mat: {ring_type} for mat in full_materials + extra_candidates}
        else:
            try:
                hotspot_rows = self.user_db.get_system_hotspots(system_name)
            except Exception:
                hotspot_rows = []
            full_materials = list(dict.fromkeys(
                self._expand_abbreviated_materials(row['material_name'])
                for row in hotspot_rows if row.get('material_name')
            ))
            if not full_materials:
                self.status_var.set(t('ring_finder.no_hotspot_minerals'))
                return None

            # Ring type(s) each hotspot mineral was actually found in, in this system - a
            # mineral like Platinum can be a laser-mine in one ring type and core-only in
            # another, so mining method needs to be checked per ring type, not per mineral.
            mineral_ring_types: Dict[str, set] = {}
            for row in hotspot_rows:
                mat = row.get('material_name')
                rt = row.get('ring_type')
                if mat and rt:
                    mineral_ring_types.setdefault(self._expand_abbreviated_materials(mat), set()).add(rt)

            # Non-hotspot minerals (e.g. Osmium) mineable somewhere in this system, based on
            # its known ring types - offered via the popup's "Also check" picker since
            # hotspot-based ranking can never surface them on its own.
            ring_types_present = {row['ring_type'] for row in hotspot_rows if row.get('ring_type')}
            extra_candidates = sorted(dict.fromkeys(
                mat for ring_type in ring_types_present
                for mat in self.NON_HOTSPOT_RING_MINERALS.get(ring_type, [])
                if mat not in full_materials
            ))
            for mat in extra_candidates:
                mineral_ring_types[mat] = {rt for rt in ring_types_present
                                            if mat in self.NON_HOTSPOT_RING_MINERALS.get(rt, [])}

        # Minerals the user previously ticked in "Also check" (e.g. always wants Osmium
        # tracked) - fetch them upfront alongside the hotspot minerals, so they're
        # already in the ranked table without having to reopen the picker every time.
        try:
            from config import load_also_check_minerals
            always_check = set(load_also_check_minerals())
        except Exception:
            always_check = set()
        preselected_extras = [mat for mat in extra_candidates if mat in always_check]
        return system_name, full_materials + preselected_extras, extra_candidates, mineral_ring_types

    def _price_cache(self) -> dict:
        """{(system, mineral): (time fetched, priced rows)}, in memory only"""
        return self.__dict__.setdefault('_bp_price_cache', {})

    def _cached_price_rows(self, system_name: str, mat: str):
        entry = self._price_cache().get((system_name, mat))
        if entry and time.monotonic() - entry[0] < PRICE_CACHE_SECS:
            return entry[1]
        return None

    def _buyer_rows(self, system_name: str, mat: str, force: bool = False) -> list:
        """Priced buyers for one mineral, searched again only when forced or older than
        PRICE_CACHE_SECS. "No buyers" is kept too; a failed search raises and is not."""
        # A second caller for the same mineral waits for the search already running
        lock = self.__dict__.setdefault('_bp_price_locks', {}).setdefault((system_name, mat), threading.Lock())
        with lock:
            rows = None if force else self._cached_price_rows(system_name, mat)
            if rows is None:
                from marketplace_api import MarketplaceAPI
                # search_buyers (Ardent's /imports) - stations that buy this commodity FROM
                # the player, i.e. where a miner can actually sell it. 7-day window instead of
                # the 2-day default - Best Prices covers quieter systems than the Commodity
                # Market tab, which keeps its own tighter filter.
                rows = [r for r in MarketplaceAPI.search_buyers(mat, system_name, None, 7, False)
                        if r.get('sellPrice', 0) > 0]
                self._price_cache()[(system_name, mat)] = (time.monotonic(), rows)
        return rows

    @staticmethod
    def _rank_results(rows_by_mineral: list) -> list:
        """[(mineral, priced_rows)] -> [(mineral, best, priced_rows)] sorted by best price.
        Every priced row is kept so the "in-system only" toggle can re-rank without a search."""
        results = [(mat, max(rows, key=lambda r: r.get('sellPrice', 0)) if rows else None, rows)
                   for mat, rows in rows_by_mineral]
        results.sort(key=lambda r: r[1].get('sellPrice', 0) if r[1] else -1, reverse=True)
        return results

    def _cached_rank_results(self, system_name: str, fetch_materials: List[str]):
        """Recently searched prices if they cover every mineral, else the prefetched ones.

        Prefetched prices (from the "prefetch on jump" toggle) if they already cover
        every mineral with an actual priced hit, else None. A prefetch miss (no price
        found, e.g. the jump fetch ran before Ardent/Spansh had indexed the station)
        doesn't count as covered - the caller should do a fresh live fetch instead of
        showing that stale empty result forever."""
        recent = [(mat, self._cached_price_rows(system_name, mat)) for mat in fetch_materials]
        if all(rows is not None for _, rows in recent):
            return self._rank_results(recent)
        prefetched = getattr(self, '_prefetched_prices', {}).get(system_name)
        if prefetched is None:
            return None
        priced_materials = {mat for mat, best, _ in prefetched if best}
        if not set(fetch_materials).issubset(priced_materials):
            return None
        cached = [(mat, best, priced_rows) for mat, best, priced_rows in prefetched if mat in fetch_materials]
        cached.sort(key=lambda r: r[1].get('sellPrice', 0) if r[1] else -1, reverse=True)
        return cached

    def _fetch_mineral_prices(self, system_name: str, materials: List[str], force: bool = False):
        """Best sell price per mineral, searched concurrently; returns [(mat, best, priced_rows)]
        sorted by best price. Blocking - call from a worker thread."""
        from concurrent.futures import ThreadPoolExecutor

        rows_by_mineral = []
        # All minerals at once, same as the Auto Prices prefetch - capping it made a
        # whole-system lookup run in several slow rounds
        with ThreadPoolExecutor(max_workers=max(len(materials), 1)) as pool:
            futures = {pool.submit(self._buyer_rows, system_name, mat, force): mat for mat in materials}
            for future in futures:
                try:
                    rows = future.result()
                except Exception:
                    rows = []
                rows_by_mineral.append((futures[future], rows))
        return self._rank_results(rows_by_mineral)

    # ---------------------------------------------------------------------------------
    # Best Prices view: second view of the Hotspots Finder results area
    # ---------------------------------------------------------------------------------

    BP_COLUMNS = ("Mineral", "RingType", "Price", "Station", "Type", "Pad", "Dist", "LS", "Demand", "PowerPlay", "Updated")
    BP_DEFAULT_WIDTHS = {"Mineral": 130, "RingType": 90, "Price": 110, "Station": 280, "Type": 110,
                         "Pad": 50, "Dist": 80, "LS": 70, "Demand": 90, "PowerPlay": 200, "Updated": 90}

    def _build_best_prices_view(self, parent, bg: str, select_bg: str, tree_bg: str, tree_fg: str):
        """Build the Best Prices view (hidden) inside the results area. Filled by the
        right-click "Best Minerals to Mine" action and by Auto Prices."""
        from config import scaled_font, load_theme
        from app_utils import format_market_source
        from ui.cell_tooltip import attach_cell_tooltip
        from report_analysis import MATERIAL_TPH_THRESHOLDS

        current_theme = load_theme()
        fg = "#ff8c00" if current_theme == "elite_orange" else "#e6e6e6"

        self._bp = {
            'system': '', 'results': [], 'extra_candidates': [], 'ring_types': {}, 'pp_data': {},
            'scope': 'system', 'ring_name': '', 'busy': False, 'loading': '', 'spin': 0, 'spinning': False,
            'mineral_by_row': {}, 'system_by_row': {}, 'source_by_row': {}, 'extra_vars': {},
            'picker': None,
        }
        self._bp_req = 0
        self._bp_core_materials = {mat for mat, info in MATERIAL_TPH_THRESHOLDS.items()
                                   if info.get('is_core', False)}

        frame = ttk.Frame(parent)
        self._bp_frame = frame

        self._bp_columns_btn = self._cv_add_columns_button(self._results_header, 'rank_minerals')
        self._bp_columns_btn.pack_forget()  # shown with this view only
        filter_row = tk.Frame(frame, bg=bg)
        filter_row.pack(fill="x", padx=(0, 5), pady=(5, 4))
        # Packed from the right inside a left-aligned group, so their order reads as written
        top_row = tk.Frame(filter_row, bg=bg)
        top_row.pack(side="left")

        btn_style = self._view_button_style()
        self._bp_refresh_btn = self._rf_button(top_row, text=t('ring_finder.rank_refresh'), **btn_style,
                                               command=lambda: self._bp_reload(self._bp['scope'], True))
        self._bp_refresh_btn.pack(side="right")
        self._bp_refresh_btn.configure(state="disabled")
        # Looks like the other mineral dropdowns; clicking it opens a checklist so several
        # minerals can be ticked, instead of the list of one a real dropdown gives
        self._bp_extra_text = tk.StringVar(value=t('ring_finder.also_check_button'))
        self._bp_extra_btn = ttk.Combobox(top_row, textvariable=self._bp_extra_text, width=18, state="disabled",
                                          values=())
        self._bp_extra_btn.pack(side="right", padx=(0, 8))
        self._bp_extra_btn.bind('<Button-1>', self._bp_on_extra_click)
        self._bp_extra_btn.bind('<Down>', self._bp_on_extra_click)

        # PowerPlay mode: restrict results to stations in the priced system itself - for
        # undermining/reinforcing, that system is the only place the player can actually
        # sell. Re-ranks the already-fetched priced_rows client-side, no extra live calls.
        from config import load_pp_mode, scaled_px
        self._bp_pp_mode_var = tk.BooleanVar(value=load_pp_mode())
        ThemedCheckbutton(top_row, text=t('ring_finder.pp_mode_checkbox'), variable=self._bp_pp_mode_var,
                          command=self._bp_on_pp_toggle, bg=bg, fg=fg, activebackground=bg,
                          activeforeground=fg, selectcolor=select_bg, font=scaled_font(9)).pack(side="right", padx=(0, 12))

        # This Ring | Whole System - only shown for prices that came from a ring row
        self._bp_scope_var = tk.StringVar(value='ring')
        self._bp_scope_switch = tk.Frame(top_row, bg=bg)
        self._bp_scope_buttons = []
        for scope in ('ring', 'system'):
            button = ThemedRadiobutton(self._bp_scope_switch, text=t(f'ring_finder.rank_scope_switch_to_{scope}'),
                                       variable=self._bp_scope_var, value=scope, bg=bg, fg=fg, activebackground=bg,
                                       activeforeground=fg, selectcolor=select_bg, font=scaled_font(9))
            button.pack(side="left", padx=(0, 12))
            ToolTip(button, t(f'ring_finder.rank_scope_{scope}_tooltip'))
            self._bp_scope_buttons.append(button)
        self._bp_scope_var.trace_add('write', lambda *_: self._bp_on_scope_switch())
        # The result line sits under the table; packed first so a low window never clips it
        self._bp_scope_label = ttk.Label(frame, text="", font=scaled_font(9, "bold"))
        self._bp_scope_label.pack(side="bottom", anchor="w", padx=5, pady=(2, 0))

        tree_frame = ttk.Frame(frame, relief="solid", borderwidth=1)
        tree_frame.pack(fill="both", expand=True, padx=5, pady=(0, 2))

        columns = self.BP_COLUMNS
        tree = StripedTreeview(tree_frame, columns=columns, show="headings", selectmode="browse",
                               style="RingFinder.Treeview")
        self._bp_tree = tree
        self._bp_column_labels = {
            "Mineral": t('ring_finder.col_mineral'),
            "RingType": t('ring_finder.col_mining_method'),
            "Price": t('ring_finder.col_price'),
            "Station": t('ring_finder.col_station'),
            "Type": t('ring_finder.col_station_type'),
            "Pad": t('ring_finder.col_pad'),
            "Dist": t('ring_finder.col_dist'),
            "LS": t('ring_finder.col_ls'),
            "Demand": t('ring_finder.col_demand'),
            "PowerPlay": t('ring_finder.col_powerplay'),
            "Updated": t('ring_finder.col_updated'),
        }
        self._bp_sort_reverse = {col: False for col in columns}
        for col in columns:
            anchor = "center" if col == "Pad" else "w"
            tree.heading(col, text=self._bp_column_labels[col], anchor=anchor, command=lambda c=col: self._bp_sort(c))
            tree.column(col, width=self.BP_DEFAULT_WIDTHS[col], minwidth=40, anchor=anchor, stretch=False)

        try:
            from config import load_rank_minerals_column_widths
            for col_name, width in load_rank_minerals_column_widths().items():
                try:
                    if width > 0:
                        tree.column(col_name, width=max(width, tree.column(col_name, "minwidth")))
                except Exception:
                    pass
        except Exception:
            pass

        def save_widths(event=None):
            try:
                from config import save_rank_minerals_column_widths
                save_rank_minerals_column_widths({col: tree.column(col, "width") for col in columns})
            except Exception:
                pass
        tree.bind("<ButtonRelease-1>", save_widths, add='+')

        self.setup_column_visibility(tree=tree, columns=columns, default_widths=dict(self.BP_DEFAULT_WIDTHS),
                                     config_key='rank_minerals', use_displaycolumns=True, allow_reorder=True)
        attach_cell_tooltip(tree, "Updated", lambda item: self._bp['source_by_row'].get(item, ''))

        v_scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        h_scrollbar = ttk.Scrollbar(tree_frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=v_scrollbar.set, xscrollcommand=h_scrollbar.set)
        tree.grid(row=0, column=0, sticky="nsew")
        v_scrollbar.grid(row=0, column=1, sticky="ns")
        h_scrollbar.grid(row=1, column=0, sticky="ew")
        tree_frame.grid_columnconfigure(0, weight=1)
        tree_frame.grid_rowconfigure(0, weight=1)

        # Covers the table while prices load (spinner, like the hotspot search) and
        # holds the "no prices yet" hint before the first lookup
        self._bp_overlay = tk.Frame(tree_frame, bg=tree_bg)
        self._bp_overlay_label = tk.Label(self._bp_overlay, text="", bg=tree_bg, fg=tree_fg,
                                          justify="center", wraplength=scaled_px(600))
        self._bp_overlay_label.place(relx=0.5, rely=0.5, anchor="center")
        self._bp_overlay.grid(row=0, column=0, sticky="nsew")
        self._bp_overlay_fonts = (scaled_font(14, "bold"), scaled_font(10))
        self._bp_update_overlay()

        menu_colors = dict(bg=MENU_COLORS["bg"], fg=MENU_COLORS["fg"],
                           activebackground=MENU_COLORS["activebackground"],
                           activeforeground=MENU_COLORS["activeforeground"])
        if current_theme == "elite_orange":
            menu_colors = dict(bg="#1e1e1e", fg="#ff8c00", activebackground="#ff6600", activeforeground="#000000")
        self._bp_row_menu = tk.Menu(frame, tearoff=0, font=scaled_font(9), **menu_colors)
        self._bp_row_menu.add_command(label=t('context_menu.find_sell_station'), command=self._bp_find_sell_station)
        self._bp_row_menu.add_separator()

        def selected_system():
            sel = tree.selection()
            return self._bp['system_by_row'].get(sel[0], '') if sel else ''

        add_plot_in_game_item(self._bp_row_menu, frame.winfo_toplevel(), selected_system)
        self._bp_row_menu.add_command(label=t('context_menu.plot_route'),
                                      command=lambda: frame.winfo_toplevel().route_tab.plot_to_system(
                                          selected_system(), source_view="best_prices"))
        self._bp_row_menu.add_command(label=t('context_menu.copy_system'),
                                      command=lambda: self._bp_copy_system(tree.selection()[0]) if tree.selection() else None)
        self._bp_row_menu.add_command(label=t('context_menu.open_inara'),
                                      command=lambda: self._bp_open_url("https://inara.cz/elite/starsystem/?search={}", selected_system()))
        self._bp_row_menu.add_command(label=t('context_menu.open_edsm'),
                                      command=lambda: self._bp_open_url("https://www.edsm.net/en/system/id/0/name/{}", selected_system()))
        self._bp_row_menu.add_command(label=t('context_menu.open_spansh'),
                                      command=lambda: self._bp_open_url("https://spansh.co.uk/search/{}", selected_system()))

        tree.bind("<Button-1>", self._bp_on_click)
        tree.bind("<Double-1>", self._bp_on_double_click)
        if not hasattr(self, '_context_handlers'):
            self._context_handlers = {}
        self._context_handlers['rank_minerals'] = self._bp_on_right_click
        self._bp_format_source = format_market_source

    def _bp_new_request(self) -> int:
        """Start a new price request; results from any older request are dropped."""
        self._bp_req += 1
        return self._bp_req

    def _bp_scope_text(self) -> str:
        bp = self._bp
        if bp['busy']:
            return bp['loading']
        # With a ring the This Ring / Whole System switch is shown and already names the scope,
        # so the label stays short enough to fit beside it
        if bp['ring_name']:
            return bp['ring_name'] if bp['scope'] == 'ring' else bp['system']
        # No switch without a ring, so say what the prices cover
        return t('ring_finder.rank_scope_all_rings').format(system=bp['system']) if bp['system'] else ''

    def _bp_set_busy(self, busy: bool, system_name: str = ''):
        bp = self._bp
        bp['busy'] = busy
        if busy:
            bp['loading'] = system_name or bp['system']
        self._bp_scope_label.config(text=self._bp_scope_text())
        state = "disabled" if busy or not bp['system'] else "normal"
        self._bp_refresh_btn.configure(state=state)
        for button in self._bp_scope_buttons:
            button.configure(state=state)
        self._bp_extra_btn.configure(state="disabled" if state == "disabled" else "readonly")
        self._bp_update_overlay()
        if busy and not bp['spinning']:
            bp['spinning'] = True
            bp['spin'] = 0
            self._bp_spin()

    def _bp_update_overlay(self):
        bp = self._bp
        if bp['busy']:
            chars = self._search_overlay_chars
            text = t('ring_finder.ranking_minerals').format(system=bp['loading']) + f"\n\n{chars[bp['spin'] % len(chars)]}"
            font = self._bp_overlay_fonts[0]
        elif not bp['system']:
            text, font = bp.get('hint') or t('ring_finder.best_prices_empty'), self._bp_overlay_fonts[1]
        else:
            self._bp_overlay.grid_remove()
            return
        self._bp_overlay_label.configure(text=text, font=font)
        self._bp_overlay.grid()
        self._bp_overlay.tkraise()

    def _bp_spin(self):
        bp = self._bp
        if not bp['busy']:
            bp['spinning'] = False
            return
        bp['spin'] += 1
        self._bp_update_overlay()
        self.parent.after(100, self._bp_spin)

    def _bp_refresh_controls(self):
        bp = self._bp
        # Scope switch only makes sense when the prices came from a ring row
        if bp['ring_name']:
            if self._bp_scope_var.get() != bp['scope']:
                self._bp_scope_var.set(bp['scope'])  # bp['scope'] already matches, so no reload
            if not self._bp_scope_switch.winfo_manager():
                self._bp_scope_switch.pack(side="left", padx=(0, 10))
        else:
            self._bp_scope_switch.pack_forget()
        self._bp_set_busy(bp['busy'])

    def _bp_lookup_failed(self):
        self._bp['busy'] = False
        self._bp_refresh_controls()

    def _bp_on_scope_switch(self):
        new_scope = self._bp_scope_var.get()
        if new_scope == self._bp['scope']:
            return
        self._bp_reload(new_scope, False)
        if not self._bp['busy']:
            # Reload didn't start (e.g. no ring selected): show the scope still in use
            self._bp_scope_var.set(self._bp['scope'])

    def _show_best_prices(self, system_name: str, results: list, extra_candidates: List[str] = None,
                          mineral_ring_types: Dict[str, set] = None, scope: str = 'system', ring_name: str = '',
                          pp_data: dict = None, req: int = None, switch: bool = True):
        """Fill the Best Prices view and (optionally) switch the results area to it."""
        if req is not None and req != self._bp_req:
            return
        if not hasattr(self, '_bp_tree'):
            return
        self._bp_close_extra_picker()
        if pp_data is None:
            from system_finder_api import SystemFinderAPI
            names = list({best.get('systemName', '') for _, best, _ in results if best and best.get('systemName')} | {system_name})
            pp_data = SystemFinderAPI._batch_get_powerplay(names) if names else {}
        bp = self._bp
        bp['hint'] = ''
        bp['system'] = system_name
        bp['results'] = list(results)
        bp['extra_candidates'] = list(extra_candidates or [])
        bp['ring_types'] = dict(mineral_ring_types or {})
        bp['pp_data'] = dict(pp_data)
        bp['scope'] = scope
        bp['ring_name'] = ring_name
        bp['busy'] = False
        # The same setting is also changed from Settings and Auto Options
        from config import load_pp_mode
        self._bp_pp_mode_var.set(load_pp_mode())
        self._bp_sync_extra_vars()
        self._bp_refresh_controls()
        self._bp_populate()
        if switch:
            self._show_results_view('best_prices')

    def _bp_rows_for_mode(self, mat, best, priced_rows):
        if self._bp_pp_mode_var.get():
            in_system = [r for r in priced_rows if r.get('systemName', '') == self._bp['system']]
            return max(in_system, key=lambda r: r.get('sellPrice', 0)) if in_system else None
        return best

    def _bp_mining_method(self, mat) -> str:
        """Ring type per mineral, from the same hotspot rows the prices came from - so a
        top-priced mineral that's actually core-only in this ring doesn't get mined blind
        with a laser (e.g. Platinum is laser-mineable in Metallic but core-only in Metal
        Rich). Falls back to the static core flag when the ring type isn't known."""
        rts = self._bp['ring_types'].get(mat, set())
        by_rt = {rt: self.MINING_METHOD_BY_RING.get(mat, {}).get(rt) for rt in rts}
        by_rt = {rt: method for rt, method in by_rt.items() if method}
        if not by_rt:
            is_core = mat in self._bp_core_materials
            return t('ring_finder.mining_method_core') if is_core else t('ring_finder.mining_method_laser')

        parts = []
        for rt, method in sorted(by_rt.items()):
            rt_display = self._ring_type_map.get(rt, rt)
            if method == 'both':
                parts.append(f"{t('ring_finder.mining_method_core')}/{rt_display}")
                parts.append(f"{t('ring_finder.mining_method_laser')}/{rt_display}")
            else:
                method_display = t('ring_finder.mining_method_core') if method == 'core' else t('ring_finder.mining_method_laser')
                parts.append(f"{method_display}/{rt_display}")
        return ", ".join(parts)

    @staticmethod
    def _bp_pp_text(pp_entry: dict) -> str:
        pp_power = pp_entry.get('controlling_power', '')
        pp_state = pp_entry.get('power_state', '')
        if pp_power == '~none~':
            return pp_state or t('common.no_data')
        elif pp_power and pp_state:
            return f"{pp_power} / {pp_state}"
        elif pp_power:
            return pp_power
        elif pp_state:
            return pp_state
        return t('common.no_data')

    def _bp_populate(self):
        bp = self._bp
        tree = self._bp_tree
        tree.delete(*tree.get_children())
        bp['mineral_by_row'].clear()
        bp['system_by_row'].clear()
        bp['source_by_row'].clear()
        pp_mode = self._bp_pp_mode_var.get()
        for mat, best, priced_rows in bp['results']:
            row_best = self._bp_rows_for_mode(mat, best, priced_rows)
            if row_best and row_best.get('sellPrice', 0) > 0:
                price = f"{row_best.get('sellPrice', 0):,} CR"
                station_system = row_best.get('systemName', '')
                station = f"{station_display_name(row_best)} ({station_system})"
                station_type = self._format_station_type(row_best.get('stationType'))
                pad = self._format_pad_size(row_best.get('maxLandingPadSize'))
                demand_val = row_best.get('demand')
                demand = f"{demand_val:,}" if isinstance(demand_val, (int, float)) else "-"
                dist = f"{row_best.get('distance', 0):.1f}" if row_best.get('distance') is not None else "-"
                station_ls = row_best.get('distanceToArrival')
                ls = f"{int(station_ls):,}" if station_ls is not None else "-"
                powerplay = self._bp_pp_text(bp['pp_data'].get(station_system, {}))
                updated = self._format_data_age(row_best.get('updatedAt', ''))
            elif pp_mode:
                price = t('ring_finder.no_data_in_system')
                station_system = bp['system']
                station = station_type = pad = demand = dist = ls = updated = "-"
                powerplay = self._bp_pp_text(bp['pp_data'].get(bp['system'], {}))
            else:
                price = t('ring_finder.no_data')
                station_system = ""
                station = station_type = pad = demand = dist = ls = powerplay = updated = "-"
            row_id = tree.insert("", "end", values=(self._format_material_for_display(mat), self._bp_mining_method(mat),
                                                    price, station, station_type, pad, dist, ls, demand, powerplay, updated))
            bp['mineral_by_row'][row_id] = mat
            bp['system_by_row'][row_id] = station_system
            if row_best and row_best.get('sellPrice', 0) > 0:
                bp['source_by_row'][row_id] = self._bp_format_source(row_best)

    def _bp_on_pp_toggle(self):
        from config import save_pp_mode
        save_pp_mode(self._bp_pp_mode_var.get())
        self._bp_populate()

    def _bp_sort(self, col):
        tree = self._bp_tree
        data = [(tree.set(child, col), child) for child in tree.get_children('')]
        reverse = self._bp_sort_reverse[col]

        if col in ("Dist", "LS", "Demand", "Price"):
            def sort_key(item):
                val = item[0].replace(',', '').replace(' CR', '')
                try:
                    return float(val)
                except ValueError:
                    return float('-inf') if reverse else float('inf')
            data.sort(key=sort_key, reverse=reverse)
        else:
            data.sort(key=lambda item: item[0].lower(), reverse=reverse)

        for index, (_val, child) in enumerate(data):
            tree.move(child, '', index)

        self._bp_sort_reverse[col] = not reverse
        arrow = " ▼" if reverse else " ▲"
        for c in self.BP_COLUMNS:
            tree.heading(c, text=self._bp_column_labels[c] + (arrow if c == col else ""),
                         command=lambda c=c: self._bp_sort(c))

    # --- row actions ---------------------------------------------------------------

    def _bp_copy_system(self, row_id):
        system = self._bp['system_by_row'].get(row_id)
        if system:
            self.parent.clipboard_clear()
            self.parent.clipboard_append(system)
            self.parent.update_idletasks()
            self.status_var.set(f"Copied '{system}' to clipboard")

    @staticmethod
    def _bp_open_url(url_template, system):
        if not system:
            return
        import urllib.parse
        import webbrowser
        webbrowser.open(url_template.format(urllib.parse.quote(system)))

    def _bp_open_inara_and_fetch_pp(self, row_id, system):
        """Open Inara and fetch/store its PowerPlay data - same as the main Hotspots
        Finder table's PowerPlay-cell click (_open_inara/_fetch_pp_from_inara)."""
        self._bp_open_url("https://inara.cz/elite/starsystem/?search={}", system)

        def worker():
            from system_finder_api import SystemFinderAPI
            result = SystemFinderAPI.fetch_and_store_powerplay_from_inara(system)
            self.parent.after(0, lambda: self._bp_apply_pp_result(row_id, result))
        threading.Thread(target=worker, daemon=True).start()

    def _bp_apply_pp_result(self, row_id, result):
        tree = self._bp_tree
        if not result or not tree.exists(row_id):
            return
        vals = list(tree.item(row_id, 'values'))
        if len(vals) > 9:
            vals[9] = self._bp_pp_text(result)
            tree.item(row_id, values=vals)

    def _bp_on_click(self, event):
        self._bp_close_extra_picker()
        tree = self._bp_tree
        row_id = tree.identify_row(event.y)
        col = displayed_column(tree, tree.identify_column(event.x))
        if not row_id:
            return
        if col == "Station":
            tree.selection_set(row_id)
            self._bp_copy_system(row_id)

    def _bp_on_double_click(self, event):
        """Like the hotspot table: the Station or PowerPlay cell opens the station's system on
        Inara and refreshes its PowerPlay data."""
        tree = self._bp_tree
        if tree.identify_region(event.x, event.y) != "cell":
            return
        row_id = tree.identify_row(event.y)
        system = self._bp['system_by_row'].get(row_id, '') if row_id else ''
        if system and displayed_column(tree, tree.identify_column(event.x)) in ("Station", "PowerPlay"):
            tree.selection_set(row_id)
            self._bp_open_inara_and_fetch_pp(row_id, system)

    def _bp_on_right_click(self, event):
        tree = self._bp_tree
        row_id = tree.identify_row(event.y)
        if not row_id:
            return
        tree.selection_set(row_id)
        # Rows without a price have no station system to copy or open
        state = "normal" if self._bp['system_by_row'].get(row_id) else "disabled"
        for index in range(2, self._bp_row_menu.index("end") + 1):
            self._bp_row_menu.entryconfig(index, state=state)
        self._bp_row_menu.tk_popup(event.x_root, event.y_root)

    def _bp_find_sell_station(self):
        selection = self._bp_tree.selection()
        if not selection:
            return
        mat = self._bp['mineral_by_row'].get(selection[0])
        if mat:
            self._find_sell_station_impl(mineral_override=mat, system_override=self._bp['system'])

    # --- "+ Add Minerals" ------------------------------------------------------------

    def _bp_sync_extra_vars(self):
        # Minerals already fetched upfront (previously saved picks) show as ticked
        already_fetched = {r[0] for r in self._bp['results']}
        self._bp['extra_vars'] = {mat: tk.BooleanVar(value=mat in already_fetched)
                                  for mat in self._bp['extra_candidates']}
        self._bp_refresh_extra_label()

    def _bp_on_extra_toggle(self, mat):
        bp = self._bp
        self._bp_refresh_extra_label()
        try:
            from config import save_also_check_minerals
            save_also_check_minerals([m for m, var in bp['extra_vars'].items() if var.get()])
        except Exception:
            pass
        if bp['extra_vars'][mat].get():
            if not any(r[0] == mat for r in bp['results']):
                threading.Thread(target=self._bp_fetch_extra_mineral, args=(mat, bp['system'], self._bp_req), daemon=True).start()
        else:
            bp['results'][:] = [r for r in bp['results'] if r[0] != mat]
            self._bp_populate()

    def _bp_fetch_extra_mineral(self, mat, system_name, req):
        try:
            priced_rows = self._buyer_rows(system_name, mat)
        except Exception:
            priced_rows = []
        best = max(priced_rows, key=lambda r: r.get('sellPrice', 0)) if priced_rows else None
        self.parent.after(0, lambda: self._bp_add_extra_result(mat, best, priced_rows, req))

    def _bp_add_extra_result(self, mat, best, priced_rows, req):
        bp = self._bp
        if req != self._bp_req:
            return  # the view moved on to another system meanwhile
        if bp['extra_vars'].get(mat) and not bp['extra_vars'][mat].get():
            return  # unchecked again before the fetch finished
        bp['results'].append((mat, best, priced_rows))
        bp['results'].sort(key=lambda r: r[1].get('sellPrice', 0) if r[1] else -1, reverse=True)
        self._bp_populate()

    def _bp_on_extra_click(self, event=None):
        """Open the checklist under the Add Minerals box, or close it if it is open."""
        box = self._bp_extra_btn
        box.selection_clear()
        if str(box.cget('state')) == 'disabled':
            return "break"
        picker = self._bp.get('picker')
        if picker is not None:
            self._bp_close_extra_picker()
        else:
            self._bp_show_extra_picker()
        return "break"

    def _bp_refresh_extra_label(self):
        ticked = sum(1 for var in self._bp['extra_vars'].values() if var.get())
        text = t('ring_finder.also_check_button')
        self._bp_extra_text.set(f"{text} ({ticked})" if ticked else text)

    def _bp_show_extra_picker(self):
        """Borderless checklist under the Add Minerals box. Not a tk.Menu, whose check items
        close it on every click, so several minerals can be ticked in one go."""
        from config import scaled_font, scaled_px, load_theme
        bp = self._bp
        candidates = bp['extra_candidates']
        if not candidates:
            self.status_var.set(t('ring_finder.no_hotspot_minerals'))
            return

        theme = load_theme()
        if theme == "elite_orange":
            bg, fg = "#1e1e1e", "#ff8c00"
        else:
            bg, fg = MENU_COLORS["bg"], MENU_COLORS["fg"]

        picker = tk.Toplevel(self._bp_frame)
        picker.withdraw()
        picker.overrideredirect(True)
        # One pixel of border around the list, like a dropdown list
        picker.configure(bg=fg if theme == "elite_orange" else "#555555")

        picker_frame = tk.Frame(picker, bg=bg, padx=6, pady=6)
        picker_frame.pack(fill="both", expand=True, padx=1, pady=1)

        # Cap the list height and scroll instead of growing past the screen
        MAX_VISIBLE_ROWS = 8
        ROW_HEIGHT_PX = scaled_px(26)
        list_width = max(scaled_px(200), self._bp_extra_btn.winfo_width() - scaled_px(16))
        list_canvas = tk.Canvas(picker_frame, bg=bg, highlightthickness=0, width=list_width,
                                height=min(len(candidates), MAX_VISIBLE_ROWS) * ROW_HEIGHT_PX)
        list_canvas.pack(side="top", fill="both", expand=True)
        if len(candidates) > MAX_VISIBLE_ROWS:
            list_scrollbar = ttk.Scrollbar(picker_frame, orient="vertical", command=list_canvas.yview)
            list_scrollbar.place(in_=list_canvas, relx=1.0, rely=0, relheight=1.0, anchor="ne")
            list_canvas.configure(yscrollcommand=list_scrollbar.set)

        checklist_frame = tk.Frame(list_canvas, bg=bg)
        list_canvas.create_window((0, 0), window=checklist_frame, anchor="nw")
        for mat in candidates:
            ThemedCheckbutton(checklist_frame, text=self._format_material_for_display(mat),
                              variable=bp['extra_vars'][mat], command=lambda m=mat: self._bp_on_extra_toggle(m),
                              bg=bg, fg=fg, activebackground=bg, activeforeground=fg,
                              selectcolor=bg, font=scaled_font(9), anchor="w").pack(fill="x", anchor="w")
        checklist_frame.update_idletasks()
        list_canvas.configure(scrollregion=list_canvas.bbox("all"))

        def on_mousewheel(event):
            if len(candidates) > MAX_VISIBLE_ROWS:
                list_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        def bind_wheel(widget):
            widget.bind("<MouseWheel>", on_mousewheel, add='+')
            for child in widget.winfo_children():
                bind_wheel(child)
        bind_wheel(list_canvas)

        bp['picker'] = picker
        self._bp_place_extra_picker()
        picker.deiconify()
        picker.attributes('-topmost', True)
        picker.lift()
        # Follow the box and close on a click elsewhere, when the view is hidden or the app
        # loses focus - polled, because binding <Button-1> on the main window would need an
        # unbind that also drops the app's own handlers for that event.
        picker.after(30, self._bp_follow_extra_picker)

    def _bp_place_extra_picker(self):
        picker = self._bp.get('picker')
        try:
            btn = self._bp_extra_btn
            anchor = (btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height() + 2)
            picker.geometry(f"+{anchor[0]}+{anchor[1]}")
            self._bp['picker_anchor'] = anchor
        except Exception:
            pass

    def _bp_follow_extra_picker(self):
        picker = self._bp.get('picker')
        try:
            if picker is None or not picker.winfo_exists():
                return
            try:
                app_focused = self.parent.focus_get() is not None
            except Exception:
                app_focused = True
            if not self._bp_extra_btn.winfo_viewable() or not app_focused:
                self._bp_close_extra_picker()
                return
            if self._bp_left_button_down() and not (self._bp_pointer_over(picker)
                                                    or self._bp_pointer_over(self._bp_extra_btn)):
                self._bp_close_extra_picker()
                return
            # Re-anchor when the box moved (main window moved/resized)
            btn = self._bp_extra_btn
            if (btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height() + 2) != self._bp.get('picker_anchor'):
                self._bp_place_extra_picker()
            picker.after(30, self._bp_follow_extra_picker)
        except Exception:
            pass

    @staticmethod
    def _bp_left_button_down() -> bool:
        try:
            import ctypes
            return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
        except Exception:
            return False

    @staticmethod
    def _bp_pointer_over(widget) -> bool:
        x, y = widget.winfo_pointerxy()
        left, top = widget.winfo_rootx(), widget.winfo_rooty()
        return left <= x < left + widget.winfo_width() and top <= y < top + widget.winfo_height()

    def _bp_close_extra_picker(self):
        bp = getattr(self, '_bp', None)
        if not bp:
            return
        picker = bp.get('picker')
        bp['picker'] = None
        if picker is not None:
            try:
                if picker.winfo_exists():
                    picker.destroy()
            except Exception:
                pass

    # --- loading -------------------------------------------------------------------

    def _saved_system_spelling(self, name: str) -> str:
        """The search results' spelling of a typed system name - the hotspot lookup
        matches names exactly, capitals included."""
        wanted = name.lower()
        for item in self.results_tree.get_children():
            values = self.results_tree.item(item, 'values')
            if len(values) > 2 and str(values[2]).lower() == wanted:
                return values[2]
        return name

    def _bp_clear(self, hint: str):
        """Empty the view (no stale prices from another system) and show hint in the table."""
        self._bp_new_request()
        self._bp_close_extra_picker()
        bp = self._bp
        bp.update(system='', results=[], extra_candidates=[], ring_name='', busy=False, hint=hint)
        self._bp_populate()
        self._bp_refresh_controls()

    def _selected_ring_name(self) -> str:
        sel = self.results_tree.selection()
        values = self.results_tree.item(sel[0], 'values') if sel else ()
        return values[3] if len(values) > 3 else ''

    def _rank_minerals_for_system(self, scope: str = 'ring', system_name: str = None):
        """Right-click "Best Minerals to Mine": price the selected row and show the Best Prices
        view. system_name prices that whole system instead (Best Prices click, no row selected)."""
        inputs = self._rank_minerals_inputs(scope, system_name=system_name)
        if inputs is None:
            if system_name:
                self._bp_clear(t('ring_finder.best_prices_no_hotspots').format(system=system_name))
            return
        ring_name = '' if system_name else self._selected_ring_name()
        if ring_name:
            self._bp['ring_inputs'] = (inputs, ring_name)
        system_name, fetch_materials, extra_candidates, mineral_ring_types = inputs
        req = self._bp_new_request()

        cached_results = self._cached_rank_results(system_name, fetch_materials)
        if cached_results is not None:
            self._show_best_prices(system_name, cached_results, extra_candidates, mineral_ring_types,
                                   scope=scope, ring_name=ring_name, req=req)
            if scope == 'ring':
                self._bp_warm_system(system_name)
            return

        self._show_results_view('best_prices')
        self._bp_set_busy(True, system_name)
        threading.Thread(target=self._rank_minerals_worker,
                         args=(system_name, fetch_materials, extra_candidates, mineral_ring_types, scope, ring_name, req, False),
                         daemon=True).start()

    def _rank_minerals_worker(self, system_name: str, materials: List[str], extra_candidates: List[str],
                              mineral_ring_types: Dict[str, set], scope: str, ring_name: str, req: int, force: bool):
        """Background worker: fetch best sell price per mineral (cached unless force), then
        show them. extra_candidates are only offered in "+ Add Minerals", not fetched here."""
        from system_finder_api import SystemFinderAPI
        try:
            results = None if force else self._cached_rank_results(system_name, materials)
            if results is None:
                results = self._fetch_mineral_prices(system_name, materials, force)
            names = list({best.get('systemName', '') for _, best, _ in results if best and best.get('systemName')} | {system_name})
            pp_data = SystemFinderAPI._batch_get_powerplay(names) if names else {}
        except Exception:
            log.exception("Best Prices lookup failed for %s", system_name)
            # Otherwise the view stays on "Updating..." with its buttons disabled
            self.parent.after(0, lambda: req == self._bp_req and self._bp_lookup_failed())
            return
        self.parent.after(0, lambda: self._finish_rank_request(system_name, results, extra_candidates, mineral_ring_types,
                                                               scope, ring_name, pp_data, req))

    def _bp_warm_system(self, system_name: str):
        """After a ring's prices are shown, look up the rest of the system in the
        background so Whole System is ready when picked."""
        inputs = self._rank_minerals_inputs('system', system_name=system_name)
        if inputs:
            threading.Thread(target=self._fetch_mineral_prices, args=(system_name, inputs[1]), daemon=True).start()

    def _finish_rank_request(self, system_name, results, extra_candidates, mineral_ring_types, scope, ring_name, pp_data, req):
        if req != self._bp_req:
            return
        self._show_best_prices(system_name, results, extra_candidates, mineral_ring_types, scope=scope,
                               ring_name=ring_name, pp_data=pp_data, req=req)
        if scope == 'ring' and req == self._bp_req:
            self._bp_warm_system(system_name)

    def _bp_reload(self, new_scope: str, force: bool):
        """Scope switch / Refresh: reload the view in place. Ring scope re-reads the
        hotspot table's selected row; system scope uses the shown system."""
        bp = self._bp
        if bp['busy'] or not bp['system']:
            return
        if new_scope == 'ring':
            if self.results_tree.selection():
                inputs = self._rank_minerals_inputs('ring')
                ring_name = self._selected_ring_name()
                if inputs:
                    bp['ring_inputs'] = (inputs, ring_name)
            else:
                # A new search clears the table's selection; go back to the ring last shown
                inputs, ring_name = bp.get('ring_inputs') or (None, '')
        else:
            inputs = self._rank_minerals_inputs('system', system_name=bp['system'])
            ring_name = bp['ring_name']
        if inputs is None:
            return
        system_name, fetch_materials, new_extras, new_ring_types = inputs
        self._bp_close_extra_picker()
        req = self._bp_new_request()
        cached = None if force else self._cached_rank_results(system_name, fetch_materials)
        if cached is not None:
            self._show_best_prices(system_name, cached, new_extras, new_ring_types,
                                   scope=new_scope, ring_name=ring_name, req=req)
            return
        self._bp_set_busy(True, system_name)
        threading.Thread(target=self._rank_minerals_worker,
                         args=(system_name, fetch_materials, new_extras, new_ring_types, new_scope, ring_name, req, force),
                         daemon=True).start()

    @staticmethod
    def _view_button_style() -> dict:
        """Button colours for the results views' control rows, from the active theme
        (Modern themes draw their own rounded buttons and ignore these)."""
        from config import load_theme, scaled_font
        from ui.theme import get_theme_colors
        colors = get_theme_colors(load_theme())
        return dict(bg=colors['btn_bg'], fg=colors['btn_fg'], activebackground=colors['btn_bg_hover'],
                    activeforeground=colors['btn_fg'], relief="raised", bd=1, cursor="hand2",
                    padx=15, pady=2, font=scaled_font(8, "normal"))

    def _show_results_view(self, view: str):
        var = getattr(self, '_results_view_var', None)
        if var is not None and var.get() != view:
            var.set(view)

    def _on_results_view_click(self):
        """A click on Best Prices loads the selected hotspot row, unless that ring is already
        shown. With no row selected it only switches to the view."""
        if self._results_view_var.get() == 'acquisition':
            self._acq_on_view_click()
            return
        if self._results_view_var.get() == 'merit_miner':
            self._mm_on_view_click()
            return
        if self._results_view_var.get() == 'best_mining':
            self._bm_on_view_click()
            return
        if self._results_view_var.get() == 'surface_mining':
            self._sm_on_view_click()
            return
        bp = self._bp
        if self._results_view_var.get() != 'best_prices' or bp['busy']:
            return
        selection = self.results_tree.selection()
        if not selection:
            return
        values = self.results_tree.item(selection[0], 'values')
        if not values or len(values) < 9:
            return
        if bp['system'] == values[2] and bp['ring_name'] == values[3]:
            return
        self._rank_minerals_for_system('ring')

    def _apply_results_view(self):
        """Show the hotspot table, the Best Prices, Where to Mine, Acquisition, Merit
        Miner, Surface Mining or Nearest view, each with its own Columns button."""
        from config import scaled_px
        view = self._results_view_var.get()
        acq_frame = getattr(self, '_acq_frame', None)
        mm_frame = getattr(self, '_mm_frame', None)
        bm_frame = getattr(self, '_bm_frame', None)
        sm_frame = getattr(self, '_sm_frame', None)
        nearest_frame = getattr(self, '_nearest_frame', None)
        if ((view == 'acquisition' and acq_frame is None) or (view == 'merit_miner' and mm_frame is None)
                or (view == 'best_mining' and bm_frame is None) or (view == 'surface_mining' and sm_frame is None)
                or (view == 'nearest' and nearest_frame is None)):
            view = 'hotspots'
        # Only the shown view's Columns button and result line are packed
        columns = {name: getattr(self, attr, None) for name, attr in (
            ('hotspots', '_columns_btn'), ('best_prices', '_bp_columns_btn'),
            ('best_mining', '_bm_columns_btn'), ('acquisition', '_acq_columns_btn'),
            ('merit_miner', '_mm_columns_btn'), ('surface_mining', '_sm_columns_btn'),
            ('nearest', '_nearest_columns_btn'))}
        for button in columns.values():
            if button is not None:
                button.pack_forget()
        if columns.get(view) is not None:
            columns[view].pack(side="right", padx=(scaled_px(8), 0))
        status = getattr(self, '_results_status_label', None)
        if status is not None:
            status.pack_forget()
        if view != 'best_prices':
            self._bp_close_extra_picker()
        for frame in (self._hotspots_tree_frame, self._bp_frame, acq_frame, mm_frame, bm_frame, sm_frame, nearest_frame):
            if frame is not None:
                frame.pack_forget()
        if view == 'best_prices':
            self._bp_frame.pack(fill="both", expand=True)
        elif view == 'surface_mining':
            sm_frame.pack(fill="both", expand=True)
        elif view == 'nearest':
            nearest_frame.pack(fill="both", expand=True)
        elif view == 'acquisition':
            acq_frame.pack(fill="both", expand=True)
        elif view == 'merit_miner':
            mm_frame.pack(fill="both", expand=True)
        elif view == 'best_mining':
            bm_frame.pack(fill="both", expand=True)
        else:
            if status is not None:
                status.pack(side="bottom", anchor="w", padx=5, pady=(0, 2))
            self._hotspots_tree_frame.pack(fill="both", expand=True, padx=5, pady=(5, 2))
        if getattr(self, '_rf_search_frame', None) is not None:
            self._lock_hotspot_filters(view in ('best_mining', 'acquisition', 'merit_miner', 'surface_mining',
                                                'nearest'))

    def _lock_hotspot_filters(self, locked: bool):
        """Where to Mine, Acquisition, Merit Miner, Surface Mining and Nearest use only the Reference
        System, so the other Hotspots filters are greyed out while one of them is shown.
        Each gets back the exact state it had, because rules such as Mined Only or Ring
        Search keep some of them greyed."""
        saved = getattr(self, '_rf_locked_states', None)
        if locked == (saved is not None):
            return
        if not locked:
            self._rf_locked_states = None
            for widget, option, value in saved:
                try:
                    if widget.winfo_exists():
                        widget.configure(**{option: value})
                except tk.TclError:
                    pass
            return
        keep = {self.system_entry, self._ref_system_label, self._rf_search_buttons}
        from config import load_theme
        from ui.theme import get_theme_colors
        muted = get_theme_colors(load_theme())['btn_fg_disabled']
        states = []

        def walk(parent):
            for widget in parent.winfo_children():
                if widget in keep or isinstance(widget, tk.Toplevel):
                    continue
                if isinstance(widget, ttk.Label):
                    # A disabled ttk label gets a light background in these themes; grey its text instead
                    try:
                        states.append((widget, 'foreground', str(widget.cget('foreground'))))
                        widget.configure(foreground=muted)
                    except tk.TclError:
                        pass
                    continue
                try:
                    state = str(widget.cget('state')) or 'normal'
                except (tk.TclError, ValueError):
                    state = 'disabled'  # no state option (frames)
                if state != 'disabled':
                    try:
                        widget.configure(state='disabled')
                        states.append((widget, 'state', state))
                    except tk.TclError:
                        pass
                walk(widget)

        walk(self._rf_search_frame)
        self._rf_locked_states = states

    # --- Auto Prices -----------------------------------------------------------------

    def _schedule_auto_return(self, req: int, duration_ms: int):
        """After the Auto Prices display time, switch back to Hotspots - unless "Return to
        Hotspots" is off, the user used the app meanwhile, or other prices replaced these."""
        import time
        pending = getattr(self, '_bp_return_after', None)
        if pending is not None:
            try:
                self.parent.after_cancel(pending)
            except Exception:
                pass
        self._bp_return_after = self.parent.after(duration_ms, lambda: self._auto_return_to_hotspots(req, time.monotonic()))

    def _auto_return_to_hotspots(self, req: int, shown_at: float):
        self._bp_return_after = None
        if req != self._bp_req or not self.prices_return_var.get():
            return
        main_app = getattr(getattr(self, 'prospector_panel', None), 'main_app', None)
        if getattr(main_app, '_last_ui_activity', 0) > shown_at:
            return  # the user is reading or using the app, keep the prices
        self._show_results_view('hotspots')

    def _on_auto_prices_ready(self, system_name: str, results: list, extra_candidates, mineral_ring_types):
        # A fetch started at StartJump can finish mid-jump; hold it until FSDJump arrives there
        if self.last_monitored_system == system_name:
            self._present_auto_prices(system_name, results, extra_candidates, mineral_ring_types)
        else:
            self._pending_auto_prices = (system_name, results, extra_candidates, mineral_ring_types)

    def _present_auto_prices(self, system_name: str, results: list, extra_candidates, mineral_ring_types):
        """Show prefetched prices in the Best Prices view (switching to it), plus on the
        text overlay when that option is chosen and the overlay is on."""
        # A lookup started before Auto Prices was turned off must not switch the view
        if not self.prefetch_prices_var.get():
            return
        req = self._bp_new_request()
        self._show_best_prices(system_name, results, extra_candidates, mineral_ring_types, scope='system', req=req)

        main_app = getattr(getattr(self, 'prospector_panel', None), 'main_app', None)
        vr_window = getattr(main_app, 'vr_window', None)
        if vr_window is not None:
            vr_window.show_prices(system_name, results)
        duration_var = getattr(main_app, 'auto_prices_overlay_duration', None)
        duration_ms = int(duration_var.get() if duration_var is not None else 20) * 1000
        self._schedule_auto_return(req, duration_ms)

        text_overlay = None
        if self.prices_overlay_var.get():
            text_overlay = getattr(main_app, 'text_overlay', None)
        # Only while still in supercruise after the jump - if the user already dropped, skip
        if text_overlay is not None and text_overlay.overlay_enabled and getattr(self, '_in_sc_since_jump', False):
            self._prices_overlay_active = True
            text_overlay.show_message(self._build_prices_overlay_text(system_name, results), duration_ms=duration_ms, ignore_sc_hide=True, wrap_width=1300)
            # Only the newest prices message may clear the flag: an older jump's timer let the next drop leave it on screen
            if getattr(self, '_prices_overlay_timer', None):
                self.parent.after_cancel(self._prices_overlay_timer)
            self._prices_overlay_timer = self.parent.after(duration_ms, lambda: setattr(self, '_prices_overlay_active', False))
