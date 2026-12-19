"""Window-free checks for the Hotspots Finder Surface Mining view."""
import json
import re
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))

from best_minerals_view import BestMineralsMixin  # noqa: E402
import surface_mining_view  # noqa: E402
from surface_mining_view import SurfaceMiningMixin, VOLCANIC_TYPES  # noqa: E402
from user_database import UserDatabase  # noqa: E402
from journal_parser import JournalParser  # noqa: E402

_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
_DB_COUNT = [0]


def temp_db():
    """A fresh user database in a temp folder; migrations (bundled hotspot merge) skipped."""
    _DB_COUNT[0] += 1
    with patch.object(UserDatabase, '_run_migrations'):
        return UserDatabase(db_path=str(Path(_TMP.name) / f'user_{_DB_COUNT[0]}.db'))


def saved_body(system, body, x, count=4, updated='2026-12-10T00:00:00Z', **extra):
    row = {'system_name': system, 'body_name': body, 'system_address': 1, 'body_id': 2,
           'body_type': 'Rocky body', 'volcanism': 'Minor Rocky Magma', 'mining_locations': count,
           'distance_ls': 100.0, 'x_coord': x, 'y_coord': 0.0, 'z_coord': 0.0,
           'source': 'spansh', 'updated_at': updated}
    row.update(extra)
    return row


class Var:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class Tree:
    def __init__(self):
        self.rows = {}
        self.order = []

    def get_children(self, item=''):
        return tuple(self.order)

    def delete(self, *items):
        for item in items:
            self.rows.pop(item, None)
            self.order.remove(item)

    def insert(self, parent, index, values):
        row_id = f'r{len(self.rows) + 1}'
        self.rows[row_id] = list(values)
        self.order.append(row_id)
        return row_id

    def value(self, row_id, column):
        return self.rows[row_id][SurfaceMiningMixin.SM_COLUMNS.index(column)]


class View(SurfaceMiningMixin, BestMineralsMixin):
    pass


def make_view(reference='HIP 39418'):
    v = View()
    v._sm = {'busy': False, 'status': '', 'hint': '', 'spin': 0, 'spinning': True, 'ran': False,
             'count': 0, 'system_by_row': {}, 'row_data': {}}
    v.user_db = temp_db()
    v._lookup_system_coords = lambda name, is_cancelled=None: {'x': 0.0, 'y': 0.0, 'z': 0.0}
    v._sm_distance_var = Var('30')
    v._sm_body_combo = Mock(selected=lambda: ['Rocky body', 'Icy body'])
    v._sm_volcanic_var = Var(True)
    v._sm_favourites_only_var = Var(False)
    v._sm_mined_only_var = Var(True)
    v._sm_acquisition_var = Var(False)
    v._sm_control = Mock(running=False)
    v._sm_refresh_controls = Mock()
    v._sm_sorter = Mock()
    v._sm_tree = Tree()
    v.system_var = Var(reference)
    v._results_view_var = Var('hotspots')
    v._saved_system_spelling = lambda name: name
    v._format_data_age = lambda ts: ts or '-'
    v._resolve_spansh_system_name = lambda name, is_cancelled=None: name
    v._update_spansh_status = Mock()
    v.parent = Mock()
    v._last_spansh_call = 0
    return v


def body(name, distance, locations=4, system='HIP 39418', **extra):
    b = {'name': name, 'system_name': system, 'distance': distance, 'distance_to_arrival': 983.4,
         'system_x': distance, 'system_y': 0.0, 'system_z': 0.0, 'system_id64': 99, 'body_id': 7,
         'subtype': 'Rocky body', 'volcanism_type': 'Minor Rocky Magma',
         'signals': [{'name': 'Geological', 'count': 3}, {'name': 'Planetary Mining Location', 'count': locations}],
         'signals_updated_at': '2026-12-12T04:20:11Z',
         'system_controlling_power': None, 'system_power_state': None}
    b.update(extra)
    return b


def response(results):
    r = Mock()
    r.json.return_value = {'results': results}
    r.raise_for_status = Mock()
    return r


