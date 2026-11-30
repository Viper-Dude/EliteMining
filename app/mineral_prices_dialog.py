"""Mineral prices used to estimate credits per hour in Reports.

Each mineral has two market prices (median of the best buyers galaxy wide and near the current system,
fetched together; the chosen scope is used) and an optional price the player types in, which wins until
it is cleared.
"""

import datetime as dt
import logging
import threading
import tkinter as tk

from config import (load_mineral_prices, load_mineral_prices_scope, load_theme, save_mineral_prices, scaled_font,
                    scaled_px, update_config_value)
from ui.theme import get_theme_colors

try:
    from localization import t, get_material, get_abbr
except Exception:
    def t(key, **kwargs):
        return key
    def get_material(name):
        return name
    def get_abbr(name):
        return name

log = logging.getLogger("EliteMining")

MARKET_DAYS = 7
# Stations that can't take most of a hold are left out: selling past demand drops the price
MIN_DEMAND = 300
# Median of the best few buyers, so one station in a short-lived boom can't set the price.
# Nearby lists are short and the good buyers are close, so fewer count there.
TOP_BUYERS = {'galaxy': 10, 'near': 5}
SCOPES = ('galaxy', 'near')
MARKET_KEYS = ('galaxy', 'galaxy_updated', 'near', 'near_updated', 'near_system')


def parse_price(text):
    """Whole credits from what the player typed ('1,234,567', '250000 cr'); None when empty, -1 when invalid."""
    cleaned = str(text or '').lower().replace('cr', '').replace(',', '').replace('.', '').replace(' ', '').strip()
    if not cleaned:
        return None
    return int(cleaned) if cleaned.isdigit() and int(cleaned) > 0 else -1


def best_price(rows, top_n=TOP_BUYERS['galaxy']):
    """Median of the top_n highest sell prices, ignoring stations with a known demand below MIN_DEMAND."""
    import statistics
    prices = []
    for row in rows:
        demand = row.get('demand')
        if isinstance(demand, (int, float)) and demand < MIN_DEMAND:
            continue
        price = row.get('sellPrice') or row.get('sell_price') or 0
        if price > 0:
            prices.append(price)
    top = sorted(prices, reverse=True)[:top_n]
    return int(statistics.median(top)) if top else 0


def fetch_market_prices(minerals, system, scope='galaxy', is_cancelled=None):
    """{mineral: typical top sell price} galaxy wide, or within 500 ly of system for 'near', leaving out
    fleet carriers. Blocking: call from a worker thread."""
    from concurrent.futures import ThreadPoolExecutor
    from marketplace_api import MarketplaceAPI

    def best(mineral):
        try:
            if scope == 'near':
                rows = MarketplaceAPI.search_buyers(mineral, system, None, MARKET_DAYS, True, is_cancelled=is_cancelled)
            else:
                rows = MarketplaceAPI.search_buyers_galaxy_wide(mineral, MARKET_DAYS, True, is_cancelled=is_cancelled)
        except Exception:
            log.exception("Mineral price lookup failed for %s", mineral)
            return 0
        return best_price(rows, TOP_BUYERS.get(scope, TOP_BUYERS['galaxy']))

    # A galaxy-wide lookup already runs several requests at once, so fewer minerals go in parallel
    with ThreadPoolExecutor(max_workers=max(1, min(len(minerals), 3 if scope == 'galaxy' else 8))) as pool:
        return {mineral: price for mineral, price in zip(minerals, pool.map(best, minerals)) if price > 0}


def _display_name(name):
    return get_abbr(name) if name == 'Low Temperature Diamonds' else get_material(name)


