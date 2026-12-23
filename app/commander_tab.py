"""Commander tab: career figures from the journals and personal records from the mining reports."""
import csv
import logging
import os
import threading
import tkinter as tk
from datetime import datetime
from tkinter import ttk

import commander_data as cd
import report_analysis as ra
from app_utils import bind_mousewheel_recursive, create_action_button, get_reports_dir
from config import load_mineral_prices, load_mineral_prices_scope, load_theme, scaled_font, scaled_px
from fleet_carrier_tracker import get_fleet_carrier_tracker
from localization import t
from mining_statistics import session_date
from report_details_view import read_csv_rows
from ui.help_link import create_help_link
from ui.theme import get_theme_colors
from ui.tooltip import ToolTip

log = logging.getLogger("EliteMining.CommanderTab")

_HEADER_EVENTS = frozenset({'LoadGame', 'Loadout', 'Location', 'FSDJump', 'CarrierJump', 'SetUserShipName',
                            'CarrierStats', 'CarrierBankTransfer', 'CarrierFinance'})


def _local(stamp, with_time=True):
    try:
        moment = datetime.fromisoformat(stamp.replace('Z', '+00:00')).astimezone()
    except (AttributeError, ValueError):
        return '—'
    return moment.strftime('%Y-%m-%d %H:%M' if with_time else '%Y-%m-%d')


