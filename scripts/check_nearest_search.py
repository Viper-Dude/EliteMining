"""Checks for the nearest mining location search (real SQLite in a temp folder, no network)."""
from contextlib import closing
import gc
from pathlib import Path
import sqlite3
import sys
import tempfile
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))

import config  # noqa: E402
from best_mining_view import BestMiningMixin  # noqa: E402
from column_visibility_helper import ColumnVisibilityMixin  # noqa: E402
from localization import t  # noqa: E402
import nearest_view  # noqa: E402
from nearest_search import NearestResults, find_nearest  # noqa: E402
from ring_finder_search import RingFinderSearchMixin, translate_reserve_level, translate_ring_type  # noqa: E402
from user_database import UserDatabase  # noqa: E402
import voice_replies  # noqa: E402

HOTSPOT_COLUMNS = ('system_name', 'body_name', 'material_name', 'hotspot_count', 'x_coord', 'y_coord',
                   'z_coord', 'coord_source', 'ring_type', 'ls_distance', 'reserve_level',
                   'inner_radius', 'outer_radius', 'favourite')


class Finder(RingFinderSearchMixin):
    """The real search methods, without the app around them."""

    def __init__(self, folder):
        self.app_dir = str(folder)
        self.user_db = SimpleNamespace(db_path=str(folder / 'user.db'),
                                       _normalize_body_name=UserDatabase._normalize_body_name)
        self.systems_data = {'home': {'x': 0, 'y': 0, 'z': 0}}
        self.current_system_coords = None
        self._ring_type_rev_map = {}
        self._favourites_search = False
        self._mined_search_systems = None
        self.parent = SimpleNamespace(after=lambda delay, callback, *args: callback(*args),
                                      winfo_exists=lambda: True)
        self.status_var = Mock()
        self.results_tree = Mock()
        self._update_spansh_status = Mock()
        self._resolve_spansh_system_name = Mock(return_value=None)
        self._get_system_coords_from_edsm = Mock(return_value=None)

    def _is_all_minerals(self, value):
        return value == 'All Minerals'

    def _abbreviate_material_for_display(self, text):
        return text


def body(system, ring, distance, count=1, mineral='Platinum', reserve='Pristine', ls=100, ring_type='Metallic'):
    """One Spansh body with a single ring."""
    return {'system_name': system, 'name': f'{system} {ring}', 'distance': distance,
            'distance_to_arrival': ls, 'reserve_level': reserve,
            'system_x': distance, 'system_y': 0, 'system_z': 0,
            'rings': [{'type': ring_type, 'name': f'{system} {ring} Ring',
                       'signals': [{'name': mineral, 'count': count}]}]}


class NearestSearchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # The search leaves connections for the GC to close, and Windows can't delete open files
        self.addCleanup(gc.collect)
        folder = Path(folder.name)
        with closing(sqlite3.connect(folder / 'user.db')) as conn:
            conn.execute(f'CREATE TABLE hotspot_data ({", ".join(HOTSPOT_COLUMNS)})')
            conn.execute('CREATE TABLE visited_systems (system_name, x_coord, y_coord, z_coord)')
            conn.commit()
        self.finder = Finder(folder)
        self.bodies = []
        response = Mock()
        response.json = lambda: {'count': len(self.bodies), 'results': self.bodies}
        patcher = patch.object(requests, 'post', return_value=response)
        self.post = patcher.start()
        self.addCleanup(patcher.stop)

    def local(self, system, ring, distance, count=1, mineral='Platinum', reserve='Pristine', favourite=0,
              ring_type='Metallic'):
        with closing(sqlite3.connect(self.finder.user_db.db_path)) as conn:
            conn.execute(f'INSERT INTO hotspot_data VALUES ({",".join("?" * 14)})',
                         (system, f'{ring} Ring', mineral, count, distance, 0, 0, 'test', ring_type,
                          100.0, reserve, None, None, favourite))
            conn.commit()

    def find(self, mineral='Platinum', **kwargs):
        rows, local_only = find_nearest(self.finder, mineral, 'Home', **kwargs)
        return [(row['systemName'], row['distance'], row['count']) for row in rows], local_only

    def spansh_range(self):
        return self.post.call_args.kwargs['json']['filters']['distance']['max']

    def test_one_ring_per_system_the_one_with_most_hotspots(self):
        self.local('A', '1 A', 10, 1)
        self.local('A', '2 A', 10, 3)
        self.local('B', '1 A', 20)
        self.local('C', '1 A', 30)
        self.local('D', '1 A', 40)
        self.assertEqual(self.find(), ([('A', '10.0', 3), ('B', '20.0', 1), ('C', '30.0', 1)], False))

    def test_only_pristine_rings_are_listed(self):
        for number, reserve in enumerate((None, '-', 'Major', 'Depleted'), 1):
            self.local(f'S{number}', '1 A', number, 5, reserve=reserve)
        self.local('Mixed', '1 A', 10, 5, reserve='Common')
        self.local('Mixed', '2 A', 10, 1)
        self.bodies = [body('Unknown', '1 A', 15, reserve=''), body('Low', '1 A', 16, reserve='Low'),
                       body('S', '1 A', 20)]
        self.assertEqual(self.find(), ([('Mixed', '10.0', 1), ('S', '20.0', 1)], False))
        # Systems that don't count must not shorten the Spansh search either
        self.assertEqual(self.spansh_range(), 200)
        self.assertEqual(self.post.call_args.kwargs['json']['filters']['reserve_level'], {'value': ['Pristine']})
        self.post.side_effect = requests.exceptions.Timeout()
        self.finder._last_spansh_call = 0
        self.assertEqual(self.find(), ([('Mixed', '10.0', 1)], True))

    def test_platinum_is_searched_in_metallic_rings_only(self):
        for mineral, expected in (('Platinum', ['C', 'D']), ('Painite', ['A', 'B', 'C'])):
            with self.subTest(mineral=mineral):
                self.local('A', '1 A', 5, 3, mineral=mineral, ring_type='Metal Rich')
                self.local('C', '1 A', 20, mineral=mineral)
                self.bodies = [body('B', '1 A', 10, 3, mineral=mineral, ring_type='Metal Rich'),
                               body('D', '1 A', 30, mineral=mineral)]
                rows, _ = self.find(mineral)
                self.assertEqual([system for system, *_ in rows], expected)
                self.assertEqual(self.post.call_args.kwargs['json']['filters'].get('rings'),
                                 [{'type': ['Metallic']}] if mineral == 'Platinum' else None)

    def test_spansh_is_asked_up_to_the_third_system_not_the_third_ring(self):
        for ring in ('1 A', '2 A', '3 A'):
            self.local('A', ring, 5)
        self.local('B', '1 A', 20)
        self.local('C', '1 A', 32.4)
        self.find()
        self.assertEqual(self.spansh_range(), 33)
        self.assertEqual(self.post.call_count, 1)

    def test_a_tie_on_a_whole_number_is_not_cut_off(self):
        for system, distance in (('A', 10), ('B', 20), ('C', 32)):
            self.local(system, '1 A', distance)
        self.find()
        self.assertEqual(self.spansh_range(), 33)

    def test_fewer_than_three_local_systems_ask_the_full_range(self):
        self.local('A', '1 A', 10)
        self.local('A', '2 A', 10)
        self.local('B', '1 A', 20)
        self.local('Too Far', '1 A', 201)
        self.bodies = [body('S', '1 A', 150.04), body('Beyond', '1 A', 201)]
        rows, _ = self.find()
        self.assertEqual(self.spansh_range(), 200)
        self.assertEqual([r[0] for r in rows], ['A', 'B', 'S'])

    def test_a_closer_spansh_system_replaces_a_local_one(self):
        for system, distance in (('A', 10), ('B', 20), ('C', 30)):
            self.local(system, '1 A', distance)
        self.bodies = [body('Closer', '1 A', 15.2)]
        rows, _ = self.find()
        self.assertEqual([r[0] for r in rows], ['A', 'Closer', 'B'])

    def test_the_same_ring_from_both_appears_once_with_the_spansh_reserve_and_ring_type(self):
        self.local('A', '1 A', 10, 2, mineral='Painite', reserve=None, ring_type=None)
        self.bodies = [body('A', '1 A', 10, 5, mineral='Painite', reserve='Pristine')]
        rows, _ = find_nearest(self.finder, 'Painite', 'Home')
        self.assertEqual([(r['count'], r['source']) for r in rows], [(2, 'Local')])
        self.assertEqual(rows[0]['reserve'], translate_reserve_level('Pristine'))
        self.assertEqual(rows[0]['ring_type'], translate_ring_type('Metallic'))

    def test_a_richer_spansh_ring_wins_within_a_system(self):
        self.local('A', '1 A', 10, 1)
        self.bodies = [body('A', '2 A', 10, 3)]
        self.assertEqual(self.find()[0], [('A', '10.0', 3)])

    def test_void_opals_use_the_spansh_spelling(self):
        self.bodies = [body('S', '1 A', 5, 2, mineral='Void Opal')]
        self.assertEqual(self.find('Void Opals')[0], [('S', '5.0', 2)])

    def test_the_result_count_is_an_argument(self):
        for number in range(1, 7):
            self.local(f'S{number}', '1 A', number)
        self.assertEqual(len(self.find(count=5)[0]), 5)
        self.assertEqual(self.spansh_range(), 6)

    def test_a_given_position_is_used_for_an_unknown_system(self):
        self.local('A', '1 A', 110)
        rows, _ = find_nearest(self.finder, 'Platinum', 'Uncharted', coords={'x': 100, 'y': 0, 'z': 0})
        self.assertEqual([(r['systemName'], r['distance']) for r in rows], [('A', '10.0')])
        self.finder._get_system_coords_from_edsm.assert_not_called()

    def test_spansh_failure_shows_local_results_marked_local_only(self):
        self.local('A', '1 A', 10)
        for error in (requests.exceptions.Timeout(), requests.exceptions.ConnectionError(), ValueError()):
            self.post.side_effect = error
            self.finder._last_spansh_call = 0
            with self.subTest(error=type(error).__name__):
                self.assertEqual(self.find(), ([('A', '10.0', 1)], True))
        self.finder.status_var.set.assert_not_called()

    def test_hotspots_searches_still_report_failures_on_the_result_line(self):
        self.post.side_effect = requests.exceptions.Timeout()
        self.finder._search_spansh_with_filters('Home', 'All', 'Platinum', 50, 10, None)
        self.assertEqual(self.finder.status_var.set.call_count, 2)
        self.assertEqual(self.post.call_args.kwargs['timeout'], 30)
        self.assertNotIn('reserve_level', self.post.call_args.kwargs['json']['filters'])

    def test_earlier_favourites_or_mined_only_search_has_no_effect_and_is_kept(self):
        self.local('Plain', '1 A', 10)
        self.local('Favourite', '1 A', 50, favourite=1)
        for favourites, mined in ((True, None), (False, []), (False, ['Favourite'])):
            self.finder._favourites_search, self.finder._mined_search_systems = favourites, mined
            self.finder._last_spansh_call = 0
            with self.subTest(favourites=favourites, mined=mined):
                self.assertEqual([r[0] for r in self.find()[0]], ['Plain', 'Favourite'])
                self.assertEqual((self.finder._favourites_search, self.finder._mined_search_systems),
                                 (favourites, mined))
        self.finder.status_var.set.assert_not_called()
        self.assertEqual(self.finder.results_tree.method_calls, [])


