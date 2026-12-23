"""Reports tab Details view: show one session report in-app and let the player correct it.

A report lives in two places: the Session_*.txt file (the record a CSV rebuild reads) and its
row in sessions_index.csv (what the Reports table shows). Corrections rewrite both together.
"""

import csv
import datetime as dt
import io
import json
import logging
import os
import re
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

import asteroid_log
import report_analysis as ra
from app_utils import bind_mousewheel_recursive, get_reports_dir
from config import _atomic_write_text, _load_cfg, _save_cfg, load_theme, scaled_font, scaled_px
from mining_statistics import (MINERAL_BUCKETS, YIELD_BUCKETS, mineral_distribution, parse_mineral_distribution,
                               parse_mineral_performance, parse_yield_distribution, read_session_report,
                               yield_distribution)
from ui.striped_treeview import StripedTreeview
from ui.table_sort import TableSorter
from ui.tooltip import add_header_tooltips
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

log = logging.getLogger("prospector_panel")

CSV_FIELDS = ['timestamp_utc', 'system', 'body', 'elapsed', 'total_tons', 'overall_tph',
              'asteroids_prospected', 'materials_tracked', 'hit_rate_percent', 'avg_quality_percent',
              'total_average_yield', 'best_material', 'materials_breakdown', 'material_tph_breakdown',
              'prospectors_used', 'engineering_materials', 'comment', 'commander']
BACKUP_DIR = "Original Reports"
NUMBER_KEYS = ('minerals', 'duration')
_PAIR_RE = re.compile(r'([^:;,]+?):\s*([\d.]+)\s*t(?:\s*\(([\d.]+)%\))?')
_HEADER_RE = re.compile(r'^=== .+ ===\s*$', re.M)


# ---------------------------------------------------------------- pure helpers

def parse_duration(text):
    m = re.fullmatch(r'\s*(\d+):([0-5]?\d):([0-5]?\d)\s*', text or '')
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) if m else None


def format_duration(seconds):
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def fmt_tons(value):
    value = float(value)
    return f"{value:.0f}" if value.is_integer() else f"{value:.1f}"


def parse_breakdown(text):
    """'Platinum: 12.0t (45.3%); Painite: 3.0t' -> {name: (tons, pct or None)}"""
    out = {}
    for name, tons, pct in _PAIR_RE.findall(text or ''):
        name = name.strip()
        if name and name != '—':
            try:
                out[name] = (float(tons), float(pct) if pct else None)
            except ValueError:
                pass
    return out


def format_breakdown(minerals, pcts, sep='; '):
    pairs = []
    for name, tons in sorted(minerals.items(), key=lambda kv: kv[1], reverse=True):
        pct = pcts.get(name)
        pairs.append(f"{name}: {tons:.1f}t" + (f" ({pct:.1f}%)" if pct is not None else ''))
    return sep.join(pairs)


def report_figures(minerals, seconds):
    """(total tons, overall T/hr, {mineral: T/hr}); rates are 0 when the duration is 0."""
    hours = seconds / 3600.0 if seconds else 0.0
    total = sum(minerals.values())
    rates = {name: (tons / hours if hours > 0 else 0.0) for name, tons in minerals.items()}
    return total, (total / hours if hours > 0 else 0.0), rates


def _key(name):
    return re.sub(r'\s+', '', name or '').lower()


def _find_section(content, name):
    """(header start, body start, end) of '=== name ===', or None. end is the next header or EOF."""
    m = re.search(rf'^=== {re.escape(name)} ===[ \t]*$', content, re.M)
    if not m:
        return None
    body_start = m.end() + 1 if m.end() < len(content) else m.end()
    nxt = _HEADER_RE.search(content, body_start)
    return m.start(), body_start, nxt.start() if nxt else len(content)


def _replace_section(content, name, body_lines, before=None):
    """Replace a section body, or add the section (before section `before`, else at the end)."""
    span = _find_section(content, name)
    if span:
        _start, body_start, end = span
        tail = "\n" if end < len(content) else ""
        return content[:body_start] + "\n".join(body_lines) + "\n" + tail + content[end:]
    block = f"=== {name} ===\n" + "\n".join(body_lines) + "\n"
    anchor = _find_section(content, before) if before else None
    if anchor:
        head, rest = content[:anchor[0]].rstrip('\n'), content[anchor[0]:]
        return head + "\n\n" + block + "\n" + rest
    return content.rstrip('\n') + "\n\n" + block


def _remove_section(content, name):
    span = _find_section(content, name)
    if not span:
        return content
    head, rest = content[:span[0]].rstrip('\n'), content[span[2]:]
    return head + ("\n\n" + rest if rest else "\n")


def minerals_from_report(content):
    """Mined tons from the report text, merged the same way the CSV rebuild does."""
    minerals = {}
    cargo = _find_section(content, 'CARGO MATERIAL BREAKDOWN')
    if cargo:
        text = content[cargo[1]:cargo[2]]
        for name, tons in re.findall(r'^([A-Za-z.\s]+):\s*([\d.]+)t\b', text, re.M):
            minerals[name.strip()] = minerals.get(name.strip(), 0.0) + float(tons)
    refined = _find_section(content, 'REFINED CARGO TRACKING')
    if refined:
        text = content[refined[1]:refined[2]]
        for name, tons in re.findall(r'^([A-Za-z.\s]+):\s*([\d.]+)t\s*$', text, re.M):
            if not name.strip().startswith('Total'):
                minerals[name.strip()] = minerals.get(name.strip(), 0.0) + float(tons)
    if not minerals:
        section = _find_section(content, 'REFINED MINERALS')
        if section:
            for name, tons in re.findall(r'- ([A-Za-z.\s]+) ([\d.]+)t', content[section[1]:section[2]]):
                minerals[name.strip()] = minerals.get(name.strip(), 0.0) + float(tons)
    return minerals


def report_header(content):
    """(body, duration, ship, edited) read from the report text."""
    lines = content.split('\n')
    parts = lines[0].split('—') if lines and lines[0].startswith('Session:') else []
    body = parts[1].strip() if len(parts) > 1 else ''
    duration = parts[2].strip() if len(parts) > 2 else ''
    ship = next((ln[6:].split(' |')[0].strip() for ln in lines[1:6] if ln.startswith('Ship: ')), '')
    edited = next((ln[8:].strip() for ln in lines[1:8] if ln.startswith('Edited: ')), '')
    return body, duration, ship, edited


def _rewrite_performance(content, minerals):
    lines = content.split('\n')
    try:
        start = next(i for i, ln in enumerate(lines)
                     if ln.strip() in ('--- Mineral Performance ---', '--- Material Performance ---'))
    except StopIteration:
        return content
    wanted = {_key(n): q for n, q in minerals.items()}
    out, i = lines[:start + 1], start + 1
    while i < len(lines):
        ln = lines[i]
        if not ln.strip() or ln.startswith(('Overall Quality', 'Best Performer', '===')) or not ln.endswith(':'):
            break
        name, block, i = ln[:-1].strip(), [ln], i + 1
        while i < len(lines) and lines[i].startswith(' ') and lines[i].strip().startswith('•'):
            block.append(lines[i])
            i += 1
        hits = next((int(m[1]) for b in block for m in [re.search(r'•\s*(?:Hits|Finds):\s*(\d+)', b)] if m), 0)
        block = [b for b in block if not re.match(r'\s*•\s*Tons(?:/Hit)?:', b)]
        tons = wanted.get(_key(name), 0.0)
        block.append(f"  • Tons: {tons:.1f}t")
        if tons > 0 and hits > 0:
            block.append(f"  • Tons/Hit: {tons / hits:.2f}t/hit")
        out += block
    return "\n".join(out + lines[i:])


def apply_report_corrections(content, changes, minerals, seconds, edited_stamp):
    """Report text with the corrections applied; every part it doesn't own is left as it was.

    changes: any of body, ship, duration (HH:MM:SS), minerals, prospectors, comment.
    minerals/seconds: the full corrected tons and duration, used whenever numbers change.
    """
    lines = content.split('\n')
    numbers = any(k in changes for k in NUMBER_KEYS)
    total, _tph, rates = report_figures(minerals, seconds)
    if lines and lines[0].startswith('Session:'):
        parts = lines[0].split('—')
        if 'body' in changes and len(parts) > 1:
            parts[1] = f" {changes['body']} "
        if 'duration' in changes and len(parts) > 2:
            parts[2] = f" {changes['duration']} "
        if numbers and len(parts) > 3:
            parts[3] = re.sub(r'Total \d+(?:\.\d+)?t', f"Total {fmt_tons(total)}t", parts[3], count=1)
        lines[0] = '—'.join(parts)
    meta_end = 1
    while meta_end < len(lines) and lines[meta_end].startswith(('Ship:', 'Ring Type:', 'Commander:', 'Edited:')):
        meta_end += 1
    meta = lines[1:meta_end]
    if 'ship' in changes:
        meta = [m for m in meta if not m.startswith('Ship:')]
        if changes['ship']:
            meta.insert(0, f"Ship: {changes['ship']}")
    meta = [m for m in meta if not m.startswith('Edited:')] + [f"Edited: {edited_stamp}"]
    content = "\n".join([lines[0]] + meta + lines[meta_end:])

    if numbers:
        hours = seconds / 3600.0 if seconds else 0.0
        refined = [f" - {name} {fmt_tons(q)}t" + (f" ({rates[name]:.2f} t/hr)" if hours > 0 else '')
                   for name, q in sorted(minerals.items(), key=lambda kv: kv[0].casefold())]
        content = _replace_section(content, 'REFINED MINERALS', refined or [" - No refined minerals."])
        content = _rewrite_performance(content, minerals)
        content = _remove_section(content, 'REFINED CARGO TRACKING')
        limpets = changes.get('prospectors')
        if limpets is None:
            m = re.search(r'Prospector Limpets Used:\s*(\d+)', content)
            limpets = int(m[1]) if m else 0
        cargo = [f"Prospector Limpets Used: {limpets}", f"Materials Collected: {len(minerals)} types", ""]
        cargo += [f"{name}: {q:.1f}t" + (f" ({rates[name]:.1f} t/hr)" if hours > 0 else '')
                  for name, q in sorted(minerals.items(), key=lambda kv: kv[1], reverse=True)]
        before = next((s for s in ('ENGINEERING MATERIALS COLLECTED', 'SESSION COMMENT')
                       if _find_section(content, s)), None)
        content = _replace_section(content, 'CARGO MATERIAL BREAKDOWN', cargo, before)
    elif 'prospectors' in changes:
        line = f"Prospector Limpets Used: {changes['prospectors']}"
        cargo = _find_section(content, 'CARGO MATERIAL BREAKDOWN')
        if re.search(r'Prospector Limpets Used:\s*\d+', content):
            content = re.sub(r'Prospector Limpets Used:\s*\d+', line, content, count=1)
        elif cargo:
            # Older reports list cargo without a limpet line; keep their cargo lines
            content = content[:cargo[1]] + line + "\n" + content[cargo[1]:]
        else:
            content = _replace_section(content, 'CARGO MATERIAL BREAKDOWN',
                                       [f"Prospector Limpets Used: {changes['prospectors']}"])

    if 'comment' in changes:
        comment = changes['comment'].strip()
        content = (_replace_section(content, 'SESSION COMMENT', comment.split('\n')) if comment
                   else _remove_section(content, 'SESSION COMMENT'))
    return content


