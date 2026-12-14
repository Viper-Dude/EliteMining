"""
User Database Management for EliteMining
Handles hotspot data and visited systems tracking
"""

import os
import sys
import shutil
import sqlite3
import logging
import math
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime
from app_utils import get_app_data_dir

log = logging.getLogger("EliteMining.UserDatabase")


def calculate_ring_density(mass: float, inner_radius: float, outer_radius: float) -> Optional[float]:
    """
    Calculate ring density using area-based formula matching EDTools method.
    
    Formula: Density = M / π(R²outer - R²inner)
    Where radii are scaled by dividing by 1,000
    
    Args:
        mass: Ring mass (from journal, in game units)
        inner_radius: Inner radius in meters (from journal)
        outer_radius: Outer radius in meters (from journal)
    
    Returns:
        Calculated density as float, or None if calculation not possible
        
    Example:
        >>> calculate_ring_density(5965100000, 64972000, 66417000)
        10.00094414
    """
    try:
        # Validate inputs
        if mass <= 0 or inner_radius <= 0 or outer_radius <= 0:
            return None
            
        if outer_radius <= inner_radius:
            return None
        
        # Scale radii (divide by 1000 as per EDTools formula)
        r_inner_scaled = inner_radius / 1000
        r_outer_scaled = outer_radius / 1000
        
        # Calculate area: π(R²outer - R²inner)
        area = math.pi * (r_outer_scaled**2 - r_inner_scaled**2)
        
        if area <= 0:
            return None
        
        # Calculate density: M / area
        density = mass / area
        
        # Round to 6 decimal places for consistency with EDTools
        return round(density, 6)
        
    except (ValueError, TypeError, ZeroDivisionError) as e:
        log.warning(f"Failed to calculate density: {e}")
        return None


def _local_date(ts: str) -> str:
    if ts.endswith('Z'):
        try:
            return datetime.fromisoformat(ts.replace('Z', '+00:00')).astimezone().strftime('%Y-%m-%d')
        except ValueError:
            pass
    return ts[:10]


