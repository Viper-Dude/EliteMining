"""Rhino tonnes per planet (surface_mined), the Surface Mining Mined text, and a login inside an SRV."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import types
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
import asteroid_log
from asteroid_log import catch_up, surface_mined

SYSTEM = 'Synthetic 12'
# Real player journals, kept local and out of git; the replay test is skipped without them
PLAYER_JOURNALS = [ROOT / 'docs/feature-ideas/journals/Elite Dangerous',
                   ROOT / 'docs/feature-ideas/journals/Latest_Rhino_run']


def ev(minute, name, **fields):
    return dict({'timestamp': f'2026-12-13T12:{minute:02d}:00Z', 'event': name}, **fields)


def refined(minute, mineral='helium'):
    return ev(minute, 'MiningRefined', Type=f'${mineral}_name;', Type_Localised=mineral.title())


def body(name):
    return f'{SYSTEM} {name}'


class SurfaceMinedChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, 'user_data.db')
        self.journals = os.path.join(self.tmp.name, 'journals')
        os.makedirs(self.journals)

    def write(self, name, events, mode='w'):
        with open(os.path.join(self.journals, name), mode, encoding='utf-8', newline='\r\n') as f:
            for event in events:
                f.write(json.dumps(event) + '\n')

    def tonnes(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return {(b, m): t for b, m, t in conn.execute('SELECT body_name, mineral, tonnes FROM surface_mined')}

    def test_rhino_refines_count_per_planet_and_mineral(self):
        self.write('Journal.2026-12-13T120000.01.log', [
            ev(0, 'LoadGame', Ship='Type9', ShipID=3),
            ev(1, 'SupercruiseExit', StarSystem=SYSTEM, Body=body('3 e'), BodyType='Planet'),
            ev(2, 'LaunchSRV', SRVType='mev_rhino', ID=17, PlayerControlled=True),
            refined(3), refined(4), refined(5, 'lowtemperaturediamond'),
            ev(6, 'Disembark', SRV=True, StarSystem=SYSTEM, Body=body('3 e'), OnPlanet=True),
            ev(7, 'Embark', SRV=True, StarSystem=SYSTEM, Body=body('3 e'), OnPlanet=True),
            refined(8),
            ev(9, 'DockSRV', SRVType='mev_rhino', ID=17),
            refined(10),  # ship mining after docking the Rhino
            ev(11, 'LeaveBody', StarSystem=SYSTEM, Body=body('3 e')),
            ev(12, 'ApproachBody', StarSystem=SYSTEM, Body=body('7 c')),
            ev(13, 'LaunchSRV', SRVType='testbuggy', ID=4, PlayerControlled=True),
            refined(14),  # ordinary SRV
            ev(15, 'DockSRV', SRVType='testbuggy', ID=4),
            ev(16, 'LaunchSRV', SRVType='mev_rhino', ID=17, PlayerControlled=True),
            refined(17, 'bauxite'),
            ev(18, 'Shutdown'),
        ])
        stats = catch_up(self.db, self.journals)
        self.assertEqual(stats['surface_tonnes'], 5)
        self.assertEqual(self.tonnes(), {('3 e', 'Helium'): 3, ('3 e', 'Low Temperature Diamonds'): 1,
                                         ('7 c', 'Bauxite'): 1})
        mined = surface_mined(self.db)[(SYSTEM.lower(), '3 e')]
        self.assertEqual(mined['last_mined'], '2026-12-13T12:08:00Z')

    def test_login_inside_the_rhino_and_new_lines_count_once(self):
        name = 'Journal.2026-12-13T120000.01.log'
        self.write(name, [
            ev(0, 'LaunchSRV', SRVType='mev_rhino', ID=17, PlayerControlled=True),
            ev(1, 'SupercruiseExit', StarSystem=SYSTEM, Body=body('3 e'), BodyType='Planet'),
            refined(2),
            ev(3, 'Shutdown'),
        ])
        self.write('Journal.2026-12-13T130000.01.log', [
            ev(30, 'LoadGame', Ship='MEV_Rhino', Ship_Localised='SRV Rhino', ShipID=17),
            ev(31, 'Location', StarSystem=SYSTEM, Body=body('3 e'), BodyType='Planet', InSRV=True),
            refined(32), refined(33),
        ])
        catch_up(self.db, self.journals)
        catch_up(self.db, self.journals)
        self.assertEqual(self.tonnes(), {('3 e', 'Helium'): 3})
        self.write('Journal.2026-12-13T130000.01.log', [refined(34), ev(35, 'DockSRV', ID=17), refined(36)],
                   mode='a')
        catch_up(self.db, self.journals)
        self.assertEqual(self.tonnes(), {('3 e', 'Helium'): 4})

    def test_no_planet_means_no_tonnes(self):
        self.write('Journal.2026-12-13T120000.01.log', [
            ev(0, 'LoadGame', Ship='MEV_Rhino', ShipID=17),
            ev(1, 'Location', StarSystem=SYSTEM, Body='Some Station', BodyType='Station', InSRV=True),
            refined(2),
            ev(3, 'FSDJump', StarSystem='Elsewhere'),
            refined(4),
        ])
        catch_up(self.db, self.journals)
        self.assertEqual(self.tonnes(), {})

    def test_existing_asteroid_log_still_backfills_surface_tonnes(self):
        self.write('Journal.2026-12-13T120000.01.log', [
            ev(0, 'LoadGame', Ship='MEV_Rhino', ShipID=17),
            ev(1, 'Location', StarSystem=SYSTEM, Body=body('3 e'), BodyType='Planet', InSRV=True),
            refined(2),
        ])
        catch_up(self.db, self.journals)
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute('DROP TABLE surface_mined')
            conn.execute('DROP TABLE surface_mined_offsets')
            conn.execute('DROP TABLE surface_mined_state')
        catch_up(self.db, self.journals)
        self.assertEqual(self.tonnes(), {('3 e', 'Helium'): 1})

    def test_missing_table_reads_as_nothing_mined(self):
        self.assertEqual(surface_mined(self.db), {})

    @unittest.skipUnless(all(p.is_dir() for p in PLAYER_JOURNALS), 'player journals not present')
    def test_player_rhino_runs_replay(self):
        for folder in PLAYER_JOURNALS:
            for path in folder.glob('Journal.*.log'):
                shutil.copy(path, self.journals)
        catch_up(self.db, self.journals)
        with closing(sqlite3.connect(self.db)) as conn:
            rows = {(s, b, m): t for s, b, m, t in conn.execute(
                'SELECT system_name, body_name, mineral, tonnes FROM surface_mined')}
        self.assertEqual(rows, {('HIP 61744', '3 e', 'Helium'): 760,
                                ('HIP 61744', '3 e', 'Low Temperature Diamonds'): 195})


class MinedTextChecks(unittest.TestCase):
    def test_total_leads_and_minerals_largest_first(self):
        from surface_mining_view import SurfaceMiningMixin
        import localization
        localization.get_abbr = lambda name: {'Low Temperature Diamonds': 'LTD'}.get(name, name)
        text = SurfaceMiningMixin._sm_mined_text
        self.assertEqual(text({}), '')
        self.assertEqual(text({'Low Temperature Diamonds': 105}), '105 t LTD')
        self.assertEqual(text({'Low Temperature Diamonds': 195, 'Helium': 1760}), '1,955 t: Helium 1,760, LTD 195')
        self.assertEqual(SurfaceMiningMixin._sm_date_text(''), '')
        self.assertRegex(SurfaceMiningMixin._sm_date_text('2026-12-13T12:08:00Z'), r'^2026-12-1[34] \d\d:\d\d$')


class SavedBodySearchChecks(unittest.TestCase):
    def test_any_distance_favourites_and_unknown_coordinates(self):
        from unittest.mock import patch
        from user_database import UserDatabase
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            with patch.object(UserDatabase, '_run_migrations'):
                db = UserDatabase(db_path=os.path.join(tmp, 'user_data.db'))
            row = dict(body_type='Icy body', volcanism=None, mining_locations=5, distance_ls=10.0, source='spansh',
                       updated_at='2026-12-13T12:00:00Z', system_address=None, body_id=None)
            db.upsert_surface_bodies([
                dict(row, system_name='Near', body_name='1', x_coord=1.0, y_coord=0.0, z_coord=0.0),
                dict(row, system_name='Far', body_name='2', x_coord=500.0, y_coord=0.0, z_coord=0.0),
                dict(row, system_name='Nowhere', body_name='3', x_coord=None, y_coord=None, z_coord=None),
            ])
            db.set_surface_favourite('Far', '2', True)
            ref = {'x': 0.0, 'y': 0.0, 'z': 0.0}
            self.assertEqual([r['system_name'] for r in db.search_surface_bodies(ref, 30)], ['Near'])
            self.assertEqual([(r['system_name'], r['distance']) for r in db.search_surface_bodies(ref, None)],
                             [('Near', 1.0), ('Far', 500.0), ('Nowhere', None)])
            self.assertEqual([r['system_name'] for r in db.search_surface_bodies(None, None, favourites_only=True)],
                             ['Far'])


class HotspotFilterLockChecks(unittest.TestCase):
    def test_lock_greys_filters_and_restores_each_state(self):
        import tkinter as tk
        from tkinter import ttk
        from surface_mining_view import SurfaceMiningMixin
        from ui.themed_checkbox import ThemedCheckbutton
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest('no display')
        root.withdraw()
        self.addCleanup(root.destroy)
        frame = tk.Frame(root)
        buttons = tk.Frame(frame)
        search = tk.Button(buttons, text='Search')
        view = types.SimpleNamespace(system_entry=ttk.Entry(frame), _ref_system_label=ttk.Label(frame, text='Ref'),
                                     _rf_search_buttons=buttons, _rf_search_frame=frame)
        combo = ttk.Combobox(frame, state='readonly')
        grey_box = ThemedCheckbutton(frame, text='Ring Search', state='disabled')
        more = tk.Frame(frame)
        reset = tk.Button(more, text='Reset')
        label = ttk.Label(frame, text='Mineral', foreground='#ff8c00')
        lock = lambda on: SurfaceMiningMixin._sm_lock_hotspot_filters(view, on)
        lock(True)
        lock(True)
        self.assertEqual([str(w.cget('state')) for w in (combo, reset, grey_box, search, view.system_entry)],
                         ['disabled', 'disabled', 'disabled', 'normal', 'normal'])
        self.assertNotIn(str(label.cget('state')), ('disabled',))
        self.assertNotEqual(str(label.cget('foreground')), '#ff8c00')
        lock(False)
        self.assertEqual([str(w.cget('state')) for w in (combo, reset, grey_box)], ['readonly', 'normal', 'disabled'])
        self.assertEqual((str(label.cget('state')), str(label.cget('foreground'))), ('normal', '#ff8c00'))


class SrvLoginShipChecks(unittest.TestCase):
    def test_login_inside_an_srv_keeps_the_ship(self):
        from cargo_monitor import CargoMonitor
        m = types.SimpleNamespace(ship_id=9, ship_name='Driller', ship_ident='SRS-11', ship_type='Panther Clipper Mk II',
                                  commander_id=None, ship_type_map={})
        update = CargoMonitor._update_ship_info
        self.assertFalse(update(m, {'event': 'LoadGame', 'FID': 'F1', 'Ship': 'MEV_Rhino',
                                    'Ship_Localised': 'SRV Rhino', 'ShipID': 17}))
        self.assertEqual((m.commander_id, m.ship_id, m.ship_type), ('F1', 9, 'Panther Clipper Mk II'))
        self.assertTrue(update(m, {'event': 'Loadout', 'Ship': 'lakonminer', 'ShipID': 13, 'ShipName': 'X'}))
        self.assertEqual(m.ship_id, 13)


if __name__ == '__main__':
    unittest.main()
