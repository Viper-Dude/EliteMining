"""Check the VR window with real windows and temporary settings: style, content, clearing, errors and closing.

Opens a few small windows on the screen for a moment.
"""

import ast
import contextlib
import ctypes
import io
import json
import logging
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'app'), str(ROOT / 'scripts' / 'fixtures')]

with contextlib.redirect_stdout(io.StringIO()):
    import config

# Before any other app module is imported, so nothing can read or write the real settings
_SETTINGS = tempfile.TemporaryDirectory()
config.CONFIG_FILE = str(Path(_SETTINGS.name) / 'config.json')
Path(config.CONFIG_FILE).write_text('{}', encoding='utf-8')

import localization  # noqa: E402
import overlays  # noqa: E402
import vr_window  # noqa: E402
from app_preferences import PreferencesMixin  # noqa: E402
from best_minerals_view import BestMineralsMixin  # noqa: E402
from cargo_overlay_holds import HOLDS  # noqa: E402
from prospector_overlay import ProspectorOverlayMixin  # noqa: E402
from ring_finder_auto import RingFinderAutoMixin  # noqa: E402

GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_CAPTION = 0x00C00000
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_LAYERED = 0x8, 0x80, 0x80000
SAVED_CARGO_TEXT = json.loads((ROOT / 'scripts/fixtures/cargo_overlay_text.json').read_text(encoding='utf-8'))


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


