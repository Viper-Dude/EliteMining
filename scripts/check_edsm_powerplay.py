"""Checks for EDSM PowerPlay data and the lookups it is merged into. Temporary databases only."""
import datetime
import gc
import gzip
import json
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))

import edsm_powerplay
from system_finder_api import SystemFinderAPI

UTC = datetime.timezone.utc
NOW = datetime.datetime.now(UTC)
TICK = edsm_powerplay.last_tick(NOW)


def stamp(minutes):
    """Own-data time this many minutes after the last weekly update."""
    return (TICK + datetime.timedelta(minutes=minutes)).strftime('%Y-%m-%dT%H:%M:%SZ')


def entry(name, power, state, minutes):
    return {'name': name, 'power': power, 'powerState': state,
            'date': (TICK + datetime.timedelta(minutes=minutes)).strftime('%Y-%m-%d %H:%M:%S')}


class TickTests(unittest.TestCase):
    def test_thursday_seven_utc(self):
        thursday = datetime.datetime(2026, 12, 10, 7, 0, tzinfo=UTC)
        for moment in (thursday, thursday + datetime.timedelta(days=4),
                       thursday + datetime.timedelta(days=7, seconds=-1)):
            self.assertEqual(edsm_powerplay.last_tick(moment), thursday)
        self.assertEqual(edsm_powerplay.last_tick(thursday - datetime.timedelta(seconds=1)),
                         thursday - datetime.timedelta(days=7))


