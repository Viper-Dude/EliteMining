import csv
import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
import commander_data as cd
from report_details_view import CSV_FIELDS, apply_report_corrections, read_csv_rows, write_csv_rows
from reports_tab import ReportsTabMixin


def en(key, **kwargs):
    text = json.loads((ROOT / 'app/localization/strings_en.json').read_text(encoding='utf-8'))
    for part in key.split('.'):
        text = text[part]
    return text.format(**kwargs)


def login(time, fid='F1', name='Alpha', played=0, mined=0, rank=None, progress=None, credits=100, stats=True):
    def event(kind, **extra):
        return dict({'timestamp': time, 'event': kind}, **extra)
    events = [event('Commander', FID=fid, Name=name),
              event('Rank', **(rank or {'Combat': 3, 'Trade': 13, 'Federation': 8})),
              event('Progress', **(progress or {'Combat': 42, 'Trade': 100, 'Federation': 54})),
              event('Reputation', Empire=75.0, Federation=-50.0),
              event('LoadGame', FID=fid, Commander=name, Credits=credits)]
    if stats:
        events.append(event('Statistics', Mining={'Quantity_Mined': mined, 'Mining_Profits': mined * 1000},
                            Exploration={'Time_Played': played}))
    return events


class Journals(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, day, events, part=1, tail=''):
        path = Path(self.tmp.name, f'Journal.2026-12-{day:02d}T120000.{part:02d}.log')
        path.write_text(''.join(json.dumps(e, separators=(',', ':')) + '\n' for e in events) + tail, encoding='utf-8')

    def load(self, **kwargs):
        return cd.load_career(self.tmp.name, **kwargs)

    def test_previous_login_skips_relogs(self):
        self.write(1, login('2026-12-01T12:00:00Z', played=0, mined=10))
        self.write(2, login('2026-12-02T12:00:00Z', played=6000, mined=50)
                   + login('2026-12-02T13:00:00Z', played=9000, mined=90))
        self.write(3, login('2026-12-03T12:00:00Z', played=9300, mined=95))   # 5 minutes before the current one
        self.write(4, login('2026-12-04T12:00:00Z', played=9600, mined=100))
        career = self.load()
        self.assertEqual(career['previous_time'], '2026-12-02T12:00:00Z')
        with patch.object(cd, 't', en):
            self.assertEqual(cd.career_rows(career)['mining_tons'], ('100 t', '+50 t'))
            self.assertEqual(cd.career_rows(career)['time_played'], ('2 h 40 min', '+1 h 0 min'))
            self.assertEqual(cd.format_figure(15056040, 'time'), '4,182 h (174 d)')

    def test_relog_in_the_same_game_start_is_not_previous(self):
        self.write(1, login('2026-12-01T12:00:00Z', played=0) + login('2026-12-01T15:00:00Z', played=9000))
        career = self.load()
        self.assertEqual(career['statistics_time'], '2026-12-01T15:00:00Z')
        self.assertIsNone(career['previous'])
        with patch.object(cd, 't', en):
            self.assertEqual(cd.career_rows(career)['time_played'], ('2 h 30 min', ''))

    def test_second_journal_part_belongs_to_the_same_game_start(self):
        self.write(1, login('2026-12-01T12:00:00Z', played=0))
        self.write(1, login('2026-12-01T15:00:00Z', played=9000), part=2)
        self.assertIsNone(self.load()['previous'])

    def test_commanders_stay_separate(self):
        self.write(1, login('2026-12-01T12:00:00Z', played=0, mined=10))
        self.write(2, login('2026-12-02T12:00:00Z', fid='F2', name='Beta', played=50000, mined=999))
        self.write(3, login('2026-12-03T12:00:00Z', played=6000, mined=40, credits=7))
        career = self.load()
        self.assertEqual((career['fid'], career['name'], career['credits']), ('F1', 'Alpha', 7))
        self.assertEqual(career['previous_time'], '2026-12-01T12:00:00Z')
        other = self.load(fid='F2')
        self.assertEqual((other['name'], other['previous']), ('Beta', None))

    def test_promotion_changes_the_rank_and_hides_the_progress(self):
        self.write(1, login('2026-12-01T12:00:00Z'))
        self.write(1, [{'timestamp': '2026-12-01T13:00:00Z', 'event': 'Promotion', 'Combat': 4}], part=2)
        ranks = self.load()['ranks']
        self.assertEqual(ranks['Combat'], (4, None))
        self.assertEqual(ranks['Trade'], (13, 100))
        self.write(2, login('2026-12-02T12:00:00Z', rank={'Combat': 4}, progress={'Combat': 1}))
        self.assertEqual(self.load()['ranks'], {'Combat': (4, 1)})

    def test_login_without_statistics_uses_the_last_ones(self):
        self.write(1, login('2026-12-01T12:00:00Z', mined=10))
        self.write(2, login('2026-12-02T12:00:00Z', credits=5, stats=False))
        career = self.load()
        self.assertEqual((career['credits'], career['statistics_time']), (5, '2026-12-01T12:00:00Z'))

    def test_unfinished_and_broken_lines(self):
        self.write(1, login('2026-12-01T12:00:00Z'), tail='{"event":"Rank",broken}\n{"event":"Statistics","Min')
        self.assertEqual(self.load()['ranks']['Combat'], (3, 42))

    def test_total_includes_only_this_commanders_carrier(self):
        def location(carrier_id, kind='FleetCarrier'):
            return {'timestamp': '2026-12-01T12:00:00Z', 'event': 'CarrierLocation', 'CarrierType': kind,
                    'CarrierID': carrier_id}
        self.write(1, login('2026-12-01T12:00:00Z') + [location(5), location(6, 'SquadronCarrier')])
        career = self.load()
        self.assertEqual(career['carriers'], {5})
        self.assertEqual(cd.total_with_carrier(career, {'carrier_id': 5, 'balance': 1000}), 1100)
        for carrier in ({'carrier_id': 6, 'balance': 1000}, {'carrier_id': 5, 'balance': None}, None):
            self.assertIsNone(cd.total_with_carrier(career, carrier))
        self.write(2, login('2026-12-02T12:00:00Z'))
        self.assertIsNone(cd.total_with_carrier(self.load(), {'carrier_id': 5, 'balance': 1000}))

    def test_no_journals(self):
        self.assertIsNone(self.load())
        self.assertIsNone(cd.load_career(os.path.join(self.tmp.name, 'missing')))


