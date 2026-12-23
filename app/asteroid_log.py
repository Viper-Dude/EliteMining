"""Every prospected asteroid, stored in user_data.db from the journals.

Journals are read from a per-file byte offset, oldest file first, so each line is
processed once, and games played while the app was closed are picked up on the
next start. Rows, the offset and the ring context are committed together per file.
All writes run on this module's own worker thread, so there is only ever one writer.

Tons are approximate: MiningRefined is credited to the most recently prospected rock,
so fragments still being collected from one rock after the next is prospected land
on the newer rock.

The same pass records the tonnes refined in the Rhino per planet and mineral
(surface_mined), with its own offsets so it backfills every journal once.
"""
import csv
import json
import logging
import os
import queue
import re
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from journal_parser import JournalParser
from journal_reader import read_complete_journal_lines
from user_database import UserDatabase

log = logging.getLogger('EliteMining.AsteroidLog')

EVENTS = frozenset({
    'ProspectedAsteroid', 'MiningRefined', 'AsteroidCracked', 'Location', 'SupercruiseExit',
    'SupercruiseEntry', 'FSDJump', 'CarrierJump', 'Docked'})
_LEAVE_RING = ('SupercruiseEntry', 'FSDJump', 'CarrierJump', 'Docked')
SURFACE_EVENTS = frozenset({
    'LoadGame', 'Location', 'LaunchSRV', 'DockSRV', 'SRVDestroyed', 'Shutdown', 'SupercruiseExit',
    'ApproachBody', 'LeaveBody', 'Disembark', 'Embark', 'FSDJump', 'CarrierJump', 'MiningRefined'})
# Ordinary SRVs cannot refine; only the Rhino's MiningRefined counts as surface mining
RHINO = 'mev_rhino'
_CONTENT = re.compile(r'(High|Medium|Low)', re.IGNORECASE)
_NEW_NAME = re.compile(r'Journal\.(\d{4}-\d{2}-\d{2}T\d{6})\.(\d+)\.log$', re.IGNORECASE)
_OLD_NAME = re.compile(r'Journal\.(\d{12})\.(\d+)\.log$', re.IGNORECASE)
_TIME_FMT = '%Y-%m-%dT%H:%M:%SZ'


def ensure_tables(conn):
    # Ring names live once in asteroid_rings; repeating them per rock doubled the table size.
    conn.execute('''CREATE TABLE IF NOT EXISTS asteroid_rings (
        id INTEGER PRIMARY KEY, system_name TEXT NOT NULL, body_name TEXT NOT NULL,
        UNIQUE(system_name, body_name))''')
    conn.execute('''CREATE TABLE IF NOT EXISTS prospected_asteroids (
        id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL, ring_id INTEGER NOT NULL,
        content TEXT, remaining REAL, motherlode TEXT,
        tons_refined INTEGER NOT NULL DEFAULT 0, cracked INTEGER NOT NULL DEFAULT 0,
        session_key TEXT,
        UNIQUE(ring_id, timestamp))''')
    conn.execute('''CREATE TABLE IF NOT EXISTS asteroid_minerals (
        asteroid_id INTEGER NOT NULL, mineral TEXT NOT NULL, pct REAL NOT NULL,
        PRIMARY KEY(asteroid_id, mineral)) WITHOUT ROWID''')
    conn.execute('''CREATE TABLE IF NOT EXISTS asteroid_log_offsets (
        path TEXT PRIMARY KEY, offset INTEGER NOT NULL)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS asteroid_log_state (
        id INTEGER PRIMARY KEY CHECK(id = 1), state TEXT NOT NULL)''')
    conn.execute('''CREATE INDEX IF NOT EXISTS idx_prospected_session
        ON prospected_asteroids(session_key)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS surface_mined (
        system_name TEXT NOT NULL, body_name TEXT NOT NULL, mineral TEXT NOT NULL,
        tonnes INTEGER NOT NULL DEFAULT 0, last_mined TEXT NOT NULL,
        PRIMARY KEY(system_name, body_name, mineral)) WITHOUT ROWID''')
    conn.execute('''CREATE TABLE IF NOT EXISTS surface_mined_offsets (
        path TEXT PRIMARY KEY, offset INTEGER NOT NULL)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS surface_mined_state (
        id INTEGER PRIMARY KEY CHECK(id = 1), state TEXT NOT NULL)''')


def _connect(db_path):
    return closing(sqlite3.connect(db_path, timeout=30))


def parse_content(value):
    match = _CONTENT.search(value or '')
    return match.group(1).capitalize() if match else None


