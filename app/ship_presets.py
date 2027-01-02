"""Ship Presets sidebar: preset list, files, menu and auto-load (moved from main.py)."""

import json
import logging
import os
import shutil
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from typing import Dict, Optional, Any, List

from app_utils import get_app_icon_path
from core.constants import (
    MENU_CHECK_PAD,
    FIREGROUPS, NATO, NATO_REVERSE, VA_VARS, TOOL_ORDER,
    ANNOUNCEMENT_TOGGLES, TOGGLES, PRESET_EXCLUDED_TOGGLES, TIMERS,
)
from localization import t
from path_utils import open_path
from ui.dialogs import center_window
from ui.theme import modern_color

log = logging.getLogger("EliteMining")


SHIP_TYPES = (
    'Adder',
    'Alliance Challenger',
    'Alliance Chieftain',
    'Alliance Crusader',
    'Anaconda',
    'Anaconda Mk II',
    'Asp Explorer',
    'Asp Scout',
    'Beluga Liner',
    'Caspian Explorer',
    'Cobra Mk III',
    'Cobra Mk IV',
    'Cobra Mk V',
    'Copperhead',
    'Corsair',
    'Diamondback Explorer',
    'Diamondback Scout',
    'Dolphin',
    'Eagle Mk II',
    'Federal Assault Ship',
    'Federal Corvette',
    'Federal Dropship',
    'Federal Gunship',
    'Fer-de-Lance',
    'Hauler',
    'Imperial Clipper',
    'Imperial Courier',
    'Imperial Cutter',
    'Imperial Eagle',
    'Keelback',
    'Kestrel Mk II',
    'Krait Mk II',
    'Krait Phantom',
    'Lynx Highliner',
    'Mamba',
    'Mandalay',
    'Orca',
    'Panther Clipper Mk II',
    'Python',
    'Python Mk II',
    'Sidewinder Mk I',
    'Type-6 Transporter',
    'Type-7 Transporter',
    'Type-8 Transporter',
    'Type-9 Heavy',
    'Type-10 Defender',
    'Type-11 Prospector',
    'Viper Mk III',
    'Viper Mk IV',
    'Vulture',
)


