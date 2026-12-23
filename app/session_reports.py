"""Mining session reports: report and sessions_index.csv saving, CSV checks and startup rebuild,
session statistics, report screenshots and the old detailed report mappings (moved from
prospector_panel.py). Mixed into ProspectorPanel."""

import csv
import datetime as dt
import json
import logging
import os
import re
import sys
from tkinter import filedialog
from typing import List

from app_utils import get_reports_dir
from config import _atomic_write_text
from mining_statistics import MINERAL_SECTION, YIELD_SECTION, mineral_report_lines, read_session_report, yield_report_lines
from report_details_view import CSV_FIELDS, read_csv_rows, write_csv_rows

try:
    from localization import t
except Exception:
    def t(key, **kwargs):
        return key

log = logging.getLogger("prospector_panel")


class SessionReportsMixin:
    def _validate_csv_consistency(self) -> dict:
        """Validate CSV file consistency and return debug info"""
        csv_path = self._get_csv_path()
        info = {
            'csv_path': csv_path,
            'csv_exists': os.path.exists(csv_path),
            'reports_dir': self.reports_dir,
            'is_frozen': getattr(sys, 'frozen', False),
            'session_count': 0,
            'text_files_count': 0
        }
        
        # Count CSV sessions
        if info['csv_exists']:
            try:
                import csv
                with open(csv_path, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    info['session_count'] = sum(1 for row in reader)
            except Exception as e:
                info['csv_error'] = str(e)
        
        # Count text files
        try:
            text_files = [f for f in os.listdir(self.reports_dir) 
                         if f.lower().endswith('.txt') and f.startswith('Session')]
            info['text_files_count'] = len(text_files)
            if text_files:
                info['sample_text_files'] = text_files[:3]  # Show first 3 files
        except Exception as e:
            info['text_files_error'] = str(e)
        
        return info

    def _clear_cache_and_refresh(self):
        """Clear all cached data and refresh reports tab without rebuilding CSV"""
        try:
            # Clear all cached data
            self._clear_reports_cache()
            
            # Force refresh the reports tab to reload from CSV
            self._refresh_reports_tab()
            
            # Refresh statistics after clearing cache
            self._refresh_session_statistics()
            
            # Show a brief status message
            self._set_status("Cache cleared and reports refreshed")
            
        except Exception as e:
            log.error(f"[ERROR] Clear cache failed: {e}")
            from tkinter import messagebox
            from ui.dialogs import center_window
            import tkinter as tk
            main_parent = self.winfo_toplevel()
            dialog = tk.Toplevel(main_parent)
            dialog.title("Clear Cache Error")
            dialog.resizable(False, False)
            label = tk.Label(dialog, text=f"Failed to clear cache: {str(e)}", padx=20, pady=20, fg="red")
            label.pack()
            center_window(dialog, main_parent)
            tk.Button(dialog, text="OK", command=dialog.destroy).pack(pady=10)
            # dialog.transient(main_parent)  # Disabled - causes focus issues
            
            # Force dialog to stay on top and have focus
            dialog.attributes('-topmost', True)
            dialog.lift()
            dialog.focus_force()
            
            try:
                dialog.grab_set()
            except:
                pass
            
            # Keep dialog on top while open
            def keep_on_top():
                try:
                    if dialog.winfo_exists():
                        dialog.lift()
                        dialog.after(100, keep_on_top)
                except:
                    pass
            dialog.after(100, keep_on_top)
            
            dialog.wait_window()

    def _validate_ui_csv_consistency(self):
        """Check if UI data matches CSV data and offer to fix inconsistencies"""
        try:
            if not hasattr(self, 'reports_tree_tab') or not self.reports_tree_tab:
                return
            
            csv_path = self._get_csv_path()
            if not os.path.exists(csv_path):
                return
            
            # Load CSV data
            import csv
            csv_data = {}
            with open(csv_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    # Use system+body+duration as key for matching
                    key = f"{row['system']}|{row['body']}|{row['elapsed']}"
                    csv_data[key] = {
                        'comment': row.get('comment', '').strip(),
                        'timestamp': row['timestamp_utc']
                    }
            
            # Check UI data against CSV
            inconsistencies = []
            for item in self.reports_tree_tab.get_children():
                # Use named column lookups to avoid index errors when columns change
                cols = list(self.reports_tree_tab['columns'])
                if not all(k in cols for k in ('system', 'body', 'duration', 'comment')):
                    continue

                ui_system = self.reports_tree_tab.set(item, 'system')
                ui_body = self.reports_tree_tab.set(item, 'body')
                ui_duration = self.reports_tree_tab.set(item, 'duration')
                ui_comment = self.reports_tree_tab.set(item, 'comment') or ''

                key = f"{ui_system}|{ui_body}|{ui_duration}"

                if key in csv_data:
                    csv_comment = csv_data[key]['comment']
                    if (ui_comment or '').strip() != (csv_comment or '').strip():
                        inconsistencies.append({
                            'key': key,
                            'ui_comment': ui_comment,
                            'csv_comment': csv_comment,
                            'system': ui_system,
                            'body': ui_body,
                            'item': item,
                            'values': list(self.reports_tree_tab.item(item, 'values'))
                        })
            
            # If inconsistencies found, offer to fix them  
            if inconsistencies:
                log.warning(f"[WARNING] Found {len(inconsistencies)} comment inconsistencies between UI and CSV")
                for inc in inconsistencies:
                    log.warning(f"[WARNING] {inc['system']} {inc['body']}: UI='{inc['ui_comment']}' vs CSV='{inc['csv_comment']}'")
                
                from ui.dialogs import centered_yesno_dialog
                result = centered_yesno_dialog(
                    self.winfo_toplevel(),
                    "Data Inconsistency Detected",
                    f"Found {len(inconsistencies)} sessions where the UI comment doesn't match the CSV file.\n\n"
                    f"Example: {inconsistencies[0]['system']} {inconsistencies[0]['body']}\n"
                    f"UI shows: '{inconsistencies[0]['ui_comment']}'\n"
                    f"CSV has: '{inconsistencies[0]['csv_comment']}'\n\n"
                    f"Click 'Yes' to update UI from CSV (recommended)\n"
                    f"Click 'No' to update CSV from UI\n"
                )
                
                if result is True:  # Update UI from CSV
                    for inc in inconsistencies:
                        try:
                            self.reports_tree_tab.set(inc['item'], 'comment', inc['csv_comment'])
                        except Exception:
                            # Fallback to replacing values list if set fails
                            new_values = list(inc['values'])
                            try:
                                comment_idx = list(self.reports_tree_tab['columns']).index('comment')
                                new_values[comment_idx] = inc['csv_comment']
                                self.reports_tree_tab.item(inc['item'], values=new_values)
                            except Exception:
                                pass
                    print(f"[INFO] Updated UI comments from CSV for {len(inconsistencies)} sessions")
                    
                elif result is False:  # Update CSV from UI
                    for inc in inconsistencies:
                        # Find the raw timestamp for CSV update
                        session_data = self.reports_tab_session_lookup.get(inc['item'])
                        raw_timestamp = session_data.get('timestamp_raw') if session_data else inc['values'][0]
                        self._update_comment_in_csv(raw_timestamp, inc['ui_comment'])
                    print(f"[INFO] Updated CSV comments from UI for {len(inconsistencies)} sessions")
                    
            else:
                print("[INFO] UI and CSV comment data is consistent")
                
        except Exception as e:
            log.error(f"[ERROR] Failed to validate UI/CSV consistency: {e}")

    def _auto_rebuild_csv_on_startup(self) -> None:
        """Automatically rebuild CSV on startup (silent operation)"""
        try:
            # Clear any cached data first
            self._clear_reports_cache()
            
            csv_path = self._get_csv_path()
            
            # Only rebuild if there are actual report files but CSV is missing or inconsistent
            if os.path.exists(self.reports_dir):
                report_files = [f for f in os.listdir(self.reports_dir) 
                              if f.lower().endswith('.txt') and f.startswith('Session')]
                
                # Rebuild only for a missing index or a report it doesn't list. Rows whose report file
                # is gone are kept, so comparing counts would rebuild on every start.
                rebuild_needed = False
                if not os.path.exists(csv_path):
                    rebuild_needed = True
                else:
                    try:
                        indexed = {row.get('timestamp_utc') for row in read_csv_rows(csv_path)[1]}
                    except (OSError, ValueError, csv.Error) as e:
                        log.warning(f"Reports index unreadable, rebuilding: {e}")
                        indexed = set()
                    for name in report_files:
                        m = re.match(r'Session_(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})-(\d{2})', name)
                        if m and f"{m[1]}T{m[2]}:{m[3]}:{m[4]}" not in indexed:
                            rebuild_needed = True
                            break

                if report_files and rebuild_needed:
                    # Silent rebuild - no status messages or dialogs
                    self._rebuild_csv_from_files_tab(csv_path, silent=True)
                
                # Always refresh reports tab AND statistics on startup (regardless of rebuild)
                if hasattr(self, 'reports_tree_tab') and self.reports_tree_tab:
                    self._refresh_reports_tab()
                    self._refresh_statistics_display()  # Reload stats to show rebuilt TPH data
                
                # Set ready status
                self._set_status("EliteMining ready")
        except Exception as e:
            # Log error but don't show to user on startup
            log.error(f"[STARTUP ERROR] Auto rebuild failed: {e}")

    # --- Report saving on Stop & Compute ---
    def _save_session_report(self, header: str, lines: List[str], overall_tph: float, cargo_session_data: dict = None, comment: str = "") -> str:
        """Save session report with auto-generated timestamp"""
        ts = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        return self._save_session_report_with_timestamp(header, lines, overall_tph, cargo_session_data, comment, ts)

    def _save_session_report_with_timestamp(self, header: str, lines: List[str], overall_tph: float, cargo_session_data: dict = None, comment: str = "", timestamp: str = None, active_minutes: float = None) -> str:
        """Save session report with specified timestamp"""
        if timestamp is None:
            timestamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        
        sysname = self.session_mining_system or self.session_system.get().strip() or self._get_current_system() or "Unknown"
        body = self.session_mining_body or self.session_body.get().strip() or self.last_body or "Unknown"
        fname = f"Session_{timestamp}_{sysname.replace(' ', '_')}_{body.replace(' ', '_')}.txt"
        os.makedirs(self.reports_dir, exist_ok=True)
        fpath = os.path.join(self.reports_dir, fname)

        parts = [header]
        
        # Add ship name if available
        if hasattr(self, 'session_ship_name') and self.session_ship_name:
            parts.append(f"Ship: {self.session_ship_name}")

        if self.main_app and hasattr(self.main_app, 'cargo_monitor'):
            ring_type = self.main_app.cargo_monitor.user_db.get_ring_type(sysname, body)
            if ring_type:
                parts.append(f"Ring Type: {ring_type}")
            commander = getattr(self.main_app.cargo_monitor, 'commander_name', None)
            if commander:
                parts.append(f"Commander: {commander}")
        
        # Add refined materials section
        if lines:
            parts.append("\n=== REFINED MINERALS ===")
            parts += [f" - {line}" for line in lines]
        else:
            parts.append("\n=== REFINED MINERALS ===")
            parts.append(" - No refined minerals.")
        
        # Add Mineral Analysis section if we have prospecting data
        material_summary = self.session_analytics.get_live_summary()
        session_info = self.session_analytics.get_session_info()
        
        if material_summary and session_info['asteroids_prospected'] > 0:
            parts.append("\n=== MINERAL ANALYSIS ===")
            
            # Prospecting summary
            asteroids_count = session_info['asteroids_prospected']
            materials_tracked = len(material_summary)
            total_finds = session_info['total_finds']
            core_asteroids = session_info.get('core_asteroids', 0)
            
            parts.append(f"Asteroids Prospected: {asteroids_count}")
            if core_asteroids > 0:
                parts.append(f"Core Asteroids Found: {core_asteroids}")
            parts.append(f"Minerals Tracked: {materials_tracked}")
            parts.append(f"Total Material Hits: {total_finds}")
            
            if asteroids_count > 0:
                # Hit rate = percentage of asteroids that contained tracked materials
                asteroids_with_materials = session_info.get('asteroids_with_materials', 0)
                hit_rate = (asteroids_with_materials / asteroids_count) * 100.0
                parts.append(f"Hit Rate: {hit_rate:.1f}% (asteroids with valuable minerals)")
            
            # Session efficiency
            if active_minutes is None:
                active_minutes = self._active_seconds() / 60.0
            # Under a minute of tracked time gives absurd rates (e.g. 380/min), so leave the line out
            if active_minutes >= 1:
                parts.append(f"Prospecting Speed: {asteroids_count / active_minutes:.1f} asteroids/minute")
            
            # Mineral performance details
            parts.append("\n--- Mineral Performance ---")
            
            # Sort materials by average percentage (best first)
            sorted_materials = sorted(material_summary.items(),
                                    key=lambda x: x[1]['avg_percentage'] or 0.0, reverse=True)
            
            for material_name, stats in sorted_materials:
                avg_pct = stats['avg_percentage'] or 0.0
                best_pct = stats['best_percentage'] or 0.0
                count = stats['find_count']
                core_hits = stats.get('core_hits', 0)

                parts.append(f"{material_name}:")
                parts.append(f"  • Average: {avg_pct:.1f}%")
                parts.append(f"  • Best: {best_pct:.1f}%")
                parts.append(f"  • Hits: {count}")
                if core_hits:
                    parts.append(f"  • Core Hits: {core_hits}")

                # Add tons and tons-per-hit (if cargo session data available)
                mat_tons = 0.0
                if cargo_session_data and cargo_session_data.get('materials_mined'):
                    try:
                        mat_tons = float(cargo_session_data['materials_mined'].get(material_name, 0.0))
                    except Exception:
                        mat_tons = 0.0

                if mat_tons and mat_tons > 0:
                    parts.append(f"  • Tons: {mat_tons:.1f}t")
                    if count > 0:
                        tons_per_hit = mat_tons / count
                        parts.append(f"  • Tons/Hit: {tons_per_hit:.2f}t/hit")
                elif mat_tons == 0.0:
                    # Still emit a line to make report consistent
                    parts.append(f"  • Tons: 0.0t")
            
            # Overall quality assessment - use same yield calculation as CSV
            try:
                # Try to use prospector reports yield calculation first
                raw_yields = self._calculate_yield_from_prospector_reports()
                if raw_yields:
                    # Use prospector reports calculation
                    overall_avg = sum(raw_yields.values()) / len(raw_yields)
                    yield_source = "prospector reports"
                else:
                    # Fallback to Material Analysis
                    all_percentages = []
                    for stats in material_summary.values():
                        if stats['find_count'] > 0 and stats['avg_percentage'] is not None:
                            all_percentages.extend([stats['avg_percentage']] * stats['find_count'])

                    if all_percentages:
                        overall_avg = sum(all_percentages) / len(all_percentages)
                        yield_source = "material analysis"
                    else:
                        overall_avg = 0.0
                        yield_source = "no data"
            except:
                # Final fallback to Material Analysis
                all_percentages = []
                for stats in material_summary.values():
                    if stats['find_count'] > 0:
                        all_percentages.extend([stats['avg_percentage']] * stats['find_count'])
                
                if all_percentages:
                    overall_avg = sum(all_percentages) / len(all_percentages)
                    yield_source = "material analysis"
                else:
                    overall_avg = 0.0
                    yield_source = "no data"

            if overall_avg > 0:
                parts.append(f"\nOverall Quality: {overall_avg:.1f}% average yield")
                
                # Best performer
                best_material = sorted_materials[0]
                best_avg = best_material[1]['avg_percentage'] or 0.0
                parts.append(f"Best Performer: {best_material[0]} ({best_avg:.1f}% avg, {best_material[1]['find_count']}x finds)")

        yield_dist = self.session_analytics.get_yield_distribution()
        if yield_dist['total']:
            parts.append(f"\n=== {YIELD_SECTION} ===")
            parts.extend(yield_report_lines(yield_dist))
        mineral_rows = self.session_analytics.get_mineral_distribution()
        if mineral_rows:
            parts.append(f"\n=== {MINERAL_SECTION} ===")
            parts.extend(mineral_report_lines(mineral_rows, len(self.session_analytics.asteroid_minerals)))

        # Add material breakdown from cargo tracking if available
        if cargo_session_data and cargo_session_data.get('materials_mined'):
            parts.append("\n=== CARGO MATERIAL BREAKDOWN ===")
            materials_mined = cargo_session_data['materials_mined']
            prospectors_used = cargo_session_data.get('prospectors_used', 0)
            
            parts.append(f"Prospector Limpets Used: {prospectors_used}")
            parts.append(f"Materials Collected: {len(materials_mined)} types")
            parts.append("")
            
            # Calculate session duration for TPH
            session_duration_hours = cargo_session_data.get('session_duration', 0) / 3600.0
            
            # Sort materials by quantity (highest first)
            sorted_materials = sorted(materials_mined.items(), key=lambda x: x[1], reverse=True)
            
            for material_name, quantity in sorted_materials:
                if session_duration_hours > 0:
                    mat_tph = quantity / session_duration_hours
                    parts.append(f"{material_name}: {quantity:.1f}t ({mat_tph:.1f} t/hr)")
                else:
                    parts.append(f"{material_name}: {quantity:.1f}t")
            
            # Note: Total cargo collected is calculated from individual materials above
            # Don't add a separate "Total Cargo Collected" line as it's redundant
        
        # Add engineering materials section if available (Option 2: Grouped by grade)
        if cargo_session_data and cargo_session_data.get('engineering_materials'):
            eng_materials = cargo_session_data['engineering_materials']
            
            if eng_materials:
                parts.append("\n=== ENGINEERING MATERIALS COLLECTED ===")
                parts.append("")
                
                # Get material grades from cargo monitor
                material_grades = {}
                if self.main_app and hasattr(self.main_app, 'cargo_monitor'):
                    material_grades = self.main_app.cargo_monitor.MATERIAL_GRADES
                
                # Group materials by grade
                materials_by_grade = {}
                for material_name, quantity in eng_materials.items():
                    grade = material_grades.get(material_name, 0)
                    if grade not in materials_by_grade:
                        materials_by_grade[grade] = []
                    materials_by_grade[grade].append((material_name, quantity))
                
                # Grade descriptions
                grade_names = {
                    1: "Grade 1 (Very Common)",
                    2: "Grade 2 (Common)",
                    3: "Grade 3 (Standard)",
                    4: "Grade 4 (Rare)"
                }
                
                # Output grouped by grade
                total_pieces = 0
                for grade in sorted(materials_by_grade.keys()):
                    parts.append(grade_names.get(grade, f"Grade {grade}") + ":")
                    
                    # Sort materials alphabetically within each grade
                    for material_name, quantity in sorted(materials_by_grade[grade]):
                        parts.append(f"  {material_name}: {quantity}")
                        total_pieces += quantity
                    parts.append("")  # Empty line between grades
                
                parts.append(f"Total Engineering Materials: {total_pieces} pieces")
        
        # Add comment if provided
        if comment.strip():
            parts.append(f"\n=== SESSION COMMENT ===")
            parts.append(comment.strip())
        
        _atomic_write_text(fpath, "\n".join(parts) + "\n")
        return fpath

    def _update_csv_with_session(self, system: str, body: str, elapsed: str, total_tons: float, overall_tph: float, cargo_session_data: dict = None, comment: str = "", session_timestamp: str = None) -> bool:
        """Add new session data to the CSV index; False when it couldn't be saved"""
        try:
            csv_path = os.path.join(self.reports_dir, "sessions_index.csv")
            
            # Use provided timestamp or generate new one (normalize format for consistency)
            if session_timestamp:
                # Convert filename format (2025-01-15_14-30-00) to CSV format (2025-01-15T14:30:00)
                # Replace first underscore with T, then replace hyphens in time part with colons
                parts = session_timestamp.split('_')
                if len(parts) == 2:
                    date_part = parts[0]
                    time_part = parts[1].replace('-', ':')
                    timestamp_local = f"{date_part}T{time_part}"
                else:
                    timestamp_local = dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            else:
                # Fallback for backward compatibility
                timestamp_local = dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            
            # Get Material Analysis data
            material_summary = self.session_analytics.get_live_summary()
            session_info = self.session_analytics.get_session_info()
            
            asteroids_prospected = session_info.get('asteroids_prospected', 0)
            
            # Count materials from either Material Analysis or prospector reports
            if material_summary:
                materials_tracked = len(material_summary)
            elif hasattr(self, 'session_yield_data') and self.session_yield_data:
                materials_tracked = len(self.session_yield_data)
            else:
                materials_tracked = 0
            
            # Calculate hit rate and quality metrics
            hit_rate = 0.0
            avg_quality = 0.0
            best_material = ""
            yield_display_string = "0.0"  # Initialize to prevent undefined variable error
            total_avg_yield = 0.0  # Initialize total average yield
            
            raw_yields = {}
            if material_summary and asteroids_prospected > 0:
                # Hit rate: percentage of asteroids with valuable minerals
                session_info = self.session_analytics.get_session_info()
                asteroids_with_materials = session_info.get('asteroids_with_materials', 0)
                hit_rate = (asteroids_with_materials / asteroids_prospected) * 100.0
                
                # NEW: Calculate yield from prospector reports data using selected materials only
                raw_yields = {}
                yield_display_string = "0.0"  # Always initialize to valid default
                total_avg_yield = 0.0
                try:
                    raw_yields = self._calculate_yield_from_prospector_reports()
                    if raw_yields:
                        # Create display string for yield column
                        yield_display_string = self._format_yield_display(raw_yields)
                        # Use weighted average for numerical sorting
                        avg_quality = sum(raw_yields.values()) / len(raw_yields)
                    else:
                        avg_quality = 0.0
                        yield_display_string = "0.0"
                    
                    # Calculate total average yield across all asteroids
                    total_avg_yield = self._calculate_total_average_yield()
                except Exception as e:
                    # Fallback to old method if new calculation fails
                    raw_yields = {}  # Initialize raw_yields to prevent UnboundLocalError
                    all_percentages = []
                    for stats in material_summary.values():
                        if stats['find_count'] > 0 and stats['avg_percentage'] is not None:
                            all_percentages.extend([stats['avg_percentage']] * stats['find_count'])
                    if all_percentages:
                        avg_quality = sum(all_percentages) / len(all_percentages)
                        yield_display_string = f"{avg_quality:.1f}"
                    else:
                        avg_quality = 0.0
                        yield_display_string = "0.0"

                # Best material
                best_performer = max(material_summary.items(), key=lambda x: x[1]['avg_percentage'] or 0.0)
                best_performer_avg = best_performer[1]['avg_percentage'] or 0.0
                best_material = f"{best_performer[0]} ({best_performer_avg:.1f}%)"
            
            # Add cargo tracking data if available
            materials_breakdown = ""
            material_tph_breakdown = ""  # New field for per-material TPH
            prospectors_used = 0
            engineering_materials_str = ""  # New field for engineering materials
            if cargo_session_data:
                materials_mined = cargo_session_data.get('materials_mined', {})
                prospectors_used = cargo_session_data.get('prospectors_used', 0)
                
                # Format materials_breakdown from materials_mined (with yields if available)
                if materials_mined:
                    breakdown_pairs = []
                    for mat_name, mat_tons in sorted(materials_mined.items(), key=lambda x: x[1], reverse=True):
                        # Add yield % if available from raw_yields
                        if raw_yields and mat_name in raw_yields:
                            breakdown_pairs.append(f"{mat_name}: {mat_tons:.1f}t ({raw_yields[mat_name]:.1f}%)")
                        else:
                            breakdown_pairs.append(f"{mat_name}: {mat_tons:.1f}t")
                    materials_breakdown = "; ".join(breakdown_pairs)
                
                # Calculate per-material TPH
                session_duration_seconds = cargo_session_data.get('session_duration', 0)
                print(f"[DEBUG CSV] session_duration from cargo: {session_duration_seconds}")
                print(f"[DEBUG CSV] materials_mined: {materials_mined}")
                session_duration_hours = session_duration_seconds / 3600.0
                if session_duration_hours > 0 and materials_mined:
                    tph_pairs = []
                    for mat_name, mat_tons in sorted(materials_mined.items()):
                        mat_tph = mat_tons / session_duration_hours
                        tph_pairs.append(f"{mat_name}: {mat_tph:.1f}")
                    material_tph_breakdown = ", ".join(tph_pairs)
                    print(f"[DEBUG CSV] material_tph_breakdown: {material_tph_breakdown}")
                else:
                    print(f"[DEBUG CSV] No TPH calculated - duration_hours={session_duration_hours}, has_materials={bool(materials_mined)}")
                
                # Format engineering materials as "Iron:45,Nickel:23,Carbon:89"
                eng_materials = cargo_session_data.get('engineering_materials', {})
                if eng_materials:
                    engineering_materials_str = ",".join([f"{mat}:{qty}" for mat, qty in sorted(eng_materials.items())])
            
            # Get ship name for this session
            ship_name_for_session = ""
            if hasattr(self, 'session_ship_name'):
                ship_name_for_session = self.session_ship_name
            
            # New session data with Material Analysis metrics and cargo data (ship_name is NOT in CSV - only in TXT/HTML reports)
            new_session = {
                'timestamp_utc': timestamp_local,  # Keep field name for compatibility but use local time
                'system': system,
                'body': body,
                'elapsed': elapsed,
                'total_tons': total_tons,
                'overall_tph': overall_tph,
                'asteroids_prospected': asteroids_prospected,
                'materials_tracked': materials_tracked,
                'hit_rate_percent': round(hit_rate, 1),
                'avg_quality_percent': yield_display_string,  # Store formatted string for display
                'total_average_yield': round(total_avg_yield, 1) if total_avg_yield > 0 else 0.0,
                'best_material': best_material,
                'materials_breakdown': materials_breakdown,
                'material_tph_breakdown': material_tph_breakdown,  # Add per-material TPH
                'prospectors_used': prospectors_used,
                'engineering_materials': engineering_materials_str,  # Add engineering materials
                'comment': comment,
                'commander': getattr(getattr(getattr(self, 'main_app', None), 'cargo_monitor', None),
                                     'commander_id', None) or ''
            }
            
            sessions = read_csv_rows(csv_path)[1] if os.path.exists(csv_path) else []
            sessions.append(new_session)
            write_csv_rows(csv_path, CSV_FIELDS, sessions)
            return True

        except Exception as e:
            log.error(f"Failed to update CSV: {e}")
            return False

    def _update_existing_csv_row(self, timestamp_local: str, updated_data: dict) -> bool:
        """Update an existing CSV row with new data after manual materials are added"""
        try:
            csv_path = os.path.join(self.reports_dir, "sessions_index.csv")
            
            # If CSV doesn't exist, nothing to update
            if not os.path.exists(csv_path):
                return False
                
            # Read existing CSV data
            sessions = []
            with open(csv_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                sessions = list(reader)
            
            # Find and update the matching row by timestamp
            updated = False
            for session in sessions:
                if session.get('timestamp_utc') == timestamp_local:
                    # Update the session with new data
                    session.update(updated_data)
                    updated = True
                    break
            
            if updated:
                # Write back to CSV with updated data
                with open(csv_path, 'w', newline='', encoding='utf-8') as f:
                    fieldnames = ['timestamp_utc', 'system', 'body', 'elapsed', 'total_tons', 'overall_tph', 
                                'asteroids_prospected', 'materials_tracked', 'hit_rate_percent', 
                                'avg_quality_percent', 'total_average_yield', 'best_material', 'materials_breakdown', 'prospectors_used', 'comment']
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()
                    for _r in sessions:
                        if 'total_finds' in _r:
                            _r.pop('total_finds', None)
                    writer.writerows(sessions)
                
                print(f"Updated CSV row for session {timestamp_local}")
                return True
            else:
                print(f"No matching CSV row found for timestamp {timestamp_local}")
                return False
                
        except Exception as e:
            log.error(f"Failed to update existing CSV row: {e}")
            return False

    # -------------------- Session Statistics Functions --------------------

    def _calculate_session_statistics(self, sessions=None) -> dict:
        """Calculate comprehensive statistics from all mining sessions"""
        csv_path = os.path.join(self.reports_dir, "sessions_index.csv")
        
        if sessions is None:
            if not os.path.exists(csv_path):
                # Try to rebuild CSV from existing session files
                try:
                    self._rebuild_csv_from_files_tab(csv_path, silent=True)
                except Exception as e:
                    print(f"Could not rebuild CSV: {e}")
                    return {}
            
                # Check again after rebuild attempt
                if not os.path.exists(csv_path):
                    return {}
        
        try:
            import csv
            from collections import defaultdict, Counter
            from datetime import datetime
            
            if sessions is None:
                with open(csv_path, 'r', encoding='utf-8') as f:
                    sessions = list(csv.DictReader(f))

            if not sessions:
                return {}
            
            # Initialize statistics
            stats = {
                'total_sessions': len(sessions),
                'total_time_hours': 0,
                'total_tonnage': 0,
                'systems_visited': set(),
                'material_totals': defaultdict(float),
                'system_stats': defaultdict(lambda: {'sessions': 0, 'tonnage': 0, 'time_hours': 0}),
                'location_stats': defaultdict(lambda: {'sessions': 0, 'tonnage': 0, 'time_hours': 0}),
                'best_session': {'tph': 0, 'tonnage': 0, 'session': None},
                'avg_tph': 0,
                'unique_systems': 0,
                'most_mined_system': '',
                'most_mined_location': '',
                'most_collected_material': '',
                'total_asteroids': 0,
                'avg_hit_rate': 0
            }
            
            # Process each session
            total_tph_sum = 0
            total_hit_rate_sum = 0
            valid_tph_sessions = 0
            valid_hit_rate_sessions = 0
            
            for session in sessions:
                try:
                    # Parse session data
                    system = session.get('system', '')
                    body = session.get('body', '')
                    elapsed = session.get('elapsed', '0h 0m')
                    tonnage = float(session.get('total_tons', 0) or 0)
                    tph = float(session.get('overall_tph', 0) or 0)
                    asteroids = int(session.get('asteroids_prospected', 0) or 0)
                    hit_rate = float(session.get('hit_rate_percent', 0) or 0)
                    materials_breakdown = session.get('materials_breakdown', '')
                    
                    # Convert elapsed time to hours
                    time_hours = self._parse_elapsed_to_hours(elapsed)
                    
                    # Update totals
                    stats['total_time_hours'] += time_hours
                    stats['total_tonnage'] += tonnage
                    stats['total_asteroids'] += asteroids
                    stats['systems_visited'].add(system)
                    
                    # Track TPH for average
                    if tph > 0:
                        total_tph_sum += tph
                        valid_tph_sessions += 1
                    
                    # Track hit rate for average
                    if hit_rate > 0:
                        total_hit_rate_sum += hit_rate
                        valid_hit_rate_sessions += 1
                    
                    # System statistics
                    stats['system_stats'][system]['sessions'] += 1
                    stats['system_stats'][system]['tonnage'] += tonnage
                    stats['system_stats'][system]['time_hours'] += time_hours
                    
                    # Location statistics (system + body)
                    location = f"{system} - {body}"
                    stats['location_stats'][location]['sessions'] += 1
                    stats['location_stats'][location]['tonnage'] += tonnage
                    stats['location_stats'][location]['time_hours'] += time_hours
                    
                    # Best session tracking
                    if tph > stats['best_session']['tph']:
                        stats['best_session']['tph'] = tph
                        stats['best_session']['session'] = f"{system} - {body}"
                    
                    if tonnage > stats['best_session']['tonnage']:
                        stats['best_session']['tonnage'] = tonnage
                    
                    # Parse materials breakdown - handle both formats
                    if materials_breakdown:
                        # Remove quotes if present
                        materials_breakdown = materials_breakdown.strip('"')
                        
                        # Check if it's the new format (with 't' units) or old format (semicolon separated)
                        if 't' in materials_breakdown:
                            # New format: "Platinum:6t" or "Osmium:3t, Platinum:280t" or "Bromellite: 81.0t (40.5%)"
                            materials = materials_breakdown.split(',') if ',' in materials_breakdown else [materials_breakdown]
                            for material_entry in materials:
                                if ':' in material_entry:
                                    material_name, amount_str = material_entry.split(':', 1)
                                    try:
                                        # Remove 't' and handle optional yield percentage "(XX.X%)"
                                        amount_str = amount_str.strip().replace('t', '')
                                        # Remove anything in parentheses (yield percentage)
                                        if '(' in amount_str:
                                            amount_str = amount_str.split('(')[0].strip()
                                        amount = float(amount_str)
                                        stats['material_totals'][material_name.strip()] += amount
                                    except ValueError:
                                        continue
                        else:
                            # Old format: "Bertrandite: 10; Bauxite: 43; Painite: 6"
                            materials = materials_breakdown.split(';')
                            for material_entry in materials:
                                if ':' in material_entry:
                                    material_name, amount_str = material_entry.split(':', 1)
                                    try:
                                        amount = float(amount_str.strip())
                                        stats['material_totals'][material_name.strip()] += amount
                                    except ValueError:
                                        continue
                    
                except (ValueError, TypeError) as e:
                    continue  # Skip invalid sessions
            
            # Calculate derived statistics
            stats['unique_systems'] = len(stats['systems_visited'])
            stats['avg_tph'] = total_tph_sum / valid_tph_sessions if valid_tph_sessions > 0 else 0
            stats['avg_hit_rate'] = total_hit_rate_sum / valid_hit_rate_sessions if valid_hit_rate_sessions > 0 else 0
            
            # Calculate average tons per asteroid from all sessions
            total_tons_per = 0
            valid_tpa_sessions = 0
            for session in sessions:
                try:
                    total_tons = float(session.get('total_tons', 0) or 0)
                    asteroids = int(session.get('asteroids_prospected', 0) or 0)
                    if asteroids > 0 and total_tons > 0:
                        tons_per = total_tons / asteroids
                        total_tons_per += tons_per
                        valid_tpa_sessions += 1
                except (ValueError, TypeError):
                    continue
            stats['avg_tons_per_asteroid'] = total_tons_per / valid_tpa_sessions if valid_tpa_sessions > 0 else 0
            
            # Find most mined system (by tonnage)
            if stats['system_stats']:
                most_mined = max(stats['system_stats'].items(), key=lambda x: x[1]['tonnage'])
                stats['most_mined_system'] = most_mined[0]
                stats['most_mined_system_tonnage'] = most_mined[1]['tonnage']
            
            # Find most mined location (by tonnage)
            if stats['location_stats']:
                most_mined_location = max(stats['location_stats'].items(), key=lambda x: x[1]['tonnage'])
                stats['most_mined_location'] = most_mined_location[0]
                stats['most_mined_location_tonnage'] = most_mined_location[1]['tonnage']
            
            # Find most collected material
            if stats['material_totals']:
                # Filter out summary entries like "Total Cargo Collected"
                actual_materials = {k: v for k, v in stats['material_totals'].items() 
                                  if k.lower() not in ['total cargo collected', 'total', 'cargo collected']}
                
                if actual_materials:
                    most_material = max(actual_materials.items(), key=lambda x: x[1])
                    stats['most_collected_material'] = most_material[0]
                    stats['most_collected_material_amount'] = most_material[1]
                else:
                    stats['most_collected_material'] = 'None'
                    stats['most_collected_material_amount'] = 0
                
                # Add material count (only actual materials)
                stats['material_count'] = len(actual_materials)
            else:
                stats['material_count'] = 0
            
            return stats
            
        except Exception as e:
            log.error(f"Error calculating session statistics: {e}")
            return {}

    def _parse_elapsed_to_hours(self, elapsed_str: str) -> float:
        """Convert elapsed time string to hours as float. Handles both formats:
        - '2h 21m' (old format)
        - '00:34:43' (new HH:MM:SS format)
        """
        try:
            import re
            
            # Check if it's HH:MM:SS format
            if ':' in elapsed_str and len(elapsed_str.split(':')) >= 2:
                # New format: HH:MM:SS or HH:MM
                time_parts = elapsed_str.split(':')
                hours = int(time_parts[0])
                minutes = int(time_parts[1])
                seconds = int(time_parts[2]) if len(time_parts) > 2 else 0
                
                return hours + (minutes / 60.0) + (seconds / 3600.0)
            else:
                # Old format: 2h 21m
                hours = 0
                minutes = 0
                
                # Extract hours
                hour_match = re.search(r'(\d+)h', elapsed_str)
                if hour_match:
                    hours = int(hour_match.group(1))
                
                # Extract minutes
                min_match = re.search(r'(\d+)m', elapsed_str)
                if min_match:
                    minutes = int(min_match.group(1))
                
                return hours + (minutes / 60.0)
        except:
            return 0.0

    def _refresh_session_statistics(self):
        if hasattr(self, 'session_statistics_panel'):
            self.session_statistics_panel.reload()
        commander_tab = getattr(getattr(self, 'main_app', None), 'commander_tab', None)
        if commander_tab is not None:
            commander_tab.records_changed()

    def _add_screenshots_to_report_internal(self, parent, report_id):
        """Pick screenshots, copy them next to the reports and link them to report_id; True if any were added."""
        try:
            # Get default screenshots folder from main app settings
            default_folder = os.path.join(os.path.expanduser("~"), "Pictures")
            if self.main_app and hasattr(self.main_app, 'screenshots_folder_path'):
                default_folder = self.main_app.screenshots_folder_path.get() or default_folder
            
            # Open file dialog to select image files
            file_types = [
                ("Image files", "*.png *.jpg *.jpeg *.gif *.bmp *.tiff"),
                ("PNG files", "*.png"),
                ("JPEG files", "*.jpg *.jpeg"),
                ("All files", "*.*")
            ]
            
            selected_files = filedialog.askopenfilenames(
                title=t('report_details.select_screenshots'),
                initialdir=default_folder,
                filetypes=file_types,
                parent=parent
            )
            
            if selected_files:
                # Create screenshots directory if it doesn't exist - use consistent app_dir logic
                screenshots_dir = os.path.join(get_reports_dir(), "Detailed Reports", "Screenshots")
                os.makedirs(screenshots_dir, exist_ok=True)
                
                # Copy selected files to screenshots directory
                copied_files = []
                for file_path in selected_files:
                    try:
                        filename = os.path.basename(file_path)
                        dest_path = os.path.join(screenshots_dir, filename)
                        
                        # Add timestamp if file already exists
                        if os.path.exists(dest_path):
                            name, ext = os.path.splitext(filename)
                            timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
                            filename = f"{name}_{timestamp}{ext}"
                            dest_path = os.path.join(screenshots_dir, filename)
                        
                        # Copy the file
                        import shutil
                        shutil.copy2(file_path, dest_path)
                        copied_files.append(dest_path)
                        
                    except Exception as e:
                        log.error(f"Error copying {file_path}: {e}")
                
                if copied_files:
                    return self._store_report_screenshots(report_id, copied_files)

        except Exception as e:
            log.error(f"Error in internal screenshot function: {e}")
        return False

    def _store_report_screenshots(self, report_id, screenshot_paths):
        """Store screenshot associations for a specific report"""
        try:
            import json
            # Use centralized path utility for screenshots mapping file
            screenshots_map_file = os.path.join(get_reports_dir(), "Detailed Reports", "screenshot_mappings.json")
            
            # Load existing mappings
            mappings = {}
            if os.path.exists(screenshots_map_file):
                try:
                    with open(screenshots_map_file, 'r', encoding='utf-8') as f:
                        mappings = json.load(f)
                except (OSError, ValueError) as e:
                    # Writing now would drop every other report's screenshots
                    log.error(f"Screenshot list unreadable, not saving: {e}")
                    return False

            # Add new screenshots to this report (append to existing)
            if report_id not in mappings:
                mappings[report_id] = []
            
            # Add only new screenshots (avoid duplicates)
            for path in screenshot_paths:
                if path not in mappings[report_id]:
                    mappings[report_id].append(path)
            
            # Save updated mappings
            _atomic_write_text(screenshots_map_file, json.dumps(mappings, indent=2), allow_fallback=False)
            return True
        except Exception as e:
            log.error(f"Error storing screenshot mappings: {e}")
            return False

    def _get_report_screenshots(self, report_id):
        """Get screenshots associated with a specific report"""
        try:
            import json
            # Use centralized path utility for screenshots mapping file
            screenshots_map_file = os.path.join(get_reports_dir(), "Detailed Reports", "screenshot_mappings.json")
            
            if not os.path.exists(screenshots_map_file):
                return []
                
            with open(screenshots_map_file, 'r') as f:
                mappings = json.load(f)
                
            return mappings.get(report_id, [])
            
        except Exception as e:
            log.error(f"Error loading screenshot mappings: {e}")
            return []

    def _load_enhanced_report_mappings(self):
        """Load detailed report mappings from JSON file"""
        try:
            mappings_file = os.path.join(self.reports_dir, "Detailed Reports", "detailed_report_mappings.json")
            if os.path.exists(mappings_file):
                with open(mappings_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            return {}
        except Exception as e:
            log.error(f"Error loading detailed report mappings: {e}")
            return {}

    def _get_report_filenames(self, report_id):
        """Get HTML filename for a report_id"""
        try:
            mappings = self._load_enhanced_report_mappings()
            if report_id in mappings:
                mapping = mappings[report_id]
                # Handle both new dict format and legacy string format
                if isinstance(mapping, dict):
                    # Backward compatibility for existing dict format
                    return mapping.get('html_filename')
                else:
                    # Simple string format
                    return mapping
            return None
        except Exception as e:
            log.error(f"Error getting report filenames: {e}")
            return None

    def _open_enhanced_report(self, report_id):
        """Open the detailed HTML report for the given report_id"""
        try:
            # Get HTML filename
            html_filename = self._get_report_filenames(report_id)
            
            if html_filename:
                html_path = os.path.join(self.reports_dir, "Detailed Reports", html_filename)
                
                if os.path.exists(html_path):
                    # Open the HTML file in the default browser
                    import webbrowser
                    webbrowser.open(f"file:///{html_path.replace(os.sep, '/')}")
                else:
                    from app_utils import centered_message
                    centered_message(self.winfo_toplevel(), t('context_menu.file_not_found'), 
                                   f"{t('context_menu.file_not_found_msg')}\n{html_path}")
            else:
                # Extract session info from report_id for better user feedback
                parts = report_id.split('_', 2)  # Split into max 3 parts: date, system, body
                display_date = parts[0] if len(parts) > 0 else "Unknown"
                system = parts[1] if len(parts) > 1 else "Unknown"
                body = parts[2] if len(parts) > 2 else "Unknown"
                
                from app_utils import centered_message
                centered_message(self.winfo_toplevel(), t('context_menu.no_detailed_report_title'),
                                 f"{t('context_menu.no_detailed_report_msg')}\n\n"
                                 f"{t('context_menu.session_info', date=display_date, system=system, body=body)}")
                
        except Exception as e:
            log.error(f"Error opening detailed report: {e}")
            from app_utils import centered_message
            centered_message(self.winfo_toplevel(), t('common.error'), f"Failed to open detailed report: {e}")

    def _extract_session_type_from_data(self, session_data):
        """Extract session type from session data (header or other fields)"""
        # First check if session_type is already in data (new sessions)
        if 'session_type' in session_data and session_data['session_type']:
            session_type = session_data['session_type']
            # Clean up (remove parentheses if present)
            return session_type.replace("(", "").replace(")", "")
        
        # Try to parse from header field (for old sessions stored in TXT files)
        header = session_data.get('header', '')
        if header:
            if "(Multi-Session)" in header:
                return "Multi-Session"
            elif "(Single Session)" in header:
                return "Single Session"
        
        # Try to read the TXT file if file_path is available
        file_path = session_data.get('file_path', '')
        
        if file_path and os.path.exists(file_path):
            try:
                first_line = read_session_report(file_path).split('\n', 1)[0].strip()
                if "(Multi-Session)" in first_line:
                    return "Multi-Session"
                elif "(Single Session)" in first_line:
                    return "Single Session"
            except Exception as e:
                pass
        
        # Fallback: Single Session (default for old reports without type info)
        return "Single Session"