class Base(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(gc.collect)  # releases connections the app leaves to Python to close
        self.folder = Path(folder.name)
        self.cache = str(self.folder / 'market.db')
        self.edsm = str(self.folder / 'edsm.db')
        with closing(sqlite3.connect(self.cache)) as conn, conn:
            conn.execute('CREATE TABLE system_powerplay (system_name TEXT PRIMARY KEY, controlling_power TEXT, '
                         'power_state TEXT, powers TEXT, updated_at TEXT)')
        for name, value in (('EDDN_CACHE_PATH', self.cache), ('EDSM_PP_PATH', self.edsm)):
            setting = patch.object(SystemFinderAPI, name, value)
            setting.start()
            self.addCleanup(setting.stop)
        minimum = patch.object(edsm_powerplay, 'MIN_ENTRIES', 1)
        minimum.start()
        self.addCleanup(minimum.stop)

    def own(self, name, power, state, updated):
        with closing(sqlite3.connect(self.cache)) as conn, conn:
            conn.execute('INSERT OR REPLACE INTO system_powerplay VALUES (?,?,?,NULL,?)',
                         (name, power, state, updated))

    def raw(self):
        with closing(sqlite3.connect(self.cache)) as conn:
            return conn.execute('SELECT system_name, controlling_power, power_state, updated_at '
                                'FROM system_powerplay ORDER BY system_name').fetchall()

    def load(self, *entries, last_modified='one'):
        payload = gzip.compress(json.dumps(list(entries)).encode())
        return edsm_powerplay.import_file(self.edsm, payload, last_modified,
                                          SystemFinderAPI._normalize_power_name)

    def get(self, name='Sys'):
        found = SystemFinderAPI._get_powerplay_from_cache(name)
        return found and (found['controlling_power'], found['power_state'])


class MergeTests(Base):
    def test_only_one_side(self):
        self.own('Own', 'A', 'Exploited', stamp(1))
        self.load(entry('File', 'B', 'Fortified', 2))
        self.assertEqual(self.get('Own'), ('A', 'Exploited'))
        self.assertEqual(self.get('File'), ('B', 'Fortified'))
        self.assertIsNone(self.get('Neither'))

    def test_newer_file_with_one_power_wins(self):
        self.own('Sys', 'A', 'Exploited', stamp(1))
        self.load(entry('Sys', 'B', 'Fortified', 5))
        self.assertEqual(self.get(), ('B', 'Fortified'))

    def test_newer_own_data_wins(self):
        self.own('Sys', 'A', 'Exploited', stamp(9))
        self.load(entry('Sys', 'B', 'Fortified', 5))
        self.assertEqual(self.get(), ('A', 'Exploited'))

    def test_several_powers(self):
        for own_power, state, expected in (('A', 'Exploited', 'A'), ('~none~', 'Exploited', '~none~'),
                                           ('C', 'Exploited', ''), ('A', 'Fortified', '')):
            with self.subTest(own_power=own_power, state=state):
                self.own('Sys', own_power, state, stamp(1))
                self.load(entry('Sys', 'A', 'Exploited', 5), entry('Sys', 'B', 'Exploited', 6))
                self.assertEqual(self.get(), (expected, 'Exploited'))

    def test_blank_name_is_filled_but_confirmed_none_is_not(self):
        self.own('Sys', '', 'Unoccupied', stamp(9))
        self.own('None', '~none~', 'Unoccupied', stamp(9))
        self.load(entry('Sys', 'B', 'Unoccupied', 5), entry('None', 'B', 'Unoccupied', 5))
        self.assertEqual(self.get(), ('B', 'Unoccupied'))
        self.assertEqual(SystemFinderAPI._get_powerplay_from_cache('Sys')['updated_at'], stamp(9))
        self.assertEqual(self.get('None'), ('~none~', 'Unoccupied'))

    def test_entries_before_the_weekly_update_are_ignored(self):
        self.load(entry('Old', 'A', 'Exploited', -1), entry('New', 'A', 'Exploited', 0))
        self.assertIsNone(self.get('Old'))
        self.assertEqual(self.get('New'), ('A', 'Exploited'))
        # Rows imported last week drop out after the next update without a new download
        later = NOW + datetime.timedelta(days=8)
        self.assertEqual(edsm_powerplay.read(self.edsm, ['New'], later), {})

    def test_power_names_time_formats_and_capitalisation(self):
        self.own('Sys', 'Old Power', 'Exploited', stamp(1).replace('T', ' ').replace('Z', '+00'))
        self.load(entry('Sys', 'A. Lavigny-Duval', 'Exploited', 5))
        result = SystemFinderAPI._batch_get_powerplay(['sys', 'SYS', 'Missing'])
        self.assertEqual(sorted(result), ['SYS', 'sys'])
        self.assertEqual(result['sys']['controlling_power'], 'Arissa Lavigny-Duval')

    def test_newest_of_two_stored_spellings_wins(self):
        self.own('Sys', 'A', 'Exploited', stamp(1))
        self.own('SYS', 'B', 'Fortified', stamp(2))
        self.assertEqual(self.get('sys'), ('B', 'Fortified'))

    def test_without_the_file_database_or_the_cache(self):
        self.own('Sys', 'A', 'Exploited', stamp(1))
        self.assertEqual(self.get(), ('A', 'Exploited'))
        Path(self.edsm).write_bytes(b'not a database')
        self.assertEqual(self.get(), ('A', 'Exploited'))
        with patch.object(SystemFinderAPI, 'EDDN_CACHE_PATH', None):
            self.assertIsNone(self.get())


class ImportTests(Base):
    def test_unusable_files_keep_the_old_data(self):
        self.load(entry('Sys', 'A', 'Exploited', 5))
        good = json.dumps([entry('Sys', 'B', 'Fortified', 6)]).encode()
        bad = (gzip.compress(good)[:-12], good[:-5], b'[]', b'{}', json.dumps([{'name': 'Sys'}]).encode())
        for payload in bad:
            with self.subTest(payload=payload[:20]), self.assertRaises(Exception):
                edsm_powerplay.import_file(self.edsm, payload, 'two', str)
        with patch.object(edsm_powerplay, 'MIN_ENTRIES', 2), self.assertRaises(ValueError):
            self.load(entry('Sys', 'B', 'Fortified', 6))
        self.assertEqual(self.get(), ('A', 'Exploited'))
        self.assertEqual(edsm_powerplay._stored_last_modified(self.edsm), 'one')

    def test_interrupted_write_keeps_the_old_data(self):
        self.load(entry('Sys', 'A', 'Exploited', 5))
        unstorable = [('Sys', 'B', 'Fortified', '[]', stamp(6)), ('Bad', object(), '', '[]', '')]
        with patch.object(edsm_powerplay, '_rows', return_value=unstorable), self.assertRaises(sqlite3.Error):
            self.load(entry('Sys', 'B', 'Fortified', 6), last_modified='two')
        self.assertEqual(self.get(), ('A', 'Exploited'))
        self.assertEqual(edsm_powerplay._stored_last_modified(self.edsm), 'one')

    def test_downloads_only_a_changed_file(self):
        payload = gzip.compress(json.dumps([entry('Sys', 'A', 'Exploited', 5)]).encode())
        head = Mock(status_code=200, headers={'Last-Modified': 'one'})
        got = Mock(status_code=200, headers={'Last-Modified': 'one'}, content=payload)
        with patch.object(edsm_powerplay.requests, 'head', return_value=head), \
                patch.object(edsm_powerplay.requests, 'get', return_value=got) as get:
            self.assertTrue(edsm_powerplay.update_once(self.edsm, str))
            self.assertFalse(edsm_powerplay.update_once(self.edsm, str))
        get.assert_called_once()


class WriteTests(Base):
    def test_older_spansh_entry_does_not_replace_newer_data(self):
        self.own('Sys', '', 'Unoccupied', stamp(9))
        SystemFinderAPI._store_powerplay_batch(
            {'Sys': {'controlling_power': 'B', 'power_state': 'Exploited', 'updated_at': stamp(1)}})
        self.assertEqual(self.raw(), [('Sys', '', 'Unoccupied', stamp(9))])
        SystemFinderAPI._store_powerplay_batch(
            {'Sys': {'controlling_power': 'B', 'power_state': 'Unoccupied', 'updated_at': stamp(1)}})
        self.assertEqual(self.raw(), [('Sys', 'B', 'Unoccupied', stamp(9))])

    def test_older_spansh_entry_leaves_confirmed_none(self):
        self.own('Sys', '~none~', 'Unoccupied', stamp(9))
        SystemFinderAPI._store_powerplay_batch(
            {'Sys': {'controlling_power': 'B', 'power_state': 'Unoccupied', 'updated_at': stamp(1)}})
        self.assertEqual(self.raw(), [('Sys', '~none~', 'Unoccupied', stamp(9))])

    def test_newer_spansh_entry_is_stored(self):
        self.own('Sys', 'A', 'Exploited', stamp(1))
        SystemFinderAPI._store_powerplay_batch(
            {'Sys': {'controlling_power': 'B', 'power_state': 'Fortified', 'updated_at': stamp(2)}})
        self.assertEqual(self.raw(), [('Sys', 'B', 'Fortified', stamp(2))])

    def test_file_data_is_never_written_to_the_app_data(self):
        self.own('Sys', 'A', 'Exploited', stamp(1))
        self.load(entry('Sys', 'B', 'Fortified', 5), entry('File', 'B', 'Fortified', 5))
        before = self.raw()
        self.assertEqual(self.get(), ('B', 'Fortified'))
        SystemFinderAPI._prefer_newer_powerplay(
            {name: {'controlling_power': 'C', 'power_state': 'Exploited', 'updated_at': stamp(0)}
             for name in ('Sys', 'File')})
        rows = {row[0]: row[1:] for row in self.raw()}
        self.assertEqual(rows['Sys'], before[0][1:])
        self.assertEqual(rows['File'], ('C', 'Exploited', stamp(0)))  # Spansh's values, not the file's

    def test_older_spansh_state_does_not_replace_a_newer_one_on_screen(self):
        self.load(entry('Sys', 'A', 'Fortified', 5), entry('Sys', 'B', 'Fortified', 6))
        older = {'controlling_power': 'B', 'power_state': 'Unoccupied', 'updated_at': stamp(1)}
        self.assertEqual(SystemFinderAPI._prefer_newer_powerplay({'Sys': older})['Sys']['power_state'],
                         'Fortified')
        same_state = {**older, 'power_state': 'Fortified'}
        self.assertEqual(SystemFinderAPI._prefer_newer_powerplay({'Sys': same_state})['Sys']['controlling_power'],
                         'B')

    def test_spansh_newer_than_stored_data_is_saved_even_when_the_file_is_newer(self):
        self.own('Sys', 'A', 'Exploited', stamp(1))
        self.load(entry('Sys', 'C', 'Stronghold', 9))
        spansh = {'controlling_power': 'B', 'power_state': 'Fortified', 'updated_at': stamp(5)}
        shown = SystemFinderAPI._prefer_newer_powerplay({'Sys': spansh})['Sys']
        self.assertEqual(shown['controlling_power'], 'C')
        self.assertEqual(self.raw(), [('Sys', 'B', 'Fortified', stamp(5))])

    def _spansh_response(self, power):
        system = {'name': 'Sys', 'controlling_power': power, 'power_state': 'Fortified', 'updated_at': stamp(1)}
        return Mock(status_code=200, json=lambda: {'results': [system]})

    def test_star_systems_power_filter_hides_a_newer_different_power(self):
        self.load(entry('Sys', 'B', 'Fortified', 5))
        with patch('system_finder_api.tracked_request', return_value=self._spansh_response('A')), \
                patch.object(SystemFinderAPI, '_fetch_spansh_powerplay_backfill', return_value={}):
            self.assertEqual(SystemFinderAPI.search_systems('Sys', {'power': 'A'}), [])
            self.assertEqual(len(SystemFinderAPI.search_systems('Sys', {'power': 'B'})), 1)

    def test_reference_system_panel_shows_the_newest_data(self):
        with patch('system_finder_api.tracked_request', return_value=self._spansh_response('A')):
            self.own('Sys', 'Old', 'Exploited', stamp(0))
            self.assertEqual(SystemFinderAPI.get_system_status('Sys')['power'], 'A')
            self.own('Sys', 'New', 'Exploited', stamp(9))
            self.assertEqual(SystemFinderAPI.get_system_status('Sys')['power'], 'New')

    def test_inara_result_uses_the_newest_data(self):
        self.load(entry('Sys', 'B', 'Fortified', 5))
        session = Mock(headers={})
        session.get.return_value = Mock(status_code=200, text='page')
        match = Mock(group=lambda i: ('A', 'Exploited')[i - 1])
        for info_time, expected in ((stamp(1), ('B', 'Fortified')), (stamp(9), ('A', 'Exploited'))):
            with self.subTest(info_time=info_time), \
                    patch('system_finder_api.requests.Session', return_value=session), \
                    patch.object(SystemFinderAPI, '_parse_inara_system_page',
                                 return_value=(info_time, None)), \
                    patch.object(SystemFinderAPI, '_INARA_PP_PATTERN', Mock(search=lambda page: match)):
                for _ in range(2):  # first stores, then finds its own row already there
                    found = SystemFinderAPI.fetch_and_store_powerplay_from_inara('Sys')
                    self.assertEqual((found['controlling_power'], found['power_state']), expected)
                    self.assertIn('system_info', found)


if __name__ == '__main__':
    unittest.main()