class ShipPresetsMixin:
    # ---------- Presets (Settings folder) ----------
    def _open_ship_presets_folder(self) -> None:
        open_path(self.settings_dir)

    def _settings_path(self, name: str) -> str:
        return os.path.join(self.settings_dir, f"{name}.json")

    def _configure_preset_list_row_colors(self) -> None:
        """Configure row colors for preset list based on current theme"""
        if self.current_theme == "elite_orange":
            self.preset_list.tag_configure('oddrow', background='#1e1e1e', foreground='#ff8c00', font=self._scaled_font(9))
            self.preset_list.tag_configure('evenrow', background='#252525', foreground='#ff8c00', font=self._scaled_font(9))
            self.preset_list.tag_configure('group', background='#1a1a1a', foreground='#ffcc00', font=self._scaled_font(9, "bold"))
            self.preset_list.tag_configure('active_preset', background='#5a3a0a', foreground='#ffcc00', font=self._scaled_font(9, "bold"))
        elif self.current_theme in ("modern", "modern_slate", "modern_orange"):
            self.preset_list.tag_configure('oddrow', background=modern_color('#1D2228'), foreground=modern_color('#E6EAF0'), font=self._scaled_font(9))
            self.preset_list.tag_configure('evenrow', background=modern_color('#232A31'), foreground=modern_color('#E6EAF0'), font=self._scaled_font(9))
            self.preset_list.tag_configure('group', background=modern_color('#1D2228'), foreground=modern_color('#FFB347'), font=self._scaled_font(9, "bold"))
            self.preset_list.tag_configure('active_preset', background=modern_color('#4A3520'), foreground='#FFFFFF', font=self._scaled_font(9, "bold"))
        else:
            self.preset_list.tag_configure('oddrow', background='#1e1e1e', foreground='#e6e6e6', font=self._scaled_font(9))
            self.preset_list.tag_configure('evenrow', background='#282828', foreground='#e6e6e6', font=self._scaled_font(9))
            self.preset_list.tag_configure('group', background='#1a1a1a', foreground='#aaaaaa', font=self._scaled_font(9, "bold"))
            self.preset_list.tag_configure('active_preset', background='#2a4a6a', foreground='#ffffff', font=self._scaled_font(9, "bold"))

    def _parse_preset_ship_type(self, preset_name: str) -> tuple:
        """Parse preset name to extract ship type and build variant.
        
        Examples:
            'Adder Test' -> ('Adder', 'Test')
            'Type-11 Prospector HAZ' -> ('Type-11 Prospector', 'HAZ')
            'Imperial Cutter 4x lasers' -> ('Imperial Cutter', '4x lasers')
            'Python Mk II Core Mining' -> ('Python Mk II', 'Core Mining')
        
        Returns:
            (ship_type, variant) tuple
        """
        # Known ship types (must match the dropdown list, longest first for proper matching)
        known_ships = sorted(SHIP_TYPES, key=len, reverse=True)
        
        # Try to match against known ship names
        name_to_check = preset_name
        for ship in known_ships:
            if name_to_check.lower().startswith(ship.lower()):
                # Found a matching ship
                variant = name_to_check[len(ship):].strip()
                # Clean up variant (remove leading separators)
                if variant.startswith("-") or variant.startswith("_"):
                    variant = variant[1:].strip()
                return (ship, variant if variant else "")
        
        # No known ship type found - use full name as group
        return (preset_name, "")
    
    def _expand_all_preset_groups(self) -> None:
        """Expand all ship type groups in the preset list"""
        for item in self.preset_list.get_children():
            self.preset_list.item(item, open=True)
        self._save_preset_expanded_state()
    
    def _collapse_all_preset_groups(self) -> None:
        """Collapse all ship type groups in the preset list"""
        for item in self.preset_list.get_children():
            self.preset_list.item(item, open=False)
        self._save_preset_expanded_state()
    
    def _save_preset_expanded_state(self) -> None:
        """Save which preset groups are expanded to config"""
        from config import save_preset_expanded_groups
        expanded = []
        for item in self.preset_list.get_children():
            if self.preset_list.item(item, "open"):
                group_text = self.preset_list.item(item, "text")
                if group_text.startswith("📁 "):
                    expanded.append(group_text[2:].strip())
        save_preset_expanded_groups(expanded)
    
    def _refresh_preset_list(self) -> None:
        """Refresh preset list with grouped hierarchy by ship type"""
        from config import load_preset_expanded_groups
        
        # Remember which groups were expanded before refresh
        expanded_groups = set()
        for item in self.preset_list.get_children():
            if self.preset_list.item(item, "open"):
                # Get the group name (remove the folder emoji prefix)
                group_text = self.preset_list.item(item, "text")
                if group_text.startswith("📁 "):
                    expanded_groups.add(group_text[2:].strip())
        
        # If no groups exist yet (first load), load from config or default to all collapsed
        first_load = len(expanded_groups) == 0 and len(self.preset_list.get_children()) == 0
        if first_load:
            saved_expanded = load_preset_expanded_groups()
            if saved_expanded:
                expanded_groups = set(saved_expanded)
        
        for item in self.preset_list.get_children():
            self.preset_list.delete(item)
        
        # Collect all preset names
        names = []
        try:
            for fn in os.listdir(self.settings_dir):
                if fn.lower().endswith(".json"):
                    names.append(os.path.splitext(fn)[0])
        except OSError:
            log.exception("Could not list ship preset files")
        
        # Group by ship type, then by individual ship for presets moved to one
        ships = self._load_ship_assignments()
        groups = {}
        for name in sorted(names, key=str.casefold):
            ship_type, variant = self._parse_preset_ship_type(name)
            ship_key = ships["presets"].get(name)
            groups.setdefault(ship_type, {}).setdefault(ship_key, []).append((name, variant))

        # Insert groups and presets
        row_idx = 0
        for ship_type in sorted(groups.keys(), key=str.casefold):
            by_ship = groups[ship_type]

            # Determine if this group should be expanded
            # Preserve previous state or use saved config state
            should_expand = ship_type in expanded_groups

            # Create group header (not selectable for loading)
            group_id = self.preset_list.insert("", "end", text=f"📁 {ship_type}",
                                               open=should_expand, tags=('group',))

            ship_keys = sorted((k for k in by_ship if k),
                               key=lambda k: self._ship_label(k, ships).casefold())
            for ship_key in [None, *ship_keys]:
                parent = group_id
                if ship_key:
                    parent = self.preset_list.insert(group_id, "end", text=f"   {self._ship_label(ship_key, ships)}",
                                                     open=True, tags=('group',))
                for full_name, variant in by_ship.get(ship_key, []):
                    row_tag = 'evenrow' if row_idx % 2 == 0 else 'oddrow'
                    # Display variant (or "Default" if empty), store full name in values
                    display_text = variant if variant else "Default"
                    self.preset_list.insert(parent, "end", text=f"      {display_text}",
                                            values=(full_name,), tags=(row_tag,))
                    row_idx += 1

        self._ship_update_preset_row_highlight()

    def _select_preset_by_name(self, preset_name: str, *, collapse_ship_key: Optional[str] = None) -> bool:
        """Find and select a preset by its full name in the hierarchical tree.
        Returns True if found, False otherwise."""
        groups = self.preset_list.get_children()
        for item_id in self._iter_preset_rows():
            values = self.preset_list.item(item_id, "values")
            if values and values[0] == preset_name:
                group_id = self._preset_top_group(item_id)
                if collapse_ship_key:
                    previous_group_text = f"📁 {collapse_ship_key}"
                    for other_group_id in groups:
                        if other_group_id != group_id and self.preset_list.item(other_group_id, "text").casefold() == previous_group_text:
                            self.preset_list.item(other_group_id, open=False)
                            break
                parent = self.preset_list.parent(item_id)
                while parent:
                    self.preset_list.item(parent, open=True)
                    parent = self.preset_list.parent(parent)
                self.preset_list.selection_set(item_id)
                self.preset_list.see(item_id)
                self.preset_list.focus(item_id)
                return True
        return False

    def _iter_preset_rows(self, parent=""):
        """Yield preset rows in display order, including those under a ship row."""
        for item_id in self.preset_list.get_children(parent):
            if self.preset_list.item(item_id, "values"):
                yield item_id
            else:
                yield from self._iter_preset_rows(item_id)

    def _preset_top_group(self, item_id):
        while self.preset_list.parent(item_id):
            item_id = self.preset_list.parent(item_id)
        return item_id
    
    def _deselect_on_empty_click(self, event, tree: ttk.Treeview) -> None:
        """Deselect all items when clicking on empty space in a treeview"""
        item = tree.identify_row(event.y)
        if not item:
            # Clicked on empty space - deselect all
            tree.selection_remove(*tree.selection())
    
    def _on_preset_double_click(self, event) -> Optional[str]:
        """Handle double-click on preset list - load preset or toggle group"""
        item = self.preset_list.identify_row(event.y)
        if not item:
            return
        
        # Check if this is a group header (has children)
        children = self.preset_list.get_children(item)
        if children:
            # It's a group - toggle expand/collapse
            if self.preset_list.item(item, "open"):
                self.preset_list.item(item, open=False)
            else:
                self.preset_list.item(item, open=True)
            self._save_preset_expanded_state()
        else:
            # It's a preset - load it
            self._load_selected_preset()
        return "break"

    def _ask_new_preset_name(self, preselect_ship: Optional[str] = None) -> Optional[str]:
        return self._ask_edit_preset_name(preselect_ship or "", "", "", creating=True)

    def _get_selected_preset(self) -> Optional[str]:
        """Get the selected preset name (not group headers)"""
        sel = self.preset_list.selection()
        if not sel:
            return None
        item_id = sel[0]
        
        # Check if this is a group header (has children)
        children = self.preset_list.get_children(item_id)
        if children:
            # It's a group, not a preset
            return None
        
        # Get the full preset name from values
        values = self.preset_list.item(item_id, "values")
        if values:
            return values[0]  # Full preset name stored in values
        return None

    def _save_as_new(self) -> None:
        # Detect current ship from cargo monitor (active ship in game)
        current_ship = None
        if hasattr(self, 'cargo_monitor') and self.cargo_monitor and self.cargo_monitor.ship_type:
            current_ship = self.cargo_monitor.ship_type
        
        # Fallback: use selected folder in preset list
        if not current_ship:
            selection = self.preset_list.selection()
            if selection:
                selected_item = selection[0]
                parent = self.preset_list.parent(selected_item) and self._preset_top_group(selected_item)
                if parent:  # Item is inside a folder
                    folder_text = self.preset_list.item(parent, "text")
                    if folder_text.startswith("📁 "):
                        current_ship = folder_text[2:].strip()
        
        name = self._ask_new_preset_name(preselect_ship=current_ship)
        if not name:
            return
        path = self._settings_path(name)
        if os.path.exists(path):
            messagebox.showerror("Name exists", f"A preset named '{name}' already exists.")
            return
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self._current_mapping(), f, indent=2)
        self._place_new_preset_on_current_ship(name)
        self._refresh_preset_list()
        # Select the newly created preset
        self._select_preset_by_name(name)
        self._ship_set_active_preset(name)
        self._ship_preset_done('saved')

    def _write_preset_file(self, name: str) -> None:
        """Write current settings to an existing preset file"""
        path = self._settings_path(name)
        new_data = self._current_mapping()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(new_data, f, indent=2)
        self._ship_set_active_preset(name)

    def _overwrite_selected(self) -> None:
        sel = self._get_selected_preset()
        if not sel:
            from app_utils import centered_message
            centered_message(self, "No preset selected", "Choose a preset to overwrite.")
            return

        # Confirm overwrite
        from app_utils import centered_askyesno
        if not centered_askyesno(self, "Confirm Overwrite",
                      f"This will overwrite preset '{sel}' with current settings.\n\n"
                      f"This action cannot be undone.\n\n"
                      f"Continue?"):
            return

        self._write_preset_file(sel)
        self._ship_preset_done('updated')

    def _edit_selected_preset(self) -> None:
        """Edit the selected preset - change ship type and build name"""
        old_name = self._get_selected_preset()
        if not old_name:
            from app_utils import centered_message
            centered_message(self, "No preset selected", "Choose a preset to edit.")
            return
        
        # Parse current name to get ship type and variant
        detected_ship, detected_variant = self._parse_preset_ship_type(old_name)
        
        # Show edit dialog (reuse import dialog logic)
        new_name = self._ask_edit_preset_name(detected_ship, detected_variant, old_name)
        if not new_name or new_name == old_name:
            return
        
        # Check if new name already exists
        new_path = self._settings_path(new_name)
        if os.path.exists(new_path):
            messagebox.showerror("Edit failed", f"A preset named '{new_name}' already exists.")
            return
        
        # Rename the file
        old_path = self._settings_path(old_name)
        try:
            os.rename(old_path, new_path)
            self._update_ship_auto_load_assignments(old_name, new_name)
            if old_name == self._active_ship_preset_name:
                self._active_ship_preset_name = new_name
                from config import save_active_ship_preset
                save_active_ship_preset(new_name)
            self._refresh_preset_list()
            self._select_preset_by_name(new_name)
            self._ship_preset_done('updated')
        except Exception as e:
            messagebox.showerror("Edit failed", str(e))

    def _ask_edit_preset_name(self, detected_ship: str, detected_variant: str, original_name: str, *, importing: bool = False, creating: bool = False) -> Optional[str]:
        """Choose the ship type and build name for a preset."""
        # Complete Elite Dangerous ship list (alphabetical)
        ship_types = (*SHIP_TYPES, "Other")

        dialog = tk.Toplevel(self)
        dialog.withdraw()
        title_key = 'new_ship_preset' if creating else 'import_ship_preset' if importing else 'edit_ship_preset'
        dialog.title(t('dialogs.' + title_key))
        bg = self.theme_colors['bg']
        fg = self.theme_colors['fg']
        entry_bg = self.theme_colors['bg_accent']
        dialog.configure(bg=bg)
        width, height = (480, 280) if importing else (550, 300)
        dialog.geometry(f"{self._scaled_px(width)}x{self._scaled_px(height)}")
        dialog.resizable(not importing, not importing)
        if not importing:
            dialog.minsize(self._scaled_px(480), self._scaled_px(280))

        # Theme-aware accent color
        if self.current_theme == "elite_orange":
            accent_color = "#ff8c00"
            accent_fg = "#000000"
        else:
            accent_color = "#4a9eff"
            accent_fg = "#ffffff"

        # Configure theme style for combobox
        style = ttk.Style(dialog)
        style.configure("Preset.TCombobox",
                       fieldbackground=entry_bg,
                       background=entry_bg,
                       foreground=fg,
                       selectbackground=accent_color,
                       selectforeground=accent_fg)
        style.map("Preset.TCombobox",
                 fieldbackground=[("readonly", entry_bg)],
                 selectbackground=[("readonly", accent_color)],
                 selectforeground=[("readonly", accent_fg)])

        # Set app icon
        try:
            icon_path = get_app_icon_path()
            if icon_path and icon_path.endswith('.ico'):
                dialog.iconbitmap(icon_path)
        except Exception:
            pass

        result = None

        # Title
        title_label = tk.Label(dialog, text=t("dialogs." + title_key),
                              bg=bg, fg=accent_color,
                              font=self._scaled_font(12, "bold"))
        title_label.pack(pady=(15, 5))

        # Show current name
        if not creating:
            orig_label = tk.Label(dialog, text=t('dialogs.preset_original' if importing else 'dialogs.preset_current').format(name=original_name),
                                  bg=bg, fg=self.theme_colors['fg_muted'],
                                  font=self._scaled_font(9))
            orig_label.pack(pady=(0, 10))

        # Ship Type selection
        type_frame = tk.Frame(dialog, bg=bg)
        type_frame.pack(fill="x", padx=25, pady=(0, 10))

        tk.Label(type_frame, text=t("dialogs.preset_ship_type"), bg=bg, fg=fg,
                font=self._scaled_font(10)).pack(side=tk.LEFT)

        # Find best match for detected ship
        ship_var = tk.StringVar()
        if detected_ship in ship_types:
            ship_var.set(detected_ship)
        else:
            # Try case-insensitive match
            for s in ship_types:
                if s.lower() == detected_ship.lower():
                    ship_var.set(s)
                    break
            else:
                ship_var.set(ship_types[0])

        ship_combo = ttk.Combobox(type_frame, textvariable=ship_var, values=ship_types,
                                  state="readonly", width=28, font=self._scaled_font(10),
                                  style="Preset.TCombobox")
        ship_combo.pack(side=tk.LEFT, padx=(15, 0))

        # Build name entry
        name_frame = tk.Frame(dialog, bg=bg)
        name_frame.pack(fill="x", padx=25, pady=10)

        tk.Label(name_frame, text=t("dialogs.preset_build_name"), bg=bg, fg=fg,
                font=self._scaled_font(10)).pack(side=tk.LEFT)

        name_entry = tk.Entry(name_frame, font=self._scaled_font(10), width=30,
                             bg=entry_bg, fg=fg, insertbackground=accent_color,
                             selectbackground=accent_color, selectforeground=accent_fg,
                             relief="flat", bd=2)
        name_entry.pack(side=tk.LEFT, padx=(10, 0))
        if detected_variant:
            name_entry.insert(0, detected_variant)

        # Preview
        preview_frame = tk.Frame(dialog, bg=bg)
        preview_frame.pack(fill="x", padx=25, pady=10)

        tk.Label(preview_frame, text=t("dialogs.preset_preview"), bg=bg, fg="#888888",
                font=self._scaled_font(9)).pack(side=tk.LEFT)

        preview_label = tk.Label(preview_frame, text="", bg=bg, fg=accent_color,
                                font=self._scaled_font(10, "bold"))
        preview_label.pack(side=tk.LEFT, padx=(10, 0))

        def update_preview(*args):
            ship = ship_var.get()
            name = name_entry.get().strip()
            if name:
                preview_label.config(text=f"{ship} {name}")
            else:
                preview_label.config(text=f"{ship}")

        ship_var.trace("w", update_preview)
        name_entry.bind("<KeyRelease>", update_preview)
        update_preview()

        # Buttons frame
        btn_frame = tk.Frame(dialog, bg=bg)
        btn_frame.pack(pady=15)

        def on_ok():
            nonlocal result
            ship = ship_var.get()
            name = name_entry.get().strip()
            if name:
                result = f"{ship} {name}"
            else:
                result = ship
            dialog.destroy()

        def on_cancel():
            dialog.destroy()

        ok_btn = tk.Button(btn_frame, text=t("common.import" if importing else "common.save"), command=on_ok,
                          bg=accent_color, fg=accent_fg, font=self._scaled_font(10, "bold"),
                          activebackground=accent_color, activeforeground=accent_fg,
                          width=10, cursor="hand2")
        ok_btn.pack(side=tk.LEFT, padx=5)

        cancel_btn = tk.Button(btn_frame, text=t('common.cancel'), command=on_cancel,
                              bg="#3a3a3a", fg=fg, font=self._scaled_font(10),
                              activebackground="#4a4a4a", activeforeground=fg,
                              width=10, cursor="hand2")
        cancel_btn.pack(side=tk.LEFT, padx=5)

        dialog.bind('<Return>', lambda e: on_ok())
        dialog.bind('<Escape>', lambda e: on_cancel())

        dialog.update_idletasks()
        center_window(dialog, self.winfo_toplevel())
        dialog.deiconify()

        # Force dialog to stay on top and have focus
        dialog.attributes('-topmost', True)
        dialog.lift()
        dialog.focus_force()
        try:
            dialog.grab_set()
        except:
            pass

        name_entry.focus_set()

        # Keep dialog on top while open
        def keep_on_top():
            try:
                if dialog.winfo_exists():
                    # A lift while the native dropdown is open buries it.
                    popdown = dialog.tk.call('ttk::combobox::PopdownWindow', str(ship_combo))
                    if not dialog.tk.getboolean(dialog.tk.call('winfo', 'ismapped', popdown)):
                        dialog.lift()
                    dialog.after(100, keep_on_top)
            except:
                pass
        dialog.after(100, keep_on_top)

        dialog.wait_window()
        return result

    def _load_selected_preset(self) -> None:
        sel = self._get_selected_preset()
        if sel:
            self._load_ship_preset(sel)

    def _load_ship_preset(self, sel: str) -> bool:
        if self._ship_is_preset_modified():
            result = self._show_unsaved_ship_preset_dialog()
            if result == "yes":  # Save changes to the currently active preset
                self._write_preset_file(self._active_ship_preset_name)
            elif result == "no":  # Discard changes
                pass
            else:  # Cancel - don't switch
                return False

        try:
            with open(self._settings_path(sel), "r", encoding="utf-8") as f:
                data = json.load(f)
            self._apply_mapping(data)
            slot = data.get("AnnouncementPresetSlot")
            if slot:
                self._ann_load_preset(slot)
            self._ship_set_active_preset(sel)
            return True
        except Exception as e:
            messagebox.showerror("Load failed", str(e))
            return False

    def _ship_get_current_snapshot(self):
        """Get a snapshot of current ship preset settings for comparison"""
        try:
            return self._current_mapping()
        except Exception:
            return None

    def _ship_is_preset_modified(self):
        """Check if current settings differ from the loaded ship preset snapshot"""
        if self._active_ship_preset_name is None or self._active_ship_preset_snapshot is None:
            return False
        current = self._ship_get_current_snapshot()
        if current is None:
            return False
        return current != self._active_ship_preset_snapshot

    def _ship_set_active_preset(self, name):
        """Set the active ship preset and take a snapshot"""
        self._active_ship_preset_name = name
        self._active_ship_preset_snapshot = self._ship_get_current_snapshot()
        from config import save_active_ship_preset
        save_active_ship_preset(name)
        self._ship_update_preset_row_highlight()

    def _ship_clear_active_preset(self):
        """Clear active ship preset tracking"""
        self._active_ship_preset_name = None
        self._active_ship_preset_snapshot = None
        from config import save_active_ship_preset
        save_active_ship_preset(None)
        self._ship_update_preset_row_highlight()

    def _ship_update_preset_row_highlight(self):
        """Update the active ship preset's row highlight in the preset tree"""
        self._ship_queue_diff_tint()
        if not hasattr(self, 'preset_list'):
            return

        is_modified = self._ship_is_preset_modified()

        for row_idx, item_id in enumerate(self._iter_preset_rows()):
            values = self.preset_list.item(item_id, "values")
            full_name = values[0] if values else None
            base_text = self.preset_list.item(item_id, "text")
            display_text = base_text[:-2] if base_text.endswith(" *") else base_text

            if full_name == self._active_ship_preset_name:
                tag = 'active_preset'
                self.preset_list.item(item_id, text=f"{display_text} *" if is_modified else display_text, tags=(tag,))
                self.after_idle(lambda i=item_id: self.preset_list.selection_remove(i) if i in self.preset_list.selection() else None)
            else:
                tag = 'evenrow' if row_idx % 2 == 0 else 'oddrow'
                self.preset_list.item(item_id, text=display_text, tags=(tag,))

    def _ship_check_modified(self):
        """Check if ship preset was modified and update row highlight"""
        self._ship_update_preset_row_highlight()

    def _preset_diff_fg(self):
        """Text colour for values changed since the active preset was saved or loaded."""
        if self.current_theme == "modern_orange":
            return "#5CC8FF"  # nearly all text is orange here, so the accent orange would not stand out
        if self.current_theme == "modern_slate":
            return "#FF9A32"  # Slate's own accent is light grey, the same as its text, so use the plain orange
        if self.current_theme == "modern":
            return modern_color("#FF9A32")
        return "#ffffff" if self.current_theme == "elite_orange" else "#ffcc00"

    def _ship_register_diff_widgets(self, root):
        """Track the checkboxes and spinboxes under root whose values are saved in ship presets."""
        paths = {str(v): ("Toggles", k) for k, v in self.toggle_vars.items() if k not in PRESET_EXCLUDED_TOGGLES}
        paths.update({str(v): ("Timers", k) for k, v in self.timer_vars.items()})
        for attr, key in (('laser_extra_repeat_var', "LaserExtraRepeatCount"), ('prospector_delay_var', "ProspectorDelay"),
                          ('thrust_upduration_var', "ThrustUpDuration"), ('thrust_closed_var', "ThrustClosed"),
                          ('thrust_open_var', "ThrustOpen")):
            if hasattr(self, attr):
                paths[str(getattr(self, attr))] = (key,)

        def walk(widget):
            for child in widget.winfo_children():
                option = {"Checkbutton": "variable", "Spinbox": "textvariable", "Entry": "textvariable"}.get(child.winfo_class())
                path = paths.get(str(child.cget(option))) if option else None
                if path:
                    self._ship_diff_widgets.append((child, "fg", child.cget("fg"), (path,)))
                walk(child)
        walk(root)
        self._ship_queue_diff_tint()

    def _ship_queue_diff_tint(self):
        if not self._ship_diff_tint_pending:
            self._ship_diff_tint_pending = True
            self.after_idle(self._ship_apply_diff_tint)

    def _ship_apply_diff_tint(self):
        """Colour controls whose value differs from the active ship preset (no active preset = no colour)."""
        self._ship_diff_tint_pending = False
        saved = self._active_ship_preset_snapshot if self._active_ship_preset_name else None
        current = self._ship_get_current_snapshot() if saved else None
        diff_fg = self._preset_diff_fg()
        missing = object()

        def lookup(data, path):
            for key in path:
                if not isinstance(data, dict) or key not in data:
                    return missing
                data = data[key]
            return data

        diff_combo_style = "FgDiff.TCombobox"
        ttk.Style(self).map(diff_combo_style, foreground=[("disabled", "#666666"), ("!disabled", diff_fg)])
        for widget, option, base, paths, *only_if in self._ship_diff_widgets:
            changed = current is not None and any(
                lookup(saved, path) is not missing and lookup(saved, path) != lookup(current, path) for path in paths)
            if changed and only_if and not only_if[0]():
                changed = False
            value = (diff_combo_style if option == "style" else diff_fg) if changed else base
            try:
                widget.configure(**{option: value})
            except tk.TclError:
                pass

    def _populate_announcement_preset_submenu(self, preset_full_name: str) -> None:
        """Rebuild the Announcement Preset submenu for the right-clicked ship preset"""
        self._ann_preset_submenu.delete(0, "end")

        current_slot = 0
        if preset_full_name == self._active_ship_preset_name:
            current_slot = self._active_ship_announcement_slot or 0
        else:
            try:
                with open(self._settings_path(preset_full_name), "r", encoding="utf-8") as f:
                    data = json.load(f)
                current_slot = data.get("AnnouncementPresetSlot") or 0
            except Exception:
                pass
        self._ann_preset_menu_var.set(current_slot)

        cfg = self.prospector_panel._load_cfg() if hasattr(self, 'prospector_panel') else {}
        preset_names = cfg.get('preset_names', {})

        for i in range(1, 7):
            name = preset_names.get(str(i), t('settings.preset_button').format(num=i))
            self._ann_preset_submenu.add_radiobutton(
                label=MENU_CHECK_PAD + name, variable=self._ann_preset_menu_var, value=i,
                command=lambda i=i: self._set_preset_announcement_link(preset_full_name, i))
        self._ann_preset_submenu.add_separator()
        self._ann_preset_submenu.add_radiobutton(
            label=MENU_CHECK_PAD + t('context_menu.no_announcement_preset'), variable=self._ann_preset_menu_var, value=0,
            command=lambda: self._set_preset_announcement_link(preset_full_name, None))

    def _set_preset_announcement_link(self, preset_full_name: str, slot: Optional[int]) -> None:
        """Link or unlink an announcement preset slot to a ship preset"""
        if preset_full_name == self._active_ship_preset_name:
            # Active preset: update in-memory state so it's tracked like any other setting
            self._active_ship_announcement_slot = slot
            self._ship_check_modified()
            if slot:
                self._ann_load_preset(slot)
            return

        path = self._settings_path(preset_full_name)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            messagebox.showerror("Update failed", str(e))
            return

        if slot:
            data["AnnouncementPresetSlot"] = slot
        else:
            data.pop("AnnouncementPresetSlot", None)

        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            messagebox.showerror("Update failed", str(e))
            return

    def _delete_selected(self) -> None:
        sel = self._get_selected_preset()
        if not sel:
            return
        from app_utils import centered_askyesno
        if centered_askyesno(self, "Delete preset", f"Delete preset '{sel}'?"):
            try:
                os.remove(self._settings_path(sel))
                self._update_ship_auto_load_assignments(sel, None)
                if sel == self._active_ship_preset_name:
                    self._ship_clear_active_preset()
                self._refresh_preset_list()
                self._ship_preset_done('deleted')
            except Exception as e:
                messagebox.showerror("Delete failed", str(e))

    def _duplicate_selected_preset(self) -> None:
        """Duplicate the selected preset with a new name, then open edit dialog"""
        sel = self._get_selected_preset()
        if not sel:
            return
        
        # Generate a unique copy name
        base_name = f"{sel} - Copy"
        new_name = base_name
        counter = 2
        while os.path.exists(self._settings_path(new_name)):
            new_name = f"{base_name} {counter}"
            counter += 1
            
        try:
            # Load the existing preset data
            with open(self._settings_path(sel), "r", encoding="utf-8") as f:
                data = json.load(f)
            
            # Save it with the new name
            new_path = self._settings_path(new_name)
            with open(new_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            ships = self._load_ship_assignments()
            if sel in ships["presets"]:
                ships["presets"][new_name] = ships["presets"][sel]
                self._save_ship_assignments(ships)

            self._refresh_preset_list()
            self._select_preset_by_name(new_name)
            self._ship_preset_done('duplicated')
            
            # Immediately open edit dialog so user can set proper ship type and build name
            self.after(100, self._edit_selected_preset)
        except Exception as e:
            messagebox.showerror("Duplicate failed", str(e))

    def _export_selected_preset(self) -> None:
        sel = self._get_selected_preset()
        if not sel:
            from app_utils import centered_message
            centered_message(self, "No preset selected", "Choose a preset to export.")
            return
        src = self._settings_path(sel)
        if not os.path.exists(src):
            messagebox.showerror("Export failed", "Preset file not found.")
            return
        dest = filedialog.asksaveasfilename(
            title="Export preset",
            initialfile=f"{sel}.json",
            defaultextension=".json",
            filetypes=[("JSON", "*.json")]
        )
        if not dest:
            return
        try:
            shutil.copy2(src, dest)
            self._ship_preset_done('exported')
        except Exception as e:
            messagebox.showerror("Export failed", str(e))

    def _import_preset_file(self) -> None:
        # Remember last import directory
        if not hasattr(self, '_last_import_dir'):
            self._last_import_dir = self.settings_dir
        
        path = filedialog.askopenfilename(
            title="Import preset (.json)",
            filetypes=[("JSON preset", "*.json"), ("All files", "*.*")],
            initialdir=self._last_import_dir
        )
        if not path:
            return
        
        # Remember the directory for next time
        self._last_import_dir = os.path.dirname(path)
        
        # Read and validate the JSON first
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            messagebox.showerror("Import failed", f"Could not read preset file:\n{e}")
            return
        
        # Get the original filename as a hint
        original_name = os.path.splitext(os.path.basename(path))[0]
        
        # Try to auto-detect ship type from original name
        detected_ship, detected_variant = self._parse_preset_ship_type(original_name)
        
        # Ask user to confirm/set ship type and build name
        new_name = self._ask_import_preset_name(detected_ship, detected_variant, original_name)
        if not new_name:
            return
        
        dest = self._settings_path(new_name)
        
        # Check if preset already exists
        if os.path.exists(dest):
            from app_utils import centered_askyesno
            if not centered_askyesno(self, "Preset Exists", 
                                      f"A preset named '{new_name}' already exists.\n\n"
                                      f"Do you want to overwrite it?"):
                return
        
        try:
            # Save with the new name
            with open(dest, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            self._refresh_preset_list()
            self._select_preset_by_name(new_name)
            self._ship_preset_done('imported')
        except Exception as e:
            messagebox.showerror("Import preset failed", str(e))

    def _ask_import_preset_name(self, detected_ship: str, detected_variant: str, original_name: str) -> Optional[str]:
        return self._ask_edit_preset_name(detected_ship, detected_variant, original_name, importing=True)
    # ---------- Current ship build (EDSY / Coriolis) ----------
    def _add_ship_build_cascade(self, parent_menu, menu_colors, pad="") -> None:
        submenu = tk.Menu(parent_menu, tearoff=0,
                          bg=menu_colors["bg"], fg=menu_colors["fg"],
                          activebackground=menu_colors["activebackground"],
                          activeforeground=menu_colors["activeforeground"],
                          selectcolor=menu_colors["selectcolor"])
        submenu.add_command(label=t('context_menu.open_in_edsy'),
                            command=lambda: self._open_ship_build_in('edsy'))
        submenu.add_command(label=t('context_menu.open_in_coriolis'),
                            command=lambda: self._open_ship_build_in('coriolis'))
        submenu.add_command(label=t('context_menu.copy_ship_build'), command=self._copy_ship_build)
        label = pad + t('context_menu.current_ship_build') + "  ▸"
        parent_menu.add_cascade(label=label, menu=submenu)
        if not hasattr(self, '_ship_build_cascades'):
            self._ship_build_cascades = []
        self._ship_build_cascades.append((parent_menu, label))

    def _current_loadout(self):
        monitor = getattr(self, 'cargo_monitor', None)
        return getattr(monitor, 'latest_loadout', None) if monitor else None

    def _update_ship_build_cascades(self) -> None:
        state = "normal" if self._current_loadout() else "disabled"
        for menu, label in getattr(self, '_ship_build_cascades', []):
            # Looked up by label: the optional "Move to <ship>" entry shifts positions
            menu.entryconfig(label, state=state)

    def _open_ship_build_in(self, planner: str) -> None:
        loadout = self._current_loadout()
        if not loadout:
            return
        import webbrowser
        from route_planner import coriolis_url, edsy_url
        url = edsy_url(loadout) if planner == 'edsy' else coriolis_url(loadout)
        webbrowser.open(url)

    def _copy_ship_build(self) -> None:
        loadout = self._current_loadout()
        if not loadout:
            return
        from route_planner import build_slef
        self.clipboard_clear()
        self.clipboard_append(build_slef(loadout))
        self._ship_preset_done('build_copied')

    def _show_preset_menu(self, event) -> None:
        """Show context menu for presets or empty space"""
        try:
            self._update_ship_build_cascades()
            item = self.preset_list.identify_row(event.y)
            
            if not item:
                # Clicked on empty space - show limited menu
                self.preset_list.selection_remove(*self.preset_list.selection())
                self._preset_empty_menu.tk_popup(event.x_root, event.y_root)
                return
            
            # Check if this is a group header (has children)
            children = self.preset_list.get_children(item)
            if children:
                # It's a group header - show limited menu
                self.preset_list.selection_set(item)
                self.preset_list.focus(item)
                self._preset_empty_menu.tk_popup(event.x_root, event.y_root)
                return
            
            # It's a preset - show full menu
            self.preset_list.selection_set(item)
            self.preset_list.focus(item)
            values = self.preset_list.item(item, "values")
            if values:
                name = values[0]
                self._populate_announcement_preset_submenu(name)
                self._ship_auto_load_var.set(self._is_preset_auto_load(name))
                ship_type = self._parse_preset_ship_type(name)[0]
                assigned = self._load_ship_assignments()["presets"].get(name)
                current = self._current_ship_key()
                can_move = bool(current and current != assigned
                                and self._current_ship_preset_key() == ship_type.casefold())
                if self._preset_move_ship_shown:
                    self._preset_menu.delete(self._preset_move_index)
                if can_move:
                    self._preset_menu.insert_command(
                        self._preset_move_index,
                        label=MENU_CHECK_PAD + t('context_menu.move_preset_to_ship').format(ship=self._current_ship_label()),
                        command=self._move_preset_to_current_ship)
                self._preset_move_ship_shown = can_move
                self._preset_menu.entryconfig(self._preset_move_index + int(can_move),
                                              label=MENU_CHECK_PAD + t('context_menu.move_preset_to_all').format(ship_type=ship_type),
                                              state="normal" if assigned else "disabled")
            self._preset_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self._preset_menu.grab_release()
            self._preset_empty_menu.grab_release()

    def _on_ship_info_changed(self) -> None:
        """Called when CargoMonitor detects ship info change (LoadGame/Loadout events)"""
        self.after(0, self._handle_ship_info_changed)

    def _handle_ship_info_changed(self) -> None:
        self._refresh_limpet_minimum()
        if not getattr(self, '_ship_presets_ready', False):
            return
        if hasattr(self, 'prospector_panel') and self.prospector_panel:
            self.prospector_panel._update_ship_info_display()
        ships = self._load_ship_assignments()
        current = self._current_ship_key()
        if current in ships["labels"] and ships["labels"][current] != self._current_ship_label():
            ships["labels"][current] = self._current_ship_label()
            self._save_ship_assignments(ships)
            self._refresh_preset_list()
        ship_key = self._current_ship_preset_key()
        ship_identity = (ship_key, self.cargo_monitor.commander_id, self.cargo_monitor.ship_id)
        previous_ship = getattr(self, '_last_auto_load_ship', None)
        if not ship_key or ship_identity == previous_ship:
            return
        self._last_auto_load_ship = ship_identity
        name = ships["auto_load"].get(current)
        if not (name and ships["presets"].get(name) == current and os.path.exists(self._settings_path(name))):
            name = self._load_ship_preset_auto_load().get(ship_key)
        if name and os.path.exists(self._settings_path(name)) and self._load_ship_preset(name):
            previous_ship_key = previous_ship[0] if previous_ship else None
            self._select_preset_by_name(name, collapse_ship_key=previous_ship_key)

    def _current_ship_preset_key(self) -> Optional[str]:
        ship_type = self.cargo_monitor.ship_type
        return self._parse_preset_ship_type(ship_type)[0].casefold() if ship_type else None

    def _load_ship_preset_auto_load(self) -> dict:
        from config import load_ship_preset_auto_load, save_ship_preset_auto_load
        assignments = load_ship_preset_auto_load()
        by_type = {self._parse_preset_ship_type(name)[0].casefold(): name
                   for name in assignments.values()}
        if by_type != assignments:
            save_ship_preset_auto_load(by_type)
        return by_type

    def _toggle_ship_preset_auto_load(self) -> None:
        from config import save_ship_preset_auto_load
        name = self._get_selected_preset()
        if not name:
            return
        ships = self._load_ship_assignments()
        assigned = ships["presets"].get(name)
        if assigned:
            if self._ship_auto_load_var.get():
                ships["auto_load"][assigned] = name
            elif ships["auto_load"].get(assigned) == name:
                del ships["auto_load"][assigned]
            self._save_ship_assignments(ships)
            return
        ship_key = self._parse_preset_ship_type(name)[0].casefold()
        assignments = self._load_ship_preset_auto_load()
        if self._ship_auto_load_var.get():
            assignments[ship_key] = name
        else:
            assignments.pop(ship_key, None)
        save_ship_preset_auto_load(assignments)

    def _update_ship_auto_load_assignments(self, old_name: str, new_name: Optional[str]) -> None:
        from config import save_ship_preset_auto_load
        assignments = self._load_ship_preset_auto_load()
        for ship_key, name in list(assignments.items()):
            if name == old_name:
                del assignments[ship_key]
                if new_name:
                    assignments[self._parse_preset_ship_type(new_name)[0].casefold()] = new_name
        save_ship_preset_auto_load(assignments)

        ships = self._load_ship_assignments()
        assigned = ships["presets"].pop(old_name, None)
        if not assigned:
            return
        auto_load = ships["auto_load"].get(assigned) == old_name
        if auto_load:
            del ships["auto_load"][assigned]
        # A renamed preset stays with its ship only while it is still for that ship's type
        old_type = self._parse_preset_ship_type(old_name)[0].casefold()
        if new_name and self._parse_preset_ship_type(new_name)[0].casefold() == old_type:
            ships["presets"][new_name] = assigned
            if auto_load:
                ships["auto_load"][assigned] = new_name
        self._save_ship_assignments(ships)

    # ---------- Per-ship presets ----------
    def _load_ship_assignments(self) -> dict:
        from config import load_ship_preset_ships
        return load_ship_preset_ships()

    def _save_ship_assignments(self, ships: dict) -> None:
        from config import save_ship_preset_ships
        used = set(ships["presets"].values())
        ships["labels"] = {k: v for k, v in ships["labels"].items() if k in used}
        ships["auto_load"] = {k: v for k, v in ships["auto_load"].items() if k in used}
        save_ship_preset_ships(ships)

    def _current_ship_key(self) -> Optional[str]:
        monitor = getattr(self, 'cargo_monitor', None)
        if not monitor or not monitor.commander_id or monitor.ship_id is None:
            return None
        return f"{monitor.commander_id}:{monitor.ship_id}"

    def _current_ship_label(self) -> str:
        monitor = self.cargo_monitor
        name = (monitor.ship_name or "").strip()
        ident = (monitor.ship_ident or "").strip()
        if name and ident:
            return f"{name} ({ident})"
        return name or ident or t('context_menu.unnamed_ship').format(id=monitor.ship_id)

    def _ship_label(self, ship_key: str, ships: dict) -> str:
        return ships["labels"].get(ship_key) or t('context_menu.unnamed_ship').format(id=ship_key.split(":")[-1])

    def _is_preset_auto_load(self, name: str) -> bool:
        ships = self._load_ship_assignments()
        assigned = ships["presets"].get(name)
        if assigned:
            return ships["auto_load"].get(assigned) == name
        ship_key = self._parse_preset_ship_type(name)[0].casefold()
        return self._load_ship_preset_auto_load().get(ship_key) == name

    def _place_new_preset_on_current_ship(self, name: str) -> None:
        # Only once the player organises this ship type per ship; single-ship owners keep the flat list
        current = self._current_ship_key()
        ship_type = self._parse_preset_ship_type(name)[0].casefold()
        if not current or self._current_ship_preset_key() != ship_type:
            return
        ships = self._load_ship_assignments()
        if not any(self._parse_preset_ship_type(n)[0].casefold() == ship_type for n in ships["presets"]):
            return
        ships["presets"][name] = current
        ships["labels"][current] = self._current_ship_label()
        self._save_ship_assignments(ships)

    def _move_preset_to_current_ship(self) -> None:
        name = self._get_selected_preset()
        current = self._current_ship_key()
        if not name or not current:
            return
        self._move_preset(name, current)

    def _move_preset_to_ship_type(self) -> None:
        name = self._get_selected_preset()
        if name:
            self._move_preset(name, None)

    def _move_preset(self, name: str, ship: Optional[str]) -> None:
        # Auto-load does not follow a moved preset; the player ticks it again in its new place
        if self._is_preset_auto_load(name):
            self._update_ship_auto_load_assignments(name, None)
        ships = self._load_ship_assignments()
        if ship:
            ships["presets"][name] = ship
            ships["labels"][ship] = self._current_ship_label()
        else:
            ships["presets"].pop(name, None)
        self._save_ship_assignments(ships)
        self._refresh_preset_list()
        self._select_preset_by_name(name)
    

    def _import_all_from_txt(self) -> None:
        """Import all VoiceAttack settings from Variables folder on startup"""
        print("[STARTUP] Importing VoiceAttack settings from Variables folder...")
        print(f"[STARTUP] Variables path: {self.vars_dir}")
        
        # Set flag to prevent auto-save during import
        self._importing = True
        
        found: List[str] = []
        missing: List[str] = []
        try:
            # Firegroups + buttons
            for tool in TOOL_ORDER:
                fg_name = VA_VARS[tool]["fg"]
                btn_name = VA_VARS[tool]["btn"]

                if fg_name:
                    raw = self._read_var_text(fg_name)
                    if raw is not None:
                        val = NATO_REVERSE.get(raw.upper(), raw.upper())
                        if val in FIREGROUPS:
                            self.tool_fg[tool].set(val)
                            found.append(fg_name)
                        else:
                            missing.append(fg_name)
                    else:
                        missing.append(fg_name)

                if btn_name:
                    rawb = self._read_var_text(btn_name)
                    if rawb is not None:
                        s = rawb.strip().lower()
                        btn = 1 if s == "primary" else 2 if s == "secondary" else None
                        if btn is None:
                            try:
                                num = int(s)
                                if num in (1, 2):
                                    btn = num
                            except Exception:
                                btn = None
                        if btn in (1, 2):
                            self.tool_btn[tool].set(btn)
                            found.append(btn_name)
                        else:
                            missing.append(btn_name)
                    else:
                        missing.append(btn_name)

            # Toggles
            for name, (fname, _help) in TOGGLES.items():
                base = os.path.splitext(fname)[0]
                raw = self._read_var_text(base)
                if raw is not None:
                    try:
                        if name == "Auto Honk":
                            self.toggle_vars[name].set(1 if raw.strip().lower() == "enabled" else 0)
                        elif name == "Headtracker Docking Control":
                            self.toggle_vars[name].set(1 if raw.strip() == "1" else 0)
                        else:
                            self.toggle_vars[name].set(int(raw))
                        found.append(fname)
                    except Exception:
                        missing.append(fname)
                else:
                    missing.append(fname)

            # Timers
            for name, (fname, lo, hi, _help) in TIMERS.items():
                base = os.path.splitext(fname)[0]
                raw = self._read_var_text(base)
                if raw is not None:
                    try:
                        val = float(raw) if name in self._DECIMAL_TIMERS else int(raw)
                        if lo <= val <= hi:
                            self.timer_vars[name].set(val)
                            found.append(fname)
                        else:
                            missing.append(fname)
                    except Exception:
                        missing.append(fname)
                else:
                    missing.append(fname)

            # Announcement Toggles  
            for name, (fname, _help) in ANNOUNCEMENT_TOGGLES.items():
                # Skip items with no txt file (config.json only)
                if fname is None:
                    continue
                    
                base = os.path.splitext(fname)[0]
                raw = self._read_var_text(base)
                if raw is not None:
                    try:
                        value = int(raw)
                        self.announcement_vars[name].set(value)
                        found.append(fname)
                    except Exception:
                        missing.append(fname)
                else:
                    missing.append(fname)

            # Laser Mining Extra Repeat Count
            if hasattr(self, 'laser_extra_repeat_var'):
                repeat_count_file = "laserminingextra_count"
                print(f"[IMPORT DEBUG] vars_dir = {self.vars_dir}")
                raw = self._read_var_text(repeat_count_file)
                print(f"[IMPORT DEBUG] Read {repeat_count_file}: '{raw}'")
                if raw is not None:
                    try:
                        count = int(raw)
                        # Clamp to valid range (1-10)
                        count = max(1, min(10, count))
                        self.laser_extra_repeat_var.set(count)
                        # Update status label
                        if hasattr(self, 'laser_extra_status_label'):
                            times_text = t('voiceattack.time') if count == 1 else t('voiceattack.times')
                            self.laser_extra_status_label.config(text=f"({t('voiceattack.will_run')} {count} {times_text})")
                        found.append(f"{repeat_count_file}.txt")
                        print(f"[IMPORT] Loaded laser extra repeat count: {count}")
                    except Exception as e:
                        missing.append(f"{repeat_count_file}.txt")
                        log.error(f"[IMPORT] Error loading laser extra repeat count: {e}")
                else:
                    missing.append(f"{repeat_count_file}.txt")

            # Prospector Delay
            if hasattr(self, 'prospector_delay_var'):
                prospector_delay_file = "delayprospector"
                raw = self._read_var_text(prospector_delay_file)
                if raw is not None:
                    try:
                        delay = float(raw)
                        # Clamp to valid range (0.0-6.0)
                        delay = max(0.0, min(6.0, delay))
                        self.prospector_delay_var.set(delay)
                        found.append(f"{prospector_delay_file}.txt")
                        print(f"[IMPORT] Loaded prospector delay: {delay:.1f}s")
                    except Exception as e:
                        missing.append(f"{prospector_delay_file}.txt")
                        log.error(f"[IMPORT] Error loading prospector delay: {e}")
                else:
                    missing.append(f"{prospector_delay_file}.txt")

            # Thrust Key Hold Duration
            if hasattr(self, 'thrust_upduration_var'):
                thrust_upduration_file = "thrustUpduration"
                raw = self._read_var_text(thrust_upduration_file)
                if raw is not None:
                    try:
                        delay = float(raw)
                        delay = max(0.5, min(3.5, delay))
                        self.thrust_upduration_var.set(delay)
                        found.append(f"{thrust_upduration_file}.txt")
                        print(f"[IMPORT] Loaded thrust upduration: {delay:.1f}s")
                    except Exception as e:
                        missing.append(f"{thrust_upduration_file}.txt")
                        log.error(f"[IMPORT] Error loading thrust upduration: {e}")
                else:
                    missing.append(f"{thrust_upduration_file}.txt")

            # Thrust Closed Timing
            if hasattr(self, 'thrust_closed_var'):
                thrust_closed_file = "thrustScoopClosed"
                raw = self._read_var_text(thrust_closed_file)
                if raw is not None:
                    try:
                        delay = float(raw)
                        # Clamp to valid range (0.0-5.0)
                        delay = max(0.0, min(5.0, delay))
                        self.thrust_closed_var.set(delay)
                        found.append(f"{thrust_closed_file}.txt")
                        print(f"[IMPORT] Loaded thrust closed: {delay:.1f}s")
                    except Exception as e:
                        missing.append(f"{thrust_closed_file}.txt")
                        log.error(f"[IMPORT] Error loading thrust closed: {e}")
                else:
                    missing.append(f"{thrust_closed_file}.txt")

            # Thrust Open Timing
            if hasattr(self, 'thrust_open_var'):
                thrust_open_file = "thrustScoopOpen"
                raw = self._read_var_text(thrust_open_file)
                if raw is not None:
                    try:
                        delay = float(raw)
                        # Clamp to valid range (1.0-5.0)
                        delay = max(1.0, min(5.0, delay))
                        self.thrust_open_var.set(delay)
                        found.append(f"{thrust_open_file}.txt")
                        print(f"[IMPORT] Loaded thrust open: {delay:.1f}s")
                    except Exception as e:
                        missing.append(f"{thrust_open_file}.txt")
                        log.error(f"[IMPORT] Error loading thrust open: {e}")
                else:
                    missing.append(f"{thrust_open_file}.txt")

            msg = f"Imported {len(found)} VoiceAttack values"
            if missing:
                msg += f"; {len(missing)} missing/invalid"
            self._set_status(msg, 5000)  # Show for 5 seconds
            
            # Print import summary to console prominently
            print(f"")
            print(f"========== VOICEATTACK IMPORT COMPLETE ==========")
            print(f"[STARTUP] Imported {len(found)} values from Variables folder")
            if missing:
                print(f"[STARTUP] Missing files: {missing}")
        except Exception as e:
            log.error(f"[STARTUP] Import failed with error: {e}")
            import traceback
            traceback.print_exc()
            messagebox.showerror("Import failed", str(e))
        finally:
            # Clear import flag
            self._importing = False

    def _save_all_to_txt(self) -> None:
        try:
            # Firegroups + buttons
            for tool in TOOL_ORDER:
                fg_name = VA_VARS[tool]["fg"]
                btn_name = VA_VARS[tool]["btn"]

                if fg_name:
                    letter = self.tool_fg[tool].get()
                    if letter in FIREGROUPS:
                        self._write_var_text(fg_name, NATO.get(letter, letter))

                if btn_name:
                    v = self.tool_btn[tool].get()
                    if v in (1, 2):
                        self._write_var_text(btn_name, "primary" if v == 1 else "secondary")

            # Toggles
            for name, (fname, _help) in TOGGLES.items():
                base = os.path.splitext(fname)[0]
                if name == "Auto Honk":
                    val = "enabled" if self.toggle_vars[name].get() else "disabled"
                    self._write_var_text(base, val)
                elif name == "Headtracker Docking Control":
                    self._write_var_text(base, "1" if self.toggle_vars[name].get() else "0")
                else:
                    self._write_var_text(base, str(self.toggle_vars[name].get()))

            # Announcement Toggles - now handled by config.json only, skip .txt files
            # Save announcement preferences to config.json
            self._save_announcement_preferences()

            # Timers (clamped to allowed range)
            for name, spec in TIMERS.items():
                fname, lo, hi, _help = spec
                base = os.path.splitext(fname)[0]
                try:
                    raw = self.timer_vars[name].get()
                    raw = round(raw, 1) if name in self._DECIMAL_TIMERS else int(raw)
                except Exception:
                    raw = lo
                val = max(lo, min(hi, raw))
                self.timer_vars[name].set(val)
                self._write_var_text(base, str(val))

            # Laser Mining Extra Repeat Count
            if hasattr(self, 'laser_extra_repeat_var'):
                try:
                    count = self.laser_extra_repeat_var.get()
                    # Clamp to valid range (1-10)
                    count = max(1, min(10, count))
                    self._write_var_text("laserminingextra_count", str(count))
                    print(f"[SAVE] Saved laser extra repeat count: {count}")
                except Exception as e:
                    log.error(f"[SAVE] Error saving laser extra repeat count: {e}")

            self._set_status("Settings saved to VoiceAttack Variables.")
        except Exception as e:
            messagebox.showerror("Save failed", str(e))

    def _current_mapping(self) -> Dict[str, Any]:
        # Exclude Core/Non-Core settings from ship presets
        announcement_settings = {}
        for k, v in self.announcement_vars.items():
            if k not in ("Core Asteroids", "Non-Core Asteroids"):
                announcement_settings[k] = v.get()
        
        preset_data = {
            "Firegroups": {
                t: {"fg": self.tool_fg[t].get(),
                    "btn": (self.tool_btn[t].get() if t in self.tool_btn else None)}
                for t in TOOL_ORDER
            },
            "Toggles": {k: v.get() for k, v in self.toggle_vars.items() if k not in PRESET_EXCLUDED_TOGGLES},
            "Announcements": announcement_settings,
            "Timers": {k: v.get() for k, v in self.timer_vars.items()},
        }
        
        # Add laser mining extra repeat count if available
        if hasattr(self, 'laser_extra_repeat_var'):
            preset_data["LaserExtraRepeatCount"] = self.laser_extra_repeat_var.get()
        
        # Add prospector delay if available
        if hasattr(self, 'prospector_delay_var'):
            preset_data["ProspectorDelay"] = self.prospector_delay_var.get()

        # Add linked announcement preset slot
        if self._active_ship_announcement_slot:
            preset_data["AnnouncementPresetSlot"] = self._active_ship_announcement_slot
        
        # Add thrust timing values if available
        if hasattr(self, 'thrust_upduration_var'):
            preset_data["ThrustUpDuration"] = self.thrust_upduration_var.get()
        if hasattr(self, 'thrust_closed_var'):
            preset_data["ThrustClosed"] = self.thrust_closed_var.get()
        if hasattr(self, 'thrust_open_var'):
            preset_data["ThrustOpen"] = self.thrust_open_var.get()
        
        return preset_data

    def _apply_mapping(self, data: Dict[str, Any]) -> None:
        for tool, spec in data.get("Firegroups", {}).items():
            fg = spec.get("fg")
            if isinstance(fg, str) and fg in FIREGROUPS and tool in self.tool_fg:
                self.tool_fg[tool].set(fg)
            btn = spec.get("btn")
            if tool in self.tool_btn and isinstance(btn, int) and btn in (1, 2):
                self.tool_btn[tool].set(btn)
        toggles_data = data.get("Toggles", {}).copy()
        for old_key in ("Target", "Auto Deselect Target"):
            if old_key in toggles_data:
                toggles_data.setdefault("Auto Deselect Prospector", toggles_data.pop(old_key))
        for k, v in toggles_data.items():
            if k in self.toggle_vars and k not in PRESET_EXCLUDED_TOGGLES:
                self.toggle_vars[k].set(int(v))
        # Toggles missing from an older preset default to off, so a discarded
        # in-memory change doesn't survive after re-loading the preset
        for k in self.toggle_vars:
            if k not in toggles_data and k not in PRESET_EXCLUDED_TOGGLES:
                self.toggle_vars[k].set(0)
        
        # Handle announcements: if section exists, load it; if not, set all to disabled (0)
        # BUT exclude Core/Non-Core settings from ship presets
        announcements_data = data.get("Announcements", {})
        if announcements_data:
            # Load announcement settings from preset (excluding Core/Non-Core)
            for k, v in announcements_data.items():
                if k in self.announcement_vars and k not in ("Core Asteroids", "Non-Core Asteroids"):
                    self.announcement_vars[k].set(int(v))
        else:
            # No announcements in preset (old preset): set non-Core/Non-Core to disabled for consistency
            for k in self.announcement_vars:
                if k not in ("Core Asteroids", "Non-Core Asteroids"):
                    self.announcement_vars[k].set(0)
        
        for k, v in data.get("Timers", {}).items():
            # Migrate old timer key to new key
            if k == "Delay before selecting prospector target after laser mining":
                k = "Delay before targeting the prospector after launching"
            if k == "Duration for additional laser periods (per cycle)":
                k = "Duration for repeated mining cycles (per cycle)"
            if k == "Boost Interval (For Core Mining Boost sequense )":
                k = "Boost Interval (Core Mining)"
            if k in self.timer_vars:
                self.timer_vars[k].set(float(v) if k in self._DECIMAL_TIMERS else int(v))

        # Load laser mining extra repeat count if available
        if "LaserExtraRepeatCount" in data and hasattr(self, 'laser_extra_repeat_var'):
            try:
                count = int(data["LaserExtraRepeatCount"])
                # Clamp to valid range (1-10)
                count = max(1, min(10, count))
                self.laser_extra_repeat_var.set(count)
                # Update the status label
                if hasattr(self, 'laser_extra_status_label'):
                    times_text = t('voiceattack.time') if count == 1 else t('voiceattack.times')
                    self.laser_extra_status_label.config(text=f"({t('voiceattack.will_run')} {count} {times_text})")
                print(f"[PRESET] Loaded laser extra repeat count: {count}")
            except Exception as e:
                log.error(f"[PRESET] Error loading laser extra repeat count: {e}")
        
        # Load linked announcement preset slot
        self._active_ship_announcement_slot = data.get("AnnouncementPresetSlot") or None

        # Load prospector delay if available
        if "ProspectorDelay" in data and hasattr(self, 'prospector_delay_var'):
            try:
                delay = float(data["ProspectorDelay"])
                # Clamp to valid range (0.0-6.0)
                delay = max(0.0, min(6.0, delay))
                self.prospector_delay_var.set(delay)
                self._save_prospector_delay()
                print(f"[PRESET] Loaded prospector delay: {delay:.1f}s")
            except Exception as e:
                log.error(f"[PRESET] Error loading prospector delay: {e}")
        
        # Load thrust key hold duration if available
        if "ThrustUpDuration" in data and hasattr(self, 'thrust_upduration_var'):
            try:
                delay = float(data["ThrustUpDuration"])
                delay = max(0.5, min(3.5, delay))
                self.thrust_upduration_var.set(delay)
                self._save_thrust_upduration()
                print(f"[PRESET] Loaded thrust up duration: {delay:.1f}s")
            except Exception as e:
                log.error(f"[PRESET] Error loading thrust up duration: {e}")

        # Load thrust closed timing if available
        if "ThrustClosed" in data and hasattr(self, 'thrust_closed_var'):
            try:
                delay = float(data["ThrustClosed"])
                # Clamp to valid range (0.0-5.0)
                delay = max(0.0, min(5.0, delay))
                self.thrust_closed_var.set(delay)
                self._save_thrust_closed()
                print(f"[PRESET] Loaded thrust closed timing: {delay:.1f}s")
            except Exception as e:
                log.error(f"[PRESET] Error loading thrust closed timing: {e}")
        
        # Load thrust open timing if available
        if "ThrustOpen" in data and hasattr(self, 'thrust_open_var'):
            try:
                delay = float(data["ThrustOpen"])
                # Clamp to valid range (1.0-5.0)
                delay = max(1.0, min(5.0, delay))
                self.thrust_open_var.set(delay)
                self._save_thrust_open()
                print(f"[PRESET] Loaded thrust open timing: {delay:.1f}s")
            except Exception as e:
                log.error(f"[PRESET] Error loading thrust open timing: {e}")
        
        # IMPORTANT: Save all loaded values to Variables folder immediately
        self._save_all_to_txt()
        self._ship_preset_done('loaded')
