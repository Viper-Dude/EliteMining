# -*- coding: utf-8 -*-
"""
Surface Mining view of the Hotspots Finder: landable bodies near the Reference System
with Planetary Mining Locations (Rhino surface mining), nearest first, from Spansh.
Spansh only knows how many locations a body has, not their minerals.
Mixed into RingFinder (ring_finder.py).
"""
import threading
import time
import tkinter as tk
from tkinter import ttk

import requests

import asteroid_log
from acquisition_view import _OverlayStatus
from column_visibility_helper import displayed_column
from core.constants import MENU_COLORS
from service_status import tracked_request
from ui.checkbox_dropdown import CheckboxDropdown
from ui.search_control import SearchControl
from ui.striped_treeview import StripedTreeview
from ui.table_sort import TableSorter
from ui.themed_checkbox import ThemedCheckbutton

try:
    from localization import t
except Exception:
    def t(key, **kwargs):
        return key


SPANSH_BODIES_URL = 'https://spansh.co.uk/api/bodies/search'
MINING_LOCATION_SIGNAL = 'Planetary Mining Location'
SURFACE_BODY_TYPES = ('Rocky body', 'High metal content world', 'Metal-rich body', 'Rocky Ice world', 'Icy body')
# Spansh's volcanism values other than "No volcanism", for the Volcanic only filter
VOLCANIC_TYPES = (
    'Carbon Dioxide Geysers', 'Major Carbon Dioxide Geysers', 'Minor Carbon Dioxide Geysers',
    'Metallic Magma', 'Major Metallic Magma', 'Minor Metallic Magma',
    'Rocky Magma', 'Major Rocky Magma', 'Minor Rocky Magma',
    'Silicate Vapour Geysers', 'Major Silicate Vapour Geysers', 'Minor Silicate Vapour Geysers',
    'Water Geysers', 'Major Water Geysers', 'Minor Water Geysers',
    'Water Magma', 'Major Water Magma', 'Minor Water Magma',
    'Minor Ammonia Magma', 'Minor Methane Magma', 'Minor Nitrogen Magma',
)


class _SMOverlayStatus(_OverlayStatus):
    def config(self, text=''):
        self._view._sm_set_status(text)


