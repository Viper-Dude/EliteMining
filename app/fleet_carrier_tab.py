"""
Fleet Carrier Tab - EliteMining
Displays live fleet carrier status populated from journal events via JournalParser.
All display strings use the localization system via t().
"""
from ui.theme import get_theme_colors

import tkinter as tk
from tkinter import ttk
import tkinter.font as tkfont
import logging
from datetime import date, datetime, timedelta, timezone

from config import scaled_font, scaled_px
from app_utils import bind_mousewheel_recursive
from column_visibility_helper import ColumnVisibilityMixin
from commodity_catalog import COMMODITIES
from journal_parser import JournalParser
from ui.sort_indicator import apply_sort_arrow
from ui.striped_treeview import StripedTreeview
from ui.tooltip import add_header_tooltips
from copy import deepcopy

log = logging.getLogger("EliteMining.FleetCarrierTab")

try:
    from localization import t, get_material
except ImportError:
    def t(key, **kwargs):
        val = key.split(".")[-1]
        return val.format(**kwargs) if kwargs else val

    def get_material(name):
        return name

# Sell/Demand and Buy/Supply follow the game's market and Inara: prices as a visiting pilot sees them
_MARKET_COLUMNS = {"commodity": 160, "category": 140, "sell": 110, "demand": 100, "buy": 110, "supply": 90,
                   "value": 140, "buy_order": 90}
_MARKET_TIPS = ("sell", "demand", "buy", "supply", "value", "buy_order")
_DELIVERED_COLUMNS = {"commodity": 160, "category": 140, "today": 90, "week": 100, "total": 100}
_TEXT_COLUMNS = {"commodity", "category"}


# Crew role -> localization key suffix
_CREW_ROLES = [
    ("Captain",           "crew_captain"),
    ("Commodities",       "crew_commodities"),
    ("Refuel",            "crew_refuel"),
    ("Repair",            "crew_repair"),
    ("Rearm",             "crew_rearm"),
    ("VoucherRedemption", "crew_voucher"),
    ("Exploration",       "crew_exploration"),
    ("VistaGenomics",     "crew_vista"),
    ("Outfitting",        "crew_outfitting"),
    ("Shipyard",          "crew_shipyard"),
    ("BlackMarket",       "crew_blackmarket"),
    ("CarrierFuel",       "crew_carrierfuel"),
    ("PioneerSupplies",   "crew_pioneer"),
    ("Bartender",         "crew_bartender"),
]


def _fmt_credits(value) -> str:
    if value is None:
        return "-"
    try:
        return f"{int(value):,} cr"
    except Exception:
        return str(value)


def _fmt_ts(ts_str: str) -> str:
    if not ts_str:
        return "-"
    try:
        dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%Y-%m-%d  %H:%M")
    except Exception:
        return ts_str


def _commodity_name(key: str, names: dict) -> str:
    if key == "lowtemperaturediamond":
        return t("fleet_carrier.ltd_short")
    canonical = JournalParser.MATERIAL_NAME_MAP.get(key)
    if canonical:
        return get_material(canonical)
    return names.get(key) or COMMODITIES.get(key, (key.capitalize(),))[0]


def _is_commodity(key: str) -> bool:
    """False for cargo the game doesn't trade as a commodity, such as limpets."""
    return not (key in COMMODITIES and COMMODITIES[key][1] is None)


def _commodity_category(key: str) -> str:
    category = COMMODITIES.get(key, (None, None))[1]
    return t(f"fleet_carrier.cat_{category}") if category else "-"


def _fmt_num(value) -> str:
    return f"{value:,}" if value is not None else "-"


def sort_rows(rows: list[tuple], index: int, descending: bool, numeric: bool) -> list[tuple]:
    """Sort shown rows by one column; rows without a value ("-") stay last either way."""
    known = [row for row in rows if row[index] != "-"]
    unknown = [row for row in rows if row[index] == "-"]
    if numeric:
        key = lambda row: float(row[index].replace(" cr", "").replace(",", ""))
    else:
        key = lambda row: row[index].lower()
    return sorted(known, key=key, reverse=descending) + unknown


