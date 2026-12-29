"""About tab/dialog and shared App dialogs (moved from main.py)."""

import logging
import tkinter as tk
from tkinter import ttk

from localization import t

log = logging.getLogger("EliteMining")


class AppDialogsMixin:
    def _build_about_tab(self, frame: ttk.Frame) -> None:
        """Build the About tab with app info, links, and credits"""
        import webbrowser
        from version import __version__, __build_date__
        from config import load_theme
        
        # Theme-aware background color
        _about_theme = load_theme()
        _about_bg = "#000000" if _about_theme == "elite_orange" else "#1e1e1e"
        
        # Main container - use grid for proper anchoring
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)  # Content area expands
        frame.rowconfigure(1, weight=0)  # Bottom support section stays fixed
        
        # Main content container - centered, scrollable area
        main_container = tk.Frame(frame, bg=_about_bg)
        main_container.grid(row=0, column=0, sticky="nsew", padx=20, pady=(20, 10))
        
        # Center content frame
        center_frame = tk.Frame(main_container, bg=_about_bg)
        center_frame.pack(expand=True)
        
        # App title and version
        title_frame = tk.Frame(center_frame, bg=_about_bg)
        title_frame.pack(pady=(0, 10))
        
        # Try to load text logo image
        try:
            from path_utils import get_images_dir
            from PIL import Image, ImageTk
            import os
            logo_path = os.path.join(get_images_dir(), "EliteMining_txt_logo_transp_resize.png")
            if os.path.exists(logo_path):
                img = Image.open(logo_path)
                # Resize to reasonable width (260px) maintaining aspect ratio
                orig_width, orig_height = img.size
                new_width = 260
                new_height = int(orig_height * (new_width / orig_width))
                img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
                self._about_text_logo = ImageTk.PhotoImage(img)
                logo_label = tk.Label(title_frame, image=self._about_text_logo, bg=_about_bg)
                logo_label.pack(pady=(0, 5))
            else:
                # Fallback to text
                tk.Label(title_frame, text="EliteMining", font=self._scaled_font(18, "bold"), 
                         fg="#ffcc00", bg=_about_bg).pack()
        except Exception:
            # Fallback to text on error
            tk.Label(title_frame, text="EliteMining", font=self._scaled_font(18, "bold"), 
                     fg="#ffcc00", bg=_about_bg).pack()
        
        tk.Label(title_frame, text=f"Version {__version__}", font=self._scaled_font(10), 
                 fg="#888888", bg=_about_bg).pack()
        
        # Description
        tk.Label(center_frame, text=t('about.description'), 
                 font=self._scaled_font(11), fg="#e0e0e0", bg=_about_bg).pack(pady=(10, 20))
        
        # Separator
        tk.Frame(center_frame, height=1, bg="#444444", width=400).pack(pady=10)
        
        # Copyright and license
        tk.Label(center_frame, text=t('about.copyright'), 
                 font=self._scaled_font(10), fg="#e0e0e0", bg=_about_bg).pack()
        tk.Label(center_frame, text=t('about.license'), 
                 font=self._scaled_font(9), fg="#888888", bg=_about_bg).pack()
        
        # Separator
        tk.Frame(center_frame, height=1, bg="#444444", width=400).pack(pady=15)
        
        # Links section
        links_frame = tk.Frame(center_frame, bg=_about_bg)
        links_frame.pack(pady=10)
        
        # Define links
        links = [
            (t('about.discord'), "https://discord.gg/5dsF3UshRR"),
            (t('about.reddit'), "https://www.reddit.com/r/EliteDangerous/comments/1oflji3/elitemining_free_mining_hotspot_finder_app/"),
            (t('about.github'), "https://github.com/Viper-Dude/EliteMining"),
            (t('about.documentation'), "https://github.com/Viper-Dude/EliteMining#readme"),
            (t('about.report_bug'), "https://github.com/Viper-Dude/EliteMining/issues/new"),
        ]
        
        def open_link(url):
            webbrowser.open(url)
        
        # Theme-aware button colors
        _btn_bg = "#1a1a1a" if _about_theme == "elite_orange" else "#2a3a4a"
        _btn_fg = "#ff9900" if _about_theme == "elite_orange" else "#e0e0e0"
        _btn_active_bg = "#2a2a2a" if _about_theme == "elite_orange" else "#3a4a5a"
        _btn_active_fg = "#ffcc00" if _about_theme == "elite_orange" else "#ffffff"
        _btn_border = "#ff6600" if _about_theme == "elite_orange" else "#555555"
        
        for label, url in links:
            btn = tk.Button(links_frame, text=label, 
                           command=lambda u=url: open_link(u),
                           bg=_btn_bg, fg=_btn_fg, activebackground=_btn_active_bg,
                           activeforeground=_btn_active_fg, relief="ridge", bd=1, 
                           padx=12, pady=4, font=self._scaled_font(9), cursor="hand2",
                           width=12, highlightbackground=_btn_border, highlightthickness=1)
            btn.pack(side="left", padx=5)
        
        # Separator
        tk.Frame(center_frame, height=1, bg="#444444", width=400).pack(pady=15)
        
        # Credits section
        credits_frame = tk.Frame(center_frame, bg=_about_bg)
        credits_frame.pack(pady=10)
        
        tk.Label(credits_frame, text="Credits", font=self._scaled_font(10, "bold"), 
                 fg="#ffcc00", bg=_about_bg).pack()
        
        credits = [
            "EliteVA by Somfic",
            "Ardent API by Iain Collins",
            "EDData API by gOOvER",
            "EDCD/EDDN Community",
        ]
        
        for credit in credits:
            tk.Label(credits_frame, text=f"- {credit}", font=self._scaled_font(9), 
                     fg="#aaaaaa", bg=_about_bg).pack(anchor="w", padx=20)
        
        # Support/Donate section - anchored at bottom right of frame
        support_frame = tk.Frame(frame, bg=_about_bg)
        support_frame.grid(row=1, column=0, sticky="se", padx=20, pady=(5, 15))
        
        # Support text on the left
        support_text = tk.Label(
            support_frame,
            text=t('about.donation_text'),
            wraplength=350,
            justify="left",
            fg="#cccccc",
            bg=_about_bg,
            font=self._scaled_font(9, "italic"),
        )
        support_text.pack(side="left")
        
        # PayPal donate button on the right
        try:
            from path_utils import get_app_data_dir
            paypal_img = tk.PhotoImage(file=os.path.join(get_app_data_dir(), "Images", "paypal.png"))
            if paypal_img.width() > 50:
                scale = max(1, paypal_img.width() // 50)
                paypal_img = paypal_img.subsample(scale, scale)
            paypal_btn = tk.Label(support_frame, image=paypal_img, cursor="hand2", bg=_about_bg)
            paypal_btn.image = paypal_img
            paypal_btn.pack(side="left", padx=(15, 0))
            def open_paypal(event=None):
                webbrowser.open("https://www.paypal.com/donate/?hosted_button_id=NZQTA4TGPDSC6")
            paypal_btn.bind("<Button-1>", open_paypal)
        except Exception as e:
            log.error(f"About tab PayPal widget failed: {e}")

    def _show_edit_visits_dialog_for_current_system(self):
        """Show dialog to edit visit count for the current system"""
        try:
            current_system = self.get_current_system()
            if not current_system:
                return
            
            # Get current visit data
            visit_data = None
            current_count = 0
            if hasattr(self, 'cargo_monitor') and hasattr(self.cargo_monitor, 'user_db'):
                visit_data = self.cargo_monitor.user_db.is_system_visited(current_system)
                current_count = visit_data.get('visit_count', 0) if visit_data else 0
            
            # Create dialog
            dialog = tk.Toplevel(self)
            dialog.withdraw()  # Hide initially to prevent blinking on wrong monitor
            dialog.title(t('context_menu.edit_visits_title'))
            dialog.resizable(False, False)
            dialog.transient(self)
            
            # Set app icon
            try:
                from app_utils import get_app_icon_path
                icon_path = get_app_icon_path()
                if icon_path and icon_path.endswith('.ico'):
                    dialog.iconbitmap(icon_path)
            except:
                pass
            
            # Theme colors
            if self.current_theme == "elite_orange":
                bg_color = "#000000"
                fg_color = "#ff8c00"
                entry_bg = "#1a1a1a"
                entry_fg = "#ffffff"
            else:
                bg_color = "#1e1e1e"
                fg_color = "#e0e0e0"
                entry_bg = "#2b2b2b"
                entry_fg = "#ffffff"
            
            dialog.configure(bg=bg_color)
            
            # Main frame
            frame = tk.Frame(dialog, bg=bg_color, padx=20, pady=15)
            frame.pack(fill="both", expand=True)
            
            # System name label
            tk.Label(frame, text=t('context_menu.edit_visits_for'), 
                    bg=bg_color, fg=fg_color, font=self._scaled_font(9)).pack(anchor="w")
            
            tk.Label(frame, text=current_system, 
                    bg=bg_color, fg=fg_color, font=self._scaled_font(11, "bold")).pack(anchor="w", pady=(0, 15))
            
            # Visit count entry
            count_frame = tk.Frame(frame, bg=bg_color)
            count_frame.pack(fill="x", pady=5)
            
            tk.Label(count_frame, text=t('context_menu.visit_count_label'), 
                    bg=bg_color, fg=fg_color, font=self._scaled_font(9)).pack(side="left")
            
            count_var = tk.StringVar(value=str(current_count))
            count_entry = tk.Entry(count_frame, textvariable=count_var, width=10,
                                  bg=entry_bg, fg=entry_fg, insertbackground=fg_color,
                                  relief="solid", bd=1, font=self._scaled_font(10))
            count_entry.pack(side="left", padx=(10, 0))
            count_entry.select_range(0, tk.END)
            
            # Buttons
            btn_frame = tk.Frame(frame, bg=bg_color)
            btn_frame.pack(fill="x", pady=(20, 0))
            
            def save_and_close():
                try:
                    new_count = int(count_var.get())
                    if new_count < 0:
                        new_count = 0
                    
                    if hasattr(self, 'cargo_monitor') and hasattr(self.cargo_monitor, 'user_db'):
                        self.cargo_monitor.user_db.update_visit_count(current_system, new_count)
                        self._set_status(t('context_menu.visits_updated'), 3000)
                        # Refresh the status bar display
                        self._update_cmdr_system_display()
                except ValueError:
                    pass  # Invalid input - ignore
                
                dialog.destroy()
            
            def cancel():
                dialog.destroy()
            
            save_btn = tk.Button(btn_frame, text=t('dialogs.save'), command=save_and_close,
                                bg="#2a5a2a", fg="#ffffff", 
                                activebackground="#3a6a3a", activeforeground="#ffffff",
                                relief="solid", bd=1, cursor="hand2", 
                                pady=6, padx=15, font=self._scaled_font(9))
            save_btn.pack(side="right", padx=(8, 0))
            
            cancel_btn = tk.Button(btn_frame, text=t('dialogs.cancel'), command=cancel,
                                  bg="#5a2a2a", fg="#ffffff", 
                                  activebackground="#6a3a3a", activeforeground="#ffffff",
                                  relief="solid", bd=1, cursor="hand2", 
                                  pady=6, padx=15, font=self._scaled_font(9))
            cancel_btn.pack(side="right")
            
            # Center dialog
            dialog.update_idletasks()
            w = dialog.winfo_width()
            h = dialog.winfo_height()
            px = self.winfo_x()
            py = self.winfo_y()
            pw = self.winfo_width()
            ph = self.winfo_height()
            x = px + (pw // 2) - (w // 2)
            y = py + (ph // 2) - (h // 2)
            dialog.geometry(f"+{x}+{y}")
            dialog.deiconify()  # Show dialog after centering
            
            dialog.grab_set()
            count_entry.focus_set()
            
            # Bind Enter to save
            dialog.bind("<Return>", lambda e: save_and_close())
            dialog.bind("<Escape>", lambda e: cancel())
            
        except Exception as e:
            log.error(f"Error showing edit visits dialog: {e}")

    def _show_about_dialog(self) -> None:
        """Show the About dialog as a popup window"""
        import webbrowser
        from version import __version__, __build_date__
        from config import load_theme
        from app_utils import get_app_icon_path
        
        # Theme-aware colors
        _about_theme = load_theme()
        _about_bg = "#000000" if _about_theme == "elite_orange" else "#1e1e1e"
        _btn_bg = "#1a1a1a" if _about_theme == "elite_orange" else "#2a3a4a"
        _btn_fg = "#ff9900" if _about_theme == "elite_orange" else "#e0e0e0"
        _btn_active_bg = "#2a2a2a" if _about_theme == "elite_orange" else "#3a4a5a"
        _btn_active_fg = "#ffcc00" if _about_theme == "elite_orange" else "#ffffff"
        
        # Create dialog
        dialog = tk.Toplevel(self)
        dialog.withdraw()  # Hide initially to prevent blinking on wrong monitor
        dialog.title(t('tabs.about'))
        dialog.configure(bg=_about_bg)
        dialog.resizable(False, False)
        dialog.transient(self)
        
        # Set icon
        try:
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                dialog.iconbitmap(icon_path)
        except:
            pass
        
        # Main container
        main_frame = tk.Frame(dialog, bg=_about_bg, padx=30, pady=20)
        main_frame.pack(fill="both", expand=True)
        
        # Try to load text logo image
        try:
            from path_utils import get_images_dir
            from PIL import Image, ImageTk
            import os
            logo_path = os.path.join(get_images_dir(), "EliteMining_txt_logo_transp_resize.png")
            if os.path.exists(logo_path):
                img = Image.open(logo_path)
                # Resize to reasonable width
                orig_width, orig_height = img.size
                new_width = 220
                new_height = int(orig_height * (new_width / orig_width))
                img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
                self._about_dialog_logo = ImageTk.PhotoImage(img)
                logo_label = tk.Label(main_frame, image=self._about_dialog_logo, bg=_about_bg)
                logo_label.pack(pady=(0, 5))
            else:
                tk.Label(main_frame, text="EliteMining", font=self._scaled_font(16, "bold"), 
                         fg="#ffcc00", bg=_about_bg).pack()
        except Exception:
            tk.Label(main_frame, text="EliteMining", font=self._scaled_font(16, "bold"), 
                     fg="#ffcc00", bg=_about_bg).pack()
        
        # Version
        tk.Label(main_frame, text=f"Version {__version__}", font=self._scaled_font(10), 
                 fg="#888888", bg=_about_bg).pack(pady=(0, 10))
        
        # Description
        tk.Label(main_frame, text=t('about.description'), 
                 font=self._scaled_font(10), fg="#e0e0e0", bg=_about_bg).pack(pady=(0, 10))
        
        # Separator
        tk.Frame(main_frame, height=1, bg="#444444", width=350).pack(pady=8)
        
        # Copyright and license
        tk.Label(main_frame, text=t('about.copyright'), 
                 font=self._scaled_font(9), fg="#e0e0e0", bg=_about_bg).pack()
        tk.Label(main_frame, text=t('about.license'), 
                 font=self._scaled_font(8), fg="#888888", bg=_about_bg).pack()
        
        # Separator
        tk.Frame(main_frame, height=1, bg="#444444", width=350).pack(pady=8)
        
        # Links section (horizontal row)
        links_frame = tk.Frame(main_frame, bg=_about_bg)
        links_frame.pack(pady=8)
        
        # Row 1: Discord, Reddit, GitHub
        links_row1 = [
            (t('about.discord'), "https://discord.gg/5dsF3UshRR"),
            (t('about.reddit'), "https://www.reddit.com/r/EliteDangerous/comments/1oflji3/elitemining_free_mining_hotspot_finder_app/"),
            (t('about.github'), "https://github.com/Viper-Dude/EliteMining"),
        ]
        
        def open_link(url):
            webbrowser.open(url)
        
        for label, url in links_row1:
            btn = tk.Button(links_frame, text=label, 
                           command=lambda u=url: open_link(u),
                           bg=_btn_bg, fg=_btn_fg, activebackground=_btn_active_bg,
                           activeforeground=_btn_active_fg, relief="ridge", bd=1, 
                           padx=8, pady=2, font=self._scaled_font(8), cursor="hand2")
            btn.pack(side="left", padx=3)
        
        # Row 2: Docs, Report Bug
        links_frame2 = tk.Frame(main_frame, bg=_about_bg)
        links_frame2.pack(pady=(4, 8))
        
        links_row2 = [
            (t('about.documentation'), "https://github.com/Viper-Dude/EliteMining#readme"),
            (t('about.report_bug'), "https://github.com/Viper-Dude/EliteMining/issues/new"),
            (t('about.patch_notes'), f"https://github.com/Viper-Dude/EliteMining/blob/main/docs/patchnotes/PATCHNOTES_v{__version__}.md"),
        ]
        
        for label, url in links_row2:
            btn = tk.Button(links_frame2, text=label, 
                           command=lambda u=url: open_link(u),
                           bg=_btn_bg, fg=_btn_fg, activebackground=_btn_active_bg,
                           activeforeground=_btn_active_fg, relief="ridge", bd=1, 
                           padx=8, pady=2, font=self._scaled_font(8), cursor="hand2")
            btn.pack(side="left", padx=3)
        
        # Separator
        tk.Frame(main_frame, height=1, bg="#444444", width=350).pack(pady=8)
        
        # Credits (compact)
        credits_text = "Credits: EliteVA (Somfic) • Ardent API (Iain Collins) • EDData API (gOOvER) • EDCD/EDDN"
        tk.Label(main_frame, text=credits_text, font=self._scaled_font(8), 
                 fg="#888888", bg=_about_bg, wraplength=380).pack(pady=(0, 10))
        
        # Support/Donate row
        support_frame = tk.Frame(main_frame, bg=_about_bg)
        support_frame.pack(pady=(5, 0))
        
        tk.Label(support_frame, text="☕ " + t('about.donation_text'),
                 font=self._scaled_font(8, "italic"), fg="#aaaaaa", bg=_about_bg,
                 wraplength=380, justify="center").pack(pady=(0, 8))
        
        # PayPal button with logo image
        try:
            from path_utils import get_app_data_dir
            paypal_img_path = os.path.join(get_app_data_dir(), "Images", "paypal.png")
            if os.path.exists(paypal_img_path):
                paypal_img = tk.PhotoImage(file=paypal_img_path)
                # Scale to ~45px width
                if paypal_img.width() > 45:
                    scale = max(1, paypal_img.width() // 45)
                    paypal_img = paypal_img.subsample(scale, scale)
                self._about_dialog_paypal_img = paypal_img  # Keep reference
                paypal_btn = tk.Label(support_frame, image=paypal_img, cursor="hand2", bg=_about_bg)
                paypal_btn.pack()
                paypal_btn.bind("<Button-1>", lambda e: webbrowser.open("https://www.paypal.com/donate/?hosted_button_id=NZQTA4TGPDSC6"))
            else:
                raise FileNotFoundError("PayPal image not found")
        except Exception:
            # Fallback to text button
            paypal_btn = tk.Button(support_frame, text="PayPal", 
                                  command=lambda: webbrowser.open("https://www.paypal.com/donate/?hosted_button_id=NZQTA4TGPDSC6"),
                                  bg="#0070ba", fg="#ffffff", activebackground="#0060aa",
                                  relief="flat", bd=0, padx=8, pady=1, font=self._scaled_font(8), cursor="hand2")
            paypal_btn.pack()
        
        # Close button
        close_btn = tk.Button(main_frame, text=t('common.close'), 
                             command=dialog.destroy,
                             bg=_btn_bg, fg=_btn_fg, activebackground=_btn_active_bg,
                             activeforeground=_btn_active_fg, relief="ridge", bd=1, 
                             padx=20, pady=3, font=self._scaled_font(9), cursor="hand2")
        close_btn.pack(pady=(15, 0))
        
        # Center on parent - IMPORTANT: Always center dialogs on parent window!
        dialog.update_idletasks()
        self._center_dialog_on_parent(dialog)
        dialog.deiconify()  # Show dialog after centering
        dialog.grab_set()  # Grab focus after showing
        
        # Focus dialog
        dialog.focus_set()

    def _center_dialog_on_parent(self, dialog) -> None:
        """Center a dialog window on the main application window.
        
        IMPORTANT: Always use this method when creating popup dialogs to ensure
        consistent positioning across all dialogs in the application.
        
        Usage:
            dialog = tk.Toplevel(self)
            # ... add widgets to dialog ...
            dialog.update_idletasks()  # Required to get accurate dimensions
            self._center_dialog_on_parent(dialog)
        """
        # Force geometry update to get accurate dimensions (idletasks only —
        # a full update() can let the WM briefly paint the withdrawn dialog
        # at its default position before geometry is applied, causing a flash
        # on multi-monitor setups)
        dialog.update_idletasks()
        
        # Get main window position and size
        main_x = self.winfo_x()
        main_y = self.winfo_y()
        main_width = self.winfo_width()
        main_height = self.winfo_height()
        
        # Get dialog size - try reqwidth first, fall back to actual width
        dialog_width = dialog.winfo_reqwidth()
        dialog_height = dialog.winfo_reqheight()
        
        # If reqwidth returned too small, use actual dimensions
        if dialog_width < 50:
            dialog_width = dialog.winfo_width()
        if dialog_height < 50:
            dialog_height = dialog.winfo_height()
        
        # If still too small, use reasonable defaults
        if dialog_width < 50:
            dialog_width = 400
        if dialog_height < 50:
            dialog_height = 300
        
        # Calculate centered position relative to main window
        # DO NOT apply screen bounds - we want it on the same monitor as main window
        x = main_x + (main_width - dialog_width) // 2
        y = main_y + (main_height - dialog_height) // 2
        
        # Apply position with explicit size
        dialog.geometry(f"{dialog_width}x{dialog_height}+{x}+{y}")

    def _show_session_active_dialog(self) -> str:
        """Show a themed dialog when closing with an active mining session.
        
        Returns:
            'yes' - Stop session and save
            'no' - Cancel session (lose data)
            'cancel' - Keep session running (don't close)
        """
        from localization import t
        from config import load_theme
        from icon_utils import get_app_icon_path
        
        result = [None]  # Use list to allow modification in nested function
        
        # Create themed dialog
        dialog = tk.Toplevel(self)
        dialog.withdraw()  # Hide initially to prevent flicker on wrong monitor
        dialog.title(t('dialogs.session_active_title'))
        # dialog.transient(self)  # Disabled - causes focus issues
        try:
            dialog.grab_set()
        except:
            pass
        dialog.resizable(False, False)
        
        # Set app icon
        try:
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                dialog.iconbitmap(icon_path)
            elif icon_path:
                dialog.iconphoto(False, tk.PhotoImage(file=icon_path))
        except Exception:
            pass
        
        # Get theme colors
        theme = load_theme()
        if theme == "elite_orange":
            bg_color = "#0a0a0a"
            fg_color = "#ff8c00"
            fg_bright = "#ffa500"
            btn_bg = "#1a1a1a"
            btn_fg = "#ff8c00"
            warning_color = "#ffcc00"
        else:
            bg_color = "#1e1e1e"
            fg_color = "#e6e6e6"
            fg_bright = "#ffffff"
            btn_bg = "#333333"
            btn_fg = "#ffffff"
            warning_color = "#ffcc00"
        
        dialog.configure(bg=bg_color)
        
        # Main frame
        main_frame = tk.Frame(dialog, bg=bg_color, padx=20, pady=15)
        main_frame.pack(fill="both", expand=True)
        
        # Warning icon and message row
        msg_frame = tk.Frame(main_frame, bg=bg_color)
        msg_frame.pack(fill="x", pady=(0, 15))
        
        # Warning icon (using text emoji)
        tk.Label(
            msg_frame,
            text="⚠️",
            font=self._scaled_font(24),
            bg=bg_color,
            fg=warning_color
        ).pack(side="left", padx=(0, 15))
        
        # Message text
        msg_text_frame = tk.Frame(msg_frame, bg=bg_color)
        msg_text_frame.pack(side="left", fill="x", expand=True)
        
        tk.Label(
            msg_text_frame,
            text=t('dialogs.session_active_message'),
            font=self._scaled_font(11, "bold"),
            bg=bg_color,
            fg=fg_bright
        ).pack(anchor="w")
        
        # Options list
        options_frame = tk.Frame(main_frame, bg=bg_color)
        options_frame.pack(fill="x", pady=(0, 15))
        
        options = [
            (f"• {t('dialogs.yes')} = {t('dialogs.session_active_yes')}", fg_color),
            (f"• {t('dialogs.no')} = {t('dialogs.session_active_no')}", fg_color),
            (f"• {t('dialogs.cancel')} = {t('dialogs.session_active_cancel')}", fg_color),
        ]
        
        for opt_text, opt_color in options:
            tk.Label(
                options_frame,
                text=opt_text,
                font=self._scaled_font(9),
                bg=bg_color,
                fg=opt_color
            ).pack(anchor="w", pady=1)
        
        # Button frame
        btn_frame = tk.Frame(main_frame, bg=bg_color)
        btn_frame.pack(fill="x")
        
        def on_yes():
            result[0] = "yes"
            dialog.destroy()
        
        def on_no():
            result[0] = "no"
            dialog.destroy()
        
        def on_cancel():
            result[0] = "cancel"
            dialog.destroy()
        
        # Buttons with consistent styling
        btn_style = {
            "font": ("Segoe UI", 9),
            "width": 10,
            "relief": "flat",
            "cursor": "hand2",
            "bg": btn_bg,
            "fg": btn_fg,
            "activebackground": fg_color,
            "activeforeground": bg_color,
        }
        
        yes_btn = tk.Button(btn_frame, text=t('dialogs.yes'), command=on_yes, **btn_style)
        yes_btn.pack(side="left", padx=(0, 10))
        
        no_btn = tk.Button(btn_frame, text=t('dialogs.no'), command=on_no, **btn_style)
        no_btn.pack(side="left", padx=(0, 10))
        
        cancel_btn = tk.Button(btn_frame, text=t('dialogs.cancel'), command=on_cancel, **btn_style)
        cancel_btn.pack(side="left")
        
        # Handle window close button (X)
        dialog.protocol("WM_DELETE_WINDOW", on_cancel)
        
        # Bind keyboard
        dialog.bind("<Escape>", lambda e: on_cancel())
        
        # Center dialog on main window
        dialog.update_idletasks()
        dialog_width = dialog.winfo_width()
        dialog_height = dialog.winfo_height()
        main_x = self.winfo_x()
        main_y = self.winfo_y()
        main_width = self.winfo_width()
        main_height = self.winfo_height()
        
        x = main_x + (main_width - dialog_width) // 2
        y = main_y + (main_height - dialog_height) // 2
        dialog.geometry(f"+{x}+{y}")
        
        # Show dialog now that it's centered
        dialog.deiconify()
        
        # Force dialog to stay on top and have focus
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()
        
        # Focus yes button
        yes_btn.focus_set()
        
        # Keep dialog on top while open
        def keep_on_top():
            try:
                if dialog.winfo_exists():
                    dialog.lift()
                    dialog.after(100, keep_on_top)
            except:
                pass
        dialog.after(100, keep_on_top)
        
        # Wait for dialog to close
        dialog.wait_window()
        
        return result[0] if result[0] else "cancel"

    def _show_unsaved_ship_preset_dialog(self, title=None, message=None) -> str:
        """Show a themed dialog when closing with unsaved ship preset changes.

        title/message default to the ship preset texts; pass others to reuse it for announcement presets.

        Returns:
            'yes' - Save changes
            'no' - Discard changes
            'cancel' - Keep app open (don't close)
        """
        from localization import t
        from icon_utils import get_app_icon_path

        result = [None]  # Use list to allow modification in nested function

        # Create themed dialog
        dialog = tk.Toplevel(self)
        dialog.withdraw()  # Hide initially to prevent flicker on wrong monitor
        dialog.title(title or t('dialogs.unsaved_preset_title'))
        # dialog.transient(self)  # Disabled - causes focus issues
        try:
            dialog.grab_set()
        except:
            pass
        dialog.resizable(False, False)

        # Set app icon
        try:
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                dialog.iconbitmap(icon_path)
            elif icon_path:
                dialog.iconphoto(False, tk.PhotoImage(file=icon_path))
        except Exception:
            pass

        # Get theme colors
        theme = self.current_theme
        if theme == "elite_orange":
            bg_color = "#0a0a0a"
            fg_color = "#ff8c00"
            fg_bright = "#ffa500"
            btn_bg = "#1a1a1a"
            btn_fg = "#ff8c00"
            warning_color = "#ffcc00"
        else:
            bg_color = "#1e1e1e"
            fg_color = "#e6e6e6"
            fg_bright = "#ffffff"
            btn_bg = "#333333"
            btn_fg = "#ffffff"
            warning_color = "#ffcc00"

        dialog.configure(bg=bg_color)

        # Main frame
        main_frame = tk.Frame(dialog, bg=bg_color, padx=20, pady=15)
        main_frame.pack(fill="both", expand=True)

        # Warning icon and message row
        msg_frame = tk.Frame(main_frame, bg=bg_color)
        msg_frame.pack(fill="x", pady=(0, 15))

        # Warning icon (using text emoji)
        tk.Label(
            msg_frame,
            text="⚠️",
            font=self._scaled_font(24),
            bg=bg_color,
            fg=warning_color
        ).pack(side="left", padx=(0, 15))

        # Message text
        msg_text_frame = tk.Frame(msg_frame, bg=bg_color)
        msg_text_frame.pack(side="left", fill="x", expand=True)

        tk.Label(
            msg_text_frame,
            text=message or t('dialogs.unsaved_preset_message').format(name=self._active_ship_preset_name),
            font=self._scaled_font(11, "bold"),
            bg=bg_color,
            fg=fg_bright,
            wraplength=320,
            justify="left"
        ).pack(anchor="w")

        # Options list
        options_frame = tk.Frame(main_frame, bg=bg_color)
        options_frame.pack(fill="x", pady=(0, 15))

        options = [
            (f"• {t('dialogs.yes')} = {t('dialogs.unsaved_preset_yes')}", fg_color),
            (f"• {t('dialogs.no')} = {t('dialogs.unsaved_preset_no')}", fg_color),
            (f"• {t('dialogs.cancel')} = {t('dialogs.unsaved_preset_cancel')}", fg_color),
        ]

        for opt_text, opt_color in options:
            tk.Label(
                options_frame,
                text=opt_text,
                font=self._scaled_font(9),
                bg=bg_color,
                fg=opt_color
            ).pack(anchor="w", pady=1)

        # Button frame
        btn_frame = tk.Frame(main_frame, bg=bg_color)
        btn_frame.pack(fill="x")

        def on_yes():
            result[0] = "yes"
            dialog.destroy()

        def on_no():
            result[0] = "no"
            dialog.destroy()

        def on_cancel():
            result[0] = "cancel"
            dialog.destroy()

        # Buttons with consistent styling
        btn_style = {
            "font": ("Segoe UI", 9),
            "width": 10,
            "relief": "flat",
            "cursor": "hand2",
            "bg": btn_bg,
            "fg": btn_fg,
            "activebackground": fg_color,
            "activeforeground": bg_color,
        }

        yes_btn = tk.Button(btn_frame, text=t('dialogs.yes'), command=on_yes, **btn_style)
        yes_btn.pack(side="left", padx=(0, 10))

        no_btn = tk.Button(btn_frame, text=t('dialogs.no'), command=on_no, **btn_style)
        no_btn.pack(side="left", padx=(0, 10))

        cancel_btn = tk.Button(btn_frame, text=t('dialogs.cancel'), command=on_cancel, **btn_style)
        cancel_btn.pack(side="left")

        # Handle window close button (X)
        dialog.protocol("WM_DELETE_WINDOW", on_cancel)

        # Bind keyboard
        dialog.bind("<Escape>", lambda e: on_cancel())

        # Center dialog on main window
        dialog.update_idletasks()
        dialog_width = dialog.winfo_width()
        dialog_height = dialog.winfo_height()
        main_x = self.winfo_x()
        main_y = self.winfo_y()
        main_width = self.winfo_width()
        main_height = self.winfo_height()

        x = main_x + (main_width - dialog_width) // 2
        y = main_y + (main_height - dialog_height) // 2
        dialog.geometry(f"+{x}+{y}")

        # Show dialog now that it's centered
        dialog.deiconify()

        # Force dialog to stay on top and have focus
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()

        # Focus yes button
        yes_btn.focus_set()

        # Keep dialog on top while open
        def keep_on_top():
            try:
                if dialog.winfo_exists():
                    dialog.lift()
                    dialog.after(100, keep_on_top)
            except:
                pass
        dialog.after(100, keep_on_top)

        # Wait for dialog to close
        dialog.wait_window()

        return result[0] if result[0] else "cancel"

    def _confirm_unsaved_presets(self) -> bool:
        """Ask about unsaved ship and announcement preset changes. Returns False if the user cancels."""
        if self._ship_is_preset_modified():
            result = self._show_unsaved_ship_preset_dialog()
            if result == "yes":
                self._write_preset_file(self._active_ship_preset_name)
            elif result != "no":
                return False
        if self._ann_is_preset_modified():
            num = self._active_preset_num
            names = self.prospector_panel._load_cfg().get('preset_names', {})
            name = names.get(str(num), t('settings.preset_button').format(num=num))
            result = self._show_unsaved_ship_preset_dialog(
                title=t('dialogs.unsaved_ann_preset_title'),
                message=t('dialogs.unsaved_ann_preset_message').format(name=name))
            if result == "yes":
                self._ann_save_preset(num)
            elif result != "no":
                return False
        return True
