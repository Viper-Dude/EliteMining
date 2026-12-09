import csv
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
import asteroid_log
from asteroid_log import AsteroidRecorder, catch_up, journal_files, link_past_sessions, link_session, unlink_sessions

SYSTEM = 'Paesia'
RING = 'Paesia 2 A Ring'
T0 = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def stamp(moment):
    return moment.strftime('%Y-%m-%dT%H:%M:%SZ')


def at(minutes):
    return stamp(T0 + timedelta(minutes=minutes))


def drop(minutes, body=RING, system=SYSTEM, body_type='PlanetaryRing'):
    return {'timestamp': at(minutes), 'event': 'SupercruiseExit', 'StarSystem': system,
            'Body': body, 'BodyType': body_type}


def prospect(minutes, materials=(('Platinum', 30.0),), content='$AsteroidMaterialContent_High;',
             remaining=100.0, motherlode=None):
    event = {'timestamp': at(minutes), 'event': 'ProspectedAsteroid',
             'Materials': [{'Name': name, 'Proportion': pct} for name, pct in materials],
             'Content': content, 'Content_Localised': 'Materialgehalt: Hoch', 'Remaining': remaining}
    if motherlode:
        event['MotherlodeMaterial'] = motherlode
    return event


def simple(minutes, name, **extra):
    return dict({'timestamp': at(minutes), 'event': name}, **extra)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, 'user_data.db')
        self.journals = os.path.join(self.tmp.name, 'journals')
        os.makedirs(self.journals)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, events, mode='w'):
        with open(os.path.join(self.journals, name), mode, encoding='utf-8', newline='\r\n') as f:
            for event in events:
                f.write(json.dumps(event) + '\n')

    def rows(self, sql, args=()):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute(sql, args).fetchall()

    def asteroids(self):
        return self.rows('''SELECT timestamp, body_name, content, remaining, motherlode, tons_refined, cracked,
            session_key FROM prospected_asteroids JOIN asteroid_rings r ON r.id = ring_id ORDER BY timestamp''')

    def feed(self, events, state=None):
        recorder = AsteroidRecorder(state)
        with closing(sqlite3.connect(self.db)) as conn, conn:
            asteroid_log.ensure_tables(conn)
            for event in events:
                recorder.feed(conn, event)
        return recorder


class RecorderChecks(Base):
    def test_ring_context(self):
        self.feed([
            prospect(0),                                    # no ring yet
            drop(1), prospect(2),                           # in ring
            simple(3, 'SupercruiseEntry'), prospect(4),     # left
            drop(5, body='Paesia 2', body_type='Planet'), prospect(6),
            drop(7), prospect(8), simple(9, 'Docked'), prospect(10),
            drop(11), simple(12, 'FSDJump', StarSystem='Other'), prospect(13),
            {'timestamp': at(14), 'event': 'Location', 'StarSystem': SYSTEM, 'Body': RING,
             'BodyType': 'PlanetaryRing'}, prospect(15),
        ])
        self.assertEqual([(r[0], r[1]) for r in self.asteroids()],
                         [(at(2), '2 A Ring'), (at(8), '2 A Ring'), (at(15), '2 A Ring')])
        self.assertEqual(self.rows('SELECT system_name, body_name FROM asteroid_rings'), [(SYSTEM, '2 A Ring')])

    def test_content_remaining_and_depleted(self):
        self.feed([drop(0), prospect(1, content='$AsteroidMaterialContent_Medium;', remaining=40.0),
                   prospect(2, content='$AsteroidMaterialContent_Low;', remaining=0.0),
                   prospect(3, content='')])
        self.assertEqual([(r[2], r[3]) for r in self.asteroids()], [('Medium', 40.0), ('Low', 0.0), (None, 100.0)])

    def test_mineral_names(self):
        self.feed([drop(0), prospect(1, materials=(('silver', 10.0), ('LiquidOxygen', 20.0),
                                                   ('MethanolMonohydrateCrystals', 5.0), ('LowTemperatureDiamond', 3.0),
                                                   ('lithiumhydroxide', 4.0)), motherlode='Opal')])
        minerals = dict(self.rows('SELECT mineral, pct FROM asteroid_minerals'))
        self.assertEqual(minerals, {'Silver': 10.0, 'Liquid Oxygen': 20.0, 'Methanol Monohydrate Crystals': 5.0,
                                    'Low Temperature Diamonds': 3.0, 'Lithium Hydroxide': 4.0})
        self.assertEqual(self.asteroids()[0][4], 'Void Opals')
        self.assertNotIn('Void Opals', minerals)

    def test_localised_name_ignored(self):
        event = prospect(1)
        event['Materials'][0]['Name_Localised'] = 'Platin'
        self.feed([drop(0), event])
        self.assertEqual(self.rows('SELECT mineral FROM asteroid_minerals'), [('Platinum',)])

    def test_refined_and_cracked_land_on_current_rock(self):
        self.feed([drop(0), simple(1, 'MiningRefined'), prospect(2), simple(3, 'MiningRefined'),
                   simple(4, 'MiningRefined'), prospect(5, motherlode='Painite'), simple(6, 'AsteroidCracked'),
                   simple(7, 'MiningRefined'), simple(8, 'SupercruiseEntry'), simple(9, 'MiningRefined')])
        self.assertEqual([(r[5], r[6]) for r in self.asteroids()], [(2, 0), (1, 1)])

    def test_duplicate_prospect_keeps_current_id(self):
        recorder = self.feed([drop(0), prospect(1), prospect(2), prospect(1), simple(3, 'MiningRefined')])
        self.assertEqual(recorder.inserted, 2)
        self.assertEqual([r[5] for r in self.asteroids()], [1, 0])