class PayloadTests(unittest.TestCase):
    def test_base_filters_only(self):
        p = SurfaceMiningMixin._sm_payload('Sol', 30, '', False, 0)
        f = p['filters']
        self.assertEqual(f['distance'], {'min': 0.0, 'max': 30.0})
        self.assertEqual(f['is_landable'], {'value': True})
        self.assertEqual(f['signals'][0]['name'], ['Planetary Mining Location'])
        self.assertNotIn('subtype', f)
        self.assertNotIn('volcanism_type', f)
        self.assertEqual(p['sort'], [{'distance': {'direction': 'asc'}}])
        self.assertEqual((p['reference_system'], p['page']), ('Sol', 0))

    def test_body_type_and_volcanic_only(self):
        f = SurfaceMiningMixin._sm_payload('Sol', 30, ['Rocky body', 'Icy body'], True, 1)['filters']
        self.assertEqual(f['subtype'], {'value': ['Rocky body', 'Icy body']})
        self.assertNotIn('No volcanism', f['volcanism_type']['value'])
        self.assertEqual(len(f['volcanism_type']['value']), 21)
        self.assertEqual(len(set(VOLCANIC_TYPES)), 21)

    def test_power_filter_uses_spansh_spelling_and_both_states(self):
        f = SurfaceMiningMixin._sm_payload('Sol', 30, '', False, 0, 'Arissa Lavigny-Duval')['filters']
        self.assertEqual(f['system_controlling_power'], {'value': ['A. Lavigny-Duval']})
        self.assertEqual(f['system_power_state'], {'value': ['Fortified', 'Stronghold']})
        f = SurfaceMiningMixin._sm_payload('Sol', 30, '', False, 0, 'Nakato Kaine')['filters']
        self.assertEqual(f['system_controlling_power'], {'value': ['Nakato Kaine']})
        plain = SurfaceMiningMixin._sm_payload('Sol', 30, '', False, 0)['filters']
        self.assertNotIn('system_controlling_power', plain)
        self.assertNotIn('system_power_state', plain)


class RowTests(unittest.TestCase):
    def test_only_the_mining_location_count_is_used(self):
        row = SurfaceMiningMixin._sm_body_row(body('HIP 39418 5 b', 0.0, locations=4))
        self.assertEqual(row['locations'], 4)
        self.assertEqual(row['body'], '5 b')
        self.assertEqual(row['system'], 'HIP 39418')

    def test_body_name_without_system_prefix_kept(self):
        self.assertEqual(SurfaceMiningMixin._sm_body_row(body('Other 1', 1.0))['body'], 'Other 1')

    def test_labels_translate_with_raw_fallback(self):
        self.assertEqual(SurfaceMiningMixin._sm_label('surface_volcanism', 'Brand New Geysers'), 'Brand New Geysers')
        self.assertEqual(SurfaceMiningMixin._sm_label('surface_volcanism', ''), '-')
        self.assertNotEqual(SurfaceMiningMixin._sm_label('surface_body_types', 'Rocky body'),
                            'ring_finder.surface_body_types.Rocky body')

    def test_fill_formats_cells(self):
        v = make_view()
        v._sm_show_results([SurfaceMiningMixin._sm_body_row(body('HIP 39418 5 b', 0.0))])
        row = v._sm_tree.order[0]
        self.assertEqual(v._sm_tree.value(row, 'Dist'), '0.0')
        self.assertEqual(v._sm_tree.value(row, 'LS'), '983')
        self.assertEqual(v._sm_tree.value(row, 'Locations'), 4)
        self.assertEqual(v._sm['system_by_row'][row], 'HIP 39418')
        self.assertEqual(v._sm['count'], 1)


