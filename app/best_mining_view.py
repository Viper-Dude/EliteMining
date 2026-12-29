# -*- coding: utf-8 -*-
"""
Where to Mine view of the Hotspots Finder (the Best Mining System search): mining systems
near the Reference System, ranked by the best live sell price for their hotspot minerals.
Mixed into RingFinder (ring_finder.py).
"""
import threading
import tkinter as tk
from tkinter import ttk

from app_utils import add_plot_in_game_item
from acquisition_view import _OverlayStatus
from carrier_names import station_display_name
from column_visibility_helper import displayed_column
from core.constants import MENU_COLORS
from ui.checkbox_dropdown import CheckboxDropdown
from ui.search_control import SearchControl
from ui.striped_treeview import StripedTreeview

try:
    from localization import t
except Exception:
    def t(key, **kwargs):
        return key


class _BMOverlayStatus(_OverlayStatus):
    def config(self, text=''):
        self._view._bm_set_status(text)


class BestMiningMixin:
    BM_COLUMNS = ("System", "Dist", "Mineral", "Price", "Demand", "Station", "SellDist", "Type", "LS", "PowerPlay",
                  "Updated", "Pad")
    BM_DEFAULT_ORDER = ("System", "Dist", "Mineral", "Price", "Demand", "Station", "SellDist", "Type", "Pad", "LS",
                        "PowerPlay", "Updated")
    BM_DEFAULT_WIDTHS = {"System": 200, "Dist": 80, "Mineral": 130, "Price": 110, "Demand": 90, "Station": 260,
                         "SellDist": 90, "Type": 110, "LS": 70, "PowerPlay": 200, "Updated": 90, "Pad": 50}
    BM_NUMERIC_COLUMNS = ("Dist", "SellDist", "LS", "Price", "Demand")
    BM_DISTANCES = ("10", "20", "30", "50", "100", "150", "200")
    BM_SELL_DISTANCES = ("10", "20", "30", "50", "100")
    BM_MAX_CANDIDATES = 20

    # ---------------------------------------------------------------------------------
    # Where to Mine view: fifth view of the Hotspots Finder results area
    # ---------------------------------------------------------------------------------

    def _build_best_mining_view(self, parent, bg: str, select_bg: str, tree_bg: str, tree_fg: str):
        import tkinter.font as tkfont
        from config import scaled_font, scaled_px, load_theme, load_ui_scale, load_reverse_search_minerals
        from ui.cell_tooltip import attach_cell_tooltip

        current_theme = load_theme()

        self._bm = {
            'busy': False, 'status': '', 'hint': '', 'spin': 0, 'spinning': False, 'ran': False,
            'system': '', 'count': 0, 'cache': None,
            'system_by_row': {}, 'sell_system_by_row': {}, 'source_by_row': {},
        }

        frame = ttk.Frame(parent)
        self._bm_frame = frame

        self._bm_columns_btn = self._cv_add_columns_button(self._results_header, 'best_mining')
        self._bm_columns_btn.pack_forget()  # shown with this view only
        filter_row = tk.Frame(frame, bg=bg)
        filter_row.pack(fill="x", padx=(0, 5), pady=(5, 4))
        # Packed from the right inside a left-aligned group, so their order reads as written
        top_row = tk.Frame(filter_row, bg=bg)
        top_row.pack(side="left")

        btn_style = self._view_button_style()
        self._bm_search_btn = self._rf_button(top_row, text=t('ring_finder.search'), **btn_style,
                                              command=self._bm_on_search)
        self._bm_search_btn.pack(side="right")

        self._bm_sell_distance_var = tk.StringVar(value="50")
        sell_combo = ttk.Combobox(top_row, textvariable=self._bm_sell_distance_var, width=6, state="readonly",
                                  values=self.BM_SELL_DISTANCES)
        sell_combo.pack(side="right", padx=(0, 12))
        sell_combo.bind('<<ComboboxSelected>>', lambda e: sell_combo.selection_clear(), add='+')
        ttk.Label(top_row, text=t('ring_finder.where_to_mine_sell_within')).pack(side="right", padx=(0, 4))

        self._bm_distance_var = tk.StringVar(value="50")
        distance_combo = ttk.Combobox(top_row, textvariable=self._bm_distance_var, width=6, state="readonly",
                                      values=self.BM_DISTANCES)
        distance_combo.pack(side="right", padx=(0, 12))
        distance_combo.bind('<<ComboboxSelected>>', lambda e: distance_combo.selection_clear(), add='+')
        ttk.Label(top_row, text=t('ring_finder.reverse_search_max_distance')).pack(side="right", padx=(0, 4))

        choices = {self._bm_to_english(label): label for label in self._get_available_materials()[1:]}
        self._bm_mineral_combo = CheckboxDropdown(
            top_row, choices, t('ring_finder.all_minerals'), current_theme, load_ui_scale(),
            width=16, allow_clear=True, command=self._bm_save_minerals,
        )
        self._bm_mineral_combo.set_selected(load_reverse_search_minerals())
        self._bm_mineral_combo.pack(side="right", padx=(0, 12))
        ttk.Label(top_row, text=t('ring_finder.mineral') + ':').pack(side="right", padx=(0, 4))

        # The result line sits under the table; packed first so a low window never clips it
        self._bm_name_label = ttk.Label(frame, text="", font=scaled_font(9, "bold"))
        self._bm_name_label.pack(side="bottom", anchor="w", padx=5, pady=(2, 0))

        tree_frame = ttk.Frame(frame, relief="solid", borderwidth=1)
        tree_frame.pack(fill="both", expand=True, padx=5, pady=(0, 2))

        columns = self.BM_COLUMNS
        tree = StripedTreeview(tree_frame, columns=columns, show="headings", selectmode="browse",
                               style="RingFinder.Treeview")
        self._bm_tree = tree
        self._bm_column_labels = {
            "System": t('ring_finder.col_mine_here'),
            "Dist": t('ring_finder.col_dist'),
            "Mineral": t('ring_finder.col_best_mineral'),
            "Price": t('ring_finder.col_price'),
            "Demand": t('ring_finder.col_demand'),
            "Station": t('ring_finder.col_sell_here'),
            "SellDist": t('ring_finder.merit_miner_col_sell_dist'),
            "Type": t('ring_finder.col_station_type'),
            "Pad": t('ring_finder.col_pad'),
            "LS": t('ring_finder.col_ls'),
            "PowerPlay": t('ring_finder.col_powerplay'),
            "Updated": t('ring_finder.col_updated'),
        }
        self._bm_sort_reverse = {col: False for col in columns}
        self._bm_pad_descending = None
        heading_font = tkfont.Font(font=scaled_font(9, "bold"))
        header_pad = scaled_px(24)
        default_widths = {}
        for col in columns:
            label = self._bm_column_labels[col]
            anchor = "center" if col == "Pad" else "w"
            tree.heading(col, text=label, anchor=anchor, command=lambda c=col: self._bm_sort(c))
            min_w = max(heading_font.measure(label) + header_pad, scaled_px(50))
            default_widths[col] = max(scaled_px(self.BM_DEFAULT_WIDTHS[col]), min_w)
            tree.column(col, width=default_widths[col], minwidth=min_w, anchor=anchor, stretch=False)

        try:
            from config import load_reverse_search_column_widths
            for col_name, width in load_reverse_search_column_widths().items():
                if col_name in columns and width > 0:
                    tree.column(col_name, width=max(width, tree.column(col_name, "minwidth")))
        except Exception:
            pass

        def save_widths(event=None):
            try:
                from config import save_reverse_search_column_widths
                save_reverse_search_column_widths({col: tree.column(col, "width") for col in columns})
            except Exception:
                pass
        tree.bind("<ButtonRelease-1>", save_widths, add='+')

        self.setup_column_visibility(tree=tree, columns=columns, default_widths=default_widths,
                                     config_key='best_mining', use_displaycolumns=True, allow_reorder=True,
                                     default_order=self.BM_DEFAULT_ORDER)
        from config import load_column_order
        saved_order = list(load_column_order('best_mining') or [])
        order = saved_order.copy()
        for column, preceding in (('Demand', 'Price'), ('Pad', 'Type')):
            if column not in order and preceding in order:
                order.insert(order.index(preceding) + 1, column)
        if order != saved_order:
            self._cv_set_order('best_mining', order, save=False)
        attach_cell_tooltip(tree, "Updated", lambda item: self._bm['source_by_row'].get(item, ''))

        v_scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        h_scrollbar = ttk.Scrollbar(tree_frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=v_scrollbar.set, xscrollcommand=h_scrollbar.set)
        tree.grid(row=0, column=0, sticky="nsew")
        v_scrollbar.grid(row=0, column=1, sticky="ns")
        h_scrollbar.grid(row=1, column=0, sticky="ew")
        tree_frame.grid_columnconfigure(0, weight=1)
        tree_frame.grid_rowconfigure(0, weight=1)

        self._bm_overlay = tk.Frame(tree_frame, bg=tree_bg)
        self._bm_overlay_label = tk.Label(self._bm_overlay, text="", bg=tree_bg, fg=tree_fg,
                                          justify="center", wraplength=scaled_px(600))
        self._bm_overlay_label.place(relx=0.5, rely=0.5, anchor="center")
        self._bm_overlay.grid(row=0, column=0, sticky="nsew")
        self._bm_overlay_fonts = (scaled_font(14, "bold"), scaled_font(10))

        menu_colors = dict(bg=MENU_COLORS["bg"], fg=MENU_COLORS["fg"],
                           activebackground=MENU_COLORS["activebackground"],
                           activeforeground=MENU_COLORS["activeforeground"])
        if current_theme == "elite_orange":
            menu_colors = dict(bg="#1e1e1e", fg="#ff8c00", activebackground="#ff6600", activeforeground="#000000")
        self._bm_row_menu = tk.Menu(frame, tearoff=0, font=scaled_font(9), **menu_colors)

        def selected_system():
            sel = tree.selection()
            return self._bm['system_by_row'].get(sel[0], '') if sel else ''

        add_plot_in_game_item(self._bm_row_menu, frame.winfo_toplevel(), selected_system)
        self._bm_row_menu.add_command(label=t('context_menu.plot_route'),
                                      command=lambda: frame.winfo_toplevel().route_tab.plot_to_system(
                                          selected_system(), source_view="best_mining"))
        self._bm_row_menu.add_command(label=t('context_menu.copy_system'),
                                      command=lambda: self._bm_copy(selected_system()))
        self._bm_row_menu.add_command(label=t('context_menu.open_inara'), command=lambda: self._bp_open_url(
            "https://inara.cz/elite/starsystem/?search={}", selected_system()))
        self._bm_row_menu.add_command(label=t('context_menu.open_edsm'), command=lambda: self._bp_open_url(
            "https://www.edsm.net/en/system/id/0/name/{}", selected_system()))
        self._bm_row_menu.add_command(label=t('context_menu.open_spansh'), command=lambda: self._bp_open_url(
            "https://spansh.co.uk/search/{}", selected_system()))

        tree.bind("<Button-1>", self._bm_on_click)
        tree.bind("<Double-1>", self._bm_on_double_click)
        if not hasattr(self, '_context_handlers'):
            self._context_handlers = {}
        self._context_handlers['best_mining'] = self._bm_on_right_click

        self._bm_control = SearchControl(self.parent, self._bm_search_btn, _BMOverlayStatus(self),
                                         on_finish=self._bm_on_finish)
        self._bm_refresh_controls()

    # --- inputs --------------------------------------------------------------------

    def _bm_to_english(self, display: str) -> str:
        mineral = self._to_english(display)
        return "Low Temperature Diamonds" if mineral == "Low Temp Diamonds" else mineral

    def _bm_save_minerals(self):
        from config import save_reverse_search_minerals
        save_reverse_search_minerals(self._bm_mineral_combo.selected())

    # --- state and overlay ---------------------------------------------------------

    def _bm_refresh_controls(self):
        bm = self._bm
        if not bm['busy']:
            self._bm_name_label.config(text=t('ring_finder.where_to_mine_found').format(
                count=bm['count']) if bm.get('count') else '')
        self._bm_update_overlay()

    def _bm_update_overlay(self):
        bm = self._bm
        if bm['busy']:
            chars = self._search_overlay_chars
            text = f"{bm['status']}\n\n{chars[bm['spin'] % len(chars)]}"
            font = self._bm_overlay_fonts[0]
        elif not self._bm_tree.get_children():
            text = bm['hint'] or t('ring_finder.where_to_mine_empty')
            font = self._bm_overlay_fonts[1]
        else:
            self._bm_overlay.grid_remove()
            return
        self._bm_overlay_label.configure(text=text, font=font)
        self._bm_overlay.grid()
        self._bm_overlay.tkraise()

    def _bm_spin(self):
        bm = self._bm
        if not bm['busy']:
            bm['spinning'] = False
            return
        bm['spin'] += 1
        self._bm_update_overlay()
        self.parent.after(100, self._bm_spin)

    def _bm_set_status(self, text: str):
        bm = self._bm
        bm['status'] = text
        bm['hint'] = text
        self._bm_update_overlay()

    def _bm_on_finish(self):
        self._bm['busy'] = False
        self._bm_refresh_controls()

    # --- running a search ----------------------------------------------------------

    def _bm_show_view(self):
        """Best Mining System button and voice command: show the view (searching the
        first time, like a click on the view)."""
        self._show_results_view('best_mining')
        self._bm_on_view_click()

    def _bm_on_view_click(self):
        """A click on Where to Mine shows the view; the first time, it also searches when
        a Reference System is set."""
        if not self._bm['ran'] and not self._bm_control.running and self.system_var.get().strip():
            self._bm_start()

    def _bm_on_search(self):
        if self._bm_control.running:
            self._bm_control.stop()
        else:
            self._bm_start()

    def _bm_start(self):
        bm = self._bm
        reference = self.system_var.get().strip()
        if not reference:
            bm.update(hint=t('ring_finder.enter_reference_system'), count=0, cache=None)
            self._bm_fill([])
            return
        reference = self._saved_system_spelling(reference)
        try:
            max_distance = float(self._bm_distance_var.get())
        except (TypeError, ValueError):
            max_distance = 50.0
        try:
            sell_distance = float(self._bm_sell_distance_var.get())
        except (TypeError, ValueError):
            sell_distance = 50.0
        mineral_filter = frozenset(self._bm_mineral_combo.selected())
        bm.update(busy=True, ran=True, hint='', system=reference, count=0, cache=None,
                  status=t('ring_finder.reverse_search_searching').format(system=reference))
        self._bm_fill([])
        self._show_results_view('best_mining')
        control = self._bm_control
        control.start()
        self._bm_refresh_controls()
        if not bm['spinning']:
            bm['spinning'] = True
            bm['spin'] = 0
            self._bm_spin()
        threading.Thread(target=control.run,
                         args=(self._reverse_search_worker, reference, max_distance, sell_distance,
                               mineral_filter, control),
                         daemon=True).start()

    def _reverse_search_worker(self, target_system: str, max_distance: float, sell_distance: float,
                               mineral_filter: frozenset[str], control):
        """Background worker: find candidate mining systems near target_system and fetch
        live prices for their hotspot minerals. Ranking happens on the UI thread.

        An empty mineral filter includes every hotspot mineral."""
        try:
            hotspots = self._get_hotspots(target_system, 'All', 'All Minerals', False,
                                          max_distance, max_results=None, data_source='database', is_cancelled=control.is_cancelled)
        except Exception:
            hotspots = []

        # Collect unique candidate systems (nearest first), each with its distinct hotspot minerals.
        # 'type' can be a single material name or a combined "Mona(1), Rhod(1)" display string
        # (the "All Minerals" view groups every hotspot in a ring into one field) - parse it the
        # same way Rank Minerals does rather than assuming one material per row.
        candidates = {}
        for h in hotspots:
            sys_name = h.get('systemName', h.get('system', ''))
            type_field = h.get('type', h.get('material_name', ''))
            if not sys_name or not type_field:
                continue
            try:
                distance = float(h.get('distance', 999999))
            except (TypeError, ValueError):
                distance = 999999.0
            entry = candidates.setdefault(sys_name, {'distance': distance, 'materials': set(), 'coords': None})
            if not entry['coords'] and h.get('coords'):
                entry['coords'] = h['coords']
            for mat in self._parse_materials_from_hotspots(type_field):
                full_mat = self._expand_abbreviated_materials(mat)
                if mineral_filter and full_mat not in mineral_filter:
                    continue
                entry['materials'].add(full_mat)

        # Drop candidates left with no materials after filtering
        candidates = {sys_name: entry for sys_name, entry in candidates.items() if entry['materials']}

        candidate_list = sorted(candidates.items(), key=lambda kv: kv[1]['distance'])[:self.BM_MAX_CANDIDATES]

        if not candidate_list or control.is_cancelled():
            hint = t('ring_finder.reverse_search_no_candidates').format(system=target_system)
            control.complete([], lambda rows: self._bm_show_no_results(hint))
            return

        # One live fetch per unique mineral, centered on target_system - candidates near
        # the same target share these results, so this stays cheap regardless of how
        # many candidates there are (each search_buyers call already does a paginated
        # Ardent+Spansh+EDDN fetch, so one per (candidate, mineral) pair was minutes-slow).
        from marketplace_api import MarketplaceAPI
        from concurrent.futures import ThreadPoolExecutor

        rows_by_material = {}
        unique_materials = list({mat for _, entry in candidate_list for mat in entry['materials']})
        # Every usable buyer is within Max Distance + Sell Within of the target. A wider radius
        # loses near buyers: Spansh returns only the most recently updated stations in it.
        radius = min(500, int(max_distance + sell_distance))

        def fetch(mat):
            if control.is_cancelled():
                return []
            return MarketplaceAPI.search_buyers(mat, target_system, radius, 7, False, is_cancelled=control.is_cancelled)

        with ThreadPoolExecutor(max_workers=min(len(unique_materials), 4)) as pool:
            futures = {pool.submit(fetch, mat): mat for mat in unique_materials}
            for future in futures:
                mat = futures[future]
                try:
                    rows = future.result()
                except Exception:
                    rows = []
                rows_by_material[mat] = [r for r in rows if r.get('sellPrice', 0) > 0]

        # Candidate coordinates for measuring each buyer's distance. The hotspot rows
        # carry them; the bundled galaxy database lacks many hotspot systems, so it is only
        # the fallback (local SQLite, no network calls).
        candidate_coords = {sys_name: entry['coords'] for sys_name, entry in candidate_list if entry.get('coords')}
        missing = [sys_name for sys_name, _entry in candidate_list if sys_name not in candidate_coords]
        if missing:
            try:
                from local_database import LocalSystemsDatabase
                local_db = LocalSystemsDatabase()
                if local_db.is_database_available():
                    for sys_name in missing:
                        coords = local_db.get_system_coordinates(sys_name)
                        if coords:
                            candidate_coords[sys_name] = coords
            except Exception:
                pass

        cache = {
            'candidates': candidate_list,
            'rows_by_material': rows_by_material,
            'candidate_coords': candidate_coords,
            'max_distance': max_distance,
            'sell_distance': sell_distance,
        }
        # Partial prices after a Stop still show (SearchControl runs this when rows exist)
        control.complete(candidate_list, lambda rows: self._bm_show_results(cache))

    @staticmethod
    def _rerank_reverse_search_results(candidate_list, rows_by_material: dict, candidate_coords: dict,
                                       sell_distance: float) -> list:
        """Price candidates from already-fetched data with the best price paid for any of
        their minerals within sell_distance of them, the nearer buyer on equal prices:
        [{system, distance, mineral, best, sell_distance}] nearest mining system first."""
        def dist_from_candidate(coords, r):
            sx, sy, sz = r.get('systemX'), r.get('systemY'), r.get('systemZ')
            if sx is None or sy is None or sz is None:
                return None
            try:
                return ((float(sx) - coords['x'])**2 + (float(sy) - coords['y'])**2
                         + (float(sz) - coords['z'])**2) ** 0.5
            except (TypeError, ValueError):
                return None

        def rank_key(found):
            row, dist, _mat = found
            return row.get('sellPrice', 0), -dist

        results = []
        for sys_name, entry in candidate_list:
            coords = candidate_coords.get(sys_name)
            best = None
            if coords is not None:
                for mat in sorted(entry['materials']):
                    for row in rows_by_material.get(mat, []):
                        dist = dist_from_candidate(coords, row)
                        if dist is not None and dist <= sell_distance:
                            found = (row, dist, mat)
                            if best is None or rank_key(found) > rank_key(best):
                                best = found
            results.append({
                'system': sys_name,
                'distance': entry['distance'],
                'mineral': best[2] if best else None,
                'best': best[0] if best else None,
                'sell_distance': best[1] if best else None,
            })

        results.sort(key=lambda r: (r['distance'], -r['best'].get('sellPrice', 0) if r['best'] else 1))
        return results

    def _bm_show_no_results(self, hint: str):
        self._bm.update(hint=hint, count=0, cache=None)
        self._bm_fill([])

    def _bm_show_results(self, cache: dict):
        self._bm['cache'] = cache
        self._bm_rerender()

    def _bm_rerender(self):
        """Rank the cached prices and show them."""
        bm = self._bm
        cache = bm.get('cache')
        # No busy check: SearchControl runs the results callback before it clears busy
        if cache is None:
            return
        results = self._rerank_reverse_search_results(
            cache['candidates'], cache['rows_by_material'], cache['candidate_coords'], cache['sell_distance'])
        bm['hint'] = ''
        # A system with nowhere to sell nearby is no answer to "where to mine", so only
        # priced rows are listed; the hint says why when none are left
        priced = [r for r in results if r['best']]
        if results and not priced:
            bm['hint'] = t('ring_finder.where_to_mine_no_buyers').format(
                count=len(results), distance=int(cache['max_distance']),
                sell_distance=int(cache['sell_distance']))
        results = priced
        bm['count'] = len(results)
        self._bm_fill(results)

    def _bm_fill(self, results: list):
        from app_utils import format_market_source
        from system_finder_api import SystemFinderAPI
        bm = self._bm
        tree = self._bm_tree
        tree.delete(*tree.get_children())
        for key in ('system_by_row', 'sell_system_by_row', 'source_by_row'):
            bm[key].clear()
        pp_names = list({r['best'].get('systemName', '') for r in results if r['best'] and r['best'].get('systemName')})
        pp_data = SystemFinderAPI._batch_get_powerplay(pp_names) if pp_names else {}
        for r in results:
            best = r['best']
            station_system = ''
            if best and r['mineral']:
                price = f"{best.get('sellPrice', 0):,} CR"
                station_system = best.get('systemName', '')
                if not station_system:
                    station = station_display_name(best) or "-"
                else:
                    station = f"{station_display_name(best)} ({station_system})"
                station_type = self._format_station_type(best.get('stationType'))
                pad = self._format_pad_size(best.get('maxLandingPadSize'))
                demand_val = best.get('demand')
                demand = f"{int(demand_val):,}" if isinstance(demand_val, (int, float)) else "-"
                station_ls = best.get('distanceToArrival')
                ls = f"{int(float(station_ls)):,}" if station_ls is not None else "-"
                updated = self._format_data_age(best.get('updatedAt', ''))
                powerplay = self._bp_pp_text(pp_data.get(station_system, {}))
            else:
                price = t('ring_finder.no_data')
                station = station_type = pad = ls = updated = powerplay = demand = "-"
            sell_distance = r.get('sell_distance')
            sell_dist = f"{sell_distance:.1f}" if sell_distance is not None else "-"
            mineral_display = self._format_material_for_display(r['mineral']) if r['mineral'] else "-"
            row_id = tree.insert("", "end", values=(
                r['system'], f"{r['distance']:.1f}", mineral_display, price, demand, station, sell_dist,
                station_type, ls, powerplay, updated, pad))
            bm['system_by_row'][row_id] = r['system']
            bm['sell_system_by_row'][row_id] = station_system
            if best and r['mineral']:
                bm['source_by_row'][row_id] = format_market_source(best)
        if self._bm_pad_descending is not None:
            self._bm_sort("Pad", reverse=self._bm_pad_descending)
        self._bm_refresh_controls()

    def _bm_sort(self, col, *, reverse=None):
        tree = self._bm_tree
        data = [(tree.set(child, col), child) for child in tree.get_children('')]
        if reverse is None:
            reverse = self._bm_sort_reverse[col]

        if col == "Pad":
            sizes = ("L", "M", "S") if reverse else ("S", "M", "L")
            ranks = {size: rank for rank, size in enumerate(sizes)}
            data.sort(key=lambda item: ranks.get(item[0], len(sizes)))
        elif col in self.BM_NUMERIC_COLUMNS:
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

        self._bm_sort_reverse[col] = not reverse
        self._bm_pad_descending = reverse if col == "Pad" else None
        arrow = " ▼" if reverse else " ▲"
        for c in self.BM_COLUMNS:
            tree.heading(c, text=self._bm_column_labels[c] + (arrow if c == col else ""),
                         command=lambda c=c: self._bm_sort(c))

    # --- row actions ---------------------------------------------------------------

    def _bm_copy(self, system: str):
        if system:
            self.parent.clipboard_clear()
            self.parent.clipboard_append(system)
            self.parent.update_idletasks()

    def _bm_on_click(self, event):
        """A click copies the mining system."""
        tree = self._bm_tree
        row_id = tree.identify_row(event.y)
        if not row_id:
            return
        tree.selection_set(row_id)
        self._bm_copy(self._bm['system_by_row'].get(row_id, ''))

    def _bm_on_double_click(self, event):
        """Like the hotspot table: the mining system cell opens it on Inara; the selling
        station and PowerPlay cells open the selling system and refresh its PowerPlay data."""
        tree = self._bm_tree
        if tree.identify_region(event.x, event.y) != "cell":
            return
        row_id = tree.identify_row(event.y)
        if not row_id:
            return
        column = displayed_column(tree, tree.identify_column(event.x))
        if column == "System":
            self._bp_open_url("https://inara.cz/elite/starsystem/?search={}", self._bm['system_by_row'].get(row_id, ''))
        elif column in ("Station", "PowerPlay"):
            self._bm_open_inara_and_fetch_pp(row_id, self._bm['sell_system_by_row'].get(row_id, ''))

    def _bm_open_inara_and_fetch_pp(self, row_id, system: str):
        if not system:
            return
        self._bp_open_url("https://inara.cz/elite/starsystem/?search={}", system)

        def worker():
            from system_finder_api import SystemFinderAPI
            result = SystemFinderAPI.fetch_and_store_powerplay_from_inara(system)
            self.parent.after(0, lambda: self._bm_apply_pp_result(row_id, system, result))
        threading.Thread(target=worker, daemon=True).start()

    def _bm_apply_pp_result(self, row_id, system: str, result):
        tree = self._bm_tree
        if not result or not tree.exists(row_id) or self._bm['sell_system_by_row'].get(row_id) != system:
            return
        tree.set(row_id, "PowerPlay", self._bp_pp_text(result))

    def _bm_on_right_click(self, event):
        row_id = self._bm_tree.identify_row(event.y)
        if row_id and self._bm['system_by_row'].get(row_id):
            self._bm_tree.selection_set(row_id)
            try:
                self._bm_row_menu.tk_popup(event.x_root, event.y_root)
            finally:
                self._bm_row_menu.grab_release()
