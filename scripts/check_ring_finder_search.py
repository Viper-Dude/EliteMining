import ast
from contextlib import closing
import gc
import logging
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
from types import ModuleType, SimpleNamespace
from typing import Dict, List, Optional
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]


def load_methods(filename, class_name, names):
    source = (ROOT / filename).read_text(encoding='utf-8-sig')
    tree = ast.parse(source)
    original = next(node for node in tree.body
                    if isinstance(node, ast.ClassDef) and node.name == class_name)
    methods = [node for node in original.body
               if isinstance(node, ast.FunctionDef) and node.name in names]
    # Exercise the real methods without starting the app or opening its databases.
    cls = ast.ClassDef(name=class_name, bases=[], keywords=[], body=methods, decorator_list=[])
    module = ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[]))
    namespace = dict(List=List, Dict=Dict, Optional=Optional, math=math, re=re, t=lambda key: key)
    exec(compile(module, filename, 'exec'), namespace)
    return namespace[class_name]


Finder = type('RingFinder', (
    load_methods('app/ring_finder.py', 'RingFinder', {
        '_insert_row_batch', '_sort_column', '_update_results', '_powerplay_display', '_searched_mineral_rank',
        '_results_stripe_group', '_ring_location_display',
    }),
    load_methods('app/ring_finder_search.py', 'RingFinderSearchMixin', {
        '_limit_results_by_unique_rings', '_combine_mineral_results', '_impossible_mineral_search', '_ring_filter_values',
        'search_hotspots', '_can_search_minerals', '_spansh_mineral_limit_notice',
        '_run_search_callback', '_complete_search',
        '_search_worker', '_apply_powerplay_filter', '_hotspot_missing_metadata', '_start_edsm_metadata_fill',
        '_edsm_metadata_worker', '_read_filled_ring_metadata', '_apply_edsm_metadata',
        '_start_pp_backfill', '_pp_backfill_worker', '_apply_pp_backfill', '_get_hotspots',
        '_get_user_database_hotspots', '_local_systems_in_range', '_get_galaxy_coords_batch',
        '_calculate_distance', '_get_system_coords_from_galaxy_db', '_material_matches',
    }),
), {})
EDSM_GLOBALS = Finder._start_edsm_metadata_fill.__globals__
EDSM_GLOBALS.update(log=logging.getLogger('edsm-fill-test'),
                    translate_ring_type=lambda value: f'{value} (translated)',
                    translate_reserve_level=lambda value: value)
Database = load_methods('app/user_database.py', 'UserDatabase', {'_normalize_body_name'})
Saves = type('RingFinder', (load_methods('app/ring_finder.py', 'RingFinder', {'_save_filter_settings'}),
                             load_methods('app/ring_finder_auto.py', 'RingFinderAutoMixin', {'_save_auto_search_state'})), {})


class Parent:
    def __init__(self):
        self.pending = []

    def winfo_exists(self):
        return True

    def after(self, delay, callback, *args):
        self.pending.append((callback, args))

    def flush(self):
        while self.pending:
            callback, args = self.pending.pop(0)
            callback(*args)


class Tree:
    def __init__(self):
        self.rows = {}
        self.tags = {}
        self.order = []
        self.sequence = 0

    def get_children(self, *args):
        return tuple(self.order)

    def insert(self, parent, where, values, tags):
        self.sequence += 1
        key = str(self.sequence)
        self.rows[key] = values
        self.tags[key] = tags
        self.order.append(key)
        return key

    def delete(self, key):
        del self.rows[key]
        self.order.remove(key)

    def set(self, key, column, value=None):
        if value is None:
            return self.rows[key][column]
        self.rows[key][column] = value

    def exists(self, key):
        return key in self.rows

    def move(self, key, parent, index):
        self.order.remove(key)
        self.order.insert(index, key)


def variable(value):
    return SimpleNamespace(get=lambda: value)


def row(system='Sol', body='1 A Ring', **values):
    return dict(systemName=system, bodyName=body, distance='1.0', **values)


class RingMineralChoicesTests(unittest.TestCase):
    def test_switching_ring_type_keeps_only_compatible_checked_minerals(self):
        import tkinter as tk
        with patch.object(sys, 'path', [str(ROOT / 'app')] + sys.path):
            from ring_finder import RingFinder
            from ui.checkbox_dropdown import CheckboxDropdown

        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        labels = ('Benitoit', 'Monazit', 'Platin', 'Tritium')
        picker = CheckboxDropdown(root, {label: label for label in labels}, 'Alle',
                                  'dark_gray', 1, width=16, allow_clear=True)
        finder = RingFinder.__new__(RingFinder)
        finder.specific_material_combo = picker
        finder._hotspot_minerals = labels
        names = {'Benitoit': 'Benitoite', 'Monazit': 'Monazite', 'Platin': 'Platinum'}
        finder._to_english = lambda label: names.get(label, label)
        finder.material_combo = CheckboxDropdown(root, {'Metallic': 'Metallisch', 'Icy': 'Eisig', 'Rocky': 'Felsig'},
                                                 'Alle', 'dark_gray', 1, width=15, allow_clear=True)
        finder.material_combo.set_selected(['Metallic', 'Rocky'])
        finder._on_minerals_changed = Mock()

        picker.set_selected(['Tritium', 'Platin', 'Monazit'])
        finder._refresh_mineral_choices()
        self.assertEqual(picker.cget('values'), ('Benitoit', 'Monazit', 'Platin'))
        self.assertEqual(picker.selected(), ['Platin', 'Monazit'])

        finder.material_combo.set_selected(['Icy'])
        finder._refresh_mineral_choices()
        self.assertEqual(picker.cget('values'), ('Tritium',))
        self.assertEqual(picker.get(), 'Alle')
        finder.material_combo.set_selected([])
        finder._refresh_mineral_choices()
        self.assertEqual(picker.cget('values'), labels)
        self.assertEqual(picker.selected(), [])

    def test_dropdown_keeps_the_first_two_selections_when_a_third_is_blocked(self):
        import tkinter as tk
        with patch.object(sys, 'path', [str(ROOT / 'app')] + sys.path):
            from ui.checkbox_dropdown import CheckboxDropdown

        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        labels = ('Monazite', 'Painite', 'Platinum')
        picker = CheckboxDropdown(root, {label: label for label in labels}, 'All',
                                  'dark_gray', 1, width=16, allow_add=lambda count: count <= 2)
        picker.set_selected(labels[:2])
        picker._checked['Platinum'].set(True)
        picker._choose('Platinum')
        self.assertEqual(picker.selected(), list(labels[:2]))
        self.assertFalse(picker._checked['Platinum'].get())


