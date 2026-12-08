import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
import session_tab
from ring_refill import REFILL_LABEL_EVENTS, ROCKS_READY_SECONDS, RingRefillTracker, refill_settings

RING = 'Col 285 Sector SZ-F c11-4 AB 2 B Ring'
OTHER = 'Wregoe XL-U c16-15 BC 9 A Ring'
T0 = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def stamp(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def refined(dt):
    return {'timestamp': stamp(dt), 'event': 'MiningRefined', 'Type': '$platinum_name;'}


def cracked(dt, body=RING):
    return {'timestamp': stamp(dt), 'event': 'AsteroidCracked', 'Body': body}


class RefillRuleChecks(unittest.TestCase):
    def setUp(self):
        self.tracker = RingRefillTracker()

    def test_rocks_count_from_last_fragment(self):
        self.tracker.add_event(refined(T0), RING)
        self.tracker.add_event(refined(T0 + timedelta(minutes=30)), RING)
        status = self.tracker.status(RING, T0 + timedelta(hours=1), 3, 6)
        self.assertAlmostEqual(status['rocks_left'], 2.5 * 3600)
        self.assertEqual(status['cores'], 0)

    def test_older_fragment_does_not_move_timer_back(self):
        self.tracker.add_event(refined(T0 + timedelta(minutes=30)), RING)
        self.tracker.add_event(refined(T0), RING)
        status = self.tracker.status(RING, T0 + timedelta(hours=1), 3, 6)
        self.assertAlmostEqual(status['rocks_left'], 2.5 * 3600)

    def test_rocks_ready_notice_then_hidden(self):
        self.tracker.add_event(refined(T0), RING)
        ready = self.tracker.status(RING, T0 + timedelta(hours=3, minutes=1), 3, 6)
        self.assertIsNone(ready['rocks_left'])
        self.assertTrue(ready['rocks_ready'])
        later = T0 + timedelta(hours=3, seconds=ROCKS_READY_SECONDS + 60)
        self.assertIsNone(self.tracker.status(RING, later, 3, 6))

    def test_rock_hours_setting_is_used(self):
        self.tracker.add_event(refined(T0), RING)
        self.assertAlmostEqual(self.tracker.status(RING, T0, 1.5, 6)['rocks_left'], 1.5 * 3600)

    def test_cores_count_next_and_expiry(self):
        self.tracker.add_event(cracked(T0), RING)
        self.tracker.add_event(cracked(T0 + timedelta(days=2)), RING)
        self.tracker.add_event(cracked(T0 - timedelta(days=7)), RING)
        status = self.tracker.status(RING, T0 + timedelta(days=3), 3, 6)
        self.assertEqual(status['cores'], 2)
        self.assertAlmostEqual(status['next_core_left'], 3 * 86400)
        self.assertIsNone(status['rocks_left'])
        self.assertIsNone(self.tracker.status(RING, T0 + timedelta(days=9), 3, 6))

    def test_same_crack_twice_counts_once(self):
        self.tracker.add_event(cracked(T0), RING)
        self.tracker.add_event(cracked(T0), RING)
        self.assertEqual(self.tracker.status(RING, T0, 3, 6)['cores'], 1)

    def test_rings_are_separate(self):
        self.tracker.add_event(refined(T0), RING)
        self.tracker.add_event(cracked(T0, OTHER), RING)
        self.assertIsNone(self.tracker.status(OTHER, T0, 3, 6)['rocks_left'])
        self.assertEqual(self.tracker.status(RING, T0, 3, 6)['cores'], 0)
        self.assertIsNone(self.tracker.status(None, T0, 3, 6))

    def test_refine_outside_a_ring_is_ignored(self):
        self.tracker.add_event(refined(T0), None)
        self.assertIsNone(self.tracker.status(RING, T0, 3, 6))

    def test_core_chunks_do_not_start_asteroid_timer(self):
        self.tracker.add_event(cracked(T0), RING)
        for minute in (1, 2, 4):
            self.tracker.add_event(refined(T0 + timedelta(minutes=minute)), RING)
        status = self.tracker.status(RING, T0 + timedelta(minutes=10), 3, 6)
        self.assertIsNone(status['rocks_left'])
        self.assertFalse(status['rocks_ready'])
        self.assertEqual(status['cores'], 1)

    def test_laser_after_chunk_window_starts_timer(self):
        self.tracker.add_event(cracked(T0), RING)
        self.tracker.add_event(refined(T0 + timedelta(minutes=2)), RING)
        self.tracker.add_event(refined(T0 + timedelta(minutes=20)), RING)
        status = self.tracker.status(RING, T0 + timedelta(minutes=20), 3, 6)
        self.assertAlmostEqual(status['rocks_left'], 3 * 3600)

    def test_laser_before_crack_still_counts(self):
        self.tracker.add_event(refined(T0), RING)
        self.tracker.add_event(cracked(T0 + timedelta(minutes=30)), RING)
        self.tracker.add_event(refined(T0 + timedelta(minutes=32)), RING)
        status = self.tracker.status(RING, T0 + timedelta(hours=1), 3, 6)
        self.assertAlmostEqual(status['rocks_left'], 2 * 3600)

    def test_chunk_rule_does_not_depend_on_event_order(self):
        self.tracker.add_event(refined(T0 + timedelta(minutes=2)), RING)
        self.tracker.add_event(cracked(T0), RING)
        self.assertIsNone(self.tracker.status(RING, T0 + timedelta(minutes=5), 3, 6)['rocks_left'])

    def test_rings_in_system_newest_first(self):
        older = 'Col 285 Sector SZ-F c11-4 AB 1 A Ring'
        self.tracker.add_event(refined(T0), older)
        self.tracker.add_event(cracked(T0 + timedelta(hours=1)), RING)
        self.tracker.add_event(refined(T0 + timedelta(hours=2)), OTHER)
        self.assertEqual(self.tracker.rings_in_system('col 285 sector SZ-F c11-4'), [RING, older])
        self.assertEqual(self.tracker.rings_in_system('Col 285 Sector SZ-F c11'), [])
        self.assertEqual(self.tracker.rings_in_system(''), [])

    def test_settings_defaults_and_clamping(self):
        self.assertEqual(refill_settings({}), (3.0, 6.0))
        self.assertEqual(refill_settings({'refill_rock_hours': 99, 'refill_core_days': 0}), (24.0, 1.0))
        self.assertEqual(refill_settings({'refill_rock_hours': 'x', 'refill_core_days': None}), (3.0, 6.0))

    def test_label_events_cover_location_changes(self):
        for ev in ('MiningRefined', 'AsteroidCracked', 'SupercruiseExit', 'SupercruiseEntry', 'Docked'):
            self.assertIn(ev, REFILL_LABEL_EVENTS)


class HistoryChecks(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.dir = Path(self.folder.name)

    def journal(self, name, events, age_days=0):
        path = self.dir / name
        path.write_text('\n'.join(json.dumps(e) for e in events) + '\n', encoding='utf-8')
        mtime = (T0 - timedelta(days=age_days)).timestamp()
        os.utime(path, (mtime, mtime))

    def test_history_replays_ring_context(self):
        self.journal('Journal.2026-12-08T100000.01.log', [
            {'timestamp': stamp(T0 - timedelta(hours=2)), 'event': 'SupercruiseExit',
             'Body': RING, 'BodyType': 'PlanetaryRing'},
            refined(T0 - timedelta(hours=1)),
            cracked(T0 - timedelta(minutes=50)),
            {'timestamp': stamp(T0 - timedelta(minutes=40)), 'event': 'SupercruiseEntry'},
            refined(T0 - timedelta(minutes=30)),
        ])
        tracker = RingRefillTracker()
        tracker.load_history(str(self.dir), 6, now=T0)
        status = tracker.status(RING, T0, 3, 6)
        self.assertAlmostEqual(status['rocks_left'], 2 * 3600)
        self.assertEqual(status['cores'], 1)
        tracker.load_history(str(self.dir), 6, now=T0)
        self.assertEqual(tracker.status(RING, T0, 3, 6)['cores'], 1)

    def test_history_skips_old_journals_and_events(self):
        self.journal('Journal.2026-11-20T100000.01.log', [cracked(T0 - timedelta(days=18))], age_days=18)
        self.journal('Journal.2026-12-01T100000.01.log', [
            cracked(T0 - timedelta(days=8)), cracked(T0 - timedelta(days=2))], age_days=1)
        tracker = RingRefillTracker()
        tracker.load_history(str(self.dir), 6, now=T0)
        self.assertEqual(tracker.status(RING, T0, 3, 30)['cores'], 1)

    def test_missing_folder_is_harmless(self):
        RingRefillTracker().load_history(str(self.dir / 'missing'), 6, now=T0)


class _Widget:
    def __init__(self):
        self.text, self.shown = None, None

    def configure(self, text):
        self.text = text

    def grid(self):
        self.shown = True

    def grid_remove(self):
        self.shown = False


class _Var:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value


class _Panel(session_tab.SessionTabMixin):
    def __init__(self, body, body_type, carrier=''):
        self.last_system = 'Col 285 Sector SZ-F c11-4'
        self.session_system = _Var(self.last_system)
        self.last_body, self.last_body_type = body, body_type
        self.last_carrier_name, self.last_station_name = carrier, ''
        self.ring_refill = RingRefillTracker()
        self._refill_frame, self._refill_value = _Widget(), _Widget()


class LabelChecks(unittest.TestCase):
    def label(self, panel):
        en = json.loads((ROOT / 'app/localization/strings_en.json').read_text(encoding='utf-8-sig'))
        with patch.object(session_tab, 't', lambda key: en[key.split('.')[0]][key.split('.', 1)[1]]), \
                patch.object(session_tab, '_load_cfg', return_value={}):
            panel._refresh_refill_label()
        return panel._refill_frame.shown, panel._refill_value.text

    def test_in_ring_shows_that_ring_without_name(self):
        panel = _Panel(RING, 'PlanetaryRing')
        panel.ring_refill.add_fragment(RING, datetime.now(timezone.utc) - timedelta(minutes=30))
        shown, text = self.label(panel)
        self.assertTrue(shown)
        self.assertTrue(text.startswith('2h 30m') or text.startswith('2h 29m'), text)

    def test_on_carrier_shows_last_ring_in_system(self):
        panel = _Panel(RING, 'PlanetaryRing', carrier='V0W-W7T')
        panel.ring_refill.add_fragment(RING, datetime.now(timezone.utc) - timedelta(minutes=30))
        shown, text = self.label(panel)
        self.assertTrue(shown)
        self.assertTrue(text.startswith('AB 2 B Ring  ·  2h'), text)

    def test_other_system_hides(self):
        panel = _Panel('Elsewhere 1 A Ring', 'PlanetaryRing')
        panel.last_system = 'Elsewhere'
        panel.ring_refill.add_fragment(RING, datetime.now(timezone.utc))
        self.assertEqual(self.label(panel)[0], False)


class LabelTextChecks(unittest.TestCase):
    def test_time_text_and_strings_in_both_languages(self):
        strings = {lang: json.loads((ROOT / f'app/localization/strings_{lang}.json').read_text(encoding='utf-8-sig'))
                   for lang in ('en', 'de')}
        keys = {'mining_session': ('refill', 'refill_rocks', 'refill_rocks_ready', 'refill_core_one', 'refill_cores',
                                   'refill_time_dh', 'refill_time_hm', 'refill_time_m'),
                'settings': ('refill_title', 'refill_rocks_label', 'refill_cores_label', 'refill_reset', 'refill_desc'),
                'tooltips': ('ring_refill',)}
        for lang, data in strings.items():
            for section, names in keys.items():
                for name in names:
                    self.assertTrue(data[section].get(name), f'{lang} {section}.{name}')
        en = strings['en']

        def fake_t(key):
            section, name = key.split('.', 1)
            return en[section][name]
        with patch.object(session_tab, 't', fake_t):
            text = session_tab.SessionTabMixin._refill_time_text
            self.assertEqual(text(2 * 3600 + 14 * 60), '2h 14m')
            self.assertEqual(text(2 * 86400 + 4 * 3600 + 59), '2d 4h')
            self.assertEqual(text(4 * 60 + 1), '5m')
            self.assertEqual(text(5), '1m')


if __name__ == '__main__':
    unittest.main()
