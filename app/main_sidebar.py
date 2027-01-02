"""Main sidebar (Ship Presets and Cargo Monitor panes), its sash positions, visibility and swap, and window geometry restore (moved from main.py)."""

import logging
import os
import sys
import tkinter as tk
from tkinter import ttk

from config import load_window_geometry
from localization import t
from ui.content_width import needed_width
from ui.resize_grip import add_resize_grip
from ui.striped_treeview import StripedTreeview
from ui.theme import modern_color
from ui.tooltip import ToolTip

log = logging.getLogger("EliteMining")

MIN_WINDOW_HEIGHT = 680


class MainSidebarMixin:
    def _create_main_sidebar(self) -> None:
        """Create the main Ship Presets and Cargo Monitor sidebar"""
        # Create the sidebar frame - add to main paned window
        # Reduced bottom padding (6,6,10,0) so cargo monitor aligns with app bottom
        sidebar = ttk.Frame(self.main_paned, padding=(6, 6, 10, 8 if self.current_theme in ("modern", "modern_slate", "modern_orange") else 0))
        sidebar.columnconfigure(0, weight=1)
        sidebar.rowconfigure(0, weight=1)  # Paned window expands
        sidebar.rowconfigure(1, weight=0)  # Theme button row fixed
        
        # Add both panes to the horizontal paned window
        # Content frame was already created in _build_ui, add it first
        # Then add sidebar
        self.main_paned.add(sidebar, weight=1)
        
        # Flag to prevent saving sash position until initial layout is complete
        self._sash_initialized = False
        self._sidebar_sash_initialized = False
        self._startup_resize_settled = False

        # Store sidebar reference for later sash setup
        self._sidebar_frame = sidebar
        
        # Set initial main sash position after window is displayed
        def _set_initial_sash(retry_count=0):
            try:
                self.update_idletasks()
                total_width = self.winfo_width()
                
                if total_width < 400:
                    if retry_count < 10:
                        self.after(200, lambda: _set_initial_sash(retry_count + 1))
                        return
                    else:
                        return
                
                # Minimum widths
                from config import load_ui_scale
                _scale = load_ui_scale()
                min_content_width = self._content_min_width()
                min_sidebar_width = self._scaled_px(280)
                default_sidebar_width = round(300 * _scale)
                max_sidebar_width = round(500 * _scale)

                # Try to restore saved position first
                from config import load_main_sash_position
                saved_pos = load_main_sash_position()

                # Saved position is an absolute pixel value laid out under the
                # previous UI scale - rescale it to match a changed window size.
                if saved_pos is not None and self._ui_scale_resize_ratio != 1.0:
                    saved_pos = round(saved_pos * self._ui_scale_resize_ratio)

                # Validate saved position ensures both areas have minimum width,
                # and reject an oversized sidebar (e.g. stale value from a much
                # wider/differently-scaled window) in favor of the sane default.
                if (saved_pos is not None and
                    saved_pos >= min_content_width and
                    saved_pos <= total_width - min_sidebar_width and
                    total_width - saved_pos <= max_sidebar_width):
                    self._constrain_sidebar_width(saved_pos)
                    log.debug(f"Main sash position restored: {saved_pos}")
                else:
                    # Default: sidebar ~300px wide (scaled with the UI scale)
                    sash_pos = total_width - default_sidebar_width
                    # Ensure minimums
                    sash_pos = max(sash_pos, min_content_width)
                    sash_pos = min(sash_pos, total_width - min_sidebar_width)
                    self._constrain_sidebar_width(sash_pos)
                    log.info(f"Main sash position using default: {sash_pos} (saved_pos={saved_pos})")

                # Mark sash as initialized - now saving is allowed
                self._sash_initialized = True

                # Now set up the sidebar sash after main sash is done
                self.after(100, _set_sidebar_sash)

            except Exception as e:
                log.exception(f"Error setting main sash: {e}")
        
        # Set sidebar sash AFTER main sash is set
        def _set_sidebar_sash(retry_count=0):
            try:
                self.update_idletasks()
                paned_window = self.sidebar_paned
                total_height = paned_window.winfo_height()
                sidebar_width = self._sidebar_frame.winfo_width()
                
                # If height is too small, the sidebar isn't laid out yet - retry
                if total_height < 100 or sidebar_width < 50:
                    if retry_count < 15:
                        self.after(200, lambda: _set_sidebar_sash(retry_count + 1))
                        return
                    else:
                        return
                
                if self.current_theme in ("modern", "modern_slate", "modern_orange"):
                    if self._apply_modern_sidebar_sash():
                        self._sidebar_sash_initialized = True
                        self.after(200, lambda: setattr(self, '_startup_resize_settled', True))
                    return

                # Minimum heights for each pane
                min_presets_height = 150
                min_cargo_height = 120
                
                # Try to restore saved sash position first
                from config import load_sidebar_sash_position
                saved_pos = load_sidebar_sash_position()

                # Saved position is an absolute pixel value laid out under the
                # previous UI scale - rescale it to match a changed window size.
                if saved_pos is not None and self._ui_scale_resize_ratio != 1.0:
                    saved_pos = round(saved_pos * self._ui_scale_resize_ratio)

                # Validate saved position ensures both panes have minimum height
                if (saved_pos is not None and
                    saved_pos >= min_presets_height and
                    saved_pos <= total_height - min_cargo_height):
                    paned_window.sashpos(0, self._sidebar_sash_position(saved_pos))
                    log.debug(f"Sidebar sash position restored: {saved_pos}")
                else:
                    # Default: give 60% to presets, 40% to cargo monitor
                    sash_pos = int(total_height * 0.6)
                    # Ensure minimum heights
                    sash_pos = max(sash_pos, min_presets_height)
                    sash_pos = min(sash_pos, total_height - min_cargo_height)
                    paned_window.sashpos(0, self._sidebar_sash_position(sash_pos))
                    log.info(f"Sidebar sash position using default: {sash_pos} (saved_pos={saved_pos})")

                self._sidebar_sash_initialized = True
                # From here on, treat further resizes as live user drags.
                self.after(200, lambda: setattr(self, '_startup_resize_settled', True))
            except Exception as e:
                log.exception(f"Error setting sidebar sash: {e}")
        
        # Delay to ensure window geometry is fully applied
        self.after(500, _set_initial_sash)
        
        self._main_sash_dragging = False

        def _on_main_sash_pressed(event):
            self._main_sash_dragging = self.main_paned.identify(event.x, event.y) in (0, "0")

        def _on_main_sash_dragged(event):
            if self._main_sash_dragging:
                self._constrain_sidebar_width(event.x)
                return "break"

        self.main_paned.bind("<ButtonPress-1>", _on_main_sash_pressed)
        self.main_paned.bind("<B1-Motion>", _on_main_sash_dragged)

        # Save main sash position when it changes (only after initialization)
        def _on_main_sash_moved(event):
            self._main_sash_dragging = False
            if not getattr(self, '_sash_initialized', False):
                return  # Don't save during initial layout
            try:
                from config import save_main_sash_position
                pos = self._constrain_sidebar_width()
                if pos is not None and pos > 200:  # Only save valid positions
                    save_main_sash_position(pos)
                    log.debug(f"Main sash position saved: {pos}")
            except Exception:
                log.exception("Failed to save main sash position")
        self.main_paned.bind("<ButtonRelease-1>", _on_main_sash_moved)

        # Keep the sidebar pinned to the right during outer-window resize drags.
        # ttk.PanedWindow stores the sash as an absolute pixel offset; while the
        # OS window border is actively being dragged, Tk can transiently clamp
        # that offset near 0 (sidebar appears to jump to the left) and never
        # re-corrects itself once the drag ends. Recompute the sash from the
        # current sidebar width shortly after each resize settles.
        self._resize_sash_job = None

        def _on_root_configure(event):
            if event.widget is not self:
                return
            if not getattr(self, '_sash_initialized', False):
                return
            # Skip the brief window after startup/UI-scale-triggered resize where
            # _set_initial_sash/_set_sidebar_sash already computed the correct
            # scaled sash - this handler is only for live manual window drags.
            if not getattr(self, '_startup_resize_settled', False):
                return
            if self._resize_sash_job is not None:
                self.after_cancel(self._resize_sash_job)
            self._resize_sash_job = self.after(150, _restore_sash_after_resize)

        def _restore_sash_after_resize():
            self._resize_sash_job = None
            try:
                self._apply_min_width()
                if not self._sidebar_visible:
                    return
                total_width = self.main_paned.winfo_width()
                if total_width < 400:
                    return
                sidebar_width = getattr(self, '_last_sidebar_width', self._scaled_px(300))
                self._constrain_sidebar_width(total_width - sidebar_width)

            except Exception:
                log.exception("Failed to restore sash position after resize")

        self.bind("<Configure>", _on_root_configure)
        # Restoring a minimized window doesn't always send <Configure>
        self.bind("<Map>", _on_root_configure, add="+")

        # Create vertical paned window for split layout
        paned_window = ttk.PanedWindow(sidebar, orient="vertical")
        paned_window.grid(row=0, column=0, sticky="nsew")
        self.sidebar_paned = paned_window  # Store reference for sash positioning
        
        # Top pane - Presets section
        presets_pane = ttk.Frame(paned_window)
        self._presets_pane = presets_pane
        paned_window.add(presets_pane, weight=5)
        presets_pane.columnconfigure(0, weight=1)
        presets_pane.rowconfigure(2, weight=1)  # Row 2 (preset list) expands
        presets_pane.rowconfigure(3, weight=0)  # Row 3 (buttons) stays at bottom

        # Ship Presets title
        presets_header = ttk.Frame(presets_pane)
        presets_header.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        presets_title = ttk.Label(presets_header, text=t('sidebar.ship_presets'), font=self._scaled_font(9, "bold"))
        presets_title.pack(side="left")
        presets_info = ttk.Label(presets_header, text="\u24d8", foreground=self.theme_colors['fg_muted'],
                                 cursor="hand2", font=self._scaled_font(10))
        presets_info.pack(side="left", padx=(6, 2))
        ToolTip(presets_info, t('sidebar.right_click_options'))
        self._ship_preset_notice = ttk.Label(presets_header, text="", foreground=self.theme_colors['fg_muted'],
                                             font=self._scaled_font(8))
        self._ship_preset_notice.pack(side="left", padx=(4, 0))

        # Set minimum height for presets pane to prevent collapse
        presets_pane.configure(height=200)
        presets_pane.grid_propagate(True)

        # Configure treeview style for selection highlight (theme-aware)
        style = ttk.Style()

        # Configure Ship Presets treeview font and row height
        if self.current_theme == "elite_orange":
            style.configure("ShipPresets.Treeview",
                           font=self._scaled_font(10),
                           background="#1e1e1e",
                           foreground="#ff8c00",
                           fieldbackground="#1e1e1e",
                           rowheight=self._scaled_px(22))
            style.map("ShipPresets.Treeview",
                     background=[("selected", "#ff8c00")],
                     foreground=[("selected", "#000000")])
        elif self.current_theme in ("modern", "modern_slate", "modern_orange"):
            style.configure("ShipPresets.Treeview",
                           font=self._scaled_font(10),
                           background=modern_color("#1D2228"),
                           foreground=modern_color("#E6EAF0"),
                           fieldbackground=modern_color("#1D2228"),
                           borderwidth=0, bordercolor=modern_color("#1D2228"), lightcolor=modern_color("#1D2228"), darkcolor=modern_color("#1D2228"),
                           rowheight=self._scaled_px(24))
            style.map("ShipPresets.Treeview",
                     background=[("selected", modern_color("#383838"))],
                     foreground=[("selected", "#FFFFFF")])
        else:
            style.configure("ShipPresets.Treeview",
                           font=self._scaled_font(10),
                           background="#1e1e1e",
                           foreground="#e0e0e0",
                           fieldbackground="#1e1e1e",
                           rowheight=self._scaled_px(22))
            style.map("ShipPresets.Treeview",
                     background=[("selected", "#404040")],
                     foreground=[("selected", "#ffffff")])

        # Scrollable preset list - hierarchical treeview with ship groups
        # Modern theme: list sits inside an untitled (rounded) LabelFrame
        _pl_parent, _pl_row = presets_pane, 2
        if self.current_theme in ("modern", "modern_slate", "modern_orange"):
            _pl_parent = ttk.LabelFrame(presets_pane, padding=2)
            _pl_parent.grid(row=2, column=0, columnspan=2, sticky="nsew")
            _pl_parent.columnconfigure(0, weight=1)
            _pl_parent.rowconfigure(0, weight=1)
            _pl_row = 0
        self.preset_list = StripedTreeview(_pl_parent, columns=("name",), show="tree", selectmode="browse", style="ShipPresets.Treeview")
        self.preset_list.column("#0", anchor="w", stretch=True, width=280, minwidth=220)
        self.preset_list.column("name", width=0, stretch=False)  # Hidden column to store full preset name
        self.preset_list.grid(row=_pl_row, column=0, sticky="nsew")
        self.preset_list.bind("<Double-1>", self._on_preset_double_click)
        self.preset_list.bind("<Return>", lambda e: self._load_selected_preset())
        # Save expand/collapse state when user clicks arrow icons (delay to ensure state is updated)
        self.preset_list.bind("<<TreeviewOpen>>", lambda e: self.after(10, self._save_preset_expanded_state))
        self.preset_list.bind("<<TreeviewClose>>", lambda e: self.after(10, self._save_preset_expanded_state))
        # Deselect when clicking empty space
        self.preset_list.bind("<Button-1>", lambda e: self._deselect_on_empty_click(e, self.preset_list))

        # Add scrollbar to preset list
        preset_scrollbar = ttk.Scrollbar(_pl_parent, orient="vertical", command=self.preset_list.yview)
        preset_scrollbar.grid(row=_pl_row, column=1, sticky="ns")
        self.preset_list.configure(yscrollcommand=preset_scrollbar.set)
        presets_pane.columnconfigure(1, weight=0)
        
        # Configure row tags for alternating colors (theme-aware)
        self._configure_preset_list_row_colors()
        
        # Get theme-aware menu colors
        from core.constants import MENU_CHECK_PAD as pad, get_menu_colors
        menu_colors = get_menu_colors(self.current_theme)
        
        # Context menu with theme-aware colors (for presets)
        self._preset_menu = tk.Menu(self, tearoff=0, 
                                  bg=menu_colors["bg"], fg=menu_colors["fg"], 
                                  activebackground=menu_colors["activebackground"], 
                                  activeforeground=menu_colors["activeforeground"],
                                  selectcolor=menu_colors["selectcolor"])
        self._preset_menu.add_command(label=pad + t('context_menu.save_as_new'), command=self._save_as_new)
        self._preset_menu.add_command(label=pad + t('context_menu.overwrite'), command=self._overwrite_selected)
        self._preset_menu.add_separator()
        self._preset_menu.add_command(label=pad + t('context_menu.edit'), command=self._edit_selected_preset)
        self._preset_menu.add_command(label=pad + t('context_menu.duplicate'), command=self._duplicate_selected_preset)
        self._preset_menu.add_separator()
        self._preset_menu.add_command(label=pad + t('context_menu.export'), command=self._export_selected_preset)
        self._preset_menu.add_command(label=pad + t('context_menu.import'), command=self._import_preset_file)
        self._preset_menu.add_command(label=pad + t('reports.open_folder'), command=self._open_ship_presets_folder)
        self._preset_menu.add_separator()
        self._ann_preset_submenu = tk.Menu(self._preset_menu, tearoff=0,
                                  bg=menu_colors["bg"], fg=menu_colors["fg"],
                                  activebackground=menu_colors["activebackground"],
                                  activeforeground=menu_colors["activeforeground"],
                                  selectcolor=menu_colors["selectcolor"])
        self._preset_menu.add_cascade(label=pad + t('context_menu.announcement_preset') + "  ▸", menu=self._ann_preset_submenu)
        self._ann_preset_menu_var = tk.IntVar(value=0)
        self._ship_auto_load_var = tk.BooleanVar(value=False)
        self._preset_menu.add_checkbutton(
            label=pad + t('context_menu.auto_load_ship_preset'),
            variable=self._ship_auto_load_var,
            command=self._toggle_ship_preset_auto_load)
        # "Move to <ship>" is inserted above this entry only while it can be used
        self._preset_move_ship_shown = False
        self._preset_menu.add_command(label="", command=self._move_preset_to_ship_type)
        self._preset_move_index = self._preset_menu.index('end')
        self._preset_menu.add_separator()
        self._add_ship_build_cascade(self._preset_menu, menu_colors, pad)
        self._preset_menu.add_separator()
        self._preset_menu.add_command(label=pad + t('context_menu.expand_all'), command=self._expand_all_preset_groups)
        self._preset_menu.add_command(label=pad + t('context_menu.collapse_all'), command=self._collapse_all_preset_groups)
        self._preset_menu.add_separator()
        self._preset_menu.add_command(label=pad + t('context_menu.delete'), command=self._delete_selected)
        
        # Context menu for empty space (limited options)
        self._preset_empty_menu = tk.Menu(self, tearoff=0, 
                                  bg=menu_colors["bg"], fg=menu_colors["fg"], 
                                  activebackground=menu_colors["activebackground"], 
                                  activeforeground=menu_colors["activeforeground"],
                                  selectcolor=menu_colors["selectcolor"])
        self._preset_empty_menu.add_command(label=t('context_menu.save_as_new'), command=self._save_as_new)
        self._preset_empty_menu.add_command(label=t('context_menu.import'), command=self._import_preset_file)
        self._preset_empty_menu.add_command(label=t('reports.open_folder'), command=self._open_ship_presets_folder)
        self._preset_empty_menu.add_separator()
        self._add_ship_build_cascade(self._preset_empty_menu, menu_colors)
        self._preset_empty_menu.add_separator()
        self._preset_empty_menu.add_command(label=t('context_menu.expand_all'), command=self._expand_all_preset_groups)
        self._preset_empty_menu.add_command(label=t('context_menu.collapse_all'), command=self._collapse_all_preset_groups)

        self.preset_list.bind("<Button-3>", self._show_preset_menu)

        # Bottom pane - Cargo Monitor
        cargo_pane = ttk.Frame(paned_window)
        self._cargo_pane = cargo_pane
        from config import load_sidebar_cargo_on_top
        self._sidebar_default_cargo_on_top = self.current_theme in ("modern", "modern_slate", "modern_orange")
        self._sidebar_cargo_on_top = load_sidebar_cargo_on_top(self._sidebar_default_cargo_on_top)
        if self._sidebar_cargo_on_top:
            paned_window.insert(0, cargo_pane, weight=0)
        else:
            paned_window.add(cargo_pane, weight=1)
        
        # Configure cargo pane - allow vertical expansion
        cargo_pane.columnconfigure(0, weight=1)
        cargo_pane.rowconfigure(0, weight=1)  # Allow row to expand
        
        self._create_integrated_cargo_monitor(cargo_pane)

        # Theme toggle button below cargo monitor (styled to match current theme)
        theme_btn_frame = ttk.Frame(self._actions_frame)
        theme_btn_frame.grid(row=0, column=2, sticky="e", padx=(0, self._scaled_px(
            12 if self.current_theme in ("modern", "modern_slate", "modern_orange") else 20)))  # Room for the resize grip

        # Get theme-appropriate colors (subtle styling)
        if self.current_theme == "elite_orange":
            _tbtn_bg, _tbtn_fg = "#2a2a2a", "#d4a020"  # Darker bg, muted yellow-orange text
            _tbtn_active_bg, _tbtn_active_fg = "#3a3a3a", "#ffcc00"
        else:
            _tbtn_bg, _tbtn_fg = "#252525", "#999999"  # Darker bg, muted gray text
            _tbtn_active_bg, _tbtn_active_fg = "#353535", "#cccccc"

        # Modern themes swap tk.Button for a boxed RoundedButton; these two stay native so they can be flat
        _bar_button = tk.Button
        if self.current_theme in ("modern", "modern_slate", "modern_orange"):
            from ui.modern_widgets import _OrigTkButton as _bar_button

        self.theme_toggle_btn = _bar_button(
            theme_btn_frame,
            text=self._theme_btn_config["text"],
            command=lambda: self._show_theme_menu(self.theme_toggle_btn),
            bg=_tbtn_bg,
            fg=_tbtn_fg,
            activebackground=_tbtn_active_bg,
            activeforeground=_tbtn_active_fg,
            relief="solid",
            bd=1,
            padx=6,
            pady=1,
            font=self._scaled_font(8),
            cursor="hand2"
        )
        self.theme_toggle_btn.pack(side="left")

        self.sidebar_toggle_btn = _bar_button(
            theme_btn_frame,
            text=t('sidebar.sidebar_btn'),
            command=self._show_sidebar_menu,
            bg=_tbtn_bg,
            fg=_tbtn_fg,
            activebackground=_tbtn_active_bg,
            activeforeground=_tbtn_active_fg,
            relief="solid",
            bd=1,
            padx=6,
            pady=1,
            font=self._scaled_font(8),
            cursor="hand2"
        )
        self.sidebar_toggle_btn.pack(side="left", before=self.theme_toggle_btn, padx=(0, 6))

        # Language flag buttons (next to theme button)
        self._create_language_flags(theme_btn_frame)

        # Version button (opens About dialog)
        self._create_version_button(theme_btn_frame)

        self._resize_grip = add_resize_grip(
            self, self._actions_frame, self._scaled_px(18), self.theme_colors["fg_muted"],
            ttk.Style().lookup("TFrame", "background") or self.theme_colors["bg"])

        if self.current_theme in ("modern", "modern_slate", "modern_orange"):
            for button in (self.sidebar_toggle_btn, self.theme_toggle_btn):
                button.configure(relief="flat", bd=0, highlightthickness=0, bg=self.theme_colors["bg"], fg=self.theme_colors["fg_muted"],
                                 activebackground=self.theme_colors["btn_bg"], activeforeground=self.theme_colors["fg"])
                button.bind("<Enter>", lambda e: e.widget.configure(bg=self.theme_colors["btn_bg"]), add="+")
                button.bind("<Leave>", lambda e: e.widget.configure(bg=self.theme_colors["bg"]), add="+")

        # Refresh the preset list
        self._refresh_preset_list()

        # Restore active ship preset from config, if its file still exists
        try:
            from config import load_active_ship_preset
            active_name = load_active_ship_preset()
            if active_name and os.path.exists(self._settings_path(active_name)):
                self._load_ship_preset(active_name)
        except Exception:
            pass

        # Save sidebar sash position when it changes (only after initialization)
        def _on_sidebar_sash_moved(event):
            if not getattr(self, '_sidebar_sash_initialized', False):
                return  # Don't save during initial layout
            if self.current_theme in ("modern", "modern_slate", "modern_orange"):
                self._save_modern_sidebar_sash()  # Cargo is the top pane here; separate saved value
                return
            try:
                from config import save_sidebar_sash_position
                pos = self._sidebar_sash_position(paned_window.sashpos(0))
                if pos > 100:  # Only save valid positions
                    save_sidebar_sash_position(pos)
                    log.debug(f"Sidebar sash position saved: {pos}")
            except Exception:
                log.exception("Failed to save sidebar sash position")
        paned_window.bind("<ButtonRelease-1>", _on_sidebar_sash_moved)

    def _apply_modern_sidebar_sash(self) -> bool:
        """Modern theme: Cargo is the top pane. Restore its saved height (own config key, rescaled like the
        classic one after a UI Scale change), else use its natural height; the rest goes to Ship Presets.
        Returns False if the sidebar isn't laid out yet."""
        paned = self.sidebar_paned
        paned.update_idletasks()
        total_height = paned.winfo_height()
        if total_height < 100:
            return False
        min_cargo = self._scaled_px(80)
        max_cargo = total_height - self._scaled_px(150)
        from config import load_modern_sidebar_sash_position
        saved_pos = load_modern_sidebar_sash_position()
        if saved_pos is not None and self._ui_scale_resize_ratio != 1.0:
            saved_pos = round(saved_pos * self._ui_scale_resize_ratio)
        if saved_pos is not None and min_cargo <= saved_pos <= max_cargo:
            pos = saved_pos
            log.debug(f"Modern sidebar sash restored: {pos}")
        else:
            pos = min(max(self._cargo_pane.winfo_reqheight(), self._scaled_px(120)), max_cargo)
            log.info(f"Modern sidebar sash using natural height: {pos} (saved_pos={saved_pos})")
        paned.sashpos(0, self._sidebar_sash_position(pos))
        return True

    def _save_modern_sidebar_sash(self) -> None:
        """Persist the Modern sidebar's Cargo pane height (only sane values, only after initial layout)."""
        try:
            if not getattr(self, '_sidebar_sash_initialized', False) or not hasattr(self, 'sidebar_paned'):
                return
            paned = self.sidebar_paned
            total_height = paned.winfo_height()
            pos = self._sidebar_sash_position(paned.sashpos(0))
            if total_height >= 100 and self._scaled_px(80) <= pos <= total_height - self._scaled_px(150):
                from config import save_modern_sidebar_sash_position
                save_modern_sidebar_sash_position(pos)
                log.debug(f"Modern sidebar sash position saved: {pos}")
        except Exception:
            log.exception("Failed to save Modern sidebar sash position")

    def _save_sash_positions_now(self) -> None:
        """Force-save current sash positions, bypassing the ButtonRelease-1 trigger.
        Used as a shutdown safety net so a resize just before close isn't lost."""
        try:
            if getattr(self, '_sash_initialized', False) and hasattr(self, 'main_paned'):
                from config import save_main_sash_position
                pos = self._constrain_sidebar_width()
                if pos is not None and pos > 200:
                    save_main_sash_position(pos)
                    log.info(f"Main sash position saved on close: {pos}")
        except Exception:
            log.exception("Failed to save main sash position on close")

        try:
            if self.current_theme in ("modern", "modern_slate", "modern_orange"):
                self._save_modern_sidebar_sash()
            elif getattr(self, '_sidebar_sash_initialized', False) and hasattr(self, 'sidebar_paned'):
                from config import save_sidebar_sash_position
                pos = self._sidebar_sash_position(self.sidebar_paned.sashpos(0))
                if pos > 100:
                    save_sidebar_sash_position(pos)
                    log.info(f"Sidebar sash position saved on close: {pos}")
        except Exception:
            log.exception("Failed to save sidebar sash position on close")

    def _reinitialize_sash_positions(self):
        """Re-apply saved sash positions after window geometry is fully restored.
        Called after splash screen dismissal when the initial sash setup may have
        timed out due to the window being withdrawn."""
        try:
            self.update_idletasks()
            # --- Main horizontal sash (content | sidebar) ---
            total_width = self.winfo_width()
            if total_width > 400 and hasattr(self, 'main_paned'):
                from config import load_main_sash_position
                saved_pos = load_main_sash_position()
                if saved_pos is not None and self._ui_scale_resize_ratio != 1.0:
                    saved_pos = round(saved_pos * self._ui_scale_resize_ratio)
                from config import load_ui_scale
                min_content_width = self._content_min_width()
                min_sidebar_width = self._scaled_px(280)
                max_sidebar_width = round(500 * load_ui_scale())
                if (saved_pos is not None and
                    saved_pos >= min_content_width and
                    saved_pos <= total_width - min_sidebar_width and
                    total_width - saved_pos <= max_sidebar_width):
                    self._constrain_sidebar_width(saved_pos)
                    log.debug(f"Main sash position re-applied: {saved_pos}")
                self._constrain_sidebar_width()
                self._sash_initialized = True

            # --- Sidebar vertical sash (presets | cargo) ---
            if hasattr(self, 'sidebar_paned') and self.current_theme in ("modern", "modern_slate", "modern_orange"):
                if self._apply_modern_sidebar_sash():
                    self._sidebar_sash_initialized = True
            elif hasattr(self, 'sidebar_paned'):
                paned = self.sidebar_paned
                total_height = paned.winfo_height()
                if total_height > 100:
                    from config import load_sidebar_sash_position
                    saved_pos = load_sidebar_sash_position()
                    if saved_pos is not None and self._ui_scale_resize_ratio != 1.0:
                        saved_pos = round(saved_pos * self._ui_scale_resize_ratio)
                    min_presets_height = 150
                    min_cargo_height = 120
                    if (saved_pos is not None and
                        saved_pos >= min_presets_height and
                        saved_pos <= total_height - min_cargo_height):
                        paned.sashpos(0, self._sidebar_sash_position(saved_pos))
                        log.debug(f"Sidebar sash position re-applied: {saved_pos}")
                    self._sidebar_sash_initialized = True

        except Exception as e:
            log.exception(f"Error reinitializing sash positions: {e}")

    # ---------- Window geometry save/restore ----------
    def _restore_window_geometry(self) -> None:
        wcfg = load_window_geometry()
        geom = wcfg.get("geometry")
        zoomed = wcfg.get("zoomed", False)
        
        # Default window size - larger for better first-run experience
        DEFAULT_HEIGHT = 780
        DEFAULT_WIDTH = self._fit_min_width(0, 0, 1350, DEFAULT_HEIGHT)[1]
        
        # Old default size (upgrade users from old default)
        OLD_DEFAULT_WIDTH = 1220
        OLD_DEFAULT_HEIGHT = 700
        
        if geom:
            try:
                # Parse geometry string: WIDTHxHEIGHT+X+Y
                import re
                match = re.match(r'(\d+)x(\d+)\+(-?\d+)\+(-?\d+)', geom)
                if match:
                    width, height, x, y = map(int, match.groups())

                    # Upgrade old default size to new default size
                    if width == OLD_DEFAULT_WIDTH and height == OLD_DEFAULT_HEIGHT:
                        print(f"[WINDOW] Upgrading old default size to new: {DEFAULT_WIDTH}x{DEFAULT_HEIGHT}")
                        width, height = DEFAULT_WIDTH, DEFAULT_HEIGHT

                    # If UI scale changed since geometry was last saved, scale window size to match
                    from config import load_ui_scale
                    saved_scale = wcfg.get("ui_scale", 1.0)
                    current_scale = load_ui_scale()
                    if saved_scale and current_scale and saved_scale != current_scale:
                        ratio = current_scale / saved_scale
                        width = round(width * ratio)
                        height = round(height * ratio)
                        # Keep the window on-screen after scaling up
                        screen_width = self.winfo_screenwidth()
                        screen_height = self.winfo_screenheight()
                        width = min(width, screen_width)
                        height = min(height, screen_height)
                        # Remember the ratio so saved sash positions (also stored
                        # as absolute pixels) can be rescaled to match.
                        self._ui_scale_resize_ratio = ratio

                    # For multi-monitor setups, allow negative and large positive coordinates
                    # Only reset if window is EXTREMELY far off-screen (likely corrupt data)
                    # Allow coordinates up to 10000 pixels in any direction for multi-monitor
                    if x < -10000 or x > 10000 or y < -10000 or y > 10000:
                        # Position is corrupt, center on primary screen
                        screen_width = self.winfo_screenwidth()
                        screen_height = self.winfo_screenheight()
                        x = (screen_width - width) // 2
                        y = (screen_height - height) // 2

                    x, width = self._fit_min_width(x, y, width, height)
                    self.geometry(f"{width}x{height}+{x}+{y}")
                else:
                    # Geometry string doesn't have position, use default centered
                    self.geometry(f"{DEFAULT_WIDTH}x{DEFAULT_HEIGHT}")
                    self.update_idletasks()
                    screen_width = self.winfo_screenwidth()
                    screen_height = self.winfo_screenheight()
                    x = (screen_width - DEFAULT_WIDTH) // 2
                    y = (screen_height - DEFAULT_HEIGHT) // 2
                    self.geometry(f"{DEFAULT_WIDTH}x{DEFAULT_HEIGHT}+{x}+{y}")
                
                # Restore zoomed/maximized state
                if zoomed:
                    self.state("zoomed")
                    
                # Show window after geometry is set - without stealing focus from game
                self.attributes('-topmost', False)
                self.deiconify()
                
                # On Windows, try to show without activating (prevent focus steal)
                try:
                    import ctypes
                    hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
                    SW_SHOWNOACTIVATE = 4
                    ctypes.windll.user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
                except:
                    pass
            except Exception:
                # If saved geometry fails, center on screen with default size
                self.geometry(f"{DEFAULT_WIDTH}x{DEFAULT_HEIGHT}")
                self.update_idletasks()
                screen_width = self.winfo_screenwidth()
                screen_height = self.winfo_screenheight()
                x = (screen_width - DEFAULT_WIDTH) // 2
                y = (screen_height - DEFAULT_HEIGHT) // 2
                self.geometry(f"{DEFAULT_WIDTH}x{DEFAULT_HEIGHT}+{x}+{y}")
                self.attributes('-topmost', False)
                self.deiconify()
                try:
                    import ctypes
                    hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
                    SW_SHOWNOACTIVATE = 4
                    ctypes.windll.user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
                except:
                    pass
        else:
            print(f"[DEBUG] No saved geometry, using defaults")
            # No saved geometry, center on screen with default size
            self.geometry(f"{DEFAULT_WIDTH}x{DEFAULT_HEIGHT}")
            self.update_idletasks()
            screen_width = self.winfo_screenwidth()
            screen_height = self.winfo_screenheight()
            x = (screen_width - DEFAULT_WIDTH) // 2
            y = (screen_height - DEFAULT_HEIGHT) // 2
            self.geometry(f"{DEFAULT_WIDTH}x{DEFAULT_HEIGHT}+{x}+{y}")
            
            # Show window after geometry is set - without stealing focus
            self.attributes('-topmost', False)
            self.deiconify()
            try:
                import ctypes
                hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
                SW_SHOWNOACTIVATE = 4
                ctypes.windll.user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
            except:
                pass
        
        # After window shown, clear text selections (but don't focus - would steal from game)
        try:
            self.after(150, lambda: (self.ring_finder.system_entry.selection_clear() if hasattr(self, 'ring_finder') and hasattr(self.ring_finder, 'system_entry') else None))
            self.after(150, lambda: (self.sysfinder_ref_entry.selection_clear() if hasattr(self, 'sysfinder_ref_entry') else None))
        except Exception:
            pass
        self.after(50, lambda: self.state("zoomed") if zoomed else None)
        # After the main window has settled, including its "Stay on top"
        self.after(700, self.vr_window.apply)

    # ---------- Minimum window width ----------
    def _content_min_width(self):
        """Width the tabs area needs to show every tab name, button and filter row.
        Measured once: language, theme and UI scale only change with a restart."""
        width = getattr(self, '_measured_content_width', None)
        if width is None:
            try:
                self.update_idletasks()
                width = needed_width(self.notebook.master)
                log.info(f"Minimum content width: {width}")
            except Exception:
                log.exception("Could not measure the minimum content width")
                width = self._scaled_px(1100)
            self._measured_content_width = width
        return width

    def _screen_edges(self, x, y, width, height):
        """Left and right edge of the usable area of the screen this rectangle is on."""
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes

                class MonitorInfo(ctypes.Structure):
                    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

                user32 = ctypes.WinDLL("user32")
                user32.MonitorFromRect.restype = wintypes.HMONITOR
                user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
                info = MonitorInfo(cbSize=ctypes.sizeof(MonitorInfo))
                rect = wintypes.RECT(x, y, x + width, y + height)
                monitor = user32.MonitorFromRect(ctypes.byref(rect), 2)  # MONITOR_DEFAULTTONEAREST
                if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                    return info.rcWork.left, info.rcWork.right
            except Exception:
                log.exception("Could not read the screen size")
        return 0, self.winfo_screenwidth()

    def _fit_min_width(self, x, y, width, height):
        """Set the minimum window width for the screen this rectangle is on, and return the
        x and width that respect it."""
        left, right = self._screen_edges(x, y, width, height)
        minimum = self._content_min_width() + (self._scaled_px(280) if self._sidebar_visible else 0)
        minimum = min(minimum, right - left)
        if minimum != getattr(self, '_min_window_width', None):
            self._min_window_width = minimum
            self.minsize(minimum, MIN_WINDOW_HEIGHT)
        if width < minimum:
            x = max(left, min(x, right - minimum))
            width = minimum
        return x, width

    def _apply_min_width(self):
        """Update the minimum width and widen the window when it is too narrow for it."""
        state = self.state()
        if state not in ("normal", "zoomed"):
            return  # Applied when the window is shown again
        x, y, width, height = self.winfo_x(), self.winfo_y(), self.winfo_width(), self.winfo_height()
        new_x, new_width = self._fit_min_width(x, y, width, height)
        if state == "normal" and new_width != width:
            self.geometry(f"{new_width}x{height}+{new_x}+{y}")
            self.update_idletasks()

    def _constrain_sidebar_width(self, position=None):
        if len(self.main_paned.panes()) < 2:
            return
        total_width = self.main_paned.winfo_width()
        if total_width < 400:
            return
        min_width = self._scaled_px(280)
        max_width = min(self._scaled_px(500), max(min_width, total_width - self._content_min_width()))
        if position is None:
            position = self.main_paned.sashpos(0)
        position = min(max(position, total_width - max_width), total_width - min_width)
        self.main_paned.sashpos(0, position)
        self._last_sidebar_width = total_width - position
        return position

    def _sidebar_sash_position(self, position):
        # Keep saved heights tied to the same pane when the order is reversed.
        if self._sidebar_cargo_on_top != self._sidebar_default_cargo_on_top:
            return self.sidebar_paned.winfo_height() - position
        return position

    def _swap_sidebar_panes(self) -> None:
        from config import save_sidebar_cargo_on_top
        paned = self.sidebar_paned
        position = paned.sashpos(0)
        height = paned.winfo_height()
        self._sidebar_cargo_on_top = not self._sidebar_cargo_on_top
        top_pane = self._cargo_pane if self._sidebar_cargo_on_top else self._presets_pane
        paned.insert(0, top_pane)
        paned.update_idletasks()
        paned.sashpos(0, height - position)
        save_sidebar_cargo_on_top(self._sidebar_cargo_on_top)
        self._save_sash_positions_now()

    def _show_sidebar_menu(self) -> None:
        tc = self.theme_colors
        menu = tk.Menu(self, tearoff=0, bg=tc["bg_accent"], fg=tc["fg"],
                       activebackground=tc["selection_bg"], activeforeground=tc["selection_fg"],
                       bd=0, relief="flat", font=self._scaled_font(9))
        key = 'sidebar.hide_sidebar' if self._sidebar_visible else 'sidebar.show_sidebar'
        menu.add_command(label=t(key), command=self._toggle_sidebar_visibility)
        menu.add_command(label=t('sidebar.swap_panels'), command=self._swap_sidebar_panes,
                         state=tk.NORMAL if self._sidebar_visible else tk.DISABLED)
        button = self.sidebar_toggle_btn
        x = button.winfo_rootx()
        y = button.winfo_rooty() - menu.yposition(tk.END) - 30 if button.winfo_rooty() > 300 else button.winfo_rooty() + button.winfo_height()
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _toggle_sidebar_visibility(self) -> None:
        """Show or hide the Ship Presets + Cargo Monitor sidebar column"""
        if self._sidebar_visible:
            try:
                from config import save_main_sash_position
                self._sidebar_last_sash_pos = self._constrain_sidebar_width()
                if self._sidebar_last_sash_pos is not None:
                    save_main_sash_position(self._sidebar_last_sash_pos)
            except Exception:
                self._sidebar_last_sash_pos = None
            self.main_paned.forget(self._sidebar_frame)
            self._sidebar_visible = False
            self._apply_min_width()
        else:
            sidebar_width = getattr(self, '_last_sidebar_width', self._scaled_px(300))
            # Widen the window first, so the sidebar is never squeezed into a too narrow one
            self._sidebar_visible = True
            self._apply_min_width()

            # Use the last actual width instead of the children's wider size request on reinsert.
            self._sidebar_frame.grid_propagate(False)
            self._sidebar_frame.configure(width=self._sidebar_frame.winfo_width())
            self.main_paned.add(self._sidebar_frame, weight=0)
            self.main_paned.update_idletasks()
            self._constrain_sidebar_width(self.main_paned.winfo_width() - sidebar_width)
            self.main_paned.pane(self._sidebar_frame, weight=1)
            self._sidebar_frame.grid_propagate(True)
            self.main_paned.update_idletasks()
