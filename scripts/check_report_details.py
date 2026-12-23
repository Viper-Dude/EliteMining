import contextlib
import csv
from datetime import datetime
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))

from localization import t
from mining_statistics import SessionAnalytics, _read_session_report
from prospector_panel import ProspectorPanel
import report_details_view as rd

STAMP = '2026-11-16T12:00:00'
FILE = 'Session_2026-11-16_12-00-00_Sol_A_Ring.txt'
FIELDS = rd.CSV_FIELDS

REPORT = """Session: Sol — A Ring — 01:00:00 — Total 110t (Single Session)
Ship: My Cutter (ABC-123) - Cutter
Ring Type: Metallic

=== REFINED MINERALS ===
 - Platinum 100t (100.00 t/hr)

=== MINERAL ANALYSIS ===
Asteroids Prospected: 20
Minerals Tracked: 2
Total Material Hits: 12
Hit Rate: 50.0% (asteroids with valuable minerals)

--- Mineral Performance ---
Platinum:
  • Average: 30.0%
  • Best: 40.0%
  • Hits: 10
  • Core Hits: 1
  • Tons: 100.0t
  • Tons/Hit: 10.00t/hit
Painite:
  • Average: 20.0%
  • Best: 25.0%
  • Hits: 2
  • Tons: 0.0t

Overall Quality: 28.0% average yield
Best Performer: Platinum (30.0% avg, 10x finds)

=== ASTEROID YIELD DISTRIBUTION ===
Ticked minerals combined per asteroid
None: 6
Under 10%: 2
10-20%: 3
20-30%: 4
30-40%: 3
40% and up: 1
Core: 1
Median Asteroid: 15.0%
Best Asteroid: 46.5%

=== MINERAL DISTRIBUTION ===
Every mineral found, out of 20 asteroids
Platinum: found 12/20; Under 10%: 1; 10-20%: 3; 20-30%: 4; 30-40%: 3; 40% and up: 1
Osmium: found 5/20; Under 10%: 2; 10-20%: 3; 20-30%: 0; 30-40%: 0; 40% and up: 0

=== CARGO MATERIAL BREAKDOWN ===
Prospector Limpets Used: 20
Materials Collected: 1 types

Platinum: 100.0t (100.0 t/hr)

=== ENGINEERING MATERIALS COLLECTED ===

Grade 1 (Very Common):
  Iron: 45

Total Engineering Materials: 45 pieces

=== REFINED CARGO TRACKING ===
Refined Materials: 1 types

Platinum: 10.0t

Total Refined: 10.0t
=== SESSION COMMENT ===
Old comment
"""


def setUpModule():
    folder = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(folder.cleanup)
    config_path = Path(folder.name) / 'config.json'
    config_path.write_text('{}', encoding='utf-8')
    config_patch = patch('config.CONFIG_FILE', str(config_path))
    config_patch.start()
    unittest.addModuleCleanup(config_patch.stop)
    language_patch = patch('localization._load_saved_language', return_value='en')
    language_patch.start()
    unittest.addModuleCleanup(language_patch.stop)


def csv_row(stamp=STAMP, body='A Ring', breakdown='Platinum: 110.0t (30.0%)'):
    return dict(timestamp_utc=stamp, system='Sol', body=body, elapsed='01:00:00', total_tons='110',
                overall_tph='110', asteroids_prospected='20', materials_tracked='2', hit_rate_percent='50',
                avg_quality_percent='Pt: 30.0%', total_average_yield='28', best_material='Platinum',
                materials_breakdown=breakdown, material_tph_breakdown='Platinum: 110.0',
                prospectors_used='20', engineering_materials='Iron:45', comment='Old comment', commander='')


