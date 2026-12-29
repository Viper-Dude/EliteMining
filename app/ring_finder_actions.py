# -*- coding: utf-8 -*-
"""
Hotspots Finder results actions: right-click and density menus, CSV export, copy,
open Inara/EDSM/Spansh, find sell station and the mineral picker. Mixed into
RingFinder (ring_finder.py).
"""
import logging
import os
import tkinter as tk
from tkinter import ttk
from typing import List, Optional

from app_utils import can_plot_in_game
from column_visibility_helper import displayed_column
from core.constants import MENU_COLORS
from ui.themed_checkbox import ThemedCheckbutton

try:
    from localization import t
except Exception:
    def t(key, **kwargs):
        return key

# Same logger name as ring_finder.py so log lines keep their source
log = logging.getLogger('ring_finder')


class RingFinderActionsMixin:
    def _create_context_menu(self):
        """Create the right-click context menu for results"""
        # Get theme-aware menu colors
        from config import load_theme
        current_theme = load_theme()
        if current_theme == "elite_orange":
            menu_bg = "#1e1e1e"
            menu_fg = "#ff8c00"
            menu_active_bg = "#ff6600"
            menu_active_fg = "#000000"
        else:
            menu_bg = MENU_COLORS["bg"]
            menu_fg = MENU_COLORS["fg"]
            menu_active_bg = MENU_COLORS["activebackground"]
            menu_active_fg = MENU_COLORS["activeforeground"]
        
        from config import scaled_font
        def _styled_menu(master):
            return tk.Menu(master, tearoff=0,
                           bg=menu_bg, fg=menu_fg,
                           activebackground=menu_active_bg,
                           activeforeground=menu_active_fg,
                           selectcolor=menu_active_bg,
                           font=scaled_font(9))

        self.context_menu = _styled_menu(self.parent)
        self._ctx_idx = {}

        def add(key, label_key, command, menu=None):
            menu = menu or self.context_menu
            menu.add_command(label=t(label_key), command=command)
            self._ctx_idx[key] = (menu, menu.index('end'))

        def add_submenu(label_key, items):
            sub = _styled_menu(self.context_menu)
            for key, label_key_i, command in items:
                add(key, label_key_i, command, sub)
            self.context_menu.add_cascade(label=t(label_key), menu=sub)

        if can_plot_in_game():
            add('plot_in_game', 'context_menu.plot_in_game', None)
        add('plot_route', 'context_menu.plot_route', None)
        add('copy_system', 'context_menu.copy_system', self._copy_system_name)
        add('set_reference', 'context_menu.set_as_reference', self._set_as_reference_system)
        self.context_menu.add_separator()
        add_submenu('context_menu.submenu_market', [
            ('find_sell_station', 'context_menu.find_sell_station', self._find_sell_station),
            ('rank_minerals', 'context_menu.best_minerals_to_mine', self._rank_minerals_for_system),
            ('acquisition', 'context_menu.find_acquisition_targets', self._find_acquisition_targets_for_system),
        ])
        add_submenu('context_menu.submenu_open_in', [
            ('find_in_star_systems', 'tabs.system_finder', self._find_in_star_systems),
            ('open_inara', 'context_menu.open_inara', self._open_inara),
            ('open_edsm', 'context_menu.open_edsm', self._open_edsm),
            ('open_spansh', 'context_menu.open_spansh', self._open_spansh),
        ])
        self.context_menu.add_separator()
        # Kept on the first level for quick use right after selecting rows
        add('save', 'context_menu.save_to_local_database', self._save_to_database)
        add('save_all_new', 'context_menu.save_all_new_to_database', self._save_all_new_to_database)
        add('update_reserve', 'context_menu.update_reserve', self._update_reserve_from_spansh)
        self.context_menu.add_separator()
        add('favourite', 'context_menu.mark_favourite', self._toggle_favourite_selected)
        add('bookmark', 'context_menu.bookmark_location', self._bookmark_selected)
        add('comment', 'context_menu.edit_comment', self._show_comment_dialog)
        self.context_menu.add_separator()
        add('mining_report', 'context_menu.open_mining_report', self._open_mining_report_selected)
        add_submenu('context_menu.submenu_more', [
            ('edit_ring_data', 'context_menu.submenu_edit_ring_data', self._show_edit_ring_data_dialog),
            ('export', 'context_menu.export_results_csv', self._export_results_to_csv),
        ])

    def _ctx_config(self, ref, **options):
        menu, index = ref
        menu.entryconfig(index, **options)

    def _build_density_menu(self, master):
        from config import scaled_font
        menu = tk.Menu(master, tearoff=0,
                       bg=self.context_menu.cget('bg'),
                       fg=self.context_menu.cget('fg'),
                       activebackground=self.context_menu.cget('activebackground'),
                       activeforeground=self.context_menu.cget('activeforeground'),
                       selectcolor=self.context_menu.cget('selectcolor'),
                       font=scaled_font(9))
        for key in self.DENSITY_KEYS:
            menu.add_command(label=self._density_label(key), command=lambda k=key: self._set_density_selected(k))
        menu.add_separator()
        menu.add_command(label=t('ring_finder.density_clear'), command=lambda: self._set_density_selected(''))
        return menu

    def _set_density_selected(self, key):
        selection = self.results_tree.selection()
        if not selection:
            return
        item = selection[0]
        values = self.results_tree.item(item, 'values')
        if not values or len(values) < 4 or not values[2] or not values[3]:
            return
        if self.user_db.set_ring_density(values[2], values[3], key):
            self.results_tree.set(item, "Density", self._density_label(key))
        else:
            self.status_var.set("Failed to save density")

    def _show_context_menu(self, event):
        """Show the context menu when right-clicking on results"""
        try:
            # Click on row - show context menu
            item = self.results_tree.identify_row(event.y)
            if not item:
                # Empty space (no row under cursor) - just offer the export option,
                # since it applies to the whole result set, not a specific row.
                if self.results_tree.get_children():
                    from config import scaled_font
                    empty_menu = tk.Menu(self.parent, tearoff=0,
                                        bg=self.context_menu.cget('bg'),
                                        fg=self.context_menu.cget('fg'),
                                        activebackground=self.context_menu.cget('activebackground'),
                                        activeforeground=self.context_menu.cget('activeforeground'),
                                        selectcolor=self.context_menu.cget('selectcolor'),
                                        font=scaled_font(9))
                    empty_menu.add_command(label=t('context_menu.export_results_csv'), command=self._export_results_to_csv)
                    empty_menu.tk_popup(event.x_root, event.y_root)
                    empty_menu.grab_release()
                return
            if item:
                # Check if item is already in selection (multi-select scenario)
                current_selection = self.results_tree.selection()
                if item not in current_selection:
                    # Single click on new item - select only this item
                    self.results_tree.selection_set(item)
                    self.results_tree.focus(item)
                
                # Get current selection count
                selected_items = self.results_tree.selection()
                selection_count = len(selected_items)
                
                # Check if any selected rows are from Spansh (check Source column)
                has_spansh_rows = False
                has_local_missing_reserve = False
                has_local_with_reserve = False
                has_local_only = False  # Track if any entries are local-only (for Set Reserve option)
                systems_with_missing_reserve = set()

                for sel_item in selected_items:
                    values = self.results_tree.item(sel_item, 'values')
                    if values and len(values) > 12:
                        source = values[12]  # Source column is index 12
                        reserve = values[7] if len(values) > 7 else ""  # Reserve column is index 7
                        system_name = values[2] if len(values) > 2 else ""  # System column

                        # Check for Spansh source (🌐 emoji)
                        if source and '🌐' in str(source):
                            has_spansh_rows = True

                        # Check for Local source (🗄️ emoji)
                        if source and '🗄️' in str(source) and '🌐' not in str(source):
                            # Local only (not Both)
                            has_local_only = True
                            # "-" means Spansh was checked and has no data (don't try again)
                            # "No data" means never checked (eligible for update)
                            # "Pristine", etc. means has data (don't update)
                            if reserve == 'No data' or (not reserve and reserve != '-'):
                                has_local_missing_reserve = True
                                if system_name:
                                    systems_with_missing_reserve.add(system_name)
                            else:
                                has_local_with_reserve = True
                
                # Enable update reserve if any Local rows are missing reserve data
                enable_update_reserve = has_local_missing_reserve
                
                # Debug
                if has_local_missing_reserve or has_local_with_reserve:
                    print(f"[MENU DEBUG] missing={has_local_missing_reserve}, with_reserve={has_local_with_reserve}, enable={enable_update_reserve}")
                
                route_system = self.results_tree.set(item, 'System')

                def plot_route():
                    self.parent.winfo_toplevel().route_tab.plot_to_system(route_system, source_view="ring_finder")

                def plot_in_game():
                    self.parent.winfo_toplevel().route_tab.plot_in_game(route_system)

                if selection_count > 1:
                    # Multi-select mode - show applicable options.
                    # Save is disabled outright in Ring Search mode (see single-select block below).
                    is_ring_search_mode = self.ring_type_only_var.get()
                    spansh_rows_with_hotspots = 0

                    if not is_ring_search_mode:
                        for sel_item in selected_items:
                            values = self.results_tree.item(sel_item, 'values')
                            if values and len(values) > 12:
                                source = values[12]
                                if source and '🌐' in str(source):
                                    spansh_rows_with_hotspots += 1

                    if route_system or spansh_rows_with_hotspots > 0 or enable_update_reserve:
                        from config import scaled_font
                        multi_menu = tk.Menu(self.parent, tearoff=0,
                                           bg=self.context_menu.cget('bg'),
                                           fg=self.context_menu.cget('fg'),
                                           activebackground=self.context_menu.cget('activebackground'),
                                           activeforeground=self.context_menu.cget('activeforeground'),
                                           selectcolor=self.context_menu.cget('selectcolor'),
                                           font=scaled_font(9))

                        if route_system:
                            multi_menu.add_command(label=t('context_menu.plot_route'), command=plot_route)

                        if spansh_rows_with_hotspots > 0:
                            multi_menu.add_command(label=t('context_menu.save_n_entries').format(count=spansh_rows_with_hotspots),
                                                 command=self._save_to_database)

                        if enable_update_reserve:
                            system_count = len(systems_with_missing_reserve)
                            multi_menu.add_command(label=t('context_menu.update_reserve_system' if system_count == 1 else 'context_menu.update_reserve_systems').format(count=system_count),
                                                 command=self._update_reserve_from_spansh)

                        multi_menu.tk_popup(event.x_root, event.y_root)
                        multi_menu.grab_release()
                else:
                    # Single select mode - show full menu
                    # Enable/disable "Find Sell Station" based on mineral selection
                    mineral_display = self._primary_mineral()
                    mineral = self._to_english(mineral_display)
                    is_specific_mineral = not self._is_all_minerals(mineral)
                    sel = self.results_tree.selection()
                    sel_vals = self.results_tree.item(sel[0], 'values') if sel else ()
                    has_row_minerals = len(sel_vals) > 8 and bool(self._parse_materials_from_hotspots(sel_vals[8]))
                    
                    if (is_specific_mineral and len(self.specific_material_combo.selected()) == 1) or has_row_minerals:
                        self._ctx_config(self._ctx_idx['find_sell_station'], state="normal")
                    else:
                        self._ctx_config(self._ctx_idx['find_sell_station'], state="disabled")

                    # Show/hide "Save to Database" option (index 9, after separator) based on Source column.
                    # Both save options are disabled outright in Ring Search mode - that mode is for
                    # locating rings, not for saving hotspot data (results include placeholder "-" rings).
                    is_ring_search_mode = self.ring_type_only_var.get()

                    if has_spansh_rows and not is_ring_search_mode:
                        self._ctx_config(self._ctx_idx['save'], state="normal")
                    else:
                        self._ctx_config(self._ctx_idx['save'], state="disabled")

                    # Show/hide "Save All New to Database" option (index 10) - enabled whenever any
                    # row in the full result set is Spansh-only or Both (not just the selection)
                    has_any_new_spansh_rows = not is_ring_search_mode and self._has_unsaved_spansh_rows()
                    self._ctx_config(self._ctx_idx['save_all_new'], state="normal" if has_any_new_spansh_rows else "disabled")

                    # Show/hide "Update Reserve Level" option (index 12) based on Local source + missing reserve
                    if enable_update_reserve:
                        self._ctx_config(self._ctx_idx['update_reserve'], state="normal")
                    else:
                        self._ctx_config(self._ctx_idx['update_reserve'], state="disabled")

                    # Enable "Open Mining Report" only when a report exists for this row (Last Mined column)
                    has_mining_report = False
                    if selected_items:
                        values = self.results_tree.item(selected_items[0], 'values')
                        if values and len(values) > 14:
                            has_mining_report = bool(values[14])
                    self._ctx_config(self._ctx_idx['mining_report'], state="normal" if has_mining_report else "disabled")

                    # Favourite toggle only applies to rows saved in the local database
                    has_local_row = False
                    is_favourite_row = False
                    if selected_items:
                        values = self.results_tree.item(selected_items[0], 'values')
                        if values and len(values) > 12:
                            source = values[12]
                            if source and '🗄️' in str(source):
                                has_local_row = True
                                is_favourite_row = len(values) > 13 and values[13] == "⭐"

                    self._ctx_config(self._ctx_idx['edit_ring_data'], state="normal" if has_local_row else "disabled")

                    if has_local_row:
                        self._ctx_config(self._ctx_idx['favourite'], state="normal",
                                                       label=t('context_menu.remove_favourite') if is_favourite_row else t('context_menu.mark_favourite'))
                    else:
                        self._ctx_config(self._ctx_idx['favourite'], state="disabled", label=t('context_menu.mark_favourite'))

                    # Edit/Add Comment label depends on whether the row already has a comment
                    has_comment = False
                    if selected_items:
                        values = self.results_tree.item(selected_items[0], 'values')
                        if values and len(values) > 15:
                            has_comment = bool(values[15])
                    self._ctx_config(self._ctx_idx['comment'], label=t('context_menu.edit_comment') if has_comment else t('context_menu.add_comment'))

                    for key, command in (('plot_in_game', plot_in_game), ('plot_route', plot_route)):
                        if key in self._ctx_idx:
                            self._ctx_config(self._ctx_idx[key], command=command,
                                             state="normal" if route_system else "disabled")
                    self.context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            if hasattr(self, 'context_menu'):
                self.context_menu.grab_release()

    def _export_results_to_csv(self):
        """Export all current search results to a CSV file, matching the currently
        visible columns and their display order."""
        from tkinter import filedialog
        import csv

        all_items = self.results_tree.get_children()
        if not all_items:
            return

        display_columns = [c for c in self.results_tree['displaycolumns'] if c != '_spacer']
        if not display_columns:
            return
        headers = [self._cv_clean_heading(self.results_tree.heading(c, 'text')) for c in display_columns]
        all_columns = self.results_tree['columns']
        col_indices = [all_columns.index(c) for c in display_columns]
        source_idx = all_columns.index('Source') if 'Source' in all_columns else None

        def _clean_cell(col_index, value):
            value = str(value)
            if col_index == source_idx:
                has_spansh = '🌐' in value
                has_local = '🗄️' in value
                if has_spansh and has_local:
                    return "Spansh, Local"
                if has_spansh:
                    return "Spansh"
                if has_local:
                    return "Local"
                return value
            # Strip decorative symbols not meaningful outside the treeview UI
            # (e.g. the PowerPlay "no data" hyperlink arrow, favourite star)
            for symbol in ('↗', '⭐'):
                value = value.replace(symbol, '')
            return value.strip()

        import datetime
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
        dest_path = filedialog.asksaveasfilename(
            title=t('context_menu.export_results_csv'),
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            initialfile=f"ring_finder_results_{timestamp}.csv"
        )
        if not dest_path:
            return

        try:
            with open(dest_path, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f)
                writer.writerow(headers)
                for item in all_items:
                    values = self.results_tree.item(item, 'values')
                    writer.writerow([
                        _clean_cell(i, values[i]) if i < len(values) else ''
                        for i in col_indices
                    ])
            self._show_export_result_dialog(
                t('context_menu.export_results_csv'),
                t('context_menu.export_results_success', count=len(all_items), path=dest_path),
                dest_path)
        except Exception as e:
            self._show_export_result_dialog(
                t('context_menu.export_results_csv'),
                t('context_menu.export_results_failed', error=e),
                None)

    def _open_path(self, path: str) -> None:
        """Open a file with the OS default handler (cross-platform)."""
        import subprocess
        import sys
        try:
            if os.name == 'nt':
                os.startfile(path)
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', path])
            else:
                subprocess.Popen(['xdg-open', path])
        except Exception as e:
            log.error(f"[EXPORT] Failed to open {path!r}: {e}")

    def _show_export_result_dialog(self, title: str, message: str, opened_path: Optional[str]):
        """Themed result dialog for the CSV export, with an Open File button when it succeeded."""
        from config import load_theme, scaled_font

        theme = load_theme()
        if theme == "elite_orange":
            bg_color = "#000000"
            fg_color = "#ff8c00"
            btn_bg = "#1a1a1a"
            btn_fg = "#ff9900"
        else:
            bg_color = "#1e1e1e"
            fg_color = "#569cd6"
            btn_bg = "#2a3a4a"
            btn_fg = "#e0e0e0"

        main_parent = self.parent.winfo_toplevel()
        dialog = tk.Toplevel(main_parent)
        dialog.withdraw()
        dialog.configure(bg=bg_color)

        try:
            from app_utils import get_app_icon_path
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                dialog.iconbitmap(icon_path)
            elif icon_path:
                dialog.iconphoto(False, tk.PhotoImage(file=icon_path))
        except Exception:
            pass

        dialog.title(title)
        dialog.resizable(False, False)

        label = tk.Label(dialog, text=message, padx=20, pady=20,
                          bg=bg_color, fg=fg_color, font=scaled_font(10),
                          justify="left", wraplength=500)
        label.pack()

        btn_frame = tk.Frame(dialog, bg=bg_color)
        btn_frame.pack(pady=(0, 15))

        def on_ok():
            dialog.destroy()

        if opened_path:
            def on_open():
                self._open_path(opened_path)
                dialog.destroy()
            open_btn = tk.Button(btn_frame, text=t('context_menu.export_open_file'), width=12, command=on_open,
                                  bg=btn_bg, fg=btn_fg, font=scaled_font(10),
                                  activebackground=btn_bg, activeforeground=btn_fg,
                                  cursor="hand2", relief="flat", bd=0)
            open_btn.pack(side="left", padx=(0, 10))

        ok_btn = tk.Button(btn_frame, text=t('common.ok'), width=10, command=on_ok,
                            bg=btn_bg, fg=btn_fg, font=scaled_font(10),
                            activebackground=btn_bg, activeforeground=btn_fg,
                            cursor="hand2", relief="flat", bd=0)
        ok_btn.pack(side="left")

        dialog.update_idletasks()
        from ui.dialogs import center_window
        center_window(dialog, main_parent)

        dialog.deiconify()
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()
        try:
            dialog.grab_set()
        except Exception:
            pass

        def keep_on_top():
            try:
                if dialog.winfo_exists():
                    dialog.lift()
                    dialog.after(100, keep_on_top)
            except Exception:
                pass
        dialog.after(100, keep_on_top)

    def _copy_system_name(self):
        """Copy the selected system name to clipboard"""
        selection = self.results_tree.selection()
        if selection:
            item = selection[0]
            values = self.results_tree.item(item, 'values')
            if values and len(values) > 2:
                system_name = values[2]  # System is column index 2
                self.parent.clipboard_clear()
                self.parent.clipboard_append(system_name)
                self.status_var.set(f"Copied '{system_name}' to clipboard")

    def _find_in_star_systems(self, system_name=None):
        """Switch to Star Systems tab and search for system_name (default: the selected hotspot row's system)"""
        if not system_name:
            selection = self.results_tree.selection()
            if not selection:
                return
            values = self.results_tree.item(selection[0], 'values')
            if not values or len(values) <= 2:
                return
            system_name = values[2]
        try:
            main_app = self.parent.winfo_toplevel()
            if hasattr(main_app, 'sysfinder_reference_system'):
                main_app.sysfinder_reference_system.set(system_name)
            if hasattr(main_app, 'system_finder_tab'):
                main_app.notebook.select(main_app.system_finder_tab)
            if hasattr(main_app, '_search_systems'):
                main_app.after(100, main_app._search_systems)
        except Exception as e:
            log.error(f"[RING FINDER] Error jumping to Star Systems: {e}")

    def _set_as_reference_system(self):
        """Set the selected system as the reference system and re-run the search"""
        selection = self.results_tree.selection()
        if not selection:
            return
        values = self.results_tree.item(selection[0], 'values')
        if not values or len(values) <= 2:
            return
        system_name = values[2]
        self.system_var.set(system_name)
        self.parent.after(100, self.search_hotspots)

    def _on_double_click(self, event):
        """Handle double-click on a specific results cell.

        - System or PowerPlay cell: open Inara and fetch/refresh PP data.
        - Last Mined cell (if a report exists): open that mining report.
        - Comment cell: open the comment edit dialog.
        """
        if self.results_tree.identify_region(event.x, event.y) != "cell":
            return
        item = self.results_tree.identify_row(event.y)
        if not item:
            return
        col_name = displayed_column(self.results_tree, self.results_tree.identify_column(event.x))

        values = self.results_tree.item(item, 'values')

        if col_name in ("System", "PowerPlay"):
            if not values or len(values) <= 11:
                return
            self.results_tree.selection_set(item)
            self._open_inara()
        elif col_name == "Comment":
            self.results_tree.selection_set(item)
            self._show_comment_dialog()
        elif col_name in ("Distance", "LS", "Planet/Ring", "Sol Dist", "Visits",
                          "Ring Type", "Reserve", "Hotspots", "Overlap", "RES Site", "Last Mined"):
            if values and len(values) > 12 and '🗄️' in str(values[12]):
                self.results_tree.selection_set(item)
                self._show_edit_ring_data_dialog()

    def _on_density_click(self, event):
        """Single left-click on a Density cell opens the density popup."""
        if self.results_tree.identify_region(event.x, event.y) != "cell":
            return
        item = self.results_tree.identify_row(event.y)
        if not item:
            return
        col_name = displayed_column(self.results_tree, self.results_tree.identify_column(event.x))
        if col_name != "Density":
            return
        self.results_tree.selection_set(item)
        self.results_tree.focus(item)
        menu = self._build_density_menu(self.parent)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    def _open_inara(self):
        """Open selected system(s) in Inara and fetch/refresh their PP data"""
        selection = self.results_tree.selection()
        if selection:
            item = selection[0]
            values = self.results_tree.item(item, 'values')
            if values and len(values) > 2:
                system_name = values[2]  # System is column index 2
                import urllib.parse
                import webbrowser
                url = f"https://inara.cz/elite/starsystem/?search={urllib.parse.quote(system_name)}"
                webbrowser.open(url)
        self._fetch_pp_from_inara()

    def _open_edsm(self):
        """Open selected system in EDSM"""
        selection = self.results_tree.selection()
        if selection:
            item = selection[0]
            values = self.results_tree.item(item, 'values')
            if values and len(values) > 2:
                system_name = values[2]  # System is column index 2
                import urllib.parse
                import webbrowser
                url = f"https://www.edsm.net/en/system/id/0/name/{urllib.parse.quote(system_name)}"
                webbrowser.open(url)

    def _open_spansh(self):
        """Open selected system in Spansh"""
        selection = self.results_tree.selection()
        if selection:
            item = selection[0]
            values = self.results_tree.item(item, 'values')
            if values and len(values) > 2:
                system_name = values[2]  # System is column index 2
                import urllib.parse
                import webbrowser
                url = f"https://spansh.co.uk/search/{urllib.parse.quote(system_name)}"
                webbrowser.open(url)

    def _find_sell_station(self):
        """Open Commodity Market with selected system and mineral to find sell stations"""
        selection = self.results_tree.selection()
        if not selection:
            self.status_var.set(t('ring_finder.no_selection'))
            return
        
        item = selection[0]
        values = self.results_tree.item(item, 'values')
        if not values or len(values) < 3:
            return
        
        if len(self.specific_material_combo.selected()) != 1:
            self._find_sell_station_all_minerals(values)
            return

        # Call the implementation
        self._find_sell_station_impl()

    def _find_sell_station_all_minerals(self, values):
        """All-minerals filter: pick from the row's hotspot minerals, then search them in Multi-Mineral."""
        minerals = [self._expand_abbreviated_materials(m) for m in self._parse_materials_from_hotspots(values[8])]
        minerals = list(dict.fromkeys(minerals))
        if not minerals:
            self.status_var.set(t('ring_finder.no_hotspot_minerals'))
            return
        if len(minerals) == 1:
            self._find_sell_station_impl(mineral_override=minerals[0])
            return
        self._show_pick_minerals_dialog(values[2], minerals)

    def _show_pick_minerals_dialog(self, system_name: str, minerals: List[str]):
        from config import load_theme
        from localization import get_material
        theme = load_theme()
        bg = "#000000" if theme == "elite_orange" else "#1e1e1e"
        fg = "#ff8c00" if theme == "elite_orange" else "#e0e0e0"
        dialog = tk.Toplevel(self.parent)
        dialog.withdraw()
        dialog.title(t('ring_finder.pick_minerals_title'))
        dialog.configure(bg=bg)
        dialog.resizable(False, False)
        try:
            from app_utils import get_app_icon_path
            dialog.iconbitmap(get_app_icon_path())
        except Exception:
            pass

        frame = tk.Frame(dialog, bg=bg, padx=20, pady=15)
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text=t('ring_finder.pick_minerals_prompt'), bg=bg, fg=fg).pack(anchor="w", pady=(0, 8))
        vars_ = {}
        for m in minerals:
            var = tk.BooleanVar(value=True)
            vars_[m] = var
            ThemedCheckbutton(frame, text=get_material(m), variable=var, bg=bg, fg=fg, selectcolor=bg,
                           activebackground=bg, activeforeground=fg, highlightthickness=0, bd=0,
                           anchor="w").pack(fill="x")

        def on_ok():
            chosen = [m for m, v in vars_.items() if v.get()]
            if not chosen:
                return
            dialog.destroy()
            self._open_multi_mineral_search(system_name, chosen)

        btns = tk.Frame(frame, bg=bg)
        btns.pack(fill="x", pady=(12, 0))
        ttk.Button(btns, text=t('ring_finder.find_sell_station_btn'), command=on_ok).pack(side="left")
        ttk.Button(btns, text=t('common.close'), command=dialog.destroy).pack(side="right")

        dialog.update_idletasks()
        from ui.dialogs import center_window
        center_window(dialog, self.parent.winfo_toplevel())
        dialog.deiconify()
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()
        try:
            dialog.grab_set()
        except Exception:
            pass

        def keep_on_top():
            try:
                if dialog.winfo_exists():
                    dialog.lift()
                    dialog.after(100, keep_on_top)
            except Exception:
                pass
        dialog.after(100, keep_on_top)

    def _open_multi_mineral_search(self, system_name: str, minerals: List[str]):
        main_app = getattr(self.prospector_panel, 'main_app', None) if hasattr(self, 'prospector_panel') else None
        tab = getattr(main_app, 'multi_mineral_tab', None)
        if not tab:
            self.status_var.set("Error: Could not access main application")
            return
        main_app.notebook.select(2)
        main_app.market_sub_notebook.select(main_app.market_multi_tab_frame)
        tab.ref_var.set(system_name)
        tab.set_minerals(minerals)
        tab.age_var.set(main_app._age_map.get('8 hours', '8 hours'))
        tab.station_combo.set_selected([])
        tab._on_station_type_change()
        tab.exclude_carriers_var.set(False)
        tab.large_pad_var.set(False)
        main_app.after(100, tab.start_search)
        self.status_var.set(f"Searching sell stations near {system_name}...")

    def _find_sell_station_impl(self, mineral_override: str = None, system_override: str = None):
        """Implementation of find sell station - gets system name and calls Commodity Market

        Args:
            mineral_override: If given, use this mineral instead of the filter dropdown
                (used by the Best Prices view to jump to a specific mineral).
            system_override: If given, search near this system instead of the selected row's system.
        """
        if system_override:
            system_name = system_override
        else:
            selection = self.results_tree.selection()
            if not selection:
                return None

            item = selection[0]
            values = self.results_tree.item(item, 'values')
            if not values or len(values) < 3:
                return None

            # Get system name from the selected row
            system_name = values[2]  # System is column index 2

        if mineral_override:
            mineral = mineral_override
        else:
            # Get the currently selected mineral from the dropdown (already validated in context menu)
            mineral_display = self._primary_mineral()
            mineral = self._to_english(mineral_display)
        
        # Get main_app through prospector_panel
        main_app = getattr(self.prospector_panel, 'main_app', None) if hasattr(self, 'prospector_panel') else None
        
        # Switch to Commodity Market tab and set up search
        if main_app:
            try:
                # Switch to Commodity Market tab
                main_app.notebook.select(2)  # Commodity Market is typically tab index 2
                
                # Set the reference system (StringVar)
                if hasattr(main_app, 'marketplace_reference_system'):
                    main_app.marketplace_reference_system.set(system_name)
                
                # Set the commodity (use localized name for dropdown)
                if hasattr(main_app, 'marketplace_commodity'):
                    from localization import get_material
                    try:
                        localized_mineral = get_material(mineral)
                    except:
                        localized_mineral = mineral
                    main_app.marketplace_commodity.set(localized_mineral)
                
                # Set sell mode (not buy mode)
                if hasattr(main_app, 'marketplace_sell_mode'):
                    main_app.marketplace_sell_mode.set(True)
                if hasattr(main_app, 'marketplace_buy_mode'):
                    main_app.marketplace_buy_mode.set(False)
                
                # Set search mode to "near system"
                if hasattr(main_app, 'marketplace_search_mode'):
                    main_app.marketplace_search_mode.set("near_system")
                
                # Set max age to 8 hours (use localized value)
                if hasattr(main_app, 'marketplace_max_age') and hasattr(main_app, '_age_map'):
                    localized_8h = main_app._age_map.get('8 hours', '8 hours')
                    main_app.marketplace_max_age.set(localized_8h)
                
                # Set sort by highest price for selling
                if hasattr(main_app, 'marketplace_sort_column') and hasattr(main_app, 'marketplace_sort_reverse'):
                    main_app.marketplace_sort_column = 'Price'
                    main_app.marketplace_sort_reverse = True  # Reverse sort for highest price first
                
                # Set the sort dropdown to "Best price (highest)"
                if hasattr(main_app, 'marketplace_order_by') and hasattr(main_app, '_sort_options_map'):
                    # Get localized value for "Best price (highest)"
                    localized_highest = main_app._sort_options_map.get("Best price (highest)", "Best price (highest)")
                    main_app.marketplace_order_by.set(localized_highest)
                
                # Set station filter to "All"
                if hasattr(main_app, 'marketplace_station_type'):
                    station_types = main_app.marketplace_station_type
                    station_types.set_selected([])
                    main_app._sync_market_carrier_filter(
                        station_types.selected(), main_app.marketplace_exclude_carriers, main_app.marketplace_exclude_cb)
                
                # Uncheck "Exclude Carriers"
                if hasattr(main_app, 'marketplace_exclude_carriers'):
                    main_app.marketplace_exclude_carriers.set(False)
                
                # Uncheck "Large Pads"
                if hasattr(main_app, 'marketplace_large_pads'):
                    main_app.marketplace_large_pads.set(False)
                
                # Trigger search after a short delay to let UI update
                main_app.after(100, main_app._search_marketplace)
                
                self.status_var.set(f"Searching sell stations for {mineral} near {system_name}...")
                
            except Exception as e:
                log.error(f"[RING FINDER] Error opening commodity market: {e}")
                import traceback
                traceback.print_exc()
                self.status_var.set(f"Error: {e}")
        else:
            self.status_var.set("Error: Could not access main application")
