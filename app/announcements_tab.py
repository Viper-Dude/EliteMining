"""Announcements tab, TTS controls and announcement presets (moved from main.py)."""

import logging
import os
import tkinter as tk
from tkinter import ttk

import announcer
from app_utils import create_action_button
from config import _load_cfg
from core.constants import ANNOUNCEMENT_TOGGLES
from localization import t
from ui.stepper import Stepper
from ui.striped_treeview import StripedTreeview
from ui.theme import modern_color
from ui.themed_checkbox import ThemedCheckbutton
from ui.themed_slider import ThemedSlider, slider_colors
from ui.tooltip import ToolTip

log = logging.getLogger("EliteMining")

class AnnouncementsTabMixin:
    def _build_tts_controls(self, parent) -> None:
        """Announcement voice and volume (also used as the default for Speak (TTS) events)"""
        _bg = "#000000" if self.current_theme == "elite_orange" else "#1e1e1e"
        _slider_trough = "#1a1a1a" if self.current_theme == "elite_orange" else "#444444"
        _slider_active = "#ff6600" if self.current_theme == "elite_orange" else "#444444"
        _slider_fg = "#ff8c00" if self.current_theme == "elite_orange" else "#ffffff"
        _btn_kw = dict(bg="#2a4a2a", fg="#e0e0e0", activebackground="#3a5a3a", activeforeground="#ffffff",
                       relief="ridge", bd=1, font=self._scaled_font(8, "normal"), cursor="hand2")

        box = tk.Frame(parent, bg=_bg)
        box.grid(row=1, column=0, rowspan=2, sticky="sw", padx=(round(500 * self.ui_scale), 0), pady=(0, round(40 * self.ui_scale)))
        try:
            voice_values = announcer.list_voices()
        except Exception as e:
            log.error(f"Error getting voice list: {e}")
            voice_values = []
        if not hasattr(self, 'voice_choice'):
            self.voice_choice = tk.StringVar(value="")

        voice_label = tk.Label(box, text=t('settings.tts_voice'), bg=_bg, fg="#ffffff", font=self._scaled_font(9))
        voice_label.grid(row=1, column=0, sticky="w")
        ToolTip(voice_label, t('settings.tts_config_desc'))
        self.voice_combo = ttk.Combobox(box, textvariable=self.voice_choice, state="readonly", width=10,
                                        font=self._scaled_font(9), values=voice_values)
        self.voice_combo.grid(row=1, column=1, sticky="ew", padx=(8, 0))

        def _test_voice_interface():
            try:
                announcer.say(t('settings.tts_test_message'))
            except Exception as e:
                log.error(f"Error testing voice: {e}")
        tk.Button(box, text=t('settings.test_voice'), command=_test_voice_interface, **_btn_kw).grid(row=1, column=2, sticky="w", padx=(8, 0))

        def _fix_tts_interface():
            try:
                announcer.diagnose_tts()
                success = announcer.reinitialize_tts()
                if success:
                    announcer.say(t('settings.tts_reset_message'))
                    print("[INTERFACE] TTS engine reinitialized successfully")
                    self._refresh_voice_list()
                else:
                    log.error("[INTERFACE] Failed to reinitialize TTS engine")
            except Exception as e:
                log.error(f"[INTERFACE] Error reinitializing TTS: {e}")
        fix_tts_btn = tk.Button(box, text=t('settings.reset_tts'), command=_fix_tts_interface, **_btn_kw)
        fix_tts_btn.grid(row=0, column=2, sticky="w", padx=(8, 0), pady=(0, 6))
        ToolTip(fix_tts_btn, t('tooltips.fix_tts'))

        if not hasattr(self, 'voice_volume'):
            try:
                self.voice_volume = tk.IntVar(value=announcer.get_volume())
            except Exception:
                self.voice_volume = tk.IntVar(value=80)

        def _on_volume_change(v):
            try:
                announcer.set_volume(int(float(v)))
                from config import update_config_value
                update_config_value("tts_volume", int(float(v)))
            except Exception as e:
                log.error(f"Error changing TTS volume: {e}")

        tk.Label(box, text=t('settings.tts_volume'), bg=_bg, fg="#ffffff", font=self._scaled_font(9)).grid(row=0, column=0, sticky="w", pady=(0, 6))
        # Slider with its value to the right ("100%") instead of floating above it
        vol_row = tk.Frame(box, bg=_bg)
        vol_row.grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=(0, 6))
        ThemedSlider(vol_row, 0, 100, self.voice_volume, command=_on_volume_change, length=self._scaled_px(160),
                     bg=_bg, fg=_slider_fg, font=self._scaled_font(9), show_value=False,
                     scale=self._scaled_px(100) / 100, **slider_colors(self.current_theme)).pack(side="left")
        vol_text = tk.StringVar()
        def _sync_vol_text(*_a):
            try:
                vol_text.set(f"{int(self.voice_volume.get())}%")
            except (tk.TclError, ValueError):
                pass
        self.voice_volume.trace_add("write", _sync_vol_text)
        _sync_vol_text()
        tk.Label(vol_row, textvariable=vol_text, bg=_bg, fg=_slider_fg, font=self._scaled_font(9),
                 width=4, anchor="e").pack(side="left", padx=(6, 0))

        try:
            cfg = _load_cfg()
            saved_voice = cfg.get("tts_voice")
            if saved_voice and saved_voice in voice_values:
                self.voice_choice.set(saved_voice)
                try:
                    announcer.set_voice(saved_voice)
                except Exception as e:
                    log.error(f"Error setting saved voice: {e}")
            elif voice_values:
                self.voice_choice.set(voice_values[0])
            self.voice_volume.set(cfg.get("tts_volume", 80))
        except Exception:
            if voice_values:
                self.voice_choice.set(voice_values[0])

        def _on_voice_change_interface(event=None):
            try:
                sel = self.voice_choice.get()
                announcer.set_voice(sel)
                from config import update_config_value
                update_config_value("tts_voice", sel)
            except Exception as e:
                log.error(f"Error changing TTS voice: {e}")
        self.voice_combo.bind("<<ComboboxSelected>>", _on_voice_change_interface)

        # Refresh voice list after a short delay to ensure announcer is fully initialized
        self.after(100, self._refresh_voice_list)

    def _build_announcements_tab(self, frame: ttk.Frame) -> None:
        """Build the Announcements settings tab with full material functionality"""
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(2, weight=1)
        
        # Active preset tracking
        self._active_preset_num = None
        self._active_preset_snapshot = None  # Snapshot of settings when preset was loaded

        # Active ship preset tracking
        self._active_ship_preset_name = None
        self._active_ship_preset_snapshot = None  # Snapshot of settings when preset was loaded
        self._active_ship_announcement_slot = None  # Linked announcement preset slot for the active ship preset

        # Basic announcement controls
        from ui.help_link import create_help_link
        announcement_heading = ttk.Frame(frame)
        announcement_heading.grid(row=0, column=0, sticky="nw", pady=(0, 10))
        ttk.Label(announcement_heading, text=t('settings.announcement_settings'), font=self._scaled_font(12, "bold")).pack(side="left")
        create_help_link(announcement_heading, "announcement-panel", t('common.help_tooltip'), ToolTip).pack(side="left", padx=(6, 0))

        # Check if prospector panel is available for advanced controls
        if hasattr(self, 'prospector_panel') and self.prospector_panel:
            # Import materials for full functionality
            try:
                from prospector_panel import ANNOUNCEMENT_TOGGLES, KNOWN_MATERIALS, CORE_ONLY
                
                # Main controls frame
                main_controls = ttk.Frame(frame)
                main_controls.grid(row=1, column=0, sticky="ew", pady=(0, 2))
                frame.columnconfigure(0, weight=1)
                
                # Left side: Announcement toggles
                toggles_frame = ttk.Frame(main_controls)
                toggles_frame.pack(side="left", padx=(0, 20))
                
                # Get theme for checkbox styling
                from config import load_theme
                _ann_cb_theme = load_theme()
                if _ann_cb_theme == "elite_orange":
                    _ann_cb_bg = "#000000"  # Black background for orange theme
                    _ann_cb_select = "#000000"
                else:
                    _ann_cb_bg = "#1e1e1e"
                    _ann_cb_select = "#1e1e1e"
                
                # Add announcement toggles if available
                if hasattr(self, 'announcement_vars') and self.announcement_vars:
                    ttk.Label(toggles_frame, text=t('settings.announcement_types'), font=self._scaled_font(9, "bold")).pack(anchor="w")
                    
                    # Localized display names and help texts for announcement toggles
                    toggle_display = {
                        "Core Asteroids": (t('settings.core_asteroids'), t('settings.core_asteroids_help')),
                        "Non-Core Asteroids": (t('settings.non_core_asteroids'), t('settings.non_core_asteroids_help'))
                    }
                    
                    self._ann_toggle_checks = {}
                    self._ann_toggle_base_fg = {}
                    for name, (_fname, helptext) in ANNOUNCEMENT_TOGGLES.items():
                        # Check if the variable exists before trying to use it
                        if name in self.announcement_vars:
                            # Get localized display name and help text
                            display_name, localized_help = toggle_display.get(name, (name, helptext))
                            checkbox = ThemedCheckbutton(toggles_frame, text=display_name, 
                                                    variable=self.announcement_vars[name], 
                                                    bg=_ann_cb_bg, fg="#ffffff", selectcolor=_ann_cb_select, 
                                                    activebackground=_ann_cb_bg, activeforeground="#ffffff", 
                                                    highlightthickness=0, bd=0, font=self._scaled_font(9), 
                                                    padx=4, pady=1, anchor="w")
                            checkbox.pack(anchor="w", padx=(10, 0))
                            self._ann_toggle_checks[name] = checkbox
                            ToolTip(checkbox, localized_help)
                
                # Right side: Threshold controls
                thr = ttk.Frame(main_controls)
                thr.pack(side="left")
                ttk.Label(thr, text=t('settings.announce_at')).pack(side="left")
                # Use theme-aware colors for spinbox
                _ann_spinbox_fg = "#ff8c00" if self.current_theme == "elite_orange" else "#ffffff"
                def _ann_threshold_changed(event=None):
                    try:
                        value = round(max(0.0, min(100.0, float(self.prospector_panel.threshold.get()))), 1)
                    except (ValueError, tk.TclError):
                        value = _load_cfg().get('announce_threshold', 20.0)
                    self.prospector_panel.threshold.set(value)
                    self.prospector_panel._save_threshold_value()
                    self._ann_check_modified()
                sp = Stepper(thr, 0.0, 100.0, self.prospector_panel.threshold, increment=0.5, width=5,
                             command=_ann_threshold_changed, bg=ttk.Style().lookup("TFrame", "background") or "#1e1e1e",
                             fg=_ann_spinbox_fg, font=self._scaled_font(9), scale=self._scaled_px(100) / 100,
                             accent=slider_colors(self.current_theme)["accent"])
                sp.pack(side="left", padx=(6, 4))
                self._ann_threshold_spin = sp
                ttk.Label(thr, text="%").pack(side="left")  # unit sits next to its value
                ToolTip(sp.entry, t('tooltips.announcement_threshold'))
                
                announcement_button = create_action_button if getattr(self, 'current_theme', '') in ('modern', 'modern_slate', 'modern_orange') else tk.Button
                set_all_btn = announcement_button(thr, text=t('settings.set_all'), command=self._ann_set_all_threshold,
                                       bg="#2a4a5a", fg="#ffffff", 
                                       activebackground="#3a5a6a", activeforeground="#ffffff",
                                       relief="solid", bd=1, cursor="hand2", pady=2, padx=8)
                set_all_btn.pack(side="left", padx=(10, 0))
                ToolTip(set_all_btn, t('tooltips.set_all_threshold'))
                self._build_tts_controls(frame)

                # Materials section label - fixed position to always stay visible
                ttk.Label(frame, text=t('settings.select_minerals'),
                          font=self._scaled_font(10, "bold")).grid(row=2, column=0, sticky="w", pady=(0, 2))

                # Create the full material tree with functionality
                materials_frame = ttk.Frame(frame)
                materials_frame.grid(row=3, column=0, sticky="nsew", pady=(0, 10))
                materials_frame.columnconfigure(0, weight=1)
                materials_frame.rowconfigure(0, weight=1)
                
                # Make rows 0-2 fixed height (don't shrink), only row 3 is expandable
                frame.rowconfigure(0, weight=0, minsize=40)  # Top controls row
                frame.rowconfigure(1, weight=0, minsize=40)  # Main controls row  
                frame.rowconfigure(2, weight=0, minsize=30)  # Label row - always visible
                frame.rowconfigure(3, weight=1)  # Tree row - expandable

                # Configure Announcements Treeview style to match other tables
                style = ttk.Style()
                from config import load_theme
                ann_theme = load_theme()
                if ann_theme == "elite_orange":
                    ann_fg = "#ff8c00"
                    ann_bg = "#1e1e1e"
                else:
                    ann_fg = "#e6e6e6"
                    ann_bg = "#1e1e1e"
                
                style.configure("Announcements.Treeview",
                               background=ann_bg,
                               fieldbackground=ann_bg,
                               foreground=ann_fg,
                               font=self._scaled_font(9),
                               rowheight=self._scaled_px(28))
                style.configure("Announcements.Treeview.Heading",
                               foreground=ann_fg,
                               font=self._scaled_font(9, "bold"))

                # Material tree
                self.ann_mat_tree = StripedTreeview(materials_frame, columns=("announce", "material", "minpct"), show="headings", height=18, style="Announcements.Treeview", selectmode="none")
                self.ann_mat_tree.heading("announce", text=t('settings.announce'))
                self.ann_mat_tree.heading("material", text=t('settings.mineral'))
                self.ann_mat_tree.heading("minpct", text=t('settings.minimal_pct'))

                # minwidth is derived from the actual rendered header text width (at the
                # scaled heading font) rather than a fixed guess, so headers can never be
                # squeezed below what their own label needs, at any UI scale or language.
                import tkinter.font as _ann_tkfont
                _ann_heading_font = _ann_tkfont.Font(font=self._scaled_font(9, "bold"))
                _ann_header_pad = self._scaled_px(24)  # header cell padding + sort-arrow space

                def _ann_min_for(col_name):
                    header_text = self.ann_mat_tree.heading(col_name, "text")
                    return _ann_heading_font.measure(header_text) + _ann_header_pad

                _ann_minwidths = {
                    "announce": _ann_min_for("announce"),
                    "material": _ann_min_for("material"),
                    "minpct": _ann_min_for("minpct"),
                }
                self.ann_mat_tree.column("announce", width=max(self._scaled_px(90), _ann_minwidths["announce"]),
                                          minwidth=_ann_minwidths["announce"], anchor="center", stretch=False)
                self.ann_mat_tree.column("material", width=max(self._scaled_px(300), _ann_minwidths["material"]),
                                          minwidth=_ann_minwidths["material"], anchor="center", stretch=False)
                self.ann_mat_tree.column("minpct", width=max(self._scaled_px(100), _ann_minwidths["minpct"]),
                                          minwidth=_ann_minwidths["minpct"], anchor="center", stretch=False)
                self.ann_mat_tree.grid(row=0, column=0, sticky="nsew")

                ann_scrollbar = ttk.Scrollbar(materials_frame, orient="vertical", command=self.ann_mat_tree.yview)
                ann_scrollbar.grid(row=0, column=1, sticky="ns")
                self.ann_mat_tree.configure(yscrollcommand=ann_scrollbar.set)
                ann_hscrollbar = ttk.Scrollbar(materials_frame, orient="horizontal", command=lambda *a: (self.ann_mat_tree.xview(*a), self.ann_mat_tree.after_idle(_ann_position_minpct_spinboxes)))
                ann_hscrollbar.grid(row=1, column=0, sticky="ew")
                # Show the horizontal scrollbar only when the columns are wider than the table
                def _ann_xscroll_set(lo, hi):
                    if float(lo) <= 0.0 and float(hi) >= 1.0:
                        ann_hscrollbar.grid_remove()
                    else:
                        ann_hscrollbar.grid()
                    ann_hscrollbar.set(lo, hi)
                self.ann_mat_tree.configure(xscrollcommand=_ann_xscroll_set)

                # Columns are fixed-width (stretch=False) so drags stick; fill the
                # table once with the Mineral column on first layout only.
                _ann_filled = [False]
                # Restore saved widths (never below the header-based minimum)
                try:
                    from config import load_announcement_column_widths
                    _ann_saved = load_announcement_column_widths()
                    for _c, _w in (_ann_saved or {}).items():
                        if _c in _ann_minwidths:
                            self.ann_mat_tree.column(_c, width=max(int(_w), _ann_minwidths[_c]))
                            _ann_filled[0] = True
                except Exception as e:
                    print(f"[DEBUG] Could not load Announcement column widths: {e}")

                def _ann_save_widths(event=None):
                    try:
                        from config import save_announcement_column_widths
                        save_announcement_column_widths(
                            {c: int(self.ann_mat_tree.column(c, "width")) for c in ("announce", "material", "minpct")})
                    except Exception as e:
                        print(f"[DEBUG] Could not save Announcement column widths: {e}")
                self.ann_mat_tree.bind("<ButtonRelease-1>", _ann_save_widths, add='+')

                def _ann_fill_once(event):
                    if _ann_filled[0] or event.width < 200:
                        return
                    _ann_filled[0] = True
                    others = sum(int(self.ann_mat_tree.column(c, "width")) for c in ("announce", "minpct"))
                    free = event.width - others - self._scaled_px(4)
                    if free > int(self.ann_mat_tree.column("material", "width")):
                        self.ann_mat_tree.column("material", width=free)
                self.ann_mat_tree.bind("<Configure>", _ann_fill_once, add='+')

                # Configure alternating row colors
                self.ann_mat_tree.tag_configure('oddrow', background='#1e1e1e')
                self.ann_mat_tree.tag_configure('evenrow', background='#252525')

                # Create spinboxes for per-material thresholds
                self._ann_minpct_spin = {}
                self._ann_minpct_vars = {}

                # Stepper field colours follow the active theme instead of fixed white/grey.
                if self.current_theme in ('modern', 'modern_slate', 'modern_orange'):
                    _ann_field_bg, _ann_field_btn = modern_color("#14171B"), modern_color("#262C34")
                else:
                    _ann_field_bg, _ann_field_btn = "#151515", "#2d2d2d"
                _ann_diff_fg = self._preset_diff_fg()

                # Values changed since the active preset was last saved or loaded get an
                # accent colour (no active preset = no tint). Deferred so bulk changes
                # (Set all, presets) cost one pass.
                _ann_tint_pending = [False]
                def _ann_apply_tint():
                    _ann_tint_pending[0] = False
                    _snap = getattr(self, '_active_preset_snapshot', None)
                    _saved = (_snap or {}).get('min_pct_map') if getattr(self, '_active_preset_num', None) is not None else None
                    for _m, _sp in self._ann_minpct_spin.items():
                        try:
                            _val = round(float(self._ann_minpct_vars[_m].get()), 1)
                        except Exception:
                            continue
                        _changed = _saved is not None and _m in _saved and _val != _saved[_m]
                        _fg = _ann_diff_fg if _changed else _ann_spinbox_fg
                        try:
                            _sp.configure(fg=_fg, insertbackground=_fg)
                        except tk.TclError:
                            pass
                    _snap_on = _snap if getattr(self, '_active_preset_num', None) is not None else None
                    # "Announce at" threshold
                    _thr = getattr(self, '_ann_threshold_spin', None)
                    if _thr is not None:
                        try:
                            _chg = (_snap_on is not None and 'announce_threshold' in _snap_on
                                    and round(float(self.prospector_panel.threshold.get()), 1) != _snap_on['announce_threshold'])
                        except Exception:
                            _chg = False
                        _fg = _ann_diff_fg if _chg else _ann_spinbox_fg
                        try:
                            _thr.configure(fg=_fg, insertbackground=_fg)
                        except tk.TclError:
                            pass
                    # Core / Non-Core Asteroids checkboxes
                    for _name, _cb in getattr(self, '_ann_toggle_checks', {}).items():
                        try:
                            _now = str(_cb.cget("fg"))
                            if _now != _ann_diff_fg:
                                self._ann_toggle_base_fg[_name] = _now
                            _chg = (_snap_on is not None and _name in _snap_on
                                    and bool(self.announcement_vars[_name].get()) != bool(_snap_on[_name]))
                            _cb.configure(fg=_ann_diff_fg if _chg else self._ann_toggle_base_fg.get(_name, _now))
                        except (tk.TclError, KeyError):
                            pass
                    # Announce column: a table cell can't be coloured alone, so the whole row is
                    _tree = getattr(self, 'ann_mat_tree', None)
                    if _tree is not None:
                        try:
                            _tree.tag_configure('ann_changed', foreground=_ann_diff_fg)
                            _snap_map = (_snap_on or {}).get('announce_map', {})
                            for _m in KNOWN_MATERIALS:
                                _chg = (_snap_on is not None
                                        and bool(self.prospector_panel.announce_map.get(_m, True)) != bool(_snap_map.get(_m, True)))
                                _tags = tuple(_tree.item(_m, 'tags'))
                                if _chg and 'ann_changed' not in _tags:
                                    _tree.item(_m, tags=_tags + ('ann_changed',))
                                elif not _chg and 'ann_changed' in _tags:
                                    _tree.item(_m, tags=tuple(x for x in _tags if x != 'ann_changed'))
                        except tk.TclError:
                            pass
                def _ann_queue_tint(*_a):
                    if not _ann_tint_pending[0]:
                        _ann_tint_pending[0] = True
                        self.after_idle(_ann_apply_tint)
                self._ann_queue_tint = _ann_queue_tint  # also fired when the preset snapshot changes
                self.prospector_panel.threshold.trace_add("write", _ann_queue_tint)
                for _tv in getattr(self, 'announcement_vars', {}).values():
                    _tv.trace_add("write", _ann_queue_tint)

                def _on_ann_minpct_change_factory(material):
                    def _on_change():
                        try:
                            v = float(self._ann_minpct_vars[material].get())
                            v = round(max(0.0, min(100.0, v)), 1)
                            self._ann_minpct_vars[material].set(v)  # Update UI with validated value
                            self.prospector_panel.min_pct_map[material] = v
                            self.prospector_panel._save_min_pct_map()
                            self._ann_check_modified()
                        except ValueError:
                            # Reset to current saved value on invalid input
                            self._ann_minpct_vars[material].set(self.prospector_panel.min_pct_map.get(material, 0.0))
                    return _on_change

                # Populate with materials and create spinboxes
                row_idx = 0
                for mat in KNOWN_MATERIALS:
                    flag = self._ann_flag(self.prospector_panel.announce_map.get(mat, True))
                    row_tag = 'evenrow' if row_idx % 2 == 0 else 'oddrow'
                    # Get localized material name for display
                    from localization import get_material
                    display_mat = get_material(mat)
                    if mat in CORE_ONLY:
                        self.ann_mat_tree.insert("", "end", iid=mat, values=(flag, display_mat, t('settings.core_only')), tags=(row_tag,))
                    else:
                        self.ann_mat_tree.insert("", "end", iid=mat, values=(flag, display_mat, ""), tags=(row_tag,))
                        
                        # Create spinbox for non-core materials
                        v = self.prospector_panel.min_pct_map.get(mat, 0.0)
                        self._ann_minpct_vars[mat] = tk.DoubleVar(value=v)
                        
                        self._ann_minpct_spin[mat] = Stepper(
                            self.ann_mat_tree, 0.0, 100.0, self._ann_minpct_vars[mat], increment=0.5, width=5,
                            command=_on_ann_minpct_change_factory(mat), bg=_ann_field_bg, field_bg=_ann_field_bg,
                            button_bg=_ann_field_btn, fg=_ann_spinbox_fg, font=self._scaled_font(9),
                            scale=self._scaled_px(100) / 100, accent=slider_colors(self.current_theme)["accent"])
                        self._ann_minpct_vars[mat].trace_add("write", _ann_queue_tint)
                    row_idx += 1

                _ann_queue_tint()

                # Click on treeview (not on spinbox) to clear spinbox focus
                def _clear_spinbox_focus(event):
                    # Check if click is not on a spinbox
                    widget = event.widget.winfo_containing(event.x_root, event.y_root)
                    if not isinstance(getattr(widget, 'master', None), Stepper):
                        frame.focus_set()
                self.ann_mat_tree.bind("<Button-1>", _clear_spinbox_focus, add='+')

                # Add double-click handler to toggle announcement
                def _ann_toggle_announce(event):
                    if self.ann_mat_tree.identify_region(event.x, event.y) != "cell":
                        return  # headers and column dividers are not toggles
                    item = self.ann_mat_tree.identify_row(event.y)
                    if item and item in KNOWN_MATERIALS:
                        col = self.ann_mat_tree.identify_column(event.x)
                        if col == "#1":  # First column (announce)
                            try:
                                # Toggle
                                current_state = self.prospector_panel.announce_map.get(item, True)
                                new_state = not current_state
                                self.prospector_panel.announce_map[item] = new_state
                                self.prospector_panel._save_announce_map()
                                
                                # Update display immediately
                                flag = self._ann_flag(new_state)
                                current = self.ann_mat_tree.item(item, "values")
                                self.ann_mat_tree.item(item, values=(flag, current[1], current[2]))
                                print(f"Toggled {item}: {current_state} → {new_state}")
                                self._ann_check_modified()
                            except Exception as e:
                                log.error(f"Error toggling {item}: {e}")

                # Single click on the checkbox toggles (no double-click needed)
                self.ann_mat_tree.bind("<Button-1>", _ann_toggle_announce, add='+')

                # Position spinboxes
                def _ann_position_minpct_spinboxes():
                    try:
                        for material, spinbox in self._ann_minpct_spin.items():
                            if material in CORE_ONLY:
                                continue
                                
                            # Get the bounding box of the item
                            bbox = self.ann_mat_tree.bbox(material, "#3")  # Third column
                            if bbox:
                                x, y, width, height = bbox
                                # Scale-aware width that grows a little with the column; inset
                                # top/bottom so neighbouring boxes read as separate fields.
                                spinbox_width = min(max(width - self._scaled_px(8), 1),
                                                    max(self._scaled_px(96), int(width * 0.5)))
                                pad_y = self._scaled_px(3)
                                x_offset = (width - spinbox_width) // 2
                                spinbox.place(in_=self.ann_mat_tree, x=x + x_offset, y=y + pad_y,
                                              width=spinbox_width, height=max(height - 2 * pad_y, 1))
                            else:
                                spinbox.place_forget()
                    except Exception:
                        pass

                # Position spinboxes initially and on scroll
                self.ann_mat_tree.update_idletasks()
                _ann_position_minpct_spinboxes()
                
                def _ann_yscroll_set(lo, hi):
                    ann_scrollbar.set(lo, hi)
                    _ann_position_minpct_spinboxes()
                self.ann_mat_tree.configure(yscroll=_ann_yscroll_set)

                # Keep spinboxes under the Minimal % column while a divider is dragged,
                # after release, and when the table is resized.
                def _ann_reposition_later(event=None):
                    self.ann_mat_tree.after_idle(_ann_position_minpct_spinboxes)
                self.ann_mat_tree.bind("<B1-Motion>", _ann_reposition_later, add='+')
                self.ann_mat_tree.bind("<ButtonRelease-1>", _ann_reposition_later, add='+')
                self.ann_mat_tree.bind("<Configure>", _ann_reposition_later, add='+')

                # Buttons frame
                btns = ttk.Frame(frame)
                btns.grid(row=4, column=0, sticky="w", pady=(8, 0))
                self._ann_preset_notice = ttk.Label(frame, text="", font=self._scaled_font(8))
                self._ann_preset_notice.grid(row=5, column=0, sticky="w", pady=(2, 0))
                
                select_all_btn = announcement_button(btns, text=t('settings.select_all'), command=self._ann_select_all,
                                          bg="#2a5a2a", fg="#ffffff", 
                                          activebackground="#3a6a3a", activeforeground="#ffffff",
                                          relief="solid", bd=1, cursor="hand2", pady=3)
                select_all_btn.pack(side="left")
                ToolTip(select_all_btn, t('tooltips.select_all_materials'))
                
                unselect_all_btn = announcement_button(btns, text=t('settings.unselect_all'), command=self._ann_unselect_all,
                                           bg="#5a2a2a", fg="#ffffff", 
                                           activebackground="#6a3a3a", activeforeground="#ffffff",
                                           relief="solid", bd=1, cursor="hand2", pady=3)
                unselect_all_btn.pack(side="left", padx=(6, 0))
                ToolTip(unselect_all_btn, t('tooltips.unselect_all_materials'))
                
                # Store preset buttons for dynamic updates
                if not hasattr(self, 'preset_buttons'):
                    self.preset_buttons = {}
                
                # Load custom preset names from config
                cfg = self.prospector_panel._load_cfg() if hasattr(self, 'prospector_panel') else {}
                preset_names = cfg.get('preset_names', {})
                
                # Add preset buttons
                _preset_is_orange = hasattr(self, 'current_theme') and self.current_theme == "elite_orange"
                _preset_btn_bg = "#4a4a2a" if _preset_is_orange else "#3a3a3a"
                _preset_btn_hover = "#5a5a3a" if _preset_is_orange else "#4a4a4a"
                _preset_btn_hl = "#2a2a1a" if _preset_is_orange else "#2a2a2a"
                for i in range(1, 7):  # Preset 1 to 6
                    # Get custom name or use default
                    custom_name = preset_names.get(str(i), t('settings.preset_button').format(num=i))
                    
                    preset_btn = tk.Button(btns, text=custom_name,
                                         bg=_preset_btn_bg, fg="#ffffff",
                                         activebackground=_preset_btn_hover, activeforeground="#ffffff",
                                         relief="raised", bd=1,
                                         width=13, font=self._scaled_font(9), cursor="hand2", pady=3,
                                         highlightbackground=_preset_btn_hl, highlightcolor=_preset_btn_hl)
                    preset_btn.pack(side="left", padx=(8, 0))
                    
                    # Store button reference
                    self.preset_buttons[i] = preset_btn
                    
                    # Bind left and right click events
                    preset_btn.bind("<Button-1>", lambda e, num=i: self._ann_load_preset(num))
                    # Right-click opens Load / Save / Rename so a stray click can't overwrite a preset
                    preset_btn.bind("<Button-3>", lambda e, num=i: self._ann_show_preset_menu(num, e))

                    # Ctrl+Click (left or right) or Middle-click to rename preset
                    preset_btn.bind("<Button-2>", lambda e, num=i: self._rename_preset(num))
                    preset_btn.bind("<Control-Button-1>", lambda e, num=i: self._rename_preset(num))
                    preset_btn.bind("<Control-Button-3>", lambda e, num=i: self._rename_preset(num))
                    
                    # Fix button state after clicks (prevent stuck sunken appearance)
                    preset_btn.bind("<ButtonRelease-1>", lambda e: self._ann_update_preset_buttons())
                    preset_btn.bind("<ButtonRelease-2>", lambda e: self._ann_update_preset_buttons())
                    preset_btn.bind("<ButtonRelease-3>", lambda e: self._ann_update_preset_buttons())
                    preset_btn.bind("<Control-ButtonRelease-1>", lambda e: self._ann_update_preset_buttons())
                    preset_btn.bind("<Control-ButtonRelease-3>", lambda e: self._ann_update_preset_buttons())
                    
                    # Add tooltip
                    ToolTip(preset_btn, t('settings.preset_actions'))
                
                # Restore active preset and reload its settings on startup
                try:
                    active_num = cfg.get('active_preset_num')
                    if active_num is not None:
                        preset_key = f'announce_preset_{active_num}'
                        data = cfg.get(preset_key)
                        if data:
                            preset_announce = data.get('announce_map', {}).copy()
                            preset_minpct = data.get('min_pct_map', {}).copy()
                            for material in KNOWN_MATERIALS:
                                if material not in preset_announce:
                                    preset_announce[material] = self.prospector_panel.announce_map.get(material, True)
                                if material not in preset_minpct:
                                    preset_minpct[material] = self.prospector_panel.min_pct_map.get(material, 20.0)
                            self.prospector_panel.announce_map = preset_announce
                            self.prospector_panel.min_pct_map = preset_minpct
                            self.prospector_panel.threshold.set(data.get('announce_threshold', 20.0))
                            if hasattr(self, 'announcement_vars') and self.announcement_vars:
                                if "Core Asteroids" in self.announcement_vars and 'Core Asteroids' in data:
                                    self.announcement_vars["Core Asteroids"].set(data['Core Asteroids'])
                                if "Non-Core Asteroids" in self.announcement_vars and 'Non-Core Asteroids' in data:
                                    self.announcement_vars["Non-Core Asteroids"].set(data['Non-Core Asteroids'])
                            if hasattr(self, '_ann_minpct_vars'):
                                for mat, var in self._ann_minpct_vars.items():
                                    if mat in self.prospector_panel.min_pct_map:
                                        var.set(self.prospector_panel.min_pct_map[mat])
                            self._ann_update_display()
                        self._active_preset_num = active_num
                        self._active_preset_snapshot = self._ann_get_current_snapshot()
                        self._ann_update_preset_buttons()
                except Exception:
                    pass
                
            except ImportError:
                # Fallback if imports fail
                ttk.Label(frame, text="Announcement settings require the Mining Session to be initialized.\nPlease restart the application if this persists.", 
                         font=self._scaled_font(10), foreground="orange").grid(row=1, column=0, sticky="w", padx=20, pady=20)
        else:
            # Simple message if prospector panel not available
            ttk.Label(frame, text="Announcement settings will be available after the Mining Session initializes.\nPlease restart the application if this persists.", 
                     font=self._scaled_font(10), foreground="orange").grid(row=1, column=0, sticky="w", padx=20, pady=20)

    def _ann_get_current_snapshot(self):
        """Get a snapshot of current announcement settings for comparison"""
        if not hasattr(self, 'prospector_panel') or not self.prospector_panel:
            return None
        try:
            snapshot = {
                'announce_map': self.prospector_panel.announce_map.copy(),
                'min_pct_map': {k: round(v, 1) for k, v in self.prospector_panel.min_pct_map.items()},
                'announce_threshold': round(self.prospector_panel.threshold.get(), 1),
            }
            if hasattr(self, 'announcement_vars') and self.announcement_vars:
                if "Core Asteroids" in self.announcement_vars:
                    snapshot['Core Asteroids'] = self.announcement_vars["Core Asteroids"].get()
                if "Non-Core Asteroids" in self.announcement_vars:
                    snapshot['Non-Core Asteroids'] = self.announcement_vars["Non-Core Asteroids"].get()
            return snapshot
        except Exception:
            return None

    def _ann_is_preset_modified(self):
        """Check if current settings differ from the loaded preset snapshot"""
        if self._active_preset_num is None or self._active_preset_snapshot is None:
            return False
        current = self._ann_get_current_snapshot()
        if current is None:
            return False
        return current != self._active_preset_snapshot

    def _ann_set_active_preset(self, num):
        """Set the active preset and take a snapshot"""
        self._active_preset_num = num
        self._active_preset_snapshot = self._ann_get_current_snapshot()
        # Save to config — immediate attempt plus a delayed retry to beat the save throttle.
        # _save_announce_map/_save_min_pct_map fire just before this, so the immediate
        # save is often throttled (only cache-updated). The retry at 800 ms runs after
        # the 0.5 s throttle but within the 2 s cache TTL, so the load returns the full
        # in-memory cache (including all preset data) and the disk write succeeds.
        if hasattr(self, 'prospector_panel') and self.prospector_panel:
            try:
                cfg = self.prospector_panel._load_cfg()
                cfg['active_preset_num'] = num
                self.prospector_panel._save_cfg(cfg)
            except Exception:
                log.exception("Saving active announcement preset failed")

            def _retry_save():
                try:
                    cfg2 = self.prospector_panel._load_cfg()
                    cfg2['active_preset_num'] = num
                    self.prospector_panel._save_cfg(cfg2)
                except Exception:
                    log.exception("Retry saving active announcement preset failed")
            self.after(800, _retry_save)
        self._ann_update_preset_buttons()

    def _ann_clear_active_preset(self):
        """Clear active preset tracking"""
        self._active_preset_num = None
        self._active_preset_snapshot = None
        if hasattr(self, 'prospector_panel') and self.prospector_panel:
            try:
                cfg = self.prospector_panel._load_cfg()
                cfg.pop('active_preset_num', None)
                self.prospector_panel._save_cfg(cfg)
            except Exception:
                log.exception("Clearing active announcement preset failed")
        self._ann_update_preset_buttons()

    def _ann_update_preset_buttons(self):
        """Update all preset button visuals based on active state"""
        try:
            self._ann_queue_tint()  # refresh the per-mineral "changed since save" colouring
        except Exception:
            pass
        if not hasattr(self, 'preset_buttons'):
            return
        
        cfg = {}
        preset_names = {}
        if hasattr(self, 'prospector_panel') and self.prospector_panel:
            try:
                cfg = self.prospector_panel._load_cfg()
                preset_names = cfg.get('preset_names', {})
            except Exception:
                pass
        
        is_modified = self._ann_is_preset_modified()
        
        # Theme-aware colors
        is_orange = hasattr(self, 'current_theme') and self.current_theme == "elite_orange"
        if getattr(self, 'current_theme', '') in ('modern', 'modern_slate', 'modern_orange'):
            from ui.theme import get_theme_colors
            colors = get_theme_colors(self.current_theme)
            active_bg = colors['btn_bg_hover']
            active_hover = colors['btn_bg_hover']
            inactive_bg = colors['btn_bg']
            inactive_hover = colors['btn_bg_hover']
        elif is_orange:
            active_bg = "#5a3a0a"
            active_hover = "#6a4a1a"
            inactive_bg = "#4a4a2a"
            inactive_hover = "#5a5a3a"
        else:
            active_bg = "#2a4a6a"
            active_hover = "#3a5a7a"
            inactive_bg = "#3a3a3a"
            inactive_hover = "#4a4a4a"
        
        for i, btn in self.preset_buttons.items():
            base_name = preset_names.get(str(i), t('settings.preset_button').format(num=i))
            
            if i == self._active_preset_num:
                # Active preset — highlighted
                if is_modified:
                    diff_fg = self._preset_diff_fg()
                    btn.config(text=f"{base_name} *", bg=active_bg, fg=diff_fg,
                              activebackground=active_hover, activeforeground=diff_fg,
                              relief="raised")
                else:
                    btn.config(text=base_name, bg=active_bg, fg="#ffffff",
                              activebackground=active_hover, activeforeground="#ffffff",
                              relief="raised")
            else:
                # Inactive preset — default style
                btn.config(text=base_name, bg=inactive_bg, fg="#ffffff",
                          activebackground=inactive_hover, activeforeground="#ffffff",
                          relief="raised")

    def _ann_show_preset_menu(self, num, event):
        """Right-click menu for an announcement preset button."""
        from core.constants import get_menu_colors
        mc = get_menu_colors(self.current_theme)
        menu = tk.Menu(self, tearoff=0, bg=mc["bg"], fg=mc["fg"],
                       activebackground=mc["activebackground"], activeforeground=mc["activeforeground"],
                       font=self._scaled_font(9))
        menu.add_command(label=t('settings.preset_menu_load'), command=lambda: self._ann_load_preset(num))
        menu.add_command(label=t('settings.preset_menu_save'), command=lambda: self._ann_save_preset(num))
        menu.add_separator()
        menu.add_command(label=t('settings.preset_menu_rename'), command=lambda: self._rename_preset(num))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    @staticmethod
    def _ann_flag(enabled):
        """Checkbox-style glyph for the Announce column."""
        return "☑" if enabled else "☐"

    def _ann_check_modified(self):
        """Check if preset was modified and update button visuals"""
        self._ann_update_preset_buttons()

    def _ann_select_all(self):
        """Enable announcements for all materials"""
        if hasattr(self, 'prospector_panel') and self.prospector_panel:
            try:
                from prospector_panel import KNOWN_MATERIALS
                for mat in KNOWN_MATERIALS:
                    self.prospector_panel.announce_map[mat] = True
                self.prospector_panel._save_announce_map()
                self._ann_update_display()
                self._ann_check_modified()
            except Exception as e:
                log.error(f"Error in _ann_select_all: {e}")

    def _ann_unselect_all(self):
        """Disable announcements for all materials"""
        if hasattr(self, 'prospector_panel') and self.prospector_panel:
            try:
                from prospector_panel import KNOWN_MATERIALS
                for mat in KNOWN_MATERIALS:
                    self.prospector_panel.announce_map[mat] = False
                self.prospector_panel._save_announce_map()
                self._ann_update_display()
                self._ann_check_modified()
            except Exception as e:
                log.error(f"Error in _ann_unselect_all: {e}")

    def _ann_set_all_threshold(self):
        """Set all materials to the current threshold percentage"""
        if hasattr(self, 'prospector_panel') and self.prospector_panel:
            try:
                from prospector_panel import KNOWN_MATERIALS, CORE_ONLY
                threshold_val = self.prospector_panel.threshold.get()
                for mat in KNOWN_MATERIALS:
                    if mat not in CORE_ONLY:  # Only set threshold for non-core materials
                        self.prospector_panel.min_pct_map[mat] = threshold_val
                        # Update the spinbox if it exists
                        if hasattr(self, '_ann_minpct_vars') and mat in self._ann_minpct_vars:
                            self._ann_minpct_vars[mat].set(threshold_val)
                self.prospector_panel._save_min_pct_map()
                self._ann_check_modified()
            except Exception as e:
                log.error(f"Error in _ann_set_all_threshold: {e}")

    def _ann_update_display(self):
        """Update the announcements display"""
        if hasattr(self, 'ann_mat_tree') and hasattr(self, 'prospector_panel'):
            try:
                from prospector_panel import KNOWN_MATERIALS
                for mat in KNOWN_MATERIALS:
                    flag = self._ann_flag(self.prospector_panel.announce_map.get(mat, True))
                    current = self.ann_mat_tree.item(mat, "values")
                    if current:
                        self.ann_mat_tree.item(mat, values=(flag, current[1], current[2]))
            except Exception as e:
                log.error(f"Error in _ann_update_display: {e}")

    def _ann_save_preset(self, num):
        """Save current announcement settings as preset num"""
        if hasattr(self, 'prospector_panel') and self.prospector_panel:
            try:
                cfg = self.prospector_panel._load_cfg()
                preset_data = {
                    'announce_map': self.prospector_panel.announce_map.copy(),
                    'min_pct_map': self.prospector_panel.min_pct_map.copy(),
                    'announce_threshold': self.prospector_panel.threshold.get()
                }
                
                # Save Core/Non-Core settings if available
                if hasattr(self, 'announcement_vars') and self.announcement_vars:
                    if "Core Asteroids" in self.announcement_vars:
                        preset_data['Core Asteroids'] = self.announcement_vars["Core Asteroids"].get()
                    if "Non-Core Asteroids" in self.announcement_vars:
                        preset_data['Non-Core Asteroids'] = self.announcement_vars["Non-Core Asteroids"].get()
                
                cfg[f'announce_preset_{num}'] = preset_data
                self.prospector_panel._save_cfg(cfg)
                self._ann_set_active_preset(num)
                self._show_notice(self._ann_preset_notice, t('settings.preset_saved').format(num=num))
                
                # Visual feedback - flash button green then restore active style
                if hasattr(self, 'preset_buttons') and num in self.preset_buttons:
                    btn = self.preset_buttons[num]
                    btn.config(bg="#2a5a2a")
                    self.after(300, self._ann_update_preset_buttons)
            except Exception as e:
                log.error(f"Error saving preset {num}: {e}")

    def _ann_load_preset(self, num):
        """Load announcement settings from preset num"""
        if hasattr(self, 'prospector_panel') and self.prospector_panel:
            try:
                from prospector_panel import KNOWN_MATERIALS, CORE_ONLY
                cfg = self.prospector_panel._load_cfg()
                data = cfg.get(f'announce_preset_{num}')
                if not data:
                    from app_utils import centered_message
                    centered_message(self, t('settings.preset_load_title').format(num=num), t('settings.preset_empty').format(num=num))
                    return
                
                # Merge preset data with current materials to preserve new materials
                preset_announce = data.get('announce_map', {}).copy()
                preset_minpct = data.get('min_pct_map', {}).copy()
                
                # Fill in any missing materials with defaults
                for material in KNOWN_MATERIALS:
                    if material not in preset_announce:
                        preset_announce[material] = self.prospector_panel.announce_map.get(material, True)
                    if material not in preset_minpct:
                        preset_minpct[material] = self.prospector_panel.min_pct_map.get(material, 20.0)
                
                self.prospector_panel.announce_map = preset_announce
                self.prospector_panel.min_pct_map = preset_minpct
                self.prospector_panel.threshold.set(data.get('announce_threshold', 20.0))
                
                # Load Core/Non-Core settings if available
                if hasattr(self, 'announcement_vars') and self.announcement_vars:
                    if "Core Asteroids" in self.announcement_vars and 'Core Asteroids' in data:
                        self.announcement_vars["Core Asteroids"].set(data['Core Asteroids'])
                    if "Non-Core Asteroids" in self.announcement_vars and 'Non-Core Asteroids' in data:
                        self.announcement_vars["Non-Core Asteroids"].set(data['Non-Core Asteroids'])
                
                # Update spinboxes
                if hasattr(self, '_ann_minpct_vars'):
                    for mat, var in self._ann_minpct_vars.items():
                        if mat in self.prospector_panel.min_pct_map:
                            var.set(self.prospector_panel.min_pct_map[mat])
                
                self.prospector_panel._save_announce_map()
                self.prospector_panel._save_min_pct_map()
                self.prospector_panel._save_threshold_value()
                self._ann_update_display()
                self._ann_set_active_preset(num)
                self._show_notice(self._ann_preset_notice, t('settings.preset_loaded').format(num=num))
            except Exception as e:
                log.error(f"Error loading preset {num}: {e}")

    def _rename_preset(self, num):
        """Rename a preset with a custom name"""
        try:
            from config import load_theme
            from app_utils import get_app_icon_path
            
            cfg = self.prospector_panel._load_cfg() if hasattr(self, 'prospector_panel') else {}
            preset_names = cfg.get('preset_names', {})
            current_name = preset_names.get(str(num), t('settings.preset_button').format(num=num))
            
            # Theme colors
            theme = load_theme()
            bg = "#000000" if theme == "elite_orange" else "#1e1e1e"
            fg = "#ff8c00" if theme == "elite_orange" else "#e0e0e0"
            btn_bg = "#2a2a2a" if theme == "elite_orange" else "#3a3a3a"
            btn_fg = "#ff9900" if theme == "elite_orange" else "#ffffff"
            
            # Create dialog
            dialog = tk.Toplevel(self)
            dialog.withdraw()  # Hide initially to prevent blinking on wrong monitor
            dialog.title(t('settings.rename_preset').format(num=num))
            dialog.configure(bg=bg)
            dialog.resizable(False, False)
            
            # Set icon
            try:
                icon_path = get_app_icon_path()
                if icon_path and icon_path.endswith('.ico'):
                    dialog.iconbitmap(icon_path)
            except:
                pass
            
            # Main frame
            frame = tk.Frame(dialog, bg=bg, padx=20, pady=15)
            frame.pack(fill="both", expand=True)
            
            # Label
            tk.Label(frame, text=t('settings.enter_preset_name').format(num=num),
                    bg=bg, fg=fg,
                    font=self._scaled_font(10)).pack(pady=(0, 10))
            
            # Entry field
            name_var = tk.StringVar(value=current_name)
            entry = tk.Entry(frame, textvariable=name_var, 
                           width=25, font=self._scaled_font(10),
                           bg="#2a2a2a", fg="#ffffff",
                           insertbackground="#ffffff")
            entry.pack(pady=5)
            
            def save_name():
                new_name = name_var.get().strip()
                if new_name:
                    # Save to config
                    if 'preset_names' not in cfg:
                        cfg['preset_names'] = {}
                    cfg['preset_names'][str(num)] = new_name
                    self.prospector_panel._save_cfg(cfg)
                    
                    # Update button text with proper active styling
                    self._ann_update_preset_buttons()
                    
                    self._show_notice(self._ann_preset_notice, t('settings.preset_renamed').format(num=num, name=new_name))
                dialog.destroy()
            
            # Buttons
            btn_frame = tk.Frame(dialog, bg=bg)
            btn_frame.pack(pady=10)
            
            tk.Button(btn_frame, text=t('common.save'), command=save_name,
                     bg=btn_bg, fg=btn_fg, width=8,
                     activebackground="#4a4a4a", activeforeground=btn_fg,
                     font=self._scaled_font(9), relief="flat").pack(side="left", padx=5)
            tk.Button(btn_frame, text=t('common.cancel'), command=dialog.destroy,
                     bg=btn_bg, fg=btn_fg, width=8,
                     activebackground="#4a4a4a", activeforeground=btn_fg,
                     font=self._scaled_font(9), relief="flat").pack(side="left", padx=5)
            
            # Enter key to save
            entry.bind("<Return>", lambda e: save_name())
            
            from ui.dialogs import center_window
            dialog.bind("<Escape>", lambda e: dialog.destroy())
            dialog.update_idletasks()
            center_window(dialog, self)
            dialog.deiconify()
            dialog.attributes('-topmost', True)
            dialog.lift()
            dialog.focus_force()
            try:
                dialog.grab_set()
            except tk.TclError:
                pass
            entry.select_range(0, tk.END)
            entry.focus_set()

            def keep_on_top():
                if dialog.winfo_exists():
                    dialog.lift()
                    dialog.after(100, keep_on_top)
            keep_on_top()

        except Exception as e:
            log.error(f"Error renaming preset {num}: {e}")

    def _refresh_voice_list(self):
        """Refresh the TTS voice dropdown list"""
        try:
            if hasattr(self, 'voice_combo'):
                voice_values = announcer.list_voices()
                self.voice_combo['values'] = voice_values
                
                # Set saved voice or default
                cfg = _load_cfg()
                saved_voice = cfg.get("tts_voice")
                if saved_voice and saved_voice in voice_values:
                    self.voice_choice.set(saved_voice)
                    # Apply the saved voice to announcer
                    try:
                        announcer.set_voice(saved_voice)
                    except Exception:
                        log.exception("Could not apply saved voice")
                elif voice_values and not self.voice_choice.get():
                    self.voice_choice.set(voice_values[0])
                    
        except Exception:
            log.exception("Voice list refresh failed")

    def _load_announcement_settings(self) -> None:
        """Load announcement toggle settings from config.json only"""
        try:
            cfg = _load_cfg()
            announcement_settings = cfg.get("announcements", {})
            
            for name in ANNOUNCEMENT_TOGGLES:
                if name in announcement_settings:
                    try:
                        value = int(announcement_settings[name])
                        self.announcement_vars[name].set(value)
                    except Exception:
                        pass
        except Exception:
            pass

    # ---------- Announcement preference handling ----------
    def _save_announcement_preferences(self) -> None:
        """Save announcement settings to config.json and sync to .txt files for VoiceAttack"""
        try:
            from config import update_config_value
            announcements = {name: var.get() for name, var in self.announcement_vars.items()}
            update_config_value("announcements", announcements)
            
            # Also sync to .txt files for VoiceAttack compatibility (skip items with None filename - config.json only)
            for name, (fname, _help) in ANNOUNCEMENT_TOGGLES.items():
                # Skip items with no txt file (config.json only)
                if fname is None:
                    continue
                    
                base = os.path.splitext(fname)[0]
                value = str(self.announcement_vars[name].get())
                self._write_var_text(base, value)
            
            # Also save material settings to maintain consistency
            if hasattr(self, 'prospector_panel') and self.prospector_panel:
                self.prospector_panel._save_last_material_settings()
        except Exception as e:
            log.error(f"Error saving announcement preferences: {e}")

    def _on_announcement_change(self, *args) -> None:
        """Called when any announcement setting changes - auto-save to config"""
        self._save_announcement_preferences()
        self._ann_update_preset_buttons()

    def _setup_announcement_tracing(self):
        """Set up tracing for announcement variables after loading is complete"""
        for var in self.announcement_vars.values():
            var.trace('w', self._on_announcement_change)  # Save to config.json
        
        # Set up traces again after prospector panel is created
        self.after(500, self._setup_delayed_announcement_tracing)

    def _setup_delayed_announcement_tracing(self):
        """Set up announcement tracing again after prospector panel is ready"""
        for var in self.announcement_vars.values():
            # Clear existing traces first
            for trace_id in var.trace_vinfo():
                var.trace_vdelete("w", trace_id[1])
            # Set up fresh traces
            var.trace('w', self._on_announcement_change)