class RingFinderSearchTests(unittest.TestCase):
    def setUp(self):
        self.finder = Finder()
        self.finder.user_db = Mock()
        self.finder.user_db._normalize_body_name = Database()._normalize_body_name
        self.finder._search_generation = 1
        self.finder.parent = Parent()
        self.finder.results_tree = Tree()
        self.finder._result_row_hotspots = {}
        self.finder._finish_update_results = Mock()

    def test_ring_limit_keeps_both_sources_even_when_separated(self):
        rows = [row(source='Local'), row(body='2 A Ring'),
                row(body='Sol 1 A Ring', source='Spansh')]
        self.assertEqual(self.finder._limit_results_by_unique_rings(rows, 1),
                         [rows[0], rows[2]])

    def test_ring_limit_preserves_parent_body_designations(self):
        rows = [row(body='2 a A Ring'), row(body='2 A A Ring')]
        self.assertEqual(self.finder._limit_results_by_unique_rings(rows, 2), rows)

    def test_unlimited_results(self):
        rows = [row(), row(body='2 A Ring')]
        self.assertEqual(self.finder._limit_results_by_unique_rings(rows, None), rows)

    def test_same_system_keeps_both_minerals_rings_and_drops_one_mineral_systems(self):
        plat = row('Both', '1 A Ring', type='Plat')
        pain = row('Both', 'Both 2 A Ring', type='Pain', source='Spansh')
        only_plat = row('Plat Only', '1 A Ring', type='Plat')
        only_pain = row('Pain Only', '1 A Ring', type='Pain')
        self.assertEqual(self.finder._combine_mineral_results([[plat, only_plat], [pain, only_pain]], False),
                         [plat, pain])

    def test_ring_with_both_minerals_is_listed_once(self):
        a = row('Sol', '1 A Ring', type='Plat (1), Pain (1)')
        b = row('Sol', 'Sol 1 A Ring', type='Pain (1), Plat (1)')
        self.assertEqual(self.finder._combine_mineral_results([[a], [b]], False), [a])

    def test_same_ring_needs_both_minerals_on_one_ring(self):
        both = row('Sol', '1 A Ring', type='Plat')
        apart = row('Sol', '2 A Ring', type='Plat')
        b = [row('Sol', 'Sol 1 A Ring'), row('Sol', '3 A Ring')]
        self.assertEqual(self.finder._combine_mineral_results([[both, apart], b], True), [both])

    def test_three_minerals_must_share_the_selected_location(self):
        shared = row('Shared', '1 A Ring')
        first = row('Split', '1 A Ring')
        second = row('Split', '2 A Ring')
        third = row('Split', '3 A Ring')
        incomplete = row('Partial', '1 A Ring')
        results = [[shared, first, incomplete], [dict(shared), second, incomplete], [dict(shared), third]]
        self.assertEqual(self.finder._combine_mineral_results(results, False), [shared, first, second, third])
        self.assertEqual(self.finder._combine_mineral_results(results, True), [shared])

    def test_ring_found_by_different_sources_keeps_each_version(self):
        local = row('Sol', '1 A Ring', source='Local')
        spansh = row('Sol', 'Sol 1 A Ring', source='Spansh')
        for same_ring in (False, True):
            with self.subTest(same_ring=same_ring):
                self.assertEqual(self.finder._combine_mineral_results([[spansh], [local, dict(spansh)]], same_ring),
                                 [local, spansh])

    def test_two_mineral_search_applies_reserve_before_combining(self):
        f = self.finder
        f.db_ready = True
        f.systems_data = {}
        f._is_all_minerals = Mock(return_value=False)
        f._update_results = Mock()
        f._reset_search_button = Mock()
        found = {'Platinum': [dict(row('Sol', '1 A Ring'), reserve='Pristine')],
                 'Painite': [dict(row('Sol', '2 A Ring'), reserve='Major')]}
        f._get_hotspots = Mock(side_effect=lambda ref, rt, mineral, *a, **kw: found[mineral])
        f._search_worker('Sol', 'Metallic', 'Platinum', True, 50, dict(x=0, y=0, z=0), 10,
                         search_generation=1, use_spansh_pp=False, additional_minerals=['Painite'],
                         reserve_filter='Pristine')
        f.parent.flush()
        # Painite's ring is Major, so Sol has no Painite left and nothing combines
        self.assertEqual(f._update_results.call_args[0][0], [])

    def test_combined_rows_are_sorted_closest_first(self):
        far = dict(row('Far', '1 A Ring'), distance='20.0')
        near = dict(row('Near', '1 A Ring'), distance=3.5)
        far_b = dict(row('Far', '2 A Ring'), distance='20.0')
        near_b = dict(row('Near', '2 A Ring'), distance=3.5)
        self.assertEqual(self.finder._combine_mineral_results([[far, near], [far_b, near_b]], False),
                         [near, near_b, far, far_b])

    def test_impossible_two_mineral_searches_explain_why(self):
        f = self.finder
        f.MINING_METHOD_BY_RING = {'Alexandrite': {'Icy': 'core', 'Rocky': 'core'},
                                   'Painite': {'Metallic': 'both', 'Metal Rich': 'core'}}
        check = lambda ring, same_ring, first='Alexandrite', second='Painite': f._impossible_mineral_search(
            ring, ring, [first, second], [first, second], same_ring)
        for same_ring in (False, True):
            self.assertEqual(check('Metallic', same_ring), 'ring_finder.mineral_not_in_ring_type')
            self.assertEqual(check('Icy', same_ring), 'ring_finder.mineral_not_in_ring_type')
        self.assertEqual(check('All', True), 'ring_finder.minerals_never_same_ring')
        self.assertIsNone(check('All', False))
        self.assertIsNone(check('Icy', True, second='Unknown Mineral'))

    def test_three_minerals_need_a_common_ring_type(self):
        f = self.finder
        f.MINING_METHOD_BY_RING = {
            'One': {'Icy': 'core', 'Rocky': 'core'},
            'Two': {'Rocky': 'core', 'Metallic': 'core'},
            'Three': {'Icy': 'core', 'Metallic': 'core'},
        }
        minerals = list(f.MINING_METHOD_BY_RING)
        self.assertEqual(f._impossible_mineral_search('All', 'All', minerals, minerals, True),
                         'ring_finder.minerals_never_same_ring')
        self.assertIsNone(f._impossible_mineral_search('All', 'All', minerals, minerals, False))

    def test_multiple_ring_types_can_match_in_one_system_but_not_one_ring(self):
        f = self.finder
        f.MINING_METHOD_BY_RING = {'Tritium': {'Icy': 'laser'}, 'Platinum': {'Metallic': 'laser'}}
        rings = ('Icy', 'Metallic')
        minerals = ['Tritium', 'Platinum']
        self.assertIsNone(f._impossible_mineral_search(rings, 'Icy, Metallic', minerals, minerals, False))
        self.assertEqual(f._impossible_mineral_search(rings, 'Icy, Metallic', minerals, minerals, True),
                         'ring_finder.minerals_never_same_ring')

    def test_searched_minerals_lead_the_hotspots_list_in_search_order(self):
        short = {'Alexandrite': 'Alex', 'Low Temperature Diamonds': 'LTD', 'Grandidierite': 'Gran'}
        self.finder._abbreviate_material_for_display = lambda text: short.get(text, text)
        searched = ['Grandidierite', 'Low Temperature Diamonds']
        for names in (['Alex', 'LTD', 'Gran'], ['Alexandrite', 'Low Temperature Diamonds', 'Grandidierite']):
            with self.subTest(names=names):
                self.assertEqual(sorted(names, key=lambda n: self.finder._searched_mineral_rank(n, searched)),
                                 [names[2], names[1], names[0]])

    def test_same_system_lists_rings_by_number_and_keeps_the_system_together(self):
        both_a = dict(row('Sys', '9 A Ring'), distance=10.1, ls_distance=900)
        ten = dict(row('Sys', '10 A Ring'), distance=10.0, ls_distance='2,000')
        star_b = dict(row('Sys', 'B 2 A Ring'), distance=10.1, ls_distance=50)
        second = dict(row('Sys', '2 B Ring'), distance=10.0, ls_distance=10)
        both_b = row('Sys', 'Sys 9 A Ring')
        other = dict(row('Other', '1 A Ring'), distance=10.05)
        other_b = dict(row('Other', '2 A Ring'), distance=10.05)
        expected = [second, both_a, ten, star_b, other, other_b]
        self.assertEqual(
            self.finder._combine_mineral_results([[ten, both_a, star_b, other], [second, both_b, other_b]], False),
            expected)
        self.assertEqual([r['pair_order'] for r in expected], list(range(6)))

    def test_local_search_queries_three_minerals_without_reused_spansh_rows(self):
        f = self.finder
        f.db_ready = True
        f.systems_data = {}
        f._is_all_minerals = Mock(return_value=False)
        f._update_results = Mock()
        f._reset_search_button = Mock()
        found = {'Platinum': [row('Sol', '1 A Ring', count=1), row('Sol', '3 A Ring', count=3)],
                 'Painite': [row('Sol', '2 A Ring', count=3)],
                 'Monazite': [row('Sol', '4 A Ring', count=2)]}
        f._get_hotspots = Mock(side_effect=lambda ref, rt, mineral, *a, **kw: found[mineral])
        f._search_worker('Sol', 'Metallic', 'Platinum', True, 50, dict(x=0, y=0, z=0), 10, min_hotspots=2,
                         data_source='database', search_generation=1, use_spansh_pp=False, cached_spansh=['old'],
                         additional_minerals=['Painite', 'Monazite'], same_ring=False)
        f.parent.flush()
        self.assertEqual([c.args[1:3] for c in f._get_hotspots.call_args_list],
                         [('Metallic', 'Platinum'), ('Metallic', 'Painite'), ('Metallic', 'Monazite')])
        for call in f._get_hotspots.call_args_list:
            self.assertNotIn('cached_spansh', call.kwargs)
            self.assertNotIn('spansh_fetched', call.kwargs)
        shown, = f._update_results.call_args[0]
        self.assertEqual([h['bodyName'] for h in shown], ['2 A Ring', '3 A Ring', '4 A Ring'])

    def test_spansh_sources_reject_three_minerals_before_starting_or_fetching(self):
        f = self.finder
        f.specific_material_combo = SimpleNamespace(selected=lambda: ['Platinum', 'Painite', 'Monazite'])
        f.favourites_only_var = variable(False)
        f.mined_only_var = variable(False)
        f.status_var = Mock()
        f._save_filter_settings = Mock()
        f._lookup_system_coords = Mock()
        f._get_hotspots = Mock()
        f._reset_search_button = Mock()
        for source in ('spansh', 'both'):
            with self.subTest(source=source):
                f.data_source_var = variable(source)
                f.search_hotspots()
                f._save_filter_settings.assert_not_called()
                f.status_var.set.assert_called_with('ring_finder.spansh_mineral_limit')
                self.assertTrue(f._can_search_minerals(2))
                self.assertTrue(f._can_search_minerals(3, force_database=True))
                f._search_worker('Sol', 'Metallic', 'Platinum', True, 50, None, 10,
                                 search_generation=1, data_source=source,
                                 additional_minerals=['Painite', 'Monazite'])
                f.parent.flush()
                f._lookup_system_coords.assert_not_called()
                f._get_hotspots.assert_not_called()

    def test_powerplay_matches_any_selected_state_and_combines_the_spansh_query(self):
        f = self.finder
        f.SPANSH_PP_STATES = ('Fortified', 'Stronghold')
        rows = [row(system) for system in ('Alpha', 'Bravo', 'Charlie', 'Delta')]
        cache = {'Alpha': {'power_state': 'Expansion'}, 'Delta': {'power_state': 'Unoccupied'}}
        remote = {'Bravo': {'power_state': 'Stronghold'}, 'Charlie': {'power_state': 'Fortified'}}
        api = Mock()
        api._batch_get_powerplay.return_value = cache.copy()
        api._fetch_spansh_powerplay_systems.return_value = remote
        api._spansh_pp_should_replace_cache.return_value = True
        module = SimpleNamespace(SystemFinderAPI=api)
        with patch.dict(sys.modules, {'system_finder_api': module}):
            result, enrichment = f._apply_powerplay_filter(
                rows, 'Any', ('Expansion', 'Stronghold', 'Fortified'), 'Sol', 50)
        self.assertEqual(result, rows[:3])
        self.assertEqual(enrichment, remote)
        api._fetch_spansh_powerplay_systems.assert_called_once_with(
            'Sol', 50, 'Any', ('Fortified', 'Stronghold'), is_cancelled=None, all_pages=True)

    def test_old_completion_and_callbacks_cannot_change_new_search(self):
        f = self.finder
        f._update_results = Mock()
        callback = Mock()
        f.parent.after(0, f._complete_search, 1, [row()], 1)
        f.parent.after(0, f._run_search_callback, 1, callback)
        f._search_generation = 2
        f.parent.flush()
        f._update_results.assert_not_called()
        callback.assert_not_called()

    def test_stop_keeps_partial_results_until_another_search_starts(self):
        f = self.finder
        f._update_results = Mock()
        f._stopped_generation = 1
        f._search_generation = 2
        f._complete_search(1, [row()], 10)
        f._update_results.assert_called_once()
        f._update_results.reset_mock()
        f._search_generation = 3
        f._complete_search(1, [row()], 10)
        f._update_results.assert_not_called()

    def test_results_show_without_waiting_for_edsm(self):
        f = self.finder
        f.db_ready = True
        f.systems_data = {}
        f._get_hotspots = Mock(return_value=[row(ls_distance=None)])
        f._is_all_minerals = Mock(return_value=True)
        f._update_results = Mock()
        f._reset_search_button = Mock()
        f.edsm = Mock()
        f._search_worker('Sol', 'All', 'All Minerals', False, 50,
                         dict(x=0, y=0, z=0), 10, search_generation=1, use_spansh_pp=False)
        f.parent.flush()
        f._update_results.assert_called_once()
        self.assertEqual(f.edsm.mock_calls, [])

    def test_results_show_without_waiting_for_powerplay(self):
        f = self.finder
        f.db_ready = True
        f.systems_data = {}
        f._get_hotspots = Mock(return_value=[row()])
        f._is_all_minerals = Mock(return_value=True)
        f._update_results = Mock()
        f._reset_search_button = Mock()
        module = ModuleType('system_finder_api')
        module.SystemFinderAPI = Mock()
        for use_spansh_pp, request in ((True, ('Sol', 50)), (False, None)):
            with self.subTest(use_spansh_pp=use_spansh_pp), patch.dict(sys.modules, system_finder_api=module):
                f._update_results.reset_mock()
                f._search_worker('Sol', 'All', 'All Minerals', False, 50,
                                 dict(x=0, y=0, z=0), 10, search_generation=1, use_spansh_pp=use_spansh_pp)
                f.parent.flush()
                f._update_results.assert_called_once()
                self.assertEqual(f._pp_backfill_request, request)
        self.assertEqual(module.SystemFinderAPI.mock_calls, [])

    def test_old_row_batches_stop_after_a_new_search_or_refresh(self):
        f = self.finder
        rows = [dict(values=(i,), tags=(), is_green=False) for i in range(30)]
        for newer_search in (True, False):
            with self.subTest(newer_search=newer_search):
                f.results_tree = Tree()
                f._results_generation = generation = (f._search_generation, object())
                f._insert_row_batch(rows, 0, 30, 'Sol', 'All', set(), generation=generation)
                self.assertEqual(len(f.results_tree.rows), 25)
                if newer_search:
                    f._search_generation += 1
                else:
                    f._results_generation = (f._search_generation, object())
                f.parent.flush()
                self.assertEqual(len(f.results_tree.rows), 25)
        f._finish_update_results.assert_not_called()

    def test_display_filters_before_limit_and_visit_lookup_only_once(self):
        f = self.finder
        db = f.user_db
        module = self.prepare_display()
        rows = [row('Visited', reserve='Pristine'), row('Wrong reserve', reserve='Low'),
                row('Wanted', reserve='Pristine'), row('Farther', reserve='Pristine')]
        with patch.dict(sys.modules, system_finder_api=module):
            f._update_results(rows)
            f.parent.flush()
        self.assertEqual([values[2] for values in f.results_tree.rows.values()], ['Wanted'])
        db.bulk_get_visit_counts.assert_called_once()
        self.assertEqual(len(f._search_cache), 4)
        self.assertEqual(f._finish_update_results.call_args[0][0], 1)
        db.bulk_get_visit_counts.assert_called_once()
        self.assertEqual(sorted(db.bulk_get_visit_counts.call_args[0][0]),
                         ['Farther', 'Visited', 'Wanted', 'Wrong reserve'])
        for name in ('bulk_get_ring_comments_for_rings', 'bulk_get_ring_density_for_rings'):
            getattr(db, name).assert_called_once_with(['Wanted'])

    def test_two_mineral_rows_keep_their_grouped_order(self):
        f = self.finder
        module = self.prepare_display()
        f.unvisited_only_var = variable(False)
        f._search_result_limit = None
        # Distances and LS would reorder these if the grouped order weren't kept
        rows = [dict(row('A', '9 A Ring', reserve='Pristine'), distance='2.0', ls_distance=900, pair_order=0),
                dict(row('A', '1 A Ring', reserve='Pristine'), distance='1.0', ls_distance=5, pair_order=1),
                dict(row('B', '1 A Ring', reserve='Pristine'), distance='3.0', pair_order=2),
                dict(row('C', '1 A Ring', reserve='Pristine'), distance='4.0', pair_order=3),
                dict(row('C', '2 A Ring', reserve='Pristine'), distance='4.0', pair_order=4)]
        with patch.dict(sys.modules, system_finder_api=module):
            f._update_results(rows)
            f.parent.flush()
        tree = f.results_tree
        self.assertEqual([(tree.rows[k][2], tree.rows[k][3]) for k in tree.order],
                         [('A', '9 A Ring'), ('A', '1 A Ring'), ('B', '1 A Ring'), ('C', '1 A Ring'), ('C', '2 A Ring')])

    def test_results_table_shades_two_mineral_rows_per_system(self):
        import tkinter as tk
        with patch.object(sys, 'path', [str(ROOT / 'app')] + sys.path):
            from ui.striped_treeview import StripedTreeview
            try:
                root = tk.Tk()
            except tk.TclError as e:
                self.skipTest(f'no display: {e}')
            root.withdraw()
            try:
                tree = StripedTreeview(root, columns=('System',), show='headings')
                rows = [('A', True), ('A', True), ('B', True), ('C', True), ('C', True), ('D', False), ('E', False)]
                hotspots = {}
                for system, paired in rows:
                    item = tree.insert('', 'end', values=(system,), tags=('evenrow',))
                    hotspots[item] = dict(systemName=system, **({'pair_order': 0} if paired else {}))
                self.finder._result_row_hotspots = hotspots
                tree.stripe_group = self.finder._results_stripe_group
                tree._stripe_rows()
                parity = [tree.item(i, 'tags')[0] for i in tree.get_children()]
            finally:
                root.destroy()
        # One shade per system for paired rows; plain rows keep per-row stripes
        self.assertEqual(parity, ['evenrow', 'evenrow', 'oddrow', 'evenrow', 'evenrow', 'oddrow', 'evenrow'])

    def prepare_display(self):
        f = self.finder
        db = f.user_db
        db.bulk_get_visit_counts.return_value = {'Visited': 2}
        for name in ('bulk_get_favourites_for_rings', 'bulk_get_ring_comments_for_rings',
                     'bulk_get_ring_density_for_rings', 'bulk_get_ring_last_mined',
                     'bulk_get_overlaps_for_rings', 'bulk_get_res_for_rings'):
            getattr(db, name).return_value = {}
        f.unvisited_only_var = variable(True)
        f.favourites_only_var = variable(False)
        f.mined_only_var = variable(False)
        f.reserve_var = variable('Pristine')
        f.material_combo = variable('All')
        f.system_var = variable('Sol')
        f._primary_mineral = lambda: 'All Minerals'
        f.specific_material_combo = SimpleNamespace(selected=list)
        f.data_source_var = variable('both')
        f.prospector_panel = None
        f._search_result_limit = 1
        f._to_english = lambda value: value
        f._is_all_minerals = lambda value: True
        for name in ('_sort_hotspots_display', '_abbreviate_material_for_display',
                     '_localize_hotspot_display'):
            setattr(f, name, lambda value: value)
        f._get_overlap_display = Mock(return_value='')
        f._get_res_display = Mock(return_value='')
        f._density_label = Mock(return_value='')
        f.systems_data = {}
        f._get_system_coords_from_galaxy_db = Mock(return_value=None)
        module = ModuleType('system_finder_api')
        module.SystemFinderAPI = SimpleNamespace(_batch_get_powerplay=lambda names: {})
        return module

    def test_visits_sort_numerically_in_both_directions(self):
        f = self.finder
        module = ModuleType('ui.sort_indicator')
        module.apply_sort_arrow = Mock()
        f.sort_reverse = {}
        for value in ('2', '10', '0', '1,000', ''):
            f.results_tree.insert('', 'end', {'Visits': value}, ())
        with patch.dict(sys.modules, {'ui.sort_indicator': module}):
            for reverse, expected in ((False, ['0', '2', '10', '1,000', '']),
                                      (True, ['1,000', '10', '2', '0', ''])):
                f._sort_column('Visits', reverse)
                self.assertEqual([f.results_tree.rows[key]['Visits']
                                  for key in f.results_tree.order], expected)