def mineral_name(internal):
    return JournalParser.normalize_material_name(internal) if internal else None


def short_ring(body, system):
    return UserDatabase._normalize_body_name(body, system)


class AsteroidRecorder:
    """Applies journal events in order; state is a JSON-safe dict carried between runs."""

    def __init__(self, state=None):
        self.state = dict(state or {})
        self.inserted = 0
        self._ring_ids = {}

    def _ring_id(self, conn, system, ring):
        key = (system, ring)
        if key not in self._ring_ids:
            conn.execute('INSERT OR IGNORE INTO asteroid_rings (system_name, body_name) VALUES (?, ?)', key)
            self._ring_ids[key] = conn.execute(
                'SELECT id FROM asteroid_rings WHERE system_name = ? AND body_name = ?', key).fetchone()[0]
        return self._ring_ids[key]

    def feed(self, conn, event):
        name = event.get('event')
        state = self.state
        if name in ('Location', 'SupercruiseExit'):
            system = event.get('StarSystem') or state.get('system')
            ring = short_ring(event.get('Body'), system) if event.get('BodyType') == 'PlanetaryRing' else None
            if (system, ring) != (state.get('system'), state.get('ring')):
                state['current'] = None
            state['system'], state['ring'] = system, ring or None
        elif name in _LEAVE_RING:
            if name in ('FSDJump', 'CarrierJump') and event.get('StarSystem'):
                state['system'] = event['StarSystem']
            state['ring'] = state['current'] = None
        elif name == 'ProspectedAsteroid':
            self._prospected(conn, event)
        elif name == 'MiningRefined' and state.get('current'):
            conn.execute('UPDATE prospected_asteroids SET tons_refined = tons_refined + 1 WHERE id = ?',
                         (state['current'],))
        elif name == 'AsteroidCracked' and state.get('current'):
            conn.execute('UPDATE prospected_asteroids SET cracked = 1 WHERE id = ?', (state['current'],))

    def _prospected(self, conn, event):
        system, ring, when = self.state.get('system'), self.state.get('ring'), event.get('timestamp')
        if not (system and ring and when):
            return
        key = (self._ring_id(conn, system, ring), when)
        cursor = conn.execute('''INSERT OR IGNORE INTO prospected_asteroids
            (ring_id, timestamp, content, remaining, motherlode) VALUES (?, ?, ?, ?, ?)''',
            key + (parse_content(event.get('Content')), event.get('Remaining'),
                   mineral_name(event.get('MotherlodeMaterial'))))
        if cursor.rowcount:
            asteroid_id = cursor.lastrowid
            self.inserted += 1
            conn.executemany('INSERT OR IGNORE INTO asteroid_minerals VALUES (?, ?, ?)', [
                (asteroid_id, mineral_name(m.get('Name')), float(m.get('Proportion') or 0))
                for m in event.get('Materials') or () if m.get('Name')])
        else:
            asteroid_id = conn.execute('SELECT id FROM prospected_asteroids WHERE ring_id = ? AND timestamp = ?',
                                       key).fetchone()[0]
        self.state['current'] = asteroid_id


def short_body(body, system):
    """Body name without its system prefix, as surface_bodies stores it."""
    body, system = (body or '').strip(), (system or '').strip()
    if system and len(body) > len(system) and body.lower().startswith(system.lower()):
        return body[len(system):].strip()
    return body


def refined_mineral(internal):
    """'$lowtemperaturediamond_name;' -> 'Low Temperature Diamonds'."""
    key = (internal or '').strip().lstrip('$')
    if key.lower().endswith('_name;'):
        key = key[:-6]
    return mineral_name(key)


