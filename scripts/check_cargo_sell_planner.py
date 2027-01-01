import datetime as dt
import sys
import unittest
import tkinter as tk
from types import SimpleNamespace
from tkinter import ttk
from unittest.mock import Mock, patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))

import localization
import cargo_sell_planner
from cargo_sell_planner import CargoSellPlanner, build_plans, sale_cargo
from localization import t
import voice_replies


def market(station, price, demand=100, distance=10, system='Sol', **kwargs):
    return dict(systemName=system, stationName=station, sellPrice=price, demand=demand,
                distance=distance, updatedAt='2026-11-15T12:00:00Z', **kwargs)


class CargoSellPlannerTests(unittest.TestCase):
    def setUp(self):
        self.preferences = {}
        load = patch('cargo_sell_planner._load_cfg', side_effect=lambda: {'sell_hold': self.preferences.copy()})
        save = patch('cargo_sell_planner.update_config_value', side_effect=lambda key, value: self.preferences.update(value))
        load.start()
        save.start()
        self.addCleanup(load.stop)
        self.addCleanup(save.stop)

    def test_missions_reserve_outstanding_not_uncollected(self):
        available, protected = sale_cargo({'Platinum': 100, 'Limpets': 20}, [
            {'commodity_raw': '$platinum_name;', 'count': 60, 'delivered': 10, 'collected': 100},
            {'commodity': 'Platinum', 'count': 20, 'delivered': 5},
        ])
        self.assertEqual(available, {'Platinum': 35})
        self.assertEqual(protected, {'Platinum': 65})

    def test_mission_reservation_cannot_exceed_cargo(self):
        self.assertEqual(sale_cargo({'Painite': 5}, [{'commodity': 'Painite', 'count': 20}]),
                         ({}, {'Painite': 5}))

    def test_quantity_weighted_one_stop(self):
        plans = dict(build_plans({'Platinum': 100, 'Gold': 1}, [
            ('Platinum', [market('A', 100), market('B', 90)]),
            ('Gold', [market('A', 10), market('B', 500)]),
        ]))
        self.assertEqual(plans['one_stop']['total'], 10010)
        self.assertEqual(plans['one_stop']['stops'][0]['info']['stationName'], 'A')
        self.assertEqual(plans['two_stops']['total'], 10500)

    def test_split_sales_respect_demand_without_double_counting(self):
        plans = dict(build_plans({'Platinum': 100}, [
            ('Platinum', [market('A', 100, 40), market('B', 90, 70)]),
        ]))
        plan = plans['two_stops']
        self.assertEqual(plan['total'], 9400)
        self.assertEqual(plan['sold'], 100)
        self.assertEqual(plan['unsold'], 0)
        self.assertEqual(sum(s['quantity'] for s in plan['sales']), 100)

    def test_partial_sales_are_explicit(self):
        plans = dict(build_plans({'Gold': 100, 'Silver': 20}, [('Gold', [market('A', 10, 30)])]))
        self.assertEqual(plans['one_stop']['unsold'], 90)
        self.assertNotIn('two_stops', plans)

    def test_best_payout_is_not_most_tonnage(self):
        plans = dict(build_plans({'Gold': 100, 'Platinum': 1}, [
            ('Gold', [market('A', 10)]), ('Platinum', [market('B', 10000)]),
        ]))
        self.assertEqual(plans['one_stop']['total'], 10000)
        self.assertEqual(plans['one_stop']['unsold'], 100)

    def test_quick_sale_uses_nearest_complete_option(self):
        plans = dict(build_plans({'Gold': 100}, [('Gold', [
            market('A', 100, distance=100), market('B', 90, distance=10), market('C', 120, 5, 1),
        ])]))
        self.assertEqual(plans['quick_sale']['stops'][0]['info']['stationName'], 'B')

    def test_two_stop_route_uses_coordinates(self):
        plans = dict(build_plans({'Gold': 100}, [('Gold', [
            market('A', 100, 40, 10, 'Alpha', systemX=0, systemY=0, systemZ=0),
            market('B', 90, 60, 12, 'Beta', systemX=3, systemY=4, systemZ=0),
        ])]))
        self.assertEqual(plans['two_stops']['distance'], 15)
        self.assertEqual(plans['two_stops']['legs'], [10, 5])

    def test_unknown_route_is_not_zero(self):
        plans = dict(build_plans({'Gold': 100}, [('Gold', [
            market('A', 100, 40, system='Alpha'), market('B', 90, 60, system='Beta'),
        ])]))
        self.assertIsNone(plans['two_stops']['distance'])
        self.assertEqual(plans['two_stops']['legs'], [10, None])

    def test_empty_results(self):
        self.assertEqual(build_plans({'Gold': 100}, [('Gold', [])]), [])

    def test_system_links_encode_names(self):
        with patch('webbrowser.open') as open_url:
            for site, prefix in (
                ('inara', 'https://inara.cz/elite/starsystem/?search='),
                ('edsm', 'https://www.edsm.net/en/system/id/0/name/'),
                ('spansh', 'https://spansh.co.uk/search/'),
            ):
                CargoSellPlanner._open_system('Col 285 Sector', site)
                open_url.assert_called_with(prefix + 'Col%20285%20Sector')

    def test_cargo_uses_selected_reference_system(self):
        tab = CargoSellPlanner.__new__(CargoSellPlanner)
        tab.app = SimpleNamespace(
            cargo_monitor=SimpleNamespace(current_system='', cargo_items={'Platinum': 43, 'Osmium': 4}),
            get_current_system=lambda: 'Wregoe MD-K d8-19')
        tracker = SimpleNamespace(get_active_missions=lambda: [])
        tab.system_var = SimpleNamespace(get=lambda: ' Wregoe MD-K d8-19 ')
        with patch('mining_missions.get_mission_tracker', return_value=tracker):
            self.assertEqual(tab._cargo(), ('Wregoe MD-K d8-19', {'Platinum': 43, 'Osmium': 4}, {}))

    def test_tab_keeps_results_when_cargo_changes_during_mining(self):
        root = tk.Tk()
        root.withdraw()
        try:
            root.marketplace_large_pad_only = tk.BooleanVar(root, False)
            root.marketplace_max_age = tk.StringVar(root, '2 days')
            root._age_map = {'2 days': '2 days'}
            root._age_rev_map = {'2 days': '2 days'}
            root._age_order = ['2 days']
            root._commodity_map = {}
            root._scaled_font = lambda size, *style: ('Segoe UI', size, *style)
            root._scaled_px = lambda size: size
            root.get_current_system = lambda: 'Sol'
            root.route_tab = Mock()
            frame = ttk.Frame(root)
            frame.pack(fill='both', expand=True)
            snapshot = ('Sol', {'Gold': 100}, {})
            with patch.object(CargoSellPlanner, '_cargo', return_value=snapshot):
                tab = CargoSellPlanner(frame, root)
                self.assertEqual(str(tab.plot_button.cget('state')), 'disabled')
                for tree in (tab.tree, tab.details):
                    import tkinter.font as tkfont
                    heading_font = tkfont.Font(font=root._scaled_font(9, 'bold'))
                    for col in tree['columns']:
                        self.assertGreaterEqual(tree.column(col, 'minwidth'),
                                                heading_font.measure(tree.heading(col, 'text')) + 24)
                self.assertEqual(tab.system_var.get(), 'Sol')
                tab.system_var.set('Achenar')
                tab._use_current_system()
                self.assertEqual(tab.system_var.get(), 'Sol')
                tab.radius.set('250')
                tab.large.set(True)
                tab.carriers.set(False)
                self.assertEqual(self.preferences['radius'], '250')
                self.assertTrue(self.preferences['large_pads'])
                self.assertFalse(self.preferences['exclude_carriers'])
                root.geometry('1100x800+-3000+-3000')
                root.deiconify()
                root.update()
                for combo in (tab.radius_combo, tab.age_combo):
                    combo.selection_range(0, 'end')
                    combo.event_generate('<<ComboboxSelected>>')
                    self.assertFalse(combo.selection_present())
                self.assertEqual(len(tab.tables_paned.panes()), 2)
                tab.tables_paned.sashpos(0, 180)
                self.assertEqual(tab.tables_paned.sashpos(0), 180)
                tab._save_layout()
                second_frame = ttk.Frame(root)
                second_tab = CargoSellPlanner(second_frame, root)
                self.assertEqual(second_tab.radius.get(), '250')
                self.assertTrue(second_tab.large.get())
                self.assertFalse(second_tab.carriers.get())
                self.assertEqual(second_tab.system_var.get(), 'Sol')
                plans = build_plans({'Gold': 100}, [('Gold', [market('A', 100)])])
                tab._complete(snapshot, plans)
                tab.select()
                self.assertEqual(str(tab.plot_button.cget('state')), 'normal')
                for event in ('<Enter>', '<ButtonPress-1>', '<ButtonRelease-1>'):
                    tab.plot_button.event_generate(event, x=5, y=5)
                root.route_tab.plot_sale_route.assert_called_once_with(['Sol'], 0)
                self.assertEqual(len(tab.tree.get_children()), 2)
                self.assertEqual(len(tab.details.get_children()), 1)
                row = tab.details.get_children()[0]
                self.assertEqual(tab.details.set(row, 'leg_distance'), '10.0')
                tab.details.selection_set(row)
                tab.copy_system()
                self.assertEqual(root.clipboard_get(), 'Sol')
                self.assertEqual(tab._row_systems(tab.details, row), ['Sol'])
                plan_row = tab.tree.get_children()[0]
                original_stops = tab.plans[plan_row]['stops']
                tab.plans[plan_row]['stops'] = [
                    {'info': {'systemName': 'Sol'}}, {'info': {'systemName': 'Achenar'}}]
                self.assertEqual(tab._row_systems(tab.tree, plan_row), ['Sol', 'Achenar'])
                with patch.object(tab.tree, 'identify_region', return_value='cell'), \
                     patch.object(tab.tree, 'identify_row', return_value=plan_row), \
                     patch('webbrowser.open') as open_url:
                    tab._open_row_system(SimpleNamespace(x=10, y=30), tab.tree)
                    open_url.assert_called_once_with('https://inara.cz/elite/starsystem/?search=Sol')
                tab.plans[plan_row]['stops'] = original_stops
                paired_plans = build_plans({'Gold': 100}, [('Gold', [
                    market('A', 100, 40, distance=10),
                    market('B', 90, 60, distance=12, system='Achenar'),
                ])])
                tab._complete(snapshot, paired_plans)
                pair_row = tab.tree.get_children()[-1]
                with patch.object(tab.tree, 'identify_region', return_value='cell'), \
                     patch.object(tab.tree, 'identify_row', return_value=pair_row), \
                     patch('app_utils.can_plot_in_game', return_value=True), \
                     patch('cargo_sell_planner.tk.Menu') as menu:
                    tab._system_menu(SimpleNamespace(x=10, y=30, x_root=10, y_root=30), tab.tree)
                    items = {call.kwargs['label']: call.kwargs['command']
                             for call in menu.return_value.add_command.call_args_list}
                    items[localization.t('context_menu.plot_in_game')]()
                    items[localization.t('context_menu.plot_route')]()
                self.assertEqual(root.route_tab.plot_in_game.call_args.args[0], 'Sol')
                root.route_tab.plot_sale_route.assert_called_with(['Sol', 'Achenar'], 40)
                tab.tree.selection_remove(pair_row)
                tab.select()
                self.assertEqual(str(tab.plot_button.cget('state')), 'disabled')
                tab._complete(snapshot, plans)
                tab.select()
            with patch.object(CargoSellPlanner, '_cargo', return_value=('Sol', {'Gold': 50}, {})):
                tab._poll()
                self.assertEqual(len(tab.tree.get_children()), 2)
                self.assertEqual(len(tab.details.get_children()), 1)
                self.assertIn('last search', tab.status.cget('text'))
                tab._complete(snapshot, plans)
                tab.select()
                self.assertEqual(len(tab.tree.get_children()), 2)
                self.assertEqual(len(tab.details.get_children()), 1)
                self.assertIn('last search', tab.status.cget('text'))
                self.assertEqual(tab.snapshot, snapshot)
        finally:
            root.destroy()


