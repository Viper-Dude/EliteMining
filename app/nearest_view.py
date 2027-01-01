# -*- coding: utf-8 -*-
"""
Nearest view of the Hotspots Finder: the nearest known hotspots of one mineral, numbered so
the player can pick one by voice. Searches from VoiceAttack are also answered with speech and
on the text overlay. Mixed into RingFinder (ring_finder.py).
"""
import logging
import threading
import time
import tkinter as tk
from tkinter import ttk

import announcer
from app_utils import add_plot_in_game_item
from column_visibility_helper import displayed_column
from core.constants import MENU_COLORS
from nearest_search import NEAREST_MAX_DISTANCE, UNKNOWN_VALUES, NearestResults, find_nearest
from ring_finder_search import APP_SIGNAL_NAMES, SPANSH_HOTSPOT_SIGNALS
from ui.striped_treeview import StripedTreeview
from ui.table_sort import TableSorter

try:
    from localization import t, get_material
except Exception:
    def t(key, **kwargs):
        return key
    def get_material(name):
        return name

# Same logger name as ring_finder.py so log lines keep their source
log = logging.getLogger('ring_finder')

# English database names of the 13 hotspot minerals
NEAREST_MINERALS = tuple(APP_SIGNAL_NAMES.get(name, name) for name in SPANSH_HOTSPOT_SIGNALS)
# VoiceAttack commands arrive in upper case
SPOKEN_MINERALS = {**{name.upper(): name for name in NEAREST_MINERALS}, 'LTD': 'Low Temperature Diamonds'}