def csv_updates(changes, minerals, seconds, pcts, sep):
    updates = {}
    if 'body' in changes:
        updates['body'] = changes['body']
    if 'duration' in changes:
        updates['elapsed'] = changes['duration']
    if any(k in changes for k in NUMBER_KEYS):
        total, tph, rates = report_figures(minerals, seconds)
        updates['total_tons'] = round(total, 1)
        updates['overall_tph'] = round(tph, 2)
        updates['materials_breakdown'] = format_breakdown(minerals, pcts, sep)
        updates['material_tph_breakdown'] = (", ".join(f"{n}: {rates[n]:.1f}" for n in sorted(minerals))
                                             if seconds else '')
    if 'prospectors' in changes:
        updates['prospectors_used'] = str(changes['prospectors'])
    if 'comment' in changes:
        updates['comment'] = changes['comment'].strip()
    return updates


def read_csv_rows(csv_path):
    with open(csv_path, 'r', newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or CSV_FIELDS), list(reader)


def write_csv_rows(csv_path, fields, rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields, extrasaction='ignore')
    writer.writeheader()
    writer.writerows(rows)
    _atomic_write_text(csv_path, buf.getvalue(), allow_fallback=False, newline='')


def replace_csv_row(csv_path, timestamp, updates=None, row=None):
    """Update (or replace) the one row with this timestamp; returns its previous contents."""
    fields, rows = read_csv_rows(csv_path)
    matches = [r for r in rows if r.get('timestamp_utc') == timestamp]
    if len(matches) != 1:
        raise ValueError(f"expected one CSV row for {timestamp}, found {len(matches)}")
    old = dict(matches[0])
    if row is not None:
        matches[0].clear()
        matches[0].update(row)
    if updates:
        matches[0].update({k: v for k, v in updates.items()})
    # An older index may lack a column being written; the writer would drop the value
    fields += [k for k in matches[0] if k not in fields and k in CSV_FIELDS]
    write_csv_rows(csv_path, fields, rows)
    return old


def backup_paths(reports_dir, txt_path):
    folder = os.path.join(reports_dir, BACKUP_DIR)
    base = os.path.basename(txt_path)
    return os.path.join(folder, base), os.path.join(folder, base + '.json')


def has_backup(reports_dir, txt_path):
    return all(os.path.exists(p) for p in backup_paths(reports_dir, txt_path))


def remove_report_backup(reports_dir, txt_name):
    for path in backup_paths(reports_dir, txt_name):
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError as e:
            log.warning(f"Could not remove report backup {path}: {e}")


def delete_session_reports(reports_dir, csv_path, timestamps):
    """Delete these sessions' report files and index rows; returns (deleted, locked) timestamp sets.

    A report file that can't be moved (open in another program) keeps both its file and its row,
    so a later rebuild can't bring back a half-deleted session. Index failures undo the moves.
    """
    names = [n for n in os.listdir(reports_dir) if n.startswith('Session_') and n.endswith('.txt')]
    staged, locked = {}, set()
    for ts in timestamps:
        try:
            stamp = file_stamp_of(ts)
        except ValueError:
            stamp = None
        name = next((n for n in names if stamp and stamp in n), None)
        if name is None:
            staged[ts] = None
            continue
        path = os.path.join(reports_dir, name)
        try:
            os.replace(path, path + '.deleting')
            staged[ts] = name
        except OSError as e:
            log.warning(f"Could not delete report {name}: {e}")
            locked.add(ts)
    try:
        if staged and os.path.exists(csv_path):
            _, rows = read_csv_rows(csv_path)
            write_csv_rows(csv_path, CSV_FIELDS, [r for r in rows if r.get('timestamp_utc') not in staged])
    except Exception:
        for name in filter(None, staged.values()):
            path = os.path.join(reports_dir, name)
            try:
                os.replace(path + '.deleting', path)
            except OSError as e:
                log.error(f"Could not put back report {name} after a failed delete: {e}")
        raise
    for name in filter(None, staged.values()):
        try:
            os.remove(os.path.join(reports_dir, name + '.deleting'))
        except OSError as e:
            log.warning(f"Could not remove staged report {name}: {e}")
        remove_report_backup(reports_dir, name)
    return set(staged), locked


def remove_report_screenshot(reports_dir, report_id, path):
    """Unlink a screenshot from a report; the copy in Detailed Reports/Screenshots is deleted too."""
    folder = os.path.join(reports_dir, "Detailed Reports")
    mapping = os.path.join(folder, "screenshot_mappings.json")
    try:
        with open(mapping, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    if path in data.get(report_id, []):
        data[report_id].remove(path)
        if not data[report_id]:
            del data[report_id]
        _atomic_write_text(mapping, json.dumps(data, indent=2), allow_fallback=False)
    copies = os.path.normcase(os.path.abspath(os.path.join(folder, "Screenshots")))
    if os.path.normcase(os.path.dirname(os.path.abspath(path))) == copies and os.path.exists(path):
        try:
            os.remove(path)
        except OSError as e:
            log.warning(f"Could not delete screenshot {path}: {e}")


def save_report_corrections(reports_dir, csv_path, txt_path, timestamp, changes, minerals, seconds,
                            pcts, sep='; ', now=None):
    """Write the corrected report and CSV row; the original is kept once in Original Reports."""
    content = read_session_report(txt_path)
    if not content:
        raise OSError(f"report file not readable: {txt_path}")
    stamp = (now or dt.datetime.now()).strftime("%Y-%m-%d %H:%M")
    new_content = apply_report_corrections(content, changes, minerals, seconds, stamp)
    updates = csv_updates(changes, minerals, seconds, pcts, sep)
    _fields, rows = read_csv_rows(csv_path)
    current = next((r for r in rows if r.get('timestamp_utc') == timestamp), None)
    if current is None:
        raise ValueError(f"no CSV row for {timestamp}")
    txt_backup, row_backup = backup_paths(reports_dir, txt_path)
    if not has_backup(reports_dir, txt_path):
        _atomic_write_text(txt_backup, content, allow_fallback=False)
        _atomic_write_text(row_backup, json.dumps(current, ensure_ascii=False, indent=2), allow_fallback=False)
    _atomic_write_text(txt_path, new_content, allow_fallback=False)
    try:
        replace_csv_row(csv_path, timestamp, updates)
    except Exception:
        _atomic_write_text(txt_path, content, allow_fallback=False)
        raise
    return new_content


def restore_report_original(reports_dir, csv_path, txt_path, timestamp):
    """Put the original report and CSV row back, keeping the player's comment; returns the restored row."""
    txt_backup, row_backup = backup_paths(reports_dir, txt_path)
    with open(txt_backup, 'r', encoding='utf-8') as f:
        original = f.read()
    with open(row_backup, 'r', encoding='utf-8') as f:
        row = json.load(f)
    current = read_session_report(txt_path)
    rows = read_csv_rows(csv_path)[1]
    now = next((r for r in rows if r.get('timestamp_utc') == timestamp), None)
    comment = (now or row).get('comment', '')
    if comment != row.get('comment', ''):
        row['comment'] = comment
        original = (_replace_section(original, 'SESSION COMMENT', comment.strip().split(chr(10))) if comment.strip()
                    else _remove_section(original, 'SESSION COMMENT'))
    _atomic_write_text(txt_path, original, allow_fallback=False)
    try:
        replace_csv_row(csv_path, timestamp, row=row)
    except Exception:
        _atomic_write_text(txt_path, current, allow_fallback=False)
        raise
    remove_report_backup(reports_dir, txt_path)
    return row


def _graph_prefix(file_stamp, system, body):
    def clean(text):
        return "".join(c for c in text if c.isalnum() or c in (' ', '-', '_')).strip().replace(' ', '_')
    prefix = f"Session_{file_stamp}"
    if system:
        prefix += f"_{clean(system)}"
    if body:
        prefix += f"_{clean(body)}"
    return prefix


def _rekey_json(path, renames, rename_values=None):
    if not os.path.exists(path):
        return
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        changed = False
        for old, new in renames:
            if old in data and old != new:
                data[new] = data.pop(old)
                changed = True
        if rename_values:
            for key, value in data.items():
                if isinstance(value, dict):
                    for field, name in list(value.items()):
                        if isinstance(name, str) and name in rename_values:
                            value[field] = rename_values[name]
                            changed = True
        if changed:
            _atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False), allow_fallback=False)
    except Exception as e:
        log.warning(f"Could not update {path} after a ring rename: {e}")


def carry_linked_files(reports_dir, file_stamp, system, display_date, timestamp_raw, old_body, new_body):
    """Keep the Mining Card, graphs, detailed report and screenshots linked after a ring rename."""
    if not old_body or old_body == new_body:
        return
    sys_ = system.replace(' ', '_')
    cards = os.path.join(reports_dir, "Cards")
    old_card = os.path.join(cards, f"Session_{file_stamp}_{sys_}_{old_body.replace(' ', '_')}_Card.png")
    new_card = os.path.join(cards, f"Session_{file_stamp}_{sys_}_{new_body.replace(' ', '_')}_Card.png")
    try:
        if os.path.exists(old_card) and not os.path.exists(new_card):
            os.replace(old_card, new_card)
    except OSError as e:
        log.warning(f"Could not rename mining card after a ring rename: {e}")

    graphs = os.path.join(reports_dir, "Graphs")
    old_prefix, new_prefix = _graph_prefix(file_stamp, system, old_body), _graph_prefix(file_stamp, system, new_body)
    renamed = {}
    if os.path.isdir(graphs) and old_prefix != new_prefix:
        for name in os.listdir(graphs):
            if name.startswith(old_prefix + "_") and name.endswith('.png'):
                new_name = new_prefix + name[len(old_prefix):]
                try:
                    os.replace(os.path.join(graphs, name), os.path.join(graphs, new_name))
                    renamed[name] = new_name
                except OSError as e:
                    log.warning(f"Could not rename graph {name}: {e}")
        _rekey_json(os.path.join(graphs, "graph_mappings.json"), [(old_prefix, new_prefix)], renamed)

    detailed = os.path.join(reports_dir, "Detailed Reports")
    ids = [(f"{display_date}_{system}_{old_body}", f"{display_date}_{system}_{new_body}"),
           (f"{timestamp_raw}_{system}_{old_body}", f"{timestamp_raw}_{system}_{new_body}")]
    _rekey_json(os.path.join(detailed, "detailed_report_mappings.json"), ids)
    _rekey_json(os.path.join(detailed, "screenshot_mappings.json"), ids)


def file_stamp_of(timestamp_raw):
    return dt.datetime.fromisoformat(timestamp_raw.replace('Z', '')).strftime("%Y-%m-%d_%H-%M-%S")