class CatchUpChecks(Base):
    def test_each_line_once_including_appended(self):
        self.write('Journal.2026-12-08T120000.01.log', [drop(0), prospect(1), simple(2, 'MiningRefined')])
        self.assertEqual(catch_up(self.db, self.journals)['asteroids'], 1)
        self.assertEqual(catch_up(self.db, self.journals)['files'], 0)
        self.write('Journal.2026-12-08T120000.01.log', [simple(3, 'MiningRefined'), prospect(4)], mode='a')
        stats = catch_up(self.db, self.journals)
        self.assertEqual((stats['files'], stats['asteroids']), (1, 1))
        self.assertEqual([r[5] for r in self.asteroids()], [2, 0])

    def test_unfinished_last_line_waits(self):
        path = os.path.join(self.journals, 'Journal.2026-12-08T120000.01.log')
        self.write('Journal.2026-12-08T120000.01.log', [drop(0)])
        with open(path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(prospect(1))[:30])
        catch_up(self.db, self.journals)
        self.assertEqual(self.asteroids(), [])
        with open(path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(prospect(1))[30:] + '\n')
        catch_up(self.db, self.journals)
        self.assertEqual(len(self.asteroids()), 1)

    def test_ring_context_survives_restart(self):
        self.write('Journal.2026-12-08T120000.01.log', [drop(0), prospect(1)])
        catch_up(self.db, self.journals)
        self.write('Journal.2026-12-08T120000.01.log', [simple(2, 'MiningRefined'), prospect(3)], mode='a')
        catch_up(self.db, self.journals)
        self.assertEqual([r[5] for r in self.asteroids()], [1, 0])

    def test_files_oldest_first_across_name_styles(self):
        self.write('Journal.2026-12-08T130000.01.log', [prospect(70)])
        self.write('Journal.2026-12-08T120000.02.log', [drop(65)])
        self.write('Journal.2026-12-08T120000.01.log', [drop(60, body='Paesia 1 A Ring')])
        self.write('Journal.170403163905.01.log', [drop(0, body='Paesia 3 A Ring')])
        names = [p.name for p in journal_files(self.journals)]
        self.assertEqual(names, ['Journal.170403163905.01.log', 'Journal.2026-12-08T120000.01.log',
                                 'Journal.2026-12-08T120000.02.log', 'Journal.2026-12-08T130000.01.log'])
        catch_up(self.db, self.journals)
        self.assertEqual([r[1] for r in self.asteroids()], ['2 A Ring'])

    def test_missing_folder_creates_tables_only(self):
        self.assertEqual(catch_up(self.db, os.path.join(self.tmp.name, 'nope'))['files'], 0)
        self.assertEqual(self.asteroids(), [])