class NearestMixin:
    NEAREST_COLUMNS = ("Option", "System", "Dist", "Ring", "Ring Type", "Hotspots", "Reserve", "LS")
    NEAREST_DEFAULT_WIDTHS = {"Option": 70, "System": 220, "Dist": 80, "Ring": 130, "Ring Type": 100,
                              "Hotspots": 90, "Reserve": 110, "LS": 80}

    def _build_nearest_view(self, parent, bg: str, tree_bg: str, tree_fg: str):
        import tkinter.font as tkfont
        from config import scaled_font, scaled_px, load_theme

        self._nearest = NearestResults()
        self._nearest_mineral = ''  # mineral and start system of the newest search
        self._nearest_system = ''
        self._nearest_problem = ''  # why the newest search could not run
        self._nearest_system_by_row = {}

        frame = ttk.Frame(parent)
        self._nearest_frame = frame

        self._nearest_columns_btn = self._cv_add_columns_button(self._results_header, 'nearest')
        self._nearest_columns_btn.pack_forget()  # shown with this view only

        top_row = tk.Frame(frame, bg=bg)
        top_row.pack(fill="x", padx=(0, 5), pady=(5, 4))
        ttk.Label(top_row, text=t('ring_finder.mineral') + ':').pack(side="left", padx=(0, 4))
        self._nearest_mineral_names = dict(sorted(
            (self._format_material_for_display(name), name) for name in NEAREST_MINERALS))
        labels = tuple(self._nearest_mineral_names)
        self._nearest_mineral_var = tk.StringVar(value=labels[0])
        mineral_combo = ttk.Combobox(top_row, textvariable=self._nearest_mineral_var, width=16, state="readonly",
                                     values=labels)
        mineral_combo.pack(side="left", padx=(0, 8))
        mineral_combo.bind('<<ComboboxSelected>>', lambda e: mineral_combo.selection_clear(), add='+')
        self._rf_button(top_row, text=t('ring_finder.nearest_find'), **self._view_button_style(),
                        command=self._nearest_on_search).pack(side="left")

        # Both lines sit under the table; packed first so a low window never clips them
        ttk.Label(frame, text=t('ring_finder.nearest_voice_help'), font=scaled_font(9), justify="left",
                  wraplength=scaled_px(900)).pack(side="bottom", anchor="w", padx=5, pady=(2, 4))
        self._nearest_result_label = ttk.Label(frame, text="", font=scaled_font(9, "bold"))
        self._nearest_result_label.pack(side="bottom", anchor="w", padx=5, pady=(2, 0))

        tree_frame = ttk.Frame(frame, relief="solid", borderwidth=1)
        tree_frame.pack(fill="both", expand=True, padx=5, pady=(0, 2))

        columns = self.NEAREST_COLUMNS
        tree = StripedTreeview(tree_frame, columns=columns, show="headings", selectmode="browse",
                               style="RingFinder.Treeview")
        self._nearest_tree = tree
        self._nearest_sorter = TableSorter(tree)
        column_labels = {
            "Option": t('ring_finder.nearest_col_option'),
            "System": t('ring_finder.col_system'),
            "Dist": t('ring_finder.col_dist'),
            "Ring": t('ring_finder.col_location'),
            "Ring Type": t('ring_finder.col_type'),
            "Hotspots": t('ring_finder.col_hotspots'),
            "Reserve": t('ring_finder.col_reserve'),
            "LS": t('ring_finder.col_ls'),
        }
        heading_font = tkfont.Font(font=scaled_font(9, "bold"))
        default_widths = {}
        for col in columns:
            tree.heading(col, text=column_labels[col], anchor="w")
            min_w = max(heading_font.measure(column_labels[col]) + scaled_px(24), scaled_px(50))
            default_widths[col] = max(scaled_px(self.NEAREST_DEFAULT_WIDTHS[col]), min_w)
            tree.column(col, width=default_widths[col], minwidth=min_w, anchor="w", stretch=False)
        self.setup_column_visibility(tree=tree, columns=columns, default_widths=default_widths,
                                     config_key='nearest', use_displaycolumns=True, allow_reorder=True,
                                     persist_widths=True)

        v_scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        h_scrollbar = ttk.Scrollbar(tree_frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=v_scrollbar.set, xscrollcommand=h_scrollbar.set)
        tree.grid(row=0, column=0, sticky="nsew")
        v_scrollbar.grid(row=0, column=1, sticky="ns")
        h_scrollbar.grid(row=1, column=0, sticky="ew")
        tree_frame.grid_columnconfigure(0, weight=1)
        tree_frame.grid_rowconfigure(0, weight=1)

        self._nearest_overlay = tk.Frame(tree_frame, bg=tree_bg)
        self._nearest_overlay_label = tk.Label(self._nearest_overlay, text="", bg=tree_bg, fg=tree_fg,
                                               font=scaled_font(10), justify="center", wraplength=scaled_px(600))
        self._nearest_overlay_label.place(relx=0.5, rely=0.5, anchor="center")
        self._nearest_overlay.grid(row=0, column=0, sticky="nsew")

        menu_colors = dict(bg=MENU_COLORS["bg"], fg=MENU_COLORS["fg"],
                           activebackground=MENU_COLORS["activebackground"],
                           activeforeground=MENU_COLORS["activeforeground"])
        if load_theme() == "elite_orange":
            menu_colors = dict(bg="#1e1e1e", fg="#ff8c00", activebackground="#ff6600", activeforeground="#000000")
        self._nearest_row_menu = tk.Menu(frame, tearoff=0, font=scaled_font(9), **menu_colors)

        def selected_system():
            selection = tree.selection()
            return self._nearest_system_by_row.get(selection[0], '') if selection else ''

        add_plot_in_game_item(self._nearest_row_menu, frame.winfo_toplevel(), selected_system)
        self._nearest_row_menu.add_command(
            label=t('context_menu.plot_route'),
            command=lambda: frame.winfo_toplevel().route_tab.plot_to_system(selected_system(), source_view="nearest"))

        tree.bind("<Button-1>", self._nearest_on_click)
        tree.bind("<Double-1>", self._nearest_on_double_click)
        if not hasattr(self, '_context_handlers'):
            self._context_handlers = {}
        self._context_handlers['nearest'] = self._nearest_on_right_click
        self._nearest_fill()

    # --- searching -----------------------------------------------------------------

    def _nearest_on_search(self):
        reference = self.system_var.get().strip()
        self._nearest_start(self._nearest_mineral_names[self._nearest_mineral_var.get()],
                            self._saved_system_spelling(reference) if reference else '',
                            t('ring_finder.enter_reference_system'))

    def _nearest_start(self, mineral: str, system: str, no_system_text: str, voice: bool = False):
        """Start a search; any search still running is dropped when it finishes."""
        number = self._nearest.start()
        self._nearest_mineral, self._nearest_system, self._nearest_problem = mineral, system, ''
        if not system:
            self._nearest_finish(number, [], False, no_system_text, voice)
            return
        self._nearest_fill()
        if voice:
            self._nearest_reply(self._nearest_searching_text())
        main_app = self._nearest_main_app()
        coords = None
        # The journal knows where the player is even when no database has the system
        if main_app is not None and system == main_app.get_current_system() and main_app.current_system_coords:
            coords = dict(zip('xyz', main_app.current_system_coords))
        threading.Thread(target=self._nearest_worker, args=(number, mineral, system, coords, voice),
                         daemon=True).start()

    def _nearest_worker(self, number: int, mineral: str, system: str, coords, voice: bool):
        def is_cancelled():
            return not self._nearest.is_newest(number)

        rows, local_only, problem = [], False, ''
        try:
            wait_start = time.time()
            while not self.db_ready and time.time() - wait_start < 5.0:
                time.sleep(0.1)
            coords = coords or self._lookup_system_coords(system, is_cancelled=is_cancelled)
            if coords:
                rows, local_only = find_nearest(self, mineral, system, coords=coords, is_cancelled=is_cancelled)
            else:
                problem = t('ring_finder.nearest_no_position')
        except Exception:
            log.exception("Nearest search failed")
            problem = t('ring_finder.nearest_failed')
        self.parent.after(0, self._nearest_finish, number, rows, local_only, problem, voice)

    def _nearest_finish(self, number: int, rows: list, local_only: bool, problem: str, voice: bool):
        if not self._nearest.finish(number, rows, local_only):
            return
        self._nearest_problem = problem
        self._nearest_fill()
        if voice:
            self._nearest_reply_results()

    # --- table ---------------------------------------------------------------------

    def _nearest_fill(self):
        results = self._nearest
        tree = self._nearest_tree
        tree.delete(*tree.get_children())
        self._nearest_system_by_row.clear()
        for option, row in enumerate(results.rows, 1):
            ls = row.get('ls_distance')
            row_id = tree.insert("", "end", values=(
                option, row['systemName'], row['distance'], self._ring_location_display(row['systemName'], row['ring']),
                self._nearest_ring_type(row) or '-', row['count'], row.get('reserve') or '-', f"{int(float(ls)):,}" if ls is not None else '-'))
            self._nearest_system_by_row[row_id] = row['systemName']
        self._nearest_sorter.reapply()

        line = ''
        if results.rows:
            line = self._nearest_title()
            if results.local_only:
                line += f"  ·  {t('ring_finder.nearest_local_only')}"
        self._nearest_result_label.config(text=line)
        if results.rows:
            self._nearest_overlay.grid_remove()
            return
        if results.searching:
            text = self._nearest_searching_text()
        elif self._nearest_mineral:
            text = self._nearest_empty_text()
        else:
            text = t('ring_finder.nearest_empty')
        self._nearest_overlay_label.configure(text=text)
        self._nearest_overlay.grid()
        self._nearest_overlay.tkraise()

    def _nearest_on_click(self, event):
        """A click copies the system, like the other views."""
        row_id = self._nearest_tree.identify_row(event.y)
        if row_id:
            self._nearest_tree.selection_set(row_id)
            self._bm_copy(self._nearest_system_by_row.get(row_id, ''))

    def _nearest_on_double_click(self, event):
        """The System cell opens the system on Inara and saves its newer PowerPlay information."""
        tree = self._nearest_tree
        row_id = tree.identify_row(event.y)
        if (row_id and tree.identify_region(event.x, event.y) == "cell"
                and displayed_column(tree, tree.identify_column(event.x)) == "System"):
            self._open_inara_and_check_pp(self._nearest_system_by_row.get(row_id, ''), lambda system, result: None)

    def _nearest_on_right_click(self, event):
        row_id = self._nearest_tree.identify_row(event.y)
        if row_id:
            self._nearest_tree.selection_set(row_id)
            try:
                self._nearest_row_menu.tk_popup(event.x_root, event.y_root)
            finally:
                self._nearest_row_menu.grab_release()

    # --- texts ---------------------------------------------------------------------

    def _nearest_searching_text(self) -> str:
        return t('ring_finder.nearest_searching').format(mineral=get_material(self._nearest_mineral))

    def _nearest_title(self) -> str:
        return t('ring_finder.nearest_title').format(mineral=get_material(self._nearest_mineral),
                                                     system=self._nearest_system)

    def _nearest_empty_text(self) -> str:
        if self._nearest_problem:
            return self._nearest_problem
        text = t('ring_finder.nearest_none').format(mineral=get_material(self._nearest_mineral),
                                                    distance=int(NEAREST_MAX_DISTANCE))
        return f"{text} {t('ring_finder.nearest_local_only')}" if self._nearest.local_only else text

    @staticmethod
    def _nearest_hotspots_text(count: int) -> str:
        return t('ring_finder.nearest_hotspot_one' if count == 1 else 'ring_finder.nearest_hotspot_many').format(
            count=count)

    @staticmethod
    def _nearest_ring_type(row: dict) -> str:
        ring_type = row.get('ring_type')
        return '' if ring_type in UNKNOWN_VALUES else ring_type

    def _nearest_say_option(self, option: int, row: dict) -> str:
        ring_type = self._nearest_ring_type(row)
        hotspots = self._nearest_hotspots_text(row['count'])
        if ring_type:
            hotspots = f"{t('ring_finder.nearest_say_ring').format(ring_type=ring_type)}, {hotspots}"
        return t('ring_finder.nearest_say_option').format(
            option=option, distance=round(float(row['distance'])), hotspots=hotspots)

    def _nearest_speech(self) -> str:
        """The list without system names, which speech gets wrong."""
        parts = [t('ring_finder.nearest_say_title').format(mineral=get_material(self._nearest_mineral))]
        parts += [self._nearest_say_option(option, row) for option, row in enumerate(self._nearest.rows, 1)]
        if self._nearest.local_only:
            parts.append(t('ring_finder.nearest_local_only'))
        return ' '.join(parts)

    def _nearest_overlay_text(self) -> str:
        cells = [(f"{option}.", row['systemName'], f"{row['distance']} LY",
                  self._ring_location_display(row['systemName'], row['ring']),
                  self._nearest_ring_type(row) or '-', self._nearest_hotspots_text(row['count']))
                 for option, row in enumerate(self._nearest.rows, 1)]
        widths = [max(map(len, column)) for column in zip(*cells)]
        lines = [self._nearest_title()]
        lines += ['  '.join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in cells]
        if self._nearest.local_only:
            lines.append(t('ring_finder.nearest_local_only'))
        return '\n'.join(lines)

    # --- voice requests ------------------------------------------------------------

    def _nearest_main_app(self):
        return getattr(getattr(self, 'prospector_panel', None), 'main_app', None)

    def _nearest_reply(self, speech: str, overlay: str = None):
        """Answer a voice request. The overlay follows its own settings; Voice Feedback
        silences only the spoken part."""
        main_app = self._nearest_main_app()
        # Wide enough to keep each option on one line at the larger text sizes
        main_app.text_overlay.show_message(overlay or speech, wrap_width=1300)
        if main_app.toggle_vars["Voice Feedback"].get():
            announcer.say(speech)

    def _nearest_reply_results(self):
        if self._nearest.rows:
            self._nearest_reply(self._nearest_speech(), self._nearest_overlay_text())
        else:
            self._nearest_reply(self._nearest_empty_text())

    def _nearest_voice_search(self, spoken: str):
        mineral = SPOKEN_MINERALS.get(spoken.strip())
        if mineral is None:
            log.warning(f"Nearest search: unknown mineral '{spoken}'")
            return
        main_app = self._nearest_main_app()
        main_app.switch_to_tab('hotspots_finder')
        self._show_results_view('nearest')
        self._nearest_start(mineral, main_app.get_current_system() or '',
                            t('ring_finder.nearest_no_current_system'), voice=True)

    def _nearest_voice_repeat(self):
        if self._nearest.searching:
            self._nearest_reply(t('ring_finder.nearest_still_searching'))
        elif not self._nearest_mineral:
            self._nearest_reply(t('ring_finder.nearest_no_results_yet'))
        else:
            self._nearest_reply_results()

    def _nearest_voice_plot(self, option: int, in_game: bool):
        """Plot to a listed option, in the game or in the Route tab."""
        row, problem = self._nearest.option(option)
        if problem == 'not_listed':
            last = len(self._nearest.rows)
            key = 'ring_finder.nearest_only_one' if last == 1 else 'ring_finder.nearest_not_listed'
            self._nearest_reply(t(key).format(option=option, last=last))
        elif problem:
            self._nearest_voice_repeat()  # says it is still searching, or why there is no list
        elif in_game:
            self._nearest_main_app().route_tab.plot_in_game(row['systemName'], notify=self._nearest_reply)
        else:
            self._nearest_main_app().route_tab.plot_to_system(row['systemName'], source_view="nearest")
