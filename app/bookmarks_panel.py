"""Mining > Bookmarks: bookmark file, panel, filters, Add/Edit Bookmark dialog and right-click menu
(moved from prospector_panel.py). Mixed into ProspectorPanel."""

import datetime as dt
import json
import logging
import os
import re
import tempfile
import tkinter as tk
from tkinter import ttk

from app_utils import centered_askyesno, centered_message, get_app_icon_path
from column_visibility_helper import displayed_column
from config import scaled_font, scaled_px
from journal_parser import JournalParser
from mining_statistics import session_date
from path_utils import open_path
from ui.checkbox_dropdown import CheckboxDropdown
from ui.striped_treeview import StripedTreeview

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


class BookmarksPanelMixin:
    # --- Mining Bookmarks System ---
    def _load_bookmarks(self) -> None:
        """Load bookmarks from JSON file"""
        try:
            if os.path.exists(self.bookmarks_file):
                with open(self.bookmarks_file, 'r', encoding='utf-8') as f:
                    self.bookmarks_data = json.load(f)
            else:
                self.bookmarks_data = []
        except Exception as e:
            log.error(f"Error loading bookmarks: {e}")
            self.bookmarks_data = []

    def _save_bookmarks(self, bookmarks=None) -> bool:
        temp_path = None
        try:
            folder = os.path.dirname(self.bookmarks_file) or '.'
            os.makedirs(folder, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=folder,
                                             delete=False) as f:
                temp_path = f.name
                json.dump(self.bookmarks_data if bookmarks is None else bookmarks,
                          f, indent=2, ensure_ascii=False)
            os.replace(temp_path, self.bookmarks_file)
            return True
        except Exception as e:
            log.exception("Error saving bookmarks")
            centered_message(self.winfo_toplevel(), t('dialogs.error'),
                             t('bookmarks.save_failed').format(error=e), icon='error')
            return False
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    log.warning("Could not remove temporary bookmarks file: %s", temp_path)

    def _bookmark_location_key(self, system, body):
        from user_database import UserDatabase
        system = ' '.join(system.split())
        body = UserDatabase._normalize_body_name(' '.join(body.split()), system)
        return system.casefold(), body.casefold()

    def _find_bookmark(self, system, body, exclude=None):
        key = self._bookmark_location_key(system, body)
        for index, bookmark in enumerate(self.bookmarks_data):
            if index != exclude and self._bookmark_location_key(bookmark.get('system', ''), bookmark.get('body', '')) == key:
                return index
        return None

    def _bookmark_ring_type(self, value):
        aliases = {'metallisch': 'Metallic', 'felsig': 'Rocky', 'eisig': 'Icy', 'metallreich': 'Metal Rich'}
        aliases.update({value.casefold(): value for value in ('Metallic', 'Rocky', 'Icy', 'Metal Rich')})
        name = value.strip().replace('-', ' ')
        return aliases.get(name.casefold(), name)

    def _bookmark_material_key(self, value):
        canonical = JournalParser.normalize_material_name(to_english(value).replace('-', ' '))
        return get_abbr(canonical).casefold()

    def _bookmark_materials_display(self, materials):
        names = []
        for name in materials.split(','):
            if not name.strip():
                continue
            canonical = self._canonical_material_name(name)
            names.append(get_abbr(canonical) if canonical == 'Low Temperature Diamonds' else get_material(canonical))
        return ', '.join(names)

    def _bookmark_yield(self, bookmark, mineral=''):
        value = bookmark.get('avg_yield', '')
        if mineral:
            value = next((rate for name, rate in bookmark.get('mineral_tph', {}).items()
                          if self._bookmark_material_key(name) == self._bookmark_material_key(mineral)), None)
        try:
            import math
            value = float(str(value).replace(' T/hr', '').replace(',', '').strip())
            return value if math.isfinite(value) else None
        except (ValueError, TypeError):
            return None

    def _bookmark_screenshot_folder(self, bookmark):
        from path_utils import get_bookmark_screenshots_dir
        folder = bookmark.get('screenshot_folder') or re.sub(r'[\\/:*?"<>|]', '_',
                     f"{bookmark.get('system', '')}_{bookmark.get('body', '')}")
        return os.path.join(get_bookmark_screenshots_dir(), folder)

    def _bookmark_screenshot_paths(self, bookmark):
        folder = self._bookmark_screenshot_folder(bookmark)
        return [os.path.join(folder, name) for name in bookmark.get('screenshots', [])]

    def _cleanup_bookmark_screenshots(self, paths):
        referenced = {os.path.normcase(os.path.abspath(path)) for bookmark in self.bookmarks_data
                      for path in self._bookmark_screenshot_paths(bookmark)}
        for path in set(paths):
            if os.path.normcase(os.path.abspath(path)) in referenced:
                continue
            try:
                if os.path.isfile(path):
                    os.remove(path)
                folder = os.path.dirname(path)
                if os.path.isdir(folder) and not os.listdir(folder):
                    os.rmdir(folder)
            except OSError:
                log.exception("Could not remove bookmark screenshot: %s", path)

    def _commit_bookmark(self, bookmark, bookmark_index, screenshots):
        import shutil
        import uuid
        previous = self.bookmarks_data[bookmark_index] if bookmark_index is not None else None
        conflict = self._find_bookmark(bookmark['system'], bookmark['body'], exclude=bookmark_index)
        if conflict is not None and (previous is None or
                self._bookmark_location_key(previous['system'], previous['body']) !=
                self._bookmark_location_key(bookmark['system'], bookmark['body'])):
            centered_message(self.winfo_toplevel(), t('dialogs.error'), t('bookmarks.location_exists'), icon='error')
            return False
        bookmark = dict(bookmark)
        bookmark['screenshot_folder'] = (os.path.basename(self._bookmark_screenshot_folder(previous))
                                         if previous else uuid.uuid4().hex)
        folder = self._bookmark_screenshot_folder(bookmark)
        copied = []
        filenames = []
        try:
            reserved = {entry['filename'].casefold() for entry in screenshots}
            for entry in screenshots:
                name = entry['filename']
                if entry['is_pending_add']:
                    os.makedirs(folder, exist_ok=True)
                    base, ext = os.path.splitext(name)
                    counter = 1
                    while os.path.exists(os.path.join(folder, name)) or name.casefold() in {n.casefold() for n in filenames}:
                        name = f"{base}_{counter}{ext}"
                        counter += 1
                        while name.casefold() in reserved:
                            name = f"{base}_{counter}{ext}"
                            counter += 1
                    dest = os.path.join(folder, name)
                    copied.append(dest)
                    shutil.copy2(entry['path'], dest)
                filenames.append(name)
            bookmark['screenshots'] = filenames
            updated = list(self.bookmarks_data)
            if bookmark_index is None:
                updated.append(bookmark)
            else:
                updated[bookmark_index] = bookmark
            if not self._save_bookmarks(updated):
                self._cleanup_bookmark_screenshots(copied)
                return False
        except Exception as e:
            self._cleanup_bookmark_screenshots(copied)
            log.exception("Could not save bookmark screenshots")
            centered_message(self.winfo_toplevel(), t('dialogs.error'),
                             t('bookmarks.save_failed').format(error=e), icon='error')
            return False
        self.bookmarks_data = updated
        if previous:
            self._cleanup_bookmark_screenshots(self._bookmark_screenshot_paths(previous))
        return True

    def _create_bookmarks_panel(self, parent: ttk.Widget) -> None:
        """Create the bookmarks panel interface"""
        from config import load_theme, load_ui_scale
        _bm_theme = load_theme()
        _bm_modern = _bm_theme in ("modern", "modern_slate", "modern_orange")
        table_row = 3 if _bm_modern else 2
        # Create main frame with proper grid configuration
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)

        main_frame = ttk.Frame(parent)
        main_frame.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(0, weight=0)  # Title row
        main_frame.rowconfigure(1, weight=0)  # Filter frame
        main_frame.rowconfigure(table_row, weight=1)  # Treeview
        main_frame.rowconfigure(table_row + 1, weight=0)  # Horizontal scrollbar
        main_frame.rowconfigure(table_row + 2, weight=0)  # Buttons

        # Title row with help link
        title_row = ttk.Frame(main_frame)
        title_row.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 5))
        ttk.Label(title_row, text=t('bookmarks.title'), font=scaled_font(9, "bold")).pack(side="left")
        from ui.help_link import create_help_link
        create_help_link(title_row, "bookmarks", t('bookmarks.help_tooltip'), self.ToolTip).pack(side="left", padx=(6, 0))

        # Filter frame
        filter_frame = ttk.Frame(main_frame)
        filter_frame.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 4) if _bm_modern else (0, 24))
        
        ttk.Label(filter_frame, text=t('bookmarks.filter')).pack(side="left", padx=(0, 5))
        
        # Build localized filter options with internal keys
        self._bookmark_filter_options = [
            ("all_locations", t('bookmarks.all_locations')),
            ("high_yield", t('bookmarks.high_yield')),
            ("medium_yield", t('bookmarks.medium_yield')),
            ("low_yield", t('bookmarks.low_yield')),
            ("recent", t('bookmarks.recent')),
            ("visited_recent", t('bookmarks.visited_recent')),
            ("hotspot_locations", t('bookmarks.hotspot_locations')),
            ("no_overlap", t('bookmarks.no_overlap')),
            ("overlap_2x", t('bookmarks.overlap_2x')),
            ("overlap_3x", t('bookmarks.overlap_3x')),
        ]
        self._bookmark_filter_display_to_key = {display: key for key, display in self._bookmark_filter_options}
        bookmark_filter_display_values = [display for key, display in self._bookmark_filter_options]
        
        self.bookmark_filter_var = tk.StringVar(value=t('bookmarks.all_locations'))
        filter_combo = ttk.Combobox(filter_frame, textvariable=self.bookmark_filter_var, 
                                   values=bookmark_filter_display_values, 
                                   state="readonly", width=28)
        filter_combo.pack(side="left", padx=(0, 10))
        filter_combo.bind("<<ComboboxSelected>>", self._on_bookmark_filter_changed)
        filter_combo.bind("<<ComboboxSelected>>", lambda e: e.widget.selection_clear(), add='+')
        
        # Mineral filter
        from core.constants import MINING_COMMODITY_ORDER
        ttk.Label(filter_frame, text=t('bookmarks.mineral')).pack(side="left", padx=(10, 5))
        self.bookmark_mineral_combo = mineral_combo = CheckboxDropdown(
            filter_frame, {key: self._bookmark_materials_display(key) for key in MINING_COMMODITY_ORDER},
            t('bookmarks.all_minerals'), _bm_theme, load_ui_scale(), width=16,
            command=self._on_bookmark_filter_changed, allow_clear=True,
        )
        mineral_combo.pack(side="left", padx=(0, 10))

        # Ring type filter
        ttk.Label(filter_frame, text=t('bookmarks.type')).pack(side="left", padx=(10, 5))
        from localization import get_ring_types
        self.bookmark_ring_type_combo = ring_type_combo = CheckboxDropdown(
            filter_frame, {key: label for key, label in get_ring_types().items() if key != 'All'},
            t('bookmarks.all_types'), _bm_theme, load_ui_scale(), width=12,
            command=self._on_bookmark_filter_changed, allow_clear=True,
        )
        ring_type_combo.pack(side="left", padx=(0, 10))

        # Search box
        ttk.Label(filter_frame, text=t('bookmarks.search')).pack(side="left", padx=(10, 5))
        self.bookmark_search_var = tk.StringVar()
        search_entry = ttk.Entry(filter_frame, textvariable=self.bookmark_search_var, width=20)
        search_entry.pack(side="left", padx=(0, 5))
        search_entry.bind("<KeyRelease>", self._on_bookmark_search_changed)
        search_entry.bind("<FocusOut>", lambda e: e.widget.selection_clear())
        
        columns_parent = filter_frame
        if _bm_modern:
            columns_parent = ttk.Frame(main_frame)
            columns_parent.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 5))
        self._cv_add_columns_button(columns_parent, 'bookmarks')

        self.ToolTip(filter_combo, t('tooltips.bookmark_filter'))
        self.ToolTip(search_entry, t('tooltips.bookmark_search'))

        # Configure Bookmarks Treeview style (theme-aware)
        style = ttk.Style()
        
        if _bm_theme == "elite_orange":
            _bm_bg = "#1e1e1e"
            _bm_fg = "#ff8c00"
            _bm_hdr = "#1a1a1a"
            _bm_sel_bg = "#ff6600"
            _bm_sel_fg = "#000000"
            _bm_alt = "#252525"
        else:
            _bm_bg = "#1e1e1e"
            _bm_fg = "#e6e6e6"
            _bm_hdr = "#2a2a2a"
            _bm_sel_bg = "#0078d7"
            _bm_sel_fg = "#ffffff"
            _bm_alt = "#282828"
        
        style.configure("Bookmarks.Treeview",
                       rowheight=scaled_px(25),
                       borderwidth=1,
                       relief="solid",
                       bordercolor="#333333",
                       background=_bm_bg,
                       foreground=_bm_fg,
                       fieldbackground=_bm_bg)
        style.configure("Bookmarks.Treeview.Heading",
                       borderwidth=1,
                       relief="groove",
                       background=_bm_hdr,
                       foreground=_bm_fg,
                       padding=[5, 5],
                       anchor="w")
        style.map("Bookmarks.Treeview",
                 background=[('selected', _bm_sel_bg)],
                 foreground=[('selected', _bm_sel_fg)])
        
        style.layout("Bookmarks.Treeview.Heading", [
            ('Treeheading.cell', {'sticky': 'nswe'}),
            ('Treeheading.border', {'sticky':'nswe', 'children': [
                ('Treeheading.padding', {'sticky':'nswe', 'children': [
                    ('Treeheading.image', {'side':'right', 'sticky':''}),
                    ('Treeheading.text', {'sticky':'we'})
                ]})
            ]})
        ])

        # Create wrapper frame for bordered table
        tree_frame_bookmarks = ttk.Frame(main_frame, relief="solid", borderwidth=1)
        tree_frame_bookmarks.grid(row=table_row, column=0, sticky="nsew")
        tree_frame_bookmarks.grid_columnconfigure(0, weight=1)
        tree_frame_bookmarks.grid_rowconfigure(0, weight=1)

        # Create bookmarks treeview with multiple selection enabled
        self.bookmarks_tree = StripedTreeview(tree_frame_bookmarks, columns=("last_visited", "last_mined", "system", "body", "distance", "sol_dist", "hotspot", "reserve", "density", "materials", "avg_yield", "overlap", "res_site", "visits", "rating", "notes"), show="headings", height=16, selectmode="extended", style="Bookmarks.Treeview")
        self.bookmarks_tree.grid(row=0, column=0, sticky="nsew")
        
        # Configure row tags for alternating colors (theme-aware)
        self.bookmarks_tree.tag_configure('oddrow', background=_bm_bg, foreground=_bm_fg)
        self.bookmarks_tree.tag_configure('evenrow', background=_bm_alt, foreground=_bm_fg)
        
        # Force focus to ensure selection behavior works properly
        self.bookmarks_tree.focus_set()
        
        # Configure column headings
        self.bookmarks_tree.heading("last_visited", text=t('bookmarks.last_visited'), anchor="w")
        self.bookmarks_tree.heading("last_mined", text=t('bookmarks.last_mined'), anchor="w")
        self.bookmarks_tree.heading("system", text=t('bookmarks.system'), anchor="w")
        self.bookmarks_tree.heading("body", text=t('bookmarks.location'), anchor="w")
        self.bookmarks_tree.heading("distance", text=t('bookmarks.distance'), anchor="w")
        self.bookmarks_tree.heading("sol_dist", text=t('bookmarks.sol_distance'), anchor="w")
        self.bookmarks_tree.heading("hotspot", text=t('bookmarks.type'), anchor="w")
        self.bookmarks_tree.heading("reserve", text=t('bookmarks.reserve'), anchor="w")
        self.bookmarks_tree.heading("density", text=t('ring_finder.col_density'), anchor="w")
        self.bookmarks_tree.heading("visits", text=t('bookmarks.visits'), anchor="w")
        self.bookmarks_tree.heading("materials", text=t('bookmarks.minerals_found'), anchor="w")
        self.bookmarks_tree.heading("avg_yield", text=t('bookmarks.avg_yield'), anchor="w")
        self.bookmarks_tree.heading("overlap", text=t('bookmarks.overlap'), anchor="w")
        self.bookmarks_tree.heading("res_site", text=t('bookmarks.res_site'), anchor="w")
        self.bookmarks_tree.heading("rating", text=t('bookmarks.rating'), anchor="w")
        self.bookmarks_tree.heading("notes", text=t('bookmarks.notes'), anchor="w")
        
        from ui.tooltip import add_header_tooltips
        add_header_tooltips(self.bookmarks_tree, lambda col: t('tooltips.bookmark_avg_yield') if col == 'avg_yield' else '')

        # Configure column widths

        # minwidth is derived from the actual rendered header text width (at the
        # scaled heading font) rather than a fixed guess, so headers can never be
        # squeezed below what their own label needs, at any UI scale or language.
        import tkinter.font as _tkfont
        _bm_heading_font = _tkfont.Font(font=scaled_font(9, "bold"))
        _bm_base_widths = {"last_visited": 100, "last_mined": 100, "system": 180, "body": 120, "distance": 90, "sol_dist": 90,
                        "hotspot": 100, "reserve": 80, "density": 90,
                        "materials": 200, "avg_yield": 80, "overlap": 80, "res_site": 80, "visits": 60,
                        "rating": 70, "notes": 60}
        _bm_header_pad = scaled_px(24)  # header cell padding + sort-arrow space

        def _bm_min_for(col_name):
            header_text = self.bookmarks_tree.heading(col_name, "text")
            text_width = _bm_heading_font.measure(header_text) + _bm_header_pad
            return max(text_width, scaled_px(50))

        _bm_minwidths = {col: _bm_min_for(col) for col in _bm_base_widths}

        for col_name, base_width in _bm_base_widths.items():
            self.bookmarks_tree.column(col_name, width=max(scaled_px(base_width), _bm_minwidths[col_name]),
                                   minwidth=_bm_minwidths[col_name], stretch=False,
                                   anchor="w")

        # Setup column visibility for bookmarks
        self.setup_column_visibility(
            tree=self.bookmarks_tree,
            columns=("last_visited", "last_mined", "system", "body", "distance", "sol_dist", "hotspot", "reserve", "density", "materials", "avg_yield", "overlap", "res_site", "visits", "rating", "notes"),
            default_widths={col: max(scaled_px(w), _bm_minwidths[col]) for col, w in _bm_base_widths.items()},
            config_key='bookmarks',
            use_displaycolumns=True,
            allow_reorder=True
        )

        # Load saved column widths from config — but never let an old (pre-scale)
        # saved width sit below the current scaled minwidth, or headers get squeezed.
        try:
            from config import load_bookmarks_column_widths
            saved_widths = load_bookmarks_column_widths()
            if saved_widths:
                for col_name, width in saved_widths.items():
                    try:
                        current_minwidth = self.bookmarks_tree.column(col_name, "minwidth")
                        self.bookmarks_tree.column(col_name, width=max(width, current_minwidth))
                    except:
                        pass
        except Exception as e:
            print(f"[DEBUG] Could not load Bookmarks column widths: {e}")

        # Bind column resize event to save widths
        def save_bookmarks_widths(event=None):
            if not getattr(self, '_bookmark_resizing', False):
                return
            self._bookmark_resizing = False
            try:
                from config import save_bookmarks_column_widths
                widths = {}
                for col in ["last_visited", "last_mined", "system", "body", "distance", "sol_dist", "hotspot", "reserve", "density", "materials", "avg_yield", "overlap", "res_site", "visits", "rating", "notes"]:
                    try:
                        widths[col] = self.bookmarks_tree.column(col, "width")
                    except:
                        pass
                save_bookmarks_column_widths(widths)
            except Exception as e:
                print(f"[DEBUG] Could not save Bookmarks column widths: {e}")
        
        self.bookmarks_tree.bind("<ButtonRelease-1>", save_bookmarks_widths)
        # Deselect when clicking empty space
        self.bookmarks_tree.bind("<Button-1>", lambda e: self._deselect_on_empty_click(e, self.bookmarks_tree))

        # Add vertical scrollbar
        v_scrollbar = ttk.Scrollbar(tree_frame_bookmarks, orient="vertical", command=self.bookmarks_tree.yview)
        v_scrollbar.grid(row=0, column=1, sticky="ns")
        self.bookmarks_tree.configure(yscrollcommand=v_scrollbar.set)

        # Add horizontal scrollbar
        h_scrollbar = ttk.Scrollbar(main_frame, orient="horizontal", command=self.bookmarks_tree.xview)
        h_scrollbar.grid(row=table_row + 1, column=0, sticky="ew")
        self.bookmarks_tree.configure(xscrollcommand=h_scrollbar.set)

        # Add sorting functionality — persist sort state so refreshes re-apply it
        if not hasattr(self, '_bookmark_sort_dirs'):
            self._bookmark_sort_dirs = {}
        if not hasattr(self, '_bookmark_sort_col'):
            self._bookmark_sort_col = None
        for col in self.bookmarks_tree['columns']:
            self.bookmarks_tree.heading(col, command=lambda c=col: self._sort_bookmarks(c))

        # Buttons frame
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=table_row + 2, column=0, columnspan=2, pady=(8, 0), sticky="ew")
        
        # Add Bookmark button
        add_btn = tk.Button(button_frame, text=t('bookmarks.add_bookmark'), 
                           command=self._add_bookmark_dialog, 
                           bg="#2a5a2a", fg="#ffffff", 
                           activebackground="#3a6a3a", activeforeground="#ffffff",
                           relief="solid", bd=1, cursor="hand2", pady=3,
                           highlightbackground="#1a3a1a", highlightcolor="#1a3a1a")
        add_btn.pack(side="left", padx=(0, 6))
        self.ToolTip(add_btn, t('tooltips.add_bookmark'))
        
        # Edit Bookmark button
        edit_btn = tk.Button(button_frame, text=t('bookmarks.edit_bookmark'), 
                            command=self._edit_bookmark_dialog, 
                            bg="#4a4a2a", fg="#ffffff",
                            activebackground="#5a5a3a", activeforeground="#ffffff",
                            relief="solid", bd=1, cursor="hand2", pady=3,
                            highlightbackground="#2a2a1a", highlightcolor="#2a2a1a")
        edit_btn.pack(side="left", padx=(0, 6))
        self.ToolTip(edit_btn, t('tooltips.edit_bookmark'))
        
        # Delete Bookmark button
        delete_btn = tk.Button(button_frame, text=t('bookmarks.delete_bookmark'), 
                              command=self._delete_bookmark, 
                              bg="#5a2a2a", fg="#ffffff", 
                              activebackground="#6a3a3a", activeforeground="#ffffff",
                              relief="solid", bd=1, cursor="hand2", pady=3,
                              highlightbackground="#3a1a1a", highlightcolor="#3a1a1a")
        delete_btn.pack(side="left", padx=(0, 6))
        self.ToolTip(delete_btn, t('tooltips.delete_bookmark'))

        # Double-click to edit
        self.bookmarks_tree.bind("<Double-1>", self._on_bookmark_double_click)
        
        # Single-click handler for Notes column
        self.bookmarks_tree.bind("<Button-1>", self._on_bookmark_single_click, add="+")

        # Hover tooltip showing the note text
        from ui.cell_tooltip import attach_cell_tooltip
        attach_cell_tooltip(self.bookmarks_tree, "notes", self._bookmark_note_text)
        
        # Right-click context menu
        self._setup_bookmark_context_menu()
        
        # Load and display bookmarks
        self._sync_bookmark_last_mined()
        self._refresh_bookmarks()

    def _on_bookmark_filter_changed(self, event=None) -> None:
        self._refresh_bookmarks(reuse_derived=True)

    def _on_bookmark_search_changed(self, event=None) -> None:
        pending = getattr(self, '_bookmark_search_after', None)
        if pending:
            self.after_cancel(pending)
        def refresh():
            self._bookmark_search_after = None
            self._refresh_bookmarks(reuse_derived=True)
        self._bookmark_search_after = self.after(200, refresh)

    def _sort_bookmarks(self, col, toggle=True):
        reverse = self._bookmark_sort_dirs.get(col, False)
        if not toggle:
            reverse = not reverse
        def sort_key(item):
            value = self.bookmarks_tree.set(item, col)
            if col in ('last_mined', 'last_visited'):
                try:
                    return dt.datetime.strptime(value, '%Y-%m-%d')
                except ValueError:
                    return dt.datetime.min
            if col in ('avg_yield', 'distance', 'sol_dist', 'visits'):
                try:
                    return float(str(value).replace(' T/hr', '').replace(',', '').strip())
                except (ValueError, TypeError):
                    return float('-inf')
            return str(value).casefold()
        items = sorted(self.bookmarks_tree.get_children(''), key=sort_key, reverse=reverse)
        for index, item in enumerate(items):
            self.bookmarks_tree.move(item, '', index)
            self.bookmarks_tree.item(item, tags=('evenrow' if index % 2 == 0 else 'oddrow',))
        if toggle:
            self._bookmark_sort_dirs[col] = not reverse
        self._bookmark_sort_col = col
        from ui.sort_indicator import apply_sort_arrow
        apply_sort_arrow(self.bookmarks_tree, col, reverse)

    def _sync_bookmark_last_mined(self) -> None:
        """Advance each bookmark's Last Mined to its newest mining report date."""
        try:
            systems = list({b.get('system', '') for b in self.bookmarks_data if b.get('system')})
            lookup = self.get_last_mined_lookup(systems)
            if not lookup:
                return
            latest = {}
            for (system, body), (_display, ts_raw) in lookup.items():
                stamp = session_date(ts_raw)
                if stamp:
                    key = self._bookmark_location_key(system, body)
                    latest[key] = max(latest.get(key, ''), stamp.astimezone().strftime('%Y-%m-%d'))
            updated = [dict(bookmark) for bookmark in self.bookmarks_data]
            changed = False
            for bookmark in updated:
                report_date = latest.get(self._bookmark_location_key(bookmark.get('system', ''), bookmark.get('body', '')))
                if report_date and report_date > bookmark.get('last_mined', ''):
                    bookmark['last_mined'] = report_date
                    changed = True
            if changed and self._save_bookmarks(updated):
                self.bookmarks_data = updated
        except Exception as e:
            log.error(f"Bookmark last-mined sync failed: {e}")

    def _refresh_bookmarks(self, reuse_derived=False) -> None:
        """Refresh the bookmarks display with current filter/search"""
        pending = getattr(self, '_bookmark_search_after', None)
        if pending:
            self.after_cancel(pending)
            self._bookmark_search_after = None
        # Clear existing items
        for item in self.bookmarks_tree.get_children():
            self.bookmarks_tree.delete(item)
        
        # Get filter and search values
        filter_display = self.bookmark_filter_var.get() if hasattr(self, 'bookmark_filter_var') else t('bookmarks.all_locations')
        # Convert display value to internal key for filter logic
        filter_value = self._bookmark_filter_display_to_key.get(filter_display, "all_locations") if hasattr(self, '_bookmark_filter_display_to_key') else "all_locations"
        search_text = self.bookmark_search_var.get().lower() if hasattr(self, 'bookmark_search_var') else ""
        mineral_picker = getattr(self, 'bookmark_mineral_combo', None)
        minerals = mineral_picker.selected() if mineral_picker else []
        mineral_keys = {self._bookmark_material_key(name) for name in minerals}
        if len(minerals) == 1:
            yield_header = t('bookmarks.avg_yield_mineral').format(mineral=self._bookmark_materials_display(minerals[0]))
        elif minerals:
            yield_header = t('bookmarks.avg_yield_selected')
        else:
            yield_header = t('bookmarks.avg_yield_best')
        self.bookmarks_tree.heading("avg_yield", text=yield_header)
        import tkinter.font as _tkfont
        yield_header_width = _tkfont.Font(font=scaled_font(9, "bold")).measure(yield_header) + scaled_px(24)
        self.bookmarks_tree.column("avg_yield", minwidth=yield_header_width,
                                   width=max(self.bookmarks_tree.column("avg_yield", "width"), yield_header_width))

        ring_type_picker = getattr(self, 'bookmark_ring_type_combo', None)
        ring_types = set(ring_type_picker.selected()) if ring_type_picker else set()

        from ring_finder import translate_reserve_level, translate_ring_type
        user_db = getattr(getattr(self.main_app, 'cargo_monitor', None), 'user_db', None)
        ring_finder = getattr(self.main_app, 'ring_finder', None)
        bookmark_systems = sorted({b.get('system', '') for b in self.bookmarks_data if b.get('system')})
        current_system = self.main_app.get_current_system()
        cache_key = (tuple(bookmark_systems), current_system)
        cached = getattr(self, '_bookmark_derived', None) if reuse_derived else None
        if cached and cached[0] == cache_key:
            last_visit_dates, visit_counts, density_lookup, reserves, system_coords, current_coords = cached[1]
        else:
            last_visit_dates, visit_counts, density_lookup, reserves, system_coords, current_coords = {}, {}, {}, {}, {}, None
            if user_db:
                last_visit_dates = user_db.bulk_get_last_visit_dates(bookmark_systems)
                visit_counts = user_db.bulk_get_visit_counts(bookmark_systems)
                density_lookup = user_db.bulk_get_ring_density_for_rings(bookmark_systems)
                reserves = user_db.bulk_get_reserve_levels_for_rings(bookmark_systems)
            if ring_finder:
                def coords(system_name):
                    value = ring_finder.systems_data.get(system_name.lower()) or ring_finder._get_system_coords_from_galaxy_db(system_name)
                    if not value and user_db:
                        visited = user_db._get_coordinates_from_visited_systems(system_name)
                        value = dict(zip(('x', 'y', 'z'), visited)) if visited else None
                    return value
                system_coords = {name: coords(name) for name in bookmark_systems}
                current_coords = system_coords[current_system] if current_system in system_coords else (coords(current_system) if current_system else None)
            self._bookmark_derived = (cache_key, (last_visit_dates, visit_counts, density_lookup, reserves, system_coords, current_coords))

        row_index = 0
        for bookmark_index, bookmark in enumerate(self.bookmarks_data):
            if minerals:
                rates = (self._bookmark_yield(bookmark, name) for name in minerals)
                yield_value = max((rate for rate in rates if rate is not None), default=None)
            else:
                yield_value = self._bookmark_yield(bookmark)
            if filter_value in ('high_yield', 'medium_yield', 'low_yield'):
                if yield_value is None:
                    continue
                if filter_value == 'high_yield' and yield_value < 1000:
                    continue
                if filter_value == 'medium_yield' and not 500 <= yield_value < 1000:
                    continue
                if filter_value == 'low_yield' and not 100 <= yield_value < 500:
                    continue
            elif filter_value == "recent":
                last_mined = bookmark.get('last_mined', '')
                if last_mined:
                    try:
                        mined_date = dt.datetime.strptime(last_mined, '%Y-%m-%d')
                        days_ago = (dt.datetime.now() - mined_date).days
                        if days_ago > 30:
                            continue
                    except:
                        continue
                else:
                    continue
            elif filter_value == "visited_recent":
                last_visited = last_visit_dates.get(bookmark.get('system', ''), '')
                if not last_visited:
                    continue
                try:
                    if (dt.datetime.now() - dt.datetime.strptime(last_visited, '%Y-%m-%d')).days > 30:
                        continue
                except ValueError:
                    continue
            elif filter_value == "hotspot_locations":
                if not bookmark.get('materials', '').strip():
                    continue
            elif filter_value == "no_overlap":
                overlap_type = bookmark.get('overlap_type', '')
                if overlap_type != '':
                    continue
            elif filter_value == "overlap_2x":
                overlap_type = bookmark.get('overlap_type', '')
                if overlap_type != '2x':
                    continue
            elif filter_value == "overlap_3x":
                overlap_type = bookmark.get('overlap_type', '')
                if overlap_type != '3x':
                    continue
            
            if ring_types and self._bookmark_ring_type(bookmark.get('hotspot', '')) not in ring_types:
                continue

            if mineral_keys:
                materials = {self._bookmark_material_key(name.strip()) for name in bookmark.get('materials', '').split(',')}
                if mineral_keys.isdisjoint(materials):
                    continue

            materials_display = self._bookmark_materials_display(bookmark.get('materials', ''))

            # Apply search filter
            if search_text:
                searchable_text = f"{bookmark.get('system', '')} {bookmark.get('body', '')} {bookmark.get('hotspot', '')} {bookmark.get('materials', '')} {materials_display} {bookmark.get('last_mined', '')} {bookmark.get('notes', '')}".lower()
                if search_text not in searchable_text:
                    continue
            
            # Add to tree
            notes = bookmark.get('notes', '')
            # Combined notes + screenshots indicator is computed below after rating
            
            # Format overlap display as "Material Type" (e.g., "Plat 2x")
            target_material = bookmark.get('target_material', '')
            overlap_type = bookmark.get('overlap_type', '')
            if target_material and overlap_type:
                # Abbreviate material name for display
                mat_abbr = get_abbr(target_material)
                overlap_display = f"{mat_abbr} {overlap_type}"
            else:
                overlap_display = ''
            
            # Format RES site display as "Type Material" (e.g., "HAZ Plat")
            res_site = bookmark.get('res_site', '')
            res_material = bookmark.get('res_material', '')
            if res_site and res_material:
                mat_abbr = get_abbr(res_material)
                res_abbr = {'Hazardous': 'HAZ', 'High': 'High', 'Low': 'Low'}.get(res_site, res_site)
                res_display = f"{res_abbr} {mat_abbr}"
            elif res_site:
                res_display = res_site
            else:
                res_display = ''
            
            # Format rating as stars
            rating = bookmark.get('rating', 0)
            try:
                rating = int(rating)
            except:
                rating = 0
            rating_display = '★' * rating if rating > 0 else ''
            
            # Combined notes + screenshots indicator
            has_notes = bool(notes.strip())
            screenshots = bookmark.get('screenshots', [])
            has_screenshots = bool(screenshots)
            if has_notes and has_screenshots:
                notes_display = '💬📷'
            elif has_notes:
                notes_display = '💬'
            elif has_screenshots:
                notes_display = '📷'
            else:
                notes_display = ''

            yield_display = f"{yield_value:.1f} T/hr" if yield_value is not None else ''

            distance_display = sol_display = ''
            bm_coords = system_coords.get(bookmark.get('system', ''))
            if bm_coords:
                sol_display = f"{ring_finder._calculate_distance(bm_coords, {'x': 0, 'y': 0, 'z': 0}):.1f}"
                if current_coords:
                    distance_display = f"{ring_finder._calculate_distance(bm_coords, current_coords):.1f}"

            reserve_display = translate_reserve_level(reserves.get((bookmark.get('system', ''), user_db._normalize_body_name(bookmark.get('body', ''), bookmark.get('system', ''))), '')) if user_db else ''
            visits_display = visit_counts.get(bookmark.get('system', ''), 0) or ''
            _bm_sys, _bm_body = bookmark.get('system', ''), bookmark.get('body', '')
            density_key = density_lookup.get((_bm_sys, user_db._normalize_body_name(_bm_body, _bm_sys))) if user_db else None
            density_display = t(f'ring_finder.density_{density_key}') if density_key else ''

            tag = "evenrow" if row_index % 2 == 0 else "oddrow"
            self.bookmarks_tree.insert("", "end", iid=str(bookmark_index), values=(
                last_visit_dates.get(bookmark.get('system', ''), ''),
                bookmark.get('last_mined', ''),
                bookmark.get('system', ''),
                bookmark.get('body', ''),
                distance_display,
                sol_display,
                translate_ring_type(self._bookmark_ring_type(bookmark.get('hotspot', ''))),
                reserve_display,
                density_display,
                materials_display,
                yield_display,
                overlap_display,
                res_display,
                visits_display,
                rating_display,
                notes_display
            ), tags=(tag,))
            row_index += 1

        if not self._bookmark_sort_col:
            self._bookmark_sort_col = 'last_mined'
            self._bookmark_sort_dirs['last_mined'] = False
        self._sort_bookmarks(self._bookmark_sort_col, toggle=False)

    def _on_bookmark_double_click(self, event) -> None:
        """Handle double-click on bookmark tree - only edit if clicking on an item, not header"""
        # Check if click is on an actual item, not header
        item = self.bookmarks_tree.identify('item', event.x, event.y)
        if item:
            self.bookmarks_tree.selection_set(item)
            self._edit_bookmark_dialog()

    def _bookmark_note_text(self, item) -> str:
        return self.bookmarks_data[int(item)].get('notes', '')

    def _on_bookmark_single_click(self, event) -> None:
        """Handle single-click on bookmark tree - open edit dialog if clicking on Notes column"""
        self._bookmark_resizing = self.bookmarks_tree.identify_region(event.x, event.y) == 'separator'
        # Identify what was clicked
        item = self.bookmarks_tree.identify('item', event.x, event.y)
        column = self.bookmarks_tree.identify('column', event.x, event.y)
        
        # Check if clicking on Notes column and there's a valid item
        if item and displayed_column(self.bookmarks_tree, column) == 'notes':
            # Select the clicked item first
            self.bookmarks_tree.selection_set(item)
            self.bookmarks_tree.focus(item)
            
            # Open the edit bookmark dialog
            self._edit_bookmark_dialog()

    def _add_bookmark_dialog(self) -> None:
        """Show dialog to add new bookmark"""
        self._show_bookmark_dialog()

    def _edit_bookmark_dialog(self) -> None:
        """Show dialog to edit selected bookmark"""
        selection = self.bookmarks_tree.selection()
        if not selection:
            return
        
        bookmark_index = int(selection[0])
        self._show_bookmark_dialog(self.bookmarks_data[bookmark_index], bookmark_index)

    def _show_bookmark_dialog(self, bookmark_data=None, bookmark_index=None) -> None:
        """Show add/edit bookmark dialog"""
        if bookmark_index is None and bookmark_data:
            existing_index = self._find_bookmark(bookmark_data.get('system', ''), bookmark_data.get('body', ''))
            if existing_index is not None:
                if not centered_askyesno(self.winfo_toplevel(), t('bookmarks.edit_bookmark'),
                                        t('bookmarks.update_existing')):
                    return
                existing = self.bookmarks_data[existing_index]
                incoming = bookmark_data
                bookmark_data = dict(existing)
                for key in ('hotspot', 'materials', 'target_material', 'overlap_type', 'res_site', 'res_material'):
                    if incoming.get(key):
                        bookmark_data[key] = incoming[key]
                if incoming.get('avg_yield'):
                    bookmark_data['avg_yield'] = incoming['avg_yield']
                    bookmark_data['mineral_tph'] = incoming.get('mineral_tph', {})
                bookmark_data['last_mined'] = max(existing.get('last_mined', ''), incoming.get('last_mined', ''))
                bookmark_index = existing_index

        dialog = tk.Toplevel(self)
        dialog.withdraw()
        dialog.title(t('bookmarks.add_new_bookmark') if bookmark_index is None else t('bookmarks.edit_bookmark'))

        # Set app icon while withdrawn (avoid visual flicker)
        try:
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                dialog.iconbitmap(icon_path)
            elif icon_path and icon_path.endswith('.png'):
                dialog.iconphoto(False, tk.PhotoImage(file=icon_path))
        except Exception:
            pass

        dialog.resizable(False, False)
        
        frame = ttk.Frame(dialog, padding=10)
        frame.grid(row=0, column=0, sticky="nsew")
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(0, weight=1)
        
        # Add help text at the top
        help_frame = tk.Frame(frame, bg="#3a3a2a", relief="solid", bd=1)
        help_frame.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        
        help_text = tk.Label(help_frame, text="ℹ " + t('bookmarks.dialog_help'),
                            bg="#3a3a2a", fg="#e0e0e0",
                            font=scaled_font(8), wraplength=450, justify="left", padx=8, pady=6)
        help_text.pack(fill="x")
        
        # System field
        ttk.Label(frame, text=t('bookmarks.system') + ":").grid(row=1, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        system_var = tk.StringVar(value=bookmark_data.get('system', '') if bookmark_data else '')
        system_entry = ttk.Entry(frame, textvariable=system_var, width=35)
        system_entry.grid(row=1, column=1, sticky="w", pady=(0, 5))
        
        # Body field
        ttk.Label(frame, text=t('bookmarks.body_ring')).grid(row=2, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        body_var = tk.StringVar(value=bookmark_data.get('body', '') if bookmark_data else '')
        body_entry = ttk.Entry(frame, textvariable=body_var, width=35)
        body_entry.grid(row=2, column=1, sticky="w", pady=(0, 5))
        
        # Hotspot field - Ring Type dropdown
        ttk.Label(frame, text=t('bookmarks.ring_type')).grid(row=3, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        from ring_finder import translate_ring_type
        hotspot_var = tk.StringVar(value=translate_ring_type(self._bookmark_ring_type(bookmark_data.get('hotspot', ''))) if bookmark_data else '')
        hotspot_combo = ttk.Combobox(frame, textvariable=hotspot_var, width=32, state="readonly")
        hotspot_combo['values'] = ("", t('ring_finder.metallic'), t('ring_finder.rocky'), t('ring_finder.icy'), t('ring_finder.metal_rich'))
        hotspot_combo.grid(row=3, column=1, sticky="w", pady=(0, 5))
        
        # Density dropdown - stored per ring in the user database (shared with Ring Finder)
        ttk.Label(frame, text=t('ring_finder.col_density')).grid(row=4, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        _density_user_db = self.main_app.cargo_monitor.user_db if self.main_app and hasattr(self.main_app, 'cargo_monitor') else None
        _density_displays = {k: t(f'ring_finder.density_{k}') for k in ('low', 'medium', 'high', 'very_dense')}
        _density_by_display = {v: k for k, v in _density_displays.items()}
        _current_density = ''
        if bookmark_data and _density_user_db:
            _current_density = _density_user_db.get_ring_density(bookmark_data.get('system', ''), bookmark_data.get('body', '')) or ''
        density_var = tk.StringVar(value=_density_displays.get(_current_density, ''))
        density_combo = ttk.Combobox(frame, textvariable=density_var, width=32, state="readonly")
        density_combo['values'] = ("",) + tuple(_density_displays.values())
        density_combo.grid(row=4, column=1, sticky="w", pady=(0, 5))

        # Materials field - convert stored English names to localized display names
        ttk.Label(frame, text=t('bookmarks.minerals_found_label')).grid(row=5, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        stored_materials = bookmark_data.get('materials', '') if bookmark_data else ''
        # Convert each mineral name to localized version
        if stored_materials:
            materials_list = [m.strip() for m in stored_materials.split(',')]
            localized_materials = [get_material(m) for m in materials_list]
            display_materials = ', '.join(localized_materials)
        else:
            display_materials = ''
        materials_var = tk.StringVar(value=display_materials)
        materials_entry = ttk.Entry(frame, textvariable=materials_var, width=35)
        materials_entry.grid(row=5, column=1, sticky="w", pady=(0, 5))
        
        # Average Yield field
        ttk.Label(frame, text=t('bookmarks.average_yield')).grid(row=6, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        yield_var = tk.StringVar(value=bookmark_data.get('avg_yield', '') if bookmark_data else '')
        yield_entry = ttk.Entry(frame, textvariable=yield_var, width=35)
        yield_entry.grid(row=6, column=1, sticky="w", pady=(0, 5))
        
        # Last Mined Date field
        ttk.Label(frame, text=t('bookmarks.last_mined') + ":").grid(row=7, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        last_mined_var = tk.StringVar(value=bookmark_data.get('last_mined', '') if bookmark_data else '')
        last_mined_frame = ttk.Frame(frame)
        last_mined_frame.grid(row=7, column=1, sticky="w", pady=(0, 5))
        
        last_mined_entry = ttk.Entry(last_mined_frame, textvariable=last_mined_var, width=15)
        last_mined_entry.pack(side="left", padx=(0, 5))
        
        # Button to set to today's date
        def set_today():
            last_mined_var.set(dt.datetime.now().strftime('%Y-%m-%d'))
        
        today_btn = tk.Button(last_mined_frame, text=t('bookmarks.set_today'), command=set_today,
                            bg="#2a4a2a", fg="#ffffff", 
                            activebackground="#3a5a3a", activeforeground="#ffffff",
                            relief="solid", bd=1, cursor="hand2",
                            pady=2, padx=8, font=scaled_font(8))
        today_btn.pack(side="left", padx=(0, 5))
        
        # Button to clear date
        def clear_date():
            last_mined_var.set('')
        
        clear_btn = tk.Button(last_mined_frame, text=t('bookmarks.clear_date'), command=clear_date,
                            bg="#4a2a2a", fg="#ffffff", 
                            activebackground="#5a3a3a", activeforeground="#ffffff",
                            relief="solid", bd=1, cursor="hand2",
                            pady=2, padx=8, font=scaled_font(8))
        clear_btn.pack(side="left")

        ttk.Label(last_mined_frame, text="  " + t('bookmarks.date_format_hint'),
                 foreground="#888888", font=scaled_font(8)).pack(side="left")
        
        # Target Material dropdown field
        ttk.Label(frame, text=t('bookmarks.overlap_minerals')).grid(row=8, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        
        # English names for internal storage
        target_materials_en = ['', 'Alexandrite', 'Benitoite', 'Bromellite', 'Grandidierite', 'Low-Temperature Diamonds', 
                              'Monazite', 'Musgravite', 'Painite', 'Platinum', 'Void Opals', 'Tritium']
        # Localized names for display
        target_materials_display = [get_material(m) if m else '' for m in target_materials_en]
        
        # Get current value and convert to display name
        current_value = bookmark_data.get('target_material', '') if bookmark_data else ''
        current_display = get_material(current_value) if current_value else ''
        target_material_var = tk.StringVar(value=current_display)
        
        target_material_combo = ttk.Combobox(frame, textvariable=target_material_var, width=32, state="readonly")
        target_material_combo['values'] = tuple(target_materials_display)
        target_material_combo.grid(row=8, column=1, sticky="w", pady=(0, 5))
        
        # Overlap field
        ttk.Label(frame, text=t('bookmarks.overlap_type_label')).grid(row=9, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        overlap_var = tk.StringVar(value=bookmark_data.get('overlap_type', '') if bookmark_data else '')
        overlap_combo = ttk.Combobox(frame, textvariable=overlap_var, width=32, state="readonly")
        overlap_combo['values'] = ('', '2x', '3x')
        overlap_combo.grid(row=9, column=1, sticky="w", pady=(0, 5))
        
        # RES Site field
        ttk.Label(frame, text=t('bookmarks.res_site_label')).grid(row=10, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        res_var = tk.StringVar(value=bookmark_data.get('res_site', '') if bookmark_data else '')
        res_combo = ttk.Combobox(frame, textvariable=res_var, width=32, state="readonly")
        res_combo['values'] = ('', 'Hazardous', 'High', 'Normal', 'Low')
        res_combo.grid(row=10, column=1, sticky="w", pady=(0, 5))
        
        # RES Minerals dropdown field (separate from Overlap Minerals)
        ttk.Label(frame, text=t('bookmarks.res_minerals')).grid(row=11, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        
        # Get current RES material value and convert to display name
        current_res_value = bookmark_data.get('res_material', '') if bookmark_data else ''
        current_res_display = get_material(current_res_value) if current_res_value else ''
        res_material_var = tk.StringVar(value=current_res_display)
        
        res_material_combo = ttk.Combobox(frame, textvariable=res_material_var, width=32, state="readonly")
        res_material_combo['values'] = tuple(target_materials_display)  # Same materials list
        res_material_combo.grid(row=11, column=1, sticky="w", pady=(0, 5))
        
        # Rating field (1-5 stars)
        ttk.Label(frame, text=t('bookmarks.rating_label')).grid(row=12, column=0, sticky="w", pady=(0, 5), padx=(0, 10))
        rating_var = tk.IntVar(value=bookmark_data.get('rating', 0) if bookmark_data else 0)
        rating_frame = ttk.Frame(frame)
        rating_frame.grid(row=12, column=1, sticky="w", pady=(0, 5))
        rating_combo = ttk.Combobox(rating_frame, textvariable=rating_var, width=10, state="readonly")
        rating_combo['values'] = (0, 1, 2, 3, 4, 5)
        rating_combo.pack(side="left")
        ttk.Label(rating_frame, text="  " + t('bookmarks.rating_hint')).pack(side="left")
        
        # Notes field
        ttk.Label(frame, text=t('bookmarks.notes_label')).grid(row=13, column=0, sticky="nw", pady=(0, 5), padx=(0, 10))
        notes_text = tk.Text(frame, width=35, height=4, insertbackground="#ffffff")  # White cursor for visibility
        notes_text.grid(row=13, column=1, sticky="w", pady=(0, 10))
        if bookmark_data:
            notes_text.insert("1.0", bookmark_data.get('notes', ''))

        # ---- Screenshots section ----
        screenshots_state = []
        if bookmark_data:
            for path in self._bookmark_screenshot_paths(bookmark_data):
                screenshots_state.append({'filename': os.path.basename(path), 'path': path, 'is_pending_add': False})

        ttk.Label(frame, text=t('bookmarks.screenshots_label')).grid(row=14, column=0, sticky="nw", pady=(0, 5), padx=(0, 10))
        ss_outer = ttk.Frame(frame)
        ss_outer.grid(row=14, column=1, sticky="w", pady=(0, 5))

        # Listbox + scrollbar
        ss_list_frame = ttk.Frame(ss_outer)
        ss_list_frame.pack(side="top", fill="x")
        ss_listbox = tk.Listbox(ss_list_frame, width=36, height=4,
                               bg="#1e1e1e", fg="#e0e0e0", selectbackground="#0078d7",
                               selectforeground="#ffffff", relief="solid", bd=1,
                               font=scaled_font(9))
        ss_listbox.pack(side="left", fill="x", expand=True)
        ss_scrollbar = ttk.Scrollbar(ss_list_frame, orient="vertical", command=ss_listbox.yview)
        ss_scrollbar.pack(side="right", fill="y")
        ss_listbox.configure(yscrollcommand=ss_scrollbar.set)

        def _refresh_ss_listbox():
            ss_listbox.delete(0, "end")
            for entry in screenshots_state:
                prefix = "⏳ " if entry['is_pending_add'] else "📷 "
                ss_listbox.insert("end", prefix + entry['filename'])

        _refresh_ss_listbox()

        ss_btn_frame = ttk.Frame(ss_outer)
        ss_btn_frame.pack(side="top", fill="x", pady=(4, 0))

        def _ss_add():
            from tkinter import filedialog
            src = filedialog.askopenfilename(
                title=t('bookmarks.select_screenshot'),
                filetypes=[(t('bookmarks.image_files'), '*.png *.jpg *.jpeg *.bmp *.gif')],
                parent=dialog
            )
            if not src:
                return
            fname = os.path.basename(src)
            # Avoid duplicate filenames in current state
            existing_names = [e['filename'] for e in screenshots_state]
            base, ext = os.path.splitext(fname)
            counter = 1
            while fname in existing_names:
                fname = f"{base}_{counter}{ext}"
                counter += 1
            screenshots_state.append({'filename': fname, 'path': src, 'is_pending_add': True})
            _refresh_ss_listbox()

        def _ss_view():
            sel = ss_listbox.curselection()
            if not sel:
                return
            entry = screenshots_state[sel[0]]
            path = entry['path']
            if os.path.exists(path):
                open_path(path)
            else:
                from ui.dialogs import centered_info_dialog
                centered_info_dialog(dialog, t('dialogs.warning'),
                                     t('bookmarks.screenshot_file_not_found') + f"\n{path}")

        def _ss_open_location():
            sel = ss_listbox.curselection()
            if not sel:
                return
            entry = screenshots_state[sel[0]]
            path = entry['path']
            if os.path.exists(path):
                if os.name == 'nt':
                    import subprocess
                    subprocess.Popen(f'explorer /select,"{path}"')
                else:
                    open_path(os.path.dirname(path))
            else:
                from ui.dialogs import centered_info_dialog
                centered_info_dialog(dialog, t('dialogs.warning'),
                                     t('bookmarks.screenshot_file_not_found') + f"\n{path}")

        def _ss_remove():
            sel = ss_listbox.curselection()
            if not sel:
                return
            entry = screenshots_state[sel[0]]
            from ui.dialogs import centered_yesno_dialog
            if not centered_yesno_dialog(dialog, t('dialogs.confirm_delete'),
                                         t('bookmarks.remove_screenshot_confirm')):
                return
            screenshots_state.pop(sel[0])
            _refresh_ss_listbox()

        # Right-click context menu on listbox (theme-aware)
        from config import load_theme as _load_theme_ss
        _ss_theme = _load_theme_ss()
        if _ss_theme == "elite_orange":
            _ss_menu_bg = "#1e1e1e"; _ss_menu_fg = "#ff8c00"
            _ss_menu_active_bg = "#ff6600"; _ss_menu_active_fg = "#000000"
        else:
            _ss_menu_bg = "#2d2d2d"; _ss_menu_fg = "#ffffff"
            _ss_menu_active_bg = "#404040"; _ss_menu_active_fg = "#ffffff"

        ss_context_menu = tk.Menu(dialog, tearoff=0,
                                  bg=_ss_menu_bg, fg=_ss_menu_fg,
                                  activebackground=_ss_menu_active_bg,
                                  activeforeground=_ss_menu_active_fg,
                                  font=scaled_font(9))
        ss_context_menu.add_command(label=t('bookmarks.view_screenshot'), command=_ss_view)
        ss_context_menu.add_command(label=t('bookmarks.open_file_location'), command=_ss_open_location)
        ss_context_menu.add_separator()
        ss_context_menu.add_command(label=t('bookmarks.remove_screenshot'), command=_ss_remove)

        def _ss_right_click(event):
            idx = ss_listbox.nearest(event.y)
            if idx >= 0:
                ss_listbox.selection_clear(0, "end")
                ss_listbox.selection_set(idx)
            try:
                ss_context_menu.tk_popup(event.x_root, event.y_root)
            finally:
                ss_context_menu.grab_release()

        ss_listbox.bind("<Button-3>", _ss_right_click)

        tk.Button(ss_btn_frame, text=t('bookmarks.add_screenshot'), command=_ss_add,
                  bg="#2a4a2a", fg="#ffffff", activebackground="#3a5a3a", activeforeground="#ffffff",
                  relief="solid", bd=1, cursor="hand2", pady=2, padx=8,
                  font=scaled_font(8)).pack(side="left", padx=(0, 5))
        tk.Button(ss_btn_frame, text=t('bookmarks.view_screenshot'), command=_ss_view,
                  bg="#2a2a4a", fg="#ffffff", activebackground="#3a3a5a", activeforeground="#ffffff",
                  relief="solid", bd=1, cursor="hand2", pady=2, padx=8,
                  font=scaled_font(8)).pack(side="left", padx=(0, 5))
        tk.Button(ss_btn_frame, text=t('bookmarks.remove_screenshot'), command=_ss_remove,
                  bg="#4a2a2a", fg="#ffffff", activebackground="#5a3a3a", activeforeground="#ffffff",
                  relief="solid", bd=1, cursor="hand2", pady=2, padx=8,
                  font=scaled_font(8)).pack(side="left")
        # ---- End screenshots section ----

        # Pre-load overlap/RES from database if editing existing bookmark with system/body
        def load_from_database():
            """Load overlap and RES values from database for current system/body/material"""
            try:
                system = system_var.get().strip()
                body = body_var.get().strip()
                material_display = target_material_var.get()
                # Convert display name back to English for database lookup
                material = to_english(material_display) if material_display else ''
                
                if not system or not body or not material:
                    return
                
                if self.main_app and hasattr(self.main_app, 'cargo_monitor') and hasattr(self.main_app.cargo_monitor, 'user_db'):
                    user_db = self.main_app.cargo_monitor.user_db
                    
                    # Load overlap from database
                    db_overlap = user_db.get_overlap_tag(system, body, material)
                    if db_overlap and not overlap_var.get():
                        overlap_var.set(db_overlap)
                    
                    # Load RES from database
                    db_res = user_db.get_res_tag(system, body, material)
                    if db_res and not res_var.get():
                        res_var.set(db_res)
            except Exception as e:
                log.error(f"Error loading from database: {e}")
        
        # Bind material change to reload from database
        def on_material_change(*args):
            try:
                if dialog.winfo_exists():
                    load_from_database()
            except:
                pass  # Dialog was closed
        
        target_material_var.trace_add('write', on_material_change)
        
        # Initial load from database if editing existing bookmark
        if bookmark_data:
            load_from_database()
        
        # Buttons
        button_frame = ttk.Frame(frame)
        button_frame.grid(row=15, column=0, columnspan=2, pady=(10, 0))
        
        def save_bookmark():
            system = system_var.get().strip()
            body = body_var.get().strip()
            
            if not system or not body:
                tk.messagebox.showerror(t('dialogs.error'), t('bookmarks.error_required_fields'))
                return
            
            # Convert display names back to English for storage
            target_mat_display = target_material_var.get()
            target_mat_en = to_english(target_mat_display) if target_mat_display else ''
            res_mat_display = res_material_var.get()
            res_mat_en = to_english(res_mat_display) if res_mat_display else ''
            
            # Convert localized materials back to English for storage
            materials_display = materials_var.get().strip()
            if materials_display:
                materials_list = [m.strip() for m in materials_display.split(',')]
                materials_en_list = [to_english(m) for m in materials_list]
                materials_en = ', '.join(materials_en_list)
            else:
                materials_en = ''
            
            bookmark = dict(bookmark_data or {})
            bookmark.update({
                'system': system,
                'body': body,
                'hotspot': self._bookmark_ring_type(hotspot_var.get()),
                'materials': materials_en,
                'avg_yield': yield_var.get().strip(),
                'mineral_tph': bookmark_data.get('mineral_tph', {}) if bookmark_data else {},
                'target_material': target_mat_en,
                'overlap_type': overlap_var.get(),
                'res_site': res_var.get(),
                'res_material': res_mat_en,
                'rating': rating_var.get(),
                'last_mined': last_mined_var.get().strip(),
                'notes': notes_text.get("1.0", "end-1c").strip(),
                'date_added': bookmark_data.get('date_added', dt.datetime.now().strftime('%Y-%m-%d')) if bookmark_data else dt.datetime.now().strftime('%Y-%m-%d')
            })

            if not self._commit_bookmark(bookmark, bookmark_index, screenshots_state):
                return

            try:
                if _density_user_db:
                    _density_user_db.set_ring_density(system, body, _density_by_display.get(density_var.get(), ''))
            except Exception as e:
                log.error(f"Error saving density: {e}")

            # Sync overlap/RES to database for Ring Finder integration
            try:
                if self.main_app and hasattr(self.main_app, 'cargo_monitor') and hasattr(self.main_app.cargo_monitor, 'user_db'):
                    user_db = self.main_app.cargo_monitor.user_db
                    target_mat = target_mat_en
                    overlap_type = overlap_var.get()
                    res_site = res_var.get()
                    res_mat = res_mat_en
                    
                    # Get previous values to clear if changed
                    prev_target_mat = bookmark_data.get('target_material', '') if bookmark_data else ''
                    prev_res_mat = bookmark_data.get('res_material', '') if bookmark_data else ''
                    
                    # Sync overlap to database if both material and overlap type are set
                    if target_mat and overlap_type:
                        user_db.set_overlap_tag(system, body, target_mat, overlap_type)
                    elif target_mat and not overlap_type:
                        # Clear overlap if material set but no overlap type
                        user_db.set_overlap_tag(system, body, target_mat, None)
                    # Clear previous overlap if material changed
                    if prev_target_mat and prev_target_mat != target_mat:
                        user_db.set_overlap_tag(system, body, prev_target_mat, None)
                    
                    # Sync RES to database if both RES material and RES site are set
                    if res_mat and res_site:
                        user_db.set_res_tag(system, body, res_mat, res_site)
                    elif res_mat and not res_site:
                        # Clear RES if material set but no RES site
                        user_db.set_res_tag(system, body, res_mat, None)
                    # Clear previous RES if material changed or cleared
                    if prev_res_mat and prev_res_mat != res_mat:
                        user_db.set_res_tag(system, body, prev_res_mat, None)
            except Exception as e:
                log.error(f"Error syncing bookmark to database: {e}")
            
            self._refresh_bookmarks()
            dialog.destroy()
        
        def cancel():
            dialog.destroy()
        
        # Save button with proper styling - bigger size
        save_btn = tk.Button(button_frame, text=t('dialogs.save'), command=save_bookmark,
                            bg="#2a5a2a", fg="#ffffff", 
                            activebackground="#3a6a3a", activeforeground="#ffffff",
                            relief="solid", bd=1, cursor="hand2", 
                            pady=8, padx=20, font=scaled_font(10, "normal"),
                            highlightbackground="#1a3a1a", highlightcolor="#1a3a1a")
        save_btn.pack(side="left", padx=(0, 8))
        
        # Cancel button with proper styling - bigger size
        cancel_btn = tk.Button(button_frame, text=t('dialogs.cancel'), command=cancel,
                              bg="#5a2a2a", fg="#ffffff", 
                              activebackground="#6a3a3a", activeforeground="#ffffff",
                              relief="solid", bd=1, cursor="hand2", 
                              pady=8, padx=20, font=scaled_font(10, "normal"),
                              highlightbackground="#3a1a1a", highlightcolor="#3a1a1a")
        cancel_btn.pack(side="left")
        
        # Focus on system entry
        system_entry.focus()
        
        from ui.dialogs import center_window
        dialog.update_idletasks()
        center_window(dialog, self.winfo_toplevel())
        dialog.deiconify()
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()
        try:
            dialog.grab_set()
        except tk.TclError:
            pass

    def _delete_bookmark(self) -> None:
        """Delete selected bookmark(s)"""
        selection = self.bookmarks_tree.selection()
        
        if not selection:
            return
        
        # Get count of selected bookmarks for confirmation message
        bookmark_count = len(selection)
        if bookmark_count == 1:
            confirm_message = t('dialogs.delete_bookmark_single')
        else:
            confirm_message = t('dialogs.delete_bookmark_multi').format(count=bookmark_count)
        
        # Confirm deletion using centered dialog
        from ui.dialogs import centered_yesno_dialog
        main_parent = self.winfo_toplevel()
        
        if not centered_yesno_dialog(main_parent, t('dialogs.confirm_delete'), confirm_message):
            return
        
        indices = {int(item) for item in selection}
        removed = [bookmark for index, bookmark in enumerate(self.bookmarks_data) if index in indices]
        updated = [bookmark for index, bookmark in enumerate(self.bookmarks_data) if index not in indices]
        if not self._save_bookmarks(updated):
            return
        self.bookmarks_data = updated
        self._cleanup_bookmark_screenshots([path for bookmark in removed
                                           for path in self._bookmark_screenshot_paths(bookmark)])
        self._refresh_bookmarks()

    def _setup_bookmark_context_menu(self) -> None:
        self.bookmark_context_menu = None
        if not hasattr(self, '_context_handlers'):
            self._context_handlers = {}
        self._context_handlers['bookmarks'] = self._show_bookmark_context_menu

    def _show_bookmark_context_menu(self, event) -> None:
        item = self.bookmarks_tree.identify('item', event.x, event.y)
        if not item:
            return
        if item not in self.bookmarks_tree.selection():
            self.bookmarks_tree.selection_set(item)
        self.bookmarks_tree.focus(item)

        if self.bookmark_context_menu is not None:
            self.bookmark_context_menu.destroy()
        menu = self._create_location_menu(self.bookmarks_tree)
        self.bookmark_context_menu = menu
        system = self.bookmarks_tree.set(item, 'system')
        self._add_location_actions(menu, system, 'bookmarks', self._copy_system_to_clipboard,
                                   len(self.bookmarks_tree.selection()))
        menu.add_separator()
        menu.add_command(label=t('context_menu.edit_bookmark'), command=self._edit_bookmark_dialog)
        menu.add_command(label=t('context_menu.delete_selected'), command=self._delete_bookmark)

        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _copy_system_to_clipboard(self) -> None:
        """Copy selected system name to clipboard"""
        selection = self.bookmarks_tree.selection()
        if not selection:
            return
        
        # Get selected bookmark data
        item = selection[0]
        values = self.bookmarks_tree.item(item, 'values')
        if not values or len(values) < 3:
            return

        system_name = values[2]
        if system_name:
            # Copy to clipboard
            self.clipboard_clear()
            self.clipboard_append(system_name)
            self.update()  # Required to ensure clipboard is updated
            
            # Show brief status message
            self._set_status(f"Copied '{system_name}' to clipboard")
        else:
            self._set_status("No system name to copy")