class SearchStateTests(unittest.TestCase):
    """Search state on the finder is written only for the current search."""

    def setUp(self):
        f = self.finder = Finder()
        f.parent = Parent()
        f._search_generation = 1
        f.db_ready = True
        f.systems_data = {}
        f._is_all_minerals = Mock(return_value=True)
        f._update_results = Mock()
        f._reset_search_button = Mock()
        f._spansh_pp_enrichment = {'Newer': 'newer entry'}
        f.current_system_coords = dict(x=9, y=9, z=9)
        f._cached_spansh_results = ['newer row']

        def get_hotspots(*args, spansh_fetched=None, **kwargs):
            spansh_fetched['spansh'] = ['old row']
            return [row('Old')]
        f._get_hotspots = Mock(side_effect=get_hotspots)

    def run_worker(self, newer_search_starts):
        f = self.finder

        def pp_filter(hotspots, *args, **kwargs):
            if newer_search_starts:
                f._search_generation = 2
            return hotspots, {'Old': 'old entry'}
        f._apply_powerplay_filter = Mock(side_effect=pp_filter)
        f._search_worker('Old', 'All', 'All Minerals', False, 50, dict(x=1, y=2, z=3), 10,
                         search_generation=1, pp_power='Some Power', use_spansh_pp=False)
        f.parent.flush()

    def test_old_search_finishing_late_cannot_change_a_newer_search(self):
        self.run_worker(newer_search_starts=True)
        f = self.finder
        f._update_results.assert_not_called()
        self.assertEqual(f._spansh_pp_enrichment, {'Newer': 'newer entry'})
        self.assertEqual(f.current_system_coords, dict(x=9, y=9, z=9))
        self.assertEqual(f._cached_spansh_results, ['newer row'])

    def test_current_search_keeps_its_powerplay_data_coords_and_spansh_rows(self):
        self.run_worker(newer_search_starts=False)
        f = self.finder
        f._update_results.assert_called_once()
        self.assertEqual(f._spansh_pp_enrichment, {'Old': 'old entry'})
        self.assertEqual(f.current_system_coords, dict(x=1, y=2, z=3))
        self.assertEqual(f._cached_spansh_results, ['old row'])
        self.assertEqual(f._get_hotspots.call_args.kwargs['reference_coords'], dict(x=1, y=2, z=3))

    def test_spansh_power_state_filter_uses_spansh_powerplay_list(self):
        f = self.finder
        f._apply_powerplay_filter = Mock(side_effect=lambda hotspots, *a, **k: (hotspots, {}))
        f._search_worker('Old', 'All', 'All Minerals', False, 50, dict(x=1, y=2, z=3), 10,
                         data_source='spansh', search_generation=1, pp_state='Fortified',
                         use_spansh_pp=False)
        f.parent.flush()
        self.assertTrue(f._apply_powerplay_filter.call_args.kwargs['use_spansh'])

    def test_search_without_powerplay_filter_clears_old_powerplay_data(self):
        f = self.finder
        f._search_worker('Old', 'All', 'All Minerals', False, 50, dict(x=1, y=2, z=3), 10,
                         search_generation=1, use_spansh_pp=False)
        f.parent.flush()
        self.assertEqual(f._spansh_pp_enrichment, {})

    def test_local_only_and_reused_spansh_rows_apply_to_one_search_only(self):
        f = Finder()
        f.current_system_coords = None
        f._search_user_database_first = Mock(return_value=[row(source='Local')])
        f._search_spansh_with_filters = Mock(return_value=[row(source='Spansh')])
        self.assertEqual(f._get_hotspots('Sol', 'All', 'All Minerals', False, 50, 10,
                                         data_source='spansh', force_database=True),
                         [row(source='Local')])
        f._search_spansh_with_filters.assert_not_called()
        fetched = {}
        self.assertEqual(f._get_hotspots('Sol', 'All', 'All Minerals', False, 50, 10,
                                         data_source='spansh', cached_spansh=[row(source='Saved')],
                                         spansh_fetched=fetched),
                         [row(source='Saved')])
        f._search_spansh_with_filters.assert_not_called()
        self.assertEqual(fetched, {})
        self.assertEqual(f._get_hotspots('Sol', 'All', 'All Minerals', False, 50, 10,
                                         data_source='spansh', reference_coords=dict(x=1, y=2, z=3),
                                         spansh_fetched=fetched),
                         [row(source='Spansh')])
        self.assertEqual(f._search_spansh_with_filters.call_args.args[5], dict(x=1, y=2, z=3))
        self.assertEqual(fetched, {'spansh': [row(source='Spansh')]})