class SessionLinkChecks(Base):
    def setUp(self):
        super().setUp()
        self.feed([drop(0), prospect(1), prospect(10), prospect(20), drop(21, body='Paesia 3 A Ring'), prospect(22)])

    def test_link_and_unlink(self):
        start = (T0 + timedelta(minutes=5)).replace(tzinfo=None)
        stop = (T0 + timedelta(minutes=25)).replace(tzinfo=None)
        self.assertEqual(link_session(self.db, 'S1', 'paesia', '2 A RING', start, stop), 2)
        self.assertEqual([(r[0], r[7]) for r in self.asteroids()],
                         [(at(1), None), (at(10), 'S1'), (at(20), 'S1'), (at(22), None)])
        self.assertEqual(link_session(self.db, 'S2', SYSTEM, RING, start, stop), 2)
        self.assertEqual(unlink_sessions(self.db, ['S2', 'other']), 2)
        self.assertEqual([r[7] for r in self.asteroids()], [None] * 4)

    def test_session_asteroids(self):
        self.feed([drop(30), prospect(31, materials=(('Osmium', 12.0), ('Platinum', 40.0)), remaining=50.0,
                                      motherlode='Painite'), simple(32, 'AsteroidCracked')])
        link_session(self.db, 'S1', SYSTEM, RING, (T0 + timedelta(minutes=15)).replace(tzinfo=None),
                     (T0 + timedelta(minutes=35)).replace(tzinfo=None))
        rocks = asteroid_log.session_asteroids('S1', self.db)
        self.assertEqual([r['timestamp'] for r in rocks], [at(20), at(31)])
        self.assertEqual(rocks[1], {'timestamp': at(31), 'content': 'High', 'remaining': 50.0,
                                    'motherlode': 'Painite', 'cracked': True,
                                    'minerals': [('Platinum', 40.0), ('Osmium', 12.0)]})
        self.assertEqual(asteroid_log.session_asteroids('other', self.db), [])
        self.assertEqual(asteroid_log.session_asteroids('S1', os.path.join(self.tmp.name, 'none.db')), [])
        self.assertEqual(asteroid_log.local_time(at(31)),
                         (T0 + timedelta(minutes=31)).astimezone().strftime('%H:%M:%S'))

    def test_session_key_from_report_stamp(self):
        self.assertEqual(asteroid_log.session_key('2026-12-08_14-30-05'), '2026-12-08T14:30:05')

    def test_past_sessions_from_csv(self):
        end = T0 + timedelta(minutes=20)
        key = end.astimezone().strftime('%Y-%m-%dT%H:%M:%S')
        csv_path = os.path.join(self.tmp.name, 'sessions_index.csv')
        with open(csv_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=['timestamp_utc', 'system', 'body', 'elapsed'])
            writer.writeheader()
            writer.writerow({'timestamp_utc': key, 'system': SYSTEM, 'body': '2 A Ring', 'elapsed': '00:12:00'})
            writer.writerow({'timestamp_utc': 'bad', 'system': SYSTEM, 'body': '2 A Ring', 'elapsed': '00:12:00'})
        self.assertEqual(link_past_sessions(self.db, csv_path), (1, 2))
        self.assertEqual([r[7] for r in self.asteroids()], [None, key, key, None])

    def test_unreadable_csv_keeps_past_sessions_unlinked_for_next_start(self):
        missing = os.path.join(self.tmp.name, 'missing.csv')
        self.assertIsNone(link_past_sessions(self.db, missing))
        self.write('Journal.2026-12-08T120000.01.log', [drop(30), prospect(31)])
        asteroid_log._startup(self.db, self.journals, missing)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertFalse(asteroid_log.load_state(conn).get('past_sessions_linked'))

    def test_cracked_session_keys(self):
        self.feed([drop(30), prospect(31), prospect(32)])
        rows = self.asteroids()
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("UPDATE prospected_asteroids SET session_key = 'S1', cracked = 1 WHERE timestamp = ?", (rows[-2][0],))
            conn.execute("UPDATE prospected_asteroids SET session_key = 'S2', cracked = 0 WHERE timestamp = ?", (rows[-1][0],))
        self.assertEqual(asteroid_log.cracked_session_keys(self.db), {'S1'})
        self.assertEqual(asteroid_log.cracked_session_keys(os.path.join(self.tmp.name, 'none.db')), set())

    def test_relink_moves_rocks_to_the_corrected_ring(self):
        end = T0 + timedelta(minutes=20)
        key = end.astimezone().strftime('%Y-%m-%dT%H:%M:%S')
        # saved with the planet instead of the ring: nothing matches
        self.assertEqual(asteroid_log.relink_session(self.db, key, SYSTEM, '2', '00:12:00'), 0)
        self.assertEqual(asteroid_log.relink_session(self.db, key, SYSTEM, '2 A Ring', '00:12:00'), 2)
        self.assertEqual([r[7] for r in self.asteroids()], [None, key, key, None])
        # moving away from that ring takes its rocks off the session
        self.assertEqual(asteroid_log.relink_session(self.db, key, SYSTEM, '2 B Ring', '00:12:00'), 0)
        self.assertEqual([r[7] for r in self.asteroids()], [None] * 4)

    def test_startup_links_past_sessions_once(self):
        self.write('Journal.2026-12-08T120000.01.log', [drop(30), prospect(31)])
        end = T0 + timedelta(minutes=32)
        key = end.astimezone().strftime('%Y-%m-%dT%H:%M:%S')
        csv_path = os.path.join(self.tmp.name, 'sessions_index.csv')
        with open(csv_path, 'w', newline='', encoding='utf-8') as f:
            f.write(f'timestamp_utc,system,body,elapsed\n{key},{SYSTEM},2 A Ring,00:05:00\n')
        asteroid_log._startup(self.db, self.journals, csv_path)
        self.assertEqual(self.asteroids()[-1][7], key)
        unlink_sessions(self.db, [key])
        asteroid_log._startup(self.db, self.journals, csv_path)
        self.assertIsNone(self.asteroids()[-1][7])


if __name__ == '__main__':
    unittest.main()