class CommanderTab(tk.Frame):
    # The game writes its login events over a few seconds
    LOGIN_DELAY_MS = 3000

    def __init__(self, parent, app):
        colors = get_theme_colors(load_theme())
        self.bg, self.panel = colors['bg_dark'], colors['bg_accent']
        self.fg, self.dim = colors['fg'], colors['fg_muted']
        self.value_fg, self.change_fg = colors['value'], colors['success']
        self.title_fg = colors.get('accent', colors['fg_bright'])
        self.border = colors.get('border', colors['btn_bg'])
        super().__init__(parent, bg=self.bg)
        self.app = app
        self._career = None
        self._career_folder = None
        self._career_stale = True
        self._career_loaded = False
        self._career_request = 0
        self._records_request = 0
        self._records_shown = None
        self._login_job = None
        self._build()
        self.bind('<Map>', self._on_shown)

    # ---- events

    def on_journal_events(self, events):
        names = {event.get('event') for event in events}
        if names & cd.EVENTS:
            self._career_stale = True
            if self._login_job is not None:
                self.after_cancel(self._login_job)
            self._login_job = self.after(self.LOGIN_DELAY_MS, self._reload_if_visible)
        if names & _HEADER_EVENTS and self.winfo_viewable():
            self.after(500, self._show_header)

    def records_changed(self):
        """A mining report was saved, corrected or deleted."""
        if self.winfo_viewable():
            self._load_records()

    def _on_shown(self, event=None):
        self._show_header()
        self._reload_if_visible()
        self._load_records()

    def _reload_if_visible(self):
        self._login_job = None
        if self.winfo_viewable() and (self._career_stale or self._journal_folder() != self._career_folder):
            self._load_career()

    def _journal_folder(self):
        return getattr(self.app.cargo_monitor, 'journal_dir', None)

    # ---- background loading

    def _load_career(self):
        self._career_request += 1
        request, folder = self._career_request, self._journal_folder()
        self._career_stale, self._career_folder = False, folder
        if self._career is None:
            self.stamp.configure(text=t('commander.loading'))

        def work():
            try:
                career = cd.load_career(folder)
            except Exception:
                log.exception("Reading the commander figures failed")
                career = None
            self.after(0, done, career)

        def done(career):
            if request != self._career_request:
                return
            known = self._career and self._career['fid']
            first, self._career_loaded = not self._career_loaded, True
            self._career = career
            self._show_career()
            if first or (career and career['fid'] != known):
                self._load_records()

        threading.Thread(target=work, name="CommanderCareer", daemon=True).start()

    def _load_records(self):
        if not self._career_loaded:
            return  # the career scan starts this once the commander is known
        self._records_request += 1
        request, fid, name = self._records_request, *((self._career['fid'], self._career['name']) if self._career else (None, None))
        prices = ra.effective_prices(load_mineral_prices(), load_mineral_prices_scope())
        reports_dir, folder = get_reports_dir(), self._journal_folder()

        def work():
            rows, records = [], {}
            try:
                index = os.path.join(reports_dir, "sessions_index.csv")
                if os.path.exists(index):
                    rows = cd.commander_rows(read_csv_rows(index)[1], fid, name)
                records = cd.build_records(rows, prices, cd.core_counts(rows, folder))
            except (OSError, ValueError, csv.Error):
                log.exception("Reading the mining records failed")
            self.after(0, done, bool(rows), records)

        def done(has_reports, records):
            if request == self._records_request and (has_reports, records, name) != self._records_shown:
                self._records_shown = (has_reports, records, name)
                self._show_records(has_reports, records, name)

        threading.Thread(target=work, name="CommanderRecords", daemon=True).start()

    # ---- layout

    def _label(self, parent, text='', size=9, weight='normal', fg=None, **options):
        return tk.Label(parent, text=text, bg=parent.cget('bg'), fg=fg or self.fg,
                        font=scaled_font(size, weight), **options)

    def _panel(self, parent):
        return tk.Frame(parent, bg=self.panel, highlightthickness=1, highlightbackground=self.border)

    def _build(self):
        header = self._panel(self)
        header.pack(fill='x', padx=scaled_px(8), pady=scaled_px(8))
        header.columnconfigure(0, weight=1)
        self.name_label = self._label(header, '—', 14, 'bold', self.title_fg)
        self._header_panel = header
        header.bind('<Configure>', self._fit_header)
        self._header = {}
        for column, key in enumerate(('ship', 'balance', 'location'), 1):
            caption = self._label(header, t(f'commander.{key}'), 8, fg=self.dim)
            caption.grid(row=1, column=column, sticky='w', padx=scaled_px(12), pady=(scaled_px(6), 0))
            value = self._label(header, '—', 9, 'bold')
            value.grid(row=2, column=column, sticky='w', padx=scaled_px(12), pady=(0, scaled_px(6)))
            self._header[key] = (caption, value)
        self._total = self._label(header, '', 8, fg=self.dim)
        self._total.grid(row=3, column=2, sticky='w', padx=scaled_px(12), pady=(0, scaled_px(6)))
        self._total.grid_remove()
        self._total_tip = ToolTip(self._total, '')
        self._help = create_help_link(header, 'commander', t('common.help_tooltip'), ToolTip, bg=self.panel)
        self._help.grid(row=1, column=4, sticky='ne', padx=(0, scaled_px(8)), pady=(scaled_px(6), 0))

        notebook = ttk.Notebook(self)
        notebook.pack(fill='both', expand=True)
        self.notebook = notebook
        self._career_page = self._scroll_page(notebook, t('commander.subtab_career'))
        self._records_page = self._scroll_page(notebook, t('commander.subtab_records'))
        self._build_career(self._career_page)
        self._records_body = tk.Frame(self._records_page, bg=self.bg)
        self._records_body.pack(fill='x', padx=scaled_px(4), pady=scaled_px(6))

    def _fit_header(self, event=None):
        """The name sits beside the details, or above them when they don't fit in one row."""
        details = self._help.winfo_reqwidth() + scaled_px(8)
        for key, pair in self._header.items():
            labels = pair + (self._total,) if key == 'balance' and self._total.winfo_manager() else pair
            details += max(label.winfo_reqwidth() for label in labels) + scaled_px(24)
        beside = details + self.name_label.winfo_reqwidth() + scaled_px(28) <= self._header_panel.winfo_width()
        if beside:
            self.name_label.grid(row=1, column=0, rowspan=3, columnspan=1, sticky='w',
                                 padx=scaled_px(12), pady=scaled_px(4))
        else:
            self.name_label.grid(row=0, column=0, rowspan=1, columnspan=5, sticky='w',
                                 padx=scaled_px(12), pady=(scaled_px(4), 0))

    def _scroll_page(self, notebook, title):
        outer = tk.Frame(notebook, bg=self.bg)
        notebook.add(outer, text=title)
        canvas = tk.Canvas(outer, bg=self.bg, highlightthickness=0)
        bar = ttk.Scrollbar(outer, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        canvas.pack(side='left', fill='both', expand=True)
        page = tk.Frame(canvas, bg=self.bg)
        window = canvas.create_window((0, 0), window=page, anchor='nw')
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(window, width=e.width))
        page.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        page.canvas = canvas
        return page

    def _bind_wheel(self, page):
        canvas = page.canvas

        def scroll(event):
            if page.winfo_height() > canvas.winfo_height():
                canvas.yview_scroll(int(-event.delta / 120) or (-1 if event.delta > 0 else 1), 'units')
        bind_mousewheel_recursive(canvas, scroll)

    def _build_career(self, page):
        cards = tk.Frame(page, bg=self.bg)
        cards.pack(fill='x', padx=scaled_px(4), pady=scaled_px(4))
        cards.columnconfigure((0, 1), weight=1, uniform='cards')

        def card(index, key):
            frame = self._panel(cards)
            frame.grid(row=index // 2, column=index % 2, sticky='nsew', padx=scaled_px(4), pady=scaled_px(4))
            frame.columnconfigure(1, weight=3)
            self._label(frame, t(f'commander.section_{key}'), 10, 'bold', self.title_fg).grid(
                row=0, column=0, columnspan=4, sticky='w', padx=scaled_px(10), pady=(scaled_px(6), scaled_px(2)))
            return frame

        self._bars = {}
        ranks = [('rank', key, f'career_{key.lower()}') for key in cd.CAREER_RANKS]
        navy = ([('navy', key, f'navy_{key.lower()}') for key in cd.NAVY_RANKS]
                + [('rep', key, f'rep_{key.lower()}') for key in cd.REPUTATIONS])
        for index, (title, rows) in enumerate((('ranks', ranks), ('navy', navy))):
            frame = card(index, title)
            for row, (kind, key, text) in enumerate(rows, 1):
                self._bars[kind, key] = self._bar_row(frame, row, t(f'commander.{text}'))
            frame.columnconfigure(2, weight=1)
            frame.rowconfigure(len(rows) + 1, minsize=scaled_px(6))

        self._figures = {}
        for index, (section, items) in enumerate(cd.SECTIONS, 2):
            frame = card(index, section)
            for row, (key, *_rest) in enumerate(items, 1):
                self._label(frame, t(f'commander.{key}'), anchor='w').grid(
                    row=row, column=0, sticky='w', padx=(scaled_px(10), scaled_px(8)), pady=scaled_px(1))
                value = self._label(frame, '—', 9, 'bold')
                value.grid(row=row, column=1, sticky='e')
                change = self._label(frame, '', 8, fg=self.change_fg, anchor='e')
                change.grid(row=row, column=2, sticky='e', padx=(scaled_px(8), scaled_px(10)))
                self._figures[key] = (value, change)
            # Values line up between rows whether or not they changed
            frame.columnconfigure(2, minsize=scaled_px(92))
            frame.rowconfigure(len(items) + 1, minsize=scaled_px(6))

        self.stamp = self._label(page, '', 8, fg=self.dim, anchor='w', justify='left')
        self.stamp.pack(fill='x', padx=scaled_px(10), pady=(scaled_px(4), scaled_px(8)))
        self._wrap(self.stamp)
        self._bind_wheel(page)

    @staticmethod
    def _wrap(label):
        label.bind('<Configure>', lambda e: label.configure(wraplength=max(e.width - scaled_px(4), 1)))

    def _bar_row(self, frame, row, text):
        self._label(frame, text, anchor='w').grid(row=row, column=0, sticky='w',
                                                  padx=(scaled_px(10), scaled_px(8)), pady=scaled_px(1))
        name = self._label(frame, '—', 9, 'bold', self.value_fg, anchor='w')
        name.grid(row=row, column=1, sticky='w')
        track = tk.Frame(frame, bg=self.border, width=scaled_px(40), height=scaled_px(6))
        track.grid(row=row, column=2, sticky='ew', padx=scaled_px(6))
        fill = tk.Frame(track, bg=self.value_fg)
        percent = self._label(frame, '', 8, fg=self.dim, width=5, anchor='e')
        percent.grid(row=row, column=3, sticky='e', padx=(0, scaled_px(10)))
        return name, fill, percent

    # ---- showing data

    def _show_header(self):
        career = self._career
        self.name_label.configure(text=f"CMDR {career['name'] or '—'}" if career else '—')
        monitor = self.app.cargo_monitor
        self._header['ship'][1].configure(text=monitor.get_ship_info_string() or '—')
        self._header['location'][1].configure(text=self.app.get_current_system() or '—')
        caption, balance = self._header['balance']
        known = career is not None and career['credits'] is not None
        balance.configure(text=f"{career['credits']:,} CR" if known else '—')
        caption.configure(text=t('commander.balance_at', date=_local(career['credits_time'])) if known
                          else t('commander.balance'))
        self._show_total()
        self._fit_header()

    def _show_total(self):
        carrier = get_fleet_carrier_tracker().carrier_data
        total = cd.total_with_carrier(self._career, carrier)
        if total is None:
            self._total.grid_remove()
            return
        self._total.configure(text=t('commander.with_carrier', total=f'{total:,}'))
        self._total.grid()
        tip = t('commander.carrier_tip', balance=f"{carrier['balance']:,}")
        if carrier.get('balance_updated_at'):
            tip += ' ' + t('commander.carrier_tip_date', date=_local(carrier['balance_updated_at']))
        self._total_tip.text = tip

    @staticmethod
    def _set_bar(widgets, name, percent):
        label, fill, text = widgets
        label.configure(text=name)
        text.configure(text='—' if percent is None else f'{percent:.0f}%')
        if percent and percent > 0:
            fill.place(relx=0, rely=0, relheight=1, relwidth=min(percent, 100) / 100)
        else:
            fill.place_forget()

    def _show_career(self):
        self._show_header()
        career = self._career
        empty = career or {'ranks': {}, 'reputation': None, 'statistics': None, 'previous': None}
        for kind, keys in (('rank', cd.CAREER_RANKS), ('navy', cd.NAVY_RANKS)):
            for key in keys:
                level, progress = empty['ranks'].get(key, (None, None))
                name = '—' if level is None else cd.rank_name(key, level, navy=kind == 'navy')
                self._set_bar(self._bars[kind, key], name, progress)
        for key in cd.REPUTATIONS:
            value = (empty['reputation'] or {}).get(key)
            name = '—' if value is None else t('commander.level_' + cd.reputation_level(value))
            self._set_bar(self._bars['rep', key], name, value)
        for key, (value, change) in cd.career_rows(empty).items():
            self._figures[key][0].configure(text=value)
            self._figures[key][1].configure(text=change)
        if career is None:
            self.stamp.configure(text=t('commander.no_commander'))
            return
        parts = []
        if career['statistics_time']:
            parts.append(t('commander.as_of', date=_local(career['statistics_time'])))
        if career['previous_time']:
            parts.append(t('commander.changes_since', date=_local(career['previous_time'])))
        self.stamp.configure(text=' '.join(parts + [t('commander.progress_hint')]))

    def _show_records(self, has_reports, records, name):
        body = self._records_body
        for child in body.winfo_children():
            child.destroy()
        if not has_reports:
            self._label(body, t('commander.no_records'), 10, fg=self.dim).pack(anchor='w', padx=scaled_px(8),
                                                                              pady=scaled_px(12))
            return
        table = self._panel(body)
        table.pack(fill='x', padx=scaled_px(4))
        table.columnconfigure(2, weight=1)
        pad = {'padx': scaled_px(8), 'pady': scaled_px(6)}
        for column, key in enumerate(('record', 'result', 'where', 'date', 'commander')):
            self._label(table, t(f'commander.col_{key}'), 9, 'bold', self.dim).grid(row=0, column=column, sticky='w', **pad)
        tk.Frame(table, bg=self.title_fg, height=1).grid(row=1, column=0, columnspan=6, sticky='ew')
        line = 2
        any_local = False
        for key in cd.RECORD_KEYS:
            record = records.get(key)
            if record is None and key != 'value':
                continue
            self._label(table, t(f'commander.record_{key}'), wraplength=scaled_px(130), justify='left').grid(row=line, column=0, sticky='w', **pad)
            if record is None:
                self._label(table, t('commander.needs_prices'), fg=self.dim).grid(
                    row=line, column=1, columnspan=4, sticky='w', **pad)
                self._button(table, line, t('commander.set_prices'), self._open_prices)
            else:
                row = record['row']
                local = cd.is_local(row)
                any_local = any_local or local
                stamp = session_date(row.get('timestamp_utc'))
                cells = ((self._result(key, record['value']), self.value_fg, 'bold'),
                         (f"{row.get('system', '')}\n{row.get('body', '')}", self.fg, 'normal'),
                         (stamp.astimezone().strftime('%Y-%m-%d') if stamp else '—', self.fg, 'normal'),
                         (t('commander.local_history') if local else name or '—',
                          self.dim if local else self.fg, 'normal'))
                for column, (text, color, weight) in enumerate(cells, 1):
                    cell = self._label(table, text, 9, weight, color, justify='left', anchor='w')
                    cell.grid(row=line, column=column, sticky='ew', **pad)
                    if column == 2:
                        self._wrap(cell)
                    elif column == 4:
                        cell.configure(wraplength=scaled_px(110))
                self._button(table, line, t('commander.open_report'), lambda r=row: self._open_report(r))
            line += 1
        notes = [t('commander.note_tph', minutes=ra.MIN_RANK_SECONDS // 60),
                 t('commander.note_tpa', count=cd.MIN_RECORD_HITS), t('commander.note_value')]
        if any_local:
            notes.append(t('commander.note_local'))
        note = self._label(body, '\n'.join(notes), 8, fg=self.dim, anchor='w', justify='left')
        note.pack(fill='x', padx=scaled_px(6), pady=scaled_px(8))
        self._wrap(note)
        self._bind_wheel(self._records_page)

    def _button(self, table, line, text, command):
        create_action_button(table, text=text, command=command).grid(
            row=line, column=5, sticky='e', padx=scaled_px(8), pady=scaled_px(4))

    @staticmethod
    def _result(key, value):
        if key == 'tph':
            return t('commander.tph', value=f'{value:,.0f}')
        if key == 'tpa':
            return f'{value:,.1f} t'
        if key == 'longest':
            return t('commander.hours_minutes', hours=int(value) // 3600, minutes=int(value) % 3600 // 60)
        return cd.format_figure(value, {'haul': 'tons', 'value': 'credits', 'cores': 'count'}[key])

    # ---- actions

    def _open_report(self, row):
        self.app.prospector_panel.open_report_details_by_timestamp(
            row.get('system', ''), row.get('body', ''), row.get('timestamp_utc', ''))

    def _open_prices(self):
        panel = self.app.prospector_panel

        def saved():
            panel._refresh_reports_tab()
            self._load_records()
        panel._open_mineral_prices(on_saved=saved)
