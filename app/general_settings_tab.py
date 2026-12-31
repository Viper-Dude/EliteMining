"""Settings > Interface, Overlay, Mining and Data & Files sub-tab builders."""

import logging
import os
import sys
import tkinter as tk
from tkinter import ttk

from app_utils import compact_classic_button
import limpet_reminder
from config import _load_cfg, update_config_value
from localization import t
from ring_refill import CORE_DAYS_RANGE, DEFAULT_CORE_DAYS, DEFAULT_ROCK_HOURS, ROCK_HOURS_RANGE, refill_settings
from ui.color_swatches import ColorSwatchPicker
from ui.segmented_selector import SegmentedSelector
from ui.theme import modern_color
from ui.themed_checkbox import ThemedCheckbutton
from ui.themed_slider import ThemedSlider, slider_colors
from ui.tooltip import ToolTip

log = logging.getLogger("EliteMining")


class GeneralSettingsTabMixin:
    def _refresh_limpet_minimum(self) -> None:
        """Show the limpet minimum and warning voice of the ship currently flown"""
        if not hasattr(self, '_limpet_min_label'):
            return
        key = self._current_ship_key()
        ship = self._current_ship_label() if key else t('settings.limpet_reminder_no_ship')
        self._limpet_min_label.configure(text=t('settings.limpet_reminder_minimum').format(ship=ship))
        cfg = _load_cfg()
        self.limpet_minimum_var.set(limpet_reminder.ship_minimum(cfg, key))
        self._limpet_min_stepper.configure(state="normal" if key else "disabled")
        choice = limpet_reminder.saved_voice(cfg, self._limpet_voice_packs, key)
        self.limpet_alert_voice_var.set(self._limpet_voice_labels.get(choice, choice))
        self._limpet_voice_combo.configure(state="readonly" if key else "disabled")

    def _save_limpet_voice(self, choice: str) -> None:
        key = self._current_ship_key()
        if not key:
            return
        voices = dict(_load_cfg().get(limpet_reminder.VOICES_KEY) or {})
        voices[key] = choice
        update_config_value(limpet_reminder.VOICES_KEY, voices)

    def _save_limpet_minimum(self) -> None:
        key = self._current_ship_key()
        if not key:
            return
        try:
            value = int(self.limpet_minimum_var.get())
        except (tk.TclError, ValueError):
            return
        minimums = dict(_load_cfg().get(limpet_reminder.MINIMUMS_KEY) or {})
        minimums[key] = value
        update_config_value(limpet_reminder.MINIMUMS_KEY, minimums)

    def _settings_scroll_page(self, notebook: ttk.Notebook, title: str, bg: str) -> ttk.Frame:
        """Add one scrollable Settings sub-tab and return the frame its content goes in"""
        tab = ttk.Frame(notebook, padding=8)
        notebook.add(tab, text=title)
        canvas = tk.Canvas(tab, bg=bg, highlightthickness=0)
        scrollbar = ttk.Scrollbar(tab, orient="vertical", command=canvas.yview)
        page = ttk.Frame(canvas)
        page.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=page, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1*(event.delta/120)), "units")

        from app_utils import bind_mousewheel_recursive
        canvas.bind("<MouseWheel>", _on_mousewheel)
        page.bind("<MouseWheel>", _on_mousewheel)
        tab.after(100, lambda: bind_mousewheel_recursive(page, _on_mousewheel))
        page.columnconfigure(0, weight=1)
        return page

    def _build_general_settings_tabs(self, notebook: ttk.Notebook) -> None:
        # Theme-aware background color
        from config import load_theme
        _gs_theme = load_theme()
        _gs_bg = "#000000" if _gs_theme == "elite_orange" else "#1e1e1e"
        
        # ========== INTERFACE SUB-TAB ==========
        scrollable_frame = self._settings_scroll_page(notebook, t('settings.tab_interface'), _gs_bg)
        r = 0

        # ========== GENERAL INTERFACE SECTION ==========
        ttk.Label(scrollable_frame, text=t('settings.general_interface'), font=self._scaled_font(10, "bold")).grid(row=r, column=0, sticky="w", pady=(5, 8))
        r += 1
        
        # Add a subtle separator line
        separator1 = tk.Frame(scrollable_frame, height=1, bg="#444444")
        separator1.grid(row=r, column=0, sticky="ew", pady=(0, 8))
        r += 1
        
        # Tooltips option
        ThemedCheckbutton(scrollable_frame, text=t('settings.enable_tooltips'), variable=self.tooltips_enabled, 
                      bg=_gs_bg, fg="#ffffff", selectcolor=_gs_bg, activebackground=_gs_bg, 
                      activeforeground="#ffffff", highlightthickness=0, bd=0, font=self._scaled_font(9), 
                      padx=4, pady=2, anchor="w", relief="flat", highlightbackground=_gs_bg, 
                      highlightcolor=_gs_bg, takefocus=False).grid(row=r, column=0, sticky="w")
        r += 1
        tk.Label(scrollable_frame, text=t('settings.tooltips_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1
        
        # Stay on top option
        ThemedCheckbutton(scrollable_frame, text=t('settings.stay_on_top'), variable=self.stay_on_top, 
                      bg=_gs_bg, fg="#ffffff", selectcolor=_gs_bg, activebackground=_gs_bg, 
                      activeforeground="#ffffff", highlightthickness=0, bd=0, font=self._scaled_font(9), 
                      padx=4, pady=2, anchor="w", relief="flat", highlightbackground=_gs_bg, 
                      highlightcolor=_gs_bg, takefocus=False).grid(row=r, column=0, sticky="w")
        r += 1
        tk.Label(scrollable_frame, text=t('settings.stay_on_top_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1
        
        # Theme toggle option
        theme_frame = tk.Frame(scrollable_frame, bg=_gs_bg)
        theme_frame.grid(row=r, column=0, sticky="w")
        
        tk.Label(theme_frame, text=t('settings.theme') + ":", bg=_gs_bg, fg="#ffffff", font=self._scaled_font(9)).pack(side="left", padx=(4, 10))
        
        current_theme_text = t("settings." + self._THEME_STR_KEYS[self.current_theme])
        self.theme_label = tk.Label(theme_frame, text=current_theme_text, bg=_gs_bg, fg="#ffcc00", font=self._scaled_font(9, "bold"))
        self.theme_label.pack(side="left", padx=(0, 15))
        
        _settings_theme_btn_text = t('settings.' + self._THEME_STR_KEYS.get(_gs_theme, "dark_theme")) + " ▾"
        # Style to match current theme
        if _gs_theme == "elite_orange":
            _sbtn_bg, _sbtn_fg = "#1a1a1a", "#ff8c00"
            _sbtn_active_bg, _sbtn_active_fg = "#ff8c00", "#000000"
        elif _gs_theme in ("modern", "modern_slate", "modern_orange"):
            _sbtn_bg, _sbtn_fg = modern_color("#262C34"), modern_color("#E6EAF0")
            _sbtn_active_bg, _sbtn_active_fg = modern_color("#FF9A32"), modern_color("#14171B")
        else:
            _sbtn_bg, _sbtn_fg = "#333333", "#ffffff"
            _sbtn_active_bg, _sbtn_active_fg = "#444444", "#ffffff"
        theme_toggle_settings = tk.Button(
            theme_frame,
            text=_settings_theme_btn_text,
            command=lambda: self._show_theme_menu(theme_toggle_settings),
            bg=_sbtn_bg,
            fg=_sbtn_fg,
            activebackground=_sbtn_active_bg,
            activeforeground=_sbtn_active_fg,
            relief="flat",
            bd=1,
            padx=8,
            pady=2,
            font=self._scaled_font(9),
            cursor="hand2"
        )
        theme_toggle_settings.pack(side="left")
        r += 1
        
        tk.Label(scrollable_frame, text=t("settings.theme_description"), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1

        # UI scale option
        from config import load_ui_scale, save_ui_scale
        scale_frame = tk.Frame(scrollable_frame, bg=_gs_bg)
        scale_frame.grid(row=r, column=0, sticky="w")

        tk.Label(scale_frame, text=t('settings.ui_scale') + ":", bg=_gs_bg, fg="#ffffff", font=self._scaled_font(9)).pack(side="left", padx=(4, 10))

        _ui_scale_options = {"100%": 1.0, "110%": 1.1, "120%": 1.2, "130%": 1.3, "150%": 1.5}
        _ui_scale_reverse = {v: k for k, v in _ui_scale_options.items()}
        _current_ui_scale = load_ui_scale()
        _current_ui_scale_display = _ui_scale_reverse.get(_current_ui_scale, "100%")

        self.ui_scale_var = tk.StringVar(value=_current_ui_scale_display)
        ui_scale_combo = ttk.Combobox(scale_frame, textvariable=self.ui_scale_var, width=10,
                                       values=list(_ui_scale_options.keys()), state="readonly")
        ui_scale_combo.pack(side="left", padx=(0, 15))

        def _on_ui_scale_change(event=None):
            selected = self.ui_scale_var.get()
            if _ui_scale_options.get(selected, 1.0) == load_ui_scale():
                return
            save_ui_scale(_ui_scale_options.get(selected, 1.0))

            from app_utils import centered_askyesno
            if centered_askyesno(scrollable_frame.winfo_toplevel(),
                t('settings.restart_required'),
                t('settings.restart_required_msg') + "\n\n" + t('settings.restart_now_prompt')):
                # Geometry was saved under the OLD scale; restart resizes to match the new one.
                self._restart_app(geometry_ui_scale=_current_ui_scale)

        ui_scale_combo.bind('<<ComboboxSelected>>', _on_ui_scale_change)
        r += 1

        tk.Label(scrollable_frame, text=t('settings.ui_scale_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1

        # Language selector option
        lang_frame = tk.Frame(scrollable_frame, bg=_gs_bg)
        lang_frame.grid(row=r, column=0, sticky="w")
        
        tk.Label(lang_frame, text=t('settings.language') + ":", bg=_gs_bg, fg="#ffffff", font=self._scaled_font(9)).pack(side="left", padx=(4, 10))
        
        # Import config functions once at the start
        from config import _load_cfg as load_config_func, _save_cfg as save_config_func
        
        # Get current language and available languages
        try:
            from localization import get_language, get_available_languages
            current_lang = get_language()
            available_langs = get_available_languages()
        except ImportError:
            current_lang = 'en'
            available_langs = ['en']
        
        # Language display names (no auto-detect - user chooses explicitly)
        lang_names = {
            'en': 'English',
            'de': 'Deutsch (German)',
            'fr': 'Français (French)',
            'es': 'Español (Spanish)',
            'ru': 'Русский (Russian)',
            'pt': 'Português (Portuguese)'
        }
        
        # Show current language as highlighted label (like Theme display)
        current_lang_display = lang_names.get(current_lang, 'English')
        # Try to load saved preference to show correct display
        saved_lang = current_lang
        try:
            cfg = load_config_func()
            saved_lang = cfg.get('language', 'en')  # Default to English
            # Convert 'auto' to 'en' for backwards compatibility
            if saved_lang == 'auto':
                saved_lang = 'en'
            if saved_lang in lang_names:
                current_lang_display = lang_names.get(saved_lang, 'English')
        except:
            current_lang_display = 'English'
        
        self.lang_display_label = tk.Label(lang_frame, text=current_lang_display, bg=_gs_bg, fg="#ffcc00", font=self._scaled_font(9, "bold"))
        self.lang_display_label.pack(side="left", padx=(0, 15))
        
        # Create language variable and combobox
        self.language_var = tk.StringVar(value=current_lang_display)
        lang_combo = ttk.Combobox(lang_frame, textvariable=self.language_var, width=20, state="readonly")
        
        # Build values list - available languages only (no auto-detect)
        lang_values = []
        for code in available_langs:
            if code in lang_names:
                lang_values.append(lang_names[code])
        lang_combo['values'] = tuple(lang_values)
        lang_combo.pack(side="left", padx=(0, 15))
        
        # Reverse mapping for saving
        self._lang_name_to_code = {v: k for k, v in lang_names.items()}
        
        def _on_language_change(event=None):
            selected_name = self.language_var.get()
            selected_code = self._lang_name_to_code.get(selected_name, 'en')
            if selected_code == load_config_func().get('language', 'en'):
                return

            # Update display label
            self.lang_display_label.config(text=selected_name)
            
            # Save to config
            try:
                cfg = load_config_func()
                cfg['language'] = selected_code
                save_config_func(cfg)
            except Exception as e:
                log.error(f"Error saving language setting: {e}")
            
            # Show restart prompt with option to restart now
            from app_utils import centered_askyesno
            if centered_askyesno(scrollable_frame.winfo_toplevel(),
                t('settings.restart_required'),
                t('settings.restart_required_msg') + "\n\n" + t('settings.restart_now_prompt')):
                # User chose to restart now
                self._restart_app()
        
        lang_combo.bind('<<ComboboxSelected>>', _on_language_change)
        r += 1
        
        tk.Label(scrollable_frame, text=t('settings.choose_language_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1

        # ========== UPDATES SECTION ==========
        ttk.Label(scrollable_frame, text=t('settings.updates_title'), font=self._scaled_font(10, "bold")).grid(row=r, column=0, sticky="w", pady=(5, 8))
        r += 1
        
        # Add a subtle separator line
        separator5 = tk.Frame(scrollable_frame, height=1, bg="#444444")
        separator5.grid(row=r, column=0, sticky="ew", pady=(0, 8))
        r += 1
        
        # Check for updates button
        update_btn = tk.Button(scrollable_frame, text=t('settings.check_for_updates'), command=self._manual_update_check,
                              bg="#2a4a2a", fg="#e0e0e0", 
                              activebackground="#3a5a3a", activeforeground="#ffffff",
                              relief="ridge", bd=1, padx=12, pady=4,
                              font=self._scaled_font(9, "normal"), cursor="hand2")
        update_btn.grid(row=r, column=0, sticky="w", pady=(4, 0))
        r += 1
        tk.Label(scrollable_frame, text=t('settings.updates_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1

        # ========== OVERLAY SUB-TAB ==========
        scrollable_frame = self._settings_scroll_page(notebook, t('settings.tab_overlay'), _gs_bg)
        r = 0

        # ========== TEXT OVERLAY DISPLAY SECTION ==========
        ttk.Label(scrollable_frame, text=t('settings.text_overlay'), font=self._scaled_font(10, "bold")).grid(row=r, column=0, sticky="w", pady=(5, 8))
        r += 1
        
        # Add a subtle separator line
        separator2 = tk.Frame(scrollable_frame, height=1, bg="#444444")
        separator2.grid(row=r, column=0, sticky="ew", pady=(0, 8))
        r += 1
        
        _sub_fg = "#ff8c00" if _gs_theme == "elite_orange" else "#cccccc"
        _slider_trough = "#1a1a1a" if _gs_theme == "elite_orange" else "#444444"
        _slider_active = "#ff6600" if _gs_theme == "elite_orange" else "#444444"
        _slider_fg = "#ff8c00" if _gs_theme == "elite_orange" else "#ffffff"
        _cb_kw = dict(bg=_gs_bg, fg="#ffffff", selectcolor="#1e1e1e", activebackground="#1e1e1e",
                      activeforeground="#ffffff", highlightthickness=0, bd=0, font=self._scaled_font(9),
                      padx=4, pady=2, anchor="w", relief="flat", highlightbackground="#1e1e1e",
                      highlightcolor="#1e1e1e", takefocus=False)
        _label_w = 30  # label width in characters - keeps every label/control pair in the groups below aligned

        def _sub_heading(row, text):
            tk.Label(scrollable_frame, text=text, bg=_gs_bg, fg=_sub_fg,
                     font=self._scaled_font(9, "bold")).grid(row=row, column=0, sticky="w", pady=(10, 2))

        def _labelled_row(row, label_text, indent=0):
            frame = tk.Frame(scrollable_frame, bg=_gs_bg)
            frame.grid(row=row, column=0, sticky="w", padx=(indent, 0), pady=(4, 0))
            tk.Label(frame, text=label_text, width=_label_w, anchor="w", bg=_gs_bg, fg="#ffffff",
                     font=self._scaled_font(9)).pack(side="left")
            return frame

        def _slider_row(row, label_text, variable, from_, to, unit, indent=0):
            frame = _labelled_row(row, label_text, indent)
            scale = ThemedSlider(frame, from_, to, variable, length=self._scaled_px(140), bg=_gs_bg, fg=_slider_fg,
                                 font=self._scaled_font(9), scale=self._scaled_px(100) / 100,
                                 **slider_colors(_gs_theme))
            scale.pack(side="left")
            tk.Label(frame, text=unit, bg=_gs_bg, fg="#ffffff", font=self._scaled_font(9)).pack(side="left")
            return scale

        def _desc(row, text):
            tk.Label(scrollable_frame, text=text, wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                     font=self._scaled_font(8, "italic")).grid(row=row, column=0, sticky="w", pady=(0, 6))

        # ----- VR window: independent of the text overlay switch -----
        if sys.platform == "win32":
            _sub_heading(r, t('settings.overlay_group_vr'))
            r += 1
            ThemedCheckbutton(scrollable_frame, text=t('settings.vr_window_enable'), variable=self.vr_window_enabled,
                              **_cb_kw).grid(row=r, column=0, sticky="w")
            r += 1
            SegmentedSelector(
                _labelled_row(r, t('settings.text_size')),
                [("Small", t('settings.text_size_small')), ("Normal", t('settings.text_size_normal')),
                 ("Large", t('settings.text_size_large'))],
                self.vr_window_text_size, bg=_gs_bg, accent=slider_colors(_gs_theme)["accent"],
                font=self._scaled_font(8), scale=self._scaled_px(100) / 100).pack(side="left")
            r += 1
            _desc(r, t('settings.vr_window_desc'))
            r += 1

        # ----- General: applies to every overlay -----
        _sub_heading(r, t('settings.overlay_group_general'))
        r += 1
        # Text overlay enable/disable + Hide in Supercruise + mining session + game focus on one row
        text_overlay_row = tk.Frame(scrollable_frame, bg=_gs_bg)
        text_overlay_row.grid(row=r, column=0, sticky="w")
        ThemedCheckbutton(text_overlay_row, text=t('settings.enable_text_overlay'), variable=self.text_overlay_enabled,
                      bg=_gs_bg, fg="#ffffff", selectcolor="#1e1e1e", activebackground="#1e1e1e",
                      activeforeground="#ffffff", highlightthickness=0, bd=0, font=self._scaled_font(9),
                      padx=4, pady=2, anchor="w", relief="flat", highlightbackground="#1e1e1e",
                      highlightcolor="#1e1e1e", takefocus=False).pack(side="left")
        self._sc_checkbox = ThemedCheckbutton(text_overlay_row, text=t('settings.hide_overlays_in_supercruise'), variable=self.hide_overlays_in_supercruise,
                      bg=_gs_bg, fg="#ffffff", selectcolor="#1e1e1e", activebackground="#1e1e1e",
                      activeforeground="#ffffff", highlightthickness=0, bd=0, font=self._scaled_font(9),
                      padx=4, pady=2, anchor="w", relief="flat", highlightbackground="#1e1e1e",
                      highlightcolor="#1e1e1e", takefocus=False)
        self._sc_checkbox.pack(side="left", padx=(8, 0))

        def _on_mining_session_toggle(*a):
            if self.overlay_only_mining_session.get():
                self.hide_overlays_in_supercruise.set(False)
                self._sc_checkbox.config(state="disabled", fg="#666666")
            else:
                if bool(self.text_overlay_enabled.get()):
                    self._sc_checkbox.config(state="normal", fg="#ffffff")
            self._save_cargo_preferences()

        self._mining_session_cb = ThemedCheckbutton(text_overlay_row, text=t('settings.overlay_only_mining_session'), variable=self.overlay_only_mining_session,
                      command=_on_mining_session_toggle,
                      bg=_gs_bg, fg="#ffffff", selectcolor="#1e1e1e", activebackground="#1e1e1e",
                      activeforeground="#ffffff", highlightthickness=0, bd=0, font=self._scaled_font(9),
                      padx=4, pady=2, anchor="w", relief="flat", highlightbackground="#1e1e1e",
                      highlightcolor="#1e1e1e", takefocus=False)
        self._mining_session_cb.pack(side="left", padx=(8, 0))
        _focused_cb = ThemedCheckbutton(text_overlay_row, text=t('settings.overlay_only_game_focused'), variable=self.overlay_only_game_focused,
                      command=self._save_cargo_preferences, **_cb_kw)
        _focused_cb.pack(side="left", padx=(8, 0))
        # Apply initial state — grey out supercruise checkbox if mining session is already enabled
        if self.overlay_only_mining_session.get():
            self._sc_checkbox.config(state="disabled", fg="#666666")
        r += 1
        _desc(r, t('settings.text_overlay_desc'))
        r += 1

        # ----- Appearance: brightness, color, size -----
        _sub_heading(r, t('settings.overlay_group_appearance'))
        r += 1
        self.transparency_scale = _slider_row(r, t('settings.text_brightness'), self.text_overlay_transparency, 10, 100, "%")
        r += 1

        # Text color selection with actual colors shown
        color_frame = _labelled_row(r, t('settings.text_color'))

        # Localized color names mapping
        color_display_names = {
            "White": t('settings.color_white'),
            "Yellow": t('settings.color_yellow'),
            "Orange": t('settings.color_orange'),
            "Light Blue": t('settings.color_light_blue'),
            "Light Green": t('settings.color_light_green'),
            "Light Gray": t('settings.color_light_gray'),
            "Cyan": t('settings.color_cyan'),
            "Magenta": t('settings.color_magenta')
        }
        self._color_display_to_internal = {v: k for k, v in color_display_names.items()}

        self.color_menu = ColorSwatchPicker(
            color_frame, self.color_options, self.text_overlay_color, names=color_display_names,
            bg=_gs_bg, ring=slider_colors(_gs_theme)["accent"], font=self._scaled_font(9),
            scale=self._scaled_px(100) / 100)
        self.color_menu.pack(side="left")
        r += 1

        # Text size selection with localized options
        size_frame = _labelled_row(r, t('settings.text_size'))

        self.size_combo = SegmentedSelector(
            size_frame,
            [("Small", t('settings.text_size_small')), ("Normal", t('settings.text_size_normal')),
             ("Large", t('settings.text_size_large'))],
            self.text_overlay_size, bg=_gs_bg, accent=slider_colors(_gs_theme)["accent"],
            font=self._scaled_font(8), scale=self._scaled_px(100) / 100)
        self.size_combo.pack(side="left")
        r += 1
        _desc(r, t('settings.overlay_appearance_desc'))
        r += 1

        # ----- Prospector & Cargo overlay -----
        _sub_heading(r, t('settings.overlay_group_prospector_cargo'))
        r += 1
        # Overlay mode selection (Standard / Enhanced Prospector / Cargo Status) - all on one line
        mode_frame = tk.Frame(scrollable_frame, bg=_gs_bg)
        mode_frame.grid(row=r, column=0, sticky="w", pady=(4, 0))
        tk.Label(mode_frame, text=t('settings.overlay_mode'), bg=_gs_bg, fg="#ffffff", font=self._scaled_font(9)).pack(side="left")

        self._overlay_standard_var = tk.IntVar(value=1 if self.overlay_mode.get() == "standard" else 0)
        self._overlay_enhanced_var = tk.IntVar(value=1 if self.overlay_mode.get() == "enhanced" else 0)

        def _on_standard_cb(*a):
            if self._overlay_standard_var.get():
                self._overlay_enhanced_var.set(0)
                self.overlay_mode.set("standard")
            else:
                if not self._overlay_enhanced_var.get():
                    self._overlay_standard_var.set(1)

        def _on_enhanced_cb(*a):
            if self._overlay_enhanced_var.get():
                self._overlay_standard_var.set(0)
                self.overlay_mode.set("enhanced")
            else:
                if not self._overlay_standard_var.get():
                    self._overlay_enhanced_var.set(1)

        _std_cb = ThemedCheckbutton(mode_frame, text=t('settings.overlay_standard'), variable=self._overlay_standard_var,
                      command=_on_standard_cb, **_cb_kw)
        _std_cb.pack(side="left", padx=(8, 0))
        _enh_cb = ThemedCheckbutton(mode_frame, text=t('settings.overlay_enhanced'), variable=self._overlay_enhanced_var,
                      command=_on_enhanced_cb, **_cb_kw)
        _enh_cb.pack(side="left", padx=(8, 0))
        _cargo_cb = ThemedCheckbutton(mode_frame, text=t('settings.cargo_overlay'), variable=self.cargo_show_in_overlay,
                      **_cb_kw)
        _cargo_cb.pack(side="left", padx=(8, 0))
        self._overlay_mode_cbs = [_std_cb, _enh_cb, _cargo_cb, _focused_cb]
        r += 1
        cargo_lines_frame = tk.Frame(scrollable_frame, bg=_gs_bg)
        cargo_lines_frame.grid(row=r, column=0, sticky="w")
        _lines_label = tk.Label(cargo_lines_frame, text=t('settings.cargo_overlay_shows'), bg=_gs_bg, fg="#ffffff", font=self._scaled_font(9))
        _lines_label.pack(side="left")
        _value_cb = ThemedCheckbutton(cargo_lines_frame, text=t('mining_session.cargo_value'), variable=self.cargo_overlay_show_value,
                      command=self._save_cargo_preferences, **_cb_kw)
        _value_cb.pack(side="left", padx=(8, 0))
        _eta_cb = ThemedCheckbutton(cargo_lines_frame, text=t('mining_session.cargo_full_in'), variable=self.cargo_overlay_show_eta,
                      command=self._save_cargo_preferences, **_cb_kw)
        _eta_cb.pack(side="left", padx=(8, 0))
        self._cargo_line_widgets = [_lines_label, _value_cb, _eta_cb]
        r += 1
        _desc(r, t('settings.overlay_mode_desc'))
        r += 1
        # Display duration slider
        self.duration_scale = _slider_row(r, t('settings.display_duration'), self.text_overlay_duration, 5, 30, t('settings.seconds'))
        r += 1
        _desc(r, t('settings.duration_desc'))
        r += 1

        # ----- Auto Prices overlay (Ring Finder) -----
        _sub_heading(r, t('settings.overlay_group_auto_prices'))
        r += 1
        self._auto_prices_overlay_cb = ThemedCheckbutton(scrollable_frame, text=t('settings.overlay_show_auto_prices'),
                                                      variable=self.auto_prices_overlay, **_cb_kw)
        self._auto_prices_overlay_cb.grid(row=r, column=0, sticky="w")
        r += 1
        # Same saved setting as "In-system prices only" in Rank Minerals / Find Best Mining System
        from config import load_pp_mode, save_pp_mode
        self.auto_prices_in_system = tk.BooleanVar(value=load_pp_mode())
        _in_system_cb = ThemedCheckbutton(scrollable_frame, text=t('settings.overlay_auto_prices_in_system'), variable=self.auto_prices_in_system,
                      command=lambda: save_pp_mode(self.auto_prices_in_system.get()), **_cb_kw)
        _in_system_cb.grid(row=r, column=0, sticky="w")
        self._auto_prices_in_system_cb = _in_system_cb
        # The setting is also changed from the Ring Finder menu and the Rank Minerals / Find Best
        # dialogs - re-read it whenever this tab is shown so the checkbox never shows a stale value
        _in_system_cb.bind("<Map>", lambda e: self.auto_prices_in_system.set(load_pp_mode()))
        r += 1
        self.auto_prices_duration_scale = _slider_row(r, t('settings.overlay_auto_prices_duration'),
                                                      self.auto_prices_overlay_duration, 10, 60, t('settings.seconds'), indent=24)
        # Always enabled: it also sets when Auto Prices returns the Hotspots Finder to Hotspots
        _dur_frame = self.auto_prices_duration_scale.master
        for _w in (_dur_frame, *_dur_frame.winfo_children()):
            ToolTip(_w, t('settings.overlay_auto_prices_duration_tooltip'), wraplength=360)
        r += 1

        # Apply initial greyed-out state for overlay sub-controls if master toggle is off
        self._apply_overlay_enabled_state()

        # ========== MINING SUB-TAB ==========
        scrollable_frame = self._settings_scroll_page(notebook, t('settings.tab_mining'), _gs_bg)
        r = 0

        # ========== AUTOMATION SECTION ==========
        ttk.Label(scrollable_frame, text=t('settings.automation_title'), font=self._scaled_font(10, "bold")).grid(row=r, column=0, sticky="w", pady=(5, 8))
        r += 1
        
        # Add separator line
        separator_automation = tk.Frame(scrollable_frame, height=1, bg="#444444")
        separator_automation.grid(row=r, column=0, sticky="ew", pady=(0, 8))
        r += 1
        
        # Auto-search hotspots after FSD jump checkbox
        def _on_auto_search_toggle():
            enabled = self.auto_search_enabled.get()
            # Sync with ring_finder
            if hasattr(self, 'ring_finder') and self.ring_finder and hasattr(self.ring_finder, 'auto_search_var'):
                self.ring_finder.auto_search_var.set(enabled)
                self.ring_finder._on_auto_search_toggle()
                self._refresh_auto_prices_settings()
            self._set_status(f"Auto-search hotspots {'enabled' if enabled else 'disabled'}")
        
        ThemedCheckbutton(scrollable_frame, text=t('settings.auto_search_hotspots'), variable=self.auto_search_enabled, 
                      command=_on_auto_search_toggle,
                      bg=_gs_bg, fg="#ffffff", selectcolor="#1e1e1e", activebackground="#1e1e1e", 
                      activeforeground="#ffffff", highlightthickness=0, bd=0, font=self._scaled_font(9), 
                      padx=4, pady=2, anchor="w", relief="flat", highlightbackground="#1e1e1e", 
                      highlightcolor="#1e1e1e", takefocus=False).grid(row=r, column=0, sticky="w")
        r += 1
        tk.Label(scrollable_frame, text=t('settings.auto_search_hotspots_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1
        
        # Auto-switch tabs checkbox
        ThemedCheckbutton(scrollable_frame, text=t('settings.auto_switch_tabs'), variable=self.auto_switch_tabs, 
                      bg=_gs_bg, fg="#ffffff", selectcolor="#1e1e1e", activebackground="#1e1e1e", 
                      activeforeground="#ffffff", highlightthickness=0, bd=0, font=self._scaled_font(9), 
                      padx=4, pady=2, anchor="w", relief="flat", highlightbackground="#1e1e1e", 
                      highlightcolor="#1e1e1e", takefocus=False).grid(row=r, column=0, sticky="w")
        r += 1
        tk.Label(scrollable_frame, text=t('settings.auto_switch_tabs_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1

        # Auto Prices and Return to Hotspots: same saved settings as the Hotspots Auto Options menu
        self.settings_auto_prices = tk.BooleanVar(value=False)
        self.settings_prices_return = tk.BooleanVar(value=bool(_load_cfg().get("auto_prices_return_to_hotspots", True)))

        def _on_auto_prices_toggle():
            ring_finder = getattr(self, 'ring_finder', None)
            if ring_finder:
                ring_finder.prefetch_prices_var.set(self.settings_auto_prices.get())
                ring_finder._save_prefetch_prices_state()

        def _on_prices_return_toggle():
            ring_finder = getattr(self, 'ring_finder', None)
            if ring_finder:
                ring_finder.prices_return_var.set(self.settings_prices_return.get())
                ring_finder._save_prices_return_state()

        self._settings_auto_prices_cb = ThemedCheckbutton(scrollable_frame, text=t('ring_finder.prefetch_prices'),
                      variable=self.settings_auto_prices, command=_on_auto_prices_toggle, **_cb_kw)
        self._settings_auto_prices_cb.grid(row=r, column=0, sticky="w")
        # The Ring Finder is the owner and may change these from its menu - re-read when shown
        self._settings_auto_prices_cb.bind("<Map>", lambda e: self._refresh_auto_prices_settings())
        r += 1
        tk.Label(scrollable_frame, text=t('settings.auto_prices_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1
        ThemedCheckbutton(scrollable_frame, text=t('ring_finder.prices_return_to_hotspots'),
                      variable=self.settings_prices_return, command=_on_prices_return_toggle, **_cb_kw).grid(row=r, column=0, sticky="w")
        r += 1
        tk.Label(scrollable_frame, text=t('settings.prices_return_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1

        self.limpet_reminder_enabled = tk.BooleanVar(value=bool(_load_cfg().get(limpet_reminder.ENABLED_KEY, True)))
        ThemedCheckbutton(scrollable_frame, text=t('settings.limpet_reminder'), variable=self.limpet_reminder_enabled,
                          command=lambda: update_config_value(limpet_reminder.ENABLED_KEY, bool(self.limpet_reminder_enabled.get())),
                          **_cb_kw).grid(row=r, column=0, sticky="w")
        r += 1
        limpet_row = tk.Frame(scrollable_frame, bg=_gs_bg)
        limpet_row.grid(row=r, column=0, sticky="w", pady=(2, 2))
        self._limpet_min_label = tk.Label(limpet_row, bg=_gs_bg, fg="#ffffff", font=self._scaled_font(9))
        self._limpet_min_label.pack(side="left", padx=(4, 8))
        self.limpet_minimum_var = tk.IntVar(value=0)
        self._limpet_min_stepper = self._make_stepper(limpet_row, 0, 999, self.limpet_minimum_var, _gs_bg, "#ffffff",
                                                      command=self._save_limpet_minimum)
        self._limpet_min_stepper.pack(side="left")
        r += 1
        voice_row = tk.Frame(scrollable_frame, bg=_gs_bg)
        voice_row.grid(row=r, column=0, sticky="w", pady=(2, 2))
        tk.Label(voice_row, text=t('settings.limpet_alert_voice'), bg=_gs_bg, fg="#ffffff",
                 font=self._scaled_font(9)).pack(side="left", padx=(4, 8))
        _voice_labels = {"off": t('voiceattack.sound_event_off'), "tts": t('voiceattack.sound_event_tts')}
        _packs = limpet_reminder.voice_packs(self)
        self._limpet_voice_labels = _voice_labels
        self._limpet_voice_packs = _packs
        _voice_values = [_voice_labels["off"], _voice_labels["tts"]] + _packs
        _to_choice = {v: k for k, v in _voice_labels.items()}
        self.limpet_alert_voice_var = tk.StringVar()

        def _selected_voice():
            shown = self.limpet_alert_voice_var.get()
            return _to_choice.get(shown, shown)

        def _on_voice_selected(event):
            event.widget.selection_clear()
            self._save_limpet_voice(_selected_voice())

        voice_combo = ttk.Combobox(voice_row, textvariable=self.limpet_alert_voice_var, values=_voice_values,
                                   state="readonly", width=22)
        voice_combo.pack(side="left")
        voice_combo.bind("<<ComboboxSelected>>", _on_voice_selected)
        self._limpet_voice_combo = voice_combo
        ttk.Button(voice_row, text=t('voiceattack.sound_event_test'), style="Small.TButton", width=5,
                   command=lambda: limpet_reminder.play(self, _selected_voice())).pack(side="left", padx=(8, 0))
        r += 1
        tk.Label(scrollable_frame, text=t('settings.limpet_reminder_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1
        self._refresh_limpet_minimum()

        # ========== ASTEROID REFILL TIMER SECTION ==========
        ttk.Label(scrollable_frame, text=t('settings.refill_title'), font=self._scaled_font(10, "bold")).grid(row=r, column=0, sticky="w", pady=(5, 8))
        r += 1
        tk.Frame(scrollable_frame, height=1, bg="#444444").grid(row=r, column=0, sticky="ew", pady=(0, 8))
        r += 1
        rock_hours, core_days = refill_settings(_load_cfg())
        self.refill_rock_hours_var = tk.DoubleVar(value=rock_hours)
        self.refill_core_days_var = tk.IntVar(value=int(core_days))

        loaded_days = {'days': int(core_days)}

        def _on_refill_change(key, var):
            try:
                value = var.get()
            except tk.TclError:
                return
            update_config_value(key, value)
            panel = getattr(self, 'prospector_panel', None)
            if panel is None or not hasattr(panel, '_refresh_refill_label'):
                return
            # Longer core times need older journals read in
            if key == 'refill_core_days' and value > loaded_days['days']:
                loaded_days['days'] = value
                panel._start_refill_history(value)
            panel._refresh_refill_label()

        for label_key, var, lo, hi, step, key in (
                ('settings.refill_rocks_label', self.refill_rock_hours_var, *ROCK_HOURS_RANGE, 0.5, 'refill_rock_hours'),
                ('settings.refill_cores_label', self.refill_core_days_var, *CORE_DAYS_RANGE, 1, 'refill_core_days')):
            row_frame = tk.Frame(scrollable_frame, bg=_gs_bg)
            row_frame.grid(row=r, column=0, sticky="w", pady=(2, 2))
            tk.Label(row_frame, text=t(label_key), bg=_gs_bg, fg="#ffffff", font=self._scaled_font(9)).pack(side="left", padx=(4, 8))
            self._make_stepper(row_frame, lo, hi, var, _gs_bg, "#ffffff", increment=step,
                               command=lambda k=key, v=var: _on_refill_change(k, v)).pack(side="left")
            r += 1

        def _reset_refill_defaults():
            self.refill_rock_hours_var.set(DEFAULT_ROCK_HOURS)
            self.refill_core_days_var.set(DEFAULT_CORE_DAYS)
            _on_refill_change('refill_rock_hours', self.refill_rock_hours_var)
            _on_refill_change('refill_core_days', self.refill_core_days_var)

        refill_reset_btn = tk.Button(scrollable_frame, text=t('settings.refill_reset'), command=_reset_refill_defaults,
                                     bg="#2a3a4a", fg="#e0e0e0", activebackground="#3a4a5a", activeforeground="#ffffff",
                                     relief="ridge", bd=1, padx=12, pady=4,
                                     font=self._scaled_font(9, "normal"), cursor="hand2")
        compact_classic_button(refill_reset_btn)
        refill_reset_btn.grid(row=r, column=0, sticky="w", padx=(4, 0), pady=(6, 0))
        r += 1
        tk.Label(scrollable_frame, text=t('settings.refill_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(4, 12))
        r += 1

        # ========== DATA & FILES SUB-TAB ==========
        scrollable_frame = self._settings_scroll_page(notebook, t('settings.tab_data_files'), _gs_bg)
        r = 0

        # ========== JOURNAL FILES SECTION ==========
        ttk.Label(scrollable_frame, text=t('settings.journal_files'), font=self._scaled_font(10, "bold")).grid(row=r, column=0, sticky="w", pady=(5, 8))
        r += 1
        
        # Add a subtle separator line
        separator4 = tk.Frame(scrollable_frame, height=1, bg="#444444")
        separator4.grid(row=r, column=0, sticky="ew", pady=(0, 8))
        r += 1
        
        # Journal folder path setting
        journal_frame = tk.Frame(scrollable_frame, bg=_gs_bg)
        journal_frame.grid(row=r, column=0, sticky="w", pady=(4, 0))
        tk.Label(journal_frame, text=t('settings.journal_location'), bg=_gs_bg, fg="#ffffff", font=self._scaled_font(9)).pack(side="left")
        
        # Initialize journal label (will be updated after prospector panel creation)
        self.journal_lbl = tk.Label(journal_frame, text="(not set)", fg="gray", bg=_gs_bg, font=self._scaled_font(9))
        self.journal_lbl.pack(side="left", padx=(6, 0))
        
        journal_btn = tk.Button(journal_frame, text=t('settings.change'), command=self._change_journal_dir,
                               bg="#2a4a2a", fg="#e0e0e0", activebackground="#3a5a3a",
                               activeforeground="#ffffff", relief="ridge", bd=1, 
                               font=self._scaled_font(8, "normal"), cursor="hand2")
        journal_btn.pack(side="left", padx=(8, 0))
        ToolTip(journal_btn, t('tooltips.journal_folder'))
        
        import_btn = tk.Button(journal_frame, text=t('settings.import_history'), command=self._import_journal_history,
                              bg="#2a4a2a", fg="#e0e0e0", activebackground="#3a5a3a",
                              activeforeground="#ffffff", relief="ridge", bd=1,
                              font=self._scaled_font(8, "normal"), cursor="hand2")
        import_btn.pack(side="left", padx=(8, 0))
        ToolTip(import_btn, t('tooltips.import_history'))
        
        r += 1
        tk.Label(scrollable_frame, text=t('settings.journal_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1
        
        # Import prompt preference checkbox
        self.ask_import_on_path_change = tk.IntVar()
        import_prompt_check = ThemedCheckbutton(
            scrollable_frame,
            text=t('settings.ask_import_prompt'),
            variable=self.ask_import_on_path_change,
            command=self._save_import_prompt_preference,
            **_cb_kw
        )
        import_prompt_check.grid(row=r, column=0, sticky="w", pady=(0, 4))
        
        # Load preference
        cfg = _load_cfg()
        self.ask_import_on_path_change.set(1 if cfg.get("ask_import_on_path_change", True) else 0)
        r += 1
        
        # Auto-scan journals on startup checkbox
        ThemedCheckbutton(scrollable_frame, text=t('settings.auto_scan_journals'), variable=self.auto_scan_journals, 
                      bg=_gs_bg, fg="#ffffff", selectcolor="#1e1e1e", activebackground="#1e1e1e", 
                      activeforeground="#ffffff", highlightthickness=0, bd=0, font=self._scaled_font(9), 
                      padx=4, pady=2, anchor="w", relief="flat", highlightbackground="#1e1e1e", 
                      highlightcolor="#1e1e1e", takefocus=False).grid(row=r, column=0, sticky="w")
        r += 1
        tk.Label(scrollable_frame, text=t('settings.auto_scan_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1

        # ========== EDDN SECTION ==========
        ttk.Label(scrollable_frame, text=t('settings.eddn'), font=self._scaled_font(10, "bold")).grid(row=r, column=0, sticky="w", pady=(5, 8))
        r += 1
        
        # Add separator
        separator_eddn = tk.Frame(scrollable_frame, height=1, bg="#444444")
        separator_eddn.grid(row=r, column=0, sticky="ew", pady=(0, 8))
        r += 1
        
        # EDDN send enable/disable
        ThemedCheckbutton(scrollable_frame, text="✓ " + t('settings.send_eddn'), variable=self.eddn_send_enabled, 
                      command=self._on_eddn_send_toggle,
                      bg=_gs_bg, fg="#ffffff", selectcolor="#1e1e1e", activebackground="#1e1e1e", 
                      activeforeground="#ffffff", highlightthickness=0, bd=0, font=self._scaled_font(9), 
                      padx=4, pady=2, anchor="w", relief="flat", highlightbackground="#1e1e1e", 
                      highlightcolor="#1e1e1e", takefocus=False).grid(row=r, column=0, sticky="w")
        r += 1
        tk.Label(scrollable_frame, text=t('settings.send_eddn_desc'), 
                 wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1

        # ========== SCREENSHOTS FOLDER SECTION ==========
        ttk.Label(scrollable_frame, text=t('settings.screenshots_folder_title'), font=self._scaled_font(10, "bold")).grid(row=r, column=0, sticky="w", pady=(5, 8))
        r += 1
        
        # Add separator line
        separator_screenshots = tk.Frame(scrollable_frame, height=1, bg="#444444")
        separator_screenshots.grid(row=r, column=0, sticky="ew", pady=(0, 8))
        r += 1
        
        # Screenshots folder path setting
        screenshots_folder_frame = tk.Frame(scrollable_frame, bg=_gs_bg)
        screenshots_folder_frame.grid(row=r, column=0, sticky="w", pady=(4, 0))
        tk.Label(screenshots_folder_frame, text=t('settings.screenshots_folder_label'), bg=_gs_bg, fg="#ffffff", font=self._scaled_font(9)).pack(side="left")
        
        # Create StringVar for screenshots folder path
        self.screenshots_folder_path = tk.StringVar()
        self.screenshots_folder_path.set(_load_cfg().get('screenshots_folder', os.path.join(os.path.expanduser("~"), "Pictures")))
        
        # Initialize screenshots folder label (will be updated with actual path)
        self.screenshots_folder_lbl = tk.Label(screenshots_folder_frame, text=self.screenshots_folder_path.get(), fg="gray", bg=_gs_bg, font=self._scaled_font(9))
        self.screenshots_folder_lbl.pack(side="left", padx=(6, 0))
        
        screenshots_btn = tk.Button(screenshots_folder_frame, text=t('settings.change'), command=self._change_screenshots_folder,
                                  bg="#2a4a2a", fg="#e0e0e0", activebackground="#3a5a3a",
                                  activeforeground="#ffffff", relief="ridge", bd=1, 
                                  font=self._scaled_font(8, "normal"), cursor="hand2")
        screenshots_btn.pack(side="left", padx=(8, 0))
        ToolTip(screenshots_btn, t('tooltips.screenshots_folder'))
        
        r += 1
        tk.Label(scrollable_frame, text=t('settings.screenshots_folder_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1

        # ========== BACKUP & RESTORE SECTION ==========
        from ui.help_link import create_help_link
        backup_heading = ttk.Frame(scrollable_frame)
        backup_heading.grid(row=r, column=0, sticky="w", pady=(5, 8))
        ttk.Label(backup_heading, text=t('settings.backup_restore_title'), font=self._scaled_font(10, "bold")).pack(side="left")
        create_help_link(backup_heading, "backup--restore", t('common.help_tooltip'), ToolTip).pack(side="left", padx=(6, 0))
        r += 1
        
        # Add a subtle separator line
        separator6 = tk.Frame(scrollable_frame, height=1, bg="#444444")
        separator6.grid(row=r, column=0, sticky="ew", pady=(0, 8))
        r += 1
        
        # Backup and Restore buttons frame
        backup_frame = tk.Frame(scrollable_frame, bg=_gs_bg)
        backup_frame.grid(row=r, column=0, sticky="w", pady=(4, 0))
        
        backup_btn = tk.Button(backup_frame, text="📦 " + t('settings.backup_button'), command=self._show_backup_dialog,
                              bg="#2a3a4a", fg="#e0e0e0", 
                              activebackground="#3a4a5a", activeforeground="#ffffff",
                              relief="ridge", bd=1, padx=12, pady=4,
                              font=self._scaled_font(9, "normal"), cursor="hand2")
        compact_classic_button(backup_btn)
        backup_btn.pack(side="left", padx=(0, 8))
        _backup_tooltip = t('tooltips.backup')
        ToolTip(backup_btn, _backup_tooltip)
        
        restore_btn = tk.Button(backup_frame, text="📂 " + t('settings.restore_button'), command=self._show_restore_dialog,
                               bg="#4a3a2a", fg="#e0e0e0", 
                               activebackground="#5a4a3a", activeforeground="#ffffff",
                               relief="ridge", bd=1, padx=12, pady=4,
                               font=self._scaled_font(9, "normal"), cursor="hand2")
        compact_classic_button(restore_btn)
        restore_btn.pack(side="left")
        ToolTip(restore_btn, t('tooltips.restore'))
        
        r += 1
        tk.Label(scrollable_frame, text=t('settings.backup_restore_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                 font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
        r += 1

        if sys.platform == "win32":
            # ========== VOICEATTACK PROFILE SECTION ==========
            ttk.Label(scrollable_frame, text=t('settings.va_profile_section'), font=self._scaled_font(10, "bold")).grid(row=r, column=0, sticky="w", pady=(5, 8))
            r += 1

            separator_va = tk.Frame(scrollable_frame, height=1, bg="#444444")
            separator_va.grid(row=r, column=0, sticky="ew", pady=(0, 8))
            r += 1

            va_keybind_btn = tk.Button(scrollable_frame, text=t('settings.va_keybind_preserve_button'),
                                      command=self._manual_va_keybind_preserve,
                                      bg="#2a3a4a", fg="#e0e0e0",
                                      activebackground="#3a4a5a", activeforeground="#ffffff",
                                      relief="ridge", bd=1, padx=12, pady=4,
                                      font=self._scaled_font(9, "normal"), cursor="hand2")
            compact_classic_button(va_keybind_btn)
            va_keybind_btn.grid(row=r, column=0, sticky="w", pady=(4, 0))
            ToolTip(va_keybind_btn, t('tooltips.va_keybind_preserve'))
            r += 1
            tk.Label(scrollable_frame, text=t('settings.va_keybind_preserve_desc'), wraplength=760, justify="left", fg="gray", bg=_gs_bg,
                     font=self._scaled_font(8, "italic")).grid(row=r, column=0, sticky="w", pady=(0, 12))
            r += 1