class Names(unittest.TestCase):
    def test_elite_levels(self):
        with patch.object(cd, 't', en):
            self.assertEqual([cd.rank_name('Trade', n) for n in (0, 7, 8, 9, 13)],
                             ['Penniless', 'Tycoon', 'Elite', 'Elite I', 'Elite V'])
            self.assertEqual(cd.rank_name('Empire', 12, navy=True), 'Duke')

    def test_reputation_levels(self):
        self.assertEqual([cd.reputation_level(v) for v in (-100, -50, 0, 20, 75, 100)],
                         ['hostile', 'unfriendly', 'neutral', 'cordial', 'friendly', 'allied'])

    def test_both_languages_have_every_text(self):
        texts = [json.loads((ROOT / f'app/localization/strings_{lang}.json').read_text(encoding='utf-8'))['commander']
                 for lang in ('en', 'de')]
        self.assertEqual(set(texts[0]), set(texts[1]))
        for key in texts[0]:
            self.assertEqual(re.findall(r'{\w+}', texts[0][key]), re.findall(r'{\w+}', texts[1][key]), key)
        used = set(re.findall(r"commander\.([a-z_]+)'", (ROOT / 'app/commander_tab.py').read_text(encoding='utf-8')
                              + (ROOT / 'app/commander_data.py').read_text(encoding='utf-8')))
        used |= {row[0] for _s, rows in cd.SECTIONS for row in rows} | {f'section_{s}' for s, _r in cd.SECTIONS}
        used |= {f'record_{key}' for key in cd.RECORD_KEYS}
        self.assertEqual({key for key in used if not key.endswith('_')} - set(texts[0]), set())


def session(day, tons, elapsed='01:00:00', asteroids='20', hit='50', commander='F1', tph=None, **extra):
    hours, minutes, seconds = map(int, elapsed.split(':'))
    return dict({'timestamp_utc': f'2026-12-{day:02d}T12:00:00', 'system': 'Paesia', 'body': '2 A Ring',
                 'elapsed': elapsed, 'total_tons': str(tons), 'asteroids_prospected': asteroids,
                 'hit_rate_percent': hit, 'materials_breakdown': f'Platinum: {tons}t', 'commander': commander,
                 'overall_tph': str(tph or tons / (hours + minutes / 60 + seconds / 3600))}, **extra)