def market_rows(cd: dict) -> tuple[list[tuple], int]:
    """Return the table rows, highest value first, and the total value for sale."""
    names = cd.get("commodity_names") or {}
    orders = cd.get("trade_orders") or {}
    items = {item["key"]: item for item in cd.get("market_items") or []}
    # Orders set after the last Market.json replace its prices; a commodity has one order at a time
    updated = cd.get("market_updated") or ""
    for key, order in orders.items():
        if (order.get("timestamp") or "") <= updated or (order.get("cancelled") and key not in items):
            continue
        item = dict(key=key, stock=0, demand=0, sale_price=0, buy_price=0)
        if "purchase" in order:
            item.update(demand=order["purchase"], buy_price=order.get("price") or 0)
        elif "sale" in order:
            item.update(stock=order["sale"], sale_price=order.get("price") or 0)
        items[key] = item
    rows = []
    for item in items.values():
        key, stock, demand = item["key"], item["stock"], item["demand"]
        # Market.json keeps old prices for goods with no stock or demand; the game doesn't list them
        if not _is_commodity(key) or not (stock or demand):
            continue
        selling = bool(stock and item["sale_price"])
        purchase = (orders.get(key) or {}).get("purchase")
        value = stock * item["sale_price"] if selling else None
        rows.append((value or 0, _commodity_name(key, names), (
            _commodity_name(key, names),
            _commodity_category(key),
            _fmt_credits(item["buy_price"]) if demand else "-",
            _fmt_num(demand) if demand else "-",
            _fmt_credits(item["sale_price"]) if item["sale_price"] else "-",
            _fmt_num(stock) if stock else "-",
            _fmt_credits(value),
            _fmt_num(purchase) if demand else "-",
        )))
    rows.sort(key=lambda row: (-row[0], row[1]))
    return [row[2] for row in rows], sum(row[0] for row in rows)


def delivered_rows(cd: dict, today: date | None = None) -> list[tuple]:
    today = today or date.today()
    week_start = (today - timedelta(days=6)).isoformat()
    totals = {}
    for day, amounts in (cd.get("deliveries") or {}).items():
        for key, count in amounts.items():
            sums = totals.setdefault(key, [0, 0, 0])
            sums[0] += count if day == today.isoformat() else 0
            sums[1] += count if day >= week_start else 0
            sums[2] += count
    names = cd.get("commodity_names") or {}
    rows = sorted(((_commodity_name(key, names), _commodity_category(key), *sums)
                   for key, sums in totals.items() if sums[2] and _is_commodity(key)), key=lambda row: (-row[4], row[0]))
    return [(name, category, _fmt_num(today_n), _fmt_num(week_n), _fmt_num(total_n))
            for name, category, today_n, week_n, total_n in rows]


def pending_jump(cd: dict) -> tuple[str | None, str] | None:
    dep = cd.get('jump_departure_time')
    if not dep:
        return None
    try:
        departure = datetime.fromisoformat(dep.replace('Z', '+00:00'))
        if (datetime.now(timezone.utc) - departure).total_seconds() > 300:
            return None
    except (ValueError, TypeError):
        return None
    return cd.get('jump_destination'), dep


def _countdown(departure_str: str) -> str:
    if not departure_str:
        return ""
    try:
        dt = datetime.fromisoformat(departure_str.replace("Z", "+00:00"))
        diff = dt - datetime.now(timezone.utc)
        total_secs = int(diff.total_seconds())
        if total_secs <= 0:
            return t("fleet_carrier.jumping")
        mins, secs = divmod(total_secs, 60)
        hrs, mins  = divmod(mins, 60)
        if hrs:
            return t("fleet_carrier.countdown_hrs", h=hrs, m=mins)
        return t("fleet_carrier.countdown_mins", m=mins, s=secs)
    except Exception:
        return ""