def open_mineral_prices_dialog(parent, minerals, system, on_saved=None):
    """Edit the prices; on_saved runs after Save so Reports can re-rank."""
    theme = get_theme_colors(load_theme())
    bg = theme.get('bg', '#1e1e1e')
    fg = theme.get('fg', '#e6e6e6')
    muted = theme.get('fg_muted', '#888888')
    muted = '#888888' if muted == 'gray' else muted
    value_fg = theme.get('value', '#ffcc00')
    btn_bg, btn_fg = theme.get('btn_bg', '#333333'), theme.get('btn_fg', '#ffffff')
    btn_hover, border = theme.get('btn_bg_hover', '#444444'), theme.get('border', '#444444')
    entry_bg = theme.get('bg_accent', '#2d2d2d')
    error_fg, success_fg = theme.get('error', '#D06A6A'), theme.get('success', '#4FB87A')

    from report_analysis import expand_material_name, market_price
    saved_scope = load_mineral_prices_scope()
    # Older saves may hold another spelling of a mineral (e.g. "Void Opal"); keep one row per mineral
    stored = {}
    for name, entry in load_mineral_prices().items():
        stored[expand_material_name(name)] = {**stored.get(expand_material_name(name), {}), **(entry or {})}
    for entry in stored.values():
        # Saves from before both scopes were kept hold one price, looked up for the scope chosen then
        legacy = entry.pop('market', None), entry.pop('market_updated', None)
        if legacy[0] and 'galaxy' not in entry and 'near' not in entry:
            entry[saved_scope], entry[f'{saved_scope}_updated'] = legacy
    names = sorted(set(minerals) | set(stored), key=lambda n: _display_name(n).lower())
    state = {'closed': False, 'busy': False, 'market': {n: dict(stored.get(n) or {}) for n in names}}

    dialog = tk.Toplevel(parent)
    dialog.withdraw()
    dialog.configure(bg=bg)
    try:
        from app_utils import get_app_icon_path
        icon_path = get_app_icon_path()
        if icon_path and icon_path.endswith('.ico'):
            dialog.iconbitmap(icon_path)
        elif icon_path:
            dialog.iconphoto(False, tk.PhotoImage(file=icon_path))
    except Exception:
        pass
    dialog.title(t('mineral_prices.title'))
    dialog.resizable(False, False)

    pad = scaled_px(14)
    body = tk.Frame(dialog, bg=bg)
    body.pack(fill="both", expand=True, padx=pad, pady=pad)

    def label(parent_, text='', color=fg, size=9, bold=False, **kw):
        return tk.Label(parent_, text=text, bg=bg, fg=color, font=scaled_font(size, "bold") if bold else scaled_font(size), **kw)

    def button(parent_, text, command):
        return tk.Button(parent_, text=text, command=command, bg=btn_bg, fg=btn_fg,
                         activebackground=btn_hover, activeforeground=btn_fg, relief="flat", bd=0,
                         highlightthickness=1, highlightbackground=border, font=scaled_font(9),
                         padx=scaled_px(10), pady=scaled_px(3), cursor="hand2")

    label(body, t('mineral_prices.hint'), muted, wraplength=scaled_px(460), justify="left").pack(anchor="w", pady=(0, scaled_px(10)))

    from ui.segmented_selector import SegmentedSelector, view_switch_style
    scope_var = tk.StringVar(value=saved_scope)
    scope_row = tk.Frame(body, bg=bg)
    scope_row.pack(anchor="w", pady=(0, scaled_px(10)))
    label(scope_row, t('mineral_prices.scope_label')).grid(row=0, column=0, sticky="w", padx=(0, scaled_px(8)))
    SegmentedSelector(scope_row, [('galaxy', t('mineral_prices.scope_galaxy')), ('near', t('mineral_prices.scope_near'))],
                      scope_var, bg=bg, **view_switch_style(load_theme(), scaled_font, scaled_px),
                      scale=scaled_px(100) / 100, gap=scaled_px(4)).grid(row=0, column=1, sticky="w")
    # Always takes its line, so switching scope doesn't make the dialog jump
    near_label = label(scope_row, '', muted)
    near_label.grid(row=1, column=1, sticky="w", pady=(scaled_px(2), 0))

    grid = tk.Frame(body, bg=bg)
    grid.pack(anchor="w", fill="x")
    for col, key in enumerate(('col_mineral', 'col_market', 'col_updated', 'col_yours')):
        label(grid, t(f'mineral_prices.{key}'), muted, bold=True).grid(row=0, column=col, sticky="w", padx=(0, scaled_px(16)), pady=(0, scaled_px(4)))

    market_labels, updated_labels, entries = {}, {}, {}

    def market_text(name):
        price = market_price(state['market'][name], scope_var.get())
        return f"{int(price):,} cr" if price else "—"

    def updated_text(name):
        return state['market'][name].get(f'{scope_var.get()}_updated') or "—"

    def near_text():
        near_system = next((e.get('near_system') for e in state['market'].values() if e.get('near_system')), '')
        return t('mineral_prices.near_from', system=near_system) if scope_var.get() == 'near' and near_system else ''

    def refresh():
        for name in names:
            market_labels[name].config(text=market_text(name))
            updated_labels[name].config(text=updated_text(name))
        near_label.config(text=near_text())
        fit()

    for row, name in enumerate(names, start=1):
        label(grid, _display_name(name)).grid(row=row, column=0, sticky="w", padx=(0, scaled_px(16)), pady=scaled_px(2))
        market_labels[name] = label(grid, market_text(name), value_fg)
        market_labels[name].grid(row=row, column=1, sticky="w", padx=(0, scaled_px(16)))
        updated_labels[name] = label(grid, updated_text(name), muted)
        updated_labels[name].grid(row=row, column=2, sticky="w", padx=(0, scaled_px(16)))
        entry = tk.Entry(grid, width=14, bg=entry_bg, fg=fg, insertbackground=fg, relief="flat",
                         highlightthickness=1, highlightbackground=border, highlightcolor=value_fg,
                         font=scaled_font(9))
        user = state['market'][name].get('user')
        if user:
            entry.insert(0, f"{int(user):,}")
        entry.bind("<FocusOut>", lambda e: e.widget.selection_clear())
        entry.grid(row=row, column=3, sticky="w", pady=scaled_px(2))
        entries[name] = entry
    if not names:
        label(grid, t('mineral_prices.no_minerals'), muted).grid(row=1, column=0, columnspan=4, sticky="w")
    near_label.config(text=near_text())
    scope_var.trace_add('write', lambda *_a: refresh())

    notice = label(body, '', muted, wraplength=scaled_px(460), justify="left")
    notice.pack(anchor="w", pady=(scaled_px(8), 0))

    buttons = tk.Frame(body, bg=bg)
    buttons.pack(fill="x", pady=(scaled_px(10), 0))

    def fit():
        # center_window fixes the size, so grow it when a message or the system name needs more room
        dialog.update_idletasks()
        dialog.geometry(f"{dialog.winfo_reqwidth()}x{dialog.winfo_reqheight()}")

    def show(msg, color=muted):
        if not state['closed']:
            notice.config(text=msg, fg=color)
            fit()

    def apply_market(results):
        state['busy'] = False
        if state['closed']:
            return
        update_btn.config(state="normal")
        today = dt.date.today().isoformat()
        for scope, prices in results.items():
            for name, entry in state['market'].items():
                if name in prices:
                    entry.update({scope: int(prices[name]), f'{scope}_updated': today})
                    if scope == 'near':
                        entry['near_system'] = system
                elif scope == 'near' and prices:
                    # Keep every nearby price from the same system
                    for key in ('near', 'near_updated', 'near_system'):
                        entry.pop(key, None)
        refresh()
        shown = scope_var.get()
        prices = results.get(shown, {})
        missing = [_display_name(n) for n in names if n not in prices]
        if shown == 'near' and not system:
            show(t('mineral_prices.no_system'), error_fg)
        elif not prices:
            show(t('mineral_prices.market_none'), error_fg)
        elif missing:
            show(t('mineral_prices.market_partial', minerals=", ".join(missing)), muted)
        else:
            show(t('mineral_prices.market_done'), success_fg)

    def update_from_market():
        if state['busy'] or not names:
            return
        scopes = SCOPES if system else ('galaxy',)
        state['busy'] = True
        update_btn.config(state="disabled")
        show(t('mineral_prices.market_loading_both', system=system) if system
             else t('mineral_prices.market_loading_galaxy'))

        def worker():
            results = {}

            def fetch(scope):
                try:
                    results[scope] = fetch_market_prices(names, system, scope, is_cancelled=lambda: state['closed'])
                except Exception:
                    log.exception("Mineral price update failed (%s)", scope)
                    results[scope] = {}

            threads = [threading.Thread(target=fetch, args=(scope,), daemon=True) for scope in scopes]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            try:
                dialog.after(0, lambda: apply_market(results))
            except (tk.TclError, RuntimeError):
                pass
        threading.Thread(target=worker, daemon=True).start()

    def close():
        state['closed'] = True
        try:
            dialog.grab_release()
        except tk.TclError:
            pass
        dialog.destroy()

    def save():
        result = {}
        for name in names:
            price = parse_price(entries[name].get())
            if price == -1:
                entries[name].focus_set()
                show(t('mineral_prices.invalid', mineral=_display_name(name)), error_fg)
                return
            entry = {k: v for k, v in state['market'][name].items() if k in MARKET_KEYS}
            if price:
                entry['user'] = price
            if entry:
                result[name] = entry
        update_config_value('mineral_prices_scope', scope_var.get())
        save_mineral_prices(result)
        close()
        if on_saved:
            on_saved()

    update_btn = button(buttons, t('mineral_prices.update_market'), update_from_market)
    update_btn.pack(side="left")
    button(buttons, t('mineral_prices.cancel'), close).pack(side="right")
    button(buttons, t('mineral_prices.save'), save).pack(side="right", padx=(0, scaled_px(8)))

    dialog.protocol("WM_DELETE_WINDOW", close)
    dialog.bind("<Escape>", lambda e: close())
    dialog.bind("<Return>", lambda e: save())

    from ui.dialogs import center_window
    dialog.update_idletasks()
    center_window(dialog, parent.winfo_toplevel())
    dialog.deiconify()
    dialog.attributes('-topmost', True)
    dialog.lift()
    dialog.focus_force()
    try:
        dialog.grab_set()
    except tk.TclError:
        pass

    def keep_on_top():
        if not state['closed']:
            try:
                dialog.lift()
                dialog.after(100, keep_on_top)
            except tk.TclError:
                pass
    dialog.after(100, keep_on_top)
    return dialog