class InlineThread:
    def __init__(self, target, args=(), daemon=None):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


class EdsmAfterDisplayTests(unittest.TestCase):
    def setUp(self):
        f = self.finder = Finder()
        f.parent = Parent()
        f.results_tree = Tree()
        f._search_generation = 1
        f._results_generation = self.generation = (1, object())
        f._result_row_hotspots = {}
        f.edsm = Mock()
        self.fill = f.edsm.fill_missing_metadata_for_systems_direct
        self.fill.return_value = {'materials_updated': 0, 'no_data_systems': []}

    def show(self, *hotspots):
        for hotspot in hotspots:
            values = {'LS': hotspot.get('ls', 'No data'), 'Ring Type': hotspot.get('ring_type') or 'No data'}
            key = self.finder.results_tree.insert('', 'end', values, ())
            self.finder._result_row_hotspots[key] = hotspot
        return list(self.finder._result_row_hotspots)

    def run_fill(self):
        with patch.dict(EDSM_GLOBALS, threading=SimpleNamespace(Thread=InlineThread)):
            self.finder._start_edsm_metadata_fill(self.generation)

    def queried(self):
        return self.fill.call_args[0][0]

    def use_filled_db(self, folder):
        path = os.path.join(folder, 'user.db')
        with closing(sqlite3.connect(path)) as conn:
            conn.execute('CREATE TABLE hotspot_data (system_name TEXT, body_name TEXT, ring_type TEXT, ls_distance REAL)')
            conn.executemany('INSERT INTO hotspot_data VALUES (?, ?, ?, ?)',
                             [('Sol', '1 A Ring', 'Icy', 1234.5), ('Sol', '2 A Ring', 'Metallic', 99.0)])
            conn.commit()
        self.finder.user_db = SimpleNamespace(db_path=path)
        self.fill.return_value = {'materials_updated': 3, 'no_data_systems': []}

    def test_only_shown_rows_missing_data_are_queried_closest_first(self):
        self.finder._edsm_no_data_systems = {'known miss'}
        self.show(row('Near', ring_type='Icy', ls_distance=None), row('Complete', ring_type='Icy', ls_distance=5),
                  row('Known Miss', ls_distance=None), row('Far', ring_type='No data', ls_distance=7),
                  row('Near', body='2 A Ring', ls_distance=None))
        self.run_fill()
        self.assertEqual(self.queried(), ['Near', 'Far'])

    def test_large_result_lists_query_at_most_30_systems(self):
        self.show(*[row(f'S{i}', ls_distance=None) for i in range(100)])
        self.run_fill()
        self.assertEqual(self.queried(), [f'S{i}' for i in range(30)])

    def test_complete_rows_start_no_lookup(self):
        self.show(row(ring_type='Icy', ls_distance=5))
        self.run_fill()
        self.fill.assert_not_called()

    def test_systems_without_edsm_data_are_not_asked_again(self):
        self.fill.return_value = {'materials_updated': 0, 'no_data_systems': ['Empty']}
        self.show(row('Empty', ls_distance=None), row('Timed out', ls_distance=None))
        self.run_fill()
        self.assertEqual(self.queried(), ['Empty', 'Timed out'])
        self.fill.return_value = {'materials_updated': 0, 'no_data_systems': []}
        self.run_fill()
        self.assertEqual(self.queried(), ['Timed out'])

    def test_lookup_is_cancelled_by_a_new_search_or_redraw(self):
        self.show(row(ls_distance=None))
        self.run_fill()
        is_cancelled = self.fill.call_args[1]['is_cancelled']
        self.assertFalse(is_cancelled())
        self.finder._results_generation = (1, object())
        self.assertTrue(is_cancelled())
        self.finder._results_generation = self.generation
        self.finder._search_generation = 2
        self.assertTrue(is_cancelled())

    def test_filled_values_update_the_shown_rows_in_place(self):
        missing = row('Sol', '1 A Ring', ring_type='No data', ls_distance=None, ls='No data')
        partial = row('Sol', 'Sol 2 A Ring', ring_type='Rocky', ls_distance=None, ls='No data')
        with tempfile.TemporaryDirectory() as folder:
            self.use_filled_db(folder)
            first, second = self.show(missing, partial)
            self.run_fill()
            self.finder.parent.flush()
        rows = self.finder.results_tree.rows
        self.assertEqual(rows[first], {'LS': '1,234', 'Ring Type': 'Icy (translated)'})
        self.assertEqual(rows[second], {'LS': '99', 'Ring Type': 'Rocky'})
        self.assertEqual((missing['ring_type'], missing['ls_distance'], missing['ls']),
                         ('Icy (translated)', 1234.5, '1,234'))

    def test_late_values_cannot_change_a_newer_search_or_redraw(self):
        for newer_search in (True, False):
            with self.subTest(newer_search=newer_search), tempfile.TemporaryDirectory() as folder:
                self.setUp()
                self.use_filled_db(folder)
                hotspot = row('Sol', '1 A Ring', ls_distance=None, ls='No data')
                key, = self.show(hotspot)
                self.run_fill()
                if newer_search:
                    self.finder._search_generation = 2
                else:
                    self.finder._results_generation = (1, object())
                self.finder.parent.flush()
                self.assertEqual(self.finder.results_tree.rows[key]['LS'], 'No data')
                self.assertIsNone(hotspot['ls_distance'])


