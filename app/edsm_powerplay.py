"""EDSM's daily PowerPlay file, kept in its own database and merged in when PowerPlay
is looked up. Nothing here is ever written to the app's own PowerPlay data."""
import datetime
import gzip
import json
import logging
import os
import sqlite3
import threading
import time
from contextlib import closing

import requests

from service_status import tracked_request
from version import __version__

log = logging.getLogger(__name__)

URL = 'https://www.edsm.net/dump/powerPlay.json.gz'
HEADERS = {'User-Agent': f'EliteMining/{__version__} (+https://github.com/Viper-Dude/EliteMining)'}
START_DELAY_SECONDS = 15
CHECK_SECONDS = 3600
# The file normally holds about 95,000 entries; far fewer means a broken download
MIN_ENTRIES = 10000
_STAMP = '%Y-%m-%dT%H:%M:%SZ'


def last_tick(now=None) -> datetime.datetime:
    """The latest weekly PowerPlay update: Thursday 07:00 UTC."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    tick = now.replace(hour=7, minute=0, second=0, microsecond=0)
    tick -= datetime.timedelta(days=(now.weekday() - 3) % 7)
    return tick if tick <= now else tick - datetime.timedelta(days=7)


def _rows(records, normalize, tick):
    """One row per system from entries dated since tick. The file has one entry for each
    power present and no controlling power, so only a lone power is named."""
    if not isinstance(records, list) or len(records) < MIN_ENTRIES:
        raise ValueError('PowerPlay file is too small')
    systems = {}
    valid = 0
    for record in records:
        try:
            name, power, state = record['name'], record['power'], record['powerState']
            date = datetime.datetime.strptime(record['date'], '%Y-%m-%d %H:%M:%S')
        except (KeyError, TypeError, ValueError):
            continue
        if not (name and power and state):
            continue
        valid += 1
        date = date.replace(tzinfo=datetime.timezone.utc)
        if date >= tick:
            systems.setdefault(name.casefold(), []).append((date, name, normalize(power), state))
    if valid < len(records) * 0.9:
        raise ValueError('PowerPlay file is not in the expected format')
    rows = []
    for entries in systems.values():
        date, name, _, state = max(entries)
        powers = sorted({entry[2] for entry in entries})
        rows.append((name, powers[0] if len(powers) == 1 else '', state, json.dumps(powers),
                     date.strftime(_STAMP)))
    return rows


def import_file(db_path, payload: bytes, last_modified: str, normalize, now=None) -> int:
    """Replace the stored data with the file's. Raises, keeping the old data, if it is unusable."""
    if payload[:2] == b'\x1f\x8b':
        payload = gzip.decompress(payload)
    rows = _rows(json.loads(payload), normalize, last_tick(now))
    with closing(sqlite3.connect(db_path, timeout=10)) as conn:
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('CREATE TABLE IF NOT EXISTS powerplay (name TEXT PRIMARY KEY COLLATE NOCASE, '
                     'controlling_power TEXT, power_state TEXT, powers TEXT, updated_at TEXT)')
        conn.execute('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)')
        with conn:
            conn.execute('DELETE FROM powerplay')
            conn.executemany('INSERT OR REPLACE INTO powerplay VALUES (?, ?, ?, ?, ?)', rows)
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('last_modified', ?)", (last_modified,))
    return len(rows)


def read(db_path, system_names, now=None) -> dict:
    """Entries since the last tick for system_names, keyed by casefolded name; {} on any problem."""
    if not db_path or not os.path.exists(db_path):
        return {}
    names = [name for name in system_names if name]
    since = last_tick(now).strftime(_STAMP)
    found = {}
    try:
        with closing(sqlite3.connect(db_path, timeout=0.5)) as conn:
            for start in range(0, len(names), 900):
                chunk = names[start:start + 900]
                for name, power, state, powers, updated_at in conn.execute(
                        'SELECT name, controlling_power, power_state, powers, updated_at FROM powerplay '
                        f'WHERE name IN ({",".join("?" * len(chunk))}) AND updated_at >= ?', chunk + [since]):
                    found[name.casefold()] = {'controlling_power': power, 'power_state': state,
                                              'powers': json.loads(powers), 'updated_at': updated_at}
    except Exception as e:
        log.debug(f"[POWERPLAY] EDSM data lookup failed: {e}")
        return {}
    return found


def _stored_last_modified(db_path) -> str:
    if not os.path.exists(db_path):
        return ''
    try:
        with closing(sqlite3.connect(db_path, timeout=5)) as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = 'last_modified'").fetchone()
        return row[0] if row else ''
    except sqlite3.Error:
        return ''


def update_once(db_path, normalize) -> bool:
    """Download and import the file if EDSM has a different one. True when imported."""
    head = tracked_request('edsm', requests.head, URL, headers=HEADERS, timeout=15)
    head.raise_for_status()
    stamp = head.headers.get('Last-Modified', '')
    if stamp and stamp == _stored_last_modified(db_path):
        return False
    response = tracked_request('edsm', requests.get, URL, headers=HEADERS, timeout=60)
    response.raise_for_status()
    count = import_file(db_path, response.content, response.headers.get('Last-Modified', stamp), normalize)
    log.info(f"[POWERPLAY] EDSM data imported for {count:,} systems")
    return True


def _run(db_path, normalize):
    time.sleep(START_DELAY_SECONDS)
    while True:
        try:
            update_once(db_path, normalize)
        except Exception as e:
            log.warning(f"[POWERPLAY] EDSM download failed: {e}")
        time.sleep(CHECK_SECONDS)


def start(db_path, normalize):
    """Check for a new file shortly after startup and then hourly, in the background."""
    threading.Thread(target=_run, args=(db_path, normalize), daemon=True).start()
