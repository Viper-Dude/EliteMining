"""Check cargo tracking and callbacks without the removed popup UI."""

import ast
import contextlib
import io
import json
import logging
import os
from pathlib import Path
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'app/app_preferences.py').read_text(encoding='utf-8-sig')
TREE = ast.parse(SOURCE)
CARGO_TREE = ast.parse((ROOT / 'app/cargo_monitor.py').read_text(encoding='utf-8-sig'))
CARGO = next(n for n in CARGO_TREE.body if isinstance(n, ast.ClassDef) and n.name == 'CargoMonitor')
PREFS = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'PreferencesMixin')
HELPERS = [n for n in CARGO_TREE.body
           if (isinstance(n, ast.FunctionDef) and n.name == '_is_limpet_type')
           or (isinstance(n, ast.Assign)
               and any(getattr(t, 'id', None) in ('LIMPET_KEY', 'SRV_TYPES') for t in n.targets))]
NAMES = {
    'read_cargo_json', '_finish_read_cargo_json', '_process_journal_event_impl',
    '_check_status_for_ship_changes', '_update_limpet_count_in_cargo_json',
    'update_cargo', 'set_total_cargo', 'clear_cargo', 'reset_materials',
    'set_max_cargo', '_get_prospector_count', 'cleanup',
}