class SurfaceMinedRecorder:
    """Applies journal events in order: each MiningRefined made in the Rhino adds one
    tonne to the planet the player is on. State is a JSON-safe dict carried between runs."""

    def __init__(self, state=None):
        self.state = dict(state or {})
        self.inserted = 0

    def feed(self, conn, event):
        name = event.get('event')
        state = self.state
        if name == 'LoadGame':
            state['rhino'] = str(event.get('Ship') or '').lower() == RHINO
        elif name == 'LaunchSRV':
            state['rhino'] = (str(event.get('SRVType') or '').lower() == RHINO
                              and bool(event.get('PlayerControlled', True)))
        elif name in ('DockSRV', 'SRVDestroyed', 'Shutdown'):
            state['rhino'] = False
        elif name in ('FSDJump', 'CarrierJump'):
            state['system'] = event.get('StarSystem') or state.get('system')
            state['body'] = None
        elif name == 'LeaveBody':
            state['body'] = None
        elif name in ('Location', 'SupercruiseExit', 'ApproachBody', 'Disembark', 'Embark'):
            system = event.get('StarSystem') or state.get('system')
            if name in ('Location', 'SupercruiseExit'):
                on_planet = event.get('BodyType') == 'Planet'
            elif name in ('Disembark', 'Embark'):
                on_planet = bool(event.get('OnPlanet'))
            else:
                on_planet = True
            state['system'] = system
            state['body'] = short_body(event.get('Body'), system) if on_planet and event.get('Body') else None
        elif name == 'MiningRefined' and state.get('rhino') and state.get('system') and state.get('body'):
            mineral = refined_mineral(event.get('Type'))
            when = event.get('timestamp') or ''
            if mineral:
                conn.execute('''INSERT INTO surface_mined (system_name, body_name, mineral, tonnes, last_mined)
                    VALUES (?, ?, ?, 1, ?)
                    ON CONFLICT(system_name, body_name, mineral) DO UPDATE SET tonnes = tonnes + 1,
                        last_mined = MAX(last_mined, excluded.last_mined)''',
                             (state['system'], state['body'], mineral, when))
                self.inserted += 1


def surface_mined(db_path):
    """{(system lower, body lower): {'minerals': {mineral: tonnes}, 'last_mined': UTC text}}."""
    found = {}
    try:
        with _connect(db_path) as conn:
            rows = conn.execute('SELECT system_name, body_name, mineral, tonnes, last_mined FROM surface_mined')
            for system, body, mineral, tonnes, last in rows:
                entry = found.setdefault((system.lower(), body.lower()), {'minerals': {}, 'last_mined': ''})
                entry['minerals'][mineral] = tonnes
                entry['last_mined'] = max(entry['last_mined'], last or '')
    except sqlite3.Error:
        # The table appears with the first journal catch-up
        return {}
    return found


def _event_name(line):
    key = line.find('"event"')
    if key < 0:
        return None
    start = line.find('"', key + 7) + 1
    return line[start:line.find('"', start)] if start else None


def journal_files(folder):
    """Journal paths, oldest first, from either file name style; mtime when the name has no time."""
    def sort_key(path):
        match = _NEW_NAME.search(path.name)
        try:
            if match:
                return datetime.strptime(match.group(1), '%Y-%m-%dT%H%M%S').timestamp(), int(match.group(2))
            match = _OLD_NAME.search(path.name)
            if match:
                return datetime.strptime(match.group(1), '%y%m%d%H%M%S').timestamp(), int(match.group(2))
        except ValueError:
            pass
        try:
            return path.stat().st_mtime, 0
        except OSError:
            return 0.0, 0
    return sorted(Path(folder).glob('Journal.*.log'), key=sort_key)


def load_state(conn, table='asteroid_log_state'):
    row = conn.execute(f'SELECT state FROM {table} WHERE id = 1').fetchone()
    try:
        return json.loads(row[0]) if row else {}
    except ValueError:
        return {}


def _save_state(conn, state, table='asteroid_log_state'):
    conn.execute(f'INSERT OR REPLACE INTO {table} VALUES (1, ?)', (json.dumps(state),))


def _feed_new_lines(conn, files, recorder, events, offsets_table, state_table):
    """Feed one recorder every line of files past its own offsets; returns files read."""
    offsets = dict(conn.execute(f'SELECT path, offset FROM {offsets_table}'))
    read = 0
    for path in files:
        key = str(path.resolve())
        offset = offsets.get(key, 0)
        try:
            lines, end = read_complete_journal_lines(path, offset)
        except OSError:
            log.exception('Could not read %s', path.name)
            continue
        if end == offset and not lines:
            continue
        before = dict(recorder.state)
        try:
            with conn:
                for line in lines:
                    if _event_name(line) in events:
                        try:
                            event = json.loads(line)
                        except ValueError:
                            continue
                        recorder.feed(conn, event)
                conn.execute(f'INSERT OR REPLACE INTO {offsets_table} VALUES (?, ?)', (key, end))
                _save_state(conn, recorder.state, state_table)
        except sqlite3.Error:
            recorder.state = before
            getattr(recorder, '_ring_ids', {}).clear()
            log.exception('Could not store mining from %s', path.name)
            continue
        read += 1
    return read


