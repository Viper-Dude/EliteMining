"""Mining session lifecycle: start, auto start/end and prompt-on-full toggles, cargo-full idle check
and prompt, comment dialogs, stop, pause/resume and cancel (moved from prospector_panel.py).
Mixed into ProspectorPanel."""

import datetime as dt
import logging
import os

import asteroid_log
from app_utils import get_app_icon_path
from config import scaled_font

try:
    from localization import t
except Exception:
    def t(key, **kwargs):
        return key

# Same availability check as prospector_panel.py
try:
    import mining_charts  # noqa: F401
    CHARTS_AVAILABLE = True
except ImportError:
    CHARTS_AVAILABLE = False

log = logging.getLogger("prospector_panel")

# Short enough to appear before a typical supercruise exit, which triggers Auto-end
CARGO_FULL_IDLE_SECS = 15


def _extract_location_display(*args, **kwargs):
    # Shared with the journal handler in prospector_panel.py, which imports this module first.
    from prospector_panel import _extract_location_display as extract
    return extract(*args, **kwargs)


class SessionLifecycleMixin:
    def _session_start(self) -> None:
        if self.session_active:
            return
        if not self.last_body and not self.session_body.get():
            self._read_initial_location_from_journal()
        current_system = self._get_current_system()
        if current_system and not self.session_system.get():
            self.session_system.set(current_system)
        if self.last_body and not self.session_body.get():
            body_display = _extract_location_display(
                self.last_body, 
                self.last_body_type, 
                self.last_station_name, 
                self.last_carrier_name,
                current_system or self.session_system.get() or ""
            )
            self.session_body.set(body_display)
        
        # Update ship info display at session start
        self._update_ship_info_display()
        
        # Capture ship name for session report
        self.session_ship_name = ""
        if self.main_app and hasattr(self.main_app, 'cargo_monitor'):
            self.session_ship_name = self.main_app.cargo_monitor.get_ship_info_string()
            print(f"[DEBUG] Session ship name captured: '{self.session_ship_name}'")

        self.session_active = True
        self.session_paused = False
        self.session_start = dt.datetime.utcnow()
        self.session_pause_started = None
        self.session_paused_seconds = 0.0
        self.session_totals = {}
        self._session_prospector_launches = getattr(self, '_pending_prospector_launches', 0)
        self._pending_prospector_launches = 0
        self.session_elapsed.set("00:00:00")

        # Immediately show cargo text overlay if "only during session" is enabled
        # (don't wait up to 2s for the next periodic cycle)
        if self.main_app and hasattr(self.main_app, 'cargo_text_overlay'):
            try:
                overlay = self.main_app.cargo_text_overlay
                if overlay.overlay_enabled and getattr(self.main_app, 'text_overlay_enabled', None) and self.main_app.text_overlay_enabled.get():
                    overlay._session_hidden = False
                    overlay.update_cargo(self.main_app.cargo_monitor)
            except Exception:
                log.exception("[OVERLAY] cargo overlay start-of-session refresh failed")

        # Also clear the announcement overlay's session gate now rather than on the next 2 s cycle
        if self.main_app and hasattr(self.main_app, 'text_overlay'):
            try:
                self.main_app.text_overlay._session_hidden = False
            except Exception:
                log.exception("[OVERLAY] resetting text overlay hide flags failed")
        self.live_tph_var.set("")
        self.session_screenshots = []  # Initialize screenshots list for this session
        self.session_yield_data = {}  # Track yield data during session {material: [percentages]}
        self.session_location_captured_from_mining = False  # Flag to update location on first material collected
        self.session_mining_system = ""
        self.session_mining_body = ""  # Reset preserved mining location for new session
        
        # Reset and start mining statistics for new session
        self.session_analytics.start_session()
        self._refresh_statistics_display()
        
        # Clear prospector reports for clean session-specific yield calculation
        self._clear_prospector_reports()
        
        # Start cargo tracking for material breakdown
        if self.main_app and hasattr(self.main_app, 'cargo_monitor'):
            self.main_app.cargo_monitor.start_session_tracking()
            # Reset engineering materials counter for new session
            if hasattr(self.main_app.cargo_monitor, 'reset_materials'):
                self.main_app.cargo_monitor.reset_materials()

        self.start_btn.config(state="disabled")
        self.pause_resume_btn.config(state="normal", text=t('mining_session.pause'))
        self.stop_btn.config(state="normal")
        self.cancel_btn.config(state="normal")
        self._set_status("Mining session started.")

    def _on_auto_start_checkbox_toggle(self) -> None:
        """Called when auto-start checkbox in Mining Analytics tab is toggled"""
        import traceback
        print(f"[DEBUG] _on_auto_start_checkbox_toggle called!")
        print(f"[DEBUG] Stack trace:")
        traceback.print_stack()
        
        enabled = bool(self.auto_start_var.get())
        self.auto_start_on_prospector = enabled
        
        # Save to toggle file
        try:
            auto_start_file = os.path.join(self.vars_dir, "autoStartSession.txt")
            value_to_write = "1" if enabled else "0"
            print(f"[DEBUG] Saving auto-start to: {auto_start_file}, value: '{value_to_write}'")
            with open(auto_start_file, 'w') as f:
                f.write(value_to_write)
            print(f"[DEBUG] Auto-start file saved successfully")
        except Exception as e:
            log.error(f"[DEBUG] Error saving auto-start file: {e}")
            pass
        
        self._set_status(f"Auto-start session on first prospector {'enabled' if enabled else 'disabled'}")

    def _on_auto_end_checkbox_toggle(self) -> None:
        enabled = bool(self.auto_end_var.get())
        self.auto_end_session = enabled
        try:
            with open(os.path.join(self.vars_dir, "autoEndSession.txt"), 'w') as f:
                f.write("1" if enabled else "0")
        except Exception:
            pass
        self._set_status(f"Auto-end session {'enabled' if enabled else 'disabled'}")

    def _on_prompt_on_full_checkbox_toggle(self) -> None:
        """Called when prompt on cargo full checkbox in Mining Analytics tab is toggled"""
        import traceback
        print(f"[DEBUG] _on_prompt_on_full_checkbox_toggle called!")
        print(f"[DEBUG] Stack trace:")
        traceback.print_stack()
        
        enabled = bool(self.prompt_on_full_var.get())
        self.prompt_on_cargo_full = enabled
        
        # Save to toggle file
        try:
            prompt_full_file = os.path.join(self.vars_dir, "promptWhenFull.txt")
            value_to_write = "1" if enabled else "0"
            print(f"[DEBUG] Saving prompt-when-full to: {prompt_full_file}, value: '{value_to_write}'")
            with open(prompt_full_file, 'w') as f:
                f.write(value_to_write)
            print(f"[DEBUG] Prompt-when-full file saved successfully")
        except Exception as e:
            log.error(f"[DEBUG] Error saving prompt-when-full file: {e}")
            pass
        
        self._set_status(f"Prompt when cargo full {'enabled' if enabled else 'disabled'}")

    def _check_cargo_full_idle(self) -> None:
        """Check if cargo is 100% full and has been idle for 1 minute, then prompt to end session"""
        # Only check if feature is enabled and session is active
        if not self.prompt_on_cargo_full or not self.session_active:
            return

        # Get cargo monitor from main app
        if not self.main_app or not hasattr(self.main_app, 'cargo_monitor'):
            return
        
        cargo_monitor = self.main_app.cargo_monitor
        
        # Check if cargo is 100% full
        if cargo_monitor.max_cargo > 0:
            percentage = (cargo_monitor.current_cargo / cargo_monitor.max_cargo * 100)
            current_cargo = cargo_monitor.current_cargo
            
            if percentage >= 100:
                # Cargo is full - check if we have limpets vs minerals
                limpet_cargo = sum(qty for item, qty in cargo_monitor.cargo_items.items() 
                                  if "limpet" in item.lower())
                mineral_cargo = sum(qty for item, qty in cargo_monitor.cargo_items.items() 
                                   if "limpet" not in item.lower())
                
                if limpet_cargo > 0:
                    # We have limpets in cargo - don't prompt for session end
                    print(f"[CARGO FULL] Cargo full but contains {limpet_cargo}t limpets - no prompt needed")
                    return
                
                import time
                current_time = time.time()
                
                # Check if cargo amount changed (player jettisoned something)
                if hasattr(self, '_last_cargo_amount') and self._last_cargo_amount != current_cargo:
                    # Cargo changed - reset tracking
                    print(f"[CARGO FULL] Cargo changed from {self._last_cargo_amount} to {current_cargo}, resetting idle timer...")
                    self.cargo_full_start_time = current_time  # Restart timer
                    self.cargo_full_prompted = False
                    self._last_cargo_amount = current_cargo
                    return
                
                # Store current cargo amount for next check
                self._last_cargo_amount = current_cargo
                
                # Start tracking if not already
                if self.cargo_full_start_time is None:
                    self.cargo_full_start_time = current_time
                    self.cargo_full_prompted = False  # Reset prompt flag
                    print(f"[CARGO FULL] Cargo is 100% full with {mineral_cargo}t minerals - started tracking idle time...")
                    return
                
                # Check if 60 seconds have passed
                elapsed = current_time - self.cargo_full_start_time
                if elapsed >= CARGO_FULL_IDLE_SECS and not self.cargo_full_prompted:
                    # Set prompted flag BEFORE showing dialog to prevent re-entry race condition
                    self.cargo_full_prompted = True
                    # Don't show while another modal is active
                    if not self._dialog_in_progress:
                        self._prompt_end_session_cargo_full()
            else:
                # Cargo not full - reset tracking
                if self.cargo_full_start_time is not None:
                    print("[CARGO FULL] Cargo no longer full, resetting tracking...")
                self.cargo_full_start_time = None
                self.cargo_full_prompted = False
                self._last_cargo_amount = current_cargo

    def _prompt_end_session_cargo_full(self) -> None:
        """Show dialog prompting user to end session when cargo is full and idle"""
        # Guard against concurrent dialogs - prevents race condition freeze
        if self._dialog_in_progress:
            print("[CARGO FULL] Dialog already in progress, skipping prompt")
            return
        
        self._dialog_in_progress = True
        print("[CARGO FULL] Showing cargo full dialog (dialog guard set)")
        
        # Play discreet warning sound
        try:
            import winsound
            # Play Windows notification sound (SystemAsterisk is a gentle sound)
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception as e:
            log.warning(f"[DEBUG] Could not play warning sound: {e}")
        
        # Create a non-modal dialog that doesn't block TTS announcements
        import tkinter as tk
        from tkinter import ttk
        from config import load_theme
        from localization import t
        
        # Load theme colors
        theme = load_theme()
        if theme == "elite_orange":
            bg_color = "#000000"
            fg_color = "#ff8c00"
            btn_bg = "#1a1a1a"
            btn_fg = "#ff9900"
            btn_active_bg = "#2a2a2a"
            btn_active_fg = "#ffcc00"
            yes_btn_bg = "#2a3a1a"  # Darker green tint
            yes_btn_active = "#3a4a2a"
        else:
            bg_color = "#1e1e1e"
            fg_color = "#e0e0e0"
            btn_bg = "#2a3a4a"
            btn_fg = "#e0e0e0"
            btn_active_bg = "#3a4a5a"
            btn_active_fg = "#ffffff"
            yes_btn_bg = "#2a4a2a"
            yes_btn_active = "#3a5a3a"
        
        # Create toplevel window - use main_app as parent to ensure correct monitor
        parent_window = self.main_app if self.main_app else self.winfo_toplevel()
        dialog = tk.Toplevel(parent_window)
        dialog.withdraw()  # CRITICAL: Hide immediately to prevent blinking on wrong monitor
        self._cargo_full_dialog = dialog
        dialog.title(t('tooltips.cargo_full_title'))
        dialog.configure(bg=bg_color)
        dialog.resizable(False, False)
        # Don't use transient - it can cause dialog to hide behind parent
        # dialog.transient(self.winfo_toplevel())
        
        # Set app icon
        try:
            from app_utils import get_app_icon_path
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                dialog.iconbitmap(icon_path)
        except Exception as e:
            print(f"[DEBUG] Could not set dialog icon: {e}")
        
        # Main content frame
        msg_frame = tk.Frame(dialog, bg=bg_color, padx=20, pady=20)
        msg_frame.pack(fill="both", expand=True)
        
        # Message text with localization
        msg_line1 = t('tooltips.cargo_full_message').format(percent=100, seconds=CARGO_FULL_IDLE_SECS)
        msg_line2 = "\n" + t('tooltips.cargo_full_question')
        msg_line3 = "\n\n" + t('tooltips.cargo_full_warning')
        msg = msg_line1 + msg_line2 + msg_line3
        
        tk.Label(msg_frame, text=msg, bg=bg_color, fg=fg_color,
                font=scaled_font(10), justify="left", wraplength=400).pack()
        
        # Buttons frame
        btn_frame = tk.Frame(dialog, bg=bg_color)
        btn_frame.pack(pady=(0, 20))
        
        def on_yes():
            # Clear dialog guard FIRST before any other operations
            self._dialog_in_progress = False
            print("[CARGO FULL] User chose Yes - dialog guard cleared")
            # Release grab before destroying to prevent orphaned grab state
            try:
                dialog.grab_release()
            except:
                pass
            dialog.destroy()
            self._session_stop()
            self._set_status("Session ended (cargo full)")
        
        def on_no():
            # Clear dialog guard
            self._dialog_in_progress = False
            print("[CARGO FULL] User chose No - dialog guard cleared")
            # Release grab before destroying to prevent orphaned grab state
            try:
                dialog.grab_release()
            except:
                pass
            dialog.destroy()
        
        # Yes button
        tk.Button(btn_frame, text=t('tooltips.cargo_full_yes'), command=on_yes,
                 bg=yes_btn_bg, fg=btn_fg, font=scaled_font(9, "bold"),
                 padx=20, pady=8, cursor="hand2", relief="raised", bd=2,
                 activebackground=yes_btn_active, activeforeground=btn_active_fg).pack(side="left", padx=5)
        
        # No button  
        tk.Button(btn_frame, text=t('tooltips.cargo_full_no'), command=on_no,
                 bg=btn_bg, fg=btn_fg, font=scaled_font(9),
                 padx=20, pady=8, cursor="hand2", relief="raised", bd=2,
                 activebackground=btn_active_bg, activeforeground=btn_active_fg).pack(side="left", padx=5)
        
        # Handle dialog close (X button) - same as No
        dialog.protocol("WM_DELETE_WINDOW", on_no)
        
        # Center dialog on parent window (CRITICAL per DIALOG_GUIDELINES.md)
        dialog.update_idletasks()
        if self.main_app and hasattr(self.main_app, '_center_dialog_on_parent'):
            self.main_app._center_dialog_on_parent(dialog)
        else:
            # Fallback centering if main_app not available
            dialog_width = dialog.winfo_reqwidth()
            dialog_height = dialog.winfo_reqheight()
            if dialog_width < 50:
                dialog_width = 450
            if dialog_height < 50:
                dialog_height = 250
            
            try:
                # Use parent_window for centering (same as toplevel parent)
                parent_x = parent_window.winfo_x()
                parent_y = parent_window.winfo_y()
                parent_width = parent_window.winfo_width()
                parent_height = parent_window.winfo_height()
                
                x = parent_x + (parent_width - dialog_width) // 2
                y = parent_y + (parent_height - dialog_height) // 2
                dialog.geometry(f"{dialog_width}x{dialog_height}+{x}+{y}")
            except:
                # Final fallback
                screen_width = dialog.winfo_screenwidth()
                screen_height = dialog.winfo_screenheight()
                x = (screen_width - dialog_width) // 2
                y = (screen_height - dialog_height) // 2
                dialog.geometry(f"{dialog_width}x{dialog_height}+{x}+{y}")
        
        # Show dialog after centering (prevents blinking on wrong monitor)
        dialog.deiconify()
        
        # Set focus and modal behavior
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()
        try:
            dialog.grab_set()
        except:
            pass  # grab_set can fail if another grab is active
        
        # Keep dialog on top during wait
        def keep_on_top():
            try:
                if dialog.winfo_exists():
                    dialog.lift()
                    dialog.after(100, keep_on_top)
            except:
                pass
        dialog.after(100, keep_on_top)

    def _show_comment_dialog(self) -> str:
        """Show dialog to get session comment from user"""
        comment = self._show_custom_comment_dialog(
            t('dialogs.session_comment_title'),
            t('dialogs.session_comment_add'),
            "",
            use_textbox=True
        )
        return comment or ""

    def _show_custom_comment_dialog(self, title: str, prompt: str, initial_value: str = "", use_textbox: bool = False) -> str:
        """Show custom comment dialog with app logo"""
        import tkinter as tk
        from tkinter import ttk
        import os

        # Use main_app as parent to ensure dialog appears on correct monitor
        parent_window = self.main_app if self.main_app else self.winfo_toplevel()
        dialog = tk.Toplevel(parent_window)
        dialog.withdraw()  # Hide immediately to prevent blinking on wrong monitor
        dialog.title(title)
        dialog.resizable(False, False)
        from config import load_theme
        from ui.theme import get_theme_colors
        from ui.dialogs import center_window
        colors = get_theme_colors(load_theme())
        dialog.configure(bg=colors['bg'])
        
        # Set app icon
        try:
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                dialog.iconbitmap(icon_path)
            elif icon_path and icon_path.endswith('.png'):
                dialog.iconphoto(False, tk.PhotoImage(file=icon_path))
        except:
            pass  # Continue without icon if there's an issue
        
        result = [None]  # Use list to store result for closure
        
        # Create dialog content
        main_frame = tk.Frame(dialog, bg=colors['bg'])
        main_frame.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Prompt label
        prompt_label = tk.Label(main_frame, text=prompt, fg=colors['fg'], bg=colors['bg'])
        prompt_label.pack(pady=(0, 10))
        
        # Entry field - multi-line textbox or single-line entry
        if use_textbox:
            entry_field = tk.Text(main_frame, width=48, height=4, bg=colors['tree_bg'], fg=colors['fg'],
                                  insertbackground=colors['fg'])
            entry_field.pack(pady=(0, 10), fill="x")
            if initial_value:
                entry_field.insert("1.0", initial_value)
            entry_field.focus_set()
            entry_field.mark_set("insert", "end")
        else:
            entry_var = tk.StringVar(value=initial_value)
            entry_field = ttk.Entry(main_frame, textvariable=entry_var, width=50)
            entry_field.pack(pady=(0, 10), fill="x")
            entry_field.focus_set()
            entry_field.select_range(0, tk.END)

        # Button frame
        button_frame = tk.Frame(main_frame, bg=colors['bg'])
        button_frame.pack(fill="x")

        def on_ok():
            if use_textbox:
                result[0] = entry_field.get("1.0", "end-1c").strip()
            else:
                result[0] = entry_var.get()
            dialog.destroy()
        
        def on_cancel():
            result[0] = None
            dialog.destroy()
        
        # OK button
        ok_button = tk.Button(button_frame, text=t('common.ok'), command=on_ok,
                             bg=colors['btn_bg'], fg=colors['btn_fg'],
                             activebackground=colors['btn_bg_hover'], activeforeground=colors['btn_fg'],
                             relief="solid", bd=1, width=10)
        ok_button.pack(side="right", padx=(5, 0))
        
        # Cancel button
        cancel_button = tk.Button(button_frame, text=t('common.cancel'), command=on_cancel,
                                 bg=colors['btn_bg'], fg=colors['btn_fg'],
                                 activebackground=colors['btn_bg_hover'], activeforeground=colors['btn_fg'],
                                 relief="solid", bd=1, width=10)
        cancel_button.pack(side="right")
        
        # Bind Enter and Escape keys
        def on_enter(event):
            on_ok()
        
        def on_escape(event):
            on_cancel()
        
        dialog.bind('<Return>', on_enter)
        dialog.bind('<Escape>', on_escape)
        if use_textbox:
            # Let Enter insert a newline in the textbox instead of submitting
            entry_field.bind('<Return>', lambda event: "break")
        else:
            entry_field.bind('<Return>', on_enter)
        
        # Keep dialog on top while open
        def keep_on_top():
            try:
                if dialog.winfo_exists():
                    dialog.lift()
                    dialog.after(100, keep_on_top)
            except:
                pass
        center_window(dialog, parent_window)
        dialog.deiconify()
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()
        try:
            dialog.grab_set()
        except Exception:
            pass
        dialog.after(100, keep_on_top)
        
        # Wait for dialog to close
        dialog.wait_window()
        
        return result[0]  # Return None if cancelled, actual value if OK

    def _session_stop(self, silent: bool = False) -> None:
        from ui.dialogs import centered_yesno_dialog
        if not self.session_active or not self.session_start:
            return

        if silent:
            stale_dialog = getattr(self, '_cargo_full_dialog', None)
            if stale_dialog is not None:
                try:
                    stale_dialog.grab_release()
                    stale_dialog.destroy()
                except Exception:
                    pass
                self._cargo_full_dialog = None
                self._dialog_in_progress = False
            cm = getattr(self.main_app, 'cargo_monitor', None)
            live = cm.get_live_session_materials() if cm and hasattr(cm, 'get_live_session_materials') else {}
            if sum(live.values()) < 1:
                self._session_cancel()
                return

        # Ask about refinery materials first so Cancel can return to the running session untouched
        add_refinery = False
        if not silent and self.main_app and hasattr(self.main_app, 'cargo_monitor'):
            add_refinery = centered_yesno_dialog(
                self.main_app,
                t('dialogs.refinery_materials_title'),
                t('dialogs.refinery_materials_question'),
                allow_cancel=True
            )
            if add_refinery is None:
                return

        # Handle paused session - resume calculations
        if self.session_paused and self.session_pause_started:
            import datetime as dt
            self.session_paused_seconds += (dt.datetime.utcnow() - self.session_pause_started).total_seconds()
            self.session_paused = False
            self.session_pause_started = None

        active_seconds = self._active_seconds()
        active_hours = max(active_seconds / 3600.0, 1e-9)

        # Save TPH and tons for each material before ending session
        self.last_session_data = {}
        if (self.main_app and hasattr(self.main_app, 'cargo_monitor') and 
            hasattr(self.main_app.cargo_monitor, 'get_live_session_materials')):
            live_materials = self.main_app.cargo_monitor.get_live_session_materials()
            for material, tons in live_materials.items():
                if tons > 0:
                    self.last_session_data[material] = {
                        'tons': tons,
                        'tph': tons / active_hours if active_hours > 0 else 0
                    }

        self.session_active = False
        
        # Reset cargo full tracking
        self.cargo_full_start_time = None
        self.cargo_full_prompted = False
        if hasattr(self, '_last_cargo_amount'):
            delattr(self, '_last_cargo_amount')
        
        # Stop mining analytics
        self.session_analytics.stop_session()
        
        # Wrap dialog section in try-except to ensure button states are always restored
        cargo_session_data = None
        session_comment = ""
        
        # Set dialog guard to prevent cargo full dialog from triggering during session end
        self._dialog_in_progress = True
        print("[SESSION STOP] Dialog guard set - preventing concurrent dialogs")
        
        try:
            # Add refinery materials BEFORE ending session tracking
            from tkinter import messagebox
            parent_window = self.main_app if self.main_app else self.winfo_toplevel()

            if add_refinery:
                try:
                    # Import here to avoid circular import
                    from ui.refinery_dialog import RefineryDialog
                    dialog = RefineryDialog(
                        parent=parent_window,
                        cargo_monitor=self.main_app.cargo_monitor,
                        current_cargo_items=self.main_app.cargo_monitor.cargo_items.copy()
                    )
                    refinery_result = dialog.show()
                    
                    if refinery_result:  # User added refinery contents
                        # Store refinery materials in cargo monitor for session tracking
                        if not hasattr(self.main_app.cargo_monitor, 'refinery_contents'):
                            self.main_app.cargo_monitor.refinery_contents = {}
                        for material_name, quantity in refinery_result.items():
                            if material_name in self.main_app.cargo_monitor.refinery_contents:
                                self.main_app.cargo_monitor.refinery_contents[material_name] += quantity
                            else:
                                self.main_app.cargo_monitor.refinery_contents[material_name] = quantity
                        
                        # DON'T add to cargo_items - refinery materials are tracked separately
                        # This prevents double-counting in end_session_tracking()
                        
                        # Trigger update callback to refresh integrated cargo display
                        if self.main_app.cargo_monitor.update_callback:
                            self.main_app.cargo_monitor.update_callback()
                        
                        print(f"Added refinery materials before session end: {refinery_result}")
                        
                except Exception as e:
                    log.error(f"Error showing refinery dialog: {e}")
            
            # Get cargo tracking data for material breakdown (NOW with refinery materials included)
            if self.main_app and hasattr(self.main_app, 'cargo_monitor'):
                cargo_session_data = self.main_app.cargo_monitor.end_session_tracking()
            if cargo_session_data is not None:
                # Cargo tracking measures clock time incl. pauses; every saved rate uses active time
                cargo_session_data['session_duration'] = active_seconds
                # The hold's limpet count also moves with collectors and restocking
                launches = getattr(self, '_session_prospector_launches', 0)
                if launches > 0:
                    cargo_session_data['prospectors_used'] = launches

            # Ask if user wants to add a comment
            # Use main_app as parent to ensure dialog appears on correct monitor
            main_parent = self.main_app if self.main_app else self.winfo_toplevel()
            if silent or (cargo_session_data and cargo_session_data.get('total_tons_mined', 0) <= 0):
                pass
            elif centered_yesno_dialog(
                main_parent,
                t('dialogs.session_comment_title'),
                t('dialogs.session_comment_question')
            ):
                session_comment = self._show_comment_dialog()
            
            # NOTE: session_totals from MiningRefined events is NOT used for totals
            # We use cargo_session_data which compares actual cargo at end vs start
            # This ensures ejected materials don't count - only what you bring home matters
        
        except Exception as e:
            log.error(f"Error during session end dialogs: {e}")
            import traceback
            traceback.print_exc()
        
        finally:
            # ALWAYS clear dialog guard, even if there was an error
            self._dialog_in_progress = False
            print("[SESSION STOP] Dialog guard cleared in finally block")
        
        # ALWAYS restore button states, even if there was an error above
        self._set_status("Session ended.")
        
        self.start_btn.config(state="normal")
        self.pause_resume_btn.config(state="disabled", text=t('mining_session.pause'))
        self.stop_btn.config(state="disabled")
        self.cancel_btn.config(state="disabled")

        # Session summary (removed yield table functionality)
        lines = []
        # Calculate actual mined tons from CARGO data only (not MiningRefined events)
        # This ensures ejected materials don't count - only what you bring home matters
        
        if cargo_session_data and 'total_tons_mined' in cargo_session_data:
            total_tons = cargo_session_data['total_tons_mined']
            print(f"[SESSION] Total tons from cargo: {total_tons}t (cargo-based)")
        else:
            # Fallback if cargo tracking wasn't available
            total_tons = 0.0
            log.warning(f"[SESSION] Warning: No cargo_session_data available, total_tons = 0")

        # Generate lines using actual mined materials from cargo data
        if cargo_session_data and 'materials_mined' in cargo_session_data:
            materials_mined = cargo_session_data['materials_mined']
            for mat in sorted(materials_mined.keys(), key=str.casefold):
                tons = materials_mined[mat]
                tph = tons / active_hours
                lines.append(f"{mat} {tons:.0f}t ({tph:.2f} t/hr)")
        else:
            # No cargo data available - empty session
            log.warning(f"[SESSION] Warning: No materials_mined in cargo data")

        if cargo_session_data and total_tons <= 0:
            self._set_status("Session ended with nothing mined; no report saved.")
            self._set_pending_ring_finder_switch()
            return

        sysname = self.session_mining_system or self.session_system.get().strip() or self.last_system or "Unknown System"
        # Keep the mining system and body paired when the current location changes.
        body = self.session_mining_body or self.session_body.get().strip() or self.last_body or "Unknown Body"
        body = self._resolve_session_ring(sysname, body)
        self.session_mining_system, self.session_mining_body = sysname, body
        h, rem = divmod(int(active_seconds), 3600)
        elapsed_txt = f"{h:02d}:{rem // 60:02d}:{rem % 60:02d}"

        session_type_suffix = " (Single Session)"

        # Build header line with session type and ship line (ship name will be parsed from TXT for Reports tab)
        header = f"Session: {sysname} — {body} — {elapsed_txt} — Total {total_tons:.0f}t{session_type_suffix}"
        
        # Add ship name on second line if available
        ship_line = ""
        if hasattr(self, 'session_ship_name') and self.session_ship_name:
            ship_line = f"\nShip: {self.session_ship_name}"
            print(f"[DEBUG] Adding ship line to TXT: '{ship_line}'")
        else:
            print(f"[DEBUG] No ship name available. Has attr: {hasattr(self, 'session_ship_name')}, Value: {getattr(self, 'session_ship_name', 'N/A')}")
        
        # Build complete text with materials
        materials_text = "; ".join(lines) if lines else "No refined materials."
        file_text = header + ship_line + " | " + materials_text
        print(f"[DEBUG] Final TXT file_text: {file_text[:200]}...")
        self._write_var_text("miningSessionSummary", file_text)
        self._set_status("Mining session stopped and summary written.")

        # Save report file and auto-open it
        try:
            overall_tph = total_tons / active_hours if active_hours > 0 else 0.0
            
            # Generate timestamp for consistent naming between report and graphs
            import datetime as dt
            session_timestamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            
            report_path = self._save_session_report_with_timestamp(header, lines, overall_tph, cargo_session_data, session_comment, session_timestamp, active_minutes=active_hours * 60.0)
            
            # Update CSV index with new session data (pass timestamp for consistency)
            while (not self._update_csv_with_session(sysname, body, elapsed_txt, total_tons, overall_tph,
                                                     cargo_session_data, session_comment, session_timestamp)
                   and not silent
                   and centered_yesno_dialog(self.main_app if self.main_app else self.winfo_toplevel(),
                                             t('dialogs.index_save_failed_title'),
                                             t('dialogs.index_save_failed'))):
                pass
            asteroid_log.queue_link_session(session_timestamp, sysname, body,
                                            self.session_start, dt.datetime.utcnow())
            
            # Auto-save graphs if data exists
            if CHARTS_AVAILABLE and self.charts_panel:
                try:
                    self.charts_panel.auto_save_graphs(
                        session_system=sysname, 
                        session_body=body,
                        session_timestamp=session_timestamp
                    )
                except Exception as graph_error:
                    log.warning(f"Warning: Could not auto-save graphs: {graph_error}")
            
            # Refresh saved-session views once.
            try:
                self._refresh_reports_tab()  # Always refresh the main reports tab
                # Refresh statistics after session completion
                self._refresh_session_statistics()
            except Exception as window_error:
                pass  # Silently handle refresh errors
            
            # Set pending switch to Ring Finder (will trigger on next supercruise/FSD jump)
            self._set_pending_ring_finder_switch()
            
        except Exception as e:
            log.error("Report save/open failed: %s", e)
            messagebox.showerror("Error", f"Report save/open failed: {e}")

    def _toggle_pause_resume(self) -> None:
        """Toggle between pause and resume states"""
        if not self.session_active:
            return
            
        if self.session_paused:
            # Currently paused, so resume
            if self.session_pause_started:
                self.session_paused_seconds += (dt.datetime.utcnow() - self.session_pause_started).total_seconds()
            self.session_paused = False
            self.session_pause_started = None
            self.pause_resume_btn.config(text=t('mining_session.pause'))
            self._set_status("Session resumed.")
        else:
            # Currently running, so pause
            self.session_paused = True
            self.session_pause_started = dt.datetime.utcnow()
            self.pause_resume_btn.config(text=t('mining_session.resume'))
            self._set_status("Session paused.")
            self._blink_resume_btn(True)

    def _blink_resume_btn(self, on: bool) -> None:
        """Blink the RESUME button until the session is resumed, stopped or cancelled"""
        if not (self.session_active and self.session_paused):
            self.pause_resume_btn.config(bg="#5a4a2a", activebackground="#6a5a3a")
            return
        self.pause_resume_btn.config(bg="#d08a00" if on else "#5a4a2a")
        self.after(600, lambda: self._blink_resume_btn(not on))

    def _session_cancel(self) -> None:
        """Cancel the current session without saving any data"""
        if not self.session_active:
            return

        # Reset session state
        self.session_active = False
        self.session_paused = False
        self.session_start = None
        self.session_pause_started = None
        self.session_paused_seconds = 0.0
        self.session_totals = {}
        self.session_elapsed.set("00:00:00")
        self.live_tph_var.set("")

        # Reset button states
        self.start_btn.config(state="normal")
        self.pause_resume_btn.config(state="disabled", text=t('mining_session.pause'))
        self.stop_btn.config(state="disabled")
        self.cancel_btn.config(state="disabled")

        self._set_status("Session cancelled.")