class CargoTrackingChecks(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.output = contextlib.redirect_stdout(io.StringIO())
        self.output.__enter__()
        self.addCleanup(self.output.__exit__, None, None, None)
        ns = dict(json=json, os=os, time=time, threading=threading, logging=logging)
        module = ast.Module(body=HELPERS + [ast.ClassDef(name='Monitor', bases=[], keywords=[], decorator_list=[],
            body=[n for n in CARGO.body if isinstance(n, ast.FunctionDef) and n.name in NAMES])], type_ignores=[])
        ast.fix_missing_locations(module)
        exec(compile(module, str(ROOT / 'app/cargo_monitor.py'), 'exec'), ns)
        self.monitor = m = ns['Monitor']()
        m.cargo_json_path = str(Path(self.folder.name) / 'Cargo.json')
        m.status_json_path = str(Path(self.folder.name) / 'Status.json')
        m.cargo_items = {}; m.current_cargo = 0; m.max_cargo = 200; m.in_srv = False
        m.materials_collected = {}; m.materials_localized_names = {}; m.MATERIAL_GRADES = {'Iron': 1}
        m.session_start_snapshot = {'active': True}
        m.refinery_contents = {}
        m.last_cargo_mtime = 0; m.last_status_mtime = 0
        m.update_callback = Mock(); m.capacity_changed_callback = Mock(); m.ship_info_changed_callback = Mock()
        m.journal_parser = types.SimpleNamespace(process_carrier_event=Mock())
        m._update_ship_info = Mock(); m._update_mission_progress_from_cargo = Mock()
        m.record_mining_activity = Mock()

    def event(self, name, **fields):
        self.monitor._process_journal_event_impl(json.dumps(dict(event=name, **fields)))

    def write_cargo(self, platinum=10, limpets=4):
        data = {'Count': platinum + limpets, 'Inventory': [
            {'Name': 'platinum', 'Name_Localised': 'Platinum', 'Count': platinum},
            {'Name': 'drones', 'Name_Localised': 'Limpet', 'Count': limpets},
        ]}
        Path(self.monitor.cargo_json_path).write_text(json.dumps(data), encoding='utf-8')

    def test_cargo_file_updates_counters_missions_and_callback(self):
        m = self.monitor
        self.write_cargo()
        self.assertTrue(m.read_cargo_json())
        self.assertEqual(m.cargo_items, {'Platinum': 10, 'Limpet': 4})
        self.assertEqual(m.current_cargo, 14)
        m._update_mission_progress_from_cargo.assert_called_once()
        m.update_callback.assert_called_once_with()
        self.assertFalse(m.read_cargo_json())
        m.update_callback.assert_called_once()

    def test_translated_limpet_name_keeps_limpet_key(self):
        m = self.monitor
        data = {'Count': 14, 'Inventory': [
            {'Name': 'platinum', 'Name_Localised': 'Platin', 'Count': 10},
            {'Name': 'drones', 'Name_Localised': 'Drohne', 'Count': 4},
        ]}
        Path(m.cargo_json_path).write_text(json.dumps(data), encoding='utf-8')
        self.assertTrue(m.read_cargo_json())
        self.assertEqual(m.cargo_items, {'Platin': 10, 'Limpet': 4})
        self.assertEqual(m._get_prospector_count(), 4)
        self.event('Cargo', Vessel='Ship', Count=12, Inventory=[
            {'Name': 'platinum', 'Name_Localised': 'Platin', 'Count': 10},
            {'Name': 'drones', 'Name_Localised': 'Drohne', 'Count': 2},
        ])
        self.assertEqual(m.cargo_items, {'Platin': 10, 'Limpet': 2})
        self.event('EjectCargo', Type='drones', Type_Localised='Drohne', Count=1)
        self.assertEqual(m.cargo_items['Limpet'], 1)

    def test_background_cargo_read_marshals_callback_to_main_thread(self):
        m = self.monitor
        self.write_cargo()
        m.main_app_ref = types.SimpleNamespace(after=Mock())
        worker = threading.Thread(target=m.read_cargo_json)
        worker.start(); worker.join(timeout=5)
        self.assertFalse(worker.is_alive())
        m.update_callback.assert_not_called()
        m.main_app_ref.after.assert_called_once_with(0, m._finish_read_cargo_json)
        m.main_app_ref.after.call_args.args[1]()
        m.update_callback.assert_called_once_with()

    def test_sales_ejections_and_transfers_update_the_hold(self):
        m = self.monitor
        m.cargo_items = {'Platinum': 20, 'Limpet': 4}; m.current_cargo = 24
        self.event('MarketSell', Type='platinum', Type_Localised='Platinum', Count=5)
        self.assertEqual(m.current_cargo, 19)
        m.update_callback.assert_called_with()
        self.event('EjectCargo', Type='platinum', Type_Localised='Platinum', Count=3)
        self.assertEqual(m.cargo_items['Platinum'], 12)
        m.update_callback.assert_called_with()
        self.event('CargoTransfer', Transfers=[{'Type': 'platinum', 'Count': 12, 'Direction': 'tocarrier'}])
        self.assertEqual(m.cargo_items, {'Limpet': 4})
        self.event('CargoTransfer', Transfers=[{'Type': 'platinum', 'Count': 8, 'Direction': 'toship'}])
        self.assertEqual(m.current_cargo, 12)

    def test_rhino_cargo_never_replaces_the_ship_hold(self):
        m = self.monitor
        m.cargo_items = {'Limpet': 256}; m.current_cargo = 256; m.max_cargo = 256
        self.event('LaunchSRV', SRVType='mev_rhino', ID=17, PlayerControlled=True)
        self.event('Cargo', Vessel='SRV', Count=0)
        self.event('Cargo', Vessel='SRV', Count=14)
        Path(m.cargo_json_path).write_text(json.dumps({'Vessel': 'SRV', 'Count': 14, 'Inventory': [
            {'Name': 'lowtemperaturediamond', 'Name_Localised': 'Low Temp. Diamonds', 'Count': 14}]}), encoding='utf-8')
        self.assertFalse(m.read_cargo_json())
        self.assertEqual((m.cargo_items, m.current_cargo), ({'Limpet': 256}, 256))
        self.event('CargoTransfer', Transfers=[{'Type': 'drones', 'Type_Localised': 'Limpet', 'Count': 14, 'Direction': 'tosrv'}])
        self.event('CargoTransfer', Transfers=[{'Type': 'lowtemperaturediamond', 'Type_Localised': 'Low Temp. Diamonds',
                                                'Count': 14, 'Direction': 'toship'}])
        self.event('EjectCargo', Type='drones', Count=1, Abandoned=True)
        self.assertEqual(m.cargo_items, {'Limpet': 242, 'Low Temperature Diamonds': 14})
        self.event('DockSRV', SRVType='mev_rhino', ID=17)
        self.event('EjectCargo', Type='drones', Count=242, Abandoned=True)
        self.assertEqual((m.cargo_items, m.current_cargo), ({'Low Temperature Diamonds': 14}, 14))
        m.refresh_ship_capacity = Mock(return_value=True)
        self.event('LoadGame', Ship='MEV_Rhino', ShipID=17)
        self.event('Cargo', Vessel='SRV', Count=3)
        self.event('EjectCargo', Type='lowtemperaturediamond', Count=3)
        self.assertEqual(m.cargo_items, {'Low Temperature Diamonds': 14})

    def test_materials_and_loadout_callbacks_work_without_widgets(self):
        m = self.monitor
        self.event('MaterialCollected', Category='Raw', Name='iron', Name_Localised='Eisen', Count=3)
        self.assertEqual(m.materials_collected, {'Iron': 3})
        self.assertEqual(m.materials_localized_names, {'Iron': 'Eisen'})
        m.update_callback.assert_called_once_with()
        self.event('Loadout', CargoCapacity=512)
        self.assertEqual(m.max_cargo, 512)
        m.capacity_changed_callback.assert_called_once_with(512)
        m.ship_info_changed_callback.assert_called_once_with()

    def test_status_capacity_refresh_and_module_changes(self):
        m = self.monitor
        m.read_cargo_json = Mock()
        Path(m.status_json_path).write_text(json.dumps({'CargoCapacity': 384}))
        m._check_status_for_ship_changes()
        self.assertEqual(m.max_cargo, 384)
        m.capacity_changed_callback.assert_called_once_with(384)
        m.read_cargo_json.assert_called_once_with()
        m.refresh_ship_capacity = Mock(return_value=False)
        m._force_loadout_scan = Mock()
        self.event('ModuleBuy', Slot='Slot01_Size8', Item='int_cargorack_size8_class1')
        m.refresh_ship_capacity.assert_called_once_with()
        m._force_loadout_scan.assert_called_once_with()

    def test_limpet_adjustment_keeps_other_cargo(self):
        m = self.monitor
        self.write_cargo(); m.cargo_items = {'Platinum': 10, 'Limpet': 4}
        for count in (7, 0, 2):
            with self.subTest(count=count):
                self.assertTrue(m._update_limpet_count_in_cargo_json(count))
                data = json.loads(Path(m.cargo_json_path).read_text())
                self.assertEqual(data['Count'], 10 + count)
                self.assertEqual(m._get_prospector_count(), count)
                self.assertEqual(m.cargo_items['Platinum'], 10)

    def test_direct_updates_reset_and_shutdown_need_no_popup(self):
        m = self.monitor
        m.update_cargo('Platinum', 5)
        m.update_cargo('Limpet', 3)
        self.assertEqual(m.current_cargo, 8)
        m.update_callback.assert_called_with()
        m.reset_materials()
        self.assertEqual(m.current_cargo, 8)
        m.set_max_cargo(256)
        self.assertEqual(m.max_cargo, 256)
        m._stop_event = threading.Event(); m.journal_monitor_active = True
        m.cleanup()
        self.assertTrue(m._stop_event.is_set())
        self.assertFalse(m.journal_monitor_active)

    def test_old_popup_preferences_are_ignored_and_active_settings_save(self):
        methods = [n for n in PREFS.body if isinstance(n, ast.FunctionDef)
                   and n.name in {'_load_cargo_preferences', '_save_cargo_preferences'}]
        values = {name: Mock(get=Mock(return_value=value)) for name, value in {
            'cargo_max_capacity': 256, 'cargo_show_in_overlay': True, 'overlay_only_game_focused': False,
            'hide_overlays_in_supercruise': True, 'overlay_only_mining_session': False,
            'cargo_overlay_show_value': False, 'cargo_overlay_show_eta': True,
        }.items()}
        a = types.SimpleNamespace(**values, cargo_text_overlay=types.SimpleNamespace(set_enabled=Mock()))
        cfg = {name: value.get() for name, value in values.items()}
        cfg.update(cargo_enabled=True, cargo_display_mode='Compact', cargo_position='Custom', cargo_transparency=1)
        ns = {'_load_cfg': lambda: cfg}
        exec(compile(ast.Module(body=methods, type_ignores=[]), 'cargo_preferences', 'exec'), ns)
        ns['_load_cargo_preferences'](a)
        a.cargo_max_capacity.set.assert_called_once_with(256)
        a.cargo_overlay_show_value.set.assert_called_once_with(False)
        a.cargo_text_overlay.set_enabled.assert_called_once_with(True)
        config = types.ModuleType('config'); config.update_config_values = Mock()
        with patch.dict('sys.modules', {'config': config}):
            ns['_save_cargo_preferences'](a)
        self.assertEqual(config.update_config_values.call_args.args[0], {name: value.get() for name, value in values.items()})


class CargoOverlayRedrawChecks(unittest.TestCase):
    def setUp(self):
        import sys
        sys.path.insert(0, str(ROOT / 'app'))
        from overlays import CargoTextOverlay
        self.overlay = CargoTextOverlay()
        self.overlay.canvas = Mock()
        self.overlay.canvas.create_text.side_effect = range(1, 1000)

    def draws(self):
        canvas = self.overlay.canvas
        return canvas.create_text.call_count + canvas.itemconfig.call_count

    def test_unchanged_text_is_not_redrawn(self):
        self.overlay._draw_text('CARGO 10t')
        first = self.draws()
        self.assertEqual(first, 9)
        self.overlay._draw_text('CARGO 10t')
        self.assertEqual(self.draws(), first)
        self.overlay._draw_text('CARGO 12t')
        self.assertEqual(self.draws(), first + 9)

    def test_font_colour_and_rebuild_force_a_redraw(self):
        self.overlay._draw_text('CARGO')
        for change in (lambda: self.overlay.set_font_size(14),
                       lambda: self.overlay.set_color('#FF0000'),
                       lambda: self.overlay.set_transparency(50),
                       lambda: setattr(self.overlay, '_outline_items', [])):
            before = self.draws()
            change()
            self.overlay._draw_text('CARGO')
            self.assertGreater(self.draws(), before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