def catch_up(db_path, folder):
    """Read every journal line not seen before; returns counts for the log."""
    started = time.perf_counter()
    stats = {'files': 0, 'asteroids': 0, 'surface_tonnes': 0, 'seconds': 0.0}
    with _connect(db_path) as conn:
        with conn:
            ensure_tables(conn)
        if not folder or not os.path.isdir(folder):
            return stats
        files = journal_files(folder)
        recorder = AsteroidRecorder(load_state(conn))
        stats['files'] = _feed_new_lines(conn, files, recorder, EVENTS,
                                         'asteroid_log_offsets', 'asteroid_log_state')
        surface = SurfaceMinedRecorder(load_state(conn, 'surface_mined_state'))
        _feed_new_lines(conn, files, surface, SURFACE_EVENTS, 'surface_mined_offsets', 'surface_mined_state')
    stats['asteroids'] = recorder.inserted
    stats['surface_tonnes'] = surface.inserted
    stats['seconds'] = time.perf_counter() - started
    return stats


def _utc_text(moment):
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime(_TIME_FMT)


def session_key(session_timestamp):
    """sessions_index.csv timestamp_utc for a report file stamp like 2026-12-08_14-30-00."""
    return datetime.strptime(session_timestamp, '%Y-%m-%d_%H-%M-%S').strftime('%Y-%m-%dT%H:%M:%S')


def link_session(db_path, key, system, body, start_utc, stop_utc, only_unlinked=False):
    """Tag the rocks prospected in this ring between start and stop (naive values are UTC)."""
    with _connect(db_path) as conn, conn:
        ensure_tables(conn)
        sql = '''UPDATE prospected_asteroids SET session_key = ?
            WHERE ring_id IN (SELECT id FROM asteroid_rings
                              WHERE system_name = ? COLLATE NOCASE AND body_name = ? COLLATE NOCASE)
            AND timestamp BETWEEN ? AND ?'''
        if only_unlinked:
            sql += ' AND session_key IS NULL'
        return conn.execute(sql, (key, system, short_ring(body, system), _utc_text(start_utc),
                                  _utc_text(stop_utc))).rowcount


def unlink_sessions(db_path, keys):
    keys = [k for k in keys if k]
    if not keys:
        return 0
    with _connect(db_path) as conn, conn:
        ensure_tables(conn)
        return conn.execute(f'''UPDATE prospected_asteroids SET session_key = NULL
            WHERE session_key IN ({",".join("?" * len(keys))})''', keys).rowcount


def session_asteroids(key, db_path=None):
    """Rocks linked to one saved session, oldest first, as dicts: timestamp (UTC text), content,
    remaining, motherlode, cracked and minerals [(name, %), highest first]. Empty when there are none."""
    db_path = db_path or _config['db_path']
    if not key or not db_path or not os.path.exists(db_path):
        return []
    try:
        with _connect(db_path) as conn:
            rows = conn.execute('''SELECT a.id, a.timestamp, a.content, a.remaining, a.motherlode, a.cracked,
                    m.mineral, m.pct
                FROM prospected_asteroids a LEFT JOIN asteroid_minerals m ON m.asteroid_id = a.id
                WHERE a.session_key = ? ORDER BY a.timestamp, a.id, m.pct DESC''', (key,)).fetchall()
    except sqlite3.Error:
        log.exception('Could not read the asteroids of session %s', key)
        return []
    rocks = {}
    for rock_id, when, content, remaining, motherlode, cracked, mineral, pct in rows:
        rock = rocks.setdefault(rock_id, {'timestamp': when, 'content': content, 'remaining': remaining,
                                          'motherlode': motherlode, 'cracked': bool(cracked), 'minerals': []})
        if mineral:
            rock['minerals'].append((mineral, pct))
    return list(rocks.values())


def session_cracked_counts(db_path=None):
    """{session key: cracked rocks} for saved sessions with at least one; empty when unreadable."""
    db_path = db_path or _config['db_path']
    if not db_path or not os.path.exists(db_path):
        return {}
    try:
        with _connect(db_path) as conn:
            return dict(conn.execute(
                'SELECT session_key, COUNT(*) FROM prospected_asteroids '
                'WHERE cracked = 1 AND session_key IS NOT NULL GROUP BY session_key'))
    except sqlite3.Error:
        log.exception('Could not read the cracked sessions')
        return {}


def cracked_session_keys(db_path=None):
    """Keys of saved sessions that have at least one cracked rock; empty when unreadable."""
    return set(session_cracked_counts(db_path))


def local_time(utc_text):
    """'HH:MM:SS' in local time for a stored journal timestamp."""
    try:
        return datetime.strptime(utc_text, _TIME_FMT).replace(tzinfo=timezone.utc).astimezone().strftime('%H:%M:%S')
    except (TypeError, ValueError, OSError):
        return utc_text or ''