class PowerPlayAfterDisplayTests(unittest.TestCase):
    def setUp(self):
        f = self.finder = Finder()
        f.parent = Parent()
        f.results_tree = Tree()
        f._search_generation = 1
        f._results_generation = self.generation = (1, object())
        f._result_row_hotspots = {}
        f._pp_backfill_request = ('Sol', 50)
        f._format_pp_age = lambda value: ''
        api = self.api = Mock()
        api._fetch_spansh_powerplay_backfill.return_value = {
            'Newer': dict(controlling_power='Aisling Duval', power_state='Fortified'),
            'Older': dict(controlling_power='Zemina Torval', power_state='Exploited'),
            'Not shown': dict(controlling_power='Nakato Kaine', power_state='Stronghold'),
        }
        api._batch_get_powerplay.return_value = {}
        api._spansh_pp_should_replace_cache.side_effect = lambda entry, cached: entry['power_state'] != 'Exploited'
        self.module = ModuleType('system_finder_api')
        self.module.SystemFinderAPI = api

    def show(self, *hotspots):
        for hotspot in hotspots:
            key = self.finder.results_tree.insert('', 'end', {'PowerPlay': 'common.pp_no_data'}, ())
            self.finder._result_row_hotspots[key] = hotspot
        return list(self.finder._result_row_hotspots)

    def run_backfill(self):
        with patch.dict(EDSM_GLOBALS, threading=SimpleNamespace(Thread=InlineThread)), \
                patch.dict(sys.modules, system_finder_api=self.module):
            self.finder._start_pp_backfill(self.generation)

    def test_newer_spansh_data_fills_the_shown_rows_in_place(self):
        newer, older, second = self.show(row('Newer'), row('Older'), row('Newer', '2 A Ring'))
        self.run_backfill()
        self.finder.parent.flush()
        rows = self.finder.results_tree.rows
        self.assertEqual(rows[newer]['PowerPlay'], 'Aisling Duval / Fortified')
        self.assertEqual(rows[second]['PowerPlay'], 'Aisling Duval / Fortified')
        self.assertEqual(rows[older]['PowerPlay'], 'common.pp_no_data')
        self.api._fetch_spansh_powerplay_backfill.assert_called_once()
        self.assertEqual(self.api._fetch_spansh_powerplay_backfill.call_args[0], ('Sol', 50))
        stored, = self.api._store_powerplay_batch.call_args[0]
        self.assertEqual(set(stored), {'Newer', 'Older'})  # the writer skips what is older

    def test_no_request_or_no_rows_starts_no_lookup(self):
        self.run_backfill()
        self.finder._pp_backfill_request = None
        self.show(row('Newer'))
        self.run_backfill()
        self.api._fetch_spansh_powerplay_backfill.assert_not_called()

    def test_lookup_is_cancelled_by_a_new_search_or_redraw(self):
        self.show(row('Newer'))
        self.run_backfill()
        is_cancelled = self.api._fetch_spansh_powerplay_backfill.call_args[1]['is_cancelled']
        self.assertFalse(is_cancelled())
        self.finder._results_generation = (1, object())
        self.assertTrue(is_cancelled())
        self.finder._results_generation = self.generation
        self.finder._search_generation = 2
        self.assertTrue(is_cancelled())

    def test_late_values_cannot_change_a_newer_search_or_redraw(self):
        for newer_search in (True, False):
            with self.subTest(newer_search=newer_search):
                self.setUp()
                key, = self.show(row('Newer'))
                self.run_backfill()
                if newer_search:
                    self.finder._search_generation = 2
                else:
                    self.finder._results_generation = (1, object())
                self.finder.parent.flush()
                self.assertEqual(self.finder.results_tree.rows[key]['PowerPlay'], 'common.pp_no_data')

    def test_complete_search_keeps_the_request_for_the_shown_results(self):
        f = self.finder
        f._update_results = Mock()
        f._complete_search(1, [row()], 10, ('Colonia', 100))
        self.assertEqual(f._pp_backfill_request, ('Colonia', 100))
        f._complete_search(1, [row()], 10)
        self.assertIsNone(f._pp_backfill_request)