def write_csv(folder, rows):
    with (Path(folder) / 'sessions_index.csv').open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def write_csv_with_extra_columns(folder, rows):
    with (Path(folder) / 'sessions_index.csv').open('w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow([*FIELDS, 'total_finds', 'custom_field'])
        for row in rows:
            writer.writerow([*(row[field] for field in FIELDS), '12', 'custom value', 'surplus value'])


def read_csv(folder):
    with (Path(folder) / 'sessions_index.csv').open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def section(text, name):
    span = rd._find_section(text, name)
    return text[span[1]:span[2]] if span else None


class FileChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.txt = self.dir / FILE
        self.txt.write_text(REPORT, encoding='utf-8')
        _read_session_report.cache_clear()

    def save(self, changes, minerals, seconds=3600, pcts=None):
        return rd.save_report_corrections(str(self.dir), str(self.dir / 'sessions_index.csv'), str(self.txt),
                                          STAMP, changes, minerals, seconds, pcts or {'Platinum': 30.0},
                                          now=datetime(2026, 11, 29, 10, 0))

    def test_corrections_rewrite_owned_parts_only(self):
        changes = {'body': 'B Ring', 'ship': 'New Ship', 'duration': '02:00:00', 'prospectors': 7,
                   'comment': 'Line one\nLine two', 'minerals': {'Platinum': 120.0, 'Painite': 10.0}}
        out = rd.apply_report_corrections(REPORT, changes, changes['minerals'], 7200, '2026-11-29 10:00')
        lines = out.split('\n')
        self.assertEqual(lines[0], 'Session: Sol — B Ring — 02:00:00 — Total 130t (Single Session)')
        self.assertEqual(lines[1:4], ['Ship: New Ship', 'Ring Type: Metallic', 'Edited: 2026-11-29 10:00'])
        self.assertEqual(section(out, 'REFINED MINERALS'),
                         ' - Painite 10t (5.00 t/hr)\n - Platinum 120t (60.00 t/hr)\n\n')
        self.assertIn('Platinum:\n  • Average: 30.0%\n  • Best: 40.0%\n  • Hits: 10\n  • Core Hits: 1\n'
                      '  • Tons: 120.0t\n  • Tons/Hit: 12.00t/hit\nPainite:', out)
        self.assertIn('  • Hits: 2\n  • Tons: 10.0t\n  • Tons/Hit: 5.00t/hit\n\nOverall Quality', out)
        self.assertEqual(section(out, 'CARGO MATERIAL BREAKDOWN'),
                         'Prospector Limpets Used: 7\nMaterials Collected: 2 types\n\n'
                         'Platinum: 120.0t (60.0 t/hr)\nPainite: 10.0t (5.0 t/hr)\n\n')
        self.assertIsNone(section(out, 'REFINED CARGO TRACKING'))
        self.assertEqual(section(out, 'ENGINEERING MATERIALS COLLECTED'),
                         section(REPORT, 'ENGINEERING MATERIALS COLLECTED'))
        for keep in ('Asteroids Prospected: 20', 'Hit Rate: 50.0%', 'Overall Quality: 28.0%', 'Best Performer: Platinum'):
            self.assertIn(keep, out)
        self.assertEqual(section(out, 'ASTEROID YIELD DISTRIBUTION'), section(REPORT, 'ASTEROID YIELD DISTRIBUTION'))
        self.assertEqual(section(out, 'MINERAL DISTRIBUTION'), section(REPORT, 'MINERAL DISTRIBUTION'))
        self.assertTrue(out.endswith('=== SESSION COMMENT ===\nLine one\nLine two\n'))

    def test_text_only_changes_leave_numbers_alone(self):
        out = rd.apply_report_corrections(REPORT, {'comment': ''}, {'Platinum': 110.0}, 3600, 'x')
        self.assertNotIn('SESSION COMMENT', out)
        for name in ('REFINED MINERALS', 'CARGO MATERIAL BREAKDOWN', 'REFINED CARGO TRACKING'):
            self.assertEqual(section(out, name), section(REPORT, name))
        self.assertTrue(out.startswith('Session: Sol — A Ring — 01:00:00 — Total 110t'))
        out = rd.apply_report_corrections(REPORT, {'prospectors': 3}, {'Platinum': 110.0}, 3600, 'x')
        self.assertIn('Prospector Limpets Used: 3\nMaterials Collected: 1 types', out)
        self.assertIsNotNone(section(out, 'REFINED CARGO TRACKING'))

    def test_report_minerals_merge_refinery_like_rebuild(self):
        self.assertEqual(rd.minerals_from_report(REPORT), {'Platinum': 110.0})
        self.assertEqual(rd.parse_breakdown('Platinum: 12.0t (45.3%); Low Temperature Diamonds: 3.0t'),
                         {'Platinum': (12.0, 45.3), 'Low Temperature Diamonds': (3.0, None)})
        self.assertEqual(rd.parse_duration('1:05:09'), 3909)
        self.assertIsNone(rd.parse_duration('1:75:00'))
        self.assertEqual(rd.format_duration(3909), '01:05:09')

    def test_save_updates_csv_row_only_and_keeps_yield(self):
        other = csv_row('2026-11-15T12:00:00', 'C Ring', 'Painite: 5.0t')
        write_csv(self.dir, [other, csv_row()])
        self.save({'minerals': {'Platinum': 120.0, 'Painite': 6.0}}, {'Platinum': 120.0, 'Painite': 6.0})
        first, edited = read_csv(self.dir)
        self.assertEqual(first, other)
        self.assertEqual(edited['materials_breakdown'], 'Platinum: 120.0t (30.0%); Painite: 6.0t')
        self.assertEqual(float(edited['total_tons']), 126.0)
        self.assertEqual(float(edited['overall_tph']), 126.0)
        self.assertEqual(edited['material_tph_breakdown'], 'Painite: 6.0, Platinum: 120.0')
        self.assertEqual(edited['comment'], 'Old comment')

    def test_rebuild_from_edited_report_gives_same_numbers(self):
        write_csv(self.dir, [csv_row()])
        self.save({'minerals': {'Platinum': 115.0}, 'duration': '00:30:00', 'prospectors': 9},
                  {'Platinum': 115.0}, seconds=1800)
        after_edit = read_csv(self.dir)[0]
        (self.dir / 'sessions_index.csv').unlink()
        panel = SimpleNamespace(reports_dir=str(self.dir), _refresh_reports_tab=Mock(),
                                _refresh_session_statistics=Mock(), _set_status=Mock())
        for name in ('_rebuild_csv_from_files_tab', '_normalize_material_key', '_is_summary_entry'):
            setattr(panel, name, getattr(ProspectorPanel, name).__get__(panel))
        with contextlib.redirect_stdout(io.StringIO()):
            panel._rebuild_csv_from_files_tab(str(self.dir / 'sessions_index.csv'), silent=True)
        rebuilt = read_csv(self.dir)[0]
        self.assertEqual(float(rebuilt['total_tons']), float(after_edit['total_tons']), rebuilt)
        self.assertAlmostEqual(float(rebuilt['overall_tph']), float(after_edit['overall_tph']), places=1)
        self.assertEqual(rebuilt['elapsed'], '00:30:00')
        self.assertEqual(rebuilt['prospectors_used'], '9')
        self.assertIn('Platinum: 115.0t', rebuilt['materials_breakdown'])
        self.assertEqual(rebuilt['material_tph_breakdown'], 'Platinum: 230.0')
        write_csv(self.dir, [dict(rebuilt, total_average_yield='12.5')])
        with contextlib.redirect_stdout(io.StringIO()):
            panel._rebuild_csv_from_files_tab(str(self.dir / 'sessions_index.csv'), silent=True)
        self.assertEqual(read_csv(self.dir)[0]['total_average_yield'], '12.5')

    def _rebuild(self):
        panel = SimpleNamespace(reports_dir=str(self.dir), _refresh_reports_tab=Mock(),
                                _refresh_session_statistics=Mock(), _set_status=Mock())
        for name in ('_rebuild_csv_from_files_tab', '_normalize_material_key', '_is_summary_entry'):
            setattr(panel, name, getattr(ProspectorPanel, name).__get__(panel))
        with contextlib.redirect_stdout(io.StringIO()):
            panel._rebuild_csv_from_files_tab(str(self.dir / 'sessions_index.csv'), silent=True)

    def test_rebuild_keeps_rows_without_report_and_exact_tons(self):
        orphan = csv_row('2026-11-15T12:00:00', 'C Ring')
        write_csv(self.dir, [orphan, dict(csv_row(), total_tons='110.5', overall_tph='110.5')])
        self._rebuild()
        kept, rebuilt = read_csv(self.dir)
        self.assertEqual(kept, orphan)
        self.assertEqual(rebuilt['total_tons'], '110.5')
        self.assertEqual(rebuilt['overall_tph'], '110.5')

    def test_startup_rebuilds_only_for_reports_missing_from_the_index(self):
        csv_path = str(self.dir / 'sessions_index.csv')
        panel = SimpleNamespace(reports_dir=str(self.dir), reports_tree_tab=None, _clear_reports_cache=Mock(),
                                _get_csv_path=lambda: csv_path, _rebuild_csv_from_files_tab=Mock(),
                                _set_status=Mock())
        startup = ProspectorPanel._auto_rebuild_csv_on_startup.__get__(panel)
        write_csv(self.dir, [csv_row('2026-11-15T12:00:00', 'C Ring'), csv_row()])
        startup()  # an extra row without a report file is kept, not a reason to rebuild
        panel._rebuild_csv_from_files_tab.assert_not_called()
        write_csv(self.dir, [csv_row('2026-11-15T12:00:00', 'C Ring')])
        startup()
        panel._rebuild_csv_from_files_tab.assert_called_once_with(csv_path, silent=True)

    def test_limpet_only_correction_keeps_cargo_lines(self):
        old = REPORT.replace('Prospector Limpets Used: 20\n', '')
        content = rd.apply_report_corrections(old, {'prospectors': 7}, {'Platinum': 110.0}, 3600, 'now')
        cargo = section(content, 'CARGO MATERIAL BREAKDOWN')
        self.assertTrue(cargo.startswith('Prospector Limpets Used: 7\n'), cargo)
        self.assertIn('Platinum: 100.0t (100.0 t/hr)', cargo)

    def test_correction_adds_a_column_the_index_lacks(self):
        fields = [f for f in FIELDS if f != 'prospectors_used']
        with (self.dir / 'sessions_index.csv').open('w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
            writer.writeheader()
            writer.writerow(csv_row())
        self.save({'prospectors': 7}, {'Platinum': 110.0})
        self.assertEqual(read_csv(self.dir)[0]['prospectors_used'], '7')

    def test_delete_keeps_a_locked_report_and_its_row(self):
        other = 'Session_2026-11-15_12-00-00_Sol_A_Ring.txt'
        (self.dir / other).write_text(REPORT, encoding='utf-8')
        write_csv(self.dir, [csv_row('2026-11-15T12:00:00'), csv_row()])
        real_replace = os.replace

        def replace(source, destination):
            if str(source).endswith(FILE):
                raise PermissionError('open in an editor')
            real_replace(source, destination)

        with patch('report_details_view.os.replace', side_effect=replace), patch('report_details_view.log'):
            deleted, locked = rd.delete_session_reports(str(self.dir), str(self.dir / 'sessions_index.csv'),
                                                        {STAMP, '2026-11-15T12:00:00'})
        self.assertEqual((deleted, locked), ({'2026-11-15T12:00:00'}, {STAMP}))
        self.assertTrue(self.txt.exists())
        self.assertFalse((self.dir / other).exists())
        self.assertEqual([r['timestamp_utc'] for r in read_csv(self.dir)], [STAMP])
        self.assertEqual(list(self.dir.glob('*.deleting')), [])

    def test_backup_once_and_restore(self):
        write_csv(self.dir, [csv_row()])
        self.save({'comment': 'First'}, {'Platinum': 110.0})
        self.save({'comment': 'Second'}, {'Platinum': 110.0})
        txt_backup, row_backup = rd.backup_paths(str(self.dir), str(self.txt))
        self.assertEqual(Path(txt_backup).read_text(encoding='utf-8'), REPORT)
        self.assertEqual(json.loads(Path(row_backup).read_text(encoding='utf-8'))['comment'], 'Old comment')
        self.assertEqual(read_csv(self.dir)[0]['comment'], 'Second')
        _read_session_report.cache_clear()
        rd.restore_report_original(str(self.dir), str(self.dir / 'sessions_index.csv'), str(self.txt), STAMP)
        # the comment is the player's note, so it survives the restore
        self.assertEqual(self.txt.read_text(encoding='utf-8'), REPORT.replace('Old comment', 'Second'))
        self.assertEqual(read_csv(self.dir)[0], dict(csv_row(), comment='Second'))
        self.assertFalse(rd.has_backup(str(self.dir), str(self.txt)))

    def test_csv_failure_leaves_report_unchanged(self):
        write_csv(self.dir, [csv_row()])
        with patch.object(rd, 'replace_csv_row', side_effect=OSError('locked')):
            with self.assertRaises(OSError):
                self.save({'comment': 'New'}, {'Platinum': 110.0})
        self.assertEqual(self.txt.read_text(encoding='utf-8'), REPORT)
        self.assertEqual(read_csv(self.dir)[0]['comment'], 'Old comment')

    def test_missing_csv_row_writes_nothing(self):
        write_csv(self.dir, [csv_row('2026-11-15T12:00:00')])
        with self.assertRaises(ValueError):
            self.save({'comment': 'New'}, {'Platinum': 110.0})
        self.assertEqual(self.txt.read_text(encoding='utf-8'), REPORT)
        self.assertFalse(rd.has_backup(str(self.dir), str(self.txt)))

    def test_ring_rename_keeps_linked_files(self):
        cards, graphs, detailed = (self.dir / n for n in ('Cards', 'Graphs', 'Detailed Reports'))
        for folder in (cards, graphs, detailed):
            folder.mkdir()
        (cards / 'Session_2026-11-16_12-00-00_Sol_A_Ring_Card.png').write_bytes(b'png')
        (graphs / 'Session_2026-11-16_12-00-00_Sol_A_Ring_Timeline.png').write_bytes(b'png')
        (graphs / 'graph_mappings.json').write_text(json.dumps({'Session_2026-11-16_12-00-00_Sol_A_Ring': {
            'timeline_graph': 'Session_2026-11-16_12-00-00_Sol_A_Ring_Timeline.png'}}), encoding='utf-8')
        (detailed / 'detailed_report_mappings.json').write_text(json.dumps({
            '11/16/26 12:00_Sol_A Ring': 'report.html', f'{STAMP}_Sol_A Ring': 'report.html',
            'other': 'x.html'}), encoding='utf-8')
        (detailed / 'screenshot_mappings.json').write_text(json.dumps({
            '11/16/26 12:00_Sol_A Ring': ['shot.png']}), encoding='utf-8')
        rd.carry_linked_files(str(self.dir), '2026-11-16_12-00-00', 'Sol', '11/16/26 12:00', STAMP, 'A Ring', 'B Ring')
        self.assertTrue((cards / 'Session_2026-11-16_12-00-00_Sol_B_Ring_Card.png').exists())
        self.assertTrue((graphs / 'Session_2026-11-16_12-00-00_Sol_B_Ring_Timeline.png').exists())
        self.assertEqual(json.loads((graphs / 'graph_mappings.json').read_text(encoding='utf-8')), {
            'Session_2026-11-16_12-00-00_Sol_B_Ring': {
                'timeline_graph': 'Session_2026-11-16_12-00-00_Sol_B_Ring_Timeline.png'}})
        self.assertEqual(json.loads((detailed / 'detailed_report_mappings.json').read_text(encoding='utf-8')), {
            '11/16/26 12:00_Sol_B Ring': 'report.html', f'{STAMP}_Sol_B Ring': 'report.html', 'other': 'x.html'})
        self.assertIn('11/16/26 12:00_Sol_B Ring',
                      json.loads((detailed / 'screenshot_mappings.json').read_text(encoding='utf-8')))

    def test_report_from_session_stop_round_trips(self):
        self.txt.unlink()
        cargo = dict(materials_mined={'Platinum': 100}, total_tons_mined=100, session_duration=3600,
                     prospectors_used=4, engineering_materials={})
        monitor = SimpleNamespace(get_live_session_materials=lambda: {'Platinum': 100},
                                  end_session_tracking=lambda: cargo,
                                  user_db=SimpleNamespace(get_ring_type=lambda system, body: None))
        obj = SimpleNamespace(
            reports_dir=str(self.dir), session_active=True, session_paused=False, session_start=datetime.now(),
            main_app=SimpleNamespace(cargo_monitor=monitor), _active_seconds=lambda: 3600,
            session_analytics=SessionAnalytics(), _set_status=Mock(), start_btn=Mock(), stop_btn=Mock(),
            cancel_btn=Mock(), pause_resume_btn=Mock(), session_system=SimpleNamespace(get=lambda: 'Sol'),
            session_body=SimpleNamespace(get=lambda: 'A Ring'), session_mining_body='', session_mining_system='',
            session_elapsed=SimpleNamespace(get=lambda: '01:00:00'),
            session_ship_name='Cutter',
            _write_var_text=Mock(), charts_panel=None, _refresh_reports_tab=Mock(),
            _refresh_session_statistics=Mock(), _set_pending_ring_finder_switch=Mock())
        for name in ('_session_stop', '_save_session_report_with_timestamp', '_update_csv_with_session',
                     '_resolve_session_ring'):
            setattr(obj, name, getattr(ProspectorPanel, name).__get__(obj))
        with contextlib.redirect_stdout(io.StringIO()):
            obj._session_stop(silent=True)
        report = next(self.dir.glob('Session_*.txt'))
        row = read_csv(self.dir)[0]
        self.txt = report
        _read_session_report.cache_clear()
        rd.save_report_corrections(str(self.dir), str(self.dir / 'sessions_index.csv'), str(report),
                                   row['timestamp_utc'], {'minerals': {'Platinum': 90.0}}, {'Platinum': 90.0},
                                   3600, {})
        text = report.read_text(encoding='utf-8')
        self.assertIn('— Total 90t', text.split('\n')[0])
        self.assertIn(' - Platinum 90t (90.00 t/hr)', text)
        self.assertIn('Platinum: 90.0t (90.0 t/hr)', text)
        self.assertEqual(float(read_csv(self.dir)[0]['total_tons']), 90.0)


import report_analysis as ra


class AnalysisChecks(unittest.TestCase):
    # Tons per asteroid captured from the old HTML report generator before it was removed
    TPA_CASES = [
        ('icy_ring', {'Bromellite': 360.0}, 30, 60, 50, 12.0),
        ('plat', {'Platinum': 700.0}, 35, 50, 70, 20.0),
        ('t11', {'Platinum': 900.0, 'Painite': 50.0}, 40, 40, 100, 23.75),
        ('core', {'Void Opals': 100.0}, 8, 20, 40, 12.5),
        ('noperf', {'Platinum': 200.0, 'Osmium': 20.0}, None, 25, 40, 22.0),
    ]

    def test_tons_per_asteroid_matches_old_report(self):
        for name, minerals, hits, hr, ast, tpa_expected in self.TPA_CASES:
            with self.subTest(name):
                total = sum(minerals.values())
                perf = ({n: {'hits': max(1, int(hits * q / total))} for n, q in minerals.items()} if hits else {})
                entries = ra.material_tons_per_asteroid(minerals, perf, hits, hr, ast)
                total_hits = ra.total_hits(hits, hr, ast, perf, entries)
                self.assertAlmostEqual(ra.tons_per_asteroid(total, total_hits, ast, entries), tpa_expected, places=3)

    def test_session_performance_scores_smoothly_and_blends_limits(self):
        perf = lambda tph, minerals, ship='Cutter', core=0: ra.session_performance(tph, minerals, 3600, ship, core)
        self.assertEqual(perf(800, {'Platinum': 800})['score'], 80)
        self.assertEqual(perf(600, {'Platinum': 600})['score'], 60)
        self.assertEqual(perf(1200, {'Platinum': 1200})['score'], 100)
        self.assertEqual(perf(700, {'Platinum': 700})['score'], 70)
        self.assertEqual(perf(900, {'Platinum': 900})['rating'], 'excellent')
        # Half Osmium (Excellent 400) and half Platinum (800) blends to Excellent 600
        mixed = perf(600, {'Platinum': 300, 'Osmium': 300})
        self.assertEqual((round(mixed['thresholds']['excellent']), mixed['score']), (600, 80))
        self.assertEqual(perf(1000, {'Platinum': 1000}, 'Mega - Type-11 Prospector')['score'], 80)
        self.assertEqual(perf(1000, {'Platinum': 1000}, 'Conda - Anaconda Mk II')['score'], 80)
        self.assertEqual(perf(575, {'Bromellite': 575})['score'], 80)
        self.assertEqual(round(perf(500, {'Bertrandite': 500})['thresholds']['excellent']), 500)
        self.assertIsNone(ra.session_performance(0, {'Platinum': 1.0}, 0))

    def test_session_performance_uses_your_history(self):
        history = [400 + 50 * i for i in range(10)]
        p = ra.session_performance(900, {'Platinum': 900}, 3600, 'Cutter', 0, history)
        self.assertEqual((p['basis'], p['count']), ('history', 10))
        self.assertAlmostEqual(p['thresholds']['excellent'], ra.statistics.quantiles(history, n=20, method='inclusive')[14])
        self.assertEqual(ra.session_performance(900, {'Platinum': 900}, 3600, 'Cutter', 0, history[:9])['basis'], 'table')
        self.assertTrue(ra.session_performance(900, {'Platinum': 150}, 500)['short'])

    def test_low_temperature_diamonds_name_and_core_limits(self):
        self.assertEqual(ra.expand_material_name('Low Temp. Diamonds'), 'Low Temperature Diamonds')
        laser = ra.session_performance(400, {'Low Temp. Diamonds': 400}, 3600, 'Cutter', 0)
        core = ra.session_performance(120, {'Low Temp. Diamonds': 120}, 3600, 'Cutter', 3)
        self.assertEqual((laser['score'], laser['core']), (80, False))
        self.assertEqual((core['score'], core['core']), (80, True))
        self.assertIn('Void Opals', {m for m, info in ra.MATERIAL_TPH_THRESHOLDS.items() if info.get('is_core')})

    def test_ring_quality(self):
        q = ra.ring_quality(25, 55, {'Platinum': 500}, 'Cutter')
        self.assertEqual((q['rating'], q['score']), ('excellent', 80))
        self.assertEqual(ra.ring_quality(25, None, {'Platinum': 500}, 'Cutter')['score'], 80)
        # Tons per asteroid limits don't depend on the ship
        self.assertEqual(ra.ring_quality(25, None, {'Platinum': 500}, 'Mega - Type-11 Prospector')['score'], 80)
        self.assertEqual(ra.ring_quality(None, 45, {'Platinum': 500}, 'Cutter')['score'], 60)
        self.assertIsNone(ra.ring_quality(None, None, {'Platinum': 500}))
        core = ra.ring_quality(20, 5, {'Void Opals': 100}, 'Cutter')
        self.assertEqual((core['score'], core['hit_thresholds']), (80, None))

    @staticmethod
    def _row(ts, minerals, elapsed='00:30:00', hit_rate='40', asteroids='20'):
        tons = sum(minerals.values())
        hours = ra.duration_seconds(elapsed) / 3600
        return dict(timestamp_utc=ts, elapsed=elapsed, total_tons=str(tons), overall_tph=str(tons / hours),
                    hit_rate_percent=hit_rate, asteroids_prospected=asteroids,
                    materials_breakdown=", ".join(f"{n}: {q}t" for n, q in minerals.items()))

    def test_ranks_skip_short_sessions_and_group_by_mineral(self):
        rows = [self._row('a', {'Platinum': 300.0}), self._row('b', {'Platinum': 400.0}),
                self._row('c', {'Painite': 100.0}), self._row('d', {'Platinum': 500.0}, elapsed='00:05:00')]
        metrics = [ra.row_metrics(r) for r in rows]
        self.assertEqual(ra.session_ranks(metrics, 'tph'), {'a': (2, 2), 'b': (1, 2), 'c': (1, 1)})
        self.assertEqual(ra.session_ranks(metrics, 'tons'), {'a': (2, 3), 'b': (1, 3), 'c': (3, 3)})
        self.assertAlmostEqual(metrics[0]['tpa'], 300 / 8)

    def test_session_comparison_excludes_current_and_short_sessions_from_average(self):
        rows = [self._row('current', {'Platinum': 400.0}),
                self._row('other', {'Platinum': 300.0}),
                self._row('short', {'Platinum': 500.0}, elapsed='00:05:00')]
        metrics = [ra.row_metrics(row) for row in rows]
        comparison = ra.session_comparison('current', metrics)
        self.assertEqual(comparison['count'], 1)
        self.assertEqual(comparison['average_tons'], 300)
        self.assertAlmostEqual(comparison['vs_average'], 100 / 3)
        self.assertEqual((comparison['best_tph'], comparison['of_best_tph']), (800, 100))
        self.assertIsNone(ra.session_comparison('current', [metrics[0], metrics[2]]))

    def test_history_limits_use_the_10th_40th_and_75th_percentiles(self):
        history = list(range(100, 1100, 100))
        self.assertIsNone(ra.history_limits([0, -1, None, *history[:-1]]))
        self.assertEqual(ra.history_limits(reversed(history)), {'fair': 190, 'good': 460, 'excellent': 775})

    def test_value_per_hour(self):
        prices = ra.effective_prices({'Platinum': {'market': 200000, 'user': 250000}, 'Osmium': {'market': 50000},
                                      'Painite': {'market': 0}})
        self.assertEqual(prices, {'Platinum': 250000, 'Osmium': 50000})
        both = {'Platinum': {'galaxy': 300000, 'near': 60000}, 'Osmium': {'galaxy': 270000}}
        self.assertEqual(ra.effective_prices(both, 'near'), {'Platinum': 60000})
        self.assertEqual(ra.effective_prices(both, 'galaxy'), {'Platinum': 300000, 'Osmium': 270000})
        self.assertEqual(ra.effective_prices({'Osmium': {'market': 50000}}, 'near'), {'Osmium': 50000})
        self.assertEqual(ra.value_per_hour({'Platinum': 100, 'Osmium': 100}, 3600, prices), 30000000)
        self.assertEqual(ra.value_per_hour({'Platinum': 95, 'Painite': 5}, 3600, prices), 23750000)
        self.assertIsNone(ra.value_per_hour({'Platinum': 50, 'Painite': 50}, 3600, prices))
        metrics = [ra.row_metrics(self._row(ts, {'Platinum': q}), prices) for ts, q in (('a', 100.0), ('b', 200.0))]
        self.assertEqual(ra.session_ranks(metrics, 'value'), {'a': (2, 2), 'b': (1, 2)})

    def test_parse_price(self):
        from mineral_prices_dialog import parse_price
        self.assertEqual([parse_price(v) for v in ('', '250,000', '250000 cr', 'abc', '0')],
                         [None, 250000, 250000, -1, -1])

    def test_best_price_ignores_demand_below_minimum(self):
        from mineral_prices_dialog import MIN_DEMAND, best_price
        self.assertEqual(best_price([{'sellPrice': 400000, 'demand': MIN_DEMAND - 1},
                                     {'sellPrice': 280000, 'demand': MIN_DEMAND},
                                     {'sell_price': 250000}]), 265000)

    def test_best_price_is_median_of_top_buyers(self):
        from mineral_prices_dialog import best_price
        rows = [{'sellPrice': p, 'demand': 5000} for p in (1000000, 600000, 550000, 500000, 100000, 90000)]
        self.assertEqual(best_price(rows, 5), 550000)
        self.assertEqual(best_price(rows[:1], 5), 1000000)
        self.assertEqual(best_price([], 5), 0)

    def test_graph_lookup_mapped_and_unmapped(self):
        with tempfile.TemporaryDirectory() as folder:
            graphs = Path(folder)
            (graphs / 'Session_2026-11-16_12-00-05_Sol_A_Ring_Timeline.png').write_bytes(b'x')
            (graphs / 'mapped.png').write_bytes(b'x')
            prefix = 'Session_2026-11-16_12-00-00_Sol_A_Ring'
            self.assertEqual(ra.find_session_graphs(str(graphs), prefix),
                             {'timeline': str(graphs / 'Session_2026-11-16_12-00-05_Sol_A_Ring_Timeline.png')})
            (graphs / 'graph_mappings.json').write_text(json.dumps({prefix: {'comparison_graph': 'mapped.png'}}),
                                                       encoding='utf-8')
            found = ra.find_session_graphs(str(graphs), prefix)
            self.assertEqual(found['comparison'], str(graphs / 'mapped.png'))
            self.assertIn('timeline', found)
            self.assertNotIn('distribution', found)
            (graphs / 'Session_2026-11-16_12-00-05_Sol_A_Ring_Distribution.png').write_bytes(b'x')
            self.assertIn('distribution', ra.find_session_graphs(str(graphs), prefix))

    def test_german_client_names_count_as_the_ticked_mineral(self):
        sa = SessionAnalytics()
        sa.start_session()
        sa.add_prospector_event({'Materials': [
            {'Name': 'HydrogenPeroxide', 'Name_Localised': 'Wasserstoffperoxid', 'Proportion': 40.0},
            {'Name': 'Water', 'Name_Localised': 'Wasser', 'Proportion': 20.0}]},
            ['Hydrogen Peroxide'], {'Hydrogen Peroxide': 20.0})
        self.assertEqual(sa.get_yield_distribution()['counts']['40_up'], 1)
        self.assertEqual(list(sa.get_mineral_distribution()), ['Hydrogen Peroxide', 'Water'])

    def test_yield_distribution_counts_ticked_minerals_per_asteroid(self):
        sa = SessionAnalytics()
        sa.start_session()
        ticked, limits = ['Platinum', 'Painite', 'Void Opals'], {'Platinum': 20.0, 'Painite': 20.0, 'Void Opals': 0.0}

        def prospect(materials, motherlode=''):
            event = {'Materials': [{'Name': n, 'Proportion': p} for n, p in materials.items()]}
            if motherlode:
                event['MotherlodeMaterial'] = motherlode
            sa.add_prospector_event(event, ticked, limits)
        prospect({'Platinum': 22.0, 'Painite': 14.0, 'Osmium': 30.0})  # 36%, Osmium is not ticked
        prospect({'Osmium': 25.0})                                       # none of the ticked minerals
        prospect({'Platinum': 5.0})                                      # below every threshold, still counted
        prospect({'Platinum': 45.0})
        prospect({'Bauxite': 10.0}, motherlode='Void Opals')             # ticked core
        prospect({'Bauxite': 10.0}, motherlode='Bromellite')             # unticked core counts by surface %
        sa.add_prospector_event({'Materials': [{'Name': 'Platinum', 'Proportion': 50.0}], 'Remaining': 0.0},
                                ticked, limits)                          # depleted: skipped
        dist = sa.get_yield_distribution()
        self.assertEqual(dist['total'], sa.get_total_asteroids())
        self.assertEqual(dist['counts'], {'none': 2, 'under_10': 1, '10_20': 0, '20_30': 0, '30_40': 1,
                                          '40_up': 1, 'core': 1})
        self.assertEqual(dist['median'], 5.0)
        self.assertEqual(dist['best'], 45.0)

        import mining_statistics as ms
        report = REPORT.replace(section(REPORT, ms.YIELD_SECTION),
                                '\n'.join(ms.yield_report_lines(dist)) + '\n\n')
        self.assertEqual(ms.parse_yield_distribution(report), dist)
        self.assertIsNone(ms.parse_yield_distribution(rd._remove_section(REPORT, ms.YIELD_SECTION)))

        # Every mineral counts here, ticked or not; the added 0% motherlode entries do not
        rows = sa.get_mineral_distribution()
        self.assertEqual(list(rows), ['Platinum', 'Bauxite', 'Osmium', 'Painite'])
        self.assertEqual(rows['Osmium'], {'found': 2, 'under_10': 0, '10_20': 0, '20_30': 1, '30_40': 1, '40_up': 0})
        self.assertEqual(rows['Platinum']['found'], 3)
        self.assertNotIn('Void Opals', rows)
        report = REPORT.replace(section(REPORT, ms.MINERAL_SECTION),
                                '\n'.join(ms.mineral_report_lines(rows, 6)) + '\n\n')
        self.assertEqual(ms.parse_mineral_distribution(report), (rows, 6))
        self.assertIsNone(ms.parse_mineral_distribution(rd._remove_section(REPORT, ms.MINERAL_SECTION)))
        self.assertEqual([ms.yield_bucket(p) for p in (0, 0.1, 9.99, 10, 19.9, 20, 39.9, 40, 80)],
                         ['none', 'under_10', 'under_10', '10_20', '10_20', '20_30', '30_40', '40_up', '40_up'])

    def test_logged_rocks_give_the_same_distributions(self):
        self.assertEqual(rd.selected_minerals({'Plat': 10.0, 'Osmium': 30.0, 'Gold': 0.0}, {'Painite': {}, 'Platinum': {}}),
                         ['Osmium', 'Platinum', 'Painite'])
        rock = lambda minerals, motherlode=None, remaining=100.0: {
            'timestamp': '', 'content': 'High', 'remaining': remaining, 'motherlode': motherlode,
            'cracked': False, 'minerals': list(minerals.items())}
        rocks = [rock({'Platinum': 22.0, 'Painite': 14.0, 'Osmium': 30.0}), rock({'Osmium': 25.0}),
                 rock({'Platinum': 5.0}), rock({'Platinum': 45.0}), rock({'Bauxite': 10.0}, 'Void Opals'),
                 rock({'Bauxite': 10.0}, 'Bromellite'), rock({'Platinum': 50.0}, remaining=0.0),
                 rock({'Osmium': 30.0, 'Platinum': 22.0, 'Painite': 14.0})]
        # A rock prospected twice counts twice, as during a live session; only mined-out rocks are left out
        self.assertEqual(rd.rock_flags(rocks), [None] * 6 + ['mined_out', None])
        rocks.pop()
        dist, (rows, total) = rd.rock_distributions(rocks, {'platinum', 'painite', 'void opals'})
        # Same rocks as test_yield_distribution_counts_ticked_minerals_per_asteroid, same result
        self.assertEqual(dist['counts'], {'none': 2, 'under_10': 1, '10_20': 0, '20_30': 0, '30_40': 1,
                                          '40_up': 1, 'core': 1})
        self.assertEqual((dist['median'], dist['best'], total), (5.0, 45.0, 6))
        self.assertEqual(list(rows), ['Platinum', 'Bauxite', 'Osmium', 'Painite'])
        self.assertEqual(rd.rock_distributions([], {'platinum'}), (None, None))
        stats = rd.rock_mineral_stats(rocks)
        # 22, 5, 45; the mined-out 50% left out
        self.assertEqual(stats['platinum'], {'name': 'Platinum', 'found': 3, 'avg': 24.0, 'low': 5.0, 'best': 45.0})
        self.assertEqual((stats['osmium']['avg'], stats['osmium']['low'], stats['osmium']['best']), (27.5, 25.0, 30.0))
        self.assertEqual(list(stats), ['platinum', 'bauxite', 'osmium', 'painite'])

    def test_remove_screenshot_only_deletes_copies(self):
        with tempfile.TemporaryDirectory() as folder:
            shots = Path(folder) / 'Detailed Reports' / 'Screenshots'
            shots.mkdir(parents=True)
            copy, outside = shots / 'a.png', Path(folder) / 'b.png'
            copy.write_bytes(b'x')
            outside.write_bytes(b'x')
            mapping = Path(folder) / 'Detailed Reports' / 'screenshot_mappings.json'
            mapping.write_text(json.dumps({'id': [str(copy), str(outside)]}), encoding='utf-8')
            rd.remove_report_screenshot(folder, 'id', str(copy))
            rd.remove_report_screenshot(folder, 'id', str(outside))
            self.assertFalse(copy.exists())
            self.assertTrue(outside.exists())
            self.assertEqual(json.loads(mapping.read_text(encoding='utf-8')), {})


class ViewChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / FILE).write_text(REPORT, encoding='utf-8')
        write_csv(self.dir, [csv_row()])
        _read_session_report.cache_clear()
        for target in ('report_details_view._load_cfg', 'report_details_view._save_cfg',
                       'reports_tab._load_cfg', 'config._save_cfg'):
            patcher = patch(target, return_value={})
            patcher.start()
            self.addCleanup(patcher.stop)
        for target in ('report_details_view.get_reports_dir', 'reports_tab.get_reports_dir',
                       'prospector_panel.get_reports_dir', 'session_reports.get_reports_dir'):
            patcher = patch(target, return_value=str(self.dir))
            patcher.start()
            self.addCleanup(patcher.stop)
        panel = ProspectorPanel.__new__(ProspectorPanel)
        ttk.Frame.__init__(panel, self.root)
        panel.main_app = None
        panel.reports_dir = str(self.dir)
        panel.ToolTip = lambda *args: None
        panel._refresh_reports_tab = Mock()
        panel._refresh_session_statistics = Mock()
        panel._sync_bookmark_last_mined = Mock()
        parent = ttk.Frame(panel)
        parent.pack()
        panel._create_reports_panel(parent)
        self.item = panel.reports_tree_tab.insert('', 'end', values=())
        panel.reports_tab_session_lookup = {self.item: dict(
            date='11/16/26 12:00', system='Sol', body='A Ring', duration='01:00:00', tons='110.0',
            tph='110.0', asteroids='20', hit_rate='50.0', quality='30.0%', cargo_raw='Platinum: 110.0t (30.0%)',
            material_tph_breakdown='Platinum: 110.0', prospects='20', engineering_materials='Iron:45',
            comment='Old comment', timestamp_raw=STAMP, file_path=str(self.dir / FILE), ship_name='My Cutter')}
        self.panel = panel

    def _delete_selected_reports(self):
        p = self.panel
        tree = p.reports_tree_tab
        menu = Mock()
        with patch.object(tree, 'identify_row', return_value=tree.selection()[0]), \
                patch.object(p, '_create_location_menu', return_value=menu), \
                patch.object(p, '_add_location_actions'), \
                patch.object(p, '_get_card_path', return_value=str(self.dir / 'no-card')), \
                patch('ui.dialogs.centered_yesno_dialog', return_value=True):
            p._context_handlers['reports_tab'](SimpleNamespace(y=0, x_root=0, y_root=0))
            delete = next(call.kwargs['command'] for call in menu.add_command.call_args_list
                          if call.kwargs['label'] == t('context_menu.delete_complete_session'))
            delete()

    def _add_report(self, day):
        stamp = f'2026-11-{day}T12:00:00'
        filename = f'Session_2026-11-{day}_12-00-00_Sol_A_Ring.txt'
        (self.dir / filename).write_text(REPORT, encoding='utf-8')
        return csv_row(stamp), self.dir / filename

    def _show(self, perf='all', source='all', rows=()):
        """Run the real refresh over temp CSV rows with the given filters; returns the session stamps shown."""
        p = self.panel
        write_csv(self.dir, list(rows))
        p._perf_filter_var.set(dict(p._perf_filter_options)[perf])
        p._source_filter_var.set(dict(p._source_filter_options)[source])
        ProspectorPanel._refresh_reports_tab(p)
        return [s['timestamp_raw'] for s in p._reports_filtered_sessions]

    def _row(self, day, tph='300', hit='50', breakdown='Platinum: 110.0t (30.0%)'):
        row = csv_row(f'2026-11-{day}T12:00:00', breakdown=breakdown)
        row.update(overall_tph=tph, hit_rate_percent=hit)
        return row

    def test_summary_average_skips_sessions_without_a_duration(self):
        p = self.panel
        p._reports_summary_label = ttk.Label(p)
        p._reports_filtered_sessions = [dict(tons='100', duration='01:00:00', tph='100'),
                                        dict(tons='50', duration='00:00:00', tph='0')]
        p._update_reports_summary()
        text = p._reports_summary_label.cget('text')
        self.assertIn('150 t', text)
        self.assertIn('avg 100 t/hr', text)
        p._reports_filtered_sessions = p._reports_filtered_sessions[:1]
        p._update_reports_summary()
        self.assertTrue(p._reports_summary_label.cget('text').startswith('1 session  |'))

    def test_performance_filter_bands(self):
        rows = [self._row('10', tph='50'), self._row('11', tph='500'), self._row('12', tph='900')]
        self.assertEqual(self._show('low_yield', rows=rows), ['2026-11-10T12:00:00'])
        rows = [self._row('10', hit='0'), self._row('11', hit='15'), self._row('12', hit='')]
        self.assertEqual(sorted(self._show('low_hit_rate', rows=rows)),
                         ['2026-11-10T12:00:00', '2026-11-11T12:00:00'])
        self.assertEqual(self.panel.reports_tree_tab.set(self.panel.reports_tree_tab.get_children()[-1], 'hit_rate'), '0.0')

    def test_core_mining_matches_core_cargo_or_a_cracked_rock(self):
        rows = [self._row('10', breakdown='Alexandrite: 5.0t (20.0%)'),
                self._row('11', breakdown='Low Temperature Diamonds: 5.0t (20.0%)'),
                self._row('12'), self._row('13', breakdown='Void Opals: 4.0t (10.0%)')]
        with patch('asteroid_log.cracked_session_keys', return_value={'2026-11-12T12:00:00'}):
            shown = self._show('core_mining', rows=rows)
        self.assertEqual(sorted(shown), ['2026-11-10T12:00:00', '2026-11-12T12:00:00', '2026-11-13T12:00:00'])

    def test_commodity_list_comes_from_the_shared_order(self):
        from core.constants import MINING_COMMODITY_ORDER
        self.assertEqual(self.panel._mining_commodities_english, list(MINING_COMMODITY_ORDER))

    def test_saved_filters_are_restored(self):
        saved = {'reports_time_filter_key': 'last_7_days', 'reports_perf_filter_key': 'core_mining',
                 'reports_source_filter_key': 'by_commodity', 'reports_sub_filter_value': 'Platinum'}
        with patch('reports_tab._load_cfg', return_value=saved):
            self.panel._create_reports_panel(ttk.Frame(self.panel))
        p = self.panel
        self.assertEqual(p._time_filter_var.get(), t('reports.last_7_days'))
        self.assertEqual(p._perf_filter_var.get(), t('reports.core_mining'))
        self.assertEqual(p._selected_commodity(), 'Platinum')
        with patch('reports_tab._load_cfg', return_value={'reports_perf_filter_key': 'nonsense'}):
            self.panel._create_reports_panel(ttk.Frame(self.panel))
        self.assertEqual(p._perf_filter_var.get(), t('reports.all'))
        self.assertEqual(p._sub_filter_var.get(), '')

    def test_rows_without_a_value_sort_last_both_ways(self):
        tree = self.panel.reports_tree_tab
        for item in tree.get_children():
            tree.delete(item)
        columns = list(tree['columns'])
        for value in ('5.0', '—', '9.0', ''):
            tree.insert('', 'end', values=[value if c == 'tons' else '' for c in columns])
        command = tree.heading('tons', 'command')
        for expected in (['5.0', '9.0'], ['9.0', '5.0']):
            self.root.tk.call(command)
            shown = [tree.set(i, 'tons') for i in tree.get_children()]
            self.assertEqual(shown[:2], expected)
            self.assertCountEqual(shown[2:], ['—', ''])

    def test_details_table_shows_every_row(self):
        frame = ttk.Frame(self.panel)
        tree = self.panel._rd_table(frame, [('a', 'Name', 80)], [(str(i),) for i in range(12)])
        self.assertEqual(int(tree['height']), 12)

    def test_german_date_format_key(self):
        with open(Path(rd.__file__).parent / 'localization' / 'strings_de.json', encoding='utf-8') as f:
            self.assertEqual(json.load(f)['reports']['date_format'], '%d.%m.%y %H:%M')
        self.assertEqual(t('reports.date_format'), '%m/%d/%y %H:%M')

    def test_table_comment_survives_rebuild_with_backslashes_and_paragraphs(self):
        p = self.panel
        txt = self.dir / FILE
        txt.write_text(REPORT.replace('Old comment', 'Old first paragraph.\n\nOld second paragraph.'),
                       encoding='utf-8', newline='')
        for comment in (r'C:\Users\Miner 2\3 \n', 'New first paragraph.\n\nNew second paragraph.', ''):
            with self.subTest(comment=comment), patch.object(p, '_show_custom_comment_dialog', return_value=comment):
                p._edit_comment(p.reports_tree_tab, self.item)
                self.assertEqual(read_csv(self.dir)[0]['comment'], comment)
                self.assertEqual(p.reports_tab_session_lookup[self.item]['comment'], comment)
                self.assertNotIn(b'\r', txt.read_bytes())
                content = txt.read_text(encoding='utf-8')
                self.assertEqual(section(content, 'SESSION COMMENT'), comment + '\n' if comment else None)
                p._rebuild_csv_from_files_tab(p._get_csv_path(), silent=True)
                self.assertEqual(read_csv(self.dir)[0]['comment'], comment)

    def test_csv_writers_ignore_extra_columns_without_losing_rows(self):
        p = self.panel
        older, _ = self._add_report(15)
        rows = [older, csv_row()]
        csv_path = p._get_csv_path()

        write_csv_with_extra_columns(self.dir, rows)
        self.assertTrue(p._update_comment_in_csv(STAMP, 'Updated'))
        fields, saved = rd.read_csv_rows(csv_path)
        self.assertEqual(fields, FIELDS)
        self.assertEqual(saved, [older, dict(rows[1], comment='Updated')])

        write_csv_with_extra_columns(self.dir, rows)
        p._refresh_reports_tab.reset_mock()
        p._force_rebuild_and_refresh()
        fields, saved = rd.read_csv_rows(csv_path)
        self.assertEqual(fields, FIELDS)
        self.assertEqual([row['timestamp_utc'] for row in saved], [older['timestamp_utc'], STAMP])
        p._refresh_reports_tab.assert_called_once()
        p._refresh_session_statistics.assert_called_once()

        write_csv_with_extra_columns(self.dir, rows)
        p.session_analytics = SessionAnalytics()
        p._update_csv_with_session('Sol', 'A Ring', '01:00:00', 30, 30, session_timestamp='2026-11-17_12-00-00')
        fields, saved = rd.read_csv_rows(csv_path)
        self.assertEqual(fields, FIELDS)
        self.assertEqual(saved[:2], rows)
        self.assertEqual(saved[2]['timestamp_utc'], '2026-11-17T12:00:00')

    def test_multi_row_delete_writes_index_once(self):
        p = self.panel
        older, older_txt = self._add_report(15)
        kept, kept_txt = self._add_report(17)
        write_csv_with_extra_columns(self.dir, [older, csv_row(), kept])
        table = p.reports_tree_tab
        older_item = table.insert('', 'end', values=())
        p.reports_tab_session_lookup[older_item] = dict(p.reports_tab_session_lookup[self.item],
                                                       timestamp_raw=older['timestamp_utc'])
        table.selection_set(self.item, older_item)
        with patch('report_details_view.write_csv_rows', wraps=rd.write_csv_rows) as write_rows:
            self._delete_selected_reports()
        write_rows.assert_called_once()
        self.assertEqual(rd.read_csv_rows(p._get_csv_path()), (FIELDS, [kept]))
        self.assertFalse((self.dir / FILE).exists())
        self.assertFalse(older_txt.exists())
        self.assertTrue(kept_txt.exists())

    def test_csv_writer_failures_keep_reports_and_index(self):
        p = self.panel
        tree = p.reports_tree_tab
        tree.selection_set(self.item)
        p.session_analytics = SessionAnalytics()
        csv_path, txt_path = Path(p._get_csv_path()), self.dir / FILE
        txt_path.write_text(REPORT, encoding='utf-8', newline='')
        original_csv, original_txt = csv_path.read_bytes(), txt_path.read_bytes()
        replace_file = os.replace

        def locked_index(source, destination):
            if Path(destination) == csv_path:
                raise PermissionError('index is locked')
            replace_file(source, destination)

        cases = (
            ('comment', lambda: p._edit_comment(tree, self.item), [txt_path, csv_path, txt_path]),
            ('rebuild', p._force_rebuild_and_refresh, [csv_path]),
            ('append', lambda: p._update_csv_with_session('Sol', 'A Ring', '01:00:00', 30, 30), [csv_path]),
            # The report is set aside first and put back when the index can't be written
            ('delete', self._delete_selected_reports,
             [Path(str(txt_path) + '.deleting'), csv_path, txt_path]),
        )
        for name, action, destinations in cases:
            with self.subTest(writer=name), patch('config.os.replace', side_effect=locked_index) as replace_mock, \
                    patch.object(p, '_show_custom_comment_dialog', return_value='Unsaved'), \
                    patch('reports_tab.centered_info_dialog') as error_dialog, \
                    patch('reports_tab.log'), patch('prospector_panel.log'), patch('session_reports.log'):
                action()
                self.assertEqual([Path(call.args[1]) for call in replace_mock.call_args_list], destinations)
                self.assertEqual(csv_path.read_bytes(), original_csv)
                self.assertEqual(txt_path.read_bytes(), original_txt)
                self.assertEqual(list(self.dir.glob('*.tmp')), [])
                if name in ('comment', 'rebuild'):
                    error_dialog.assert_called_once()
                self.assertEqual(p.reports_tab_session_lookup[self.item]['comment'], 'Old comment')
                self.assertEqual(tree.set(self.item, 'comment'), '')

    def test_table_tons_per_asteroid_matches_rank_and_details(self):
        p = self.panel
        write_csv_with_extra_columns(self.dir, [csv_row()])
        ProspectorPanel._refresh_reports_tab(p)
        item, = p.reports_tree_tab.get_children()
        figures = ra.row_metrics(csv_row())
        self.assertEqual(p.reports_tree_tab.set(item, 'tons_per'), f"{figures['tpa']:.1f}")
        self.assertEqual(p.reports_tree_tab.set(item, 'total_hits'), '10')
        self.assertEqual(p.reports_tree_tab.set(item, 'core_hits'), '1')
        p._show_report_details(item)
        analysis = p._rd_analysis()
        self.assertEqual((analysis['hits'], analysis['tpa']), (10, figures['tpa']))

    def test_summary_best_tph_skips_short_sessions_only(self):
        p = self.panel
        p._reports_filtered_sessions = [
            dict(duration='01:00:00', tons='100', tph='100'),
            dict(duration='00:10:00', tons='20', tph='120'),
            dict(duration='00:05:00', tons='50', tph='600'),
        ]
        p._update_reports_summary()
        self.assertEqual(p._reports_summary_label.cget('text'), t('reports.summary_line').format(
            count=3, tons='170', avg='136', best='120'))

    def test_by_commodity_uses_main_mineral_for_comma_separated_cargo(self):
        session = {'cargo_raw': 'Osmium: 10.0t, Pt: 90.0t, Void Opals: 5.0t'}
        self.assertTrue(self.panel._matches_commodity(session, 'PLATINUM'))
        self.assertFalse(self.panel._matches_commodity(session, 'Osmium'))
        self.assertTrue(self.panel._matches_commodity(session, 'Void Opals'))


    def test_details_open_edit_and_back(self):
        p = self.panel
        p._show_report_details(self.item)
        self.assertEqual(p._rd_frame.winfo_manager(), 'grid')
        self.assertEqual(p._reports_main_frame.winfo_manager(), '')
        self.assertEqual(p._rd_tiles['tons'].cget('text'), '110')
        self.assertEqual(p._rd_tiles['tph'].cget('text'), '110.0')
        names = [p._rd_tree.set(i, 'mineral') for i in p._rd_tree.get_children()]
        self.assertEqual(len(names), 2)
        p._rd_start_edit()
        p._rd_draft['minerals']['Platinum'] = 120.0
        p._rd_draft['duration'] = '02:00:00'
        p._rd_update_tiles()
        self.assertEqual(p._rd_tiles['tph'].cget('text'), '60.0')
        self.assertEqual(p._rd_changes(), {'duration': '02:00:00', 'minerals': {'Platinum': 120.0}})
        p._rd_cancel_edit()
        self.assertFalse(p._rd_editing)
        p._hide_report_details()
        self.assertEqual(p._reports_main_frame.winfo_manager(), 'grid')
        self.assertEqual(p._rd_frame.winfo_manager(), '')

    def test_duration_edit_after_sorting_keeps_each_row_on_its_mineral(self):
        p = self.panel
        p._show_report_details(self.item)
        p._rd_start_edit()
        tree = p._rd_tree
        first, second = tree.get_children()
        tree.move(second, '', 0)  # as if sorted by name
        p._rd_field_changed('duration', '00:30:00', tk.Entry(p))
        for iid in tree.get_children():
            self.assertEqual(tree.set(iid, 'mineral'), p._rd_display_name(p._rd_tree_names[iid]))
        self.assertEqual(tree.set(first, 'tph'), '220.0')

    def test_card_without_report_file_says_so(self):
        p = self.panel
        p.reports_tab_session_lookup[self.item]['file_path'] = str(self.dir / 'missing.txt')
        p.reports_tree_tab.selection_set(self.item)
        with patch('ui.dialogs.centered_info_dialog') as notice, \
                patch.object(p, '_get_cmdr_info_for_card') as ask_cmdr:
            p._create_mining_card_from_report()
            p._share_to_discord()
        self.assertEqual(notice.call_count, 2)
        ask_cmdr.assert_not_called()

    def test_analysis_and_media_pages_build(self):
        from PIL import Image
        graphs = self.dir / 'Graphs'
        graphs.mkdir()
        Image.new('RGB', (800, 400), 'gray').save(graphs / 'Session_2026-11-16_12-00-00_Sol_A_Ring_Timeline.png')
        detailed = self.dir / 'Detailed Reports'
        detailed.mkdir()
        (detailed / 'old.html').write_text('<html></html>', encoding='utf-8')
        (detailed / 'detailed_report_mappings.json').write_text(
            json.dumps({'11/16/26 12:00_Sol_A Ring': 'old.html'}), encoding='utf-8')
        p = self.panel
        with patch('prospector_panel.get_reports_dir', return_value=str(self.dir)), \
                patch('session_reports.get_reports_dir', return_value=str(self.dir)):
            p._show_report_details(self.item)
            p._rd_set_page('analysis')
            texts = self._texts(p._rd_page_body)
            self.assertIn('Poor', texts)
            self.assertIn('11.0', texts)
            self.assertIn('Session performance', texts)
            self.assertIn('Ring quality', texts)
            self.assertIn('Minerals Mined', texts)
            self.assertIn('Yield Distribution – Selected Minerals', texts)
            self.assertIn('Median asteroid 15.0%  ·  Best asteroid 46.5%  ·  20 asteroids', texts)
            self.assertIn('Yield Distribution – All Minerals', texts)
            p._rd_set_page('media')
            texts = self._texts(p._rd_page_body)
            self.assertIn('Yield timeline', texts)
            self.assertIn('No screenshots added yet.', texts)
            p._show_report_details(self.item)
            self.assertEqual(p._rd_page, 'media')
            buttons = self._texts(p._rd_frame)
            self.assertIn('Old Detailed Report', buttons)
            p._rd_start_edit()
            self.assertEqual(p._rd_page, 'overview')

    def test_asteroids_page_and_old_report_tables(self):
        import mining_statistics as ms
        old = rd._remove_section(rd._remove_section(REPORT, ms.YIELD_SECTION), ms.MINERAL_SECTION)
        (self.dir / FILE).write_text(old, encoding='utf-8')
        _read_session_report.cache_clear()
        rocks = [{'timestamp': '2026-11-16T11:10:00Z', 'content': 'Low', 'remaining': 100.0, 'motherlode': None,
                  'cracked': False, 'minerals': [('Platinum', 42.0), ('Gold', 8.5)]},
                 {'timestamp': '2026-11-16T11:12:00Z', 'content': 'High', 'remaining': 40.0,
                  'motherlode': 'Void Opals', 'cracked': True, 'minerals': [('Bauxite', 10.0)]},
                 {'timestamp': '2026-11-16T11:14:00Z', 'content': 'Low', 'remaining': 0.0, 'motherlode': None,
                  'cracked': False, 'minerals': [('Platinum', 30.0)]}]
        p = self.panel
        with patch.object(rd.asteroid_log, 'session_asteroids', return_value=rocks) as lookup:
            p._show_report_details(self.item)
        lookup.assert_called_once_with(STAMP)
        p._rd_set_page('analysis')
        texts = self._texts(p._rd_page_body)
        self.assertIn('Yield Distribution – Selected Minerals', texts)
        self.assertIn(t('report_details.from_log_selected', minerals='Platinum, Painite'), texts)
        self.assertIn(t('report_details.from_log'), texts)
        minerals = [w for w in self._widgets(p._rd_page_body) if isinstance(w, ttk.Treeview)][-1]
        self.assertEqual([minerals.item(i, 'values')[:4] for i in minerals.get_children()],
                         [('Bauxite', '1 of 2', '10.0%', '10.0%'), ('Gold', '1 of 2', '8.5%', '8.5%'),
                          ('Platinum', '1 of 2', '42.0%', '42.0%')])
        with patch('config._load_cfg', return_value={}), patch('config.update_config_value') as save:
            p._rd_set_page('asteroids')
            per_mineral, tree = [w for w in self._widgets(p._rd_page_body) if isinstance(w, ttk.Treeview)]
            self.assertEqual([per_mineral.item(i, 'values') for i in per_mineral.get_children()],
                             [('Bauxite', '1 of 2', '10.0%', '10.0%', '10.0%'),
                              ('Gold', '1 of 2', '8.5%', '8.5%', '8.5%'),
                              ('Platinum', '1 of 2', '42.0%', '42.0%', '42.0%')])
            self.assertIn(t('ring_finder.columns_button'), self._texts(p._rd_page_body))
            self.assertEqual(tuple(tree['displaycolumns']),
                             ('time', 'selected', 'content', 'remaining', 'minerals', '_spacer'))
            tree.column('minerals', width=tree.column('minerals', 'width') + 40)
            tree.event_generate('<ButtonRelease-1>')
            self.assertEqual(save.call_args.args[0], 'report_asteroids_column_widths')
        self.assertEqual([tree.item(i, 'values')[1:] for i in tree.get_children()],
                         [('42.0%', 'Low', '100%', 'Platinum 42.0%, Gold 8.5%'),
                          ('0.0%', 'High · Core: Void Opals', '40%', 'Bauxite 10.0%'),
                          ('30.0%', 'Low', '0% (Depleted)', 'Platinum 30.0%')])
        from ui.table_sort import sorted_items
        cells = [(tree.set(i, 'remaining'), i) for i in tree.get_children()]
        self.assertEqual(sorted_items(cells, False), [tree.get_children()[2], *tree.get_children()[1::-1]])
        self.assertEqual(['muted' in tree.item(i, 'tags') for i in tree.get_children()], [False, False, True])
        self.assertIn(t('report_details.asteroids_summary', count=2, minerals='Platinum, Painite') + ' '
                      + t('report_details.asteroids_skipped_one'), self._texts(p._rd_page_body))
        p.reports_tab_session_lookup[self.item]['timestamp_raw'] = 'none'
        p._show_report_details(self.item)
        self.assertIn(t('report_details.no_asteroids'), self._texts(p._rd_page_body))

    def _widgets(self, widget):
        for child in widget.winfo_children():
            yield child
            yield from self._widgets(child)

    def _texts(self, widget):
        out = []
        for child in widget.winfo_children():
            try:
                out.append(child.cget('text'))
            except tk.TclError:
                pass
            out += self._texts(child)
        return out

    def test_save_from_view_updates_files_and_refreshes(self):
        p = self.panel
        p._show_report_details(self.item)
        p._rd_start_edit()
        p._rd_draft['minerals']['Platinum'] = 120.0
        p._rd_draft['limpets'] = 'abc'
        p._rd_save()
        self.assertTrue(p._rd_editing)
        self.assertEqual(read_csv(self.dir)[0]['total_tons'], '110')
        p._rd_draft['limpets'] = '12'
        p._rd_save()
        self.assertFalse(p._rd_editing)
        row = read_csv(self.dir)[0]
        self.assertEqual(float(row['total_tons']), 120.0)
        self.assertEqual(row['prospectors_used'], '12')
        p._refresh_reports_tab.assert_called()
        p._refresh_session_statistics.assert_called_once()


if __name__ == '__main__':
    unittest.main()