class FleetCarrierTab(tk.Frame, ColumnVisibilityMixin):
    """Fleet Carrier information tab widget."""

    _COUNTDOWN_INTERVAL = 1000

    def __init__(self, parent, **kwargs):
        try:
            from config import load_theme
            theme = load_theme()
        except Exception:
            theme = "elite_orange"

        colors = get_theme_colors(theme)
        self.bg          = colors["bg_dark"]
        self.fg          = colors["fg"]
        self.fg_bright   = colors["fg_bright"]
        self.fg_dim      = colors["fg_muted"]
        self.fg_inactive = colors["btn_fg_disabled"]
        self.sect_bg     = colors["bg_accent"]
        self.hdr_bg      = colors["btn_bg"]
        self.fg_active   = colors["value"]

        super().__init__(parent, bg=self.bg, **kwargs)
        self._tracker = None
        self._countdown_job = None
        self._sv = {}
        self._history_snapshot = None
        self._table_rows = {}
        self._table_source = {}
        self._table_sort = {}
        self._wheel_remainder = 0
        self._build_ui()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_tracker(self, tracker):
        self._tracker = tracker
        tracker.set_on_updated(self._on_carrier_updated)
        cd = tracker.carrier_data
        if cd:
            self._refresh(cd)

    def _on_carrier_updated(self, carrier_data):
        try:
            self.after(0, lambda: self._refresh(carrier_data))
        except Exception as e:
            log.warning(f"FC tab update scheduling error: {e}")

    # ------------------------------------------------------------------
    # UI helpers
    # ------------------------------------------------------------------

    def _sv_label(self, parent, key, default="-", font=None, fg=None, **kw):
        var = tk.StringVar(value=default)
        self._sv[key] = var
        return tk.Label(parent, textvariable=var,
                        bg=parent.cget("bg"), fg=fg or self.fg,
                        font=font or scaled_font(10, family="Helvetica"), **kw)

    def _section_header(self, parent, title_key, large=False, help_anchor=None):
        hdr = tk.Frame(parent, bg=self.hdr_bg)
        hdr.pack(fill="x", pady=(10, 2))
        font = scaled_font(13, "bold", family="Helvetica") if large else scaled_font(10, "bold", family="Helvetica")
        tk.Label(hdr, text=f"  {t(title_key)}", bg=self.hdr_bg, fg=self.fg_bright,
                 font=font, anchor="w").pack(side="left", ipady=4)
        if help_anchor:
            from ui.tooltip import ToolTip
            from ui.help_link import create_help_link
            create_help_link(hdr, help_anchor, t('fleet_carrier.help_tooltip'), ToolTip,
                              bg=self.hdr_bg, fg=self.fg_bright).pack(side="left", padx=(4, 0))
        return hdr

    def _row(self, parent, label_key, sv_key, default="-", value_fg=None, copyable=False):
        row = tk.Frame(parent, bg=self.sect_bg)
        row.pack(fill="x", padx=8, pady=1)
        tk.Label(row, text=t(label_key), bg=self.sect_bg, fg=self.fg_dim,
                 font=scaled_font(9, family="Helvetica"), width=22, anchor="w").pack(side="left")
        lbl = self._sv_label(row, sv_key, default, fg=value_fg or self.fg,
                             font=scaled_font(9, family="Helvetica"), anchor="w")
        lbl.pack(side="left")
        if copyable:
            self._make_copyable(lbl, lambda: self._sv[sv_key].get())
            from ui.tooltip import ToolTip
            copy_info = tk.Label(row, text="\u24d8", bg=self.sect_bg, fg=self.fg_dim,
                                 cursor="hand2", font=scaled_font(10))
            copy_info.pack(side="left", padx=(6, 2))
            self._make_copyable(copy_info, lambda: self._sv[sv_key].get())
            ToolTip(copy_info, t("fleet_carrier.copy_location_hint"))

    def _make_copyable(self, widget, get_text):
        menu = tk.Menu(widget, tearoff=0, bg=self.sect_bg, fg=self.fg,
                       activebackground=self.hdr_bg, activeforeground=self.fg_bright)
        menu.add_command(label=t('common.copy'),
                         command=lambda: self._copy_to_clipboard(get_text()))

        def show_menu(event):
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()

        widget.bind("<Button-3>", show_menu)

    def _copy_to_clipboard(self, text):
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
        except Exception as e:
            log.warning(f"FC tab clipboard copy error: {e}")

    # ------------------------------------------------------------------
    # UI build
    # ------------------------------------------------------------------

    def _build_ui(self):
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True)
        outer = tk.Frame(notebook, bg=self.bg)
        cargo_page = tk.Frame(notebook, bg=self.bg)
        notebook.add(outer, text=t("fleet_carrier.subtab_status"))
        notebook.add(cargo_page, text=t("fleet_carrier.subtab_cargo"))
        self._notebook = notebook

        canvas = tk.Canvas(outer, bg=self.bg, highlightthickness=0)
        scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        self._scroll_frame = tk.Frame(canvas, bg=self.bg)
        self._scroll_win = canvas.create_window((0, 0), window=self._scroll_frame, anchor="nw")

        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfig(self._scroll_win, width=e.width))
        self._scroll_frame.bind("<Configure>",
                                lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        self._canvas = canvas

        sf = self._scroll_frame

        # Help banner
        help_frame = tk.Frame(sf, bg=self.hdr_bg)
        help_frame.pack(fill="x", padx=4, pady=(8, 4))
        self._help_frame = help_frame
        tk.Label(
            help_frame,
            text=t("fleet_carrier.help_banner"),
            bg=self.hdr_bg, fg=self.fg_dim,
            font=scaled_font(8, family="Helvetica"), justify="left", anchor="w", wraplength=scaled_px(600)
        ).pack(fill="x", padx=10, ipady=4)

        self._no_data_lbl = tk.Label(
            sf, text=t("fleet_carrier.no_data"),
            bg=self.bg, fg=self.fg_dim, font=scaled_font(11, family="Helvetica"), justify="center"
        )
        self._no_data_lbl.pack(pady=12)

        # shown only when location is known but stats not yet received
        self._hint_lbl = tk.Label(
            sf, text=t("fleet_carrier.stats_hint"),
            bg=self.bg, fg=self.fg_dim, font=scaled_font(9, family="Helvetica"), justify="center"
        )

        self._build_status_section(sf)
        self._build_jump_section(sf)
        self._build_finance_section(sf)
        self._build_services_section(sf)
        self._build_cargo_section(sf)
        self._build_history_section(sf)

        bind_mousewheel_recursive(canvas, self._on_mousewheel)
        paned = ttk.PanedWindow(cargo_page, orient=tk.VERTICAL)
        paned.pack(fill="both", expand=True)
        market_pane = tk.Frame(paned, bg=self.bg)
        delivered_pane = tk.Frame(paned, bg=self.bg)
        paned.add(market_pane, weight=1)
        paned.add(delivered_pane, weight=1)
        self._build_market_section(market_pane)
        self._build_delivered_section(delivered_pane)
        self._cargo_paned = paned
        paned.bind("<Map>", self._restore_cargo_split)
        paned.bind("<ButtonRelease-1>", self._save_cargo_split)

    def _build_status_section(self, parent):
        self._section_header(parent, "fleet_carrier.section_status", large=True, help_anchor="fleet-carrier")
        sect = tk.Frame(parent, bg=self.sect_bg)
        sect.pack(fill="x", padx=4, pady=2)

        self._row(sect, "fleet_carrier.label_name",      "status_name")
        self._row(sect, "fleet_carrier.label_location",  "status_system", copyable=True)
        self._row(sect, "fleet_carrier.label_docking",   "status_docking")
        self._row(sect, "fleet_carrier.label_jump_range","status_jump_range")

        fuel_row = tk.Frame(sect, bg=self.sect_bg)
        fuel_row.pack(fill="x", padx=8, pady=1)
        tk.Label(fuel_row, text=t("fleet_carrier.label_fuel"), bg=self.sect_bg, fg=self.fg_dim,
                 font=scaled_font(9, family="Helvetica"), width=22, anchor="w").pack(side="left")
        self._fuel_text_lbl = tk.Label(fuel_row, text="-", bg=self.sect_bg,
                                       fg=self.fg, font=scaled_font(9, family="Helvetica"), anchor="w")
        self._fuel_text_lbl.pack(side="left")

    def _build_jump_section(self, parent):
        self._section_header(parent, "fleet_carrier.section_jump")
        sect = tk.Frame(parent, bg=self.sect_bg)
        sect.pack(fill="x", padx=4, pady=2)
        self._row(sect, "fleet_carrier.label_destination", "jump_dest")
        self._row(sect, "fleet_carrier.label_body",        "jump_body")
        self._row(sect, "fleet_carrier.label_departure",   "jump_departure")
        self._row(sect, "fleet_carrier.label_countdown",   "jump_countdown")

    def _build_finance_section(self, parent):
        self._section_header(parent, "fleet_carrier.section_finance")
        sect = tk.Frame(parent, bg=self.sect_bg)
        sect.pack(fill="x", padx=4, pady=2)
        self._row(sect, "fleet_carrier.label_balance",   "fin_balance")
        self._row(sect, "fleet_carrier.label_available", "fin_available")
        self._row(sect, "fleet_carrier.label_reserve",   "fin_reserve")

        res_row = tk.Frame(sect, bg=self.sect_bg)
        res_row.pack(fill="x", padx=8, pady=1)
        tk.Label(res_row, text=t("fleet_carrier.label_reserve_pct"), bg=self.sect_bg,
                 fg=self.fg_dim, font=scaled_font(9, family="Helvetica"), width=22, anchor="w").pack(side="left")
        self._reserve_pct_lbl = tk.Label(res_row, text="-", bg=self.sect_bg,
                                          fg=self.fg, font=scaled_font(9, family="Helvetica"), anchor="w")
        self._reserve_pct_lbl.pack(side="left")

        tax_row = tk.Frame(sect, bg=self.sect_bg)
        tax_row.pack(fill="x", padx=8, pady=1)
        tk.Label(tax_row, text=t("fleet_carrier.label_tax_rates"), bg=self.sect_bg,
                 fg=self.fg_dim, font=scaled_font(9, family="Helvetica"), width=22, anchor="w").pack(side="left")
        self._tax_lbl = tk.Label(tax_row, text="-", bg=self.sect_bg,
                                  fg=self.fg, font=scaled_font(9, family="Helvetica"), anchor="w")
        self._tax_lbl.pack(side="left")

    def _build_services_section(self, parent):
        self._section_header(parent, "fleet_carrier.section_services")
        sect = tk.Frame(parent, bg=self.sect_bg)
        sect.pack(fill="x", padx=4, pady=2)

        # Help text explaining active/inactive colors
        tk.Label(sect, text=t("fleet_carrier.services_help"),
                 bg=self.sect_bg, fg=self.fg_dim,
                 font=scaled_font(8, family="Helvetica"), anchor="w").pack(fill="x", padx=8, pady=(4, 0))

        self._service_labels = {}
        grid = tk.Frame(sect, bg=self.sect_bg)
        grid.pack(anchor="w", padx=8, pady=4)
        grid.columnconfigure(0, minsize=scaled_px(200))
        grid.columnconfigure(1, minsize=scaled_px(200))

        for i, (role, loc_key) in enumerate(_CREW_ROLES):
            col = i % 2
            row_idx = i // 2
            cell = tk.Frame(grid, bg=self.sect_bg)
            cell.grid(row=row_idx, column=col, sticky="w", padx=(0, 4), pady=2)
            dot = tk.Label(cell, text="\u25cf", fg=self.fg_dim, bg=self.sect_bg,
                           font=scaled_font(8, family="Helvetica"))
            dot.pack(side="left")
            name_lbl = tk.Label(cell, text=t(f"fleet_carrier.{loc_key}"),
                                fg=self.fg_dim, bg=self.sect_bg, font=scaled_font(9, family="Helvetica"))
            name_lbl.pack(side="left", padx=(5, 0))
            self._service_labels[role] = (dot, name_lbl, col)

    def _build_cargo_section(self, parent):
        self._section_header(parent, "fleet_carrier.section_cargo")
        sect = tk.Frame(parent, bg=self.sect_bg)
        sect.pack(fill="x", padx=4, pady=2)
        self._row(sect, "fleet_carrier.label_total_capacity", "cargo_total")
        self._row(sect, "fleet_carrier.label_cargo_used",     "cargo_used")
        self._row(sect, "fleet_carrier.label_free_space",     "cargo_free")
        self._row(sect, "fleet_carrier.label_crew_modules",   "cargo_crew")
        self._row(sect, "fleet_carrier.label_used_total",     "cargo_used_total")

    def _build_market_section(self, parent):
        header = self._section_header(parent, "fleet_carrier.section_market", help_anchor="carrier-commodities")
        self._market_info = tk.Label(parent, text=t("fleet_carrier.market_none"), bg=self.bg, fg=self.fg_dim,
                                     font=scaled_font(9, family="Helvetica"), justify="left", anchor="w")
        self._market_info.pack(fill="x", padx=8, pady=(2, 2))
        self._market_tree = self._table(parent, header, "fleet_carrier_market", _MARKET_COLUMNS, _MARKET_TIPS)

    def _build_delivered_section(self, parent):
        header = self._section_header(parent, "fleet_carrier.section_delivered")
        tk.Label(parent, text=t("fleet_carrier.delivered_help"), bg=self.bg, fg=self.fg_dim,
                 font=scaled_font(9, family="Helvetica"), justify="left", anchor="w").pack(fill="x", padx=8, pady=(2, 2))
        self._delivered_tree = self._table(parent, header, "fleet_carrier_delivered", _DELIVERED_COLUMNS)

    def _table(self, parent, header, config_key, widths, tips=()):
        box = tk.Frame(parent, bg=self.bg)
        box.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        columns = tuple(widths)
        tree = StripedTreeview(box, columns=columns, show="headings", height=6,
                               selectmode="browse", style="Marketplace.Treeview")
        heading_font = tkfont.Font(font=scaled_font(9, "bold"))
        for col in columns:
            text = t(f"fleet_carrier.col_{col}")
            minimum = max(heading_font.measure(text) + scaled_px(24), scaled_px(50))
            tree.heading(col, text=text, anchor="w", command=lambda c=col: self._sort_table(tree, c))
            tree.column(col, width=max(scaled_px(widths[col]), minimum), minwidth=minimum,
                        anchor="w", stretch=False)
        self.setup_column_visibility(tree, columns, {col: tree.column(col, "width") for col in columns},
                                     config_key, use_displaycolumns=True, allow_reorder=True, persist_widths=True)
        self._cv_add_columns_button(header, config_key).pack_configure(padx=(scaled_px(8), scaled_px(6)),
                                                                       pady=scaled_px(2))
        y_scroll = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
        x_scroll = ttk.Scrollbar(box, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        add_header_tooltips(tree, lambda col: t(f"fleet_carrier.header_tips.{col}") if col in tips else "")
        return tree

    def _restore_cargo_split(self, event=None):
        self._cargo_paned.unbind("<Map>")
        from config import _load_cfg
        split = _load_cfg().get("fleet_carrier_cargo_split")
        if split:
            self._cargo_paned.after_idle(lambda: self._cargo_paned.sashpos(
                0, int(split * self._cargo_paned.winfo_height())))

    def _save_cargo_split(self, event=None):
        height = self._cargo_paned.winfo_height()
        if height > 1:
            from config import update_config_value
            update_config_value("fleet_carrier_cargo_split", round(self._cargo_paned.sashpos(0) / height, 3))

    def _sort_table(self, tree, col):
        key = str(tree)
        current = self._table_sort.get(key)
        descending = bool(current and current[0] == col and not current[1])
        self._table_sort[key] = (col, descending)
        apply_sort_arrow(tree, col, descending)
        self._fill_table(tree, self._table_source.get(key, []))

    def _fill_table(self, tree, rows):
        key = str(tree)
        self._table_source[key] = rows
        sort = self._table_sort.get(key)
        if sort:
            col, descending = sort
            rows = sort_rows(rows, tree["columns"].index(col), descending, col not in _TEXT_COLUMNS)
        if self._table_rows.get(key) == rows:
            return
        self._table_rows[key] = rows
        tree.delete(*tree.get_children())
        for row in rows:
            tree.insert("", "end", values=row)

    def _refresh_cargo_tables(self, cd):
        rows, total = market_rows(cd)
        if cd.get("market_updated"):
            self._market_info.config(text=t("fleet_carrier.market_as_of", time=_fmt_ts(cd["market_updated"]),
                                             value=_fmt_credits(total)) + "\n" + t("fleet_carrier.market_hint"))
        else:
            self._market_info.config(text=t("fleet_carrier.market_none"))
        self._fill_table(self._market_tree, rows)
        self._fill_table(self._delivered_tree, delivered_rows(cd))

    def _build_history_section(self, parent):
        self._section_header(parent, "fleet_carrier.section_history")
        self._history_frame = tk.Frame(parent, bg=self.sect_bg)
        self._history_frame.pack(fill="x", padx=4, pady=2)
        self._history_rows = []

    # ------------------------------------------------------------------
    # Data refresh
    # ------------------------------------------------------------------

    def _refresh(self, cd: dict):
        if not cd:
            return
        has_data = bool(cd.get("name") or cd.get("system"))
        if has_data:
            self._no_data_lbl.pack_forget()
        else:
            return

        # Show hint if location known but full stats not yet received
        has_stats = cd.get("name") is not None
        if has_stats:
            self._hint_lbl.pack_forget()
        else:
            self._hint_lbl.pack(pady=(4, 4), after=self._help_frame)

        # Status
        name = cd.get("name") or "-"
        cs   = cd.get("callsign") or ""
        self._sv["status_name"].set(f"{name}  ({cs})" if cs else name)
        self._sv["status_system"].set(cd.get("system") or "-")

        access = cd.get("docking_access")
        docking = t(f"fleet_carrier.docking_{access}") if access else "-"
        if access and docking.endswith(f"docking_{access}"):
            docking = str(access).capitalize()
        if cd.get("allow_notorious"):
            docking += f"  {t('fleet_carrier.notorious_allowed')}"
        self._sv["status_docking"].set(docking)

        jr_curr = cd.get("jump_range_curr")
        jr_max  = cd.get("jump_range_max")
        if jr_curr is not None:
            if jr_max:
                self._sv["status_jump_range"].set(
                    t("fleet_carrier.jump_range_fmt", curr=jr_curr, max=jr_max))
            else:
                self._sv["status_jump_range"].set(
                    t("fleet_carrier.jump_range_simple", curr=jr_curr))
        else:
            self._sv["status_jump_range"].set("-")

        fuel = cd.get("fuel_level")
        cap  = cd.get("fuel_capacity") or 1000
        self._fuel_text_lbl.config(
            text=t("fleet_carrier.fuel_fmt", fuel=fuel or 0, capacity=cap)
            if fuel is not None else "-")

        self._refresh_jump(cd)

        # Finance
        self._sv["fin_balance"].set(_fmt_credits(cd.get("balance")))
        self._sv["fin_available"].set(_fmt_credits(cd.get("available_balance")))
        self._sv["fin_reserve"].set(_fmt_credits(cd.get("reserve_balance")))

        pct = cd.get("reserve_percent")
        if pct is not None:
            self._reserve_pct_lbl.config(text=f"{pct}%", fg=self.fg)
        else:
            self._reserve_pct_lbl.config(text="-", fg=self.fg_dim)

        rearm  = cd.get("tax_rearm")
        refuel = cd.get("tax_refuel")
        repair = cd.get("tax_repair")
        if rearm is None and refuel is None and repair is None:
            self._tax_lbl.config(text="-")
        else:
            fmt = lambda v: "-" if v is None else v
            self._tax_lbl.config(text=t("fleet_carrier.tax_fmt",
                                        rearm=fmt(rearm), refuel=fmt(refuel), repair=fmt(repair)))

        # Services — orange/white if active, grey if inactive
        crew_map = {c.get("CrewRole"): c for c in (cd.get("crew") or [])}
        for role, (dot, name_lbl, col) in self._service_labels.items():
            info      = crew_map.get(role, {})
            activated = info.get("Activated", False)
            enabled   = info.get("Enabled", False)
            active    = activated and enabled
            dot.config(fg=self.fg_active if active else self.fg_inactive)
            name_lbl.config(fg=self.fg_active if active else self.fg_inactive)

        # Cargo
        total   = cd.get("space_total")
        cargo   = cd.get("space_cargo")
        crew_sp = cd.get("space_crew")
        free    = cd.get("space_free")
        # Total also includes reserved market space and ship/module packs, so derive used from free space
        used    = total - free if total is not None and free is not None else None
        self._sv["cargo_total"].set(t("fleet_carrier.units_fmt", n=total) if total is not None else "-")
        self._sv["cargo_used"].set(t("fleet_carrier.units_fmt", n=cargo) if cargo is not None else "-")
        self._sv["cargo_free"].set(t("fleet_carrier.units_fmt", n=free)  if free is not None else "-")
        self._sv["cargo_crew"].set(t("fleet_carrier.units_fmt", n=crew_sp) if crew_sp is not None else "-")
        self._sv["cargo_used_total"].set(
            t("fleet_carrier.used_of_fmt", used=used, total=total)
            if total is not None and used is not None else "-")

        self._refresh_cargo_tables(cd)

        # Jump history
        history = cd.get("jump_history") or []
        if history == self._history_snapshot:
            return
        self._history_snapshot = deepcopy(history)
        for w in self._history_rows:
            w.destroy()
        self._history_rows.clear()
        if not history:
            lbl = tk.Label(self._history_frame,
                           text=f"  {t('fleet_carrier.no_jumps')}",
                           bg=self.sect_bg, fg=self.fg_dim, font=scaled_font(9, family="Helvetica"), anchor="w")
            lbl.pack(fill="x", padx=8, pady=2)
            self._history_rows.append(lbl)
        else:
            for entry in history[:10]:
                row = tk.Frame(self._history_frame, bg=self.sect_bg)
                row.pack(fill="x", padx=8, pady=1)
                ts_text = _fmt_ts(entry.get("timestamp", ""))
                if entry.get("exact", True) is False and ts_text != "-":
                    ts_text = f"~{ts_text}"
                tk.Label(row, text=ts_text,
                         bg=self.sect_bg, fg=self.fg_dim, font=scaled_font(9, family="Helvetica"),
                         width=20, anchor="w").pack(side="left")
                system_name = entry.get("system", "-")
                sys_lbl = tk.Label(row, text=system_name,
                         bg=self.sect_bg, fg=self.fg, font=scaled_font(9, family="Helvetica"),
                         anchor="w")
                sys_lbl.pack(side="left")
                self._make_copyable(sys_lbl, lambda name=system_name: name)
                self._history_rows.append(row)
        bind_mousewheel_recursive(self._history_frame, self._on_mousewheel)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _schedule_countdown(self):
        if self._countdown_job:
            try:
                self.after_cancel(self._countdown_job)
            except Exception:
                pass
        self._countdown_job = self.after(self._COUNTDOWN_INTERVAL, self._tick_countdown)

    def _tick_countdown(self):
        self._countdown_job = None
        cd = self._tracker.carrier_data if self._tracker else None
        self._refresh_jump(cd or {})

    def _refresh_jump(self, cd):
        destination, dep = pending_jump(cd) or (None, None)
        self._sv['jump_dest'].set((destination or '-') if dep else t('fleet_carrier.none_scheduled'))
        self._sv['jump_body'].set((cd.get('jump_body') or '-') if dep else '-')
        self._sv['jump_departure'].set(_fmt_ts(dep) if dep else '-')
        self._sv['jump_countdown'].set(_countdown(dep) if dep else '-')
        if dep:
            self._schedule_countdown()
        elif self._countdown_job:
            self.after_cancel(self._countdown_job)
            self._countdown_job = None

    def _on_mousewheel(self, event):
        self._wheel_remainder += -event.delta / 120
        steps = int(self._wheel_remainder)
        if steps:
            self._wheel_remainder -= steps
            self._canvas.yview_scroll(steps, 'units')
        return 'break'

    def destroy(self):
        if self._countdown_job:
            self.after_cancel(self._countdown_job)
            self._countdown_job = None
        if self._tracker:
            self._tracker.set_on_updated(None)
        super().destroy()
