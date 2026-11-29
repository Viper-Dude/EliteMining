import contextlib
import csv
from datetime import datetime
import io
import json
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


def csv_row(stamp=STAMP, body='A Ring', breakdown='Platinum: 110.0t (30.0%)'):
    return dict(timestamp_utc=stamp, system='Sol', body=body, elapsed='01:00:00', total_tons='110',
                overall_tph='110', asteroids_prospected='20', materials_tracked='2', hit_rate_percent='50',
                avg_quality_percent='Pt: 30.0%', total_average_yield='28', best_material='Platinum',
                materials_breakdown=breakdown, material_tph_breakdown='Platinum: 110.0',
                prospectors_used='20', engineering_materials='Iron:45', comment='Old comment')


def write_csv(folder, rows):
    with (Path(folder) / 'sessions_index.csv').open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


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
            multi_session_var=SimpleNamespace(get=lambda: False), session_ship_name='Cutter',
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
    # Expected values were captured from the old HTML report generator before it was removed,
    # except icy_ring: the old code wrongly used the metallic tons-per-asteroid limits there (Fair 60).
    CASES = [
        ('icy_ring', {'Bromellite': 360.0}, 3600, 'Cutter', 30, 60, 50, 0, 'good', 70, 12.0),
        ('plat', {'Platinum': 700.0}, 3600, 'Cutter', 35, 50, 70, 0, 'good', 80, 20.0),
        ('t11', {'Platinum': 900.0, 'Painite': 50.0}, 3600, 'Mega - Type-11 Prospector', 40, 40, 100, 0, 'good', 70, 23.75),
        ('core', {'Void Opals': 100.0}, 3600, 'Python', 8, 20, 40, 8, 'fair', 60, 12.5),
        ('icy', {'Bromellite': 300.0}, 1800, 'Cutter', 30, 60, 50, 0, 'good', 80, 10.0),
        ('noperf', {'Platinum': 200.0, 'Osmium': 20.0}, 7200, 'Cutter', None, 25, 40, 0, 'poor', 40, 22.0),
    ]

    def test_rating_matches_old_report(self):
        for name, minerals, secs, ship, hits, hr, ast, core, rating, score, tpa_expected in self.CASES:
            with self.subTest(name):
                total = sum(minerals.values())
                perf = ({n: {'hits': max(1, int(hits * q / total))} for n, q in minerals.items()} if hits else {})
                entries = ra.material_tons_per_asteroid(minerals, perf, hits, hr, ast)
                total_hits = ra.total_hits(hits, hr, ast, perf, entries)
                tpa = ra.tons_per_asteroid(total, total_hits, ast, entries)
                q = ra.ring_quality(total / (secs / 3600), tpa, minerals, secs, ship, core, ast)
                self.assertAlmostEqual(tpa, tpa_expected, places=3)
                self.assertEqual((q['rating'], q['score']), (rating, score))
        self.assertIsNone(ra.ring_quality(0, 5, {'Platinum': 1.0}, 0))
        self.assertIn('Void Opals', {m for m, info in ra.MATERIAL_TPH_THRESHOLDS.items() if info.get('is_core')})

    def test_session_comparison(self):
        rows = [dict(timestamp_utc='a', total_tons='100', overall_tph='100'),
                dict(timestamp_utc='b', total_tons='300', overall_tph='200'),
                dict(timestamp_utc='c', total_tons='200', overall_tph='50')]
        cmp_ = ra.session_comparison('c', rows)
        self.assertEqual((cmp_['rank'], cmp_['count']), (2, 3))
        self.assertAlmostEqual(cmp_['vs_average'], 0.0)
        self.assertAlmostEqual(cmp_['of_best_tph'], 25.0)
        self.assertIsNone(ra.session_comparison('a', rows[:1]))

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
        for target in ('report_details_view._load_cfg', 'report_details_view._save_cfg', 'config._save_cfg'):
            patcher = patch(target, return_value={})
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
        with patch('prospector_panel.get_reports_dir', return_value=str(self.dir)):
            p._show_report_details(self.item)
            p._rd_set_page('analysis')
            texts = self._texts(p._rd_page_body)
            self.assertIn('Poor', texts)
            self.assertIn('11.0', texts)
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