def row(system, distance, ring='1 A Ring', count=2, **extra):
    return {'systemName': system, 'distance': f'{distance:.1f}', 'ring': ring, 'count': count, **extra}


class ViewFinder(nearest_view.NearestMixin, BestMiningMixin, ColumnVisibilityMixin):
    """The real view in a hidden window, without the rest of the tab."""

    def __init__(self, root):
        self.parent = Mock()
        self.parent.after.side_effect = lambda delay, callback, *args: callback(*args)
        self.db_ready = True
        self.system_var = tk.StringVar(root, 'Ref')
        self.status_var = Mock()
        self.results_tree = Mock()
        self.main_app = Mock(current_system_coords=(1, 2, 3))
        self.main_app.get_current_system.return_value = 'Here'
        self.main_app.toggle_vars = {'Voice Feedback': tk.IntVar(root, 1)}
        self.main_app.route_tab.plot_to_system.return_value = None
        self.prospector_panel = Mock(main_app=self.main_app)
        self._results_header = ttk.Frame(root)
        self._lookup_system_coords = Mock(return_value={'x': 0, 'y': 0, 'z': 0})
        self._saved_system_spelling = lambda name: name
        self._format_material_for_display = lambda name: name
        self._rf_button = lambda parent, **options: tk.Button(parent, text=options['text'], command=options['command'])
        self._view_button_style = dict
        self._show_results_view = Mock()

    @staticmethod
    def _ring_location_display(system, ring):
        return ring.removeprefix(system).strip()


class NearestViewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        config_file = Path(folder.name) / 'config.json'
        config_file.write_text('{}', encoding='utf-8')
        self.say = Mock()
        self.found = {'Platinum': ([row('A', 5, ring_type='No data'),
                                    row('B', 32.4, 'B 2 A Ring', 1, ls_distance=1234.5, ring_type='Metallic'),
                                    row('C', 40)], False)}
        self.searches = []  # workers started, run by finish()
        for patcher in (patch.multiple(config, CONFIG_FILE=str(config_file), _cached_config={}, _cache_dirty=False,
                                       _last_load_time=0),
                        patch.object(voice_replies.announcer, 'say', self.say),
                        patch.object(nearest_view.threading, 'Thread', self.thread),
                        patch.object(nearest_view, 'find_nearest', side_effect=self.search)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.finder = ViewFinder(self.root)
        self.finder._build_nearest_view(self.root, '#000000', '#000000', '#ffffff')
        self.overlay = self.finder.main_app.text_overlay.show_message

    def thread(self, target, args, daemon):
        self.assertTrue(daemon)
        return SimpleNamespace(start=lambda: self.searches.append(lambda: target(*args)))

    def search(self, finder, mineral, system, **kwargs):
        self.searched = (mineral, system, kwargs['coords'])
        found = self.found.get(mineral, ([], False))
        if isinstance(found, Exception):
            raise found
        return found

    def finish(self):
        self.searches.pop(0)()

    def voice_search(self, mineral='PLATINUM'):
        self.finder._nearest_voice_search(mineral)
        self.finish()
        self.say.reset_mock()
        self.overlay.reset_mock()

    def table(self):
        tree = self.finder._nearest_tree
        return [tree.item(item, 'values') for item in tree.get_children()]

    def test_a_voice_search_fills_the_view_and_replies_without_system_names(self):
        self.finder._nearest_voice_search('PLATINUM')
        self.assertEqual(self.say.call_args.args, (t('ring_finder.nearest_searching').format(mineral='Platinum'),))
        self.finish()
        self.assertEqual(self.searched, ('Platinum', 'Here', {'x': 1, 'y': 2, 'z': 3}))
        self.assertEqual([r[:6] for r in self.table()],
                         [('1', 'A', '5.0', '1 A Ring', '-', '2'), ('2', 'B', '32.4', '2 A Ring', 'Metallic', '1'),
                          ('3', 'C', '40.0', '1 A Ring', '-', '2')])
        self.assertEqual(self.table()[1][7], '1,234')
        speech = self.say.call_args.args[0]
        self.assertIn('Option 1, 5 light years, 2 hotspots.', speech)
        self.assertIn('Option 2, 32 light years, Metallic ring, 1 hotspot.', speech)
        self.assertNotIn('B', speech)
        lines = self.overlay.call_args.args[0].split('\n')
        self.assertEqual(len(lines), 4)
        self.assertIn('B  32.4 LY  2 A Ring  Metallic  1 hotspot', lines[2])
        # The overlay follows the normal display time and hide rules
        self.assertEqual(self.overlay.call_args.kwargs, {'wrap_width': 1300})

    def test_a_voice_search_opens_the_view_and_leaves_hotspots_alone(self):
        with self.assertLogs('ring_finder', 'WARNING'):
            self.finder._nearest_voice_search('UNOBTAINIUM')
        self.finder.main_app.switch_to_tab.assert_not_called()
        self.finder._show_results_view.assert_not_called()

        self.voice_search()
        self.finder._nearest_voice_repeat()
        self.finder._nearest_voice_plot(1, in_game=True)
        self.finder.main_app.switch_to_tab.assert_called_once_with('hotspots_finder')
        self.finder._show_results_view.assert_called_once_with('nearest')
        self.finder.status_var.set.assert_not_called()
        self.assertEqual(self.finder.results_tree.method_calls, [])
        self.assertEqual(self.finder.system_var.get(), 'Ref')

    def test_a_search_in_the_app_uses_the_reference_system_and_stays_silent(self):
        self.finder._nearest_mineral_var.set('Platinum')
        self.finder._nearest_on_search()
        self.assertEqual(len(self.searches), 1)
        self.finish()
        self.assertEqual(self.searched, ('Platinum', 'Ref', {'x': 0, 'y': 0, 'z': 0}))
        self.assertEqual(len(self.table()), 3)
        self.assertIn('Ref', self.finder._nearest_result_label.cget('text'))
        self.say.assert_not_called()
        self.overlay.assert_not_called()

    def test_minerals(self):
        self.assertEqual(len(nearest_view.NEAREST_MINERALS), 13)
        for spoken, mineral in (('LTD', 'Low Temperature Diamonds'), ('VOID OPALS', 'Void Opals')):
            self.voice_search(spoken)
            self.assertEqual(self.searched[0], mineral)
        with self.assertLogs('ring_finder', 'WARNING'):
            self.finder._nearest_voice_search('{CMDSEGMENT')
        self.assertEqual(self.searches, [])

    def test_voice_feedback_off_silences_only_these_replies(self):
        self.finder.main_app.toggle_vars['Voice Feedback'].set(0)
        self.finder._nearest_voice_search('PLATINUM')
        self.finish()
        self.assertEqual(self.overlay.call_count, 2)
        self.say.assert_not_called()
        voice_replies.announcer.say('Prospector Reports: Platinum')
        self.say.assert_called_once()

    def test_an_old_search_finishing_late_is_dropped(self):
        self.finder._nearest_voice_search('PAINITE')
        self.finder._nearest_voice_search('PLATINUM')
        old = self.searches.pop(0)
        self.finish()
        self.say.reset_mock()
        self.overlay.reset_mock()
        old()
        self.assertEqual(len(self.table()), 3)
        self.say.assert_not_called()
        self.overlay.assert_not_called()

    def test_plotting_an_option(self):
        self.voice_search()
        self.finder._nearest_voice_plot(2, in_game=True)
        route = self.finder.main_app.route_tab
        self.assertEqual(route.plot_in_game.call_args.args, ('B',))
        self.say.assert_not_called()
        # The reply waits until VoiceAttack has the command; otherwise only the reason is given
        route.plot_in_game.call_args.kwargs['on_sent']()
        text = t('route.voice_plotting').format(option=2)
        self.say.assert_called_once_with(text)
        self.assertEqual(self.overlay.call_args.args, (f'{text}: B',))
        route.plot_in_game.call_args.kwargs['notify']('reason')
        self.assertEqual(self.say.call_args.args, ('reason',))

        self.say.reset_mock()
        self.finder._nearest_voice_plot(3, in_game=False)
        route.plot_to_system.assert_called_once_with('C', source_view='nearest')
        text = t('route.voice_planning').format(option=3)
        self.say.assert_called_once_with(text)
        self.assertEqual(self.overlay.call_args.args, (f'{text}: C',))

        self.say.reset_mock()
        route.plot_to_system.return_value = 'busy'
        self.finder._nearest_voice_plot(3, in_game=False)
        self.say.assert_called_once_with('busy')

    def test_option_numbers_follow_the_last_search_started(self):
        self.finder.main_app.sell_options_latest = True
        self.finder._nearest_voice_search('PLATINUM')
        self.assertFalse(self.finder.main_app.sell_options_latest)
        # A cargo search started meanwhile takes over, so this one fills the table without a word
        self.finder.main_app.sell_options_latest = True
        self.say.reset_mock()
        self.finish()
        self.assertEqual(len(self.table()), 3)
        self.say.assert_not_called()

    def test_options_that_cannot_be_plotted_get_a_reply(self):
        reply = lambda: self.say.call_args.args[0]
        self.finder._nearest_voice_plot(1, in_game=True)
        self.assertEqual(reply(), t('ring_finder.nearest_no_results_yet'))
        self.voice_search()
        for option in (0, 4, 5):
            self.finder._nearest_voice_plot(option, in_game=True)
            self.assertEqual(reply(), t('ring_finder.nearest_not_listed').format(option=option, last=3))
        self.finder._nearest_voice_search('PAINITE')
        self.assertEqual(self.table(), [])
        self.finder._nearest_voice_plot(1, in_game=False)
        self.assertEqual(reply(), t('ring_finder.nearest_still_searching'))
        self.finish()
        self.finder._nearest_voice_plot(1, in_game=True)
        self.assertEqual(reply(), t('ring_finder.nearest_none').format(mineral='Painite', distance=200))
        self.assertEqual(self.finder.main_app.route_tab.method_calls, [])

    def test_repeat(self):
        self.finder._nearest_voice_repeat()
        self.assertEqual(self.say.call_args.args[0], t('ring_finder.nearest_no_results_yet'))
        self.voice_search()
        self.finder._nearest_voice_repeat()
        self.assertIn('Option 3', self.say.call_args.args[0])
        self.assertIn('A', self.overlay.call_args.args[0])

    def test_an_unknown_system_or_a_failure_clears_the_old_list_and_says_why(self):
        self.voice_search()
        self.finder.main_app.get_current_system.return_value = None
        self.finder._nearest_voice_search('PLATINUM')
        self.assertEqual(self.say.call_args.args[0], t('ring_finder.nearest_no_current_system'))
        self.assertEqual((self.table(), self.searches, self.finder._nearest.searching), ([], [], False))

        self.finder.main_app.get_current_system.return_value = 'Uncharted'
        self.finder.main_app.current_system_coords = None
        self.finder._lookup_system_coords.return_value = None
        self.finder._nearest_voice_search('PLATINUM')
        self.finish()
        self.assertEqual(self.say.call_args.args[0], t('ring_finder.nearest_no_position'))

        self.finder._lookup_system_coords.return_value = {'x': 0, 'y': 0, 'z': 0}
        self.found['Platinum'] = ValueError('broken')
        with self.assertLogs('ring_finder', 'ERROR'):
            self.finder._nearest_voice_search('PLATINUM')
            self.finish()
        self.assertEqual(self.say.call_args.args[0], t('ring_finder.nearest_failed'))
        self.assertFalse(self.finder._nearest.searching)

    def test_local_only_is_said_and_shown(self):
        note = t('ring_finder.nearest_local_only')
        for rows in ([row('A', 5)], []):
            self.found['Platinum'] = (rows, True)
            self.finder._nearest_voice_search('PLATINUM')
            self.finish()
            self.assertIn(note, self.say.call_args.args[0])
            self.assertIn(note, self.overlay.call_args.args[0])
        self.assertIn(note, self.finder._nearest_overlay_label.cget('text'))

    def test_the_option_number_stays_with_its_row_when_sorted(self):
        self.voice_search()
        self.finder._nearest_sorter.sort_by('Dist')
        self.finder._nearest_sorter.sort_by('Dist')
        self.assertEqual([(r[0], r[1]) for r in self.table()], [('3', 'C'), ('2', 'B'), ('1', 'A')])
        self.finder._nearest_voice_plot(1, in_game=True)
        self.assertEqual(self.finder.main_app.route_tab.plot_in_game.call_args.args, ('A',))


class NearestResultsTests(unittest.TestCase):
    def test_an_old_search_finishing_late_changes_nothing(self):
        results = NearestResults()
        old = results.start()
        new = results.start()
        self.assertTrue(results.finish(new, ['new'], False))
        self.assertFalse(results.finish(old, ['old'], True))
        self.assertEqual((results.rows, results.local_only, results.searching), (['new'], False, False))

    def test_a_new_search_clears_the_old_list_at_once(self):
        results = NearestResults()
        results.finish(results.start(), ['a'], True)
        results.start()
        self.assertEqual((results.rows, results.local_only), ([], False))

    def test_option_numbers(self):
        results = NearestResults()
        self.assertEqual(results.option(1), (None, 'no_results'))
        number = results.start()
        self.assertEqual(results.option(1), (None, 'searching'))
        results.finish(number, ['a', 'b', 'c'], False)
        self.assertEqual(results.option(1), ('a', None))
        self.assertEqual(results.option(3), ('c', None))
        for option in (0, 4, 5):
            self.assertEqual(results.option(option), (None, 'not_listed'))
        results.finish(results.start(), [], False)
        self.assertEqual(results.option(1), (None, 'no_results'))


if __name__ == '__main__':
    unittest.main()