def main_methods(*names):
    """The named App methods from main.py, without importing it."""
    tree = ast.parse((ROOT / 'app/main.py').read_text(encoding='utf-8-sig'))
    app = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'App')
    methods = [n for n in app.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(methods) == len(names)
    namespace = dict(json=json, sys=sys, log=logging.getLogger('EliteMining'),
                     is_game_focused=lambda: False, _find_game_window_rect=lambda: None,
                     _foreground_window_title=lambda: '')
    exec(compile(ast.Module(body=methods, type_ignores=[]), 'main.py', 'exec'), namespace)
    return {name: namespace[name] for name in names}


class App(PreferencesMixin, tk.Tk):
    """The parts of the real App that the VR window works with."""

    def __init__(self):
        super().__init__()
        self.withdraw()
        for name in ('text_overlay_enabled', 'cargo_show_in_overlay', 'overlay_only_mining_session',
                     'overlay_only_game_focused', 'hide_overlays_in_supercruise', 'vr_window_enabled'):
            setattr(self, name, tk.BooleanVar(self, value=False))
        for name in ('cargo_overlay_show_eta', 'cargo_overlay_show_value'):
            setattr(self, name, tk.BooleanVar(self, value=True))
        self.auto_prices_overlay_duration = tk.IntVar(self, value=20)
        self.vr_window_text_size = tk.StringVar(self, value='Normal')
        self.text_overlay = Mock(overlay_enabled=False, _is_showing=False)
        self.cargo_text_overlay = Mock(overlay_enabled=False)
        self.cargo_monitor = SimpleNamespace(**vars(HOLDS['mining'][0]), last_cargo_mtime=1, status_json_path='')
        self.prospector_panel = Prospector(self)
        self._sc_seeded, self._in_supercruise = True, False
        self._update_integrated_cargo_display = Mock()
        self.vr_window = vr_window.VrWindow(self)
        self._load_vr_window_preference()
        self.vr_window_enabled.trace('w', self._on_vr_window_toggle)
        self.vr_window_text_size.trace('w', self._on_vr_window_text_size_change)
        self.ring_finder = Finder(self)


for _name, _method in main_methods(
        '_log_overlay_error_once', '_periodic_integrated_cargo_update', '_cargo_overlay_figures').items():
    setattr(App, _name, _method)


class Prospector(ProspectorOverlayMixin):
    def __init__(self, app):
        self.main_app, self.text_overlay = app, app.text_overlay
        self.session_active = True
        self.live_tph, self.cargo_full_eta_text, self.cargo_value_credits = 412.6, '23 min', 34_560_000


class Finder(RingFinderAutoMixin, BestMineralsMixin):
    def __init__(self, app):
        self.prospector_panel, self.parent = app.prospector_panel, app
        self.prefetch_prices_var = tk.BooleanVar(app, value=True)
        self.auto_search_var = tk.BooleanVar(app, value=False)
        self.prices_overlay_var = tk.BooleanVar(app, value=False)
        self.vars_dir = _SETTINGS.name
        self.last_monitored_system, self.systems_data = None, {}
        self._bp_new_request = self._show_best_prices = self._schedule_auto_return = Mock()
        self._prefetch_prices_new_system = Mock()

    def _format_material_for_display(self, name):
        return name

    def journal(self, event, system):
        with quiet():
            self._check_journal_event_for_auto_search({'event': event, 'StarSystem': system})


def prices(system):
    return [('Platinum', {'sellPrice': 250_000, 'systemName': system, 'stationName': 'Near Port'}, []),
            ('Painite', {'sellPrice': 400_000, 'systemName': 'Elsewhere', 'stationName': 'Far Port'}, [])]


@unittest.skipUnless(sys.platform == 'win32', 'the VR window is Windows only')
class VrWindowChecks(unittest.TestCase):
    def setUp(self):
        self.settings(vr_window_geometry='700x700+60+60')
        with quiet():
            localization.init(language='en')
        focus = patch.object(vr_window, 'is_game_focused', return_value=False)
        focus.start()
        self.addCleanup(focus.stop)
        self.app = App()
        self.addCleanup(self.app.destroy)
        self.vr = self.app.vr_window
        self.addCleanup(self.vr.close)
        self.prospector, self.finder = self.app.prospector_panel, self.app.ring_finder

    @staticmethod
    def settings(**values):
        """Replace the settings file, as if the app had been closed in between."""
        config._cache_dirty, config._cached_config = False, {}
        config._last_load_time = config._last_save_time = 0
        Path(config.CONFIG_FILE).write_text(json.dumps(values), encoding='utf-8')

    def saved(self, key):
        config.flush_config()
        return json.loads(Path(config.CONFIG_FILE).read_text(encoding='utf-8')).get(key)

    def open(self):
        self.app.vr_window_enabled.set(True)
        self.assertIsNotNone(self.vr.window)
        self.app.update()

    def refresh(self):
        with patch.object(self.app, 'after') as after:
            self.app._periodic_integrated_cargo_update()
        after.assert_called_once_with(2000, self.app._periodic_integrated_cargo_update)
        self.app.update()

    def text(self):
        self.app.update()
        canvas = self.vr.canvas
        return '\n'.join(canvas.itemcget(item, 'text') for item in canvas.find_all())

    def fire(self, standard='', summary='Low — No materials reported — Remaining 100.00%',
             materials='Water 5.8%, Bertrandite 9.1%', core=''):
        with quiet():
            self.prospector._show_prospector_overlay_or_standard(
                standard, summary, materials, 'Low — Remaining 100.00%', core)

    # -- window
    def style(self):
        hwnd = ctypes.c_void_p(int(self.vr.window.wm_frame(), 16))
        self.assertTrue(ctypes.windll.user32.IsWindowVisible(hwnd))
        return [ctypes.windll.user32.GetWindowLongW(hwnd, index) for index in (GWL_STYLE, GWL_EXSTYLE)]

    def test_ordinary_window_that_stays_the_same(self):
        self.open()
        frame, size = self.vr.window.wm_frame(), self.vr.window.geometry()
        for change in (lambda: None, self.fire, self.refresh, lambda: self.app.vr_window_text_size.set('Large')):
            change()
            self.app.update()
            style, extended = self.style()
            self.assertEqual(style & WS_CAPTION, WS_CAPTION)
            self.assertFalse(extended & (WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_LAYERED))
            self.assertEqual((self.vr.window.wm_frame(), self.vr.window.geometry()), (frame, size))
        self.assertEqual(self.vr.window.title(), 'VR Mining Panel')
        self.assertFalse(self.vr.window.wm_transient())

    def test_same_title_in_both_languages(self):
        titles = set()
        for language in ('en', 'de'):
            with quiet():
                localization.init(language=language)
            titles.add(localization.t('settings.vr_window_title'))
        self.assertEqual(titles, {'VR Mining Panel'})

    def test_opening_leaves_the_focus_alone(self):
        foreground = ctypes.windll.user32.GetForegroundWindow
        before = foreground()
        self.open()
        self.assertNotEqual(foreground(), int(self.vr.window.wm_frame(), 16))
        self.assertEqual(foreground(), before)

    # -- cargo
    def test_desktop_cargo_text_is_unchanged(self):
        for language in ('en', 'de'):
            with quiet():
                localization.init(language=language)
            for name, (hold, tph, eta, value) in HOLDS.items():
                overlay = overlays.CargoTextOverlay()
                overlay.overlay_enabled, overlay._placed_rect = True, (0, 0, 9, 9)
                overlay.overlay_window, overlay._ensure_alive, overlay._draw_text = Mock(), Mock(), Mock()
                with patch.object(overlays, '_find_game_window_rect', return_value=(0, 0, 9, 9)), \
                        patch.object(overlay, 'focus_blocked', return_value=False):
                    overlay.update_cargo(hold, tph, eta, value)
                with self.subTest(language=language, hold=name):
                    overlay._draw_text.assert_called_once_with(SAVED_CARGO_TEXT[f'{language}/{name}'])

    def test_cargo_with_desktop_overlays_off(self):
        self.open()
        self.app.cargo_monitor.cargo_items = {'Platinum': 77}
        self.refresh()
        text = self.text()
        for expected in ('332/512t', '413 t/hr', '23 min', '34.6 M cr', '77 t'):
            self.assertIn(expected, text)
        self.app.cargo_text_overlay.update_cargo.assert_not_called()

        self.app.cargo_overlay_show_eta.set(False)
        self.app.cargo_overlay_show_value.set(False)
        self.refresh()
        self.assertNotIn('23 min', self.text())
        self.assertNotIn('34.6', self.text())

    def test_hide_rules_do_not_reach_the_vr_window(self):
        self.app.overlay_only_mining_session.set(True)
        self.app.hide_overlays_in_supercruise.set(True)
        self.app._in_supercruise, self.prospector.session_active = True, False
        self.open()
        self.refresh()
        self.assertIn('332/512t', self.text())
        self.assertTrue(self.app.cargo_text_overlay._game_hidden)

    def test_empty_hold_shows_only_once_cargo_was_reported(self):
        cargo = self.app.cargo_monitor
        cargo.cargo_items, cargo.current_cargo, cargo.last_cargo_mtime = {}, 0, 0
        self.open()
        self.assertEqual(self.text(), 'Waiting for mining data')
        cargo.last_cargo_mtime = 1
        self.refresh()
        self.assertIn('0/512t', self.text())

    # -- prospector
    def test_every_result_in_standard_mode_without_speech(self):
        config.update_config_values({'overlay_mode': 'standard', 'prospector_show_all': False})
        self.open()
        self.fire(core='Alexandrite')
        text = self.text()
        for expected in ('LIMPET (PROSPECTOR)', 'REMAINING: 100.00%', 'CONTENT: LOW', 'CORE DETECTED: ALEXANDRITE'):
            self.assertIn(expected, text)
        self.assertNotIn('BERTRANDITE', text)  # below the threshold
        self.app.text_overlay.show_message.assert_not_called()

        config.update_config_value('prospector_show_all', True)
        self.fire()
        self.assertIn('BERTRANDITE 9.1%', self.text())
        self.assertNotIn('CORE DETECTED', self.text())

    def test_result_from_before_opening_is_shown(self):
        self.fire()
        self.open()
        self.assertIn('LIMPET (PROSPECTOR)', self.text())

    # -- prices
    def test_prices_and_the_in_system_option(self):
        self.open()
        self.finder._present_auto_prices('Sol', prices('Sol'), [], {})
        lines = self.text().split('\n')
        heading = next(i for i, line in enumerate(lines) if line.startswith('BEST PRICES'))
        self.assertIn('SOL', lines[heading])
        self.assertIn('PAINITE', lines[heading + 1])
        self.assertIn('(Elsewhere)', lines[heading + 1])
        self.assertIn('PLATINUM', lines[heading + 2])
        self.assertNotIn('(Sol)', lines[heading + 2])

        config.save_pp_mode(True)
        self.refresh()
        self.assertIn('IN-SYSTEM', self.text())

    def test_jump_clears_the_previous_system(self):
        for event in ('FSDJump', 'CarrierJump', 'Location'):
            with self.subTest(event=event):
                self.open()
                self.finder.journal('FSDJump', 'Sol')
                self.fire()
                self.finder._present_auto_prices('Sol', prices('Sol'), [], {})
                self.finder.journal('Location', 'Sol')  # a login in the same system keeps them
                self.assertIn('BEST PRICES', self.text())
                self.assertIn('LIMPET', self.text())

                # Also with Auto-Search and Auto Prices off, where the handler returns early
                self.finder.prefetch_prices_var.set(False)
                self.finder.journal(event, 'No Hotspots Here')
                self.finder.prefetch_prices_var.set(True)
                self.assertNotIn('BEST PRICES', self.text())
                self.assertNotIn('LIMPET (', self.text())
                self.assertIn('332/512t', self.text())

    def test_first_login_event_keeps_the_result(self):
        self.open()
        self.fire()
        self.finder.journal('Location', 'Sol')
        self.assertIn('LIMPET (', self.text())

    def test_late_prices_are_ignored(self):
        self.open()
        self.finder.journal('FSDJump', 'Sol')
        self.finder.journal('FSDJump', 'Achenar')
        self.finder._present_auto_prices('Sol', prices('Sol'), [], {})
        self.assertNotIn('BEST PRICES', self.text())

    def test_turning_auto_prices_off_clears_them(self):
        self.open()
        self.finder._present_auto_prices('Sol', prices('Sol'), [], {})
        self.assertIn('BEST PRICES', self.text())
        self.finder.prefetch_prices_var.set(False)
        self.finder._save_prefetch_prices_state()
        self.assertNotIn('BEST PRICES', self.text())

    # -- errors
    def test_vr_failure_leaves_the_rest_running(self):
        self.open()
        self.app.text_overlay_enabled.set(True)
        self.app.cargo_text_overlay.overlay_enabled = True
        with patch.object(self.vr, '_draw', side_effect=RuntimeError('draw')), \
                patch.object(vr_window, 'cargo_text_lines', side_effect=RuntimeError('text')), \
                self.assertLogs('EliteMining', 'ERROR') as logs:
            self.refresh()
            self.fire()
            self.finder._present_auto_prices('Sol', prices('Sol'), [], {})
            self.finder.journal('FSDJump', 'Achenar')
        self.app.cargo_text_overlay.update_cargo.assert_called_once()
        self.app.text_overlay.show_message.assert_called_once()
        self.assertEqual(self.finder.last_monitored_system, 'Achenar')
        self.assertTrue(all('VR window' in line for line in logs.output))

    def test_desktop_failure_leaves_the_vr_window_running(self):
        self.open()
        self.app.text_overlay_enabled.set(True)
        self.app.cargo_text_overlay.overlay_enabled = True
        self.app.cargo_text_overlay.update_cargo.side_effect = RuntimeError('overlay')
        self.app.text_overlay.show_message.side_effect = RuntimeError('overlay')
        self.app.cargo_monitor.cargo_items = {'Platinum': 78}
        with self.assertLogs(level='ERROR'):
            self.refresh()
            self.fire()
        self.assertIn('78 t', self.text())
        self.assertIn('LIMPET (', self.text())

    # -- closing
    def test_x_turns_the_setting_off(self):
        self.open()
        self.assertTrue(self.saved('vr_window_enabled'))
        self.app.tk.call(*self.app.tk.splitlist(self.vr.window.protocol('WM_DELETE_WINDOW')))
        self.assertIsNone(self.vr.window)
        self.assertFalse(self.app.vr_window_enabled.get())
        self.assertFalse(self.saved('vr_window_enabled'))

    def test_closing_the_app_keeps_setting_and_position(self):
        self.open()
        self.vr.window.geometry('520x430+90+110')
        self.app.update()
        self.vr.close()
        self.assertTrue(self.saved('vr_window_enabled'))
        self.assertEqual(self.saved('vr_window_geometry'), '520x430+90+110')
        self.vr.apply()
        self.app.update()
        self.assertEqual(self.vr.window.geometry(), '520x430+90+110')

    def test_position_on_a_missing_screen(self):
        # Inside the ±10,000 pixels the main window accepts
        config.update_config_value('vr_window_geometry', '600x500+9000+9000')
        self.open()
        window = self.vr.window
        self.assertEqual((window.winfo_width(), window.winfo_height()), (600, 500))
        self.assertTrue(0 <= window.winfo_x() < self.app.winfo_screenwidth())
        self.assertTrue(0 <= window.winfo_y() < self.app.winfo_screenheight())

    # -- settings page
    def test_shared_options_stay_usable_with_desktop_overlays_off(self):
        self.app._auto_prices_in_system_cb, self.app._auto_prices_overlay_cb = Mock(), Mock()
        self.app._cargo_line_widgets = [Mock()]

        def state(widget):
            return widget.config.call_args.kwargs['state']

        for enabled, expected in ((True, 'normal'), (False, 'disabled')):
            self.app.vr_window_enabled.set(enabled)
            self.assertEqual(state(self.app._auto_prices_in_system_cb), expected)
            self.assertEqual(state(self.app._cargo_line_widgets[0]), expected)
            self.assertEqual(state(self.app._auto_prices_overlay_cb), 'disabled')


class FittingChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with quiet():
            localization.init(language='en')

    def fit(self, blocks, lines):
        return [row for row, _heading in vr_window.fit_blocks(blocks, lines)]

    def test_rows_become_more_and_the_rest_stays(self):
        blocks = [(['A'], ['a1', 'a2', 'a3', 'a4', 'a5'], ['end']), (['B'], ['b1', 'b2'], [])]
        self.assertEqual(self.fit(blocks, 11), ['A', 'a1', 'a2', 'a3', 'a4', 'a5', 'end', '', 'B', 'b1', 'b2'])
        self.assertEqual(self.fit(blocks, 9), ['A', 'a1', 'a2', '+3 more', 'end', '', 'B', 'b1', 'b2'])

    def test_never_more_lines_than_fit(self):
        blocks = [(['A'], ['a'] * 9, ['x', 'y']), (['B'], ['b'] * 30, []), (['C'], ['c'] * 5, [])]
        for lines in range(1, 55):
            self.assertLessEqual(len(self.fit(blocks, lines)), lines)

    def test_long_station_is_shortened_before_its_system(self):
        row = ('PAINITE 400,000 CR  ', 'A Very Long Station Name', ' (Sol)')
        self.assertEqual(vr_window.fit_text(row, 36, len), 'PAINITE 400,000 CR  A Very Lo… (Sol)')
        self.assertEqual(vr_window.fit_text(row, 99, len), ''.join(row))
        for width in range(1, 60):
            self.assertLessEqual(len(vr_window.fit_text(row, width, len)), width)


def tearDownModule():
    _SETTINGS.cleanup()


if __name__ == '__main__':
    unittest.main()