SPANSH_CONSTANTS = ('SPANSH_SIGNAL_NAMES', 'APP_SIGNAL_NAMES', 'SPANSH_HOTSPOT_SIGNALS')


def load_spansh_search():
    cls = load_methods('app/ring_finder_search.py', 'RingFinderSearchMixin', {
        '_search_spansh_with_filters', '_spansh_bodies_to_hotspots', '_is_valid_mining_material', '_ring_filter_values',
    })
    namespace = cls._search_spansh_with_filters.__globals__
    tree = ast.parse((ROOT / 'app/ring_finder_search.py').read_text(encoding='utf-8-sig'))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(target, 'id', None) in SPANSH_CONSTANTS
                                                for target in node.targets):
            exec(compile(ast.Module(body=[node], type_ignores=[]), 'ring_finder_search.py', 'exec'), namespace)
    namespace.update(log=logging.getLogger('spansh-search-test'),
                     translate_ring_type=lambda value: value,
                     translate_reserve_level=lambda value: value)
    return cls


SpanshSearch = load_spansh_search()


class SpanshPagingTests(unittest.TestCase):
    def setUp(self):
        f = self.finder = SpanshSearch()
        f.parent = Parent()
        f.status_var = Mock()
        f._ring_type_rev_map = {}
        f._resolve_spansh_system_name = Mock(return_value=None)
        f._is_all_minerals = lambda value: value == 'All Minerals'
        f._update_spansh_status = Mock()
        f._last_spansh_call = 0
        f.user_db = Mock()
        self.payloads = []
        sleep = patch('time.sleep')
        sleep.start()
        self.addCleanup(sleep.stop)

    def serve(self, signal='Painite', pages=10, page_size=500):
        def request(service, method, url, json=None, **kwargs):
            self.payloads.append(json)
            page = json['page']
            bodies = [] if page >= pages else [
                dict(system_name=f'Sys {page}-{i}', name=f'Body {i}', distance=0.01 * (page * page_size + i),
                     rings=[dict(type='Icy', name=f'Sys {page}-{i} A Ring',
                                 signals=[dict(name=signal, count=2)])])
                for i in range(page_size)]
            return SimpleNamespace(raise_for_status=lambda: None,
                                   json=lambda: dict(count=pages * page_size, results=bodies))
        self.finder._search_spansh_with_filters.__globals__['tracked_request'] = request

    def search(self, material='All Minerals', limit=150, stop_at_limit=True):
        return self.finder._search_spansh_with_filters(
            'Sol', 'All', material, 100, limit, dict(x=0, y=0, z=0), stop_at_limit=stop_at_limit)

    def test_paging_stops_once_enough_rings_are_collected(self):
        self.serve()
        rows = self.search(limit=600)
        self.assertEqual(len(self.payloads), 2)
        self.assertEqual(len(rows), 1000)

    def test_paging_continues_when_later_filters_may_drop_rows(self):
        self.serve()
        self.search(limit=150, stop_at_limit=False)
        self.assertEqual(len(self.payloads), 10)

    def test_one_mineral_in_one_ring_type_pages_to_the_radius(self):
        self.serve()
        self.finder._search_spansh_with_filters('Sol', 'Icy', 'Painite', 100, 150, dict(x=0, y=0, z=0))
        self.assertEqual(len(self.payloads), 10)

    def test_spansh_returns_selected_ring_types_without_unselected_sibling_rings(self):
        def request(service, method, url, json=None, **kwargs):
            self.payloads.append(json)
            rings = [dict(type=kind, name=f'Sol {index} A Ring', signals=[dict(name=mineral, count=1)])
                     for index, (kind, mineral) in enumerate(
                         [('Metallic', 'Platinum'), ('Icy', 'Tritium'), ('Metal Rich', 'Platinum')])]
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {
                'count': 1, 'results': [dict(system_name='Sol', name='Sol 1', distance=0, rings=rings)]})

        self.finder._search_spansh_with_filters.__globals__['tracked_request'] = request
        rows = self.finder._search_spansh_with_filters(
            'Sol', ('Metallic', 'Icy'), 'All Minerals', 100, 150, dict(x=0, y=0, z=0))
        self.assertEqual(self.payloads[0]['filters']['rings'], [{'type': ['Metallic', 'Icy']}])
        self.assertEqual([row['ring_type'] for row in rows], ['Metallic', 'Icy'])

    def test_short_page_ends_paging(self):
        self.serve(pages=1, page_size=40)
        self.search(stop_at_limit=False)
        self.assertEqual(len(self.payloads), 1)

    def test_all_minerals_asks_spansh_for_hotspot_rings_only(self):
        self.serve()
        self.search()
        names = self.payloads[0]['filters']['ring_signals'][0]['name']
        self.assertIn('Void Opal', names)
        self.assertIn('Painite', names)

    def test_void_opals_use_spansh_spelling_and_come_back_in_app_spelling(self):
        self.serve(signal='Void Opal', pages=1, page_size=1)
        rows = self.search(material='Void Opals')
        self.assertEqual(self.payloads[0]['filters']['ring_signals'][0]['name'], ['Void Opal'])
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['type'], rows[0]['count']), ('Void Opals (2)', 2))

    def test_failed_later_page_keeps_the_rings_already_fetched(self):
        import requests
        self.serve()
        served = self.finder._search_spansh_with_filters.__globals__['tracked_request']

        def request(service, method, url, json=None, **kwargs):
            if json['page'] == 1:
                raise requests.exceptions.Timeout()
            return served(service, method, url, json=json, **kwargs)
        self.finder._search_spansh_with_filters.__globals__['tracked_request'] = request
        rows = self.search(stop_at_limit=False)
        self.assertEqual(len(rows), 500)