def _elapsed(text):
    hours, minutes, seconds = (int(float(part)) for part in text.split(':'))
    return timedelta(hours=hours, minutes=minutes, seconds=seconds)


def _session_window(key, elapsed):
    """(start, end) in UTC for a saved session: its local stop time minus its active time."""
    end = datetime.strptime(key, '%Y-%m-%dT%H:%M:%S').astimezone(timezone.utc)
    return end - _elapsed(elapsed), end


def relink_session(db_path, key, system, body, elapsed):
    """Move a saved session's rocks to its corrected ring; pauses leave early rocks unlinked."""
    unlink_sessions(db_path, [key])
    start, end = _session_window(key, elapsed)
    return link_session(db_path, key, system, body, start, end, only_unlinked=True)


def link_past_sessions(db_path, csv_path):
    """Best effort: link saved sessions over [end - active time, end]; pauses leave early rocks unlinked."""
    linked = sessions = 0
    try:
        with open(csv_path, newline='', encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
    except OSError:
        return None
    for row in rows:
        try:
            key = row['timestamp_utc']
            start, end = _session_window(key, row['elapsed'])
        except (KeyError, ValueError, AttributeError, OSError, OverflowError):
            continue
        sessions += 1
        linked += link_session(db_path, key, row.get('system') or '', row.get('body') or '',
                               start, end, only_unlinked=True)
    return sessions, linked


def _startup(db_path, folder, csv_path):
    stats = catch_up(db_path, folder)
    log.info('[ASTEROIDS] Journal catch-up: %d files, %d new asteroids, %d Rhino tonnes in %.1f s',
             stats['files'], stats['asteroids'], stats['surface_tonnes'], stats['seconds'])
    # Wait until some journals have been read, so a wrong folder doesn't use up the one-time link.
    with _connect(db_path) as conn:
        if (not csv_path or load_state(conn).get('past_sessions_linked')
                or conn.execute('SELECT 1 FROM asteroid_log_offsets LIMIT 1').fetchone() is None):
            return
    result = link_past_sessions(db_path, csv_path)
    if result is None:
        return
    sessions, linked = result
    with _connect(db_path) as conn, conn:
        state = load_state(conn)
        state['past_sessions_linked'] = True
        _save_state(conn, state)
    log.info('[ASTEROIDS] Linked %d asteroids to %d saved sessions', linked, sessions)


# ---------- worker ----------
_config = {'db_path': None, 'folder': None, 'csv_path': None}
_jobs = queue.Queue()
_lock = threading.Lock()
_worker = None
_catch_up_pending = False


def _run_jobs():
    global _catch_up_pending
    while True:
        job = _jobs.get()
        if job is _catch_up_job:
            with _lock:
                _catch_up_pending = False
        try:
            job()
        except Exception:
            log.exception('Asteroid log job failed')


def _submit(job):
    global _worker
    with _lock:
        if _worker is None:
            _worker = threading.Thread(target=_run_jobs, name='AsteroidLog', daemon=True)
            _worker.start()
    _jobs.put(job)


def _catch_up_job():
    if _config['db_path']:
        catch_up(_config['db_path'], _config['folder'])


def start(db_path, folder, csv_path):
    _config.update(db_path=db_path, folder=folder, csv_path=csv_path)
    _submit(lambda: _startup(db_path, folder, csv_path))


def set_folder(folder):
    _config['folder'] = folder
    queue_catch_up()


def queue_catch_up():
    global _catch_up_pending
    if not _config['db_path']:
        return
    with _lock:
        if _catch_up_pending:
            return
        _catch_up_pending = True
    _submit(_catch_up_job)


def on_journal_events(events):
    if any(event.get('event') in EVENTS or event.get('event') in SURFACE_EVENTS for event in events):
        queue_catch_up()


def queue_link_session(session_timestamp, system, body, start_utc, stop_utc):
    db_path = _config['db_path']
    if not db_path:
        return
    key = session_key(session_timestamp)
    queue_catch_up()
    _submit(lambda: link_session(db_path, key, system, body, start_utc, stop_utc))


def queue_unlink_sessions(keys):
    db_path = _config['db_path']
    if db_path:
        keys = list(keys)
        _submit(lambda: unlink_sessions(db_path, keys))


def queue_relink_session(key, system, body, elapsed, on_done=None):
    """on_done(count) runs on the worker thread; it must hand any Tk work to the main thread."""
    db_path = _config['db_path']
    if not db_path:
        return

    def job():
        count = relink_session(db_path, key, system, body, elapsed)
        if on_done:
            on_done(count)
    _submit(job)