def selected_minerals(minerals, perf):
    """Full names of the minerals mined or tracked in the session, most tons first. The ticked list
    itself isn't saved in reports, so this stands in for it."""
    names = [n for n, q in sorted((minerals or {}).items(), key=lambda kv: -(kv[1] or 0)) if q and q > 0]
    names += list(perf or {})
    result = []
    for name in names:
        full = ra.expand_material_name(name)
        if full and full.lower() not in {n.lower() for n in result}:
            result.append(full)
    return result


def rock_selected_pct(rock, selected):
    """Surface % of the selected minerals on one rock, added together; selected is a lower-case set."""
    return sum(pct for name, pct in rock['minerals'] if name.lower() in selected)


def rock_flags(rocks):
    """Per rock: 'mined_out' when nothing is left, else None. Mined-out rocks don't count, as during a
    live session; a rock prospected twice counts twice there too, so it isn't singled out here."""
    return ['mined_out' if rock['remaining'] is not None and rock['remaining'] < 0.01 else None
            for rock in rocks or ()]


def rock_distributions(rocks, selected):
    """(yield distribution, (mineral rows, total)) worked out from logged rocks, as a report saves them.
    Mined-out rocks are left out. Either part is None without data."""
    live = [r for r, flag in zip(rocks or (), rock_flags(rocks)) if flag is None]
    if not live:
        return None, None
    yields = [(rock_selected_pct(r, selected), bool(r['motherlode']) and r['motherlode'].lower() in selected)
              for r in live]
    rows = mineral_distribution([{name: pct for name, pct in r['minerals'] if pct > 0} for r in live])
    return yield_distribution(yields), ((rows, len(live)) if rows else None)


def rock_mineral_stats(rocks):
    """{lower-case mineral: {'name', 'found', 'avg', 'low', 'best'}} over the rocks it was found in,
    most often found first; mined-out rocks left out."""
    found, names = {}, {}
    for rock, flag in zip(rocks or (), rock_flags(rocks)):
        if flag is None:
            for name, pct in rock['minerals']:
                if pct > 0:
                    found.setdefault(name.lower(), []).append(pct)
                    names.setdefault(name.lower(), name)
    stats = {key: {'name': names[key], 'found': len(pcts), 'avg': sum(pcts) / len(pcts), 'low': min(pcts),
                   'best': max(pcts)} for key, pcts in found.items()}
    return dict(sorted(stats.items(), key=lambda kv: (-kv[1]['found'], kv[1]['name'])))


def load_report_details_column_widths():
    return dict(_load_cfg().get("report_details_column_widths", {}) or {})


def save_report_details_column_widths(widths):
    cfg = _load_cfg()
    cfg["report_details_column_widths"] = widths
    _save_cfg(cfg)


# ---------------------------------------------------------------- view

_COLUMNS = ("mineral", "tons", "tph", "avg", "best", "hits", "core_hits", "tons_hit")
_BASE_WIDTHS = {"mineral": 190, "tons": 70, "tph": 70, "avg": 80, "best": 70, "hits": 55,
                "core_hits": 75, "tons_hit": 75}