class Records(unittest.TestCase):
    def day(self, records, key):
        return records[key]['row']['timestamp_utc'][8:10]

    def test_short_and_small_sessions(self):
        rows = [session(1, 10, elapsed='00:00:03'), session(2, 300), session(3, 200, asteroids='4', hit='100'),
                session(4, 100, elapsed='02:00:00')]
        records = cd.build_records(rows, {'Platinum': 1000}, {'2026-12-04T12:00:00': 3})
        self.assertEqual({key: self.day(records, key) for key in cd.RECORD_KEYS},
                         {'haul': '02', 'tph': '02', 'value': '02', 'tpa': '02', 'longest': '04', 'cores': '04'})
        self.assertAlmostEqual(records['value']['value'], 300000)
        self.assertAlmostEqual(records['tpa']['value'], 30)

    def test_missing_prices_cores_and_ties(self):
        records = cd.build_records([session(2, 300), session(1, 300)], {}, {})
        self.assertNotIn('value', records)
        self.assertNotIn('cores', records)
        self.assertEqual(self.day(records, 'haul'), '01')

    def test_reports_of_another_commander_are_left_out(self):
        old = session(4, 1)
        del old['commander']
        rows = [session(1, 1), session(2, 1, commander='F2'), session(3, 1, commander='Alpha'), old]
        self.assertEqual(cd.commander_rows(rows, 'F1', 'Alpha'), [rows[0], rows[2], old])
        self.assertEqual([cd.is_local(row) for row in rows], [False, False, False, True])

    def test_core_record_counts_cracked_rocks(self):
        with tempfile.TemporaryDirectory() as folder:
            db = os.path.join(folder, 'user_data.db')
            with closing(sqlite3.connect(db)) as conn, conn:
                cd.asteroid_log.ensure_tables(conn)
                conn.executemany('INSERT INTO prospected_asteroids (timestamp, ring_id, motherlode, cracked, session_key)'
                                 ' VALUES (?, 1, "x", ?, ?)',
                                 [('1', 1, 'a'), ('2', 1, 'a'), ('3', 0, 'a'), ('4', 0, 'b'), ('5', 1, None)])
            self.assertEqual(cd.asteroid_log.session_cracked_counts(db), {'a': 2})
            self.assertEqual(cd.asteroid_log.cracked_session_keys(db), {'a'})


    def test_core_count_uses_the_journal_lines(self):
        def local(text):
            return datetime.fromisoformat(text).astimezone().strftime('%Y-%m-%dT%H:%M:%S')
        rows = [{'timestamp_utc': local('2026-12-01T13:00:00+00:00'), 'elapsed': '01:00:00'},
                {'timestamp_utc': local('2026-12-02T13:00:00+00:00'), 'elapsed': '01:00:00'},
                {'timestamp_utc': 'broken', 'elapsed': ''}]
        first, second = rows[0]['timestamp_utc'], rows[1]['timestamp_utc']
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'Journal.2026-12-01T110000.01.log')

            def write(*times):
                path.write_text(''.join('{ "timestamp":"%s", "event":"AsteroidCracked", "Body":"Paesia 2 A Ring" }\n' % time
                                        for time in times), encoding='utf-8')
            write('2026-12-01T11:59:59Z', '2026-12-01T12:00:00Z', '2026-12-01T12:10:00Z')
            with patch.object(cd.asteroid_log, 'session_cracked_counts', lambda db: {first: 1, second: 3}):
                self.assertEqual(cd.core_counts(rows, folder), {first: 2, second: 3})
                write('2026-12-01T12:00:00Z', '2026-12-01T12:10:00Z', '2026-12-01T12:20:00Z', '2026-12-01T13:00:01Z')
                self.assertEqual(cd.core_counts(rows, folder)[first], 3)
                self.assertEqual(cd.core_counts(rows, None), {first: 1, second: 3})


class ReportIndex(unittest.TestCase):
    REPORT = ('Session: Paesia — 2 A Ring — 01:00:00 — Total 10t (Single Session)\nShip: Test\nRing Type: Metallic\n'
              'Commander: Alpha\n\n=== REFINED MINERALS ===\n - Platinum 10t\n\n=== SESSION COMMENT ===\nCommander: Fake')

    def rebuild(self, folder, index):
        class Owner(ReportsTabMixin):
            reports_dir = folder
            reports_tree_tab = None
            _is_summary_entry = staticmethod(lambda name: False)
            _normalize_material_key = staticmethod(lambda name: name)

            def __getattr__(self, name):
                if name.startswith('__'):
                    raise AttributeError(name)
                return lambda *args, **kwargs: None
        Path(folder, 'Session_2026-12-01_12-00-00_Paesia_2_A_Ring.txt').write_text(self.REPORT, encoding='utf-8')
        Owner()._rebuild_csv_from_files_tab(index, silent=True)
        return read_csv_rows(index)[1]

    def test_rebuild_keeps_or_recovers_the_commander(self):
        with tempfile.TemporaryDirectory() as folder:
            index = os.path.join(folder, 'sessions_index.csv')
            self.assertEqual(self.rebuild(folder, index)[0]['commander'], 'Alpha')
            write_csv_rows(index, CSV_FIELDS, [session(1, 10, commander='F1')])
            self.assertEqual(self.rebuild(folder, index)[0]['commander'], 'F1')

    def test_old_index_without_the_column(self):
        with tempfile.TemporaryDirectory() as folder:
            index = os.path.join(folder, 'sessions_index.csv')
            old = [field for field in CSV_FIELDS if field != 'commander']
            write_csv_rows(index, old, [session(1, 10)])
            rows = read_csv_rows(index)[1]
            self.assertTrue(cd.is_local(rows[0]))
            write_csv_rows(index, CSV_FIELDS, rows + [session(2, 10)])
            with open(index, encoding='utf-8', newline='') as f:
                self.assertEqual([row['commander'] for row in csv.DictReader(f)], ['', 'F1'])

    def test_corrections_keep_the_commander_line(self):
        text = apply_report_corrections(self.REPORT, {'ship': 'Other'}, {}, 3600, '2026-12-23')
        self.assertEqual(text.split('\n')[1:5], ['Ship: Other', 'Ring Type: Metallic', 'Commander: Alpha', 'Edited: 2026-12-23'])


if __name__ == '__main__':
    unittest.main()