class VoiceSearchTests(unittest.TestCase):
    """The real page in a hidden window; finish() runs the search worker."""

    def setUp(self):
        self.preferences = {'system': 'Typed', 'radius': '150'}
        self.say = Mock()
        self.workers = []
        self.cargo = {'Gold': 100}
        self.buyers = Mock(side_effect=lambda *args, **kwargs: self.markets)
        self.markets = []
        tracker = SimpleNamespace(get_active_missions=lambda: [])
        for patcher in (
                patch('cargo_sell_planner._load_cfg', side_effect=lambda: {'sell_hold': self.preferences.copy()}),
                patch('cargo_sell_planner.update_config_value', side_effect=lambda key, value: self.preferences.update(value)),
                patch.object(voice_replies.announcer, 'say', self.say),
                patch.object(cargo_sell_planner.threading, 'Thread', self.thread),
                patch.object(cargo_sell_planner.MarketplaceAPI, 'search_buyers', self.buyers),
                patch.object(cargo_sell_planner.MarketplaceAPI, 'filter_results', side_effect=lambda rows, *args: rows),
                patch('mining_missions.get_mission_tracker', return_value=tracker)):
            patcher.start()
            self.addCleanup(patcher.stop)
        # ThreadPoolExecutor needs real threads, which the patch above replaces
        pool = Mock(map=lambda function, items: [function(item) for item in items])
        pool.__enter__ = lambda _: pool
        pool.__exit__ = lambda *args: None
        patcher = patch('cargo_sell_planner.ThreadPoolExecutor', return_value=pool)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.root = root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        root.marketplace_large_pad_only = tk.BooleanVar(root, False)
        root.marketplace_max_age = tk.StringVar(root, '2 days')
        root._age_map = root._age_rev_map = {'2 days': '2 days'}
        root._age_order = ['2 days']
        root._commodity_map = {}
        root._scaled_font = lambda size, *style: ('Segoe UI', size, *style)
        root._scaled_px = lambda size: size
        root.get_current_system = lambda: 'Here'
        root.cargo_monitor = SimpleNamespace(cargo_items=self.cargo)
        root.route_tab = Mock()
        root.route_tab.plot_sale_route.return_value = None
        root.text_overlay = Mock()
        root.toggle_vars = {'Voice Feedback': tk.IntVar(root, 1)}
        root.switch_to_tab = Mock()
        root.market_sub_notebook = Mock()
        root.market_sell_hold_frame = 'sell-frame'
        root.sell_options_latest = False
        frame = ttk.Frame(root)
        frame.pack()
        self.tab = CargoSellPlanner(frame, root)
        self.overlay = root.text_overlay.show_message

    def thread(self, target, args, daemon):
        self.assertTrue(daemon)
        return SimpleNamespace(start=lambda: self.workers.append(lambda: target(*args)))

    def finish(self):
        self.say.reset_mock()
        self.overlay.reset_mock()
        self.workers.pop(0)()
        self.root.update()

    def voice_search(self, *markets):
        self.markets = list(markets)
        self.tab.voice_search()
        self.finish()

    def spoken(self):
        return self.say.call_args.args[0]

    def sold(self, station, price, age=dt.timedelta(hours=3), **kwargs):
        row = market(station, price, **kwargs)
        row['updatedAt'] = (dt.datetime.now(dt.timezone.utc) - age).isoformat()
        return row

    def split_buyers(self):
        """Two stops earn most; A alone is both One stop and Quick sale."""
        return (self.sold('A', 500_000, demand=80, distance=10, system='Alpha', systemX=0, systemY=0, systemZ=0),
                self.sold('B', 400_000, demand=60, distance=12, system='Beta', systemX=3, systemY=4, systemZ=0))

    def table(self):
        return [self.tab.tree.item(item, 'values') for item in self.tab.tree.get_children()]

    def test_a_voice_search_opens_the_page_fills_it_and_answers(self):
        self.markets = list(self.split_buyers())
        self.tab.voice_search()
        self.root.switch_to_tab.assert_called_once_with('commodity_market')
        self.root.market_sub_notebook.select.assert_called_once_with('sell-frame')
        self.say.assert_called_once_with(t('sell_hold.searching'))
        self.finish()
        self.assertEqual(self.buyers.call_args.args[:3], ('Gold', 'Here', 150))
        self.assertEqual((self.tab.system_var.get(), self.preferences['system']), ('Here', 'Here'))
        # The same plan is listed once, and both its rows carry its number
        self.assertEqual([row[0] for row in self.table()], ['1. One stop', '1. Quick sale', '2. Two stops'])
        self.say.assert_called_once_with(
            'Options for selling your cargo. Option 1, about 40 million credits, 10 light years, 20 tonnes left over. '
            'Option 2, two stops, about 48 million credits, 15 light years.')
        lines = self.overlay.call_args.args[0].split('\n')
        self.assertEqual(len(lines), 4)
        self.assertIn('Here', lines[0])
        self.assertIn('1.  40,000,000 CR  10.0 LY  Price age: 3h  Unsold (t): 20  Alpha / A', lines[1])
        self.assertTrue(lines[2].endswith('Alpha / A'))
        self.assertEqual(lines[3].strip(), '→ Beta / B')
        self.assertEqual(lines[3].index('→'), lines[2].index('Alpha'))

    def test_amounts_old_prices_and_unknown_distances(self):
        for price, amount in ((10, '1 thousand'), (9_994, '999 thousand'), (9_996, '1 million'), (455_000, '46 million')):
            self.voice_search(self.sold('A', price))
            self.assertIn(f'about {amount} credits', self.spoken())
            self.assertNotIn('old', self.spoken())
        self.voice_search(self.sold('A', 10, age=dt.timedelta(days=1, hours=2)))
        self.assertIn(t('sell_hold.say_old_price'), self.spoken())
        self.assertIn('Price age: 1d', self.overlay.call_args.args[0])
        self.voice_search(self.sold('A', 10, demand=99))
        self.assertIn('1 tonne left over', self.spoken())
        self.voice_search(self.sold('A', 10, demand=50, system='Alpha'), self.sold('B', 9, demand=50, system='Beta'))
        self.assertIn(t('sell_hold.say_distance_unknown'), self.spoken())

    def test_the_oldest_price_counts_in_every_date_format(self):
        midnight = dt.datetime.now(dt.timezone.utc).replace(hour=0, minute=0, second=0) - dt.timedelta(days=3)
        older, newer = midnight.strftime('%Y-%m-%dT%H:%M:%SZ'), midnight.strftime('%Y-%m-%d 23:59:59+00')
        age = CargoSellPlanner._price_age
        sales = lambda *dates: {'sales': [{'row': {'updatedAt': date}} for date in dates]}
        self.assertEqual(age(sales(newer, None, older)), '3d')
        self.assertEqual(age(sales(newer)), '2d')
        self.assertEqual(age(sales(None)), '')

    def test_stopping_a_voice_search_does_not_read_a_partial_list(self):
        self.cargo['Silver'] = 10

        def stop_after_first(*args, **kwargs):
            self.tab.search()
            return [self.sold('A', 500_000)]
        self.buyers.side_effect = stop_after_first
        self.voice_search()
        self.assertEqual(self.buyers.call_count, 1)
        self.assertEqual(len(self.table()), 2)
        self.say.assert_called_once_with(t('ring_finder.search_stopped'))
        self.tab.voice_plot(1, in_game=True)
        self.assertEqual(self.root.route_tab.method_calls, [])

    def test_every_search_without_options_says_why(self):
        self.voice_search()
        self.say.assert_called_once_with(t('sell_hold.no_buyers').format(radius='150'))

        self.buyers.side_effect = ValueError('broken')
        self.voice_search()
        self.say.assert_called_once_with(t('ring_finder.nearest_failed'))

        self.tab.voice_search()
        self.tab.search()  # the page's Stop button
        self.finish()
        self.say.assert_called_once_with(t('ring_finder.search_stopped'))

        # After a stopped search too
        self.say.reset_mock()
        self.cargo.clear()
        self.cargo['Limpets'] = 50
        self.tab.voice_search()
        self.say.assert_called_once_with(t('sell_hold.no_cargo'))
        self.say.reset_mock()
        self.cargo['Gold'] = 1
        self.root.get_current_system = lambda: None
        self.tab.voice_search()
        self.say.assert_called_once_with(t('ring_finder.nearest_no_current_system'))
        self.assertEqual(self.workers, [])
        self.tab.voice_plot(1, in_game=True)
        self.assertEqual(self.spoken(), t('ring_finder.nearest_no_current_system'))
        self.assertEqual(self.root.route_tab.method_calls, [])

    def test_a_second_request_does_not_stop_the_search(self):
        self.markets = [self.sold('A', 500_000)]
        self.tab.voice_search()
        self.tab.voice_search()
        self.assertEqual(self.spoken(), t('ring_finder.nearest_still_searching'))
        self.tab.voice_plot(1, in_game=True)
        self.assertEqual(self.spoken(), t('ring_finder.nearest_still_searching'))
        self.assertEqual(len(self.workers), 1)
        self.finish()
        self.assertIn('Option 1', self.spoken())

    def test_the_pages_own_search_stays_silent_and_sets_the_options(self):
        self.markets = [self.sold('A', 500_000)]
        self.tab.search()
        self.finish()
        self.assertEqual(self.buyers.call_args.args[1], 'Typed')
        self.say.assert_not_called()
        self.overlay.assert_not_called()
        self.assertTrue(self.root.sell_options_latest)
        self.tab.voice_repeat()
        self.assertIn('Option 1', self.spoken())

    def test_a_search_overtaken_by_a_hotspot_search_says_nothing(self):
        self.markets = [self.sold('A', 500_000)]
        self.tab.voice_search()
        self.root.sell_options_latest = False
        self.finish()
        self.assertEqual(len(self.table()), 2)
        self.say.assert_not_called()

    def test_plotting_an_option(self):
        self.voice_search(*self.split_buyers())
        self.cargo['Gold'] = 30  # changes to the hold leave the options alone
        self.say.reset_mock()
        route = self.root.route_tab
        self.tab.voice_plot(2, in_game=True)
        self.assertEqual(route.plot_in_game.call_args.args, ('Alpha',))
        self.say.assert_not_called()
        route.plot_in_game.call_args.kwargs['on_sent']()
        self.say.assert_called_once_with('Plotting route to option 2')
        self.assertEqual(self.overlay.call_args.args, ('Plotting route to option 2: Alpha',))

        self.say.reset_mock()
        self.tab.voice_plot(2, in_game=False)
        route.plot_sale_route.assert_called_once_with(['Alpha', 'Beta'], 30)
        self.say.assert_called_once_with('Planning route to option 2')
        self.assertEqual(self.overlay.call_args.args, ('Planning route to option 2: Alpha → Beta',))

        self.say.reset_mock()
        route.plot_sale_route.return_value = 'busy'
        self.tab.voice_plot(1, in_game=False)
        self.say.assert_called_once_with('busy')
        self.tab.voice_plot(3, in_game=True)
        self.assertEqual(self.spoken(), t('ring_finder.nearest_not_listed').format(option=3, last=2))

        self.say.reset_mock()
        self.tab._plot_selected_route()
        self.say.assert_not_called()

    def test_voice_feedback_off_leaves_the_overlay(self):
        self.root.toggle_vars['Voice Feedback'].set(0)
        self.voice_search(self.sold('A', 500_000))
        self.assertIn('/ A', self.overlay.call_args.args[0])
        self.say.assert_not_called()

    def test_german_strings_fill_in(self):
        import json
        folder = Path(__file__).resolve().parents[1] / 'app' / 'localization'
        english, german = (json.loads((folder / f'strings_{lang}.json').read_text(encoding='utf-8-sig'))['sell_hold']
                           for lang in ('en', 'de'))
        self.assertEqual(english.keys(), german.keys())
        import re
        for key, text in english.items():
            if isinstance(text, str):
                self.assertEqual(sorted(re.findall(r'{\w+}', text)), sorted(re.findall(r'{\w+}', german[key])), key)


if __name__ == '__main__':
    unittest.main()
