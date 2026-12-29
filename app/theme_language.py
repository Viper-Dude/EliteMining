"""Themes, Modern restyling, footer status, language menu and app restart (moved from main.py)."""

import logging
import os
import tkinter as tk
from tkinter import ttk

from config import _load_cfg, _save_cfg, flush_config
from core.constants import MENU_COLORS
from localization import t
from ui.dialogs import centered_info_dialog
from ui.theme import MODERN_BACKGROUND_REMAP, modern_color, next_theme
from ui.tooltip import ToolTip

log = logging.getLogger("EliteMining")


class ThemeLanguageMixin:
    _MODERN_REMAP = {old: modern_color(new) for old, new in MODERN_BACKGROUND_REMAP.items()}
    _MODERN_CONTENT_CLASSES = ("Text", "Listbox", "Entry", "Spinbox")
    _MODERN_RECOLOR_CLASSES = ("Frame", "Label", "Labelframe", "Checkbutton", "Radiobutton", "Canvas",
                               "Text", "Listbox", "Entry", "Spinbox", "Toplevel", "Scale", "Message", "Menubutton")
    _MODERN_COLOR_OPTIONS = ("bg", "activebackground", "selectcolor", "troughcolor", "highlightbackground",
                             "buttonbackground", "disabledbackground", "readonlybackground")

    _MODERN_TREE_TAG_REMAP = {"#1e1e1e": modern_color("#1D2228"), "#252525": modern_color("#232A31"), "#282828": modern_color("#232A31"),
                              "#2a2a2a": modern_color("#232A31"), "#2d2d2d": modern_color("#232A31")}

    def _modern_restyle_trees(self, trees) -> None:
        """Treeview colors live in ttk styles, so restyle each distinct style used by a tree once."""
        style = ttk.Style()
        seen = set()
        for tree in trees:
            name = str(tree.cget("style")) or "Treeview"
            if name not in seen:
                seen.add(name)
                try:
                    style.configure(name, background=modern_color("#1D2228"), fieldbackground=modern_color("#1D2228"), foreground=modern_color("#E6EAF0"),
                                    bordercolor=modern_color("#343B44"), lightcolor=modern_color("#343B44"), darkcolor=modern_color("#343B44"))
                    style.configure(name + ".Heading", background=modern_color("#14171B"), foreground=modern_color("#E6EAF0"),
                                    relief="groove", borderwidth=1,
                                    bordercolor=modern_color("#343B44"), lightcolor=modern_color("#343B44"), darkcolor=modern_color("#343B44"))
                    style.map(name, background=[("selected", modern_color("#4A3520"))], foreground=[("selected", "#FFFFFF")])
                except tk.TclError:
                    pass
            for tag in ("oddrow", "evenrow", "oddrow_spansh", "evenrow_spansh"):
                try:
                    cur = str(tree.tag_configure(tag, "background")).lower()
                except (tk.TclError, AttributeError):
                    continue
                new = self._MODERN_TREE_TAG_REMAP.get(cur)
                if new:
                    try:
                        tree.tag_configure(tag, background=new)
                    except tk.TclError:
                        pass

    def _modern_recolor_all(self, root=None) -> None:
        """Modern theme: remap leftover hardcoded dark-gray backgrounds on classic tk widgets
        (tabs/dialogs that still use inline colors) to the Modern palette. Exact-match only."""
        trees = []

        def walk(widget):
            for child in widget.winfo_children():
                try:
                    cls = child.winfo_class()
                    if cls == "Treeview":
                        trees.append(child)
                    if cls in ("Label", "TLabel"):
                        # Yellow value text becomes the Modern orange accent (exact yellows only)
                        for opt in ("fg", "foreground"):
                            try:
                                color = str(child.cget(opt)).lower()
                                if color in ("#ffcc00", "#ffd700") or (self.current_theme == "modern_orange" and
                                        color in ("white", "#ffffff", "#e0e0e0", "#e6e6e6", "#e6eaf0")):
                                    child.configure(**{opt: modern_color("#FF9A32")})
                            except tk.TclError:
                                pass
                    if cls in ("Checkbutton", "Radiobutton") and self.current_theme == "modern_orange":
                        try:
                            if str(child.cget("fg")).lower() in ("white", "#ffffff", "#e0e0e0", "#e6e6e6", "#e6eaf0"):
                                child.configure(fg=modern_color("#FF9A32"))
                        except tk.TclError:
                            pass
                    if cls == "Labelframe":
                        try:
                            child.configure(relief="flat", bd=0, highlightthickness=1,
                                            highlightbackground=modern_color("#343B44"), highlightcolor=modern_color("#343B44"))
                        except tk.TclError:
                            pass
                    if cls == "TLabel":
                        try:
                            if str(child.cget("background")).lower() in self._MODERN_REMAP:
                                try:
                                    _pbg = str(child.master.cget("bg"))
                                except (tk.TclError, AttributeError):
                                    _pbg = modern_color("#14171B")
                                child.configure(background=_pbg)
                        except tk.TclError:
                            pass
                    if cls == "Scale":
                        try:
                            child.configure(troughcolor=modern_color("#434B55"), activebackground=modern_color("#FF9A32"),
                                            sliderrelief="raised", bd=2)
                        except tk.TclError:
                            pass
                    if cls in ("Spinbox", "Entry", "Text", "Listbox"):
                        for opt, old, new in (("highlightbackground", "#ffffff", modern_color("#343B44")),
                                              ("highlightbackground", "#000000", modern_color("#343B44")),
                                              ("highlightcolor", "#ffffff", modern_color("#FF9A32"))):
                            try:
                                if str(child.cget(opt)).lower() == old:
                                    child.configure(**{opt: new})
                            except tk.TclError:
                                pass
                    if cls in self._MODERN_RECOLOR_CLASSES:
                        content = cls in self._MODERN_CONTENT_CLASSES
                        for opt in self._MODERN_COLOR_OPTIONS:
                            try:
                                cur = str(child.cget(opt)).lower()
                            except tk.TclError:
                                continue
                            new = self._MODERN_REMAP.get(cur)
                            if new:
                                if content and cur == "#1e1e1e":
                                    new = modern_color("#1D2228")
                                child.configure(**{opt: new})
                    walk(child)
                except tk.TclError:
                    continue
        try:
            walk(root or self)
            self._modern_restyle_trees(trees)
        except Exception:
            log.exception("Modern recolor failed")

    def _footer_text(self, key: str) -> str:
        """Bottom bar label; Modern themes drop the separators and colons."""
        text = t(key)
        return text.strip(" |:") + " " if self.current_theme in ("modern", "modern_slate", "modern_orange") else text

    _SERVICE_COLORS = {'checking': '#888888', 'online': '#4FB87A', 'offline': '#C06060', 'partial': '#D9A441'}

    def _update_footer_indicator(self, kind: str, status: str) -> None:
        if not hasattr(self, '_footer_services_label'):
            return
        self._footer_service_statuses[kind] = status
        current = self._footer_service_statuses
        # Market searches work as long as one of the market services answers
        market = next((s for s in ('online', 'checking') if s in (current['ardent'], current['eddata'])), 'offline')
        statuses = (current['eddn'], current['spansh'], market)
        if 'checking' in statuses:
            overall = 'checking'
        elif all(value == 'online' for value in statuses):
            overall = 'online'
        elif all(value == 'offline' for value in statuses):
            overall = 'offline'
        else:
            overall = 'partial'
        text = t('status_bar.services_' + overall)
        if self.current_theme in ("modern", "modern_slate", "modern_orange"):
            text = "\u25cf " + text
        self._footer_services_label.config(text=text, fg=self._SERVICE_COLORS[overall])
        self._footer_services_tip.text = '\n'.join(
            t('system_finder.service_' + value).format(service=service)
            for key, service in (('eddn', 'EDDN'), ('spansh', 'Spansh'),
                                 ('ardent', f"{t('status_bar.market_api')} (Ardent)"),
                                 ('eddata', f"{t('status_bar.market_api')} (EDData)"))
            for value in (self._footer_service_statuses[key],))
        window = self._footer_services_tip.tooltip_window
        if window is not None:
            for label in window.winfo_children():
                label.config(text=self._footer_services_tip.text)

    def _show_service_status(self, event=None) -> None:
        self._footer_services_tip.on_leave()
        colors = None
        if self.current_theme in ("modern", "modern_slate", "modern_orange"):
            colors = [self._SERVICE_COLORS[self._footer_service_statuses[key]]
                      for key in ('eddn', 'spansh', 'ardent', 'eddata')]
        centered_info_dialog(self, t('status_bar.service_status'), self._footer_services_tip.text, value_colors=colors)

    _THEME_STR_KEYS = {"elite_orange": "orange_theme", "dark_gray": "dark_theme", "modern": "modern_theme", "modern_slate": "modern_slate_theme", "modern_orange": "modern_orange_theme"}

    def _apply_modern_styles(self, style, theme, _scaled_font, _scaled_px) -> None:
        """Extra ttk styling for the Modern theme only (flat tabs with orange underline, flat tables)."""
        bg, panel, border = theme["bg"], theme["panel"], theme["border"]
        fg, accent = theme["fg"], theme["accent"]

        def _tab_img(underline):
            img = tk.PhotoImage(width=8, height=8)
            img.put(panel if underline else bg, to=(0, 0, 8, 8))
            if underline:
                img.put(accent, to=(0, 5, 8, 8))
            return img
        self._modern_tab_imgs = (_tab_img(False), _tab_img(True))
        try:
            style.element_create("Modern.Tab.bg", "image", self._modern_tab_imgs[0],
                                 ("selected", self._modern_tab_imgs[1]), border=(0, 0, 0, 3), sticky="nswe")
            style.layout("TNotebook.Tab", [("Modern.Tab.bg", {"sticky": "nswe", "children": [
                ("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [
                    ("Notebook.label", {"side": "top", "sticky": ""})]})]})])
        except tk.TclError as e:
            log.warning(f"Modern tab layout failed: {e}")

        style.configure("TNotebook", background=bg, borderwidth=0, tabmargins=[0, 0, 0, 0])
        style.configure("TNotebook.Tab", background=bg, foreground=theme["fg_dim"], borderwidth=0,
                        padding=[_scaled_px(8), _scaled_px(6)], font=_scaled_font(9))
        style.map("TNotebook.Tab",
                  foreground=[("selected", "#FFFFFF"), ("active", fg)],
                  background=[("selected", panel), ("active", panel)],
                  expand=[("selected", [0, 0, 0, 0])])

        style.configure("Treeview", background=theme["tree_bg"], fieldbackground=theme["tree_bg"],
                        foreground=fg, borderwidth=0, rowheight=_scaled_px(26))
        style.configure("Treeview.Heading", background=bg, foreground=fg, relief="groove",
                        borderwidth=1, padding=(_scaled_px(6), _scaled_px(5)), font=_scaled_font(9, "bold"))
        style.map("Treeview.Heading", background=[("active", theme["btn_bg_hover"])])
        style.configure("TCombobox", fieldbackground=panel, background=theme["btn_bg"], foreground=fg,
                        bordercolor=border, lightcolor=border, darkcolor=border, arrowcolor=fg)
        style.map("TCombobox", fieldbackground=[("readonly", panel), ("disabled", bg)])
        style.configure("TEntry", fieldbackground=panel, foreground=fg, bordercolor=border,
                        lightcolor=border, darkcolor=border, insertcolor=fg)
        style.configure("TButton", background=theme["btn_bg"], foreground=fg, bordercolor=border,
                        lightcolor=theme["btn_bg"], darkcolor=theme["btn_bg"], focuscolor=theme["btn_bg"],
                        relief="flat", padding=(_scaled_px(10), _scaled_px(4)))
        style.map("TButton", background=[("active", theme["btn_bg_hover"]), ("disabled", panel)],
                  foreground=[("disabled", theme["btn_fg_disabled"])])
        style.configure("Accent.TButton", background=accent, foreground=theme["accent_fg"], bordercolor=accent,
                        lightcolor=accent, darkcolor=accent, relief="flat", font=_scaled_font(10, "bold"),
                        padding=(_scaled_px(16), _scaled_px(5)))
        style.map("Accent.TButton", background=[("active", modern_color("#FFB05A")), ("pressed", modern_color("#E88A28"))],
                  foreground=[("active", theme["accent_fg"]), ("pressed", theme["accent_fg"])])
        style.configure("TCheckbutton", background=bg, foreground=fg)
        style.map("TCheckbutton", background=[("active", bg)])
        style.configure("Modern.Cargo.Horizontal.TProgressbar", troughcolor=modern_color("#2A3038"), background=accent,
                        bordercolor=bg, lightcolor=accent, darkcolor=accent, thickness=_scaled_px(8))
        for _orient in ("Vertical", "Horizontal"):
            style.configure(_orient + ".TScrollbar", background=modern_color("#323941"), troughcolor=panel, bordercolor=panel,
                            lightcolor=modern_color("#323941"), darkcolor=modern_color("#323941"), arrowcolor=fg)
            style.configure(_orient + ".Scrollbar.thumb", background=modern_color("#323941"))
            style.map(_orient + ".TScrollbar", background=[("active", modern_color("#434B55"))],
                      lightcolor=[("active", modern_color("#434B55"))], darkcolor=[("active", modern_color("#434B55"))])
            style.map(_orient + ".Scrollbar.thumb", background=[("active", modern_color("#434B55"))])

        # Subtle borders instead of clam's bright light/dark edges
        for _name in ("TFrame", "TNotebook", "Treeview", "Treeview.Heading", "TEntry", "TCombobox"):
            style.configure(_name, bordercolor=border, lightcolor=border, darkcolor=border)
        style.configure("TLabelframe", background=bg, bordercolor=border, lightcolor=border, darkcolor=border)
        style.configure("TLabelframe.Label", background=bg, foreground=fg)

        # Rounded ttk buttons (neutral + accent), 9-slice images per state
        try:
            from ui.modern_widgets import make_pill_image
            self._modern_btn_imgs = {
                "n": make_pill_image(theme["btn_bg"], border), "a": make_pill_image(theme["btn_bg_hover"], accent),
                "p": make_pill_image(modern_color("#1D2228"), accent), "d": make_pill_image(panel, border),
                "an": make_pill_image(accent, accent), "aa": make_pill_image(modern_color("#FFB05A"), modern_color("#FFB05A")),
                "ap": make_pill_image(modern_color("#E88A28"), modern_color("#E88A28")),
            }
            im = self._modern_btn_imgs
            style.element_create("Modern.Button.bg", "image", im["n"], ("disabled", im["d"]), ("pressed", im["p"]),
                                 ("active", im["a"]), border=(6, 6, 6, 6), padding=(0, 0, 0, 0), sticky="nswe")
            style.element_create("Modern.AccentButton.bg", "image", im["an"], ("pressed", im["ap"]),
                                 ("active", im["aa"]), border=(6, 6, 6, 6), padding=(0, 0, 0, 0), sticky="nswe")
            for _sname, _el in (("TButton", "Modern.Button.bg"), ("Accent.TButton", "Modern.AccentButton.bg")):
                style.layout(_sname, [(_el, {"sticky": "nswe", "children": [
                    ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})])
        except Exception as e:
            log.warning(f"Modern rounded ttk buttons failed: {e}")

        # Rounded LabelFrame border (9-slice image, transparent outside the corners)
        try:
            from PIL import Image, ImageDraw, ImageTk

            def _rgb(hex_color):
                h = hex_color.lstrip("#")
                return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
            size, radius, scale = 24, 6, 4
            big = size * scale
            mask = Image.new("L", (big, big), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, big - 1, big - 1), radius=radius * scale, fill=255)
            inner = Image.new("L", (big, big), 0)
            ImageDraw.Draw(inner).rounded_rectangle((scale, scale, big - 1 - scale, big - 1 - scale),
                                                    radius=radius * scale - scale, fill=255)
            img = Image.new("RGBA", (big, big), _rgb(border) + (255,))
            img.paste(_rgb(bg) + (255,), mask=inner)
            img.putalpha(mask)
            img = img.resize((size, size), Image.LANCZOS)
            self._modern_frame_img = ImageTk.PhotoImage(img)
            style.element_create("Modern.Labelframe.border", "image", self._modern_frame_img,
                                 border=(radius, radius, radius, radius), padding=(3, 3, 3, 3), sticky="nswe")
            style.layout("TLabelframe", [("Modern.Labelframe.border", {"sticky": "nswe"})])
        except Exception as e:
            log.warning(f"Modern rounded frame failed: {e}")

    def _show_theme_menu(self, button) -> None:
        """Pop up a menu listing all themes above/below the clicked button"""
        from ui.theme import THEME_ORDER
        tc = self.theme_colors
        menu = tk.Menu(self, tearoff=0, bg=tc["bg_accent"], fg=tc["fg"],
                       activebackground=tc["selection_bg"], activeforeground=tc["selection_fg"],
                       bd=0, relief="flat", font=self._scaled_font(9))
        for name in THEME_ORDER:
            label = t('sidebar.' + self._THEME_STR_KEYS[name])
            if name == self.current_theme:
                label = "✓ " + label
            menu.add_command(label=label, command=lambda n=name: self._toggle_theme(n))
        x = button.winfo_rootx()
        y = button.winfo_rooty() - menu.yposition(tk.END) - 30 if button.winfo_rooty() > 300 else button.winfo_rooty() + button.winfo_height()
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _toggle_theme(self, new_theme=None) -> None:
        """Switch to the chosen theme (or cycle to the next one)"""
        from config import save_theme
        from app_utils import centered_askyesno

        if new_theme is None:
            new_theme = next_theme(self.current_theme)
        if new_theme == self.current_theme:
            return

        save_theme(new_theme)

        if centered_askyesno(self,
            t('settings.restart_required'),
            t('settings.restart_required_msg') + "\n\n" + t('settings.restart_now_prompt')):
            self._restart_app()

    def _create_language_flags(self, parent_frame) -> None:
        """Create a single language flag button that shows dropdown on click"""
        from localization import get_language
        from path_utils import get_app_data_dir
        
        # Get current language
        current_lang = get_language()
        
        # Flag image files
        self._lang_flag_files = {
            'en': 'united-kingdom.png',
            'de': 'german-flag.png'
        }
        
        # Language names for menu
        self._lang_names = {
            'en': 'English',
            'de': 'Deutsch'
        }
        
        # Load flag images
        self._flag_images = {}
        images_dir = os.path.join(get_app_data_dir(), "Images")
        
        for lang_code, filename in self._lang_flag_files.items():
            flag_path = os.path.join(images_dir, filename)
            if os.path.exists(flag_path):
                try:
                    img = tk.PhotoImage(file=flag_path)
                    # Subsample to reduce size (divide by factor)
                    # 512px -> ~21px = subsample by 24
                    if img.width() > 100:
                        scale = img.width() // 21
                        img = img.subsample(scale, scale)
                    self._flag_images[lang_code] = img
                except Exception as e:
                    log.error(f"Error loading flag image {filename}: {e}")
        
        # Determine current flag
        current_image = self._flag_images.get(current_lang, self._flag_images.get('en'))
        
        # Create flag button with image
        if current_image:
            self._current_lang_label = tk.Label(
                parent_frame,
                image=current_image,
                bg="#1e1e1e",
                cursor="hand2",
                bd=0,
                highlightthickness=0
            )
            self._current_lang_label.image = current_image  # Keep reference
        else:
            # Fallback to text if no image
            self._current_lang_label = tk.Label(
                parent_frame,
                text=current_lang.upper(),
                font=self._scaled_font(9, "bold"),
                bg="#2a4a6a",
                fg="#ffffff",
                padx=8,
                pady=3,
                cursor="hand2",
                relief="raised",
                bd=1
            )
        
        self._current_lang_label.pack(side="left", padx=(8, 0))
        
        # Bind click to show language menu
        self._current_lang_label.bind("<Button-1>", self._show_language_menu)
        
        # Hover effect (subtle) - use add='+' to not override ToolTip bindings
        _flag_modern = self.current_theme in ("modern", "modern_slate", "modern_orange")
        def on_enter_flag(e):
            if _flag_modern:
                self._flag_rest_bg = str(self._current_lang_label.cget("bg"))
                self._current_lang_label.config(bg=self.theme_colors["btn_bg"])
            else:
                self._current_lang_label.config(bg="#2a2a2a")
        def on_leave_flag(e):
            if _flag_modern:
                self._current_lang_label.config(bg=getattr(self, "_flag_rest_bg", self.theme_colors["bg"]))
            else:
                self._current_lang_label.config(bg="#1e1e1e")
        self._current_lang_label.bind("<Enter>", on_enter_flag, add='+')
        self._current_lang_label.bind("<Leave>", on_leave_flag, add='+')
        
        # Add tooltip AFTER bindings
        ToolTip(self._current_lang_label, t('tooltips.change_language'))
    
    def _create_version_button(self, parent_frame) -> None:
        """Create a clickable version button that opens the About dialog"""
        from version import get_version
        
        version = get_version()
        
        # Get theme-appropriate colors
        if self.current_theme == "elite_orange":
            _vbtn_bg = "#1a1a1a"
            _vbtn_fg = "#888888"
            _vbtn_hover_fg = "#ffcc00"
        else:
            _vbtn_bg = "#1e1e1e"
            _vbtn_fg = "#777777"
            _vbtn_hover_fg = "#ffffff"
        _vbtn_hover_bg = _vbtn_bg
        if self.current_theme in ("modern", "modern_slate", "modern_orange"):
            # Same look and hover as the Sidebar and Theme buttons next to it
            _vbtn_bg, _vbtn_fg = self.theme_colors["bg"], self.theme_colors["fg_muted"]
            _vbtn_hover_bg, _vbtn_hover_fg = self.theme_colors["btn_bg"], self.theme_colors["fg"]
        
        self._version_label = tk.Label(
            parent_frame,
            text=f"v{version}",
            font=self._scaled_font(8),
            bg=_vbtn_bg,
            fg=_vbtn_fg,
            cursor="hand2",
            padx=4
        )
        self._version_label.pack(side="left", padx=(8, 6))
        
        # Bind click to show About dialog
        self._version_label.bind("<Button-1>", lambda e: self._show_about_dialog())
        
        # Hover effect
        def on_enter_version(e):
            self._version_label.config(fg=_vbtn_hover_fg, bg=_vbtn_hover_bg)
        def on_leave_version(e):
            self._version_label.config(fg=_vbtn_fg, bg=_vbtn_bg)
        self._version_label.bind("<Enter>", on_enter_version, add='+')
        self._version_label.bind("<Leave>", on_leave_version, add='+')
        
        # Add tooltip
        ToolTip(self._version_label, t('tooltips.about'), preserve_bindings=True)
    
    def _show_language_menu(self, event):
        """Show popup menu with language options"""
        if self.current_theme in ("modern", "modern_slate", "modern_orange"):
            menu = tk.Menu(self, tearoff=0, bg=MENU_COLORS["bg"], fg=MENU_COLORS["fg"],
                          activebackground=MENU_COLORS["activebackground"],
                          activeforeground=MENU_COLORS["activeforeground"],
                          font=self._scaled_font(10))
        else:
            menu = tk.Menu(self, tearoff=0, bg="#2a2a2a", fg="#ffffff", 
                          activebackground="#4a4a4a", activeforeground="#ffffff",
                          font=self._scaled_font(10))
        
        from localization import get_language
        current_lang = get_language()
        
        for lang_code, lang_name in self._lang_names.items():
            # Add checkmark for current language
            label = f"{lang_name}" + ("  ✓" if lang_code == current_lang else "")
            
            # Try to add image to menu item
            img = self._flag_images.get(lang_code)
            if img:
                menu.add_command(label=label, image=img, compound="left",
                               command=lambda lc=lang_code: self._change_language(lc))
            else:
                menu.add_command(label=label, 
                               command=lambda lc=lang_code: self._change_language(lc))
        
        # Show menu at button position (above the button)
        try:
            menu.tk_popup(event.widget.winfo_rootx(), 
                         event.widget.winfo_rooty() - len(self._lang_names) * 28)
        finally:
            menu.grab_release()
    
    def _change_language(self, lang_code: str):
        """Change language and prompt for restart"""
        from localization import get_language

        # Don't do anything if same language
        old_lang = get_language()
        if lang_code == old_lang:
            return

        # Save to config
        try:
            cfg = _load_cfg()
            cfg['language'] = lang_code
            _save_cfg(cfg)
        except Exception as e:
            log.error(f"Error saving language setting: {e}")
            return

        # Update the flag display with new image
        new_image = self._flag_images.get(lang_code)
        if new_image:
            self._current_lang_label.config(image=new_image)
            self._current_lang_label.image = new_image
        else:
            self._current_lang_label.config(text=lang_code.upper())

        from app_utils import centered_askyesno
        if centered_askyesno(self,
            t('settings.restart_required'),
            t('settings.restart_required_msg') + "\n\n" + t('settings.restart_now_prompt')):
            self._restart_app()

    def _restart_app(self, geometry_ui_scale=None) -> None:
        """Restart the application to apply a settings change.

        geometry_ui_scale: if given, tag the saved geometry with this scale
        (the scale the CURRENT window size was laid out under) instead of the
        live one, so the next launch can detect the mismatch and resize.
        """
        import sys
        import os
        import subprocess

        # Restarting exits without going through _on_close, so ask about unsaved preset changes here
        if not self._confirm_unsaved_presets():
            return

        # Save window geometry before restart
        try:
            from config import save_window_geometry
            is_zoomed = self.state() == "zoomed"
            if is_zoomed:
                self.state("normal")
                self.update_idletasks()
            geometry = self.geometry()
            geom_payload = {"geometry": geometry, "zoomed": is_zoomed}
            geom_payload["ui_scale"] = self.ui_scale if geometry_ui_scale is None else geometry_ui_scale
            save_window_geometry(geom_payload)
            log.info(f"Window geometry saved before restart: {geometry} (zoomed={is_zoomed})")
        except Exception as e:
            log.exception(f"Error saving window geometry before restart: {e}")

        self._save_sash_positions_now()

        # Save any pending data before restart
        try:
            if hasattr(self, 'prospector_panel') and self.prospector_panel.session_active:
                self.prospector_panel._session_stop()
        except Exception as e:
            log.error(f"Error saving session before restart: {e}")

        # Close the single-instance mutex handle so the relaunched process can acquire it.
        # Created with bInitialOwner=False, so it's never "owned" by a thread -
        # closing the handle (not ReleaseMutex) is what frees the name.
        try:
            main_module = sys.modules['__main__']
            if sys.platform == 'win32' and getattr(main_module, 'mutex', None):
                import win32api
                win32api.CloseHandle(main_module.mutex)
                main_module.mutex = None
        except Exception as e:
            log.warning(f"Warning: Could not close single-instance mutex before restart: {e}")

        flush_config()

        executable = sys.executable
        exe_dir = os.path.dirname(executable)
        pid = os.getpid()
        if sys.platform != 'win32':
            launch = [executable]
            if not getattr(sys, 'frozen', False):
                launch.append(os.path.abspath(sys.argv[0]))
            # Start the new copy only after this one has ended. The write end of the pipe is never
            # closed here, so the shell sees it close when this process is gone.
            wait_end, _held_until_exit = os.pipe()
            subprocess.Popen(
                ['/bin/sh', '-c', 'cat >/dev/null; exec "$0" "$@"', *launch],
                stdin=wait_end,
                env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1'),
                start_new_session=True
            )
            os.close(wait_end)
            self._start_exit_watchdog()
            self.destroy()
            sys.exit(0)

        if getattr(sys, 'frozen', False):
            launch_cmd = f'"{executable}"'
        else:
            script = os.path.abspath(sys.argv[0])
            launch_cmd = f'"{executable}" "{script}"'

        import tempfile
        log_path = os.path.join(tempfile.gettempdir(), "EliteMining_restart_log.txt")
        bat_path = os.path.join(tempfile.gettempdir(), f"EliteMining_restart_{pid}.bat")
        bat_contents = (
            "@echo off\n"
            f'echo [%date% %time%] restart script started, waiting for pid {pid} > "{log_path}"\n'
            f'cd /d "{exe_dir}"\n'
            ":wait\n"
            f'tasklist /fi "PID eq {pid}" 2>nul | find "{pid}" >nul\n'
            "if not errorlevel 1 (\n"
            "  ping 127.0.0.1 -n 2 >nul\n"
            "  goto wait\n"
            ")\n"
            f'echo [%date% %time%] pid {pid} gone, waiting grace period >> "{log_path}"\n'
            "ping 127.0.0.1 -n 2 >nul\n"
            f'echo [%date% %time%] launching: {launch_cmd} >> "{log_path}"\n'
            f'echo [%date% %time%] PYINSTALLER_RESET_ENVIRONMENT=%PYINSTALLER_RESET_ENVIRONMENT% >> "{log_path}"\n'
            f'{launch_cmd}\n'
            f'echo [%date% %time%] launch exit code: %errorlevel% >> "{log_path}"\n'
            f'del "%~f0"\n'
        )
        with open(bat_path, "w") as f:
            f.write(bat_contents)

        # PyInstaller onefile: the bootloader tracks internal env vars so a
        # self-spawned child reuses this process's _MEI extraction dir instead
        # of unpacking its own. That dir is removed once this process exits,
        # so the relaunched exe must be told to treat itself as a fresh
        # top-level instance and unpack into its own new temp dir.
        # https://pyinstaller.org/en/stable/advanced-topics.html
        restart_env = os.environ.copy()
        restart_env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'

        subprocess.Popen(
            ['cmd', '/c', bat_path],
            cwd=exe_dir,
            creationflags=subprocess.CREATE_NO_WINDOW,
            env=restart_env
        )

        self._start_exit_watchdog()
        self.destroy()
        sys.exit(0)