class UserDatabase:
    """Manages user-specific data including hotspots and visited systems"""
    
    def __init__(self, db_path: Optional[str] = None):
        """Initialize the user database
        
        Args:
            db_path: Path to database file. If None, uses default location.
        """
        if db_path is None:
            # Place database in data directory using proper path resolution
            app_dir = get_app_data_dir()
            data_dir = os.path.join(app_dir, "data")
            
            # Create data directory if it doesn't exist
            os.makedirs(data_dir, exist_ok=True)
            
            db_path = os.path.join(data_dir, "user_data.db")
            
        self.db_path = db_path
        self._enable_wal_mode()
        self._create_tables()
        self._run_migrations()

    def _enable_wal_mode(self) -> None:
        """Switch the db file to WAL journal mode (persists in the file header).

        Rollback-journal mode (the sqlite3 default) locks the whole file during
        writes, so a search-worker query can block a main-thread connection to
        the same file (or vice versa). WAL lets readers and a writer proceed
        concurrently, which is what search worker threads need since every
        method here opens its own short-lived connection.
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute('PRAGMA journal_mode=WAL')
        except Exception as e:
            print(f"[DB] Could not enable WAL mode: {e}")
    
    def _get_migration_version(self, migration_name: str) -> int:
        """Get the version number for a specific migration"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                # Create migration tracking table if it doesn't exist
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS migration_history (
                        migration_name TEXT PRIMARY KEY,
                        version INTEGER DEFAULT 0,
                        applied_at TEXT
                    )
                ''')
                cursor.execute('SELECT version FROM migration_history WHERE migration_name = ?', (migration_name,))
                result = cursor.fetchone()
                return result[0] if result else 0
        except Exception:
            return 0
    
    def _set_migration_version(self, migration_name: str, version: int) -> None:
        """Set the version number for a specific migration"""
        try:
            from datetime import datetime
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT OR REPLACE INTO migration_history (migration_name, version, applied_at)
                    VALUES (?, ?, ?)
                ''', (migration_name, version, datetime.now().isoformat()))
                conn.commit()
        except Exception as e:
            print(f"[MIGRATION] Error setting migration version: {e}")
        
    def _run_migrations(self) -> None:
        """Run database migrations silently on startup (only runs each migration once)"""
        try:
            # Tables created before the UNIQUE constraint existed in _create_tables() have
            # no protection against duplicate inserts - must run before any hotspot merge
            self._ensure_hotspot_unique_index()

            # Migration v4.4.6: Normalize material names to fix language duplicates
            self._migrate_material_names_v446()
            
            # v4.7.2: Apply overlap data from CSV file (version 3 - added new overlaps)
            if self._get_migration_version('overlap_csv') < 3:
                log.info("[Migration] Applying overlap data from CSV...")
                print("[MIGRATION] Applying overlap data from CSV...")
                self._apply_overlap_data_from_csv()
                self._set_migration_version('overlap_csv', 3)
            else:
                log.debug("[Migration] Overlap CSV already applied (version 3)")
            
            # v4.7.2: Apply RES site data from CSV file (version 3 - added new RES sites)
            if self._get_migration_version('res_csv') < 3:
                log.info("[Migration] Applying RES site data from CSV...")
                print("[MIGRATION] Applying RES site data from CSV...")
                self._apply_res_data_from_csv()
                self._set_migration_version('res_csv', 3)
            else:
                log.debug("[Migration] RES CSV already applied (version 3)")
            
            # v4.7.2 / v5.2.5: Merge hotspot data from bundled install database (one-time migration)
            # Both keys point at the same bundled file - run once and mark both, so a db that
            # never applied v4.7.2 doesn't pay for two full merge passes (and two backups) in a row
            if self._get_migration_version('hotspot_merge_v472') < 1 or self._get_migration_version('hotspot_merge_v525') < 1:
                log.info("[Migration] Merging hotspot data from bundled database...")
                print("[MIGRATION] Merging hotspot data from bundled database...")
                self._merge_hotspots_from_bundled_db()
                self._set_migration_version('hotspot_merge_v472', 1)
                self._set_migration_version('hotspot_merge_v525', 1)
            else:
                log.debug("[Migration] Hotspot merge already applied")
            
            # v4.7.6: Fix corrupted body_name entries where body_name has wrong system prefix
            # e.g., system_name="Palliyan" but body_name="HIP 54072 A 1 A Ring"
            if self._get_migration_version('fix_body_name_prefix_v476') < 1:
                log.info("[Migration] Fixing corrupted body_name prefixes...")
                print("[MIGRATION] Fixing corrupted body_name prefixes...")
                self._fix_body_name_prefix_corruption()
                self._set_migration_version('fix_body_name_prefix_v476', 1)
            else:
                log.debug("[Migration] Body name prefix fix v4.7.6 already applied")
            
            # v4.7.7: Normalize multi-star system names and backfill coordinates
            # e.g., system="HIP 39383 BC", body="3 A Ring" -> system="HIP 39383", body="BC 3 A Ring"
            if self._get_migration_version('normalize_multistar_systems') < 1:
                log.info("[Migration] Normalizing multi-star system names...")
                print("[MIGRATION] Normalizing multi-star system names...")
                self._normalize_multistar_system_names()
                self._set_migration_version('normalize_multistar_systems', 1)
            else:
                log.debug("[Migration] Multi-star system normalization already applied")
            
            # v4.8.8: Add reserve_level column and migrate data from density column
            # The density column was being used to store reserve level text (Pristine, Major, etc.)
            # This migration adds a proper reserve_level TEXT column and copies the data
            if self._get_migration_version('add_reserve_level_column') < 1:
                log.info("[Migration] Adding reserve_level column...")
                print("[MIGRATION] Adding reserve_level column...")
                self._add_reserve_level_column()
                self._set_migration_version('add_reserve_level_column', 1)
            else:
                log.debug("[Migration] Reserve level column already added")
            
            # v4.8.10: Fix hotspot_count=0 entries created by bugs in earlier versions
            # - Delete placeholder "Unknown" material entries with count=0
            # - Update any remaining count=0 entries to count=1 (if hotspot exists, count >= 1)
            if self._get_migration_version('fix_zero_hotspot_count') < 1:
                log.info("[Migration] Fixing hotspot_count=0 entries...")
                print("[MIGRATION] Fixing hotspot_count=0 entries...")
                self._fix_zero_hotspot_count_entries()
                self._set_migration_version('fix_zero_hotspot_count', 1)
            else:
                log.debug("[Migration] Zero hotspot count fix already applied")

            # Clear leftover numeric density values from the reserve_level column
            if self._get_migration_version('clear_numeric_reserve_levels') < 1:
                log.info("[Migration] Clearing numeric reserve_level values...")
                self._clear_numeric_reserve_levels()
                self._set_migration_version('clear_numeric_reserve_levels', 1)

            self._cleanup_bundled_reference_db()

        except Exception as e:
            print(f"[MIGRATION ERROR] {e}")
            log.error(f"[Migration] Error during migration: {e}")
            import traceback
            traceback.print_exc()
            log.error(traceback.format_exc())

    def _ensure_hotspot_unique_index(self) -> None:
        """Ensure hotspot_data has a unique index on (system_name, body_name, material_name).

        The UNIQUE constraint only exists because it's part of the CREATE TABLE
        statement in _create_tables() - on any live db whose table was already
        created by an older version of the app (before that constraint was added),
        CREATE TABLE IF NOT EXISTS is a no-op and the table has no uniqueness
        enforcement at all. Without it, INSERT OR IGNORE in the hotspot merge
        migrations silently inserts full duplicates instead of skipping them.

        Cheap and safe to run on every startup: if the index already exists this
        is a fast no-op; if duplicates already exist, dedupe them first (merging
        any user-set tags onto the surviving row) so the index can be created.
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                try:
                    cursor.execute('''
                        CREATE UNIQUE INDEX IF NOT EXISTS idx_hotspot_unique_key
                        ON hotspot_data(system_name, body_name, material_name)
                    ''')
                    conn.commit()
                    return
                except sqlite3.IntegrityError:
                    pass  # duplicates exist - dedupe below before retrying

                log.warning("[Migration] hotspot_data has duplicate keys - deduplicating before enforcing unique index")
                print("[MIGRATION] Deduplicating hotspot_data before enforcing unique index...")

                # Merge any user-set tags/counts from duplicates onto the surviving
                # (highest id) row before deleting the rest, so nothing is lost
                cursor.execute('''
                    UPDATE hotspot_data
                    SET overlap_tag = (SELECT MAX(h2.overlap_tag) FROM hotspot_data h2
                                        WHERE h2.system_name = hotspot_data.system_name
                                          AND h2.body_name = hotspot_data.body_name
                                          AND h2.material_name = hotspot_data.material_name),
                        res_tag = (SELECT MAX(h2.res_tag) FROM hotspot_data h2
                                    WHERE h2.system_name = hotspot_data.system_name
                                      AND h2.body_name = hotspot_data.body_name
                                      AND h2.material_name = hotspot_data.material_name),
                        reserve_level = (SELECT MAX(h2.reserve_level) FROM hotspot_data h2
                                          WHERE h2.system_name = hotspot_data.system_name
                                            AND h2.body_name = hotspot_data.body_name
                                            AND h2.material_name = hotspot_data.material_name),
                        hotspot_count = (SELECT MAX(h2.hotspot_count) FROM hotspot_data h2
                                          WHERE h2.system_name = hotspot_data.system_name
                                            AND h2.body_name = hotspot_data.body_name
                                            AND h2.material_name = hotspot_data.material_name)
                    WHERE id IN (
                        SELECT MAX(id) FROM hotspot_data
                        GROUP BY system_name, body_name, material_name
                        HAVING COUNT(*) > 1
                    )
                ''')

                cursor.execute('''
                    DELETE FROM hotspot_data
                    WHERE id NOT IN (
                        SELECT MAX(id) FROM hotspot_data
                        GROUP BY system_name, body_name, material_name
                    )
                ''')
                removed = cursor.rowcount
                conn.commit()

                cursor.execute('''
                    CREATE UNIQUE INDEX IF NOT EXISTS idx_hotspot_unique_key
                    ON hotspot_data(system_name, body_name, material_name)
                ''')
                conn.commit()

                print(f"[MIGRATION] Removed {removed} duplicate hotspot entries, unique index now enforced")
                log.info(f"[Migration] Removed {removed} duplicate hotspot entries, unique index now enforced")

        except Exception as e:
            print(f"[MIGRATION] Warning: Could not ensure hotspot unique index: {e}")
            log.warning(f"[Migration] Could not ensure hotspot unique index: {e}")
            import traceback
            log.error(traceback.format_exc())

    def _migrate_material_names_v446(self) -> None:
        """Migrate material names to English-only format (v4.4.6)
        
        Fixes duplicate hotspots caused by mixed language entries.
        Runs once, silently on first startup after v4.4.6 update.
        """
        # Inline normalization to avoid circular import with journal_parser
        def normalize_name(name: str) -> str:
            """Normalize material name to English canonical form"""
            # Common non-English mappings (German, French, Spanish, etc.)
            mappings = {
                # German names
                'tieftemperaturdiamanten': 'Low Temperature Diamonds',
                'alexandrit': 'Alexandrite',
                'bromellit': 'Bromellite',
                'grandidierit': 'Grandidierite',
                'monazit': 'Monazite',
                'painit': 'Painite',
                'benito it': 'Benitoite',
                'musgrafit': 'Musgravite',
                'rhodplumsit': 'Rhodplumsite',
                'serendibit': 'Serendibite',
                'tritium': 'Tritium',  # Same in all languages
                'platin': 'Platinum',
                'leereopal': 'Void Opals',
                'leerenopal': 'Void Opals',
                # Standard English variants
                'lowtemperaturediamond': 'Low Temperature Diamonds',
                'low temp diamonds': 'Low Temperature Diamonds',
                'low temperature diamonds': 'Low Temperature Diamonds',
                'opal': 'Void Opals',
                'void opal': 'Void Opals',
                'void opals': 'Void Opals',
            }
            
            lower_name = name.lower().strip()
            if lower_name in mappings:
                return mappings[lower_name]
            
            # Title case for standard names
            return name.strip().title()
        
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Check if migration needed by looking for non-English material names
                cursor.execute("SELECT DISTINCT material_name FROM hotspot_data")
                materials = [row[0] for row in cursor.fetchall()]
                
                updates_needed = {}
                for material_name in materials:
                    normalized = normalize_name(material_name)
                    if material_name != normalized:
                        updates_needed[material_name] = normalized
                
                if not updates_needed:
                    print("[MIGRATION v4.4.6] No non-English material names found - database is clean")
                    log.debug("[Migration v4.4.6] No non-English material names found - database is clean")
                    return  # No migration needed
                
                print(f"[MIGRATION v4.4.6] Found {len(updates_needed)} material names to normalize:")
                log.info(f"[Migration v4.4.6] Found {len(updates_needed)} material names to normalize:")
                for old, new in updates_needed.items():
                    print(f"  '{old}' -> '{new}'")
                    log.info(f"  '{old}' -> '{new}'")
                
                for old_name, new_name in updates_needed.items():
                    # Check for duplicates that would be created
                    cursor.execute("""
                        SELECT DISTINCT h1.system_name, h1.body_name
                        FROM hotspot_data h1
                        WHERE h1.material_name = ?
                        AND EXISTS (
                            SELECT 1 FROM hotspot_data h2 
                            WHERE h2.system_name = h1.system_name 
                            AND h2.body_name = h1.body_name 
                            AND h2.material_name = ?
                        )
                    """, (old_name, new_name))
                    
                    duplicates = cursor.fetchall()
                    
                    if duplicates:
                        print(f"  [MIGRATION] Merging {len(duplicates)} duplicate entries for '{old_name}' -> '{new_name}'")
                        log.info(f"  Merging {len(duplicates)} duplicate entries for '{old_name}' -> '{new_name}'")
                    
                    # Merge duplicates: Keep the NEWER entry between old and new names
                    for system, body in duplicates:
                        # Get both entries
                        cursor.execute("""
                            SELECT id, scan_date, hotspot_count FROM hotspot_data
                            WHERE system_name = ? AND body_name = ? AND material_name IN (?, ?)
                            ORDER BY scan_date DESC
                        """, (system, body, old_name, new_name))
                        
                        entries = cursor.fetchall()
                        if len(entries) >= 2:
                            # Keep the newest entry, delete the rest
                            keep_id = entries[0][0]
                            cursor.execute("""
                                DELETE FROM hotspot_data
                                WHERE system_name = ? AND body_name = ? 
                                AND material_name IN (?, ?)
                                AND id != ?
                            """, (system, body, old_name, new_name, keep_id))
                            
                            # Update the kept entry to use the new name
                            cursor.execute("""
                                UPDATE hotspot_data 
                                SET material_name = ? 
                                WHERE id = ?
                            """, (new_name, keep_id))
                    
                    # Update remaining entries that don't have duplicates
                    cursor.execute("""
                        UPDATE hotspot_data 
                        SET material_name = ? 
                        WHERE material_name = ?
                    """, (new_name, old_name))
                
                conn.commit()
                print(f"[MIGRATION v4.4.6] ✅ Completed successfully - {len(updates_needed)} materials normalized")
                log.info(f"[Migration v4.4.6] Completed successfully - {len(updates_needed)} materials normalized")
                
        except Exception as e:
            print(f"[MIGRATION v4.4.6 ERROR] {e}")
            log.error(f"[Migration v4.4.6] Error: {e}")
            import traceback
            traceback.print_exc()
            raise
        
        # Migration v4.5.9: Clean up incorrectly extracted system names
        # Due to a bug in system name extraction from ring body names, some entries
        # were stored with wrong system names (e.g., "Omicron Capricorni B B" instead of "Omicron Capricorni B")
        # 
        # The bug pattern: System "X Y" with body "Z 3 A Ring" was incorrectly stored as
        # system "X Y Z" with body "3 A Ring" when current_system was not available.
        # 
        # Detection: Find system names ending with " X" (space + single letter) where body
        # starts with a number, and a matching correct entry exists.
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Find potentially incorrect entries:
                # - System name ends with space + single uppercase letter (A-Z)
                # - Body name starts with a digit
                # Pattern: "System Name X" | "1 A Ring" should be "System Name" | "X 1 A Ring"
                cursor.execute('''
                    SELECT DISTINCT h1.system_name, h1.body_name
                    FROM hotspot_data h1
                    WHERE h1.system_name GLOB '* [A-Z]'
                    AND h1.body_name GLOB '[0-9]*'
                ''')
                potential_duplicates = cursor.fetchall()
                
                if not potential_duplicates:
                    return
                
                total_deleted = 0
                systems_cleaned = set()
                
                for wrong_system, wrong_body in potential_duplicates:
                    # Extract the letter suffix from wrong system name
                    # e.g., "Omicron Capricorni B B" -> suffix="B", correct_system="Omicron Capricorni B"
                    parts = wrong_system.rsplit(' ', 1)
                    if len(parts) != 2:
                        continue
                    correct_system, letter_suffix = parts
                    
                    # Build what the correct body name should be
                    # e.g., wrong_body="4 B Ring", correct_body="B 4 B Ring"
                    correct_body = f"{letter_suffix} {wrong_body}"
                    
                    # Check if the correct entry exists
                    cursor.execute('''
                        SELECT COUNT(*) FROM hotspot_data 
                        WHERE system_name = ? AND body_name = ?
                    ''', (correct_system, correct_body))
                    
                    if cursor.fetchone()[0] > 0:
                        # Correct entry exists - this is a confirmed duplicate, delete the wrong one
                        cursor.execute('''
                            DELETE FROM hotspot_data 
                            WHERE system_name = ? AND body_name = ?
                        ''', (wrong_system, wrong_body))
                        deleted = cursor.rowcount
                        if deleted > 0:
                            total_deleted += deleted
                            systems_cleaned.add(wrong_system)
                
                if total_deleted > 0:
                    conn.commit()
                    print(f"[MIGRATION v4.5.9] ✅ Cleaned up {total_deleted} duplicate entries from {len(systems_cleaned)} incorrectly named system(s)")
                    for sys in sorted(systems_cleaned):
                        log.info(f"[Migration v4.5.9] Cleaned duplicates from '{sys}'")
                    
        except Exception as e:
            print(f"[MIGRATION v4.5.9 ERROR] {e}")
            log.error(f"[Migration v4.5.9] Error: {e}")
    
    def _apply_overlap_data_from_csv(self) -> None:
        """Apply overlap data from CSV file to hotspot entries
        
        Reads overlaps.csv from app/data folder and:
        1. Updates existing entries with overlap_tag (preserves user-set values)
        2. Inserts new entries for systems not in database
        
        CSV format: System,Body,Material,Overlap
        """
        import csv
        from datetime import datetime
        
        try:
            # Find the overlaps.csv file
            # Try relative to app/data directory first, then check common locations
            csv_paths = [
                os.path.join(os.path.dirname(__file__), 'data', 'overlaps.csv'),
                os.path.join(get_app_data_dir(), 'data', 'overlaps.csv'),  # For installed version
                os.path.join(os.path.dirname(os.path.dirname(__file__)), 'app', 'data', 'overlaps.csv'),
            ]
            
            # Log all paths being checked
            log.info(f"[Overlap CSV] Searching for overlaps.csv...")
            for path in csv_paths:
                exists = os.path.exists(path)
                log.info(f"[Overlap CSV] Checking: {path} - {'EXISTS' if exists else 'NOT FOUND'}")
            
            csv_path = None
            for path in csv_paths:
                if os.path.exists(path):
                    csv_path = path
                    break
            
            if not csv_path:
                # No CSV file found - this is normal for fresh installs
                log.warning("[Overlap CSV] No overlaps.csv found in any location")
                print("[MIGRATION] Warning: overlaps.csv not found")
                return
            
            log.info(f"[Overlap CSV] Using: {csv_path}")
            print(f"[MIGRATION] Found overlaps.csv at: {csv_path}")
            
            updated_count = 0
            inserted_count = 0
            skipped_count = 0
            scan_date = datetime.now().strftime('%Y-%m-%d')
            
            with open(csv_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                
                with sqlite3.connect(self.db_path) as conn:
                    cursor = conn.cursor()
                    
                    for row in reader:
                        system_name = row.get('System', '').strip()
                        body_name = row.get('Body', '').strip()
                        material = row.get('Material', '').strip()
                        overlap = row.get('Overlap', '').strip()
                        
                        if not all([system_name, body_name, material, overlap]):
                            continue
                        
                        # Normalize body name
                        body_name = self._normalize_body_name(body_name, system_name)
                        
                        # Check if entry exists
                        cursor.execute('''
                            SELECT overlap_tag FROM hotspot_data 
                            WHERE system_name = ? AND body_name = ? AND material_name = ?
                        ''', (system_name, body_name, material))
                        
                        result = cursor.fetchone()
                        
                        if result is None:
                            # Entry doesn't exist - INSERT new entry with overlap data
                            cursor.execute('''
                                INSERT INTO hotspot_data 
                                (system_name, body_name, material_name, hotspot_count, scan_date, 
                                 overlap_tag, coord_source, data_source)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            ''', (system_name, body_name, material, 0, scan_date, 
                                  overlap, 'overlap_csv', 'Overlap CSV Import'))
                            inserted_count += 1
                            continue
                        
                        current_tag = result[0]
                        if current_tag is not None:
                            # User already has a tag set - don't overwrite
                            skipped_count += 1
                            continue
                        
                        # Apply the overlap tag to existing entry
                        cursor.execute('''
                            UPDATE hotspot_data 
                            SET overlap_tag = ?
                            WHERE system_name = ? AND body_name = ? AND material_name = ?
                        ''', (overlap, system_name, body_name, material))
                        
                        if cursor.rowcount > 0:
                            updated_count += 1
                    
                    conn.commit()
            
            total = updated_count + inserted_count
            if total > 0:
                print(f"[OVERLAP DATA] Applied {total} overlaps ({updated_count} updated, {inserted_count} inserted)")
                log.info(f"[Overlap Data] Applied {total} overlaps ({updated_count} updated, {inserted_count} inserted)")
                
        except Exception as e:
            # Don't fail startup if CSV processing fails
            print(f"[OVERLAP DATA] Warning: Could not apply overlap data: {e}")
            log.warning(f"[Overlap Data] Could not apply overlap data: {e}")
    
    def _apply_res_data_from_csv(self) -> None:
        """Apply RES (Resource Extraction Site) data from CSV file to hotspot entries
        
        Reads res_sites.csv from app/data folder and:
        1. Updates existing entries with res_tag (preserves user-set values)
        2. Inserts new entries for systems not in database
        
        CSV format: System,Body,Material,RES
        RES values: Hazardous, High, Low
        """
        import csv
        from datetime import datetime
        
        try:
            # Find the res_sites.csv file
            csv_paths = [
                os.path.join(os.path.dirname(__file__), 'data', 'res_sites.csv'),
                os.path.join(get_app_data_dir(), 'data', 'res_sites.csv'),  # For installed version
                os.path.join(os.path.dirname(os.path.dirname(__file__)), 'app', 'data', 'res_sites.csv'),
            ]
            
            # Log all paths being checked
            log.info(f"[RES CSV] Searching for res_sites.csv...")
            for path in csv_paths:
                exists = os.path.exists(path)
                log.info(f"[RES CSV] Checking: {path} - {'EXISTS' if exists else 'NOT FOUND'}")
            
            csv_path = None
            for path in csv_paths:
                if os.path.exists(path):
                    csv_path = path
                    break
            
            if not csv_path:
                # No CSV file found - this is normal for fresh installs
                log.warning("[RES CSV] No res_sites.csv found in any location")
                print("[MIGRATION] Warning: res_sites.csv not found")
                return
            
            log.info(f"[RES CSV] Using: {csv_path}")
            print(f"[MIGRATION] Found res_sites.csv at: {csv_path}")
            
            updated_count = 0
            inserted_count = 0
            skipped_count = 0
            scan_date = datetime.now().strftime('%Y-%m-%d')
            
            with open(csv_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                
                with sqlite3.connect(self.db_path) as conn:
                    cursor = conn.cursor()
                    
                    for row in reader:
                        system_name = row.get('System', '').strip()
                        body_name = row.get('Body', '').strip()
                        material = row.get('Material', '').strip()
                        res_type = row.get('RES', '').strip()
                        
                        if not all([system_name, body_name, material, res_type]):
                            continue
                        
                        # Normalize body name
                        body_name = self._normalize_body_name(body_name, system_name)
                        
                        # Check if entry exists
                        cursor.execute('''
                            SELECT res_tag FROM hotspot_data 
                            WHERE system_name = ? AND body_name = ? AND material_name = ?
                        ''', (system_name, body_name, material))
                        
                        result = cursor.fetchone()
                        
                        if result is None:
                            # Entry doesn't exist - INSERT new entry with RES data
                            cursor.execute('''
                                INSERT INTO hotspot_data 
                                (system_name, body_name, material_name, hotspot_count, scan_date, 
                                 res_tag, coord_source, data_source)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            ''', (system_name, body_name, material, 0, scan_date, 
                                  res_type, 'res_csv', 'RES CSV Import'))
                            inserted_count += 1
                            continue
                        
                        current_tag = result[0]
                        if current_tag is not None:
                            # User already has a tag set - don't overwrite
                            skipped_count += 1
                            continue
                        
                        # Apply the RES tag to existing entry
                        cursor.execute('''
                            UPDATE hotspot_data 
                            SET res_tag = ?
                            WHERE system_name = ? AND body_name = ? AND material_name = ?
                        ''', (res_type, system_name, body_name, material))
                        
                        if cursor.rowcount > 0:
                            updated_count += 1
                    
                    conn.commit()
            
            total = updated_count + inserted_count
            if total > 0:
                print(f"[RES DATA] Applied {total} RES sites ({updated_count} updated, {inserted_count} inserted)")
                log.info(f"[RES Data] Applied {total} RES sites ({updated_count} updated, {inserted_count} inserted)")
                
        except Exception as e:
            # Don't fail startup if CSV processing fails
            print(f"[RES DATA] Warning: Could not apply RES data: {e}")
            log.warning(f"[RES Data] Could not apply RES data: {e}")
    
    def _merge_hotspots_from_bundled_db(self) -> None:
        """Merge hotspot data from bundled install database (reused across releases)

        This migration:
        1. Reads hotspots from the bundled 'UserDb for install/user_data.db'
        2. Adds ONLY hotspots that don't exist in user's database
        3. Does NOT overwrite any existing user data
        4. Does NOT touch visited_systems table

        Backs up the user's database before merging and records the result in
        self.last_hotspot_merge_notice so the UI can inform the user once, after startup.
        """
        from datetime import datetime

        try:
            # Find the bundled database
            bundled_db_paths = [
                os.path.join(os.path.dirname(__file__), 'data', 'UserDb for install', 'user_data.db'),
                os.path.join(get_app_data_dir(), 'data', 'UserDb for install', 'user_data.db'),
                os.path.join(os.path.dirname(os.path.dirname(__file__)), 'app', 'data', 'UserDb for install', 'user_data.db'),
            ]

            log.info("[Migration] Searching for bundled hotspot database...")
            bundled_db_path = None
            for path in bundled_db_paths:
                exists = os.path.exists(path)
                log.info(f"[Migration] Checking: {path} - {'EXISTS' if exists else 'NOT FOUND'}")
                if exists:
                    bundled_db_path = path
                    break

            if not bundled_db_path:
                log.warning("[Migration] Bundled database not found - skipping hotspot merge")
                print("[MIGRATION] Bundled hotspot database not found - skipping")
                return

            # Don't try to merge with ourselves
            if os.path.normpath(bundled_db_path) == os.path.normpath(self.db_path):
                log.info("[Migration] Bundled DB is same as user DB - skipping hotspot merge")
                return

            print(f"[MIGRATION] Merging hotspots from: {bundled_db_path}")
            log.info(f"[Migration] Source database: {bundled_db_path}")

            backup_path = None
            try:
                backup_name = f"user_data_backup_before_hotspot_merge_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
                backup_path = os.path.join(os.path.dirname(self.db_path), backup_name)
                shutil.copy2(self.db_path, backup_path)
                log.info(f"[Migration] Backed up user database to {backup_path} before hotspot merge")
            except Exception as backup_error:
                log.warning(f"[Migration] Could not back up user database before hotspot merge: {backup_error}")
                backup_path = None

            # Open bundled database (read-only)
            bundled_conn = sqlite3.connect(f"file:{bundled_db_path}?mode=ro", uri=True)
            bundled_cursor = bundled_conn.cursor()

            # Get all hotspots from bundled database
            bundled_cursor.execute('''
                SELECT system_name, body_name, material_name, hotspot_count, scan_date,
                       system_address, body_id, x_coord, y_coord, z_coord, coord_source,
                       ring_type, ls_distance, reserve_level, data_source,
                       inner_radius, outer_radius, ring_mass, overlap_tag, res_tag
                FROM hotspot_data
            ''')

            bundled_hotspots = bundled_cursor.fetchall()
            bundled_conn.close()

            log.info(f"[Migration] Found {len(bundled_hotspots)} hotspots in bundled database")
            print(f"[MIGRATION] Processing {len(bundled_hotspots)} hotspots...")

            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                cursor.execute("SELECT COUNT(*) FROM hotspot_data")
                total_before = cursor.fetchone()[0]

                # INSERT OR IGNORE relies on the UNIQUE(system_name, body_name, material_name)
                # constraint to silently skip hotspots the user already has - same
                # "never overwrite, only add missing" behavior as a per-row check, in one bulk pass
                cursor.executemany('''
                    INSERT OR IGNORE INTO hotspot_data
                    (system_name, body_name, material_name, hotspot_count, scan_date,
                     system_address, body_id, x_coord, y_coord, z_coord, coord_source,
                     ring_type, ls_distance, reserve_level, data_source,
                     inner_radius, outer_radius, ring_mass, overlap_tag, res_tag)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', bundled_hotspots)

                conn.commit()

                cursor.execute("SELECT COUNT(*) FROM hotspot_data")
                total_in_user_db = cursor.fetchone()[0]

            inserted_count = total_in_user_db - total_before
            skipped_count = len(bundled_hotspots) - inserted_count

            print(f"[MIGRATION] Added {inserted_count} new hotspots, skipped {skipped_count} existing")
            print(f"[MIGRATION] User database now has {total_in_user_db} total hotspots")
            log.info(f"[Migration] Added {inserted_count} new hotspots, skipped {skipped_count} existing")
            log.info(f"[Migration] User database now has {total_in_user_db} total hotspots")

            if inserted_count > 0:
                self.last_hotspot_merge_notice = {
                    'inserted': inserted_count,
                    'skipped': skipped_count,
                    'backup_path': backup_path,
                }

        except Exception as e:
            # Don't fail startup if migration fails
            print(f"[MIGRATION] Warning: Could not merge hotspots: {e}")
            log.warning(f"[Migration] Could not merge hotspots: {e}")
            import traceback
            log.error(traceback.format_exc())

    def _cleanup_bundled_reference_db(self) -> None:
        """Remove the bundled 'UserDb for install' reference copy if present (installed builds only)

        Runs every launch, independent of the hotspot-merge migration gate, because the
        installer unconditionally re-places this file on every install/upgrade (Flags:
        ignoreversion) even for users whose db has already applied the merge - so cleanup
        can't be tied to that one-time migration or it would never run again for them.
        """
        if not getattr(sys, 'frozen', False):
            return

        bundled_db_paths = [
            os.path.join(os.path.dirname(__file__), 'data', 'UserDb for install', 'user_data.db'),
            os.path.join(get_app_data_dir(), 'data', 'UserDb for install', 'user_data.db'),
            os.path.join(os.path.dirname(os.path.dirname(__file__)), 'app', 'data', 'UserDb for install', 'user_data.db'),
        ]

        for bundled_db_path in bundled_db_paths:
            if not os.path.exists(bundled_db_path):
                continue
            try:
                os.remove(bundled_db_path)
                log.info(f"[Migration] Removed bundled reference copy: {bundled_db_path}")
                bundled_db_dir = os.path.dirname(bundled_db_path)
                if not os.listdir(bundled_db_dir):
                    os.rmdir(bundled_db_dir)
                    log.info(f"[Migration] Removed now-empty folder: {bundled_db_dir}")
            except Exception as cleanup_error:
                log.warning(f"[Migration] Could not remove bundled reference copy at {bundled_db_path}: {cleanup_error}")

    def _fix_body_name_prefix_corruption(self) -> None:
        """Fix corrupted body_name entries where body_name has wrong system prefix (v4.7.6)
        
        This fixes entries like:
        - system_name="Palliyan", body_name="HIP 54072 A 1 A Ring" 
        Should become:
        - system_name="HIP 54072", body_name="A 1 A Ring"
        
        The bug occurred when scanning rings in multi-star systems where the ring
        body name had a different system prefix than the current system.
        """
        import re
        
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Find entries where body_name contains a system-like prefix that doesn't match system_name
                # Pattern: body_name starts with letters/numbers but NOT with the system_name
                # and contains " Ring" indicating it's a full ring name with wrong prefix
                cursor.execute('''
                    SELECT id, system_name, body_name, material_name, hotspot_count, scan_date,
                           system_address, body_id, x_coord, y_coord, z_coord, coord_source,
                           ring_type, ls_distance, reserve_level, data_source,
                           inner_radius, outer_radius, ring_mass, overlap_tag, res_tag
                    FROM hotspot_data
                    WHERE body_name LIKE '% Ring'
                    AND body_name NOT LIKE system_name || ' %'
                    AND body_name GLOB '[A-Za-z]*'
                    AND LENGTH(body_name) > 15
                ''')
                
                corrupted_entries = cursor.fetchall()
                
                if not corrupted_entries:
                    print("[MIGRATION v4.7.6] No corrupted body_name prefixes found - database is clean")
                    log.info("[Migration v4.7.6] No corrupted body_name prefixes found - database is clean")
                    return
                
                print(f"[MIGRATION v4.7.6] Found {len(corrupted_entries)} entries with potentially corrupted body_name prefixes")
                log.info(f"[Migration v4.7.6] Found {len(corrupted_entries)} entries to check")
                
                fixed_count = 0
                deleted_duplicates = 0
                
                for row in corrupted_entries:
                    entry_id = row[0]
                    old_system = row[1]
                    old_body = row[2]
                    material_name = row[3]
                    
                    # Extract the real system name from the body_name
                    # Pattern: "HIP 54072 A 1 A Ring" -> system="HIP 54072", body="A 1 A Ring"
                    ring_match = re.search(r'\s+([A-Z]?\s*\d*\s*[A-Z]\s+Ring)$', old_body, re.IGNORECASE)
                    if not ring_match:
                        continue
                    
                    ring_part = ring_match.group(1).strip()
                    extracted_system = old_body[:ring_match.start()].strip()
                    
                    # Validate: extracted system should be different from stored system
                    if extracted_system.lower() == old_system.lower():
                        continue
                    
                    # Normalize the ring designation
                    normalized_body = ' '.join(ring_part.split())
                    
                    # Check if a correct entry already exists
                    cursor.execute('''
                        SELECT id FROM hotspot_data 
                        WHERE system_name = ? AND body_name = ? AND material_name = ?
                    ''', (extracted_system, normalized_body, material_name))
                    
                    existing = cursor.fetchone()
                    
                    if existing:
                        # Correct entry already exists - delete the corrupted duplicate
                        cursor.execute('DELETE FROM hotspot_data WHERE id = ?', (entry_id,))
                        deleted_duplicates += 1
                        log.debug(f"[Migration v4.7.6] Deleted duplicate: {old_system}/{old_body} (correct entry exists for {extracted_system}/{normalized_body})")
                    else:
                        # Update the entry with correct system and body names
                        cursor.execute('''
                            UPDATE hotspot_data 
                            SET system_name = ?, body_name = ?
                            WHERE id = ?
                        ''', (extracted_system, normalized_body, entry_id))
                        fixed_count += 1
                        log.debug(f"[Migration v4.7.6] Fixed: {old_system}/{old_body} -> {extracted_system}/{normalized_body}")
                
                conn.commit()
                
                total_processed = fixed_count + deleted_duplicates
                if total_processed > 0:
                    print(f"[MIGRATION v4.7.6] ✅ Fixed {fixed_count} entries, removed {deleted_duplicates} duplicates")
                    log.info(f"[Migration v4.7.6] Fixed {fixed_count} entries, removed {deleted_duplicates} duplicates")
                else:
                    print("[MIGRATION v4.7.6] ✅ All entries verified - no fixes needed")
                    log.info("[Migration v4.7.6] All entries verified - no fixes needed")
                    
        except Exception as e:
            # Don't fail startup if migration fails
            print(f"[MIGRATION v4.7.6] Warning: Could not fix body_name prefixes: {e}")
            log.warning(f"[Migration v4.7.6] Could not fix body_name prefixes: {e}")
            import traceback
            log.error(traceback.format_exc())
    
    def _normalize_multistar_system_names(self) -> None:
        """Normalize multi-star system names for consistent database storage (v4.7.7)
        
        Multi-star systems like "HIP 39383 BC" should be stored as:
        - system_name: "HIP 39383" (base system, matches visited_systems for coordinates)
        - body_name: "BC 3 A Ring" (star designation moved to body name)
        
        This ensures coordinates can be found from visited_systems table and 
        hotspots appear immediately in searches.
        """
        import re
        
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Find entries where system_name ends with a star designation (A, B, AB, BC, etc.)
                # Pattern: ends with " A", " B", " AB", " BC", " ABC", etc.
                cursor.execute('''
                    SELECT id, system_name, body_name, material_name, hotspot_count, scan_date,
                           system_address, body_id, x_coord, y_coord, z_coord, coord_source,
                           ring_type, ls_distance, reserve_level, inner_radius, outer_radius, ring_mass
                    FROM hotspot_data
                    WHERE body_name LIKE '% Ring'
                ''')
                
                all_entries = cursor.fetchall()
                
                if not all_entries:
                    print("[MIGRATION v4.7.7] No ring entries to process")
                    log.info("[Migration v4.7.7] No ring entries to process")
                    return
                
                # Pattern to detect star designation at end of system name
                star_designation_pattern = re.compile(r'^(.+?)\s+([A-Z]{1,3})$')
                
                # Load visited_systems for coordinate lookup
                cursor.execute('SELECT system_name, x_coord, y_coord, z_coord FROM visited_systems WHERE x_coord IS NOT NULL')
                visited_systems = {row[0]: (row[1], row[2], row[3]) for row in cursor.fetchall()}
                
                # Also load galaxy database systems
                galaxy_systems = set()
                try:
                    from pathlib import Path
                    from app_utils import get_app_data_dir
                    galaxy_db_path = Path(get_app_data_dir()) / "data" / "galaxy_systems.db"
                    if galaxy_db_path.exists():
                        with sqlite3.connect(str(galaxy_db_path)) as galaxy_conn:
                            galaxy_cursor = galaxy_conn.cursor()
                            galaxy_cursor.execute('SELECT name FROM systems')
                            galaxy_systems = {row[0] for row in galaxy_cursor.fetchall()}
                except Exception as e:
                    log.debug(f"[Migration v4.7.7] Could not load galaxy systems: {e}")
                
                fixed_count = 0
                coords_backfilled = 0
                deleted_duplicates = 0
                
                for row in all_entries:
                    entry_id = row[0]
                    old_system = row[1]
                    old_body = row[2]
                    material_name = row[3]
                    x_coord = row[8]
                    
                    # Skip if already has coordinates (likely already correct)
                    # But still check for system name normalization
                    
                    # Check if system name ends with star designation
                    match = star_designation_pattern.match(old_system)
                    if not match:
                        # No star designation - just try to backfill coordinates if missing
                        if x_coord is None and old_system in visited_systems:
                            coords = visited_systems[old_system]
                            cursor.execute('''
                                UPDATE hotspot_data 
                                SET x_coord = ?, y_coord = ?, z_coord = ?, coord_source = 'visited_systems'
                                WHERE id = ?
                            ''', (coords[0], coords[1], coords[2], entry_id))
                            coords_backfilled += 1
                        continue
                    
                    base_system = match.group(1)
                    star_designation = match.group(2)
                    
                    # Check if base system exists in visited_systems or galaxy database
                    base_exists = base_system in visited_systems or base_system in galaxy_systems
                    full_exists = old_system in visited_systems or old_system in galaxy_systems
                    
                    # Only normalize if base system exists but full name doesn't
                    if not base_exists:
                        # Base system not found - can't normalize, just try coordinate backfill
                        if x_coord is None and old_system in visited_systems:
                            coords = visited_systems[old_system]
                            cursor.execute('''
                                UPDATE hotspot_data 
                                SET x_coord = ?, y_coord = ?, z_coord = ?, coord_source = 'visited_systems'
                                WHERE id = ?
                            ''', (coords[0], coords[1], coords[2], entry_id))
                            coords_backfilled += 1
                        continue
                    
                    if full_exists:
                        # Full system name exists (e.g., "HIP 39383 BC" is a real system in galaxy)
                        # Don't normalize, just backfill coordinates if needed
                        if x_coord is None and old_system in visited_systems:
                            coords = visited_systems[old_system]
                            cursor.execute('''
                                UPDATE hotspot_data 
                                SET x_coord = ?, y_coord = ?, z_coord = ?, coord_source = 'visited_systems'
                                WHERE id = ?
                            ''', (coords[0], coords[1], coords[2], entry_id))
                            coords_backfilled += 1
                        continue
                    
                    # Base system exists but full name doesn't - normalize!
                    # Move star designation to body name
                    new_system = base_system
                    new_body = f"{star_designation} {old_body}" if not old_body.startswith(star_designation) else old_body
                    new_body = ' '.join(new_body.split())  # Clean up spacing
                    
                    # Check if normalized entry already exists
                    cursor.execute('''
                        SELECT id, x_coord FROM hotspot_data 
                        WHERE system_name = ? AND body_name = ? AND material_name = ?
                    ''', (new_system, new_body, material_name))
                    
                    existing = cursor.fetchone()
                    
                    if existing:
                        # Correct entry already exists - delete this one
                        cursor.execute('DELETE FROM hotspot_data WHERE id = ?', (entry_id,))
                        deleted_duplicates += 1
                        log.debug(f"[Migration v4.7.7] Deleted duplicate: {old_system}/{old_body} (correct entry exists)")
                    else:
                        # Update to normalized format
                        new_coords = visited_systems.get(new_system)
                        if new_coords:
                            cursor.execute('''
                                UPDATE hotspot_data 
                                SET system_name = ?, body_name = ?, 
                                    x_coord = ?, y_coord = ?, z_coord = ?, coord_source = 'visited_systems'
                                WHERE id = ?
                            ''', (new_system, new_body, new_coords[0], new_coords[1], new_coords[2], entry_id))
                            coords_backfilled += 1
                        else:
                            cursor.execute('''
                                UPDATE hotspot_data 
                                SET system_name = ?, body_name = ?
                                WHERE id = ?
                            ''', (new_system, new_body, entry_id))
                        fixed_count += 1
                        log.debug(f"[Migration v4.7.7] Normalized: {old_system}/{old_body} -> {new_system}/{new_body}")
                
                conn.commit()
                
                total_processed = fixed_count + deleted_duplicates + coords_backfilled
                if total_processed > 0:
                    print(f"[MIGRATION v4.7.7] ✅ Normalized {fixed_count} entries, backfilled {coords_backfilled} coordinates, removed {deleted_duplicates} duplicates")
                    log.info(f"[Migration v4.7.7] Normalized {fixed_count} entries, backfilled {coords_backfilled} coordinates, removed {deleted_duplicates} duplicates")
                else:
                    print("[MIGRATION v4.7.7] ✅ All entries verified - no fixes needed")
                    log.info("[Migration v4.7.7] All entries verified - no fixes needed")
                    
        except Exception as e:
            # Don't fail startup if migration fails
            print(f"[MIGRATION v4.7.7] Warning: Could not normalize multi-star systems: {e}")
            log.warning(f"[Migration v4.7.7] Could not normalize multi-star systems: {e}")
            import traceback
            log.error(traceback.format_exc())
    
    def _add_reserve_level_column(self) -> None:
        """Migration v4.8.8: Rename density column to reserve_level
        
        The density column was being used to store reserve level text
        (Pristine, Major, Common, Low, Depleted). This migration renames
        the column to better reflect its purpose. All existing data is preserved.
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Check if reserve_level column already exists
                cursor.execute('PRAGMA table_info(hotspot_data)')
                columns = [col[1] for col in cursor.fetchall()]
                
                if 'reserve_level' in columns:
                    # Already migrated
                    print("[MIGRATION v4.8.8] reserve_level column already exists")
                    log.info("[Migration v4.8.8] reserve_level column already exists")
                    return
                
                if 'density' not in columns:
                    # No density column to rename - add reserve_level directly
                    cursor.execute('ALTER TABLE hotspot_data ADD COLUMN reserve_level TEXT')
                    print("[MIGRATION v4.8.8] Added reserve_level column (no density to migrate)")
                    log.info("[Migration v4.8.8] Added reserve_level column (no density to migrate)")
                    conn.commit()
                    return
                
                # Rename density to reserve_level (SQLite 3.25+)
                cursor.execute('ALTER TABLE hotspot_data RENAME COLUMN density TO reserve_level')
                conn.commit()
                
                print("[MIGRATION v4.8.8] ✅ Renamed density column to reserve_level")
                log.info("[Migration v4.8.8] Renamed density column to reserve_level")
                    
        except Exception as e:
            print(f"[MIGRATION v4.8.8] Warning: Could not rename density column: {e}")
            log.warning(f"[Migration v4.8.8] Could not rename density column: {e}")
            import traceback
            log.error(traceback.format_exc())
    
    def _clear_numeric_reserve_levels(self) -> None:
        """Set reserve_level to NULL where it still holds an old numeric density value."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute("UPDATE hotspot_data SET reserve_level = NULL WHERE reserve_level GLOB '[0-9]*'")
                log.info(f"[Migration] Cleared {cursor.rowcount} numeric reserve_level values")
        except Exception as e:
            log.warning(f"[Migration] Could not clear numeric reserve_level values: {e}")

    def _fix_zero_hotspot_count_entries(self) -> None:
        """Migration v4.8.10: Fix hotspot_count=0 entries
        
        These entries were created by bugs in earlier versions:
        - set_reserve_level() created placeholder entries with count=0
        - Spansh signals with missing count defaulted to 0
        
        Fix strategy:
        1. Delete placeholder "Unknown" material entries with count=0
        2. Update remaining count=0 entries to count=1 (a hotspot exists, so count >= 1)
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Count entries before migration
                cursor.execute('SELECT COUNT(*) FROM hotspot_data WHERE hotspot_count = 0')
                zero_count = cursor.fetchone()[0]
                
                if zero_count == 0:
                    print("[MIGRATION v4.8.10] No hotspot_count=0 entries found - database is clean")
                    log.info("[Migration v4.8.10] No hotspot_count=0 entries found")
                    return
                
                print(f"[MIGRATION v4.8.10] Found {zero_count} entries with hotspot_count=0")
                log.info(f"[Migration v4.8.10] Found {zero_count} entries with hotspot_count=0")
                
                # Step 1: Delete placeholder "Unknown" material entries with count=0
                cursor.execute('''
                    DELETE FROM hotspot_data 
                    WHERE material_name = 'Unknown' AND hotspot_count = 0
                ''')
                deleted_unknown = cursor.rowcount
                if deleted_unknown > 0:
                    print(f"[MIGRATION v4.8.10] Deleted {deleted_unknown} placeholder 'Unknown' entries")
                    log.info(f"[Migration v4.8.10] Deleted {deleted_unknown} placeholder 'Unknown' entries")
                
                # Step 2: Update remaining count=0 entries to count=1
                cursor.execute('''
                    UPDATE hotspot_data 
                    SET hotspot_count = 1 
                    WHERE hotspot_count = 0
                ''')
                updated_count = cursor.rowcount
                if updated_count > 0:
                    print(f"[MIGRATION v4.8.10] Updated {updated_count} entries from count=0 to count=1")
                    log.info(f"[Migration v4.8.10] Updated {updated_count} entries from count=0 to count=1")
                
                conn.commit()
                print(f"[MIGRATION v4.8.10] ✅ Fixed {deleted_unknown + updated_count} hotspot_count=0 entries")
                log.info(f"[Migration v4.8.10] Fixed {deleted_unknown + updated_count} entries total")
                
        except Exception as e:
            print(f"[MIGRATION v4.8.10] Warning: Could not fix zero hotspot count entries: {e}")
            log.warning(f"[Migration v4.8.10] Could not fix zero hotspot count entries: {e}")
            import traceback
            log.error(traceback.format_exc())
        
    def _create_tables(self) -> None:
        """Create database tables if they don't exist"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute('''
                    CREATE TABLE IF NOT EXISTS hotspot_data (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        system_name TEXT NOT NULL,
                        body_name TEXT NOT NULL,
                        material_name TEXT NOT NULL,
                        hotspot_count INTEGER NOT NULL,
                        scan_date TEXT NOT NULL,
                        system_address INTEGER,
                        body_id INTEGER,
                        x_coord REAL,
                        y_coord REAL,
                        z_coord REAL,
                        coord_source TEXT,
                        UNIQUE(system_name, body_name, material_name)
                    )
                ''')
                
                # Add coordinate columns to existing hotspot_data table if they don't exist
                try:
                    conn.execute('ALTER TABLE hotspot_data ADD COLUMN x_coord REAL')
                    print("Added x_coord column to hotspot_data")
                except sqlite3.OperationalError:
                    pass  # Column already exists
                
                try:
                    conn.execute('ALTER TABLE hotspot_data ADD COLUMN y_coord REAL')
                    print("Added y_coord column to hotspot_data")
                except sqlite3.OperationalError:
                    pass  # Column already exists
                
                try:
                    conn.execute('ALTER TABLE hotspot_data ADD COLUMN z_coord REAL')
                    print("Added z_coord column to hotspot_data")
                except sqlite3.OperationalError:
                    pass  # Column already exists
                
                try:
                    conn.execute('ALTER TABLE hotspot_data ADD COLUMN coord_source TEXT')
                    print("Added coord_source column to hotspot_data")
                except sqlite3.OperationalError:
                    pass  # Column already exists
                
                try:
                    conn.execute('ALTER TABLE hotspot_data ADD COLUMN ring_type TEXT')
                    print("Added ring_type column to hotspot_data")
                except sqlite3.OperationalError:
                    pass  # Column already exists
                
                try:
                    conn.execute('ALTER TABLE hotspot_data ADD COLUMN ls_distance REAL')
                    print("Added ls_distance column to hotspot_data")
                except sqlite3.OperationalError:
                    pass  # Column already exists
                
                try:
                    conn.execute('ALTER TABLE hotspot_data ADD COLUMN inner_radius REAL')
                    print("Added inner_radius column to hotspot_data")
                except sqlite3.OperationalError:
                    pass  # Column already exists
                
                try:
                    conn.execute('ALTER TABLE hotspot_data ADD COLUMN outer_radius REAL')
                    print("Added outer_radius column to hotspot_data")
                except sqlite3.OperationalError:
                    pass  # Column already exists
                
                try:
                    conn.execute('ALTER TABLE hotspot_data ADD COLUMN ring_mass REAL')
                    print("Added ring_mass column to hotspot_data")
                except sqlite3.OperationalError:
                    pass  # Column already exists
                
                # Note: reserve_level column is handled by migration v4.8.8
                # which renames density -> reserve_level for existing users
                
                try:
                    conn.execute('ALTER TABLE hotspot_data ADD COLUMN overlap_tag TEXT')
                    print("Added overlap_tag column to hotspot_data")
                except sqlite3.OperationalError:
                    pass  # Column already exists
                
                try:
                    conn.execute('ALTER TABLE hotspot_data ADD COLUMN res_tag TEXT')
                    print("Added res_tag column to hotspot_data")
                except sqlite3.OperationalError:
                    pass  # Column already exists

                try:
                    conn.execute('ALTER TABLE hotspot_data ADD COLUMN favourite INTEGER DEFAULT 0')
                    print("Added favourite column to hotspot_data")
                except sqlite3.OperationalError:
                    pass  # Column already exists

                conn.execute('''
                    CREATE TABLE IF NOT EXISTS ring_comments (
                        system_name TEXT NOT NULL,
                        body_name TEXT NOT NULL,
                        comment TEXT NOT NULL,
                        updated_at TEXT,
                        UNIQUE(system_name, body_name)
                    )
                ''')

                conn.execute('''
                    CREATE TABLE IF NOT EXISTS ring_density (
                        system_name TEXT NOT NULL,
                        body_name TEXT NOT NULL,
                        density TEXT NOT NULL,
                        updated_at TEXT,
                        UNIQUE(system_name, body_name)
                    )
                ''')

                conn.execute('''
                    CREATE TABLE IF NOT EXISTS ring_last_mined (
                        system_name TEXT NOT NULL,
                        body_name TEXT NOT NULL,
                        last_mined TEXT NOT NULL,
                        UNIQUE(system_name, body_name)
                    )
                ''')

                conn.execute('''
                    CREATE TABLE IF NOT EXISTS visited_systems (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        system_name TEXT NOT NULL UNIQUE,
                        system_address INTEGER,
                        x_coord REAL,
                        y_coord REAL, 
                        z_coord REAL,
                        first_visit_date TEXT NOT NULL,
                        last_visit_date TEXT NOT NULL,
                        visit_count INTEGER DEFAULT 1
                    )
                ''')
                
                # Rhino surface mining bodies: Planetary Mining Location counts from Spansh
                # and the player's own scans, plus the player's favourite and comment
                conn.execute('''
                    CREATE TABLE IF NOT EXISTS surface_bodies (
                        system_name TEXT NOT NULL,
                        body_name TEXT NOT NULL,
                        system_address INTEGER,
                        body_id INTEGER,
                        body_type TEXT,
                        volcanism TEXT,
                        mining_locations INTEGER,
                        distance_ls REAL,
                        x_coord REAL,
                        y_coord REAL,
                        z_coord REAL,
                        source TEXT,
                        updated_at TEXT,
                        favourite INTEGER DEFAULT 0,
                        comment TEXT,
                        UNIQUE(system_name, body_name)
                    )
                ''')
                conn.execute('CREATE INDEX IF NOT EXISTS idx_surface_x ON surface_bodies(x_coord)')
                conn.execute('CREATE INDEX IF NOT EXISTS idx_surface_address ON surface_bodies(system_address, body_id)')

                # Create indexes for better query performance
                conn.execute('''
                    CREATE INDEX IF NOT EXISTS idx_hotspot_system
                    ON hotspot_data(system_name)
                ''')
                
                conn.execute('''
                    CREATE INDEX IF NOT EXISTS idx_hotspot_body 
                    ON hotspot_data(body_name)
                ''')
                
                conn.execute('''
                    CREATE INDEX IF NOT EXISTS idx_visited_system 
                    ON visited_systems(system_name)
                ''')
                
                conn.commit()
                # Only log init message once per session to reduce log spam
                if not getattr(self.__class__, '_init_logged', False):
                    log.info(f"User database initialized: {self.db_path}")
                    self.__class__._init_logged = True
                
        except Exception as e:
            log.error(f"Error creating user database tables: {e}")
            raise
    
    @staticmethod
    def _normalize_body_name(body_name: str, system_name: str) -> str:
        """Normalize body name by removing system name prefix and fixing case issues
        
        This ensures consistency between EDTools data (e.g., "2 A Ring") and 
        journal data (e.g., "Paesia 2 A Ring"), and fixes malformed names like
        "2 a A Ring" → "2 A Ring".
        
        Args:
            body_name: Original body name
            system_name: System name to potentially remove from body name
            
        Returns:
            Normalized body name without system prefix and with proper casing
        """
        import re
        
        if not body_name:
            return body_name
            
        # First, remove system name prefix if present
        if system_name and body_name.lower().startswith(system_name.lower()):
            body_name = body_name[len(system_name):].strip()
            if not body_name:
                return body_name
        
        # IMPORTANT: Do NOT normalize lowercase letters in ring names!
        # Names like "2 a A Ring" and "2 A Ring" are DIFFERENT physical rings.
        # The lowercase letter (e.g., 'a', 'b', 'c') indicates the parent body designation.
        # Example: "Paesia 2 a A Ring" is a ring around planet "2 a", NOT planet "2".
        # These must remain distinct to prevent data corruption.
        
        # Ensure proper spacing
        body_name = ' '.join(body_name.split())
        
        return body_name
    
    def bulk_update_reserve_levels(self, system_name: str, reserve_levels: Dict[str, str]) -> int:
        """Bulk update reserve levels for all rings in a system
        
        Updates database entries with reserve levels from Spansh, but only if:
        - Existing value is NULL/missing
        - Existing value is numeric (old density data)
        - Existing value differs from new reserve level (mismatch)
        
        Args:
            system_name: Name of the star system
            reserve_levels: Dict mapping ring_name -> reserve_level (e.g., "1 B Ring" -> "Pristine")
            
        Returns:
            Number of entries updated
        """
        if not reserve_levels:
            return 0
        
        updated_count = 0
        
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Get all hotspots for this system
                cursor.execute('''
                    SELECT DISTINCT body_name, reserve_level FROM hotspot_data
                    WHERE system_name = ?
                ''', (system_name,))
                
                all_entries = cursor.fetchall()
                
                if not all_entries:
                    return 0
                
                log.info(f"[BULK RESERVE] Found {len(all_entries)} unique rings in {system_name}")
                
                for body_name, existing_reserve in all_entries:
                    # Try to match this body_name with a reserve level
                    # Body name in DB is "2 A Ring", reserve_levels keys are "Tiraon 2 A Ring"
                    # So check if body_name is IN ring_name (not the other way around)
                    matched_reserve = None
                    
                    for ring_name, reserve_level in reserve_levels.items():
                        # Check if body_name is in ring_name (e.g., "2 A Ring" in "Tiraon 2 A Ring")
                        if body_name.lower() in ring_name.lower():
                            matched_reserve = reserve_level
                            break
                    
                    if not matched_reserve:
                        continue
                    
                    should_update = False
                    
                    if not existing_reserve:
                        # No existing value - update
                        should_update = True
                        log.info(f"[BULK RESERVE] {system_name} - {body_name}: NULL -> {matched_reserve}")
                    elif existing_reserve != matched_reserve:
                        # Mismatch - update
                        should_update = True
                        log.info(f"[BULK RESERVE] {system_name} - {body_name}: {existing_reserve} -> {matched_reserve} (mismatch)")
                    
                    if should_update:
                        cursor.execute('''
                            UPDATE hotspot_data
                            SET reserve_level = ?
                            WHERE system_name = ? AND body_name = ?
                        ''', (matched_reserve, system_name, body_name))
                        updated_count += cursor.rowcount
                
                conn.commit()
                
                if updated_count > 0:
                    log.info(f"[BULK RESERVE] Updated {updated_count} entries in {system_name}")
                
        except Exception as e:
            log.error(f"[BULK RESERVE] Error updating reserve levels for {system_name}: {e}")
        
        return updated_count
    
    def check_ring_exists(self, system_name: str, body_name: str) -> bool:
        """Check if any hotspot entry exists for a ring in the database
        
        Args:
            system_name: Name of the star system
            body_name: Name of the celestial body (ring)
            
        Returns:
            bool: True if any entry exists for this ring, False otherwise
        """
        try:
            # Normalize body name to match stored format
            body_name = self._normalize_body_name(body_name, system_name)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT COUNT(*) FROM hotspot_data 
                    WHERE system_name = ? AND body_name = ?
                ''', (system_name, body_name))
                
                count = cursor.fetchone()[0]
                return count > 0
        except Exception as e:
            log.error(f"Error checking ring existence: {e}")
            return False

    def bulk_check_rings_exist(self, system_body_pairs: list) -> set:
        """Batch check which (system_name, body_name) pairs exist in hotspot_data.
        Returns a set of (system_name, body_name) tuples that exist."""
        if not system_body_pairs:
            return set()
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                found = set()
                # SQLite has a limit on parameters; process in chunks of 500 pairs
                chunk_size = 250
                for i in range(0, len(system_body_pairs), chunk_size):
                    chunk = system_body_pairs[i:i + chunk_size]
                    placeholders = ','.join('(?,?)' for _ in chunk)
                    params = [v for pair in chunk for v in (pair[0], self._normalize_body_name(pair[1], pair[0]))]
                    cursor.execute(
                        f"SELECT system_name, body_name FROM hotspot_data WHERE (system_name, body_name) IN ({placeholders})",
                        params
                    )
                    for row in cursor.fetchall():
                        found.add((row[0], row[1]))
                return found
        except Exception as e:
            log.error(f"Error bulk checking ring existence: {e}")
            return set()

    def bulk_get_last_visit_dates(self, system_names: list) -> dict:
        """Batch fetch last visit date (YYYY-MM-DD) per system. Unvisited systems are omitted."""
        if not system_names:
            return {}
        result = {}
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                chunk_size = 500
                for i in range(0, len(system_names), chunk_size):
                    chunk = system_names[i:i + chunk_size]
                    placeholders = ','.join('?' for _ in chunk)
                    cursor.execute(
                        f"SELECT system_name, last_visit_date FROM visited_systems WHERE system_name IN ({placeholders})",
                        chunk
                    )
                    for name, last_visit in cursor.fetchall():
                        if last_visit:
                            result[name] = _local_date(str(last_visit))
        except Exception as e:
            log.error(f"Error bulk fetching last visit dates: {e}")
        return result

    def bulk_get_ring_types(self, system_body_pairs: list) -> dict:
        """Batch fetch ring types. Returns {(system_name, body_name): ring_type} keyed by the
        pairs as passed in; rings with no stored ring type are omitted."""
        result = {}
        if not system_body_pairs:
            return result
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                chunk_size = 250
                for i in range(0, len(system_body_pairs), chunk_size):
                    chunk = system_body_pairs[i:i + chunk_size]
                    normalized = {(system, self._normalize_body_name(body, system)): (system, body) for system, body in chunk}
                    placeholders = ','.join('(?,?)' for _ in normalized)
                    cursor.execute(
                        f"SELECT system_name, body_name, ring_type FROM hotspot_data "
                        f"WHERE ring_type IS NOT NULL AND (system_name, body_name) IN ({placeholders})",
                        [v for pair in normalized for v in pair]
                    )
                    for system, body, ring_type in cursor.fetchall():
                        original = normalized.get((system, body))
                        if original:
                            result[original] = ring_type
        except Exception as e:
            log.error(f"Error bulk fetching ring types: {e}")
        return result

    def bulk_get_visit_counts(self, system_names: list) -> dict:
        """Batch fetch visit counts for a list of system names.
        Returns a dict mapping system_name -> visit_count (0 if not visited)."""
        if not system_names:
            return {}
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                result = {name: 0 for name in system_names}
                chunk_size = 500
                for i in range(0, len(system_names), chunk_size):
                    chunk = system_names[i:i + chunk_size]
                    placeholders = ','.join('?' for _ in chunk)
                    cursor.execute(
                        f"SELECT system_name, visit_count FROM visited_systems WHERE system_name IN ({placeholders})",
                        chunk
                    )
                    for row in cursor.fetchall():
                        result[row[0]] = row[1]
                return result
        except Exception as e:
            log.error(f"Error bulk fetching visit counts: {e}")
            return {name: 0 for name in system_names}
        """Check if a hotspot entry already exists in the database
        
        Args:
            system_name: Name of the star system
            body_name: Name of the celestial body (ring)
            material_name: Name of the material
            
        Returns:
            bool: True if entry exists, False otherwise
        """
        try:
            # Normalize body name to match stored format
            body_name = self._normalize_body_name(body_name, system_name)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT COUNT(*) FROM hotspot_data 
                    WHERE system_name = ? AND body_name = ? AND material_name = ?
                ''', (system_name, body_name, material_name))
                
                count = cursor.fetchone()[0]
                return count > 0
        except Exception as e:
            log.error(f"Error checking hotspot existence: {e}")
            return False
    
    def get_hotspot_data(self, system_name: str, body_name: str, material_name: str) -> Optional[dict]:
        """Get existing hotspot data for comparison
        
        Args:
            system_name: Name of the star system
            body_name: Name of the celestial body (ring)
            material_name: Name of the material
            
        Returns:
            dict with hotspot data or None if not found
        """
        try:
            # Normalize body name to match stored format
            body_name = self._normalize_body_name(body_name, system_name)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT hotspot_count, x_coord, y_coord, z_coord, ring_type, ls_distance
                    FROM hotspot_data 
                    WHERE system_name = ? AND body_name = ? AND material_name = ?
                ''', (system_name, body_name, material_name))
                
                row = cursor.fetchone()
                if row:
                    return {
                        'hotspot_count': row[0],
                        'x_coord': row[1],
                        'y_coord': row[2],
                        'z_coord': row[3],
                        'ring_type': row[4],
                        'ls_distance': row[5]
                    }
                return None
        except Exception as e:
            log.error(f"Error getting hotspot data: {e}")
            return None
    
    def bulk_get_reserve_levels_for_rings(self, system_names: list) -> dict:
        from contextlib import closing
        result = {}
        if not system_names:
            return result
        systems = list(set(system_names))
        try:
            with closing(sqlite3.connect(self.db_path)) as conn:
                for offset in range(0, len(systems), 500):
                    chunk = systems[offset:offset + 500]
                    placeholders = ','.join('?' for _ in chunk)
                    rows = conn.execute(
                        f'SELECT system_name, body_name, reserve_level FROM hotspot_data '
                        f'WHERE system_name IN ({placeholders}) AND reserve_level IS NOT NULL', chunk)
                    for system, body, reserve in rows:
                        if reserve:
                            result.setdefault((system, body), reserve)
        except Exception as e:
            log.error(f"Error bulk getting reserve levels: {e}")
        return result

    def bulk_get_hotspot_counts_for_systems(self, system_names: list) -> dict:
        from contextlib import closing
        result = {}
        if not system_names:
            return result
        systems = list(set(system_names))
        try:
            with closing(sqlite3.connect(self.db_path)) as conn:
                for offset in range(0, len(systems), 500):
                    chunk = systems[offset:offset + 500]
                    placeholders = ','.join('?' for _ in chunk)
                    rows = conn.execute(
                        f'SELECT system_name, material_name, hotspot_count, res_tag, overlap_tag FROM hotspot_data '
                        f'WHERE system_name IN ({placeholders})', chunk)
                    for system, material, count, res_tag, overlap_tag in rows:
                        if count == 0:
                            continue
                        if count is None or count < 0:
                            if not (res_tag or overlap_tag):
                                continue
                            count = 1
                        totals = result.setdefault(system, {})
                        totals[material] = totals.get(material, 0) + count
        except Exception as e:
            log.error(f"Error bulk getting hotspot counts: {e}")
        return result

    def get_reserve_level(self, system_name: str, body_name: str) -> Optional[str]:
        """Get reserve level for a ring
        
        Args:
            system_name: Name of the star system
            body_name: Name of the celestial body (ring)
            
        Returns:
            Reserve level string or None
        """
        try:
            # Normalize body name to match stored format
            body_name = self._normalize_body_name(body_name, system_name)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Query reserve_level column in hotspot_data
                cursor.execute('''
                    SELECT reserve_level FROM hotspot_data
                    WHERE system_name = ? AND body_name = ? AND reserve_level IS NOT NULL
                    LIMIT 1
                ''', (system_name, body_name))
                
                row = cursor.fetchone()
                
                if row and row[0]:
                    return row[0]  # Return reserve level string (Pristine, Major, etc.)
                
                return None
                
        except Exception as e:
            log.error(f"Error getting reserve level: {e}")
            return None
    
    def set_reserve_level(self, system_name: str, body_name: str, reserve_level: Optional[str]) -> bool:
        """Set reserve level for a ring
        
        Args:
            system_name: Name of the star system
            body_name: Name of the celestial body (ring)
            reserve_level: Reserve level ('Pristine', 'Major', 'Common', 'Low', 'Depleted') or None to clear
            
        Returns:
            True if successful, False otherwise
        """
        try:
            # Normalize body name to match stored format
            body_name = self._normalize_body_name(body_name, system_name)
            
            log.info(f"[SET RESERVE] Setting reserve for {system_name} - {body_name} to {reserve_level}")
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Check if entries exist for this ring
                cursor.execute('''
                    SELECT COUNT(*) FROM hotspot_data
                    WHERE system_name = ? AND body_name = ?
                ''', (system_name, body_name))
                
                count = cursor.fetchone()[0]
                log.info(f"[SET RESERVE] Found {count} entries for this ring")
                
                if count > 0:
                    # Update existing entries
                    cursor.execute('''
                        UPDATE hotspot_data
                        SET reserve_level = ?
                        WHERE system_name = ? AND body_name = ?
                    ''', (reserve_level, system_name, body_name))
                    log.info(f"[SET RESERVE] Updated {cursor.rowcount} rows")
                else:
                    # No entries exist - don't create placeholder entries with count=0
                    # This avoids polluting the database with fake hotspot data
                    log.warning(f"[SET RESERVE] No hotspot entries found for {system_name} - {body_name}, cannot set reserve level")
                    return False
                
                conn.commit()
                log.info(f"[SET RESERVE] Changes committed successfully")
                return True
                
        except Exception as e:
            log.error(f"Error setting reserve level: {e}")
            import traceback
            traceback.print_exc()
            return False

    def get_ring_type(self, system_name: str, body_name: str) -> Optional[str]:
        """Get ring type for a ring

        Args:
            system_name: Name of the star system
            body_name: Name of the celestial body (ring)

        Returns:
            Ring type string ('Rocky', 'Metallic', 'Icy', 'Metal Rich') or None
        """
        try:
            body_name = self._normalize_body_name(body_name, system_name)

            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT ring_type FROM hotspot_data
                    WHERE system_name = ? AND body_name = ? AND ring_type IS NOT NULL
                    LIMIT 1
                ''', (system_name, body_name))

                row = cursor.fetchone()

                if row and row[0]:
                    return row[0]

                return None

        except Exception as e:
            log.error(f"Error getting ring type: {e}")
            return None

    def set_ring_type(self, system_name: str, body_name: str, ring_type: Optional[str]) -> bool:
        """Set ring type for a ring

        Args:
            system_name: Name of the star system
            body_name: Name of the celestial body (ring)
            ring_type: Ring type ('Rocky', 'Metallic', 'Icy', 'Metal Rich') or None to clear

        Returns:
            True if successful, False otherwise
        """
        try:
            body_name = self._normalize_body_name(body_name, system_name)

            log.info(f"[SET RING TYPE] Setting ring type for {system_name} - {body_name} to {ring_type}")

            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                cursor.execute('''
                    SELECT COUNT(*) FROM hotspot_data
                    WHERE system_name = ? AND body_name = ?
                ''', (system_name, body_name))

                count = cursor.fetchone()[0]
                log.info(f"[SET RING TYPE] Found {count} entries for this ring")

                if count > 0:
                    cursor.execute('''
                        UPDATE hotspot_data
                        SET ring_type = ?
                        WHERE system_name = ? AND body_name = ?
                    ''', (ring_type, system_name, body_name))
                    log.info(f"[SET RING TYPE] Updated {cursor.rowcount} rows")
                else:
                    log.warning(f"[SET RING TYPE] No hotspot entries found for {system_name} - {body_name}, cannot set ring type")
                    return False

                conn.commit()
                log.info(f"[SET RING TYPE] Changes committed successfully")
                return True

        except Exception as e:
            log.error(f"Error setting ring type: {e}")
            import traceback
            traceback.print_exc()
            return False

    def add_hotspot_data(self, system_name: str, body_name: str, material_name: str,
                        hotspot_count: int, scan_date: str, system_address: Optional[int] = None,
                        body_id: Optional[int] = None, coordinates: Optional[Tuple[float, float, float]] = None,
                        coord_source: str = "journal", ring_type: Optional[str] = None,
                        ls_distance: Optional[float] = None, inner_radius: Optional[float] = None,
                        outer_radius: Optional[float] = None, ring_mass: Optional[float] = None) -> None:
        """Add or update hotspot data
        
        Args:
            system_name: Name of the star system
            body_name: Name of the celestial body (ring)
            material_name: Name of the material (e.g., "Platinum")
            hotspot_count: Number of hotspots for this material
            scan_date: ISO format date string when the scan occurred
            system_address: Elite Dangerous system address
            body_id: Elite Dangerous body ID
            coordinates: (x, y, z) coordinates if available
            coord_source: Source of coordinates ('journal', 'visited_systems', 'edsm', 'unknown')
            ring_type: Type of ring ('Rocky', 'Metallic', 'Metal Rich', 'Icy', etc.)
            ls_distance: Distance from arrival star in light-seconds
            inner_radius: Inner radius of ring in meters
            outer_radius: Outer radius of ring in meters
            ring_mass: Ring mass
        """
        try:
            # Normalize body name to prevent duplicates between EDTools and journal data
            body_name = self._normalize_body_name(body_name, system_name)
            
            # Get coordinates from visited_systems if not provided
            if coordinates is None:
                coordinates = self._get_coordinates_from_visited_systems(system_name)
                if coordinates:
                    coord_source = "visited_systems"
                else:
                    coord_source = "unknown"
            
            x_coord, y_coord, z_coord = coordinates or (None, None, None)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Check if this hotspot already exists
                cursor.execute('''
                    SELECT id, coord_source, ls_distance, ring_type, scan_date, hotspot_count
                    FROM hotspot_data 
                    WHERE system_name = ? AND body_name = ? AND material_name = ?
                ''', (system_name, body_name, material_name))
                
                existing = cursor.fetchone()
                
                if existing:
                    existing_id, existing_coord_source, existing_ls, existing_ring_type, existing_date, existing_count = existing
                    
                    # Log existing data for debugging
                    log.debug(f"Found existing hotspot: {system_name} - {body_name} - {material_name} | coord_source={existing_coord_source} | ls={existing_ls} | type={existing_ring_type}")
                    log.debug(f"New data: coord_source={coord_source} | ls={ls_distance} | type={ring_type}")
                    
                    # Determine if we should update
                    should_update = False
                    update_reason = None
                    
                    # Check if we have ring_mass to add
                    cursor.execute('SELECT ring_mass, inner_radius, outer_radius FROM hotspot_data WHERE id = ?', (existing_id,))
                    extra_data_check = cursor.fetchone()
                    existing_mass, existing_inner, existing_outer = extra_data_check if extra_data_check else (None, None, None)
                    
                    # Count completeness of new vs existing data
                    new_data_fields = [
                        ls_distance is not None,
                        ring_type is not None,
                        inner_radius is not None,
                        outer_radius is not None,
                        ring_mass is not None
                    ]
                    existing_data_fields = [
                        existing_ls is not None,
                        existing_ring_type is not None,
                        existing_inner is not None,
                        existing_outer is not None,
                        existing_mass is not None
                    ]
                    
                    new_data_count = sum(new_data_fields)
                    existing_data_count = sum(existing_data_fields)
                    
                    # Journal scans with actual hotspot counts always override database entries with count=0
                    # This handles cases where old imports have count=0 but journal has real scan data
                    if hotspot_count > 0 and existing_count == 0:
                        should_update = True
                        update_reason = "journal scan data overrides empty count"
                    # Always update if hotspot count is higher (regardless of coord_source)
                    elif hotspot_count > existing_count:
                        should_update = True
                        update_reason = "higher hotspot count"
                    # Always update if it's a newer scan with new data (regardless of coord_source)
                    elif scan_date > existing_date and new_data_count > 0:
                        should_update = True
                        update_reason = "newer scan with data"
                    # Update if journal has more complete information
                    elif coord_source == "visited_systems":
                        # Check for ring mass updates
                        if ring_mass and not existing_mass:
                            should_update = True
                            update_reason = "adding ring mass data"
                        # Update journal data with newer journal data
                        elif ls_distance and not existing_ls:
                            should_update = True
                            update_reason = "adding LS distance"
                        elif ring_type and not existing_ring_type:
                            should_update = True
                            update_reason = "adding ring type"
                        elif scan_date > existing_date and new_data_count >= existing_data_count:
                            # Only update if newer AND at least as complete
                            should_update = True
                            update_reason = f"newer scan date with equal/better data ({new_data_count}/{len(new_data_fields)} fields vs {existing_data_count}/{len(existing_data_fields)} fields)"
                        elif scan_date > existing_date and new_data_count < existing_data_count:
                            # Newer but less complete - don't overwrite good data
                            log.debug(f"Skipping update for {system_name} - {body_name} - {material_name}: newer scan but less complete ({new_data_count} vs {existing_data_count} fields)")
                            return
                        # Allow journal data to update entries with no coord_source (unknown origin)
                        elif existing_coord_source in (None, "", "unknown") and new_data_count > 0:
                            should_update = True
                            update_reason = "updating unknown-source data with journal data"
                        else:
                            log.debug(f"No update needed for {system_name} - {body_name} - {material_name}: existing_coord_source={existing_coord_source}, new_data_count={new_data_count}")
                    
                    if should_update:
                        log.debug(f"Updating hotspot ({update_reason}): {system_name} - {body_name} - {material_name}")
                        # COALESCE the ring-metadata fields: journal SAASignalsFound doesn't carry
                        # ring_type / ls_distance / radii / mass (those come from the planet Scan
                        # event), so passing NULL must NOT wipe values previously set by Spansh.
                        cursor.execute('''
                            UPDATE hotspot_data
                            SET hotspot_count = ?, scan_date = ?, system_address = ?, body_id = ?,
                                x_coord = ?, y_coord = ?, z_coord = ?, coord_source = ?,
                                ring_type = COALESCE(?, ring_type),
                                ls_distance = COALESCE(?, ls_distance),
                                inner_radius = COALESCE(?, inner_radius),
                                outer_radius = COALESCE(?, outer_radius),
                                ring_mass = COALESCE(?, ring_mass)
                            WHERE id = ?
                        ''', (hotspot_count, scan_date, system_address, body_id,
                              x_coord, y_coord, z_coord, coord_source,
                              ring_type, ls_distance, inner_radius, outer_radius,
                              ring_mass, existing_id))
                    else:
                        log.debug(f"Skipping duplicate (no new info): {system_name} - {body_name} - {material_name}")
                        return
                else:
                    # Insert new hotspot
                    cursor.execute('''
                        INSERT INTO hotspot_data 
                        (system_name, body_name, material_name, hotspot_count, 
                         scan_date, system_address, body_id, x_coord, y_coord, z_coord, coord_source, 
                         ring_type, ls_distance, inner_radius, outer_radius, ring_mass)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (system_name, body_name, material_name, hotspot_count, 
                          scan_date, system_address, body_id, x_coord, y_coord, z_coord, coord_source, 
                          ring_type, ls_distance, inner_radius, outer_radius, ring_mass))
                    log.debug(f"Added hotspot: {system_name} - {body_name} - {material_name} x{hotspot_count}")
                
                # Back-fill ring metadata to other materials in the same ring
                # This ensures all materials in a ring share the same metadata (ls_distance, ring_type, etc.)
                if any([ls_distance, ring_type, inner_radius, outer_radius, ring_mass]):
                    cursor.execute('''
                        UPDATE hotspot_data
                        SET ls_distance = COALESCE(ls_distance, ?),
                            ring_type = COALESCE(ring_type, ?),
                            inner_radius = COALESCE(inner_radius, ?),
                            outer_radius = COALESCE(outer_radius, ?),
                            ring_mass = COALESCE(ring_mass, ?)
                        WHERE system_name = ? 
                          AND body_name = ? 
                          AND material_name != ?
                          AND (ls_distance IS NULL OR ring_type IS NULL)
                    ''', (ls_distance, ring_type, inner_radius, outer_radius, ring_mass,
                          system_name, body_name, material_name))
                    
                    updated_count = cursor.rowcount
                    if updated_count > 0:
                        log.info(f"Back-filled ring metadata to {updated_count} other materials in {system_name} - {body_name}")
                
                conn.commit()
                
        except Exception as e:
            log.error(f"Error adding hotspot data: {e}")

    def update_ring_metadata(self, system_name: str, body_name: str, ring_type: str = None,
                            ls_distance: float = None, inner_radius: float = None,
                            outer_radius: float = None, ring_mass: float = None,
                            reserve_level: str = None) -> int:
        """Update ring metadata for hotspots that are missing it
        
        This is called when a Scan event provides ring data after SAASignalsFound
        already created the hotspot records with NULL metadata.
        
        Args:
            system_name: Star system name
            body_name: Ring body name (e.g., "3 A Ring")
            ring_type: Ring type (Rocky, Metallic, Icy, Metal Rich)
            ls_distance: Distance from arrival star in light seconds
            inner_radius: Inner radius in meters
            outer_radius: Outer radius in meters
            ring_mass: Ring mass in megatons
            reserve_level: Reserve level text (Pristine, Major, Common, Low, Depleted)
            
        Returns:
            Number of records updated
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Check existing reserve_level
                cursor.execute('''
                    SELECT reserve_level FROM hotspot_data
                    WHERE system_name = ? AND body_name = ?
                    LIMIT 1
                ''', (system_name, body_name))
                
                existing = cursor.fetchone()
                existing_reserve = existing[0] if existing else None
                
                log.info(f"[RESERVE] Checking {system_name} - {body_name}")
                log.info(f"[RESERVE] Existing reserve_level in DB: {existing_reserve if existing_reserve else 'NULL'}")
                log.info(f"[RESERVE] New reserve_level from journal/Spansh: {reserve_level if reserve_level else 'None'}")
                
                # Update strategy:
                # 1. If new reserve_level exists and (no old reserve OR mismatch) - update
                # 2. If new reserve_level matches existing reserve - skip
                # 3. If no reserve_level - still update other metadata
                if reserve_level:
                    if not existing_reserve:
                        # No existing reserve - update
                        log.info(f"[RESERVE] UPDATING reserve_level to: {reserve_level}")
                        cursor.execute('''
                            UPDATE hotspot_data
                            SET ring_type = COALESCE(ring_type, ?),
                                ls_distance = COALESCE(ls_distance, ?),
                                inner_radius = COALESCE(inner_radius, ?),
                                outer_radius = COALESCE(outer_radius, ?),
                                ring_mass = COALESCE(ring_mass, ?),
                                reserve_level = ?
                            WHERE system_name = ? 
                              AND body_name = ?
                        ''', (ring_type, ls_distance, inner_radius, outer_radius, ring_mass, reserve_level,
                              system_name, body_name))
                    elif existing_reserve != reserve_level:
                        # Has reserve but it's different - update with new data
                        log.info(f"[RESERVE] MISMATCH - Updating from '{existing_reserve}' to '{reserve_level}'")
                        cursor.execute('''
                            UPDATE hotspot_data
                            SET ring_type = COALESCE(ring_type, ?),
                                ls_distance = COALESCE(ls_distance, ?),
                                inner_radius = COALESCE(inner_radius, ?),
                                outer_radius = COALESCE(outer_radius, ?),
                                ring_mass = COALESCE(ring_mass, ?),
                                reserve_level = ?
                            WHERE system_name = ? 
                              AND body_name = ?
                        ''', (ring_type, ls_distance, inner_radius, outer_radius, ring_mass, reserve_level,
                              system_name, body_name))
                    else:
                        # Has reserve and it matches - skip
                        log.info(f"[RESERVE] SKIPPING update - reserve level matches ('{existing_reserve}')")
                        cursor.execute('''
                            UPDATE hotspot_data
                            SET ring_type = COALESCE(ring_type, ?),
                                ls_distance = COALESCE(ls_distance, ?),
                                inner_radius = COALESCE(inner_radius, ?),
                                outer_radius = COALESCE(outer_radius, ?),
                                ring_mass = COALESCE(ring_mass, ?)
                            WHERE system_name = ? 
                              AND body_name = ?
                        ''', (ring_type, ls_distance, inner_radius, outer_radius, ring_mass,
                              system_name, body_name))
                else:
                    # No reserve level - just update other metadata (ring_type, ls_distance, etc.)
                    log.info(f"[RESERVE] No reserve level available - updating other metadata only")
                    cursor.execute('''
                        UPDATE hotspot_data
                        SET ring_type = COALESCE(ring_type, ?),
                            ls_distance = COALESCE(ls_distance, ?),
                            inner_radius = COALESCE(inner_radius, ?),
                            outer_radius = COALESCE(outer_radius, ?),
                            ring_mass = COALESCE(ring_mass, ?)
                        WHERE system_name = ? 
                          AND body_name = ?
                          AND (ring_type IS NULL OR ls_distance IS NULL)
                    ''', (ring_type, ls_distance, inner_radius, outer_radius, ring_mass,
                          system_name, body_name))
                
                updated = cursor.rowcount
                conn.commit()
                
                if updated > 0:
                    log.info(f"Updated ring metadata for {updated} hotspots in {system_name} - {body_name}")
                
                return updated
                
        except Exception as e:
            log.error(f"Error updating ring metadata: {e}")
            return 0

    def _get_coordinates_from_visited_systems(self, system_name: str) -> Optional[Tuple[float, float, float]]:
        """Get coordinates for a system from visited_systems table"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT x_coord, y_coord, z_coord 
                    FROM visited_systems 
                    WHERE system_name = ? AND x_coord IS NOT NULL
                ''', (system_name,))
                
                result = cursor.fetchone()
                if result:
                    return (result[0], result[1], result[2])
                return None
                
        except Exception as e:
            log.error(f"Error getting coordinates for {system_name}: {e}")
            return None
    
    def get_system_hotspots(self, system_name: str) -> List[Dict[str, Any]]:
        """Get all hotspot data for a specific system
        
        Args:
            system_name: Name of the star system
            
        Returns:
            List of dictionaries containing hotspot data
        """
        try:
            # Longer busy timeout than the sqlite3 default (5s) - auto-search's own DB
            # writes (add_hotspot_data, per row) can hold the write lock for a while when
            # syncing a system with many rings, and this read is called right alongside
            # it on every jump (prefetch prices). Failing fast just meant prefetch prices
            # silently returned nothing whenever auto-search was mid-write.
            with sqlite3.connect(self.db_path, timeout=30) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                cursor.execute('''
                    SELECT * FROM hotspot_data
                    WHERE system_name = ?
                    ORDER BY body_name, material_name
                ''', (system_name,))

                return [dict(row) for row in cursor.fetchall()]

        except Exception as e:
            log.error(f"Error getting system hotspots: {e}")
            return []
    
    def get_body_hotspots(self, system_name: str, body_name: str) -> List[Dict[str, Any]]:
        """Get hotspot data for a specific body in a system
        
        Args:
            system_name: Name of the star system
            body_name: Name of the celestial body
            
        Returns:
            List of dictionaries containing hotspot data (deduplicated and summed)
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT 
                        system_name,
                        body_name,
                        material_name,
                        SUM(hotspot_count) as total_hotspot_count,
                        MAX(scan_date) as latest_scan_date
                    FROM hotspot_data 
                    WHERE system_name = ? AND body_name = ?
                    GROUP BY system_name, body_name, UPPER(material_name)
                    ORDER BY material_name
                ''', (system_name, body_name))
                
                results = []
                for row in cursor.fetchall():
                    results.append({
                        'system_name': row[0],
                        'body_name': row[1], 
                        'material_name': row[2],
                        'hotspot_count': row[3],
                        'scan_date': row[4]
                    })
                
                return results
                
        except Exception as e:
            log.error(f"Error getting body hotspots: {e}")
            return []
    
    def get_ls_distance(self, system_name: str, body_name: str) -> Optional[float]:
        """Get LS distance for a body from database
        
        Args:
            system_name: Name of the star system
            body_name: Name of the celestial body (e.g., "2 A Ring")
            
        Returns:
            LS distance in light-seconds if available, None otherwise
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT ls_distance 
                    FROM hotspot_data 
                    WHERE system_name = ? AND body_name = ?
                      AND ls_distance IS NOT NULL
                    LIMIT 1
                ''', (system_name, body_name))
                
                result = cursor.fetchone()
                if result:
                    log.debug(f"Retrieved LS distance from database: {system_name} - {body_name} = {result[0]} Ls")
                    return result[0]
                return None
                
        except Exception as e:
            log.error(f"Error getting LS distance for {system_name} - {body_name}: {e}")
            return None
    
    def get_ring_metadata(self, system_name: str, body_name: str) -> Optional[dict]:
        """Get ring metadata from database (for previously scanned rings)
        
        Args:
            system_name: Name of the star system
            body_name: Name of the celestial body (e.g., "2 A Ring")
            
        Returns:
            Dictionary with ring_type, ls_distance, reserve_level, etc. if available, None otherwise
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT ring_type, ls_distance, reserve_level, inner_radius, outer_radius, ring_mass
                    FROM hotspot_data 
                    WHERE system_name = ? AND body_name = ?
                      AND (ring_type IS NOT NULL OR ls_distance IS NOT NULL)
                    LIMIT 1
                ''', (system_name, body_name))
                
                result = cursor.fetchone()
                if result:
                    metadata = {
                        'ring_type': result[0],
                        'ls_distance': result[1],
                        'reserve_level': result[2],
                        'inner_radius': result[3],
                        'outer_radius': result[4],
                        'ring_mass': result[5]
                    }
                    log.debug(f"Retrieved ring metadata from database: {system_name} - {body_name} = {metadata}")
                    return metadata
                return None
                
        except Exception as e:
            log.error(f"Error getting ring metadata for {system_name} - {body_name}: {e}")
            return None
    
    def format_hotspots_for_display(self, system_name: str, body_name: str) -> str:
        """Format hotspots for display in Ring Finder table
        
        Args:
            system_name: Name of the star system
            body_name: Name of the celestial body
            
        Returns:
            Formatted string like "Platinum (3), Painite (2)" or "-" if no data
        """
        hotspots = self.get_body_hotspots(system_name, body_name)
        
        if not hotspots:
            return "-"
        
        # Format as "Material (count), Material (count)"
        formatted = []
        for hotspot in hotspots:
            material = hotspot['material_name']
            count = hotspot['hotspot_count']
            formatted.append(f"{material} ({count})")
        
        # Sort by count (descending), then alphabetically for consistency
        formatted.sort(key=lambda x: (-int(x.split('(')[1].rstrip(')')), x.split(' (')[0]))
        
        return ", ".join(formatted)
    
    def add_visited_system(self, system_name: str, visit_date: str, 
                          system_address: Optional[int] = None,
                          coordinates: Optional[Tuple[float, float, float]] = None) -> None:
        """Add or update visited system data
        
        Args:
            system_name: Name of the star system
            visit_date: ISO format date string when visited
            system_address: Elite Dangerous system address
            coordinates: (x, y, z) coordinates if available
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                # Check if system already exists
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT visit_count, first_visit_date, last_visit_date FROM visited_systems 
                    WHERE system_name = ?
                ''', (system_name,))
                
                result = cursor.fetchone()
                
                if result:
                    visit_count, first_visit, last_visit = result
                    
                    # Only increment visit count if this visit is NEWER than the last recorded visit
                    # This prevents:
                    # 1. Duplicate counting from multiple sources processing same event (same timestamp)
                    # 2. Re-counting old visits when catchup scan re-processes old journals
                    if visit_date > last_visit:
                        conn.execute('''
                            UPDATE visited_systems 
                            SET last_visit_date = ?, visit_count = visit_count + 1
                            WHERE system_name = ?
                        ''', (visit_date, system_name))
                        log.debug(f"Updated visit to system: {system_name} (visit #{visit_count + 1})")
                    else:
                        # Same or older timestamp - already recorded, skip increment
                        log.debug(f"Skipping duplicate/old visit record for: {system_name}")
                else:
                    # Insert new record
                    x_coord, y_coord, z_coord = coordinates or (None, None, None)
                    conn.execute('''
                        INSERT INTO visited_systems 
                        (system_name, system_address, x_coord, y_coord, z_coord,
                         first_visit_date, last_visit_date, visit_count)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                    ''', (system_name, system_address, x_coord, y_coord, z_coord,
                          visit_date, visit_date))
                    log.debug(f"New system visited: {system_name}")
                
                conn.commit()
                
        except Exception as e:
            log.error(f"Error adding visited system: {e}")
    
    def get_total_visits_count(self) -> int:
        """Get total count of visited systems (used to detect first install)
        
        Returns:
            Number of unique systems visited
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT COUNT(*) FROM visited_systems')
                result = cursor.fetchone()
                return result[0] if result else 0
        except Exception as e:
            log.error(f"Error getting visits count: {e}")
            return 0
    
    def is_system_visited(self, system_name: str) -> Optional[Dict[str, Any]]:
        """Check if a system has been visited
        
        Args:
            system_name: Name of the star system
            
        Returns:
            Dictionary with visit data or None if never visited
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT * FROM visited_systems 
                    WHERE system_name = ?
                ''', (system_name,))
                
                result = cursor.fetchone()
                return dict(result) if result else None
                
        except Exception as e:
            log.error(f"Error checking visited system '{system_name}': {e}")
            return None
    
    def format_visited_status(self, system_name: str) -> str:
        """Format visited status for display in Ring Finder table
        
        Args:
            system_name: Name of the star system
            
        Returns:
            Formatted string like "Yes (2024-09-15)" or "Never"
        """
        visit_data = self.is_system_visited(system_name)
        
        if not visit_data:
            return "Never"
        
        last_visit = visit_data['last_visit_date']
        visit_count = visit_data['visit_count']
        
        try:
            # Parse the date and format it nicely
            date_str = _local_date(last_visit)
            
            if visit_count == 1:
                return f"Yes ({date_str})"
            else:
                return f"{visit_count} visits ({date_str})"
                
        except Exception:
            # Fallback if date parsing fails
            if visit_count == 1:
                return "Yes"
            else:
                return f"{visit_count} visits"
    
    def get_recent_visited_systems(self, limit: int = 10) -> List[Dict]:
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute('''
                    SELECT system_name AS system, last_visit_date, visit_count AS visits
                    FROM visited_systems
                    WHERE visit_count > 0 AND last_visit_date > '0001-01-01T00:00:00Z'
                    ORDER BY julianday(last_visit_date) DESC, system_name COLLATE NOCASE
                    LIMIT ?
                ''', (limit,)).fetchall()
                return [dict(row) for row in rows]
        except Exception as e:
            log.error(f"Error getting recently visited systems: {e}")
            return []

    def get_last_visited_system(self) -> Optional[str]:
        """Get the most recently visited system from the database.
        
        This is used to initialize the visit tracking on app startup,
        allowing detection of carrier jumps that occurred while the app was offline.
        
        Returns:
            Name of the most recently visited system, or None if no visits recorded
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT system_name FROM visited_systems 
                    ORDER BY last_visit_date DESC
                    LIMIT 1
                ''')
                result = cursor.fetchone()
                return result[0] if result else None
        except Exception as e:
            log.error(f"Error getting last visited system: {e}")
            return None
    
    def has_visited_system(self, system_name: str) -> bool:
        """Check if the player has ever visited a system
        
        Args:
            system_name: Name of the star system
            
        Returns:
            True if system has been visited, False otherwise
        """
        visit_data = self.is_system_visited(system_name)
        return visit_data is not None
    
    def update_visit_count(self, system_name: str, new_count: int) -> bool:
        """Update the visit count for a system (for manual correction)
        
        Args:
            system_name: Name of the star system
            new_count: New visit count (0 to delete the record)
            
        Returns:
            True if update was successful
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                if new_count <= 0:
                    # Delete the visit record
                    cursor.execute('''
                        DELETE FROM visited_systems WHERE system_name = ?
                    ''', (system_name,))
                    log.info(f"Deleted visit record for: {system_name}")
                else:
                    # Check if record exists
                    cursor.execute('SELECT 1 FROM visited_systems WHERE system_name = ?', (system_name,))
                    exists = cursor.fetchone() is not None
                    
                    # Get current timestamp for the update
                    from datetime import datetime
                    current_timestamp = datetime.utcnow().isoformat() + "Z"
                    
                    if exists:
                        # Update existing record - also update last_visit_date
                        cursor.execute('''
                            UPDATE visited_systems 
                            SET visit_count = ?, last_visit_date = ?
                            WHERE system_name = ?
                        ''', (new_count, current_timestamp, system_name))
                    else:
                        # Create new record
                        cursor.execute('''
                            INSERT INTO visited_systems 
                            (system_name, first_visit_date, last_visit_date, visit_count)
                            VALUES (?, ?, ?, ?)
                        ''', (system_name, current_timestamp, current_timestamp, new_count))
                    
                    log.info(f"Updated visit count for {system_name} to {new_count}")
                
                conn.commit()
                return True
                
        except Exception as e:
            log.error(f"Error updating visit count: {e}")
            return False

    def set_overlap_tag(self, system_name: str, body_name: str, material_name: str, overlap_tag: Optional[str]) -> bool:
        """Set overlap tag for a specific hotspot
        
        Args:
            system_name: Name of the star system
            body_name: Name of the ring body
            material_name: Name of the material (e.g., "Platinum")
            overlap_tag: Overlap value ('2x', '3x') or None to clear
            
        Returns:
            True if successful, False otherwise
        """
        try:
            # Normalize body name
            body_name = self._normalize_body_name(body_name, system_name)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Try UPDATE first
                cursor.execute('''
                    UPDATE hotspot_data 
                    SET overlap_tag = ?
                    WHERE system_name = ? AND body_name = ? AND material_name = ?
                ''', (overlap_tag, system_name, body_name, material_name))
                
                # If no row updated and we have a value to set, INSERT new row
                if cursor.rowcount == 0 and overlap_tag:
                    from datetime import datetime
                    scan_date = datetime.now().strftime('%Y-%m-%d')
                    cursor.execute('''
                        INSERT INTO hotspot_data 
                        (system_name, body_name, material_name, hotspot_count, scan_date, overlap_tag)
                        VALUES (?, ?, ?, 1, ?, ?)
                    ''', (system_name, body_name, material_name, scan_date, overlap_tag))
                
                conn.commit()
                return True
        except Exception as e:
            log.error(f"Error setting overlap tag: {e}")
            return False
    
    def set_favourite(self, system_name: str, body_name: str, is_favourite: bool) -> bool:
        """Set favourite flag for a ring (applies to all materials on that ring)

        Args:
            system_name: Name of the star system
            body_name: Name of the ring body
            is_favourite: True to mark as favourite, False to unmark

        Returns:
            True if successful, False otherwise
        """
        try:
            body_name = self._normalize_body_name(body_name, system_name)

            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    UPDATE hotspot_data
                    SET favourite = ?
                    WHERE system_name = ? AND body_name = ?
                ''', (1 if is_favourite else 0, system_name, body_name))

                conn.commit()
                return True
        except Exception as e:
            log.error(f"Error setting favourite: {e}")
            return False

    def get_favourite(self, system_name: str, body_name: str) -> bool:
        """Get favourite flag for a ring

        Args:
            system_name: Name of the star system
            body_name: Name of the ring body

        Returns:
            True if any material on this ring is marked favourite
        """
        try:
            body_name = self._normalize_body_name(body_name, system_name)

            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT favourite FROM hotspot_data
                    WHERE system_name = ? AND body_name = ? AND favourite = 1
                    LIMIT 1
                ''', (system_name, body_name))
                return cursor.fetchone() is not None
        except Exception as e:
            log.error(f"Error getting favourite: {e}")
            return False

    def bulk_get_favourites_for_rings(self, system_names: list) -> dict:
        """Batch fetch favourite flags for all rings belonging to a list of systems.
        Returns {(system_name, body_name): True} for rings marked favourite.
        One DB connection instead of one per ring.
        """
        if not system_names:
            return {}
        unique_systems = list(set(system_names))
        placeholders = ','.join('?' * len(unique_systems))
        try:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute(
                    f'SELECT DISTINCT system_name, body_name '
                    f'FROM hotspot_data WHERE favourite = 1 '
                    f'AND system_name IN ({placeholders})',
                    unique_systems
                ).fetchall()
            return {(sys_name, body_name): True for sys_name, body_name in rows}
        except Exception as e:
            log.error(f"Error bulk getting favourites: {e}")
            return {}

    def set_ring_comment(self, system_name: str, body_name: str, comment: str) -> bool:
        """Set or clear the comment for a ring (one comment per ring, not per material)

        Args:
            system_name: Name of the star system
            body_name: Name of the ring body
            comment: Comment text; empty/None deletes the comment

        Returns:
            True if successful, False otherwise
        """
        try:
            body_name = self._normalize_body_name(body_name, system_name)

            with sqlite3.connect(self.db_path) as conn:
                if comment and comment.strip():
                    conn.execute('''
                        INSERT INTO ring_comments (system_name, body_name, comment, updated_at)
                        VALUES (?, ?, ?, datetime('now'))
                        ON CONFLICT(system_name, body_name) DO UPDATE SET
                            comment = excluded.comment,
                            updated_at = excluded.updated_at
                    ''', (system_name, body_name, comment.strip()))
                else:
                    conn.execute('''
                        DELETE FROM ring_comments WHERE system_name = ? AND body_name = ?
                    ''', (system_name, body_name))
                conn.commit()
                return True
        except Exception as e:
            log.error(f"Error setting ring comment: {e}")
            return False

    def get_ring_comment(self, system_name: str, body_name: str) -> Optional[str]:
        """Get the comment for a ring

        Args:
            system_name: Name of the star system
            body_name: Name of the ring body

        Returns:
            Comment text, or None if no comment is set
        """
        try:
            body_name = self._normalize_body_name(body_name, system_name)

            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT comment FROM ring_comments
                    WHERE system_name = ? AND body_name = ?
                ''', (system_name, body_name))
                row = cursor.fetchone()
                return row[0] if row else None
        except Exception as e:
            log.error(f"Error getting ring comment: {e}")
            return None

    # --- Surface mining bodies (Rhino) ----------------------------------------------

    _SURFACE_COLUMNS = ('system_name', 'body_name', 'system_address', 'body_id', 'body_type', 'volcanism',
                        'mining_locations', 'distance_ls', 'x_coord', 'y_coord', 'z_coord', 'source', 'updated_at')

    def upsert_surface_bodies(self, rows: list) -> int:
        """Save surface mining bodies; returns how many were new.

        Each row is a dict with the _SURFACE_COLUMNS keys (missing ones are None). Known
        details are never blanked by a source that lacks them; the location count and
        source follow the newer report. Favourite and comment are left alone."""
        rows = [r for r in rows if r.get('system_name') and r.get('body_name')]
        if not rows:
            return 0
        cols = self._SURFACE_COLUMNS
        values = [tuple(r.get(c) for c in cols) for r in rows]
        newer = "COALESCE(excluded.updated_at, '') >= COALESCE(surface_bodies.updated_at, '')"
        keep = ', '.join(f"{c} = COALESCE(excluded.{c}, surface_bodies.{c})"
                         for c in ('system_address', 'body_id', 'body_type', 'volcanism', 'distance_ls',
                                   'x_coord', 'y_coord', 'z_coord'))
        try:
            with sqlite3.connect(self.db_path) as conn:
                before = conn.execute('SELECT COUNT(*) FROM surface_bodies').fetchone()[0]
                conn.executemany(f'''
                    INSERT INTO surface_bodies ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})
                    ON CONFLICT(system_name, body_name) DO UPDATE SET {keep},
                        mining_locations = CASE WHEN {newer} AND excluded.mining_locations IS NOT NULL
                            THEN excluded.mining_locations ELSE surface_bodies.mining_locations END,
                        source = CASE WHEN {newer} THEN excluded.source ELSE surface_bodies.source END,
                        updated_at = CASE WHEN {newer} THEN excluded.updated_at ELSE surface_bodies.updated_at END
                ''', values)
                after = conn.execute('SELECT COUNT(*) FROM surface_bodies').fetchone()[0]
                conn.commit()
                return after - before
        except Exception as e:
            log.error(f"Error saving surface bodies: {e}")
            return 0

    def update_surface_body_scan(self, system_address, body_id, body_type: Optional[str],
                                 volcanism: Optional[str], distance_ls: Optional[float]) -> None:
        """Fill body details on an already saved surface body (a Scan read after its signals)."""
        if system_address is None or body_id is None:
            return
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute('''
                    UPDATE surface_bodies SET body_type = COALESCE(?, body_type),
                        volcanism = COALESCE(?, volcanism), distance_ls = COALESCE(?, distance_ls)
                    WHERE system_address = ? AND body_id = ?
                ''', (body_type, volcanism, distance_ls, system_address, body_id))
                conn.commit()
        except Exception as e:
            log.error(f"Error updating surface body scan: {e}")

    def search_surface_bodies(self, ref: Optional[Dict[str, float]], max_distance: Optional[float],
                              body_type: str | list[str] = '', volcanic_only: bool = False,
                              favourites_only: bool = False) -> List[Dict[str, Any]]:
        """Saved surface bodies within max_distance Ly of ref ({'x','y','z'}), nearest first.
        max_distance None means any distance; without ref the distance is then None."""
        try:
            rx = ry = rz = d = None
            if ref:
                rx, ry, rz = float(ref['x']), float(ref['y']), float(ref['z'])
            sql = 'SELECT * FROM surface_bodies WHERE COALESCE(mining_locations, 0) > 0'
            params = []
            if max_distance is not None:
                d = float(max_distance)
                sql += ' AND x_coord BETWEEN ? AND ? AND y_coord BETWEEN ? AND ? AND z_coord BETWEEN ? AND ?'
                params += [rx - d, rx + d, ry - d, ry + d, rz - d, rz + d]
            if favourites_only:
                sql += ' AND favourite = 1'
            if body_type:
                types = [body_type] if isinstance(body_type, str) else body_type
                sql += ' AND body_type IN (' + ','.join('?' for _ in types) + ')'
                params.extend(types)
            if volcanic_only:
                sql += " AND volcanism IS NOT NULL AND volcanism NOT IN ('', 'No volcanism')"
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = [dict(r) for r in conn.execute(sql, params)]
        except Exception as e:
            log.error(f"Error searching surface bodies: {e}")
            return []
        found = []
        for r in rows:
            dist = None
            if rx is not None and None not in (r['x_coord'], r['y_coord'], r['z_coord']):
                dist = ((r['x_coord'] - rx) ** 2 + (r['y_coord'] - ry) ** 2 + (r['z_coord'] - rz) ** 2) ** 0.5
            if d is not None and (dist is None or dist > d):
                continue
            r['distance'] = dist
            found.append(r)
        found.sort(key=lambda r: (r['distance'] is None, r['distance'] or 0.0, r['system_name'], r['body_name']))
        return found

    def set_surface_favourite(self, system_name: str, body_name: str, is_favourite: bool) -> bool:
        try:
            with sqlite3.connect(self.db_path) as conn:
                cur = conn.execute('UPDATE surface_bodies SET favourite = ? WHERE system_name = ? AND body_name = ?',
                                   (1 if is_favourite else 0, system_name, body_name))
                conn.commit()
                return cur.rowcount > 0
        except Exception as e:
            log.error(f"Error setting surface favourite: {e}")
            return False

    def set_surface_comment(self, system_name: str, body_name: str, comment: str) -> bool:
        """Set or clear (empty text) the comment of a saved surface body."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cur = conn.execute('UPDATE surface_bodies SET comment = ? WHERE system_name = ? AND body_name = ?',
                                   ((comment or '').strip() or None, system_name, body_name))
                conn.commit()
                return cur.rowcount > 0
        except Exception as e:
            log.error(f"Error setting surface comment: {e}")
            return False

    def bulk_get_ring_comments_for_rings(self, system_names: list) -> dict:
        """Batch fetch comments for all rings belonging to a list of systems.
        Returns {(system_name, body_name): comment}.
        One DB connection instead of one per ring.
        """
        if not system_names:
            return {}
        unique_systems = list(set(system_names))
        placeholders = ','.join('?' * len(unique_systems))
        try:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute(
                    f'SELECT system_name, body_name, comment '
                    f'FROM ring_comments WHERE system_name IN ({placeholders})',
                    unique_systems
                ).fetchall()
            return {(sys_name, body_name): comment for sys_name, body_name, comment in rows}
        except Exception as e:
            log.error(f"Error bulk getting ring comments: {e}")
            return {}

    def set_ring_density(self, system_name: str, body_name: str, density: str) -> bool:
        """Set or clear the density key (low/medium/high/very_dense) for a ring; empty clears it"""
        try:
            body_name = self._normalize_body_name(body_name, system_name)

            with sqlite3.connect(self.db_path) as conn:
                if density:
                    conn.execute('''
                        INSERT INTO ring_density (system_name, body_name, density, updated_at)
                        VALUES (?, ?, ?, datetime('now'))
                        ON CONFLICT(system_name, body_name) DO UPDATE SET
                            density = excluded.density,
                            updated_at = excluded.updated_at
                    ''', (system_name, body_name, density))
                else:
                    conn.execute('''
                        DELETE FROM ring_density WHERE system_name = ? AND body_name = ?
                    ''', (system_name, body_name))
                conn.commit()
                return True
        except Exception as e:
            log.error(f"Error setting ring density: {e}")
            return False

    def get_ring_density(self, system_name: str, body_name: str) -> Optional[str]:
        """Get the density key for a ring, or None if unset"""
        try:
            body_name = self._normalize_body_name(body_name, system_name)
            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute('SELECT density FROM ring_density WHERE system_name = ? AND body_name = ?',
                                   (system_name, body_name)).fetchone()
                return row[0] if row else None
        except Exception as e:
            log.error(f"Error getting ring density: {e}")
            return None

    def set_ring_last_mined(self, system_name: str, body_name: str, last_mined: str) -> bool:
        """Set or clear a manual Last Mined override for a ring; empty clears it"""
        try:
            body_name = self._normalize_body_name(body_name, system_name)
            with sqlite3.connect(self.db_path) as conn:
                if last_mined:
                    conn.execute('''
                        INSERT INTO ring_last_mined (system_name, body_name, last_mined)
                        VALUES (?, ?, ?)
                        ON CONFLICT(system_name, body_name) DO UPDATE SET last_mined = excluded.last_mined
                    ''', (system_name, body_name, last_mined))
                else:
                    conn.execute('DELETE FROM ring_last_mined WHERE system_name = ? AND body_name = ?',
                                 (system_name, body_name))
                conn.commit()
                return True
        except Exception as e:
            log.error(f"Error setting ring last mined: {e}")
            return False

    def get_ring_last_mined(self, system_name: str, body_name: str) -> Optional[str]:
        """Get the manual Last Mined override for a ring, or None"""
        try:
            body_name = self._normalize_body_name(body_name, system_name)
            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute('SELECT last_mined FROM ring_last_mined WHERE system_name = ? AND body_name = ?',
                                   (system_name, body_name)).fetchone()
                return row[0] if row else None
        except Exception as e:
            log.error(f"Error getting ring last mined: {e}")
            return None

    def bulk_get_ring_last_mined(self) -> dict:
        """Returns {(system_name, body_name): last_mined} for all manual overrides."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                return {(r[0], r[1]): r[2] for r in conn.execute(
                    'SELECT system_name, body_name, last_mined FROM ring_last_mined')}
        except Exception as e:
            log.error(f"Error bulk getting ring last mined: {e}")
            return {}

    def bulk_get_ring_density_for_rings(self, system_names: list) -> dict:
        """Batch fetch density keys. Returns {(system_name, body_name): density}."""
        if not system_names:
            return {}
        unique_systems = list(set(system_names))
        placeholders = ','.join('?' * len(unique_systems))
        try:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute(
                    f'SELECT system_name, body_name, density '
                    f'FROM ring_density WHERE system_name IN ({placeholders})',
                    unique_systems
                ).fetchall()
            return {(sys_name, body_name): density for sys_name, body_name, density in rows}
        except Exception as e:
            log.error(f"Error bulk getting ring density: {e}")
            return {}

    def get_overlap_tag(self, system_name: str, body_name: str, material_name: str) -> Optional[str]:
        """Get overlap tag for a specific hotspot
        
        Args:
            system_name: Name of the star system
            body_name: Name of the ring body
            material_name: Name of the material
            
        Returns:
            Overlap tag ('2x', '3x') or None if not set
        """
        try:
            # Normalize body name
            body_name = self._normalize_body_name(body_name, system_name)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT overlap_tag FROM hotspot_data 
                    WHERE system_name = ? AND body_name = ? AND material_name = ?
                ''', (system_name, body_name, material_name))
                result = cursor.fetchone()
                return result[0] if result else None
        except Exception as e:
            log.error(f"Error getting overlap tag: {e}")
            return None
    
    def set_res_tag(self, system_name: str, body_name: str, material_name: str, res_tag: Optional[str]) -> bool:
        """Set RES tag for a specific hotspot
        
        Args:
            system_name: Name of the star system
            body_name: Name of the ring body
            material_name: Name of the material (e.g., "Platinum")
            res_tag: RES value ('Hazardous', 'High', 'Low') or None to clear
            
        Returns:
            True if successful, False otherwise
        """
        try:
            # Normalize body name
            body_name = self._normalize_body_name(body_name, system_name)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Try UPDATE first
                cursor.execute('''
                    UPDATE hotspot_data 
                    SET res_tag = ?
                    WHERE system_name = ? AND body_name = ? AND material_name = ?
                ''', (res_tag, system_name, body_name, material_name))
                
                # If no row updated and we have a value to set, INSERT new row
                if cursor.rowcount == 0 and res_tag:
                    from datetime import datetime
                    scan_date = datetime.now().strftime('%Y-%m-%d')
                    cursor.execute('''
                        INSERT INTO hotspot_data 
                        (system_name, body_name, material_name, hotspot_count, scan_date, res_tag)
                        VALUES (?, ?, ?, 1, ?, ?)
                    ''', (system_name, body_name, material_name, scan_date, res_tag))
                
                conn.commit()
                return True
        except Exception as e:
            log.error(f"Error setting RES tag: {e}")
            return False
    
    def get_res_tag(self, system_name: str, body_name: str, material_name: str) -> Optional[str]:
        """Get RES tag for a specific hotspot
        
        Args:
            system_name: Name of the star system
            body_name: Name of the ring body
            material_name: Name of the material
            
        Returns:
            RES tag ('Hazardous', 'High', 'Low') or None if not set
        """
        try:
            # Normalize body name
            body_name = self._normalize_body_name(body_name, system_name)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT res_tag FROM hotspot_data 
                    WHERE system_name = ? AND body_name = ? AND material_name = ?
                ''', (system_name, body_name, material_name))
                result = cursor.fetchone()
                return result[0] if result else None
        except Exception as e:
            log.error(f"Error getting RES tag: {e}")
            return None
    
    def get_overlaps_for_ring(self, system_name: str, body_name: str) -> List[Dict]:
        """Get all overlap tags for a ring
        
        Args:
            system_name: Name of the star system
            body_name: Name of the ring body
            
        Returns:
            List of dicts with material_name and overlap_tag for materials with tags
        """
        try:
            # Normalize body name
            body_name = self._normalize_body_name(body_name, system_name)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT material_name, overlap_tag FROM hotspot_data 
                    WHERE system_name = ? AND body_name = ? AND overlap_tag IS NOT NULL
                    ORDER BY material_name
                ''', (system_name, body_name))
                results = cursor.fetchall()
                return [{'material_name': r[0], 'overlap_tag': r[1]} for r in results]
        except Exception as e:
            log.error(f"Error getting overlaps for ring: {e}")
            return []
    
    def get_res_for_ring(self, system_name: str, body_name: str) -> List[Dict]:
        """Get all RES tags for a ring
        
        Args:
            system_name: Name of the star system
            body_name: Name of the ring body
            
        Returns:
            List of dicts with material_name and res_tag for materials with RES tags
        """
        try:
            # Normalize body name
            body_name = self._normalize_body_name(body_name, system_name)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT material_name, res_tag FROM hotspot_data 
                    WHERE system_name = ? AND body_name = ? AND res_tag IS NOT NULL
                    ORDER BY material_name
                ''', (system_name, body_name))
                results = cursor.fetchall()
                return [{'material_name': r[0], 'res_tag': r[1]} for r in results]
        except Exception as e:
            log.error(f"Error getting RES for ring: {e}")
            return []

    def bulk_get_overlaps_for_rings(self, system_names: list) -> dict:
        """Batch fetch overlap tags for all rings belonging to a list of systems.
        Returns {(system_name, body_name): [{'material_name': ..., 'overlap_tag': ...}]}
        One DB connection instead of one per ring.
        """
        if not system_names:
            return {}
        unique_systems = list(set(system_names))
        placeholders = ','.join('?' * len(unique_systems))
        try:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute(
                    f'SELECT system_name, body_name, material_name, overlap_tag '
                    f'FROM hotspot_data WHERE overlap_tag IS NOT NULL '
                    f'AND system_name IN ({placeholders}) ORDER BY system_name, body_name, material_name',
                    unique_systems
                ).fetchall()
            result = {}
            for sys_name, body_name, mat_name, overlap_tag in rows:
                key = (sys_name, body_name)
                result.setdefault(key, []).append({'material_name': mat_name, 'overlap_tag': overlap_tag})
            return result
        except Exception as e:
            log.error(f"Error bulk getting overlaps: {e}")
            return {}

    def bulk_get_res_for_rings(self, system_names: list) -> dict:
        """Batch fetch RES tags for all rings belonging to a list of systems.
        Returns {(system_name, body_name): [{'material_name': ..., 'res_tag': ...}]}
        One DB connection instead of one per ring.
        """
        if not system_names:
            return {}
        unique_systems = list(set(system_names))
        placeholders = ','.join('?' * len(unique_systems))
        try:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute(
                    f'SELECT system_name, body_name, material_name, res_tag '
                    f'FROM hotspot_data WHERE res_tag IS NOT NULL '
                    f'AND system_name IN ({placeholders}) ORDER BY system_name, body_name, material_name',
                    unique_systems
                ).fetchall()
            result = {}
            for sys_name, body_name, mat_name, res_tag in rows:
                key = (sys_name, body_name)
                result.setdefault(key, []).append({'material_name': mat_name, 'res_tag': res_tag})
            return result
        except Exception as e:
            log.error(f"Error bulk getting RES: {e}")
            return {}

    def get_database_stats(self) -> Dict[str, int]:
        """Get statistics about the database contents
        
        Returns:
            Dictionary with counts of hotspots and visited systems
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('SELECT COUNT(*) FROM hotspot_data')
                hotspot_count = cursor.fetchone()[0]
                
                cursor.execute('SELECT COUNT(DISTINCT system_name || body_name) FROM hotspot_data')
                unique_bodies = cursor.fetchone()[0]
                
                cursor.execute('SELECT COUNT(*) FROM visited_systems')
                visited_count = cursor.fetchone()[0]
                
                return {
                    'total_hotspots': hotspot_count,
                    'unique_bodies': unique_bodies,
                    'visited_systems': visited_count
                }
                
        except Exception as e:
            log.error(f"Error getting database stats: {e}")
            return {'total_hotspots': 0, 'unique_bodies': 0, 'visited_systems': 0}
    
    def _get_nearby_visited_systems(self, center_x: float, center_y: float, center_z: float, 
                                   max_distance: float, exclude_system: str = "") -> List[Dict[str, Any]]:
        """Get visited systems within specified distance from reference coordinates
        
        Args:
            center_x, center_y, center_z: Reference coordinates 
            max_distance: Maximum distance in light years
            exclude_system: System name to exclude from results
            
        Returns:
            List of systems with name, distance, and coordinates
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Query visited systems with coordinates
                query = '''
                    SELECT DISTINCT system_name, x_coord, y_coord, z_coord
                    FROM visited_systems 
                    WHERE x_coord IS NOT NULL AND y_coord IS NOT NULL AND z_coord IS NOT NULL
                      AND system_name != ?
                '''
                
                cursor.execute(query, (exclude_system,))
                results = cursor.fetchall()
                
                nearby_systems = []
                max_distance_squared = max_distance * max_distance
                
                for row in results:
                    system_name, x, y, z = row
                    
                    # Calculate 3D distance
                    dx = center_x - x
                    dy = center_y - y  
                    dz = center_z - z
                    dist_squared = dx*dx + dy*dy + dz*dz
                    
                    if dist_squared <= max_distance_squared:
                        distance = dist_squared ** 0.5
                        nearby_systems.append({
                            'name': system_name,
                            'distance': distance,
                            'coordinates': {'x': x, 'y': y, 'z': z}
                        })
                
                # Sort by distance
                nearby_systems.sort(key=lambda s: s['distance'])
                return nearby_systems
                
        except Exception as e:
            log.error(f"Error searching nearby visited systems: {e}")
            return []