class ReportDetailsMixin:
    """Mixed into ProspectorPanel next to ReportsTabMixin."""

    # ---- data

    def _rd_colors(self):
        c = get_theme_colors(load_theme())
        try:
            bg = ttk.Style().lookup('TFrame', 'background') or c['bg']
        except Exception:
            bg = c['bg']
        muted = c.get('fg_muted', '#888888')
        return {
            'bg': bg, 'panel': c.get('panel', c.get('bg_accent', '#2d2d2d')),
            'border': c.get('border', '#444444'), 'fg': c.get('fg', '#e6e6e6'),
            'muted': '#888888' if muted == 'gray' else muted, 'value': c.get('value', '#ffcc00'),
            'btn_bg': c.get('btn_bg', '#333333'), 'btn_fg': c.get('btn_fg', '#ffffff'),
            'btn_hover': c.get('btn_bg_hover', '#444444'),
            'changed': c.get('accent', c.get('value', '#ffcc00')),
            'error': c.get('error', '#D06A6A'), 'success': c.get('success', '#4FB87A'),
            'info': c.get('info', '#5B9BD5'), 'warning': c.get('warning', '#D9A441'),
        }

    @staticmethod
    def _rd_display_name(name):
        return get_abbr(name) if name == 'Low Temperature Diamonds' else get_material(name)

    def _rd_load(self, session):
        file_path = session.get('file_path', '')
        content = read_session_report(file_path) if file_path else ''
        txt_body, txt_duration, txt_ship, edited = report_header(content)
        raw_breakdown = session.get('cargo_raw', '')
        pairs = parse_breakdown(raw_breakdown if raw_breakdown != '—' else '')
        minerals = {n: q for n, (q, _p) in pairs.items()}
        if not minerals and content:
            minerals = minerals_from_report(content)
        duration = session.get('duration') or txt_duration
        limpets = str(session.get('prospects', '')).strip()
        eng = {}
        for pair in (session.get('engineering_materials') or '').split(','):
            if ':' in pair:
                name, _, qty = pair.partition(':')
                try:
                    eng[name.strip()] = int(qty)
                except ValueError:
                    pass
        try:
            ring_type = self._ring_details(session.get('system', ''), session.get('body', ''))[0]
        except Exception:
            ring_type = ''
        return {
            'system': session.get('system', ''), 'body': session.get('body', '') or txt_body,
            'ring_type': ring_type, 'date': session.get('date', ''), 'duration': duration,
            'seconds': parse_duration(duration) or 0,
            'ship': session.get('ship_name') or session.get('_ship_display') or txt_ship,
            'ship_raw': txt_ship, 'session_type': self._extract_session_type_from_data(session) if file_path else '',
            'minerals': minerals, 'pcts': {n: p for n, (_q, p) in pairs.items() if p is not None},
            'sep': '; ' if ';' in raw_breakdown or not raw_breakdown.strip(', —') else ', ',
            'perf': parse_mineral_performance(file_path) if file_path else {},
            'asteroids': session.get('asteroids', '—'), 'hit_rate': session.get('hit_rate', '—'),
            'quality': session.get('quality', '—'),
            'limpets': limpets if limpets.isdigit() else '', 'eng': eng,
            'comment': session.get('comment', '') or '', 'edited': edited, 'file_path': file_path,
            'timestamp_raw': session.get('timestamp_raw', ''),
            'total_hits': session.get('total_hits') or session.get('total_finds'),
            'core_asteroids': ra.core_asteroids_from_report(content),
            'yield_dist': parse_yield_distribution(content),
            'mineral_dist': parse_mineral_distribution(content),
            'rocks': asteroid_log.session_asteroids(session.get('timestamp_raw', '')),
            'has_backup': bool(file_path) and has_backup(self.reports_dir, file_path),
        }

    # ---- open / close / step

    def _show_report_details(self, item):
        session = self.reports_tab_session_lookup.get(item)
        if not session:
            return
        if not self._rd_confirm_discard():
            return
        self._rd_item = item
        self._rd_editing = False
        tree = self.reports_tree_tab
        tree.selection_set(item)
        tree.see(item)
        if getattr(self, '_rd_frame', None) is None or not self._rd_frame.winfo_exists():
            self._rd_frame = tk.Frame(self._reports_main_frame.master)
            self._rd_frame.bind('<Escape>', lambda e: self._rd_escape())
        self._rd_data = self._rd_load(session)
        self._rd_render()
        self._reports_main_frame.grid_remove()
        self._rd_frame.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        self._rd_frame.focus_set()

    def _hide_report_details(self):
        if not self._rd_confirm_discard():
            return
        self._rd_editing = False
        frame = getattr(self, '_rd_frame', None)
        if frame is not None and frame.winfo_exists():
            frame.grid_remove()
        self._reports_main_frame.grid()
        item = getattr(self, '_rd_item', None)
        if item and self.reports_tree_tab.exists(item):
            self.reports_tree_tab.see(item)
        self.reports_tree_tab.focus_set()

    def _rd_step(self, step):
        children = list(self.reports_tree_tab.get_children())
        if getattr(self, '_rd_item', None) not in children:
            return
        index = children.index(self._rd_item) + step
        if 0 <= index < len(children):
            self._show_report_details(children[index])

    def _rd_escape(self):
        if getattr(self, '_rd_editing', False):
            self._rd_cancel_edit()
        else:
            self._hide_report_details()

    def _rd_confirm_discard(self):
        if not getattr(self, '_rd_editing', False) or not self._rd_changes():
            return True
        from ui.dialogs import centered_yesno_dialog
        if centered_yesno_dialog(self.winfo_toplevel(), t('report_details.discard_title'),
                                 t('report_details.discard_message')):
            self._rd_editing = False
            return True
        return False

    # ---- widgets

    def _rd_button(self, parent, text, command, accent=False):
        c = self._rd_colors()
        bg, fg = (c['changed'], c['bg']) if accent else (c['btn_bg'], c['btn_fg'])
        btn = tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                        activebackground=c['btn_hover'], activeforeground=c['btn_fg'],
                        relief="flat", bd=0, highlightthickness=1, highlightbackground=c['border'],
                        font=scaled_font(9), padx=scaled_px(10), pady=scaled_px(3), cursor="hand2")
        return btn

    def _rd_label(self, parent, text='', size=9, color='fg', bold=False, bg=None, **kw):
        c = self._rd_colors()
        font = scaled_font(size, "bold") if bold else scaled_font(size)
        return tk.Label(parent, text=text, bg=bg or c['bg'], fg=c[color], font=font, anchor="w", **kw)

    def _rd_entry(self, parent, key, value, width=24):
        c = self._rd_colors()
        var = tk.StringVar(value=value)
        entry = tk.Entry(parent, textvariable=var, width=width, bg=c['panel'], fg=c['fg'],
                         insertbackground=c['fg'], relief="flat", highlightthickness=1,
                         highlightbackground=c['border'], highlightcolor=c['changed'], font=scaled_font(10))
        var.trace_add('write', lambda *_a: self._rd_field_changed(key, var.get(), entry))
        entry.bind('<Escape>', lambda e: (self._rd_escape(), 'break')[1])
        entry.bind('<FocusIn>', lambda e: entry.after(0, lambda: entry.selection_clear() if entry.winfo_exists() else None))
        self._rd_mark(entry, key, value)
        return entry

    def _rd_mark(self, widget, key, value):
        c = self._rd_colors()
        changed = str(value).strip() != str(self._rd_orig_value(key)).strip()
        try:
            widget.configure(fg=c['changed'] if changed else c['fg'])
        except tk.TclError:
            pass

    def _rd_orig_value(self, key):
        d = self._rd_data
        return {'body': d['body'], 'ship': d['ship'], 'duration': d['duration'],
                'limpets': d['limpets'], 'comment': d['comment']}.get(key, '')

    # ---- render

    def _rd_render(self):
        frame = self._rd_frame
        c = self._rd_colors()
        for child in frame.winfo_children():
            child.destroy()
        frame.configure(bg=c['bg'])
        d = self._rd_data
        editing = getattr(self, '_rd_editing', False)
        draft = self._rd_draft if editing else None

        bar = tk.Frame(frame, bg=c['bg'])
        bar.pack(fill="x")
        children = list(self.reports_tree_tab.get_children())
        index = children.index(self._rd_item) if self._rd_item in children else -1
        prev_btn = self._rd_button(bar, t('report_details.previous'), lambda: self._rd_step(-1))
        next_btn = self._rd_button(bar, t('report_details.next'), lambda: self._rd_step(1))
        prev_btn.pack(side="left")
        next_btn.pack(side="left", padx=(scaled_px(4), 0))
        if index <= 0 or editing:
            prev_btn.configure(state="disabled")
        if index < 0 or index >= len(children) - 1 or editing:
            next_btn.configure(state="disabled")
        if editing:
            self._rd_button(bar, t('report_details.cancel'), self._rd_cancel_edit).pack(side="right")
            self._rd_button(bar, t('report_details.save'), self._rd_save, accent=True).pack(
                side="right", padx=(0, scaled_px(6)))
        else:
            self._rd_button(bar, t('report_details.close'), self._hide_report_details).pack(
                side="right", padx=(scaled_px(6), 0))
            edit_btn = self._rd_button(bar, t('report_details.edit'), self._rd_start_edit, accent=True)
            edit_btn.pack(side="right")
            if not d['file_path']:
                edit_btn.configure(state="disabled")
            if d['has_backup']:
                self._rd_button(bar, t('report_details.restore_original'), self._rd_restore).pack(
                    side="right", padx=(0, scaled_px(6)))
        self._rd_notice = self._rd_label(bar, '', 9, 'muted')
        self._rd_notice.pack(side="right", padx=scaled_px(10))

        head = tk.Frame(frame, bg=c['bg'])
        head.pack(fill="x", pady=(scaled_px(10), scaled_px(4)))
        self._rd_label(head, d['system'], 16, 'value', bold=True).pack(anchor="w")
        if editing:
            form = tk.Frame(head, bg=c['bg'])
            form.pack(anchor="w", pady=(scaled_px(4), 0))
            fields = [('body', t('report_details.ring'), draft['body'], 30),
                      ('ship', t('report_details.ship'), draft['ship'], 30),
                      ('duration', t('report_details.duration'), draft['duration'], 10),
                      ('limpets', t('report_details.limpets'), draft['limpets'], 6)]
            for col, (key, label, value, width) in enumerate(fields):
                self._rd_label(form, label, 9, 'muted').grid(row=0, column=col, sticky="w", padx=(0, scaled_px(12)))
                self._rd_entry(form, key, value, width).grid(row=1, column=col, sticky="w", padx=(0, scaled_px(12)))
            self._rd_label(head, t('report_details.edit_hint'), 8, 'muted').pack(anchor="w", pady=(scaled_px(4), 0))
        else:
            ring = " · ".join(p for p in (d['body'], d['ring_type']) if p)
            self._rd_label(head, ring, 11).pack(anchor="w")
            kind = ''
            if d['session_type']:
                kind = t('report_details.multi_session') if 'Multi' in d['session_type'] else t('report_details.single_session')
            meta = " · ".join(p for p in (d['date'], d['duration'], d['ship'], kind) if p)
            line = tk.Frame(head, bg=c['bg'])
            line.pack(anchor="w")
            self._rd_label(line, meta, 9, 'muted').pack(side="left")
            if d['edited']:
                self._rd_label(line, "  " + t('report_details.edited_on', date=d['edited']), 9, 'changed').pack(side="left")

        tiles = tk.Frame(frame, bg=c['bg'])
        tiles.pack(fill="x", pady=scaled_px(8))
        self._rd_tiles = {}
        tile_keys = [('tons', t('report_details.total_tons')), ('tph', t('report_details.tph')),
                     ('asteroids', t('report_details.asteroids')), ('hit_rate', t('report_details.hit_rate')),
                     ('quality', t('report_details.quality')), ('limpets', t('report_details.limpets'))]
        for col, (key, caption) in enumerate(tile_keys):
            self._rd_tiles[key] = self._rd_tile(tiles, col, caption, '—')
        self._rd_update_tiles()

        if editing:
            self._rd_page = 'overview'
        else:
            self._rd_build_actions(frame)
            from ui.segmented_selector import SegmentedSelector, view_switch_style
            page_var = tk.StringVar(value=getattr(self, '_rd_page', 'overview'))
            switch = SegmentedSelector(
                frame, [('overview', t('report_details.page_overview')),
                        ('analysis', t('report_details.page_analysis')),
                        ('asteroids', t('report_details.page_asteroids')),
                        ('media', t('report_details.page_media'))],
                page_var, bg=c['bg'], **view_switch_style(load_theme(), scaled_font, scaled_px),
                scale=scaled_px(100) / 100, gap=scaled_px(4))
            switch.pack(anchor="w", pady=(scaled_px(2), scaled_px(6)))
            page_var.trace_add('write', lambda *_a: self._rd_set_page(page_var.get()))
            self._rd_page_var = page_var
        self._rd_page_body = self._rd_scroll_area(frame)
        self._rd_fill_page()

    def _rd_tile(self, parent, col, caption, value, color='value', note=None, wrap=None):
        c = self._rd_colors()
        parent.columnconfigure(col, weight=1, uniform="rd_tiles")
        tile = tk.Frame(parent, bg=c['panel'], highlightthickness=1, highlightbackground=c['border'])
        tile.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else scaled_px(6), 0))
        self._rd_label(tile, caption, 8, 'muted', bg=c['panel']).pack(anchor="w", padx=scaled_px(10), pady=(scaled_px(6), 0))
        label = self._rd_label(tile, value, 14, color, bold=True, bg=c['panel'])
        label.pack(anchor="w", padx=scaled_px(10), pady=(0, 0 if note else scaled_px(6)))
        if note:
            self._rd_label(tile, note, 8, 'muted', bg=c['panel'], **({'wraplength': wrap, 'justify': 'left'} if wrap else {})).pack(
                anchor="w", padx=scaled_px(10), pady=(0, scaled_px(6)))
        return label

    def _rd_build_actions(self, frame):
        c = self._rd_colors()
        d = self._rd_data
        actions = tk.Frame(frame, bg=c['bg'])
        actions.pack(side="bottom", fill="x", pady=(scaled_px(10), 0))
        session = self.reports_tab_session_lookup.get(self._rd_item, {})
        card_exists = bool(session) and os.path.exists(self._get_card_path(session))
        report_id = self._rd_report_id()
        buttons = [
            (t('report_details.open_card') if card_exists else t('report_details.create_card'),
             self._on_mining_card_button),
            (t('report_details.share_discord'), self._share_selected_to_discord),
            (t('report_details.bookmark'), lambda: self._reports_bookmark_selected()),
            (t('report_details.open_file'), lambda: self._open_path(d['file_path'])),
        ]
        if self._get_report_filenames(report_id):
            buttons.append((t('report_details.open_old_detailed'), lambda: self._open_enhanced_report(report_id)))
        for col, (label, command) in enumerate(buttons):
            btn = self._rd_button(actions, label, lambda cmd=command: self._rd_run_action(cmd))
            btn.pack(side="left", padx=(0 if col == 0 else scaled_px(6), 0))
            if label == t('report_details.open_file') and not d['file_path']:
                btn.configure(state="disabled")

    def _rd_report_id(self):
        d = self._rd_data
        return f"{d['date']}_{d['system']}_{d['body']}"

    def _rd_scroll_area(self, frame):
        c = self._rd_colors()
        outer = tk.Frame(frame, bg=c['bg'])
        outer.pack(fill="both", expand=True)
        canvas = tk.Canvas(outer, bg=c['bg'], highlightthickness=0, bd=0)
        vsb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        # Same gap before the scrollbar as the left margin (tab padding 8 + frame padx 8)
        canvas.pack(side="left", fill="both", expand=True, padx=(0, 16))
        inner = tk.Frame(canvas, bg=c['bg'])
        window = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window, width=e.width))
        self._rd_canvas = canvas
        return inner

    def _rd_on_wheel(self, event):
        # The comment box and tables with their own scrollbar scroll themselves while they still can,
        # otherwise the page scrolls
        widget = event.widget
        if isinstance(widget, tk.Text) or (isinstance(widget, ttk.Treeview) and str(widget.cget('yscrollcommand'))):
            try:
                first, last = (float(v) for v in widget.yview())
            except (tk.TclError, ValueError):
                first, last = 0.0, 1.0
            if (event.delta > 0 and first > 0) or (event.delta < 0 and last < 1):
                return None
        canvas = getattr(self, '_rd_canvas', None)
        if canvas is not None and canvas.winfo_exists():
            first, last = canvas.yview()
            if first > 0 or last < 1:
                # Touchpads and smooth wheels send steps smaller than 120, so keep the remainder
                self._rd_wheel_remainder = getattr(self, '_rd_wheel_remainder', 0.0) - event.delta / 120
                steps = int(self._rd_wheel_remainder)
                if steps:
                    self._rd_wheel_remainder -= steps
                    canvas.yview_scroll(steps, "units")
        return "break"

    def _rd_set_page(self, page):
        if page == getattr(self, '_rd_page', None):
            return
        self._rd_page = page
        self._rd_fill_page()

    def _rd_fill_page(self):
        body = self._rd_page_body
        for child in body.winfo_children():
            child.destroy()
        editing = getattr(self, '_rd_editing', False)
        page = getattr(self, '_rd_page', 'overview')
        if page == 'analysis' and not editing:
            self._rd_build_analysis(body)
        elif page == 'asteroids' and not editing:
            self._rd_build_asteroids(body)
        elif page == 'media' and not editing:
            self._rd_build_media(body)
        else:
            self._rd_build_overview(body, editing)
        canvas = self._rd_canvas
        canvas.yview_moveto(0)
        bind_mousewheel_recursive(canvas, self._rd_on_wheel)

    def _rd_section_title(self, parent, text):
        self._rd_label(parent, text, 10, 'fg', bold=True).pack(anchor="w", pady=(scaled_px(8), scaled_px(2)))

    def _rd_build_overview(self, body, editing):
        c = self._rd_colors()
        d = self._rd_data
        draft = self._rd_draft if editing else None
        self._rd_label(body, t('report_details.minerals'), 10, 'fg', bold=True).pack(anchor="w", pady=(0, scaled_px(2)))
        self._rd_build_minerals(body, editing)

        self._rd_label(body, t('report_details.materials_notes'), 10, 'fg', bold=True).pack(
            anchor="w", pady=(scaled_px(18), scaled_px(4)))
        bottom = tk.Frame(body, bg=c['bg'])
        bottom.pack(fill="x", padx=(0, self._rd_table_vsb.winfo_reqwidth()))
        bottom.columnconfigure(1, weight=1)

        def panel(column, title, padx=0):
            box = tk.Frame(bottom, bg=c['panel'], highlightthickness=1, highlightbackground=c['border'])
            box.grid(row=0, column=column, sticky="nsew", padx=padx)
            self._rd_label(box, title, 10, 'fg', bold=True, bg=c['panel']).pack(
                anchor="w", padx=scaled_px(10), pady=(scaled_px(6), scaled_px(2)))
            return box

        if d['eng']:
            self._rd_build_engineering(panel(0, t('report_details.engineering'), (0, scaled_px(6))))
        box = panel(1 if d['eng'] else 0, t('report_details.comment'))
        if not d['eng']:
            box.grid_configure(columnspan=2)
        if not editing:
            button = self._rd_button(
                box, t('report_details.edit_comment') if d['comment'].strip() else t('report_details.add_comment'),
                self._rd_edit_comment)
            button.place(relx=1.0, x=-scaled_px(8), y=scaled_px(6), anchor="ne")
            if not d['file_path']:
                button.configure(state="disabled")
        text = tk.Text(box, width=20, height=4, wrap="word", bg=c['panel'], fg=c['fg'], insertbackground=c['fg'],
                       relief="flat", bd=0, highlightthickness=1 if editing else 0,
                       highlightbackground=c['border'], highlightcolor=c['changed'], font=scaled_font(9))
        text.pack(fill="both", expand=True, padx=scaled_px(10), pady=(0, scaled_px(8)))
        text.insert("1.0", draft['comment'] if editing else d['comment'])
        if editing:
            def on_comment(_e=None):
                if text.edit_modified():
                    text.edit_modified(False)
                    self._rd_draft['comment'] = text.get("1.0", "end-1c")
                    self._rd_mark(text, 'comment', self._rd_draft['comment'])
            text.bind('<<Modified>>', on_comment)
            text.bind('<Escape>', lambda e: (self._rd_escape(), 'break')[1])
            self._rd_mark(text, 'comment', draft['comment'])
        else:
            if not d['comment'].strip():
                text.configure(fg=c['muted'])
                text.insert("1.0", t('report_details.no_comment'))
            text.configure(state="disabled")

    def _rd_edit_comment(self):
        item = self._rd_item
        self._rd_run_action(lambda: self._edit_comment(self.reports_tree_tab, item))

    def _rd_build_engineering(self, box):
        """One material per row (name, grade, count); a long list wraps into up to three columns."""
        c = self._rd_colors()
        grades = getattr(getattr(self.main_app, 'cargo_monitor', None), 'MATERIAL_GRADES', {}) if self.main_app else {}
        items = sorted(self._rd_data['eng'].items(), key=lambda kv: (grades.get(kv[0], 0), kv[0]))
        columns = min(3, -(-len(items) // 6))
        rows = -(-len(items) // columns)
        grid = tk.Frame(box, bg=c['panel'])
        grid.pack(anchor="nw", padx=scaled_px(10), pady=(0, scaled_px(8)))
        for i, (name, qty) in enumerate(items):
            col, row = (i // rows) * 3, i % rows
            grade = f"G{grades[name]}" if grades.get(name) else ''
            self._rd_label(grid, name, 9, bg=c['panel']).grid(
                row=row, column=col, sticky="w", padx=(scaled_px(24) if col else 0, scaled_px(12)))
            self._rd_label(grid, grade, 9, 'muted', bg=c['panel']).grid(
                row=row, column=col + 1, sticky="w", padx=(0, scaled_px(12)))
            self._rd_label(grid, str(qty), 9, bg=c['panel']).grid(row=row, column=col + 2, sticky="e")

    # ---- analysis page

    def _rd_analysis(self):
        d = self._rd_data
        minerals, seconds = d['minerals'], d['seconds']
        total, tph, _rates = report_figures(minerals, seconds)
        hit_rate = d['hit_rate'] if d['hit_rate'] not in ('', '—') else None
        asteroids = d['asteroids'] if str(d['asteroids']).isdigit() else None
        base_hits = ra.total_hits(d['total_hits'], hit_rate, asteroids, d['perf'])
        entries = ra.material_tons_per_asteroid(minerals, d['perf'], base_hits, hit_rate, asteroids)
        hits = ra.total_hits(d['total_hits'], hit_rate, asteroids, d['perf'], entries)
        tpa = ra.tons_per_asteroid(total, hits, asteroids, entries)
        try:
            rows = read_csv_rows(self._get_csv_path())[1]
        except (OSError, csv.Error):
            rows = []
        row = next((r for r in rows if r.get('timestamp_utc') == d['timestamp_raw']), {})
        try:
            average_yield = float(row.get('total_average_yield') or 0)
        except ValueError:
            average_yield = 0.0
        from config import load_mineral_prices, load_mineral_prices_scope
        prices = ra.effective_prices(load_mineral_prices(), load_mineral_prices_scope())
        ships = getattr(self, '_reports_ship_by_ts', {}) or {}
        ship = ships.get(d['timestamp_raw']) or re.sub(r'\s*\([A-Z0-9-]+\)\s*', ' ', d['ship'] or '').strip()
        metrics = [ra.row_metrics(r, prices, ship if r.get('timestamp_utc') == d['timestamp_raw']
                                  else ships.get(r.get('timestamp_utc'), '')) for r in rows]
        current = next((m for m in metrics if m['timestamp'] == d['timestamp_raw']), None)
        if current is not None:
            hits, tpa = current['hits'], current['tpa']
        history = ra.comparable_tph(metrics, ra.main_mineral(minerals), ship, exclude=d['timestamp_raw'])
        return {
            'total': total, 'tph': tph, 'hits': hits, 'tpa': tpa, 'entries': entries,
            'hit_rate': float(str(hit_rate).replace('%', '')) if hit_rate and re.match(r'^[\d.]+%?$', str(hit_rate).strip()) else None,
            'performance': ra.session_performance(tph, minerals, seconds, ship, d['core_asteroids'], history),
            'ring': ra.ring_quality(tpa, hit_rate, minerals, ship, d['core_asteroids']),
            'efficiency': ra.prospector_efficiency(asteroids, d['limpets']),
            'average_yield': average_yield,
            'value': ra.value_per_hour(minerals, seconds, prices),
            'comparison': ra.session_comparison(d['timestamp_raw'], metrics),
            'ranks': {key: ra.session_ranks(metrics, key).get(d['timestamp_raw']) for key in ra.RANK_METRICS},
            'short': bool(seconds) and seconds < ra.MIN_RANK_SECONDS,
            'has_prices': bool(prices),
        }

    def _rd_open_prices(self):
        timestamp = self._rd_data['timestamp_raw']

        def saved():
            # The Rank column and this page both use the prices
            self._refresh_reports_tab()
            item = next((iid for iid, s in self.reports_tab_session_lookup.items()
                         if s.get('timestamp_raw') == timestamp), None)
            if not item:
                self._hide_report_details()
                return
            self._rd_item = item
            self._rd_fill_page()
        self._open_mineral_prices(on_saved=saved)

    def _rd_rating_box(self, parent, col, caption, q, lines):
        """One rating panel: caption, rating word and score, then explanation lines."""
        c = self._rd_colors()
        parent.columnconfigure(col, weight=1, uniform="rd_ratings")
        box = tk.Frame(parent, bg=c['panel'], highlightthickness=1, highlightbackground=c['border'])
        box.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else scaled_px(6), 0))
        inner = tk.Frame(box, bg=c['panel'])
        inner.pack(fill="both", expand=True, padx=scaled_px(12), pady=scaled_px(10))
        self._rd_label(inner, caption, 9, 'muted', bg=c['panel']).pack(anchor="w")
        if not q:
            lines = lines or [t('report_details.rating_no_data')]
        else:
            color = {'excellent': 'success', 'good': 'info', 'fair': 'warning', 'poor': 'error'}[q['rating']]
            line = tk.Frame(inner, bg=c['panel'])
            line.pack(anchor="w")
            self._rd_label(line, t(f"report_details.rating_{q['rating']}"), 18, color, bold=True, bg=c['panel']).pack(side="left")
            self._rd_label(line, "  " + t('report_details.rating_score', score=q['score']), 11, 'muted', bg=c['panel']).pack(side="left", anchor="s")
        for text_line in lines:
            self._rd_label(inner, text_line, 9, 'fg', bg=c['panel'], wraplength=scaled_px(380),
                           justify="left").pack(anchor="w")

    def _rd_cargo_names(self, minerals):
        """Display names of the minerals making up at least a tenth of the cargo, most first."""
        total = sum(v for v in minerals.values() if v and v > 0)
        names = sorted(((v, ra.expand_material_name(n)) for n, v in minerals.items() if v and total and v / total >= 0.1),
                       reverse=True)
        return ", ".join(self._rd_display_name(n) for _v, n in names) or t('report_details.unknown_mineral')

    def _rd_build_analysis(self, body):
        c = self._rd_colors()
        a = self._rd_analysis()
        p, q = a['performance'], a['ring']
        minerals = self._rd_data['minerals']
        num = lambda v, fmt="{:,.0f}": fmt.format(v)

        perf_lines = []
        if p:
            th = p['thresholds']
            if p['basis'] == 'history':
                perf_lines.append(t('report_details.perf_reason_history', tph=num(a['tph']), count=p['count'],
                                    mineral=self._rd_display_name(p['primary'])))
            else:
                perf_lines.append(t('report_details.perf_reason_table', tph=num(a['tph']),
                                    minerals=self._rd_cargo_names(minerals)))
            limits = t('report_details.perf_limits', excellent=num(th['excellent']), good=num(th['good']), fair=num(th['fair']))
            note = (t('report_details.rating_core') if p['core'] else
                    t('report_details.rating_type11') if p['type_11'] else '')
            perf_lines.append(limits + (f"  {note}" if note else ''))
            if p['basis'] == 'table':
                perf_lines.append(t('report_details.perf_history_pending', needed=ra.HISTORY_MIN_SESSIONS, count=p['count']))
            if p['short']:
                perf_lines.append(t('report_details.perf_short'))
        ring_lines = []
        if q:
            ring_lines.append(t('report_details.ring_reason', tpa=num(a['tpa'], "{:.1f}") if a['tpa'] else "—",
                                hit=f"{a['hit_rate']:.0f}%" if a['hit_rate'] else "—"))
            th = q['tpa_thresholds']
            ring_lines.append(t('report_details.ring_limits', excellent=num(th['excellent'], "{:.0f}"),
                                good=num(th['good'], "{:.0f}"), fair=num(th['fair'], "{:.0f}")))
            if q['core']:
                ring_lines.append(t('report_details.rating_core'))
        else:
            ring_lines.append(t('report_details.ring_no_data'))

        ratings = tk.Frame(body, bg=c['bg'])
        ratings.pack(fill="x", pady=(0, scaled_px(8)))
        self._rd_rating_box(ratings, 0, t('report_details.session_performance'), p, perf_lines)
        self._rd_rating_box(ratings, 1, t('report_details.ring_rating'), q, ring_lines)

        cards = tk.Frame(body, bg=c['bg'])
        cards.pack(fill="x", pady=(0, scaled_px(4)))
        mined = [n for n, v in sorted(minerals.items(), key=lambda kv: -(kv[1] or 0)) if v and v > 0]
        values = [(t('report_details.minerals_mined'), str(len(mined)) if mined else "—",
                   ", ".join(self._rd_display_name(ra.expand_material_name(n)) for n in mined) or None),
                  (t('report_details.tons_per_asteroid'), f"{a['tpa']:.1f}" if a['tpa'] else "—", None),
                  (t('report_details.total_hits'), str(a['hits']) if a['hits'] else "—", None),
                  (t('report_details.prospector_efficiency'), f"{a['efficiency']:.0f}%" if a['efficiency'] else "—", None)]
        if a['average_yield']:
            values.append((t('report_details.total_average_yield'), f"{a['average_yield']:.1f}%", None))
        value = (t('report_details.est_value_millions', value=f"{a['value'] / 1e6:,.1f}") if a['value'] and a['value'] >= 1e6
                 else f"{a['value']:,.0f} cr" if a['value'] else "—")
        values.append((t('report_details.est_value'), value,
                       None if a['value'] else t('report_details.est_value_missing' if a['has_prices']
                                                 else 'report_details.est_value_no_prices')))
        for col, (caption, value, note) in enumerate(values):
            # A long list of mineral names must wrap, not widen every tile in the row
            self._rd_tile(cards, col, caption, value, note=note, wrap=scaled_px(160) if col == 0 else None)
        prices_row = tk.Frame(body, bg=c['bg'])
        prices_row.pack(fill="x", pady=(scaled_px(2), 0))
        prices_btn = self._rd_button(prices_row, t('reports.mineral_prices'), self._rd_open_prices)
        prices_btn.pack(side="right")
        self.ToolTip(prices_btn, t('reports.tooltip_mineral_prices'))

        if a['entries']:
            self._rd_section_title(body, t('report_details.tpa_by_mineral'))
            rows = []
            for e in a['entries']:
                # No recorded hits for this mineral, so there is no per-asteroid figure either
                known = not e['hits_estimated']
                rows.append((self._rd_display_name(e['display_name']), f"{e['tons']:.1f}",
                             str(e['hits']) if known else "—",
                             f"{e['tpa']:.2f}" if known and e['tpa'] else "—"))
            self._rd_table(body, [('mineral', t('report_details.col_mineral'), 190),
                                  ('tons', t('report_details.col_tons'), 90),
                                  ('hits', t('report_details.col_hits'), 90),
                                  ('tpa', t('report_details.col_tpa'), 90)], rows)

        dist = self._rd_data.get('yield_dist')
        found = self._rd_data.get('mineral_dist')
        names = selected_minerals(minerals, self._rd_data['perf'])
        # Reports from before these sections existed get them from the asteroid log
        log_dist, log_found = (rock_distributions(self._rd_data.get('rocks'), {n.lower() for n in names})
                               if not (dist and dist['total']) or not found else (None, None))
        dist_from_log = not (dist and dist['total']) and bool(log_dist)
        if dist_from_log:
            dist = log_dist
        found_from_log = not found and bool(log_found)
        if found_from_log:
            found = log_found
        if dist and dist['total']:
            self._rd_section_title(body, t('report_details.yield_distribution'))
            if dist_from_log:
                self._rd_label(body, t('report_details.from_log_selected', minerals=", ".join(
                    self._rd_display_name(n) for n in names) or "—"), 9, 'muted').pack(anchor="w")
            if dist['median'] is not None and dist['best'] is not None:
                self._rd_label(body, t('graphs.distribution_summary', median=f"{dist['median']:.1f}",
                                       best=f"{dist['best']:.1f}", count=dist['total']), 9, 'muted').pack(
                    anchor="w", pady=(0, scaled_px(4)))
            rows = [(t(f'graphs.yield_bucket_{key}'), str(dist['counts'][key]),
                     f"{dist['counts'][key] * 100 / dist['total']:.0f}%")
                    for key in YIELD_BUCKETS if key != 'core' or dist['counts']['core']]
            tree = self._rd_table(body, [('bucket', t('report_details.col_combined_yield'), 190),
                                         ('asteroids', t('report_details.col_asteroids'), 90),
                                         ('share', t('report_details.col_share'), 90)], rows)
            tips = {'bucket': 'tip_combined_yield', 'asteroids': 'tip_asteroids', 'share': 'tip_share'}
            add_header_tooltips(tree, lambda col: t(f'report_details.{tips[col]}') if col in tips else '')

        if found:
            mineral_rows, total = found
            self._rd_section_title(body, t('report_details.all_minerals_found'))
            if found_from_log:
                self._rd_label(body, t('report_details.from_log'), 9, 'muted').pack(
                    anchor="w", pady=(0, scaled_px(4)))
            stats = rock_mineral_stats(self._rd_data.get('rocks'))
            rows = []
            for name, row in mineral_rows.items():
                stat = stats.get(name.lower(), {})
                avg, best = stat.get('avg'), stat.get('best')
                rows.append((self._rd_display_name(name),
                             t('report_details.found_in_value', found=row['found'], total=total),
                             f"{avg:.1f}%" if avg is not None else "—", f"{best:.1f}%" if best is not None else "—",
                             *(str(row[key]) for key in MINERAL_BUCKETS)))
            # Every mineral gets a row; this table has no scrollbar and a capped height would hide some
            self._rd_table(body, [('mineral', t('report_details.col_mineral'), 190),
                                  ('found', t('report_details.col_found_in'), 90),
                                  ('avg', t('report_details.col_avg'), 90),
                                  ('best', t('report_details.col_best'), 80),
                                  *((key, t(f'graphs.yield_bucket_{key}'), 80) for key in MINERAL_BUCKETS)],
                           rows, height=len(rows))

        cmp_ = a['comparison']
        if cmp_:
            self._rd_section_title(body, t('report_details.comparison'))
            row = tk.Frame(body, bg=c['bg'])
            row.pack(fill="x", pady=(0, scaled_px(6)))
            vs = cmp_['vs_average']
            self._rd_tile(row, 0, t('report_details.vs_average_tons', avg=f"{cmp_['average_tons']:,.0f}"),
                          f"{vs:+.0f}%" if vs is not None else "—",
                          'success' if vs is not None and vs >= 0 else 'error')
            best = cmp_['of_best_tph']
            self._rd_tile(row, 1, t('report_details.of_best_tph', best=f"{cmp_['best_tph']:,.0f}"),
                          f"{best:.0f}%" if best is not None else "—")

            self._rd_section_title(body, t('report_details.ranks'))
            ranks_row = tk.Frame(body, bg=c['bg'])
            ranks_row.pack(fill="x")
            primary = a['performance']['primary'] if a['performance'] else None
            mineral = self._rd_display_name(primary) if primary else t('report_details.unknown_mineral')
            for col, key in enumerate(ra.RANK_METRICS):
                caption = t(f'report_details.rank_by_{key}')
                # Which sessions it is ranked against goes on the small line, keeping the caption short
                scope = mineral if key in ra.PER_MINERAL_METRICS else t('report_details.rank_scope_all')
                rank = a['ranks'].get(key)
                if rank:
                    place, count = rank
                    note = (f"{scope} · " + t('report_details.rank_top', pct=max(1, -(-place * 100 // count)))
                            if count >= ra.HISTORY_MIN_SESSIONS else scope)
                    self._rd_tile(ranks_row, col, caption, t('report_details.rank_value', rank=place, count=count), note=note)
                else:
                    note = (t('report_details.rank_short') if a['short'] else
                            t('report_details.est_value_no_prices') if key == 'value' and not a['has_prices'] else scope)
                    self._rd_tile(ranks_row, col, caption, "—", note=note)

    def _rd_table(self, body, columns, rows, height=None, columns_key=None, row_tags=None):
        """Read-only striped table; columns are (id, heading, width) and never shrink below their heading.
        With columns_key the player can hide and reorder columns (Columns button) and widths are saved."""
        ids = tuple(col for col, _label, _width in columns)
        holder = tk.Frame(body, bg=self._rd_colors()['bg'])
        tree = StripedTreeview(holder, columns=ids + ("_spacer",), show="headings",
                               height=height or max(len(rows), 1), selectmode="none", style="ReportsTab.Treeview")
        heading_font = tkfont.Font(font=scaled_font(9, "bold"))
        for col, label, width in columns:
            minwidth = heading_font.measure(label) + scaled_px(24)
            tree.heading(col, text=label, anchor="w")
            tree.column(col, width=max(scaled_px(width), minwidth), minwidth=minwidth, stretch=False, anchor="w")
        tree.heading("_spacer", text="")
        tree.column("_spacer", width=scaled_px(20), minwidth=scaled_px(20), stretch=True)
        tree.tag_configure('muted', foreground=self._rd_colors()['muted'])
        for i, values in enumerate(rows):
            extra = tuple(row_tags[i]) if row_tags else ()
            tree.insert("", "end", values=values, tags=('evenrow' if i % 2 == 0 else 'oddrow',) + extra)
        TableSorter(tree)
        if columns_key:
            self.setup_column_visibility(tree, ids, {col: tree.column(col, "width") for col in ids}, columns_key,
                                         use_displaycolumns=True, allow_reorder=True, persist_widths=True)
        # The bar appears only when the columns are wider than the window
        hbar = ttk.Scrollbar(holder, orient="horizontal", command=tree.xview)

        def on_xscroll(first, last):
            hbar.set(first, last)
            if float(first) <= 0.0 and float(last) >= 1.0:
                hbar.pack_forget()
            elif not hbar.winfo_ismapped():
                hbar.pack(fill="x")
        tree.configure(xscrollcommand=on_xscroll)
        tree.pack(fill="x")
        holder.pack(fill="x")
        return tree

    # ---- asteroids page

    def _rd_build_asteroids(self, body):
        """Every rock prospected in the session, in the order prospected."""
        d = self._rd_data
        rocks = d.get('rocks') or []
        if not rocks:
            self._rd_label(body, t('report_details.no_asteroids'), 9, 'muted').pack(anchor="w")
            return
        names = selected_minerals(d['minerals'], d['perf'])
        selected = {n.lower() for n in names}
        flags = rock_flags(rocks)
        skipped = sum(1 for flag in flags if flag)
        counted = len(rocks) - skipped
        listed = ", ".join(self._rd_display_name(n) for n in names) or "—"
        text = t('report_details.asteroids_summary', count=counted, minerals=listed)
        if skipped:
            text += " " + (t('report_details.asteroids_skipped_one') if skipped == 1
                           else t('report_details.asteroids_skipped', count=skipped))
        self._rd_label(body, text, 9, 'muted', wraplength=scaled_px(900), justify="left").pack(anchor="w")

        stats = rock_mineral_stats(rocks)
        if stats:
            self._rd_section_title(body, t('report_details.log_minerals_found'))
            pct = lambda v: f"{v:.1f}%"
            tree = self._rd_table(body, [('mineral', t('report_details.col_mineral'), 190),
                                         ('found', t('report_details.col_found_in'), 90),
                                         ('avg', t('report_details.col_avg'), 90),
                                         ('low', t('report_details.col_lowest'), 90),
                                         ('best', t('report_details.col_best'), 80)],
                                  [(self._rd_display_name(s['name']),
                                    t('report_details.found_in_value', found=s['found'], total=counted),
                                    pct(s['avg']), pct(s['low']), pct(s['best'])) for s in stats.values()],
                                  height=len(stats))
            mineral_tips = {'found': t('report_details.tip_log_found'), 'avg': t('report_details.tip_log_avg'),
                            'low': t('report_details.tip_log_low'), 'best': t('report_details.tip_log_best')}
            add_header_tooltips(tree, lambda col: mineral_tips.get(col, ''))

        head = tk.Frame(body, bg=self._rd_colors()['bg'])
        head.pack(fill="x", pady=(scaled_px(8), scaled_px(2)))
        self._rd_label(head, t('report_details.log_asteroids'), 10, 'fg', bold=True).pack(side="left")
        self._cv_add_columns_button(head, 'report_asteroids')
        rows = []
        for rock, flag in zip(rocks, flags):
            level = rock['content'] or ''
            content = t(f'report_details.content_{level.lower()}') if level else "—"
            if rock['motherlode']:
                content = t('report_details.content_core', content=content,
                            mineral=self._rd_display_name(rock['motherlode']))
            remaining = rock['remaining']
            remaining = (t(f'report_details.rock_{flag}') if flag else
                         f"{remaining:.0f}%" if remaining is not None else "—")
            rows.append((asteroid_log.local_time(rock['timestamp']),
                         f"{rock_selected_pct(rock, selected):.1f}%", content, remaining,
                         ", ".join(f"{self._rd_display_name(n)} {p:.1f}%" for n, p in rock['minerals'] if p > 0)
                         or "—"))
        # Every rock gets a row; this table has no scrollbar and a capped height would hide some
        tree = self._rd_table(body, [('time', t('report_details.col_time'), 80),
                              ('selected', t('report_details.col_selected'), 120),
                              ('content', t('report_details.col_content'), 150),
                              ('remaining', t('report_details.col_remaining'), 90),
                              ('minerals', t('report_details.col_minerals'), 420)],
                       rows, height=len(rows), columns_key='report_asteroids',
                       row_tags=[('muted',) if flag else () for flag in flags])
        tips = {'time': t('report_details.tip_log_time'),
                'selected': t('report_details.tip_log_yield', minerals=listed),
                'content': t('report_details.tip_log_content'),
                'remaining': t('report_details.tip_log_remaining'),
                'minerals': t('report_details.tip_log_minerals')}
        add_header_tooltips(tree, lambda col: tips.get(col, ''))

    # ---- graphs and screenshots page

    def _rd_thumbnail(self, path, max_w, max_h):
        from PIL import Image, ImageTk
        try:
            key = (path, os.path.getmtime(path), max_w, max_h)
        except OSError:
            return None
        cache = self.__dict__.setdefault('_rd_thumbs', {})
        if key not in cache:
            if len(cache) > 40:
                cache.clear()
            try:
                with Image.open(path) as image:
                    image.thumbnail((max_w, max_h))
                    cache[key] = ImageTk.PhotoImage(image)
            except Exception as e:
                log.warning(f"Could not load image {path}: {e}")
                return None
        return cache[key]

    def _rd_image_card(self, parent, path, caption, max_w, max_h, remove=None):
        c = self._rd_colors()
        card = tk.Frame(parent, bg=c['panel'], highlightthickness=1, highlightbackground=c['border'])
        photo = self._rd_thumbnail(path, max_w, max_h)
        if photo is not None:
            image = tk.Label(card, image=photo, bg=c['panel'], cursor="hand2")
            image.image = photo
            image.pack(padx=scaled_px(6), pady=(scaled_px(6), 0))
            image.bind("<Button-1>", lambda e: self._open_path(path))
        foot = tk.Frame(card, bg=c['panel'])
        foot.pack(fill="x", padx=scaled_px(6), pady=scaled_px(4))
        self._rd_label(foot, caption, 8, 'muted', bg=c['panel'], wraplength=max_w - scaled_px(60)).pack(side="left")
        if remove:
            self._rd_button(foot, t('report_details.remove'), remove).pack(side="right")
        return card

    def _rd_build_media(self, body):
        c = self._rd_colors()
        d = self._rd_data
        self._rd_label(body, t('report_details.graphs'), 10, 'fg', bold=True).pack(anchor="w", pady=(0, scaled_px(2)))
        graphs = {}
        try:
            prefix = _graph_prefix(file_stamp_of(d['timestamp_raw']), d['system'], d['body'])
            graphs = ra.find_session_graphs(os.path.join(self.reports_dir, "Graphs"), prefix)
        except Exception as e:
            log.warning(f"Could not look up session graphs: {e}")
        if graphs:
            row = tk.Frame(body, bg=c['bg'])
            row.pack(anchor="w")
            shown = [(key, caption) for key, caption in (('timeline', t('report_details.graph_timeline')),
                                                         ('comparison', t('report_details.graph_comparison')),
                                                         ('distribution', t('report_details.graph_distribution')))
                     if key in graphs]
            for i, (key, caption) in enumerate(shown):
                self._rd_image_card(row, graphs[key], caption, scaled_px(420), scaled_px(260)).grid(
                    row=i // 2, column=i % 2, sticky="nw", padx=(0, scaled_px(8)), pady=(0, scaled_px(8)))
        else:
            self._rd_label(body, t('report_details.no_graphs'), 9, 'muted').pack(anchor="w")

        head = tk.Frame(body, bg=c['bg'])
        head.pack(fill="x", pady=(scaled_px(12), scaled_px(2)))
        self._rd_label(head, t('report_details.screenshots'), 10, 'fg', bold=True).pack(side="left")
        self._rd_button(head, t('report_details.add_screenshots'), self._rd_add_screenshots).pack(
            side="left", padx=(scaled_px(10), 0))
        shots = [p for p in self._get_report_screenshots(self._rd_report_id()) if os.path.exists(p)]
        if not shots:
            self._rd_label(body, t('report_details.no_screenshots'), 9, 'muted').pack(anchor="w")
            return
        grid = tk.Frame(body, bg=c['bg'])
        grid.pack(anchor="w")
        for i, path in enumerate(shots):
            self._rd_image_card(grid, path, os.path.basename(path), scaled_px(260), scaled_px(160),
                                remove=lambda p=path: self._rd_remove_screenshot(p)).grid(
                row=i // 3, column=i % 3, sticky="nw", padx=(0, scaled_px(8)), pady=(0, scaled_px(8)))

    def _rd_add_screenshots(self):
        if self._add_screenshots_to_report_internal(self.winfo_toplevel(), self._rd_report_id()):
            self._rd_fill_page()

    def _rd_remove_screenshot(self, path):
        from ui.dialogs import centered_yesno_dialog
        if not centered_yesno_dialog(self.winfo_toplevel(), t('report_details.remove_screenshot_title'),
                                     t('report_details.remove_screenshot_message', name=os.path.basename(path))):
            return
        remove_report_screenshot(get_reports_dir(), self._rd_report_id(), path)
        self._rd_fill_page()

    def _rd_run_action(self, command):
        item = self._rd_item
        if item and self.reports_tree_tab.exists(item):
            self.reports_tree_tab.selection_set(item)
        command()
        frame = getattr(self, '_rd_frame', None)
        if frame is not None and frame.winfo_exists() and frame.winfo_manager() and not self._rd_editing:
            if item in self.reports_tab_session_lookup:
                self._rd_item = item
                self._rd_data = self._rd_load(self.reports_tab_session_lookup[item])
                self._rd_render()

    def _rd_rows(self, minerals):
        d = self._rd_data
        perf = {_key(n): v for n, v in d['perf'].items()}
        seconds = parse_duration(self._rd_draft['duration']) if self._rd_editing else d['seconds']
        _total, _tph, rates = report_figures(minerals, seconds or 0)
        names = sorted(minerals, key=lambda n: minerals[n], reverse=True)
        names += sorted(n for n in d['perf'] if _key(n) not in {_key(m) for m in minerals})
        rows = []
        for name in names:
            tons = minerals.get(name, 0.0)
            p = perf.get(_key(name), {})
            hits = p.get('hits')
            rows.append((name, (
                self._rd_display_name(name), f"{tons:.1f}",
                f"{rates[name]:.1f}" if name in rates and seconds else "—",
                f"{p['avg']:.1f}%" if 'avg' in p else "—", f"{p['best']:.1f}%" if 'best' in p else "—",
                str(hits) if hits is not None else "—", str(p.get('core_hits', 0)) if p else "—",
                f"{tons / hits:.2f}" if hits and tons else "—")))
        return rows

    def _rd_build_minerals(self, frame, editing):
        c = self._rd_colors()
        d = self._rd_data
        minerals = self._rd_draft['minerals'] if editing else d['minerals']
        rows = self._rd_rows(minerals)
        box = tk.Frame(frame, bg=c['bg'])
        box.pack(fill="x")
        box.columnconfigure(0, weight=1)
        tree = StripedTreeview(box, columns=_COLUMNS + ("_spacer",), show="headings",
                               height=min(max(len(rows), 3), 10), selectmode="browse", style="ReportsTab.Treeview")
        tree.grid(row=0, column=0, sticky="ew")
        vsb = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        self._rd_table_vsb = vsb
        hsb = ttk.Scrollbar(box, orient="horizontal", command=tree.xview)
        hsb.grid(row=1, column=0, sticky="ew")
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        heading_font = tkfont.Font(font=scaled_font(9, "bold"))
        saved = load_report_details_column_widths()
        for col in _COLUMNS:
            label = t(f'report_details.col_{col}')
            minwidth = heading_font.measure(label) + scaled_px(24)
            width = max(saved.get(col) or scaled_px(_BASE_WIDTHS[col]), minwidth)
            tree.heading(col, text=label, anchor="w")
            tree.column(col, width=width, minwidth=minwidth, stretch=False, anchor="w")
        tree.heading("_spacer", text="")
        tree.column("_spacer", width=scaled_px(20), minwidth=scaled_px(20), stretch=True)
        tree.tag_configure('changed', foreground=c['changed'])
        orig = d['minerals']
        self._rd_tree_names = {}
        for i, (name, values) in enumerate(rows):
            tags = ['evenrow' if i % 2 == 0 else 'oddrow']
            if editing and abs(minerals.get(name, 0.0) - orig.get(name, 0.0)) > 1e-9:
                tags.append('changed')
            iid = tree.insert("", "end", values=values, tags=tuple(tags))
            self._rd_tree_names[iid] = name

        def save_widths(_e=None):
            try:
                save_report_details_column_widths({col: tree.column(col, "width") for col in _COLUMNS})
            except Exception as e:
                log.warning(f"Could not save report details column widths: {e}")
        tree.bind("<ButtonRelease-1>", save_widths, add='+')
        tree.bind("<Escape>", lambda e: (self._rd_escape(), 'break')[1])
        TableSorter(tree)
        self._rd_tree = tree

        if editing:
            tree.bind("<Double-1>", self._rd_edit_tons)
            tree.bind("<Return>", self._rd_edit_tons)
            tools = tk.Frame(frame, bg=c['bg'])
            tools.pack(fill="x", pady=(scaled_px(12), scaled_px(10)))
            present = {_key(n) for n, q in minerals.items() if q > 0}
            choices = [n for n in self._mining_commodities_english if _key(n) not in present]
            self._rd_add_names = {self._rd_display_name(n): n for n in choices}
            add_var = tk.StringVar()
            combo = ttk.Combobox(tools, textvariable=add_var, values=list(self._rd_add_names),
                                 state="readonly", width=24)
            combo.pack(side="left")
            combo.bind("<<ComboboxSelected>>", lambda e: combo.selection_clear())
            self._rd_button(tools, t('report_details.add_mineral'),
                            lambda: self._rd_add_mineral(add_var.get())).pack(side="left", padx=(scaled_px(6), 0))
            self._rd_button(tools, t('report_details.remove_mineral'), self._rd_remove_mineral).pack(
                side="left", padx=(scaled_px(6), 0))

    def _rd_update_tiles(self):
        d = self._rd_data
        tiles = getattr(self, '_rd_tiles', {})
        if not tiles:
            return
        if self._rd_editing:
            minerals = self._rd_draft['minerals']
            seconds = parse_duration(self._rd_draft['duration'])
            limpets = self._rd_draft['limpets']
        else:
            minerals, seconds, limpets = d['minerals'], d['seconds'], d['limpets']
        total, tph, _rates = report_figures(minerals, seconds or 0)
        values = {
            'tons': f"{total:,.0f}" if float(total).is_integer() else f"{total:,.1f}",
            'tph': f"{tph:,.1f}" if seconds else "—",
            'asteroids': d['asteroids'] or "—",
            'hit_rate': f"{d['hit_rate']}%" if d['hit_rate'] not in ('', '—') else "—",
            'quality': d['quality'] or "—",
            'limpets': limpets or "—",
        }
        for key, label in tiles.items():
            if label.winfo_exists():
                label.configure(text=values[key])

    # ---- editing

    def _rd_start_edit(self):
        d = self._rd_data
        self._rd_draft = {'body': d['body'], 'ship': d['ship'], 'duration': d['duration'],
                          'limpets': d['limpets'], 'minerals': dict(d['minerals']), 'comment': d['comment']}
        self._rd_editing = True
        self._rd_render()

    def _rd_cancel_edit(self):
        self._rd_editing = False
        self._rd_render()
        self._rd_frame.focus_set()

    def _rd_field_changed(self, key, value, widget):
        self._rd_draft[key] = value
        self._rd_mark(widget, key, value)
        if key in ('duration', 'limpets'):
            self._rd_update_tiles()
        if key == 'duration' and getattr(self, '_rd_tree', None) is not None and self._rd_tree.winfo_exists():
            # Match by mineral: the rows may be sorted differently from the cargo order
            by_name = dict(self._rd_rows(self._rd_draft['minerals']))
            for iid in self._rd_tree.get_children():
                values = by_name.get(self._rd_tree_names.get(iid))
                if values is not None:
                    self._rd_tree.item(iid, values=values)

    def _rd_edit_tons(self, event=None):
        tree = self._rd_tree
        iid = tree.focus() if event is None or event.type == tk.EventType.KeyPress else tree.identify_row(event.y)
        if not iid:
            return
        bbox = tree.bbox(iid, "tons")
        if not bbox:
            return
        name = self._rd_tree_names[iid]
        c = self._rd_colors()
        var = tk.StringVar(value=fmt_tons(self._rd_draft['minerals'].get(name, 0.0)))
        entry = tk.Entry(tree, textvariable=var, bg=c['panel'], fg=c['changed'], insertbackground=c['fg'],
                         relief="flat", highlightthickness=1, highlightbackground=c['changed'], font=scaled_font(9))
        entry.place(x=bbox[0], y=bbox[1], width=bbox[2], height=bbox[3])
        entry.focus_set()
        entry.icursor("end")
        done = []

        def commit(e=None):
            if done:
                return
            try:
                value = float(var.get().replace(',', '.'))
                if value < 0:
                    raise ValueError
            except ValueError:
                self._rd_show_notice(t('report_details.invalid_tons'), 'error')
                if e is not None and e.type == tk.EventType.FocusOut:
                    cancel()
                else:
                    entry.focus_set()
                return
            done.append(True)
            entry.destroy()
            self._rd_draft['minerals'][name] = value
            self._rd_render()

        def cancel(_e=None):
            done.append(True)
            entry.destroy()
            return 'break'
        entry.bind("<Return>", commit)
        entry.bind("<KP_Enter>", commit)
        entry.bind("<FocusOut>", commit)
        entry.bind("<Escape>", cancel)

    def _rd_add_mineral(self, display):
        name = self._rd_add_names.get(display)
        if not name:
            return
        self._rd_draft['minerals'].setdefault(name, 0.0)
        self._rd_render()
        for iid, mineral in self._rd_tree_names.items():
            if mineral == name:
                self._rd_tree.selection_set(iid)
                self._rd_tree.focus(iid)
                self._rd_tree.after(50, self._rd_edit_tons)

    def _rd_remove_mineral(self):
        selected = self._rd_tree.selection()
        if not selected:
            self._rd_show_notice(t('report_details.select_mineral'), 'error')
            return
        name = self._rd_tree_names.get(selected[0])
        self._rd_draft['minerals'].pop(name, None)
        self._rd_render()

    def _rd_changes(self):
        d, draft = self._rd_data, getattr(self, '_rd_draft', None)
        if not draft:
            return {}
        changes = {}
        if draft['body'].strip() != d['body']:
            changes['body'] = draft['body'].strip()
        if draft['ship'].strip() != d['ship']:
            changes['ship'] = draft['ship'].strip()
        if draft['duration'].strip() != d['duration']:
            changes['duration'] = draft['duration'].strip()
        minerals = {n: q for n, q in draft['minerals'].items() if q > 0}
        if minerals != {n: q for n, q in d['minerals'].items() if q > 0}:
            changes['minerals'] = minerals
        if draft['limpets'].strip() != d['limpets']:
            changes['prospectors'] = draft['limpets'].strip()
        if draft['comment'].strip() != d['comment'].strip():
            changes['comment'] = draft['comment']
        return changes

    def _rd_validate(self, changes):
        if 'body' in changes and not changes['body']:
            return t('report_details.invalid_ring')
        if 'duration' in changes:
            seconds = parse_duration(changes['duration'])
            if seconds is None:
                return t('report_details.invalid_duration')
            changes['duration'] = format_duration(seconds)
        if 'prospectors' in changes:
            if not changes['prospectors'].isdigit():
                return t('report_details.invalid_limpets')
            changes['prospectors'] = int(changes['prospectors'])
        return None

    def _rd_show_notice(self, msg, kind='success'):
        label = getattr(self, '_rd_notice', None)
        if label is None or not label.winfo_exists():
            return
        color = self._rd_colors()['error' if kind == 'error' else 'success']
        show = getattr(self.main_app, '_show_notice', None) if self.main_app else None
        if show:
            show(label, msg, fg=color)
        else:
            label.configure(text=msg, fg=color)

    def _rd_save(self):
        changes = self._rd_changes()
        if not changes:
            self._rd_cancel_edit()
            return
        error = self._rd_validate(changes)
        if error:
            self._rd_show_notice(error, 'error')
            return
        d = self._rd_data
        stale = self._rd_has_linked_outputs()
        minerals = changes.get('minerals', {n: q for n, q in d['minerals'].items() if q > 0})
        seconds = parse_duration(changes.get('duration', d['duration'])) or 0
        try:
            save_report_corrections(self.reports_dir, self._get_csv_path(), d['file_path'], d['timestamp_raw'],
                                    changes, minerals, seconds, d['pcts'], d['sep'])
        except Exception as e:
            log.error(f"Saving report corrections failed: {e}")
            self._rd_show_notice(t('report_details.save_failed'), 'error')
            return
        if 'body' in changes:
            try:
                carry_linked_files(self.reports_dir, file_stamp_of(d['timestamp_raw']), d['system'], d['date'],
                                   d['timestamp_raw'], d['body'], changes['body'])
            except Exception as e:
                log.warning(f"Keeping linked files after a ring rename failed: {e}")
            self._rd_relink_rocks(d, changes['body'], changes.get('duration', d['duration']))
        self._rd_editing = False
        self._rd_after_change(d, t('report_details.saved'), stale)

    def _rd_relink_rocks(self, old, new_body, elapsed):
        """The Prospector Log follows the corrected ring; reload it once the worker is done."""
        system, key = old['system'], old['timestamp_raw']
        if asteroid_log.short_ring(old['body'], system).casefold() == asteroid_log.short_ring(new_body, system).casefold():
            return

        def reload():
            d = getattr(self, '_rd_data', None)
            if not d or d.get('timestamp_raw') != key or getattr(self, '_rd_editing', False):
                return
            d['rocks'] = asteroid_log.session_asteroids(key)
            self._rd_render()

        def done(_count):
            try:
                self.after(0, reload)
            except RuntimeError:
                pass

        asteroid_log.queue_relink_session(key, system, new_body, elapsed, on_done=done)

    def _rd_restore(self):
        from ui.dialogs import centered_yesno_dialog
        if not centered_yesno_dialog(self.winfo_toplevel(), t('report_details.restore_title'),
                                     t('report_details.restore_message')):
            return
        d = self._rd_data
        stale = self._rd_has_linked_outputs()
        try:
            row = restore_report_original(self.reports_dir, self._get_csv_path(), d['file_path'], d['timestamp_raw'])
        except Exception as e:
            log.error(f"Restoring the original report failed: {e}")
            self._rd_show_notice(t('report_details.restore_failed'), 'error')
            return
        original_body = row.get('body', '')
        if original_body and original_body != d['body']:
            try:
                carry_linked_files(self.reports_dir, file_stamp_of(d['timestamp_raw']), d['system'], d['date'],
                                   d['timestamp_raw'], d['body'], original_body)
            except Exception as e:
                log.warning(f"Keeping linked files after restoring a report failed: {e}")
            self._rd_relink_rocks(d, original_body, row.get('elapsed') or d['duration'])
        self._rd_after_change(d, t('report_details.restored'), stale)

    def _rd_has_linked_outputs(self):
        """A Mining Card exists, so it will show the numbers from before the change."""
        session = self.reports_tab_session_lookup.get(self._rd_item, {})
        return bool(session) and os.path.exists(self._get_card_path(session))

    def _rd_after_change(self, old, message, stale):
        self._refresh_reports_tab()
        item = next((iid for iid, s in self.reports_tab_session_lookup.items()
                     if s.get('timestamp_raw') == old['timestamp_raw']), None)
        try:
            self._refresh_session_statistics()
            self._sync_bookmark_last_mined()
        except Exception as e:
            log.warning(f"Refreshing after a report change failed: {e}")
        if not item:
            self._hide_report_details()
            return
        self._rd_item = item
        self.reports_tree_tab.selection_set(item)
        self.reports_tree_tab.see(item)
        self._rd_data = self._rd_load(self.reports_tab_session_lookup[item])
        self._rd_render()
        self._rd_frame.focus_set()
        self._rd_show_notice(message + ("  " + t('report_details.stale_files') if stale else ''))