NameLookup = load_methods('app/ring_finder_search.py', 'RingFinderSearchMixin', {'_resolve_spansh_system_name'})


class SpanshNameLookupTests(unittest.TestCase):
    def setUp(self):
        self.finder = NameLookup()
        self.calls = []
        self.answer = SimpleNamespace(status_code=200, json=lambda: dict(values=['HIP 21750', 'HIP 21750 A']))

        def request(service, method, url, **kwargs):
            self.calls.append((service, kwargs['params']['q'], kwargs['timeout']))
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer
        NameLookup._resolve_spansh_system_name.__globals__.update(
            tracked_request=request, log=logging.getLogger('name-lookup-test'), __version__='test')

    def test_answer_is_reused_for_any_capitalization(self):
        self.assertEqual(self.finder._resolve_spansh_system_name('hip 21750'), 'HIP 21750')
        self.assertEqual(self.finder._resolve_spansh_system_name('Hip 21750 '), 'HIP 21750')
        self.assertEqual(self.calls, [('spansh', 'hip 21750', 10)])

    def test_journal_name_needs_no_request(self):
        self.finder.prospector_panel = SimpleNamespace(last_system='Col 285 Sector AB-C d1-2',
                                                       main_app=SimpleNamespace(current_system=None))
        self.assertEqual(self.finder._resolve_spansh_system_name('col 285 sector ab-c d1-2'),
                         'Col 285 Sector AB-C d1-2')
        self.assertEqual(self.calls, [])

    def test_stop_sends_no_request(self):
        self.assertIsNone(self.finder._resolve_spansh_system_name('Sol', is_cancelled=lambda: True))
        self.assertEqual(self.calls, [])

    def test_failed_lookup_is_asked_again(self):
        self.answer = OSError('offline')
        self.assertIsNone(self.finder._resolve_spansh_system_name('Sol'))
        self.answer = SimpleNamespace(status_code=500, json=lambda: {})
        self.assertIsNone(self.finder._resolve_spansh_system_name('Sol'))
        self.answer = SimpleNamespace(status_code=200, json=lambda: dict(values=['Sol']))
        self.assertEqual(self.finder._resolve_spansh_system_name('sol'), 'Sol')
        self.assertEqual(len(self.calls), 3)

    def test_suggestion_without_exact_match_is_not_used(self):
        self.answer = SimpleNamespace(status_code=200, json=lambda: dict(values=['HIP 21750', 'HIP 21751']))
        self.assertIsNone(self.finder._resolve_spansh_system_name('HIP 2175'))


class LocalRangeQueryTests(unittest.TestCase):
    """Local database search around a reference system (real SQLite, temporary files)."""

    HOTSPOT_COLUMNS = ('system_name', 'body_name', 'material_name', 'hotspot_count', 'x_coord', 'y_coord',
                       'z_coord', 'coord_source', 'ring_type', 'ls_distance', 'reserve_level',
                       'inner_radius', 'outer_radius', 'favourite')

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # The search's `with sqlite3.connect()` blocks leave connections for the GC to close,
        # and Windows can't delete a database file that is still open
        self.addCleanup(gc.collect)
        self.folder = Path(folder.name)
        (self.folder / 'data').mkdir()
        self.user_db = str(self.folder / 'user.db')
        with closing(sqlite3.connect(self.user_db)) as conn:
            conn.execute(f'CREATE TABLE hotspot_data ({", ".join(self.HOTSPOT_COLUMNS)})')
            conn.execute('CREATE TABLE visited_systems (system_name, x_coord, y_coord, z_coord)')
            conn.commit()
        with closing(sqlite3.connect(self.folder / 'data' / 'galaxy_systems.db')) as conn:
            conn.execute('CREATE TABLE systems (name TEXT, x REAL, y REAL, z REAL)')
            conn.commit()
        f = self.finder = Finder()
        f.app_dir = str(self.folder)
        f.user_db = SimpleNamespace(db_path=self.user_db)
        f.systems_data = {}
        f.current_system_coords = None
        f._favourites_search = False
        f.status_label = Mock()
        f._is_all_minerals = lambda value: value == 'All Minerals'
        f._sort_hotspots_display = lambda text: text
        f._abbreviate_material_for_display = lambda text: text
        f._get_system_coords_from_edsm = Mock(return_value=None)

    def hotspots(self, *rows):
        """rows: (system, body, material, count, coords or None[, favourite])"""
        data = [(s, b, m, c, *(xyz or (None, None, None)), 'test' if xyz else None,
                 'Icy', 100.0, None, None, None, fav[0] if fav else 0)
                for s, b, m, c, xyz, *fav in rows]
        with closing(sqlite3.connect(self.user_db)) as conn:
            conn.executemany(f'INSERT INTO hotspot_data VALUES ({",".join("?" * 14)})', data)
            conn.commit()

    def galaxy(self, *systems):
        with closing(sqlite3.connect(self.folder / 'data' / 'galaxy_systems.db')) as conn:
            conn.executemany('INSERT INTO systems VALUES (?, ?, ?, ?)', systems)
            conn.commit()

    def search(self, material='All Minerals', distance=50, reference='Home'):
        rows = self.finder._get_user_database_hotspots(reference, 'All', material, distance,
                                                       reference_coords={'x': 0, 'y': 0, 'z': 0})
        return {(h['systemName'], h['bodyName']): h for h in rows}

    def test_rows_without_coordinates_use_galaxy_coordinates_and_save_them(self):
        self.hotspots(('near system', '1 A Ring', 'Platinum', 1, None),
                      ('Visited', '1 A Ring', 'Painite', 1, None))
        self.galaxy(('Near System', 3, 4, 0))
        with closing(sqlite3.connect(self.user_db)) as conn:
            conn.execute("INSERT INTO visited_systems VALUES ('Visited', 0, 6, 8)")
            conn.commit()
        found = self.search()
        self.assertEqual(found[('near system', '1 A Ring')]['distance'], 5.0)
        self.assertEqual(found[('Visited', '1 A Ring')]['distance'], 10.0)
        with closing(sqlite3.connect(self.user_db)) as conn:
            saved = conn.execute("SELECT x_coord, y_coord, z_coord, coord_source FROM hotspot_data "
                                 "WHERE system_name = 'near system'").fetchone()
        self.assertEqual(saved, (3, 4, 0, 'galaxy_systems.db'))
        self.finder._get_system_coords_from_edsm.assert_not_called()

    def test_systems_outside_the_radius_are_left_out(self):
        self.hotspots(('Inside', '1 A Ring', 'Platinum', 1, (10, 10, 10)),
                      ('Box Corner', '1 A Ring', 'Platinum', 1, (40, 40, 40)),
                      ('Far Lookup', '1 A Ring', 'Platinum', 1, None),
                      ('Unknown', '1 A Ring', 'Platinum', 1, None))
        self.galaxy(('Far Lookup', 100, 0, 0))
        self.assertEqual(set(self.search()), {('Inside', '1 A Ring')})
        self.finder._get_system_coords_from_edsm.assert_not_called()

    def test_reference_system_without_any_coordinates_shows_at_zero(self):
        self.hotspots(('Home', '2 A Ring', 'Tritium', 3, None))
        found = self.search()
        self.assertEqual(found[('Home', '2 A Ring')]['distance'], 0.0)
        self.finder._get_system_coords_from_edsm.assert_not_called()

    def test_rows_missing_coordinates_reuse_the_same_systems_other_rows(self):
        self.hotspots(('Mixed', '1 A Ring', 'Platinum', 1, (0, 0, 20)),
                      ('Mixed', '2 A Ring', 'Painite', 1, None))
        found = self.search()
        self.assertEqual({k: h['distance'] for k, h in found.items()},
                         {('Mixed', '1 A Ring'): 20.0, ('Mixed', '2 A Ring'): 20.0})

    def test_large_searches_are_not_cut_at_10000_rows(self):
        self.hotspots(*[('Big', f'{i} A Ring', 'Platinum', 1, (1, 1, 1)) for i in range(10001)])
        self.assertEqual(len(self.search()), 10001)

    def test_specific_mineral_rows_list_the_rings_other_minerals_first_match_first(self):
        self.hotspots(('Ring', '1 A Ring', 'Platinum', 1, (1, 0, 0)),
                      ('Ring', '1 A Ring', 'Painite', 3, (1, 0, 0)),
                      ('Ring', '1 A Ring', 'Osmium', 0, (1, 0, 0)),
                      ('Ring', '2 A Ring', 'Painite', 2, (1, 0, 0)))
        found = self.search('Platinum')
        self.assertEqual(set(found), {('Ring', '1 A Ring')})
        self.assertEqual(found[('Ring', '1 A Ring')]['type'], 'Platinum (1), Painite (3)')

    def test_favourites_only_ignores_the_radius(self):
        self.finder._favourites_search = True
        self.hotspots(('Far Favourite', '1 A Ring', 'Platinum', 1, (5000, 0, 0), 1),
                      ('Near Plain', '1 A Ring', 'Platinum', 1, (1, 0, 0), 0))
        self.assertEqual(set(self.search(distance=200000.0)), {('Far Favourite', '1 A Ring')})

    def test_specific_mineral_rows_come_closest_first_not_richest_first(self):
        self.hotspots(('Far Rich', '1 A Ring', 'Platinum', 3, (0, 0, 40)),
                      ('Near Poor', '1 A Ring', 'Platinum', 1, (0, 0, 5)))
        rows = self.finder._get_user_database_hotspots('Home', 'All', 'Platinum', 50,
                                                       reference_coords={'x': 0, 'y': 0, 'z': 0})
        self.assertEqual([h['systemName'] for h in rows], ['Near Poor', 'Far Rich'])

    def test_favourites_without_coordinates_use_one_galaxy_lookup(self):
        self.finder._favourites_search = True
        self.hotspots(('Fav A', '1 A Ring', 'Platinum', 1, None, 1),
                      ('Fav B', '1 A Ring', 'Platinum', 1, None, 1))
        self.galaxy(('Fav A', 3, 4, 0), ('Fav B', 6, 8, 0))
        single = Mock(side_effect=self.finder._get_system_coords_from_galaxy_db)
        self.finder._get_system_coords_from_galaxy_db = single
        found = self.search(distance=200000.0)
        self.assertEqual({k: h['distance'] for k, h in found.items()},
                         {('Fav A', '1 A Ring'): 5.0, ('Fav B', '1 A Ring'): 10.0})
        single.assert_not_called()
        self.finder._get_system_coords_from_edsm.assert_not_called()