class WorkerTests(unittest.TestCase):
    def run_worker(self, responses, max_distance=30.0):
        v = make_view()
        control = Mock()
        control.is_cancelled.return_value = False
        with patch.object(surface_mining_view, 'tracked_request', side_effect=responses) as req, \
                patch.object(surface_mining_view.time, 'sleep'), \
                patch.object(SurfaceMiningMixin, 'SM_PAGE_SIZE', 2):
            v._surface_bodies_worker('HIP 39418', max_distance, 'Rocky body', False, control)
        rows, callback = control.complete.call_args.args
        v._sm_fill = Mock()
        callback(rows)
        return v, rows, req

    def test_short_page_stops_paging(self):
        v, rows, req = self.run_worker([response([body('HIP 39418 5 b', 0.0)])])
        self.assertEqual(req.call_count, 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(v._sm['hint'], '')

    def test_reaching_max_distance_stops_paging(self):
        _v, rows, req = self.run_worker([response([body('A 1', 10.0, system='A'), body('B 1', 30.0, system='B')])])
        self.assertEqual(req.call_count, 1)
        self.assertEqual(len(rows), 2)

    def test_later_page_failure_keeps_earlier_rows(self):
        v, rows, req = self.run_worker([response([body('A 1', 1.0, system='A'), body('B 1', 2.0, system='B')]),
                                        requests.exceptions.ConnectionError('down')])
        self.assertEqual(req.call_count, 2)
        self.assertEqual(len(rows), 2)
        self.assertTrue(v._sm['hint'])

    def test_no_bodies_gives_hint(self):
        v, rows, _req = self.run_worker([response([])])
        self.assertEqual(rows, [])
        self.assertIn('HIP 39418', v._sm['hint'])


class SavedDataTests(unittest.TestCase):
    def run_worker(self, v, responses, max_distance=30.0):
        control = Mock()
        control.is_cancelled.return_value = False
        with patch.object(surface_mining_view, 'tracked_request', side_effect=responses), \
                patch.object(surface_mining_view.time, 'sleep'), \
                patch('system_finder_api.SystemFinderAPI._batch_get_powerplay', return_value={}):
            v._surface_bodies_worker('HIP 39418', max_distance, '', False, control)
        rows, callback = control.complete.call_args.args
        v._sm_fill = Mock()
        callback(rows)
        return rows

    def test_spansh_bodies_are_saved_and_earlier_finds_still_show(self):
        v = make_view()
        v.user_db.upsert_surface_bodies([saved_body('Old Sys', '2 a', 12.0, source='journal')])
        rows = self.run_worker(v, [response([body('HIP 39418 5 b', 0.0)])])
        self.assertEqual([(r['system'], r['body']) for r in rows], [('HIP 39418', '5 b'), ('Old Sys', '2 a')])
        saved = v.user_db.search_surface_bodies({'x': 0, 'y': 0, 'z': 0}, 30)
        self.assertEqual(len(saved), 2)

    def test_spansh_down_shows_saved_bodies_with_note(self):
        v = make_view()
        v.user_db.upsert_surface_bodies([saved_body('Old Sys', '2 a', 12.0)])
        rows = self.run_worker(v, [requests.exceptions.ConnectionError('down')])
        self.assertEqual([r['system'] for r in rows], ['Old Sys'])
        self.assertIn('Spansh', v._sm['hint'])

    def test_favourite_and_comment_survive_a_new_search(self):
        v = make_view()
        self.run_worker(v, [response([body('HIP 39418 5 b', 0.0)])])
        self.assertTrue(v.user_db.set_surface_favourite('HIP 39418', '5 b', True))
        self.assertTrue(v.user_db.set_surface_comment('HIP 39418', '5 b', ' Monazite at location 1 '))
        rows = self.run_worker(v, [response([body('HIP 39418 5 b', 0.0, locations=5)])])
        self.assertTrue(rows[0]['favourite'])
        self.assertEqual(rows[0]['comment'], 'Monazite at location 1')
        self.assertEqual(rows[0]['locations'], 5)

    def test_toggle_favourite_and_comment_update_the_row(self):
        v = make_view()
        v.user_db.upsert_surface_bodies([saved_body('Sys', '1 a', 1.0)])
        v._sm_tree = Mock()
        v._sm_tree.selection.return_value = ('r1',)
        v._sm['row_data']['r1'] = {'system': 'Sys', 'body': '1 a', 'favourite': False, 'comment': ''}
        v._sm_toggle_favourite()
        v._sm_tree.set.assert_called_with('r1', 'Fav', '⭐')
        v._open_comment_editor = lambda text, current, on_save: on_save('Ruby here')
        v._sm_edit_comment()
        v._sm_tree.set.assert_called_with('r1', 'Comment', '💬')
        saved = v.user_db.search_surface_bodies({'x': 0, 'y': 0, 'z': 0}, 5)[0]
        self.assertEqual((saved['favourite'], saved['comment']), (1, 'Ruby here'))


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.db = temp_db()

    def test_upsert_counts_new_and_newer_report_wins(self):
        self.assertEqual(self.db.upsert_surface_bodies([saved_body('S', '1', 1.0, count=4)]), 1)
        self.assertEqual(self.db.upsert_surface_bodies([saved_body('S', '1', 1.0, count=9,
                                                                   updated='2026-12-12T00:00:00Z', body_type=None)]), 0)
        older = saved_body('S', '1', 1.0, count=2, updated='2026-01-01T00:00:00Z', source='journal')
        self.db.upsert_surface_bodies([older])
        row = self.db.search_surface_bodies({'x': 0, 'y': 0, 'z': 0}, 5)[0]
        self.assertEqual(row['mining_locations'], 9)
        self.assertEqual(row['source'], 'spansh')
        self.assertEqual(row['body_type'], 'Rocky body')  # not blanked by a report without it

    def test_search_radius_filters_and_order(self):
        self.db.upsert_surface_bodies([
            saved_body('Far', '1', 40.0), saved_body('Mid', '1', 20.0),
            saved_body('Near', '1', 5.0, volcanism='No volcanism'),
            saved_body('Icy', '1', 6.0, body_type='Icy body')])
        ref = {'x': 0, 'y': 0, 'z': 0}
        self.assertEqual([r['system_name'] for r in self.db.search_surface_bodies(ref, 30)], ['Near', 'Icy', 'Mid'])
        self.assertEqual([r['system_name'] for r in self.db.search_surface_bodies(ref, 30, 'Rocky body')],
                         ['Near', 'Mid'])
        self.assertEqual([r['system_name'] for r in self.db.search_surface_bodies(ref, 30, ['Rocky body', 'Icy body'])],
                         ['Near', 'Icy', 'Mid'])
        self.assertEqual([r['system_name'] for r in self.db.search_surface_bodies(ref, 30, '', True)], ['Icy', 'Mid'])


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.db = temp_db()
        self.parser = JournalParser(_TMP.name, user_db=self.db)
        self.db._get_coordinates_from_visited_systems = lambda name: (3.0, 0.0, 0.0)

    @staticmethod
    def signals(event, *signals):
        return {'event': event, 'timestamp': '2026-12-13T09:45:42Z', 'BodyName': 'Phoi Aed 8', 'BodyID': 24,
                'SystemAddress': 1729504495315, 'Signals': list(signals)}

    def saved(self):
        return self.db.search_surface_bodies({'x': 0, 'y': 0, 'z': 0}, 10)

    def test_fss_mining_locations_are_saved_then_scan_fills_details(self):
        self.parser.process_body_signals(
            self.signals('FSSBodySignals', {'Type': '$PlanetaryMiningLocation_Name;', 'Count': 15},
                         {'Type': '$SAA_SignalType_Geological;', 'Count': 3}), 'Phoi Aed')
        row = self.saved()[0]
        self.assertEqual((row['system_name'], row['body_name'], row['mining_locations'], row['source']),
                         ('Phoi Aed', '8', 15, 'journal'))
        self.assertIsNone(row['body_type'])
        self.parser.process_scan({'event': 'Scan', 'StarSystem': 'Phoi Aed', 'BodyName': 'Phoi Aed 8', 'BodyID': 24,
                                  'SystemAddress': 1729504495315, 'PlanetClass': 'High metal content body',
                                  'Volcanism': 'minor metallic magma volcanism', 'Landable': True,
                                  'DistanceFromArrivalLS': 512.5})
        row = self.saved()[0]
        self.assertEqual((row['body_type'], row['volcanism'], row['distance_ls']),
                         ('High metal content world', 'Minor Metallic Magma', 512.5))

    def test_geological_only_signals_save_nothing(self):
        self.parser.process_body_signals(
            self.signals('FSSBodySignals', {'Type': '$SAA_SignalType_Geological;', 'Count': 3}), 'Phoi Aed')
        self.assertEqual(self.saved(), [])

    def test_non_ring_dss_goes_to_surface_and_ring_dss_does_not(self):
        with patch.object(self.parser, 'process_body_signals') as surface:
            self.parser.process_saa_signals_found(
                self.signals('SAASignalsFound', {'Type': '$PlanetaryMiningLocation_Name;', 'Count': 8}), 'Phoi Aed')
            surface.assert_called_once()
            ring = self.signals('SAASignalsFound', {'Type': 'Platinum', 'Count': 2})
            ring['BodyName'] = 'Phoi Aed 8 A Ring'
            self.parser.process_saa_signals_found(ring, 'Phoi Aed')
            surface.assert_called_once()

    def test_journal_spellings_match_spansh(self):
        self.assertEqual(JournalParser.surface_volcanism('minor rocky magma volcanism'), 'Minor Rocky Magma')
        self.assertEqual(JournalParser.surface_volcanism('major silicate vapour geysers volcanism'),
                         'Major Silicate Vapour Geysers')
        self.assertEqual(JournalParser.surface_volcanism(''), 'No volcanism')
        self.assertEqual(JournalParser.surface_body_type('Rocky ice body'), 'Rocky Ice world')
        self.assertEqual(JournalParser.surface_body_type('Metal rich body'), 'Metal-rich body')
        self.assertEqual(JournalParser.surface_body_type('Rocky body'), 'Rocky body')
        for value in ('Minor Rocky Magma', 'Major Silicate Vapour Geysers', 'No volcanism'):
            self.assertIn(value, set(VOLCANIC_TYPES) | {'No volcanism'})


class AcquisitionFilterTests(unittest.TestCase):
    POWER = 'Nakato Kaine'

    def mine(self, name, distance, system, state='Fortified', power=POWER):
        return body(name, distance, system=system, system_controlling_power=power, system_power_state=state)

    def run_worker(self, v, responses, cached=None, power=POWER):
        control = Mock()
        control.is_cancelled.return_value = False
        with patch.object(surface_mining_view, 'tracked_request', side_effect=responses), \
                patch.object(surface_mining_view.time, 'sleep'), \
                patch('system_finder_api.SystemFinderAPI._batch_get_powerplay', return_value=cached or {}):
            v._surface_bodies_worker('HIP 39418', 30.0, '', False, control, acquisition_power=power)
        rows, callback = control.complete.call_args.args
        v._sm_fill = Mock()
        callback(rows)
        return rows

    def test_range_depends_on_state_and_power_spelling(self):
        ok = SurfaceMiningMixin._sm_in_acquisition_range
        self.assertTrue(ok(self.POWER, 'Fortified', 20.0, self.POWER))
        self.assertFalse(ok(self.POWER, 'Fortified', 20.1, self.POWER))
        self.assertTrue(ok(self.POWER, 'Stronghold', 30.0, self.POWER))
        self.assertFalse(ok(self.POWER, 'Stronghold', 30.1, self.POWER))
        self.assertFalse(ok(self.POWER, 'Exploited', 5.0, self.POWER))
        self.assertFalse(ok(self.POWER, 'Fortified', None, self.POWER))
        self.assertFalse(ok('Zemina Torval', 'Fortified', 5.0, self.POWER))
        self.assertTrue(ok('A. Lavigny-Duval', 'Fortified', 10.0, 'Arissa Lavigny-Duval'))

    def test_fortified_beyond_20_ly_is_dropped_and_stronghold_kept(self):
        v = make_view()
        rows = self.run_worker(v, [response([self.mine('A 1', 15.0, 'A'), self.mine('B 1', 25.0, 'B'),
                                             self.mine('C 1', 28.0, 'C', state='Stronghold')])])
        self.assertEqual([r['system'] for r in rows], ['A', 'C'])
        self.assertEqual(v._sm['hint'], '')

    def test_saved_body_in_a_system_spansh_did_not_confirm_is_left_out(self):
        v = make_view()
        v.user_db.upsert_surface_bodies([saved_body('Old Sys', '2 a', 5.0)])
        rows = self.run_worker(v, [response([self.mine('A 1', 15.0, 'A')])],
                               cached={'Old Sys': {'controlling_power': self.POWER, 'power_state': 'Fortified'}})
        self.assertEqual([r['system'] for r in rows], ['A'])

    def test_row_cap_applies_after_the_filter(self):
        v = make_view()
        v.user_db.upsert_surface_bodies([saved_body('Old Sys', '2 a', 5.0)])
        with patch.object(SurfaceMiningMixin, 'SM_MAX_ROWS', 1):
            rows = self.run_worker(v, [response([self.mine('A 1', 15.0, 'A')])])
        self.assertEqual([r['system'] for r in rows], ['A'])

    def test_empty_answer_gives_acquisition_hint(self):
        v = make_view()
        rows = self.run_worker(v, [response([])])
        self.assertEqual(rows, [])
        self.assertIn(self.POWER, v._sm['hint'])
        self.assertIn('HIP 39418', v._sm['hint'])

    def test_spansh_down_falls_back_to_the_saved_powerplay_state(self):
        v = make_view()
        v.user_db.upsert_surface_bodies([saved_body('Near', '1 a', 15.0), saved_body('Far', '1 a', 25.0),
                                         saved_body('Other', '1 a', 5.0)])
        cached = {'Near': {'controlling_power': self.POWER, 'power_state': 'Fortified'},
                  'Far': {'controlling_power': self.POWER, 'power_state': 'Fortified'},
                  'Other': {'controlling_power': 'Zemina Torval', 'power_state': 'Fortified'}}
        rows = self.run_worker(v, [requests.exceptions.ConnectionError('down')], cached=cached)
        self.assertEqual([r['system'] for r in rows], ['Near'])
        self.assertIn('Spansh', v._sm['hint'])

    def test_later_page_failure_keeps_rows_and_says_incomplete(self):
        v = make_view()
        with patch.object(SurfaceMiningMixin, 'SM_PAGE_SIZE', 2):
            rows = self.run_worker(v, [response([self.mine('A 1', 1.0, 'A'), self.mine('B 1', 2.0, 'B')]),
                                       requests.exceptions.ConnectionError('down')])
        self.assertEqual([r['system'] for r in rows], ['A', 'B'])
        self.assertIn('incomplete', v._sm['hint'])

    def test_start_without_a_power_gives_hint_and_no_worker(self):
        v = make_view()
        v._sm_acquisition_var.set(True)
        with patch('config.load_player_power', return_value='Select your pledge...'), \
                patch('surface_mining_view.threading.Thread') as thread:
            v._sm_start()
        thread.assert_not_called()
        self.assertTrue(v._sm['hint'])

    def test_start_uses_the_acquisition_range_not_max_distance(self):
        v = make_view()
        v._sm_spin = Mock()
        v._sm_acquisition_var.set(True)
        v._sm_mined_only_var.set(False)
        v._sm_distance_var.set('10')
        with patch('config.load_player_power', return_value=self.POWER), \
                patch('surface_mining_view.threading.Thread') as thread:
            v._sm_start()
        args = thread.call_args.kwargs['args']
        self.assertEqual(args[2], 30.0)
        self.assertEqual(args[-1], self.POWER)

    def test_acquisition_and_saved_only_boxes_exclude_each_other(self):
        v = make_view()
        v._sm_distance_combo = Mock()
        v._sm_favourites_only_var.set(True)
        v._sm_mined_only_var.set(True)
        v._sm_acquisition_var.set(True)
        with patch('config.save_surface_mining_filters'):
            v._sm_on_acquisition_changed()
            self.assertEqual((v._sm_favourites_only_var.get(), v._sm_mined_only_var.get()), (False, False))
            v._sm_distance_combo.configure.assert_called_with(state='disabled')
            v._sm_favourites_only_var.set(True)
            v._sm_mined_only_var.set(True)
            v._sm_on_only_changed()
            self.assertFalse(v._sm_acquisition_var.get())
            v._sm_favourites_only_var.set(False)
            v._sm_on_only_changed()
            self.assertTrue(v._sm_mined_only_var.get())
            self.assertFalse(v._sm_acquisition_var.get())

    def test_row_menu_entry_starts_acquisition_for_the_row_system(self):
        v = make_view()
        v._acq_start = Mock()
        v._sm_show_acquisition('Col 285 Sector WA-D c13-12')
        v._acq_start.assert_called_once_with('Col 285 Sector WA-D c13-12')
        v._acq_start.reset_mock()
        v._sm_show_acquisition('')
        v._acq_start.assert_not_called()


class RunTests(unittest.TestCase):
    def test_start_runs_worker_with_inputs(self):
        v = make_view()
        v._sm_spin = Mock()
        with patch('surface_mining_view.threading.Thread') as thread:
            v._sm_start()
        self.assertEqual(v._results_view_var.value, 'surface_mining')
        args = thread.call_args.kwargs['args']
        self.assertEqual(args[1:5], ('HIP 39418', 30.0, ['Rocky body', 'Icy body'], True))
        self.assertEqual(args[6:], (False, True, ''))

    def test_no_reference_gives_hint_and_no_worker(self):
        v = make_view(reference='')
        with patch('surface_mining_view.threading.Thread') as thread:
            v._sm_start()
        thread.assert_not_called()
        self.assertTrue(v._sm['hint'])

    def test_set_as_reference_searches_from_that_system(self):
        v = make_view()
        v._sm_start = Mock()
        v._sm_set_reference('HIP 40449')
        self.assertEqual(v.system_var.value, 'HIP 40449')
        v._sm_start.assert_called_once()

    def test_view_click_runs_only_once(self):
        v = make_view()
        v._sm_start = Mock()
        v._sm_on_view_click()
        v._sm['ran'] = True
        v._sm_on_view_click()
        v._sm_start.assert_called_once()


class StringTests(unittest.TestCase):
    def test_keys_in_both_languages(self):
        src = (ROOT / 'app' / 'surface_mining_view.py').read_text(encoding='utf-8')
        keys = set(re.findall(r"t\('ring_finder\.([a-z_]+)'\)", src))
        keys |= {'view_surface_mining', 'view_surface_mining_tooltip'}
        for lang in ('en', 'de'):
            data = json.loads((ROOT / 'app' / 'localization' / f'strings_{lang}.json').read_text(encoding='utf-8'))
            section = data['ring_finder']
            self.assertEqual(sorted(k for k in keys if k not in section), [], lang)
            self.assertEqual(set(section['surface_volcanism']), set(VOLCANIC_TYPES) | {'No volcanism'}, lang)
            self.assertEqual(set(section['surface_body_types']), set(surface_mining_view.SURFACE_BODY_TYPES), lang)

    def test_view_is_wired_into_the_results_switch(self):
        rf = (ROOT / 'app' / 'ring_finder_ui.py').read_text(encoding='utf-8')
        self.assertIn("('surface_mining', t('ring_finder.view_surface_mining'))", rf)
        self.assertIn("self._build_surface_mining_view(", rf)
        bmv = (ROOT / 'app' / 'best_minerals_view.py').read_text(encoding='utf-8')
        self.assertIn("view == 'surface_mining'", bmv)
        self.assertIn("self._sm_on_view_click()", bmv)


if __name__ == '__main__':
    unittest.main()
