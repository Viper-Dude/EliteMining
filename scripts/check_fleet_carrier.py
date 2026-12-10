from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))

from journal_parser import JournalParser
from fleet_carrier_tab import FleetCarrierTab
from check_ring_finder_search import load_methods

App = load_methods('app/main.py', 'App', {
    '_process_journals_for_catchup', '_process_journals_for_catchup_with_progress',
})
App._process_journals_for_catchup.__globals__.update(os=os, log=logging.getLogger('fc-test'))
Monitor = load_methods('app/cargo_monitor.py', 'CargoMonitor', {'_process_journal_event_impl'})
Monitor._process_journal_event_impl.__globals__.update(json=json)


class CarrierChecks(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        with patch('path_utils.get_app_data_dir', return_value=self.folder.name):
            self.parser = JournalParser(self.folder.name, user_db=Mock())
        self.parser.carrier_data.update(carrier_id=111, name='Own Carrier', callsign='OWN-111', system='Sol')

    def event(self, kind, **fields):
        return dict(event=kind, timestamp='2026-11-01T12:00:00Z', **fields)

    def test_foreign_carrier_does_not_change_own_state(self):
        for kind in ('Docked', 'Location', 'CarrierJump', 'CarrierDepositFuel'):
            with self.subTest(kind=kind):
                before = deepcopy(self.parser.carrier_data)
                self.parser.process_carrier_event(self.event(
                    kind, StationType='FleetCarrier', Docked=True, MarketID=222,
                    CarrierID=222, StationName='OTHER-222', StarSystem='Achenar', Total=900))
                self.assertEqual(self.parser.carrier_data, before)

    def test_own_docking_and_jump(self):
        for kind in ('Docked', 'Location', 'CarrierJump'):
            with self.subTest(kind=kind):
                self.parser.process_carrier_event(self.event(
                    kind, StationType='FleetCarrier', Docked=True, MarketID=111,
                    StationName='OWN-111', StarSystem=kind))
                self.assertEqual(self.parser.carrier_data['system'], kind)
                self.assertEqual(self.parser.carrier_data['jump_history'][0]['exact'], kind == 'CarrierJump')

    def test_replayed_location_events_do_not_repeat_history(self):
        stops = [('2026-11-26T14:00:10Z', 'Praea'), ('2026-11-26T14:22:10Z', 'Swoilz'),
                 ('2026-11-26T15:00:10Z', 'Parrot')]
        for timestamp, system in stops[:2] + stops:
            self.parser.process_carrier_event(dict(event='CarrierLocation', timestamp=timestamp,
                                                   CarrierID=111, StarSystem=system))
        history = [entry['system'] for entry in self.parser.carrier_data['jump_history']]
        self.assertEqual(history, ['Parrot', 'Swoilz', 'Praea'])

    def test_saved_duplicate_history_is_cleaned_on_load(self):
        entry = lambda timestamp, system: dict(timestamp=timestamp, system=system, exact=False)
        saved = [entry('2026-11-26T15:00Z', 'Parrot'), entry('2026-11-26T14:22Z', 'Swoilz'),
                 entry('2026-11-26T14:00Z', 'Praea'), entry('2026-11-26T14:22Z', 'Swoilz'),
                 entry('2026-11-26T14:00Z', 'Praea'), entry('2026-11-24T06:20Z', 'Wregoe JT'),
                 entry('2026-11-24T05:27Z', 'Wregoe CS'), entry('2026-11-23T14:45Z', 'Wregoe CS')]
        Path(self.parser._carrier_save_path).write_text(json.dumps(dict(jump_history=saved)), encoding='utf-8')
        self.parser._load_carrier_data()
        self.assertEqual([(e['system'], e['timestamp']) for e in self.parser.carrier_data['jump_history']],
                         [('Parrot', '2026-11-26T15:00Z'), ('Swoilz', '2026-11-26T14:22Z'),
                          ('Praea', '2026-11-26T14:00Z'), ('Wregoe JT', '2026-11-24T06:20Z'),
                          ('Wregoe CS', '2026-11-23T14:45Z')])

    def cargo_events(self):
        transfer = lambda ts, *items: dict(event='CargoTransfer', timestamp=ts, Transfers=[
            dict(Type=name, Count=count, Direction=direction) for name, count, direction in items])
        return [
            transfer('2026-11-01T10:00:00Z', ('platinum', 50, 'tocarrier')),
            dict(event='Docked', timestamp='2026-11-01T10:01:00Z', StationType='FleetCarrier', MarketID=222),
            transfer('2026-11-01T10:02:00Z', ('platinum', 60, 'tocarrier')),
            dict(event='Docked', timestamp='2026-11-01T11:00:00Z', StationType='FleetCarrier', MarketID=111,
                 StarSystem='Sol'),
            transfer('2026-11-01T11:01:00Z', ('platinum', 100, 'tocarrier'), ('drones', 20, 'toship')),
            dict(event='MarketSell', timestamp='2026-11-01T11:02:00Z', MarketID=111, Type='painite', Count=7,
                 Type_Localised='Painite Journal'),
            dict(event='MarketSell', timestamp='2026-11-01T11:03:00Z', MarketID=333, Type='painite', Count=9),
            dict(event='CarrierTradeOrder', timestamp='2026-11-01T11:04:00Z', CarrierID=111,
                 CarrierType='FleetCarrier', Commodity='osmium', PurchaseOrder=500, Price=1000),
            dict(event='CarrierTradeOrder', timestamp='2026-11-01T11:05:00Z', CarrierID=111,
                 CarrierType='FleetCarrier', Commodity='gold', SaleOrder=10, Price=50),
            dict(event='CarrierTradeOrder', timestamp='2026-11-01T11:06:00Z', CarrierID=111,
                 CarrierType='FleetCarrier', Commodity='gold', CancelTrade=True),
            dict(event='Undocked', timestamp='2026-11-01T12:00:00Z'),
            transfer('2026-11-01T12:01:00Z', ('platinum', 70, 'tocarrier')),
        ]

    def test_deliveries_count_only_own_carrier_once(self):
        events = self.cargo_events()
        for event in events + events:
            self.parser.process_carrier_event(event)
        cd = self.parser.carrier_data
        self.assertEqual(list(cd['deliveries'].values()), [{'platinum': 100, 'painite': 7}])
        self.assertEqual(cd['trade_orders'], {
            'osmium': {'purchase': 500, 'price': 1000, 'timestamp': '2026-11-01T11:04:00Z'},
            'gold': {'cancelled': True, 'timestamp': '2026-11-01T11:06:00Z'}})
        self.assertFalse(cd['docked_at_carrier'])
        self.assertEqual(cd['commodity_names'], {'painite': 'Painite Journal'})

    def test_backfill_runs_once_and_matches_live_tracking(self):
        path = Path(self.folder.name) / 'Journal.2026-11-01T090000.01.log'
        path.write_text('\n'.join(json.dumps(e, separators=(', ', ':')) for e in self.cargo_events()) + '\n',
                        encoding='utf-8')
        self.parser.backfill_carrier_deliveries([str(path)])
        cd = self.parser.carrier_data
        self.assertTrue(cd['deliveries_backfilled'])
        self.assertEqual(list(cd['deliveries'].values()), [{'platinum': 100, 'painite': 7}])
        self.assertEqual(set(cd['trade_orders']), {'osmium', 'gold'})
        self.assertEqual(cd['commodity_names'], {'painite': 'Painite Journal'})
        cd['deliveries'] = {}
        self.parser.backfill_carrier_deliveries([str(path)])
        self.assertEqual(cd['deliveries'], {})

    def test_market_json_stores_own_carrier_stock_only(self):
        market = dict(timestamp='2026-11-27T00:49:11Z', MarketID=111, StationType='FleetCarrier', Items=[
            dict(Name='$platinum_name;', Name_Localised='Platinum', Stock=1673, Demand=0, BuyPrice=220895, SellPrice=0),
            dict(Name='$osmium_name;', Name_Localised='Osmium', Stock=0, Demand=200, BuyPrice=0, SellPrice=5000),
            dict(Name='$gold_name;', Name_Localised='Gold', Stock=0, Demand=0, BuyPrice=0, SellPrice=0)])
        self.parser.process_carrier_market(dict(market, MarketID=222))
        self.assertEqual(self.parser.carrier_data['market_items'], [])
        self.parser.process_carrier_market(market)
        items = self.parser.carrier_data['market_items']
        self.assertEqual([item['key'] for item in items], ['platinum', 'osmium', 'gold'])
        self.parser.process_carrier_market(dict(market, timestamp='2026-11-26T00:00:00Z', Items=[]))
        self.assertEqual(len(self.parser.carrier_data['market_items']), 3)

    def test_unknown_owner_is_not_inferred_from_docking(self):
        self.parser.carrier_data.update(carrier_id=None, callsign=None)
        self.parser.process_carrier_event(self.event('Location', StationType='FleetCarrier',
            Docked=True, MarketID=222, StationName='OTHER-222', StarSystem='Achenar'))
        self.assertEqual(self.parser.carrier_data['system'], 'Sol')
        self.assertIsNone(self.parser.carrier_data['carrier_id'])

    def test_callsign_fallback_and_id_mismatch(self):
        self.assertTrue(self.parser._is_own_carrier({'StationName': 'OWN-111'}))
        self.assertFalse(self.parser._is_own_carrier({'MarketID': 222, 'StationName': 'OWN-111'}))

    def test_undocked_location_is_ignored(self):
        self.parser.process_carrier_event(self.event('Location', StationType='FleetCarrier',
            Docked=False, MarketID=111, StarSystem='Achenar'))
        self.assertEqual(self.parser.carrier_data['system'], 'Sol')

    def test_remote_carrier_location_does_not_move_commander(self):
        monitor = Monitor()
        monitor.journal_parser = self.parser
        monitor.main_app_ref = SimpleNamespace(update_current_system=Mock())
        monitor._process_journal_event_impl(json.dumps(self.event(
            'CarrierLocation', CarrierID=111, CarrierType='FleetCarrier', StarSystem='Achenar')))
        self.assertEqual(self.parser.carrier_data['system'], 'Achenar')
        monitor.main_app_ref.update_current_system.assert_not_called()

    def test_foreign_carrier_jump_still_moves_commander(self):
        monitor = Monitor()
        monitor.journal_parser = self.parser
        monitor.main_app_ref = SimpleNamespace(update_current_system=Mock())
        monitor._queue_cache_upserts = Mock()
        monitor._process_journal_event_impl(json.dumps(self.event(
            'CarrierJump', MarketID=222, StarSystem='Achenar', StarPos=[3, 4, 0])))
        self.assertEqual(self.parser.carrier_data['system'], 'Sol')
        monitor.main_app_ref.update_current_system.assert_called_once_with(
            'Achenar', (3, 4, 0), count_visit=True, event_timestamp='2026-11-01T12:00:00Z')

    def test_parser_reader_replays_fuel_and_bank_events(self):
        events = [self.event('CarrierDepositFuel', CarrierID=111, Total=900),
                  self.event('CarrierBankTransfer', CarrierID=111, CarrierBalance=5000)]
        with patch.object(self.parser, 'find_journal_files', return_value=['Journal.log']), \
                patch.object(self.parser, 'parse_journal_file', return_value=events), \
                patch.object(self.parser, '_fix_missing_ring_coordinates', return_value=0):
            stats = self.parser.parse_all_journals()
        self.assertEqual(stats['events_processed'], 2)
        self.assertEqual(self.parser.carrier_data['fuel_level'], 900)
        self.assertEqual(self.parser.carrier_data['balance'], 5000)

    def test_finance_snapshot_and_update_share_fields(self):
        finance = dict(CarrierBalance=1000, ReserveBalance=200, AvailableBalance=800,
                       ReservePercent=20, TaxRate_rearm=0, TaxRate_refuel=5, TaxRate_repair=10)
        self.parser.process_carrier_event(self.event('CarrierStats', CarrierID=111, Finance=finance))
        self.assertEqual(self.parser.carrier_data['available_balance'], 800)
        self.parser.process_carrier_event(self.event('CarrierFinance', CarrierID=111, AvailableBalance=900))
        self.assertEqual(self.parser.carrier_data['available_balance'], 900)
        self.assertEqual(self.parser.carrier_data['tax_rearm'], 0)

    def test_batch_only_writes_at_completion(self):
        with patch.object(self.parser, '_save_carrier_data') as save:
            self.parser._suppress_carrier_notifications = True
            for _ in range(100):
                self.parser._notify_carrier_updated()
            save.assert_not_called()
            self.parser._suppress_carrier_notifications = False
            self.parser._notify_carrier_updated()
            save.assert_called_once()

    def test_failed_atomic_replace_preserves_saved_data(self):
        self.parser._save_carrier_data()
        path = Path(self.parser._carrier_save_path)
        original = path.read_bytes()
        self.parser.carrier_data['system'] = 'Achenar'
        with patch('journal_parser.os.replace', side_effect=OSError('test failure')):
            self.parser._save_carrier_data()
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_squadron_carrier_events_are_ignored(self):
        before = deepcopy(self.parser.carrier_data)
        for kind in ('CarrierStats', 'CarrierLocation', 'CarrierFinance', 'CarrierJumpRequest',
                     'CarrierJumpCancelled', 'CarrierBankTransfer'):
            with self.subTest(kind=kind):
                self.parser.process_carrier_event(self.event(
                    kind, CarrierType='SquadronCarrier', CarrierID=333, Name='Squadron',
                    Callsign='SQD-333', StarSystem='Achenar', SystemName='Achenar',
                    DepartureTime='2026-11-01T12:15:00Z', CarrierBalance=1))
                self.assertEqual(self.parser.carrier_data, before)
        self.parser.process_carrier_event(self.event(
            'CarrierStats', CarrierType='FleetCarrier', CarrierID=111, Name='Renamed'))
        self.assertEqual(self.parser.carrier_data['name'], 'Renamed')

    def test_pending_jump_survives_restart(self):
        self.parser.process_carrier_event(self.event(
            'CarrierJumpRequest', CarrierID=111, SystemName='Achenar', Body='Achenar 1',
            DepartureTime='2026-11-01T12:15:00Z'))
        with patch('path_utils.get_app_data_dir', return_value=self.folder.name):
            restarted = JournalParser(self.folder.name, user_db=Mock())
        self.assertEqual(restarted.carrier_data['jump_destination'], 'Achenar')
        self.assertEqual(restarted.carrier_data['jump_body'], 'Achenar 1')
        self.assertEqual(restarted.carrier_data['jump_departure_time'], '2026-11-01T12:15:00Z')

    def test_failed_catchup_scan_restores_carrier_updates(self):
        for method in ('_process_journals_for_catchup', '_process_journals_for_catchup_with_progress'):
            with self.subTest(method=method):
                app = App()
                app.cargo_monitor = SimpleNamespace(journal_parser=self.parser, user_db=Mock(),
                                                    _catchup_scan_in_progress=False)
                app.after = Mock(side_effect=RuntimeError('main loop gone'))
                callback = Mock(side_effect=RuntimeError('main loop gone'))
                with patch.dict(sys.modules, mining_missions=SimpleNamespace(
                        MISSIONS_AVAILABLE=False, get_mission_tracker=lambda: None)), \
                        patch.object(self.parser, '_save_carrier_data') as save, \
                        self.assertRaises(RuntimeError):
                    kwargs = {'progress_callback': callback} if method.endswith('progress') else {}
                    getattr(app, method)(['missing.log'], **kwargs)
                self.assertFalse(self.parser._suppress_carrier_notifications)
                self.assertFalse(app.cargo_monitor._catchup_scan_in_progress)
                save.assert_called_once()

    def test_both_catchup_readers_replay_fuel_and_balance_and_save_once(self):
        events = [self.event('CarrierDepositFuel', CarrierID=111, Total=900),
                  self.event('CarrierBankTransfer', CarrierID=111, CarrierBalance=5000)]
        journal = Path(self.folder.name) / 'Journal.log'
        journal.write_text('\n'.join(map(json.dumps, events)), encoding='utf-8')
        for method in ('_process_journals_for_catchup', '_process_journals_for_catchup_with_progress'):
            with self.subTest(method=method):
                self.parser.carrier_data.update(fuel_level=0, balance=0)
                app = App()
                app.cargo_monitor = SimpleNamespace(journal_parser=self.parser, user_db=Mock())
                app.after = Mock()
                app._ensure_current_system_visited = Mock()
                app._trigger_ring_auto_search = Mock()
                with patch.dict(sys.modules, mining_missions=SimpleNamespace(
                        MISSIONS_AVAILABLE=False, get_mission_tracker=lambda: None)), \
                        patch('path_utils.get_app_data_dir', return_value=self.folder.name), \
                        patch.object(self.parser, '_save_carrier_data') as save:
                    getattr(app, method)([str(journal)])
                self.assertEqual(self.parser.carrier_data['fuel_level'], 900)
                self.assertEqual(self.parser.carrier_data['balance'], 5000)
                save.assert_called_once()


class CarrierUIChecks(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.global_binding = self.root.bind_all('<MouseWheel>')
        with patch('config.load_theme', return_value='dark_gray'):
            self.tab = FleetCarrierTab(self.root)
        self.cd = dict(name='Own Carrier', system='Sol', space_total=25000,
                       space_cargo=0, space_crew=0, space_free=25000)

    def test_zero_and_unknown_cargo(self):
        self.tab._refresh(self.cd)
        self.assertNotEqual(self.tab._sv['cargo_used'].get(), '-')
        self.assertNotEqual(self.tab._sv['cargo_crew'].get(), '-')
        self.assertEqual(self.tab._sv['cargo_used_total'].get(), '0 of 25,000')
        self.cd['space_cargo'] = None
        self.tab._refresh(self.cd)
        self.assertEqual(self.tab._sv['cargo_used'].get(), '-')
        self.cd['space_free'] = None
        self.tab._refresh(self.cd)
        self.assertEqual(self.tab._sv['cargo_used_total'].get(), '-')

    def test_used_space_includes_reserved_space_and_packs(self):
        self.cd.update(space_cargo=10000, space_crew=1000, space_free=9000)
        self.tab._refresh(self.cd)
        self.assertEqual(self.tab._sv['cargo_used_total'].get(), '16,000 of 25,000')

    def test_docking_tax_and_service_colours(self):
        self.cd.update(docking_access='squadronfriends', tax_rearm=5, crew=[
            dict(CrewRole='Refuel', Activated=True, Enabled=True)])
        self.tab._refresh(self.cd)
        self.assertEqual(self.tab._sv['status_docking'].get(), 'Squadron and friends')
        self.assertIn('Rearm 5%  Refuel -%', self.tab._tax_lbl.cget('text'))
        dot = self.tab._service_labels['Refuel'][0]
        self.assertEqual(str(dot.cget('fg')), self.tab.fg_active)
        self.assertEqual(str(self.tab._service_labels['Repair'][0].cget('fg')), self.tab.fg_inactive)
        self.cd.update(docking_access='mystery', tax_rearm=None)
        self.tab._refresh(self.cd)
        self.assertEqual(self.tab._sv['status_docking'].get(), 'Mystery')
        self.assertEqual(self.tab._tax_lbl.cget('text'), '-')

    def test_cargo_tables_show_stock_orders_and_deliveries(self):
        today = datetime.now().date()
        self.cd.update(
            market_updated='2026-11-27T00:49:11Z', trade_orders={'osmium': {'purchase': 500, 'price': 5000}},
            market_items=[dict(key='platinum', stock=10, demand=0, sale_price=1000, buy_price=0),
                          dict(key='osmium', stock=0, demand=200, sale_price=0, buy_price=5000),
                          dict(key='metaalloys', stock=0, demand=0, sale_price=900, buy_price=0),
                          dict(key='drones', stock=50, demand=0, sale_price=100, buy_price=0)],
            deliveries={today.isoformat(): {'platinum': 5},
                        (today - timedelta(days=3)).isoformat(): {'platinum': 7, 'drones': 2,
                                                                  'lowtemperaturediamond': 1},
                        (today - timedelta(days=30)).isoformat(): {'painite': 9}})
        self.tab._refresh(self.cd)
        market = [self.tab._market_tree.item(i, 'values') for i in self.tab._market_tree.get_children()]
        self.assertEqual(market[0], ('Platinum', 'Metals', '-', '-', '1,000 cr', '10', '10,000 cr', '-'))
        self.assertEqual(market[1:], [('Meta-Alloys', 'Industrial Materials', '-', '-', '900 cr', '-', '-', '-'),
                                      ('Osmium', 'Metals', '5,000 cr', '200', '-', '-', '-', '500')])
        self.assertIn('10,000 cr', self.tab._market_info.cget('text'))
        delivered = [self.tab._delivered_tree.item(i, 'values') for i in self.tab._delivered_tree.get_children()]
        self.assertEqual(delivered, [('Platinum', 'Metals', '5', '12', '12'), ('Painite', 'Minerals', '0', '0', '9'),
                                     ('Low Temp. Diamonds', 'Minerals', '0', '1', '1')])

        names = lambda: [self.tab._market_tree.item(i, 'values')[0] for i in self.tab._market_tree.get_children()]
        self.tab._sort_table(self.tab._market_tree, 'supply')
        self.assertEqual(names(), ['Platinum', 'Meta-Alloys', 'Osmium'])
        self.tab._sort_table(self.tab._market_tree, 'commodity')
        self.tab._sort_table(self.tab._market_tree, 'commodity')
        self.assertEqual(names(), ['Platinum', 'Osmium', 'Meta-Alloys'])
        self.assertTrue(self.tab._market_tree.heading('commodity', 'text').endswith('▼'))
        self.tab._refresh(self.cd)
        self.assertEqual(names(), ['Platinum', 'Osmium', 'Meta-Alloys'])

    def test_orders_newer_than_market_replace_its_prices(self):
        self.cd.update(
            market_updated='2026-11-27T00:49:11Z',
            market_items=[dict(key='platinum', stock=10, demand=0, sale_price=1000, buy_price=0),
                          dict(key='osmium', stock=0, demand=200, sale_price=0, buy_price=5000),
                          dict(key='gold', stock=5, demand=0, sale_price=300, buy_price=0)],
            trade_orders={'platinum': {'purchase': 40, 'price': 2000, 'timestamp': '2026-11-28T00:00:00Z'},
                          'osmium': {'purchase': 999, 'price': 1, 'timestamp': '2026-11-26T00:00:00Z'},
                          'gold': {'cancelled': True, 'timestamp': '2026-11-28T00:00:00Z'},
                          'painite': {'sale': 3, 'price': 100, 'timestamp': '2026-11-28T00:00:00Z'},
                          'silver': {'cancelled': True, 'timestamp': '2026-11-28T00:00:00Z'}},
            deliveries={})
        self.tab._refresh(self.cd)
        market = {v[0]: v for v in (self.tab._market_tree.item(i, 'values')
                                    for i in self.tab._market_tree.get_children())}
        self.assertEqual(set(market), {'Platinum', 'Osmium', 'Gold', 'Painite'})
        self.assertEqual(market['Platinum'][2:], ('2,000 cr', '40', '-', '-', '-', '40'))
        self.assertEqual(market['Osmium'][2:], ('5,000 cr', '200', '-', '-', '-', '999'))
        self.assertEqual(market['Gold'][2:], ('-',) * 6)
        self.assertEqual(market['Painite'][2:], ('-', '-', '100 cr', '3', '300 cr', '-'))

    def test_small_wheel_steps_accumulate(self):
        self.tab._canvas.yview_scroll = Mock()
        for _ in range(3):
            self.tab._on_mousewheel(SimpleNamespace(delta=-40))
        self.tab._canvas.yview_scroll.assert_called_once_with(1, 'units')

    def test_messages_sit_under_help_banner(self):
        self.tab._refresh(dict(system='Sol'))
        children = self.tab._scroll_frame.pack_slaves()
        self.assertEqual(children.index(self.tab._hint_lbl), children.index(self.tab._help_frame) + 1)
        with patch('config.load_theme', return_value='dark_gray'):
            fresh = FleetCarrierTab(self.root)
        children = fresh._scroll_frame.pack_slaves()
        self.assertEqual(children.index(fresh._no_data_lbl), children.index(fresh._help_frame) + 1)

    def test_history_widgets_survive_unchanged_refresh(self):
        self.cd['jump_history'] = [dict(system='Sol', timestamp='2026-11-01T12:00:00Z')]
        self.tab._refresh(self.cd)
        row = self.tab._history_rows[0]
        self.tab._refresh(self.cd)
        self.assertIs(self.tab._history_rows[0], row)
        self.cd['jump_history'][0]['system'] = 'Achenar'
        self.tab._refresh(self.cd)
        self.assertIsNot(self.tab._history_rows[0], row)

    def test_mousewheel_is_local_including_history(self):
        self.tab._refresh(self.cd)
        self.assertEqual(self.root.bind_all('<MouseWheel>'), self.global_binding)
        self.assertTrue(self.tab._canvas.bind('<MouseWheel>'))
        self.assertTrue(self.tab._history_rows[0].bind('<MouseWheel>'))

    def test_expired_tick_clears_display_without_mutating_parser(self):
        self.cd.update(jump_destination='Achenar', jump_body='A 1',
                       jump_departure_time=(datetime.now(timezone.utc) - timedelta(minutes=6)).isoformat())
        self.tab._tracker = SimpleNamespace(carrier_data=self.cd, set_on_updated=Mock())
        before = deepcopy(self.cd)
        self.tab._tick_countdown()
        self.assertEqual(self.cd, before)
        self.assertEqual(self.tab._sv['jump_countdown'].get(), '-')
        self.assertEqual(self.tab._sv['jump_departure'].get(), '-')
        self.assertIsNone(self.tab._countdown_job)

    def test_cancel_and_destroy_remove_pending_timer(self):
        self.cd['jump_departure_time'] = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
        self.tab._refresh(self.cd)
        first = self.tab._countdown_job
        self.assertIn(first, self.root.tk.call('after', 'info'))
        self.cd['jump_departure_time'] = None
        self.tab._refresh(self.cd)
        self.assertNotIn(first, self.root.tk.call('after', 'info'))
        self.cd['jump_departure_time'] = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
        self.tab._refresh(self.cd)
        pending = self.tab._countdown_job
        self.tab.destroy()
        self.assertNotIn(pending, self.root.tk.call('after', 'info'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
