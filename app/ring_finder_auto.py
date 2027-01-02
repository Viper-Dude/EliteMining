# -*- coding: utf-8 -*-
"""
Hotspots Finder automation: journal listener, Auto Search on jump, Auto Prices
prefetch and overlay state, the Auto Options menu and the saved auto states.
Mixed into RingFinder (ring_finder.py).
"""
import logging
import os
import threading
import tkinter as tk
from typing import Dict, List

try:
    from localization import t
except Exception:
    def t(key, **kwargs):
        return key

# Same logger name as ring_finder.py so log lines keep their source
log = logging.getLogger('ring_finder')


class RingFinderAutoMixin:
    def _setup_status_monitoring(self):
        """Setup journal monitoring for auto-search functionality"""
        try:
            if self.prospector_panel and hasattr(self.prospector_panel, 'journal_dir'):
                # Get current system from prospector panel for initialization
                self.last_monitored_system = getattr(self.prospector_panel, 'last_system', None)
                
                # Hook into the existing journal monitoring system via cargo monitor
                if hasattr(self.prospector_panel, 'main_app') and self.prospector_panel.main_app:
                    cargo_monitor = getattr(self.prospector_panel.main_app, 'cargo_monitor', None)
                    if cargo_monitor:
                        cargo_monitor.add_journal_listener(self._on_journal_events)
        except Exception as e:
            pass

    def _on_journal_events(self, events):
        for event in events:
            self._check_journal_event_for_auto_search(event)

    def _check_journal_event_for_auto_search(self, event: dict):
        """Check journal events for FSD jumps and trigger auto-search / price prefetch"""
        event_type = event.get("event", "")

        # Track supercruise from the jump arrival until the next drop - FSDJump has no
        # SupercruiseEntry event, and the Auto Prices overlay is only meant for that window.
        # Runs even with Auto-Search and Auto Prices off, so prices still showing from before are cleared on the drop.
        if event_type == "FSDJump":
            self._in_sc_since_jump = True
        elif event_type in ("SupercruiseExit", "Location"):
            self._in_sc_since_jump = False
            if getattr(self, '_prices_overlay_active', False):
                try:
                    self._hide_prices_overlay()
                except Exception:
                    log.exception("[OVERLAY] hiding the Auto Prices overlay failed")

        # Also before the return below: the VR window drops the previous system's results on every arrival
        if event_type in ("FSDJump", "CarrierJump", "Location"):
            vr_window = getattr(getattr(getattr(self, 'prospector_panel', None), 'main_app', None), 'vr_window', None)
            if vr_window is not None:
                vr_window.set_system(event.get("StarSystem"), jumped=event_type != "Location")

        if not self.auto_search_var.get() and not self.prefetch_prices_var.get():
            return

        try:
            # Log ALL events that contain StarSystem for debugging
            if 'StarSystem' in event:
                current_system = event.get("StarSystem")
                print(f"[AUTO-SEARCH DEBUG] Event '{event_type}' has StarSystem: {current_system}, Last Monitored: {self.last_monitored_system}")

            # Price lookups are the slow part of Auto Prices, so start them while the FSD charges;
            # a cancelled jump only wastes one lookup
            if event_type == "StartJump" and event.get("JumpType") == "Hyperspace":
                destination = event.get("StarSystem")
                if destination and destination != self.last_monitored_system and self.prefetch_prices_var.get():
                    self._prefetch_prices_new_system(destination)

            # ONLY trigger on FSDJump (jump events), NOT on Scan/SAASignalsFound!
            if event_type == "FSDJump":
                current_system = event.get("StarSystem")
                star_pos = event.get("StarPos")
                print(f"[AUTO-SEARCH] FSDJump detected: {current_system}")
                if current_system and current_system != self.last_monitored_system:
                    print(f"[AUTO-SEARCH] ✓ NEW SYSTEM: {current_system} (was: {self.last_monitored_system})")
                    self.last_monitored_system = current_system
                    # Cache coordinates from FSDJump event so search_hotspots finds them immediately
                    if star_pos and len(star_pos) == 3:
                        self.systems_data[current_system.lower()] = {'x': star_pos[0], 'y': star_pos[1], 'z': star_pos[2]}
                        print(f"[AUTO-SEARCH] Cached coords from FSDJump: {star_pos}")
                    # Schedule auto-search in main thread
                    if self.auto_search_var.get():
                        self.parent.after(1000, lambda: self._auto_search_new_system(current_system))
                    pending = getattr(self, '_pending_auto_prices', None)
                    self._pending_auto_prices = None
                    if self.prefetch_prices_var.get():
                        if pending and pending[0] == current_system:
                            self.parent.after(1000, lambda: self._present_auto_prices(*pending))
                        else:
                            # Still fetching from StartJump: the debounce skips this and the worker presents on finish
                            self.parent.after(1000, lambda: self._prefetch_prices_new_system(current_system))
                else:
                    print(f"[AUTO-SEARCH] ✗ SAME SYSTEM: already in {current_system}")

        except Exception as e:
            log.error(f"[AUTO-SEARCH ERROR] {e}")  # Log errors instead of silent fail

    def _auto_search_new_system(self, system_name: str):
        """Auto-populate reference system and trigger search silently"""
        if self._search_in_progress:
            # Changing the name or filters now would show the running search under the new system
            log.info(f"[AUTO-SEARCH] Skipped {system_name}: a search is already running")
            return
        try:
            import time
            self._system_jump_time = time.time()  # Track when we jumped
            # Update reference system field
            self._system_ac.suppress()
            self.system_var.set(system_name)
            self._system_ac.unsuppress()
            self._system_ac.hide()
            
            # Reset the CargoMonitor's refresh tracking so rings in new system can refresh
            if hasattr(self, 'prospector_panel') and self.prospector_panel:
                main_app = getattr(self.prospector_panel, 'main_app', None)
                if main_app and hasattr(main_app, 'cargo_monitor'):
                    cargo_monitor = main_app.cargo_monitor
                    cargo_monitor._last_refreshed_rings = set()
            
            # Reset filters before auto-search so results aren't filtered from previous session
            self._reset_filters(keep_data_source=True)

            # Trigger search with database only (don't query Spansh on auto-search)
            self._show_search_overlay(system_name)
            self.search_hotspots(force_database=True)
                
        except Exception:
            # Let the user search manually if auto-search fails
            log.exception("Ring Finder auto-search failed")

    def _prefetch_prices_new_system(self, system_name: str):
        """On jump, prefetch live sell prices for the new system's own hotspot minerals
        (same minerals Rank Minerals would look up) so a later manual lookup is instant.
        Debounced per system - a jump into the same system twice in a row won't re-fetch."""
        if getattr(self, '_last_prefetched_system', None) == system_name:
            return
        self._last_prefetched_system = system_name

        try:
            from config import load_also_check_minerals
            always_check = set(load_also_check_minerals())
        except Exception:
            always_check = set()
        # The hotspot read runs off the UI thread: a locked database can wait up to 30 s, freezing the app and its overlays
        threading.Thread(target=self._prefetch_prices_lookup, args=(system_name, always_check), daemon=True).start()

    def _prefetch_prices_lookup(self, system_name: str, always_check: set):
        """Background: read the new system's hotspot minerals, then fetch their prices on this same thread."""
        try:
            hotspot_rows = self.user_db.get_system_hotspots(system_name)
        except Exception:
            hotspot_rows = []
        if not hotspot_rows:
            return

        materials = list(dict.fromkeys(
            self._expand_abbreviated_materials(row['material_name'])
            for row in hotspot_rows if row.get('material_name')
        ))
        if not materials:
            return

        # Ring type(s) each hotspot mineral was actually found in, in this system - see
        # _rank_all_minerals_for_system for why this matters (Platinum etc).
        mineral_ring_types: Dict[str, set] = {}
        for row in hotspot_rows:
            mat = row.get('material_name')
            rt = row.get('ring_type')
            if mat and rt:
                mineral_ring_types.setdefault(self._expand_abbreviated_materials(mat), set()).add(rt)

        # Non-hotspot minerals (e.g. Osmium) mineable somewhere in this system, based on
        # its known ring types - same "Also check" picker as "Rank Minerals in Entire
        # System", offered here too since this popup is the same system-wide scope.
        ring_types_present = {row['ring_type'] for row in hotspot_rows if row.get('ring_type')}
        extra_candidates = sorted(dict.fromkeys(
            mat for ring_type in ring_types_present
            for mat in self.NON_HOTSPOT_RING_MINERALS.get(ring_type, [])
            if mat not in materials
        ))
        for mat in extra_candidates:
            mineral_ring_types[mat] = {rt for rt in ring_types_present
                                        if mat in self.NON_HOTSPOT_RING_MINERALS.get(rt, [])}

        # Minerals the user previously ticked in "Also check" - fetch them upfront on
        # every jump too, so they're already in the ranked table without reopening the
        # picker each time.
        preselected_extras = [mat for mat in extra_candidates if mat in always_check]
        fetch_materials = materials + preselected_extras

        self._prefetch_prices_worker(system_name, fetch_materials, extra_candidates, mineral_ring_types)

    def _prefetch_prices_worker(self, system_name: str, materials: List[str], extra_candidates: List[str] = None, mineral_ring_types: Dict[str, set] = None):
        """Background worker: fetch and cache best sell price per mineral for a prefetched system."""
        from marketplace_api import MarketplaceAPI
        from concurrent.futures import ThreadPoolExecutor

        results = []
        with ThreadPoolExecutor(max_workers=len(materials)) as pool:
            # search_buyers (Ardent's /imports) - stations that buy this commodity FROM
            # the player, i.e. where a miner can actually sell it.
            # Same 7-day window as Rank Minerals/Find Best Mining System - keeping this
            # tighter just meant a jump-triggered prefetch could cache an empty result
            # that Rank Minerals would then reuse instead of searching again.
            futures = {pool.submit(MarketplaceAPI.search_buyers, mat, system_name, None, 7, False): mat for mat in materials}
            for future in futures:
                mat = futures[future]
                try:
                    rows = future.result()
                except Exception:
                    rows = []
                priced_rows = [r for r in rows if r.get('sellPrice', 0) > 0]
                best = max(priced_rows, key=lambda r: r.get('sellPrice', 0)) if priced_rows else None
                results.append((mat, best, priced_rows))

        results.sort(key=lambda r: r[1].get('sellPrice', 0) if r[1] else -1, reverse=True)
        if not hasattr(self, '_prefetched_prices'):
            self._prefetched_prices = {}
        self._prefetched_prices[system_name] = results

        self.parent.after(0, lambda: self._on_auto_prices_ready(system_name, results, extra_candidates, mineral_ring_types))

    def _show_auto_options_menu(self):
        """Auto Options dropdown: Auto-Search, Auto Switch, Auto Prices, plus an Auto Prices Options submenu
        (show on overlay, in-system prices only). Hovering an entry shows its tooltip text in the status line."""
        from config import load_pp_mode, save_pp_mode, scaled_font, scaled_px
        in_system_var = tk.BooleanVar(value=load_pp_mode())

        def on_in_system_toggle():
            save_pp_mode(in_system_var.get())
            main_app = getattr(getattr(self, 'prospector_panel', None), 'main_app', None)
            settings_var = getattr(main_app, 'auto_prices_in_system', None)
            if settings_var is not None and settings_var.get() != in_system_var.get():
                settings_var.set(in_system_var.get())

        colors = dict(bg=self.context_menu.cget('bg'), fg=self.context_menu.cget('fg'),
                      activebackground=self.context_menu.cget('activebackground'),
                      activeforeground=self.context_menu.cget('activeforeground'),
                      selectcolor="#ff9a32")
        menu = tk.Menu(self.parent, tearoff=0, font=scaled_font(9), **colors)
        sub = tk.Menu(menu, tearoff=0, font=scaled_font(9), **colors)
        # Enable Text Overlay is the master switch, as in Settings
        main_app = getattr(getattr(self, 'prospector_panel', None), 'main_app', None)
        master_var = getattr(main_app, 'text_overlay_enabled', None)
        overlay_state = "normal" if master_var is None or master_var.get() else "disabled"
        sub.add_checkbutton(label=t('ring_finder.prices_overlay'), variable=self.prices_overlay_var,
                            command=self._save_prices_overlay_state, state=overlay_state)
        sub.add_checkbutton(label=t('settings.overlay_auto_prices_in_system'), variable=in_system_var,
                            command=on_in_system_toggle)
        sub.add_checkbutton(label=t('ring_finder.prices_return_to_hotspots'), variable=self.prices_return_var,
                            command=self._save_prices_return_state)

        # The leading spaces keep the Windows check mark off the first letter at higher display scaling
        pad = "  "
        menu.add_checkbutton(label=pad + t('ring_finder.auto_search'), variable=self.auto_search_var,
                             command=self._on_auto_search_toggle)
        menu.add_checkbutton(label=pad + t('ring_finder.auto_switch_tabs'), variable=self.auto_switch_tabs_var,
                             command=self._on_auto_switch_tabs_toggle)
        menu.add_checkbutton(label=pad + t('ring_finder.prefetch_prices'), variable=self.prefetch_prices_var,
                             command=self._save_prefetch_prices_state,
                             state="normal" if self.auto_search_var.get() else "disabled")
        menu.add_separator()
        menu.add_cascade(label=pad + t('ring_finder.auto_prices_options'), menu=sub)

        tips = [t('ring_finder.auto_search_tooltip'), t('ring_finder.auto_switch_tooltip'),
                t('ring_finder.prefetch_prices_tooltip'), "", t('ring_finder.auto_prices_options_tooltip')]

        def on_select(event):
            try:
                idx = menu.index("active")
            except Exception:
                idx = None
            if isinstance(idx, int) and idx < len(tips):
                self._auto_options_tip_label.config(text=tips[idx])
            else:
                self._auto_options_tip_label.config(text="")

        # Tooltips don't show over menu entries, so show the hovered entry's text in a small label under the button.
        tip_label = getattr(self, '_auto_options_tip_label', None)
        if tip_label is None or not tip_label.winfo_exists():
            tip_label = tk.Label(self.parent.winfo_toplevel(), text="", justify="left", anchor="w",
                                 bg="#2b2b2b", fg="#e0e0e0", bd=1, relief="solid",
                                 font=scaled_font(8), wraplength=scaled_px(460), padx=6, pady=4)
            self._auto_options_tip_label = tip_label

        import tkinter.font as tkfont
        _mf = tkfont.Font(root=self.parent, font=scaled_font(9))
        menu_text_w = max(_mf.measure(t(k)) for k in ('ring_finder.auto_search', 'ring_finder.auto_switch_tabs',
                                                     'ring_finder.prefetch_prices', 'ring_finder.auto_prices_options')) + scaled_px(70)

        def on_select_show(event):
            on_select(event)
            text = tip_label.cget('text')
            if text:
                btn = self.auto_options_btn
                top = btn.winfo_toplevel()
                btn_x = btn.winfo_rootx() - top.winfo_rootx()
                x = btn_x + max(btn.winfo_width(), menu.winfo_width(), menu.winfo_reqwidth(), menu_text_w) + scaled_px(24)
                y = btn.winfo_rooty() - top.winfo_rooty() + btn.winfo_height()
                tip_label.update_idletasks()
                if x + tip_label.winfo_reqwidth() > top.winfo_width():
                    # No room beside the menu: show it underneath, below the submenu too when that is open
                    x = max(0, min(btn_x, top.winfo_width() - tip_label.winfo_reqwidth()))
                    y += menu.winfo_reqheight() + scaled_px(8)
                    if menu.index("active") == menu.index("end"):
                        y += sub.winfo_reqheight()
                tip_label.place(x=x, y=y)
                tip_label.lift()
            else:
                tip_label.place_forget()

        menu.bind("<<MenuSelect>>", on_select_show)
        try:
            menu.tk_popup(self.auto_options_btn.winfo_rootx(),
                          self.auto_options_btn.winfo_rooty() + self.auto_options_btn.winfo_height())
        finally:
            menu.grab_release()
            tip_label.place_forget()

    def _hide_prices_overlay(self):
        """Hide the Auto Prices overlay message early (e.g. on dropping out of supercruise)"""
        self._prices_overlay_active = False
        main_app = getattr(getattr(self, 'prospector_panel', None), 'main_app', None)
        text_overlay = getattr(main_app, 'text_overlay', None)
        # Only Auto Prices messages are supercruise-exempt; leave a newer message (e.g. a settings preview) alone
        if text_overlay is not None and getattr(text_overlay, '_sc_exempt', False):
            text_overlay.hide_overlay()

    def _load_prices_overlay_state(self) -> bool:
        """Load Auto Prices 'show on overlay' state from config"""
        try:
            from config import _load_cfg
            return bool(_load_cfg().get("auto_prices_overlay", False))
        except Exception:
            return False

    def _save_prices_overlay_state(self):
        """Save Auto Prices 'show on overlay' state via the main app (shared with General Settings)"""
        main_app = getattr(getattr(self, 'prospector_panel', None), 'main_app', None)
        enabled = self.prices_overlay_var.get()
        if main_app and hasattr(main_app, 'auto_prices_overlay'):
            main_app.auto_prices_overlay.set(1 if enabled else 0)
        else:
            from config import update_config_value
            update_config_value("auto_prices_overlay", enabled)

    def _save_prices_return_state(self):
        from config import update_config_value
        update_config_value("auto_prices_return_to_hotspots", bool(self.prices_return_var.get()))

    def _load_auto_search_state(self) -> bool:
        """Load auto-search enabled state from Variables folder"""
        try:
            auto_search_file = os.path.join(self.vars_dir, "autoSearch.txt")
            if os.path.exists(auto_search_file):
                with open(auto_search_file, 'r') as f:
                    content = f.read().strip()
                    return content == "1"
        except Exception as e:
            pass
        return False  # Default to disabled

    def _save_auto_search_state(self):
        """Save auto-search enabled state to Variables folder and sync with main app"""
        try:
            from config import _atomic_write_text
            auto_search_file = os.path.join(self.vars_dir, "autoSearch.txt")
            _atomic_write_text(auto_search_file, "1" if self.auto_search_var.get() else "0")
            # Sync with main app if available
            if self.prospector_panel and hasattr(self.prospector_panel, 'main_app'):
                main_app = self.prospector_panel.main_app
                if main_app and hasattr(main_app, 'auto_search_enabled'):
                    main_app.auto_search_enabled.set(self.auto_search_var.get())
        except Exception as e:
            log.exception("Saving Auto Search state failed")

    def _on_auto_search_toggle(self):
        """Auto-Search checkbox command: save state, then lock/unlock Auto Prices"""
        self._save_auto_search_state()
        self._apply_auto_search_lock()

    def _apply_auto_search_lock(self):
        """Auto Prices can't produce results without Auto-Search (it reads hotspot
        data that Auto-Search writes on jump), so grey it out and untick it whenever
        Auto-Search is off."""
        if not self.auto_search_var.get() and self.prefetch_prices_var.get():
            self.prefetch_prices_var.set(False)
            self._save_prefetch_prices_state()

    def _load_prefetch_prices_state(self) -> bool:
        """Load prefetch-prices-on-jump enabled state from Variables folder"""
        try:
            prefetch_file = os.path.join(self.vars_dir, "prefetchPrices.txt")
            if os.path.exists(prefetch_file):
                with open(prefetch_file, 'r') as f:
                    content = f.read().strip()
                    return content == "1"
        except Exception:
            pass
        return False  # Default to disabled

    def _save_prefetch_prices_state(self):
        """Save prefetch-prices-on-jump enabled state to Variables folder"""
        try:
            from config import _atomic_write_text
            prefetch_file = os.path.join(self.vars_dir, "prefetchPrices.txt")
            _atomic_write_text(prefetch_file, "1" if self.prefetch_prices_var.get() else "0")
        except Exception:
            log.exception("Saving prefetch prices state failed")
        if not self.prefetch_prices_var.get():
            vr_window = getattr(getattr(getattr(self, 'prospector_panel', None), 'main_app', None), 'vr_window', None)
            if vr_window is not None:
                vr_window.clear_prices()

    def _load_auto_switch_tabs_state(self):
        """Load auto-switch tabs state from main app config"""
        try:
            if self.prospector_panel and hasattr(self.prospector_panel, 'main_app'):
                main_app = self.prospector_panel.main_app
                if main_app and hasattr(main_app, 'auto_switch_tabs'):
                    self.auto_switch_tabs_var.set(bool(main_app.auto_switch_tabs.get()))
                    return
            # Fall back to config file
            from config import load_config
            cfg = load_config()
            self.auto_switch_tabs_var.set(cfg.get("auto_switch_tabs", False))
        except Exception as e:
            pass

    def _on_auto_switch_tabs_toggle(self):
        """Called when auto-switch tabs checkbox is toggled - sync with main app"""
        try:
            enabled = self.auto_switch_tabs_var.get()
            
            # Sync with main app's setting
            if self.prospector_panel and hasattr(self.prospector_panel, 'main_app'):
                main_app = self.prospector_panel.main_app
                if main_app and hasattr(main_app, 'auto_switch_tabs'):
                    main_app.auto_switch_tabs.set(1 if enabled else 0)
                    # The trace will handle saving to config
        except Exception as e:
            log.error(f"[AUTO-TAB] Error syncing auto-switch tabs: {e}")

    def _startup_auto_search(self, force: bool = False, _retries_left: int = 5):
        """Perform auto-search on startup if enabled

        Args:
            force: If True, skip the full sync check (used when called after sync completes)
            _retries_left: prospector_panel.last_system is populated by a background scan
                           (main.py's _distance_refresh_locations) that can still be running
                           when this fires - retry briefly instead of giving up on "No system
                           detected" for what is really just a startup race.
        """
        try:
            # Check if full sync is pending - if so, wait for sync to trigger us
            # This avoids running search with stale visit counts
            if not force:
                main_app = self.parent
                if hasattr(main_app, '_needs_full_sync') and main_app._needs_full_sync():
                    print("[RING FINDER] Full sync pending - deferring auto-search")
                    return

            # Get current system from prospector panel (most reliable), falling back to
            # the app's own current_system cache if that hasn't been set yet either.
            current_system = getattr(self.prospector_panel, 'last_system', None) if self.prospector_panel else None
            if not current_system:
                current_system = getattr(self.parent, 'current_system', None)

            if not current_system and _retries_left > 0:
                self.parent.after(300, lambda: self._startup_auto_search(force=True, _retries_left=_retries_left - 1))
                return

            if current_system:
                # Reset filters before the very first search on app start — same as clicking
                # "Reset Search Filters" and same as every subsequent auto-search on jump
                # (_auto_search_new_system) already does, except Data Source: the last
                # session's choice is kept (Local would also grey out Auto-Save).
                self._reset_filters(keep_data_source=True)

                self.status_var.set(f"Auto-search: {current_system}")
                self.system_var.set(current_system)
                self.last_monitored_system = current_system

                # Cache coordinates from startup journal scan (StarPos) if available
                star_pos = getattr(self.prospector_panel, 'last_system_star_pos', None) if self.prospector_panel else None
                if star_pos and len(star_pos) == 3:
                    self.systems_data[current_system.lower()] = {'x': star_pos[0], 'y': star_pos[1], 'z': star_pos[2]}
                    print(f"[RING FINDER] Cached startup coords from journal StarPos: {star_pos}")

                self.search_hotspots()
            else:
                self.status_var.set("Auto-search: No system detected")
                
        except Exception:
            self.status_var.set("Auto-search: Detection failed")

        # Clear this message after 5 seconds, but never a newer one (e.g. a running search's)
        shown = self.status_var.get()
        self.parent.after(5000, lambda: self.status_var.get() == shown and self.status_var.set(""))
