"""Build a fresh galaxy_systems.db from EDSM's populated systems dump.

Developer tool, run by hand. It writes to a work folder only and never replaces
app/data/galaxy_systems.db; copy the result over after reading the report.

    app\\.venv\\Scripts\\python.exe scripts\\build_galaxy_db.py [--work FOLDER] [--dump FILE]
"""
import argparse
import gzip
import json
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

import requests

DUMP_URL = 'https://www.edsm.net/dump/systemsPopulated.json.gz'
CURRENT_DB = Path(__file__).resolve().parent.parent / 'app' / 'data' / 'galaxy_systems.db'
COLUMNS = 'name, x, y, z, population, allegiance, government, economy, security'


def download(target: Path):
    partial = target.with_name(target.name + '.part')
    with requests.get(DUMP_URL, stream=True, timeout=60, headers={'User-Agent': 'galaxy-db-builder'}) as response:
        response.raise_for_status()
        total = int(response.headers.get('content-length', 0))
        done = shown = 0
        with open(partial, 'wb') as handle:
            for chunk in response.iter_content(chunk_size=1 << 20):
                handle.write(chunk)
                done += len(chunk)
                if done - shown >= 50 << 20:
                    shown = done
                    print(f'  {done >> 20} of {total >> 20} MB', flush=True)
    if total and done != total:
        raise RuntimeError(f'Download incomplete: {done} of {total} bytes')
    partial.replace(target)


def read_systems(path: Path):
    """Yield one system at a time; the whole dump does not fit comfortably in memory."""
    decoder = json.JSONDecoder()
    buffer = ''
    with gzip.open(path, 'rt', encoding='utf-8') as handle:
        while True:
            chunk = handle.read(1 << 20)
            buffer += chunk
            position = 0
            while True:
                while position < len(buffer) and buffer[position] in '[, \t\r\n':
                    position += 1
                if position >= len(buffer):
                    break
                if buffer[position] == ']':
                    return
                try:
                    system, position = decoder.raw_decode(buffer, position)
                except json.JSONDecodeError:
                    break
                yield system
            buffer = buffer[position:]
            if not chunk:
                raise RuntimeError('The dump ended before its closing bracket')


def system_row(system: dict):
    coords = system.get('coords') or {}
    if not system.get('name') or any(coords.get(axis) is None for axis in ('x', 'y', 'z')):
        return None
    return (system['name'], coords['x'], coords['y'], coords['z'], system.get('population') or 0,
            system.get('allegiance') or '', system.get('government') or '',
            system.get('primaryEconomy') or system.get('economy') or '', system.get('security') or '')


def build(dump: Path, current: Path, target: Path) -> dict:
    with closing(sqlite3.connect(f'file:{current.as_posix()}?mode=ro', uri=True)) as conn:
        old_rows = conn.execute(f'SELECT {COLUMNS} FROM systems').fetchall()
    old = {}
    for row in old_rows:
        old.setdefault(row[0].casefold(), []).append(row)

    target.unlink(missing_ok=True)
    stats = dict(old=len(old_rows), from_edsm=0, skipped=0, added=0, moved=0, kept=0)
    seen = set()
    with closing(sqlite3.connect(target)) as conn:
        conn.execute('CREATE TABLE systems (id INTEGER PRIMARY KEY, name TEXT NOT NULL, '
                     'x REAL NOT NULL, y REAL NOT NULL, z REAL NOT NULL, population INTEGER, '
                     'allegiance TEXT, government TEXT, economy TEXT, security TEXT)')
        insert = f'INSERT INTO systems ({COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)'
        for system in read_systems(dump):
            row = system_row(system)
            if row is None:
                stats['skipped'] += 1
                continue
            conn.execute(insert, row)
            stats['from_edsm'] += 1
            key = row[0].casefold()
            seen.add(key)
            if key not in old:
                stats['added'] += 1
            elif all(max(abs(row[i] - before[i]) for i in (1, 2, 3)) > 0.01 for before in old[key]):
                stats['moved'] += 1
            if stats['from_edsm'] % 20000 == 0:
                print(f"  {stats['from_edsm']} systems read", flush=True)

        # Systems EDSM no longer lists keep their coordinates.
        for key, rows in old.items():
            if key not in seen:
                conn.executemany(insert, rows)
                stats['kept'] += len(rows)

        conn.execute('CREATE VIRTUAL TABLE systems_spatial USING rtree(id, x_min, x_max, y_min, y_max, z_min, z_max)')
        conn.execute('INSERT INTO systems_spatial SELECT id, x, x, y, y, z, z FROM systems')
        conn.execute('CREATE INDEX idx_systems_name_nocase ON systems(name COLLATE NOCASE)')
        conn.commit()

        stats['total'] = conn.execute('SELECT COUNT(*) FROM systems').fetchone()[0]
        stats['within_500_ly'] = conn.execute('SELECT COUNT(*) FROM systems WHERE x*x+y*y+z*z <= 250000').fetchone()[0]
        stats['duplicate_names'] = conn.execute(
            'SELECT COUNT(*) FROM (SELECT 1 FROM systems GROUP BY name COLLATE NOCASE HAVING COUNT(*) > 1)').fetchone()[0]
        stats['sol'] = conn.execute("SELECT x, y, z FROM systems WHERE name = 'Sol' COLLATE NOCASE").fetchall()
        stats['integrity'] = conn.execute('PRAGMA integrity_check').fetchone()[0]
    stats['old_mb'] = round(current.stat().st_size / 1048576, 1)
    stats['new_mb'] = round(target.stat().st_size / 1048576, 1)
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--work', type=Path, default=Path(tempfile.gettempdir()) / 'galaxy_db_build')
    parser.add_argument('--dump', type=Path, help='use an already downloaded dump')
    args = parser.parse_args()
    target = args.work / 'galaxy_systems.db'
    if target.resolve() == CURRENT_DB.resolve():
        parser.error('--work must not be the folder holding the current database')
    args.work.mkdir(parents=True, exist_ok=True)

    dump = args.dump
    if dump is None:
        dump = args.work / 'systemsPopulated.json.gz'
        print('Downloading', DUMP_URL, flush=True)
        download(dump)

    print('Building', target, flush=True)
    stats = build(dump, CURRENT_DB, target)
    for name, value in stats.items():
        print(f'{name}: {value}')

    # total includes systems kept from the old file, so it can't show that the dump was short
    ok = (stats['integrity'] == 'ok' and stats['sol'] == [(0.0, 0.0, 0.0)]
          and stats['from_edsm'] >= stats['old'] * 0.95)
    print('READY' if ok else 'NOT READY: check the numbers above', 'at', target)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