class SurfaceMiningMixin:
    SM_COLUMNS = ("System", "Body", "BodyType", "Volcanism", "Locations", "Mined", "LastMined", "Dist", "LS",
                  "PowerPlay", "Updated", "Fav", "Comment")
    SM_DEFAULT_WIDTHS = {"System": 200, "Body": 90, "BodyType": 140, "Volcanism": 200, "Locations": 120,
                         "Mined": 200, "LastMined": 130, "Dist": 80, "LS": 80, "PowerPlay": 200, "Updated": 90,
                         "Fav": 50, "Comment": 80}
    SM_DISTANCES = ("10", "20", "30", "50", "100")
    SM_PAGE_SIZE = 500
    SM_MAX_PAGES = 2
    SM_MAX_ROWS = 1000

    # ---------------------------------------------------------------------------------
    # Surface Mining view: sixth view of the Hotspots Finder results area
    # ---------------------------------------------------------------------------------

    def _build_surface_mining_view(self, parent, bg: str, select_bg: str, tree_bg: str, tree_fg: str):
        import tkinter.font as tkfont
        from config import scaled_font, scaled_px, load_theme, load_surface_mining_filters, load_ui_scale
        from rhino_guide import show_rhino_guide

        current_theme = load_theme()
        saved = load_surface_mining_filters()

        self._sm = {
            'busy': False, 'status': '', 'hint': '', 'spin': 0, 'spinning': False, 'ran': False,
            'count': 0, 'system_by_row': {}, 'row_data': {},
        }

        frame = ttk.Frame(parent)
        self._sm_frame = frame

        # Right-hand controls are packed first so a narrow window clips the label, not them
        top_row = tk.Frame(frame, bg=bg)
        top_row.pack(fill="x", padx=5, pady=(5, 4))
        self._sm_columns_btn = self._cv_add_columns_button(top_row, 'surface_mining')

        self._sm_search_btn = self._rf_button(top_row, text=t('ring_finder.search'), **self._view_button_style(),
                                              command=self._sm_on_search)
        self._sm_search_btn.pack(side="right")

        from ui.theme import get_theme_colors
        self._sm_volcanic_var = tk.BooleanVar(value=bool(saved.get('volcanic_only', False)))
        ThemedCheckbutton(top_row, text=t('ring_finder.surface_volcanic_only'), variable=self._sm_volcanic_var,
                          command=self._sm_save_filters, bg=bg, fg=get_theme_colors(current_theme)['fg'],
                          activebackground=bg, selectcolor=select_bg, relief="flat",
                          font=scaled_font(9)).pack(side="right", padx=(0, 12))
        self._sm_mined_only_var = tk.BooleanVar(value=bool(saved.get('mined_only', False)))
        self._sm_favourites_only_var = tk.BooleanVar(value=bool(saved.get('favourites_only', False)))
        for text_key, var in (('ring_finder.surface_mined_only', self._sm_mined_only_var),
                              ('ring_finder.surface_favourites_only', self._sm_favourites_only_var)):
            ThemedCheckbutton(top_row, text=t(text_key), variable=var, command=self._sm_on_only_changed,
                              bg=bg, fg=get_theme_colors(current_theme)['fg'], activebackground=bg,
                              selectcolor=select_bg, relief="flat",
                              font=scaled_font(9)).pack(side="right", padx=(0, 12))

        self._sm_body_combo = body_combo = CheckboxDropdown(
            top_row, {bt: self._sm_label('surface_body_types', bt) for bt in SURFACE_BODY_TYPES},
            t('ring_finder.all'), current_theme, load_ui_scale(), width=18, allow_clear=True,
            command=self._sm_save_filters,
        )
        body_combo.set_selected(saved.get('body_types', saved.get('body_type')))
        body_combo.pack(side="right", padx=(0, 12))
        ttk.Label(top_row, text=t('ring_finder.surface_body_type')).pack(side="right", padx=(0, 4))

        saved_distance = str(saved.get('distance', '30'))
        self._sm_distance_var = tk.StringVar(value=saved_distance if saved_distance in self.SM_DISTANCES else "30")
        distance_combo = ttk.Combobox(top_row, textvariable=self._sm_distance_var, width=6, state="readonly",
                                      values=self.SM_DISTANCES)
        distance_combo.pack(side="right", padx=(0, 12))
        self._sm_distance_combo = distance_combo
        self._sm_update_distance_state()
        distance_combo.bind('<<ComboboxSelected>>',
                            lambda e: (distance_combo.selection_clear(), self._sm_save_filters()), add='+')
        ttk.Label(top_row, text=t('ring_finder.reverse_search_max_distance')).pack(side="right", padx=(0, 4))

        self._sm_name_label = ttk.Label(top_row, text="", font=scaled_font(9, "bold"))
        self._sm_name_label.pack(side="left")

        guide_row = tk.Frame(frame, bg=bg)
        guide_row.pack(fill="x", padx=5, pady=(0, 4))
        self._cv_header_button(guide_row, t('rhino_guide.button'), lambda: show_rhino_guide(frame))
        location_hint = tk.Label(guide_row, text=t('rhino_guide.map_body'), bg=bg,
                                 fg=get_theme_colors(current_theme)['fg'], font=scaled_font(9),
                                 anchor="w", justify="left")
        location_hint.pack(side="left", fill="x", expand=True)
        location_hint.bind("<Configure>", lambda e: location_hint.configure(wraplength=max(1, e.width - 6)))

        tree_frame = ttk.Frame(frame, relief="solid", borderwidth=1)
        tree_frame.pack(fill="both", expand=True, padx=5, pady=(0, 2))

        columns = self.SM_COLUMNS
        tree = StripedTreeview(tree_frame, columns=columns, show="headings", selectmode="browse",
                               style="RingFinder.Treeview")
        self._sm_tree = tree
        self._sm_sorter = TableSorter(tree)
        column_labels = {
            "System": t('ring_finder.col_system'),
            "Body": t('ring_finder.surface_col_body'),
            "BodyType": t('ring_finder.surface_col_body_type'),
            "Volcanism": t('ring_finder.surface_col_volcanism'),
            "Locations": t('ring_finder.surface_col_locations'),
            "Mined": t('ring_finder.surface_col_mined'),
            "LastMined": t('ring_finder.col_last_mined'),
            "Dist": t('ring_finder.col_dist'),
            "LS": t('ring_finder.col_ls'),
            "PowerPlay": t('ring_finder.col_powerplay'),
            "Updated": t('ring_finder.col_updated'),
            "Fav": t('ring_finder.col_favourite'),
            "Comment": t('ring_finder.col_comment'),
        }
        heading_font = tkfont.Font(font=scaled_font(9, "bold"))
        header_pad = scaled_px(24)
        default_widths = {}
        for col in columns:
            anchor = "center" if col in ("Fav", "Comment") else "w"
            tree.heading(col, text=column_labels[col], anchor=anchor)
            min_w = max(heading_font.measure(column_labels[col]) + header_pad, scaled_px(50))
            default_widths[col] = max(scaled_px(self.SM_DEFAULT_WIDTHS[col]), min_w)
            tree.column(col, width=default_widths[col], minwidth=min_w, anchor=anchor, stretch=False)

        self.setup_column_visibility(tree=tree, columns=columns, default_widths=default_widths,
                                     config_key='surface_mining', use_displaycolumns=True, allow_reorder=True,
                                     persist_widths=True, default_order=columns)

        v_scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        h_scrollbar = ttk.Scrollbar(tree_frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=v_scrollbar.set, xscrollcommand=h_scrollbar.set)
        tree.grid(row=0, column=0, sticky="nsew")
        v_scrollbar.grid(row=0, column=1, sticky="ns")
        h_scrollbar.grid(row=1, column=0, sticky="ew")
        tree_frame.grid_columnconfigure(0, weight=1)
        tree_frame.grid_rowconfigure(0, weight=1)

        def show_location_count(event):
            row_id = self._sm_selected_row()
            if not row_id:
                location_hint.configure(text=t('rhino_guide.map_body'))
                return
            count = int(tree.set(row_id, "Locations"))
            key = 'rhino_guide.one_location' if count == 1 else 'rhino_guide.locations'
            location_hint.configure(text=t(key, count=count))

        tree.bind("<<TreeviewSelect>>", show_location_count, add="+")

        self._sm_overlay = tk.Frame(tree_frame, bg=tree_bg)
        self._sm_overlay_label = tk.Label(self._sm_overlay, text="", bg=tree_bg, fg=tree_fg,
                                          justify="center", wraplength=scaled_px(600))
        self._sm_overlay_label.place(relx=0.5, rely=0.5, anchor="center")
        self._sm_overlay.grid(row=0, column=0, sticky="nsew")
        self._sm_overlay_fonts = (scaled_font(14, "bold"), scaled_font(10))

        menu_colors = dict(bg=MENU_COLORS["bg"], fg=MENU_COLORS["fg"],
                           activebackground=MENU_COLORS["activebackground"],
                           activeforeground=MENU_COLORS["activeforeground"])
        if current_theme == "elite_orange":
            menu_colors = dict(bg="#1e1e1e", fg="#ff8c00", activebackground="#ff6600", activeforeground="#000000")
        self._sm_row_menu = tk.Menu(frame, tearoff=0, font=scaled_font(9), **menu_colors)

        def selected_system():
            sel = tree.selection()
            return self._sm['system_by_row'].get(sel[0], '') if sel else ''

        self._sm_row_menu.add_command(label=t('context_menu.plot_route'),
                                      command=lambda: frame.winfo_toplevel().route_tab.plot_to_system(
                                          selected_system(), source_view="surface_mining"))
        self._sm_row_menu.add_command(label=t('context_menu.copy_system'),
                                      command=lambda: self._sm_copy(selected_system()))
        self._sm_row_menu.add_command(label=t('context_menu.set_as_reference'),
                                      command=lambda: self._sm_set_reference(selected_system()))
        self._sm_row_menu.add_separator()
        open_menu = tk.Menu(self._sm_row_menu, tearoff=0, font=scaled_font(9), **menu_colors)
        open_menu.add_command(label=t('tabs.system_finder'),
                              command=lambda: self._find_in_star_systems(selected_system()))
        open_menu.add_command(label=t('context_menu.open_inara'), command=lambda: self._bp_open_url(
            "https://inara.cz/elite/starsystem/?search={}", selected_system()))
        open_menu.add_command(label=t('context_menu.open_edsm'), command=lambda: self._bp_open_url(
            "https://www.edsm.net/en/system/id/0/name/{}", selected_system()))
        open_menu.add_command(label=t('context_menu.open_spansh'), command=lambda: self._bp_open_url(
            "https://spansh.co.uk/search/{}", selected_system()))
        self._sm_row_menu.add_cascade(label=t('context_menu.submenu_open_in'), menu=open_menu)
        self._sm_row_menu.add_separator()
        self._sm_row_menu.add_command(label=t('context_menu.mark_favourite'), command=self._sm_toggle_favourite)
        self._sm_menu_fav_index = self._sm_row_menu.index('end')
        self._sm_row_menu.add_command(label=t('context_menu.add_comment'), command=self._sm_edit_comment)
        self._sm_menu_comment_index = self._sm_row_menu.index('end')

        tree.bind("<Button-1>", self._sm_on_click)
        tree.bind("<Double-1>", self._sm_on_double_click)
        if not hasattr(self, '_context_handlers'):
            self._context_handlers = {}
        self._context_handlers['surface_mining'] = self._sm_on_right_click

        self._sm_control = SearchControl(self.parent, self._sm_search_btn, _SMOverlayStatus(self),
                                         on_finish=self._sm_on_finish)
        self._sm_refresh_controls()

    # --- inputs --------------------------------------------------------------------

    @staticmethod
    def _sm_label(group: str, value: str) -> str:
        """Translated body type or volcanism, or Spansh's own text for a value we don't know."""
        if not value:
            return '-'
        key = f'ring_finder.{group}.{value}'
        text = t(key)
        return value if text == key else text

    def _sm_save_filters(self):
        from config import save_surface_mining_filters
        save_surface_mining_filters({'distance': self._sm_distance_var.get(),
                                     'body_types': self._sm_body_combo.selected(),
                                     'volcanic_only': bool(self._sm_volcanic_var.get()),
                                     'favourites_only': bool(self._sm_favourites_only_var.get()),
                                     'mined_only': bool(self._sm_mined_only_var.get())})

    def _sm_only_saved(self) -> bool:
        return bool(self._sm_favourites_only_var.get() or self._sm_mined_only_var.get())

    def _sm_update_distance_state(self):
        """Favourites only and Mined only show every matching body, so Max Distance is ignored."""
        self._sm_distance_combo.configure(state="disabled" if self._sm_only_saved() else "readonly")

    def _sm_on_only_changed(self):
        self._sm_update_distance_state()
        self._sm_save_filters()

    def _sm_lock_hotspot_filters(self, locked: bool):
        """Surface Mining uses only the Reference System, so the other Hotspots filters are
        greyed out while it is shown. Each gets back the exact state it had, because rules
        such as Mined Only or Ring Search keep some of them greyed."""
        saved = getattr(self, '_sm_locked_states', None)
        if locked == (saved is not None):
            return
        if not locked:
            self._sm_locked_states = None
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
        self._sm_locked_states = states

    # --- state and overlay ---------------------------------------------------------

    def _sm_refresh_controls(self):
        sm = self._sm
        if not sm['busy']:
            text = t('ring_finder.surface_mining_found').format(count=sm['count']) if sm.get('count') else ''
            if text and sm['hint']:
                text += f"  ·  {sm['hint']}"
            self._sm_name_label.config(text=text)
        self._sm_update_overlay()

    def _sm_update_overlay(self):
        sm = self._sm
        if sm['busy']:
            chars = self._search_overlay_chars
            text = f"{sm['status']}\n\n{chars[sm['spin'] % len(chars)]}"
            font = self._sm_overlay_fonts[0]
        elif not self._sm_tree.get_children():
            text = sm['hint'] or t('ring_finder.surface_mining_empty')
            font = self._sm_overlay_fonts[1]
        else:
            self._sm_overlay.grid_remove()
            return
        self._sm_overlay_label.configure(text=text, font=font)
        self._sm_overlay.grid()
        self._sm_overlay.tkraise()

    def _sm_spin(self):
        sm = self._sm
        if not sm['busy']:
            sm['spinning'] = False
            return
        sm['spin'] += 1
        self._sm_update_overlay()
        self.parent.after(100, self._sm_spin)

    def _sm_set_status(self, text: str):
        sm = self._sm
        sm['status'] = text
        sm['hint'] = text
        self._sm_update_overlay()

    def _sm_on_finish(self):
        self._sm['busy'] = False
        self._sm_refresh_controls()

    # --- running a search ----------------------------------------------------------

    def _sm_on_view_click(self):
        """A click on Surface Mining shows the view; the first time, it also searches when
        a Reference System is set."""
        if not self._sm['ran'] and not self._sm_control.running and self.system_var.get().strip():
            self._sm_start()

    def _sm_on_search(self):
        if self._sm_control.running:
            self._sm_control.stop()
        else:
            self._sm_start()

    def _sm_start(self):
        sm = self._sm
        reference = self.system_var.get().strip()
        if not reference:
            sm.update(hint=t('ring_finder.enter_reference_system'), count=0)
            self._sm_fill([])
            return
        reference = self._saved_system_spelling(reference)
        try:
            max_distance = float(self._sm_distance_var.get())
        except (TypeError, ValueError):
            max_distance = 30.0
        sm.update(busy=True, ran=True, hint='', count=0,
                  status=t('ring_finder.surface_mining_searching').format(system=reference))
        self._sm_fill([])
        self._show_results_view('surface_mining')
        control = self._sm_control
        control.start()
        self._sm_refresh_controls()
        if not sm['spinning']:
            sm['spinning'] = True
            sm['spin'] = 0
            self._sm_spin()
        threading.Thread(target=control.run,
                         args=(self._surface_bodies_worker, reference, max_distance, self._sm_body_combo.selected(),
                               bool(self._sm_volcanic_var.get()), control,
                               bool(self._sm_favourites_only_var.get()), bool(self._sm_mined_only_var.get())),
                         daemon=True).start()

    @classmethod
    def _sm_payload(cls, reference: str, max_distance: float, body_type: str | list[str], volcanic_only: bool,
                    page: int) -> dict:
        filters = {
            'distance': {'min': 0.0, 'max': float(max_distance)},
            'is_landable': {'value': True},
            'signals': [{'comparison': '<=>', 'count': [1, 9999], 'name': [MINING_LOCATION_SIGNAL]}],
        }
        if body_type:
            filters['subtype'] = {'value': [body_type] if isinstance(body_type, str) else body_type}
        if volcanic_only:
            filters['volcanism_type'] = {'value': list(VOLCANIC_TYPES)}
        return {'reference_system': reference, 'filters': filters,
                'sort': [{'distance': {'direction': 'asc'}}], 'size': cls.SM_PAGE_SIZE, 'page': page}

    @staticmethod
    def _sm_body_row(body: dict) -> dict:
        """One table row from a Spansh body; only the mining location count is used, not
        the body's other signals (Geological, Biological...)."""
        locations = 0
        for signal in body.get('signals') or []:
            if signal.get('name') == MINING_LOCATION_SIGNAL:
                locations = signal.get('count') or 0
        system = body.get('system_name') or ''
        name = body.get('name') or ''
        if system and len(name) > len(system) and name.lower().startswith(system.lower()):
            name = name[len(system):].strip()
        return {
            'system': system, 'body': name, 'body_type': body.get('subtype') or '',
            'volcanism': body.get('volcanism_type') or '', 'locations': locations,
            'distance': body.get('distance') or 0.0, 'ls': body.get('distance_to_arrival'),
            'power': body.get('system_controlling_power') or '', 'power_state': body.get('system_power_state') or '',
            'updated': body.get('signals_updated_at') or body.get('updated_at') or '',
            'system_address': body.get('system_id64'), 'body_id': body.get('body_id'),
            'x': body.get('system_x'), 'y': body.get('system_y'), 'z': body.get('system_z'),
            'favourite': False, 'comment': '',
        }

    @staticmethod
    def _sm_to_db(row: dict) -> dict:
        return {'system_name': row['system'], 'body_name': row['body'], 'system_address': row.get('system_address'),
                'body_id': row.get('body_id'), 'body_type': row['body_type'] or None,
                'volcanism': row['volcanism'] or None, 'mining_locations': row['locations'],
                'distance_ls': row.get('ls'), 'x_coord': row.get('x'), 'y_coord': row.get('y'),
                'z_coord': row.get('z'), 'source': 'spansh', 'updated_at': row['updated'] or None}

    @staticmethod
    def _sm_from_db(saved: dict, spansh_by_key: dict, pp_by_system: dict) -> dict:
        """Table row for a saved body; Spansh's PowerPlay for its system when this search had it."""
        system, body = saved['system_name'], saved['body_name']
        fresh = spansh_by_key.get((system.lower(), body.lower()))
        pp = pp_by_system.get(system) or {}
        return {
            'system': system, 'body': body, 'body_type': saved.get('body_type') or '',
            'volcanism': saved.get('volcanism') or '', 'locations': saved.get('mining_locations') or 0,
            'distance': saved['distance'], 'ls': saved.get('distance_ls'),
            'power': fresh['power'] if fresh else pp.get('controlling_power', ''),
            'power_state': fresh['power_state'] if fresh else pp.get('power_state', ''),
            'updated': saved.get('updated_at') or '',
            'favourite': bool(saved.get('favourite')), 'comment': saved.get('comment') or '',
        }

    def _surface_bodies_worker(self, reference: str, max_distance: float, body_type: str | list[str], volcanic_only: bool,
                               control, favourites_only: bool = False, mined_only: bool = False):
        """Background worker: Spansh bodies are saved to the user database, then the table
        shows every saved body in range, so earlier finds and the player's own scans are
        included and the search still works when Spansh doesn't answer. Favourites only and
        Mined only list the player's own saved bodies at any distance, without Spansh."""
        is_cancelled = control.is_cancelled
        only_saved = favourites_only or mined_only
        reference = self._resolve_spansh_system_name(reference, is_cancelled) or reference
        if only_saved:
            rows, error = [], ''
        else:
            rows, error = self._sm_fetch_spansh(reference, max_distance, body_type, volcanic_only, control)
        if rows:
            self.user_db.upsert_surface_bodies([self._sm_to_db(r) for r in rows])
        coords = None if is_cancelled() else self._lookup_system_coords(reference, is_cancelled=is_cancelled)
        mined = asteroid_log.surface_mined(self.user_db.db_path)
        if (coords or only_saved) and not is_cancelled():
            saved = self.user_db.search_surface_bodies(coords, None if only_saved else max_distance, body_type,
                                                       volcanic_only, favourites_only=favourites_only)
            if mined_only:
                saved = [s for s in saved if (s['system_name'].lower(), s['body_name'].lower()) in mined]
            saved = saved[:self.SM_MAX_ROWS]
            spansh_by_key = {(r['system'].lower(), r['body'].lower()): r for r in rows}
            fresh_systems = {r['system'] for r in rows}
            missing = sorted({s['system_name'] for s in saved} - fresh_systems)
            pp_by_system = {}
            if missing:
                from system_finder_api import SystemFinderAPI
                pp_by_system = SystemFinderAPI._batch_get_powerplay(missing) or {}
            rows = [self._sm_from_db(s, spansh_by_key, pp_by_system) for s in saved]
        for r in rows:
            entry = mined.get((r['system'].lower(), (r['body'] or '').lower())) or {}
            r['mined'] = entry.get('minerals') or {}
            r['last_mined'] = entry.get('last_mined') or ''
        if error and rows:
            hint = t('ring_finder.surface_mining_saved_only')
        elif only_saved:
            hint = '' if rows else t('ring_finder.surface_mining_none_saved')
        else:
            hint = error or ('' if rows else t('ring_finder.surface_mining_none').format(
                distance=int(max_distance), system=reference))
        control.complete(rows, lambda found: self._sm_show_results(found, hint))

    def _sm_fetch_spansh(self, reference: str, max_distance: float, body_type: str | list[str], volcanic_only: bool,
                         control):
        """Page the Spansh body search, nearest first, until Max Distance: (rows, error text).
        Rows already fetched are kept if a later page fails."""
        is_cancelled = control.is_cancelled
        rows, error = [], ''
        for page in range(self.SM_MAX_PAGES):
            if is_cancelled():
                break
            # Shares the Ring Search throttle so the two never hit Spansh back to back
            wait = 1.5 - (time.time() - getattr(self, '_last_spansh_call', 0))
            if wait > 0:
                time.sleep(wait)
            self._last_spansh_call = time.time()
            try:
                response = tracked_request('spansh', requests.post, SPANSH_BODIES_URL,
                                           json=self._sm_payload(reference, max_distance, body_type,
                                                                 volcanic_only, page),
                                           timeout=30)
                response.raise_for_status()
                results = response.json().get('results') or []
            except requests.exceptions.Timeout:
                error = t('ring_finder.spansh_timeout')
                break
            except (requests.exceptions.RequestException, ValueError):
                error = t('ring_finder.spansh_error')
                break
            rows.extend(row for row in map(self._sm_body_row, results) if row['locations'] > 0)
            if (len(results) < self.SM_PAGE_SIZE
                    or (results[-1].get('distance') or 0) >= max_distance):
                break
        status = "offline" if error else "online"
        self.parent.after(0, lambda: self._update_spansh_status(status))
        return rows, error

    @staticmethod
    def _sm_mined_text(minerals: dict) -> str:
        """Tonnes refined in the Rhino on this body; the total leads so the column sorts by it.
        Empty when nothing was mined, like Last Mined in the Hotspots view."""
        if not minerals:
            return ''
        from localization import get_abbr
        parts = sorted(minerals.items(), key=lambda item: (-item[1], item[0]))
        if len(parts) == 1:
            return f"{parts[0][1]:,} t {get_abbr(parts[0][0])}"
        total = sum(minerals.values())
        return f"{total:,} t: " + ", ".join(f"{get_abbr(name)} {tonnes:,}" for name, tonnes in parts)

    @staticmethod
    def _sm_date_text(utc_text: str) -> str:
        """Local date and time; year first so the column sorts by date."""
        if not utc_text:
            return ''
        try:
            from datetime import datetime, timezone
            moment = datetime.strptime(utc_text, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
            return moment.astimezone().strftime('%Y-%m-%d %H:%M')
        except (ValueError, OSError):
            return utc_text

    def _sm_show_results(self, rows: list, hint: str = ''):
        sm = self._sm
        sm['hint'] = hint
        sm['count'] = len(rows)
        self._sm_fill(rows)

    def _sm_fill(self, rows: list):
        sm = self._sm
        tree = self._sm_tree
        tree.delete(*tree.get_children())
        sm['system_by_row'].clear()
        sm['row_data'].clear()
        for r in rows:
            ls = r.get('ls')
            row_id = tree.insert("", "end", values=(
                r['system'], r['body'] or '-', self._sm_label('surface_body_types', r['body_type']),
                self._sm_label('surface_volcanism', r['volcanism']) if r['volcanism']
                else t('ring_finder.surface_volcanism_unknown'), r['locations'],
                self._sm_mined_text(r.get('mined')), self._sm_date_text(r.get('last_mined')),
                f"{float(r['distance']):.1f}" if r['distance'] is not None else '-',
                f"{int(float(ls)):,}" if ls is not None else '-',
                self._bp_pp_text({'controlling_power': r['power'], 'power_state': r['power_state']}),
                self._format_data_age(r['updated']),
                "⭐" if r.get('favourite') else "", "💬" if r.get('comment') else ""))
            sm['system_by_row'][row_id] = r['system']
            sm['row_data'][row_id] = {'system': r['system'], 'body': r['body'],
                                      'favourite': bool(r.get('favourite')), 'comment': r.get('comment') or ''}
        self._sm_sorter.reapply()
        self._sm_refresh_controls()

    # --- favourite and comment -----------------------------------------------------

    def _sm_selected_row(self):
        sel = self._sm_tree.selection()
        return sel[0] if sel and sel[0] in self._sm['row_data'] else None

    def _sm_toggle_favourite(self):
        row_id = self._sm_selected_row()
        if not row_id:
            return
        data = self._sm['row_data'][row_id]
        if self.user_db.set_surface_favourite(data['system'], data['body'], not data['favourite']):
            data['favourite'] = not data['favourite']
            self._sm_tree.set(row_id, "Fav", "⭐" if data['favourite'] else "")

    def _sm_edit_comment(self):
        row_id = self._sm_selected_row()
        if not row_id:
            return
        data = self._sm['row_data'][row_id]

        def on_save(text):
            if self.user_db.set_surface_comment(data['system'], data['body'], text):
                data['comment'] = text
                if self._sm_tree.exists(row_id):
                    self._sm_tree.set(row_id, "Comment", "💬" if text else "")

        self._open_comment_editor(f"{data['system']} - {data['body']}", data['comment'], on_save)

    # --- row actions ---------------------------------------------------------------

    def _sm_copy(self, system: str):
        if system:
            self.parent.clipboard_clear()
            self.parent.clipboard_append(system)
            self.parent.update_idletasks()

    def _sm_set_reference(self, system: str):
        """Make the row's system the Reference System and search again around it."""
        if system:
            self.system_var.set(system)
            self._sm_start()

    def _sm_on_click(self, event):
        """A click copies the system."""
        row_id = self._sm_tree.identify_row(event.y)
        if row_id:
            self._sm_tree.selection_set(row_id)
            self._sm_copy(self._sm['system_by_row'].get(row_id, ''))

    def _sm_on_double_click(self, event):
        """The System cell opens the system on Inara; the Comment cell edits the comment."""
        tree = self._sm_tree
        if tree.identify_region(event.x, event.y) != "cell":
            return
        row_id = tree.identify_row(event.y)
        if not row_id:
            return
        column = displayed_column(tree, tree.identify_column(event.x))
        if column == "System":
            self._bp_open_url("https://inara.cz/elite/starsystem/?search={}", self._sm['system_by_row'].get(row_id, ''))
        elif column == "Comment":
            tree.selection_set(row_id)
            self._sm_edit_comment()

    def _sm_on_right_click(self, event):
        row_id = self._sm_tree.identify_row(event.y)
        if row_id and self._sm['system_by_row'].get(row_id):
            self._sm_tree.selection_set(row_id)
            data = self._sm['row_data'].get(row_id, {})
            self._sm_row_menu.entryconfig(self._sm_menu_fav_index, label=t(
                'context_menu.remove_favourite' if data.get('favourite') else 'context_menu.mark_favourite'))
            self._sm_row_menu.entryconfig(self._sm_menu_comment_index, label=t(
                'context_menu.edit_comment' if data.get('comment') else 'context_menu.add_comment'))
            try:
                self._sm_row_menu.tk_popup(event.x_root, event.y_root)
            finally:
                self._sm_row_menu.grab_release()