Display = type('RingFinder', (load_methods('app/ring_finder.py', 'RingFinder', {'_finish_update_results'}),
                               load_methods('app/ring_finder_auto.py', 'RingFinderAutoMixin', {'_auto_search_new_system'})), {})
for _method in (Display._finish_update_results, Display._auto_search_new_system):
    _method.__globals__['log'] = logging.getLogger('auto-search-test')


class StatusAndAutoSearchTests(unittest.TestCase):
    def setUp(self):
        f = self.finder = Display()
        f.status_var = Mock()
        f._new_entries_hint = Mock(return_value='')
        f.auto_save_var = variable(False)
        f.data_source_var = variable('database')
        f.specific_material_combo = SimpleNamespace(selected=list)
        f.highlight_timer = None
        f._ring_type_rev_map = {'Alle': 'All', 'Eisig': 'Icy'}

    def test_translated_all_ring_types_use_the_plain_found_message(self):
        self.finder._finish_update_results(3, 'Sol', 'Alle', set())
        self.assertEqual(self.finder.status_var.set.call_args[0][0], 'ring_finder.found_locations_near')
        self.finder._finish_update_results(3, 'Sol', 'Eisig', set())
        self.assertEqual(self.finder.status_var.set.call_args[0][0], 'ring_finder.found_material_locations_near')

    def test_auto_search_leaves_name_and_filters_alone_while_a_search_runs(self):
        f = self.finder
        f._search_in_progress = True
        f.system_var = Mock()
        f._reset_filters = Mock()
        f.search_hotspots = Mock()
        f._auto_search_new_system('New System')
        f.system_var.set.assert_not_called()
        f._reset_filters.assert_not_called()
        f.search_hotspots.assert_not_called()

    def test_auto_search_runs_a_local_search_when_idle(self):
        f = self.finder
        f._search_in_progress = False
        f.system_var = Mock()
        f._system_ac = Mock()
        f.prospector_panel = None
        f._reset_filters = Mock()
        f._show_search_overlay = Mock()
        f.search_hotspots = Mock()
        f._auto_search_new_system('New System')
        f.system_var.set.assert_called_once_with('New System')
        f.search_hotspots.assert_called_once_with(force_database=True)


class ResetFiltersPowerPlayTests(unittest.TestCase):
    """Reset Filters goes back to Local; automatic resets keep the source."""
    def run_reset(self, **kwargs):
        with patch.object(sys, 'path', [str(ROOT / 'app')] + sys.path):
            from ring_finder import RingFinder
        finder = Mock()
        finder.data_source_var.get.return_value = 'spansh'
        finder.mined_only_var.get.return_value = False
        RingFinder._reset_filters(finder, **kwargs)
        return finder

    def test_button_reset_sets_local_and_automatic_reset_keeps_the_source(self):
        self.run_reset().data_source_var.set.assert_called_once_with('database')
        self.run_reset(keep_data_source=True).data_source_var.set.assert_called_once_with('spansh')

    def test_automatic_reset_keeps_max_distance_and_max_results(self):
        button = self.run_reset()
        button.distance_var.set.assert_called_once_with('50')
        button.max_results_var.set.assert_called_once_with('100')
        automatic = self.run_reset(keep_data_source=True)
        automatic.distance_var.set.assert_not_called()
        automatic.max_results_var.set.assert_not_called()

    def test_automatic_reset_ends_mined_only_on_the_source_it_replaced(self):
        with patch.object(sys, 'path', [str(ROOT / 'app')] + sys.path):
            from ring_finder import RingFinder
        finder = Mock()
        finder.data_source_var.get.return_value = 'database'
        finder.mined_only_var.get.return_value = True
        finder._mined_only_stashed_source = 'both'
        RingFinder._reset_filters(finder, keep_data_source=True)
        finder.data_source_var.set.assert_called_once_with('both')


class RingFinderSaveFailureTests(unittest.TestCase):
    def setUp(self):
        for method in (Saves._save_filter_settings, Saves._save_auto_search_state):
            method.__globals__.update(os=os, log=logging.getLogger('ring-save-test'))
        app_path = patch.object(sys, 'path', [str(ROOT / 'app')] + sys.path)
        app_path.start()
        self.addCleanup(app_path.stop)

    def test_failed_filter_save_is_logged(self):
        finder = Saves()
        finder._filters_loaded = True
        with self.assertLogs('ring-save-test', 'ERROR') as logs:
            finder._save_filter_settings()
        self.assertIn('Saving Ring Finder filters failed', logs.output[0])

    def test_auto_search_state_is_written_and_failure_is_logged(self):
        with tempfile.TemporaryDirectory() as folder:
            finder = Saves()
            finder.prospector_panel = None
            finder.auto_search_var = SimpleNamespace(get=lambda: True)
            finder.vars_dir = folder
            finder._save_auto_search_state()
            self.assertEqual((Path(folder) / 'autoSearch.txt').read_text(encoding='utf-8'), '1')
            self.assertFalse((Path(folder) / 'autoSearch.txt.tmp').exists())

            blocker = Path(folder) / 'Variables'
            blocker.write_text('not a folder', encoding='utf-8')
            finder.vars_dir = str(blocker)
            with self.assertLogs(level='ERROR') as logs:
                finder._save_auto_search_state()
        self.assertIn('Atomic write failed', logs.output[0])


if __name__ == '__main__':
    unittest.main()
