"""Manual Ring Finder search comparison (not a check script: it calls Spansh).

Runs the real search code without the UI on a temporary copy of user_data.db and
config.json, then reports:
  - repeat runs that return different rings
  - two-mineral rows in systems the first mineral alone doesn't list
  - Local vs Spansh differences for the same search
  - searches that stop short of Max Distance with fewer rings than Max Results

Usage:
  app\\.venv\\Scripts\\python.exe scripts\\compare_ring_finder_search.py
  app\\.venv\\Scripts\\python.exe scripts\\compare_ring_finder_search.py --ref Sol --ref Colonia --quick
  --db <path to user_data.db>   (default: installed copy if found, else app/data)
"""
import argparse
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
INSTALLED_DB = Path(r"D:/SteamLibrary/steamapps/common/VoiceAttack 2/Apps/EliteMining/app/data/user_data.db")
DEFAULT_REFS = ["Col 285 Sector BE-Z b14-5", "Sol", "HIP 21750", "Colonia", "Kuki An"]

parser = argparse.ArgumentParser()
parser.add_argument("--ref", action="append", help="reference system (repeatable)")
parser.add_argument("--db", default=str(INSTALLED_DB if INSTALLED_DB.exists() else APP / "data" / "user_data.db"))
parser.add_argument("--mineral", default="Platinum")
parser.add_argument("--second", default="Painite")
parser.add_argument("--quick", action="store_true", help="fewer filter combinations")
parser.add_argument("--no-repeat", action="store_true", help="skip the repeat-run check")
args = parser.parse_args()

sys.path.insert(0, str(APP))
os.chdir(APP)

# Isolated copies: the search saves looked-up coordinates to the database
tmp = Path(tempfile.mkdtemp(prefix="rf_compare_"))
(tmp / "data").mkdir()
shutil.copy(args.db, tmp / "data" / "user_data.db")
shutil.copy(APP / "data" / "galaxy_systems.db", tmp / "data" / "galaxy_systems.db")

import config  # noqa: E402
config_copy = tmp / "config.json"
if os.path.exists(config.CONFIG_FILE):
    shutil.copy(config.CONFIG_FILE, config_copy)
config.CONFIG_FILE = str(config_copy)

from localization import t, to_english  # noqa: E402
from ring_finder import RingFinder  # noqa: E402
from user_database import UserDatabase  # noqa: E402


class Var:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class Parent:
    def after(self, _ms, fn=None, *a):
        if fn:
            fn(*a)

    def winfo_exists(self):
        return True


_user_db = None


def make_finder():
    global _user_db
    if _user_db is None:
        _user_db = UserDatabase(str(tmp / "data" / "user_data.db"))
    rf = RingFinder.__new__(RingFinder)
    rf.parent = Parent()
    rf.app_dir = str(tmp)
    rf.user_db = _user_db
    rf.systems_data = {}
    rf.current_system_coords = None
    rf.db_ready = True
    rf._search_generation = 0
    types = {k: k for k in ['All', 'Metallic', 'Rocky', 'Icy', 'Metal Rich']}
    rf._ring_type_map = types
    rf._ring_type_rev_map = types
    rf._to_english = to_english
    rf.status_var = Var("")
    rf.prospector_panel = None
    rf._update_spansh_status = lambda status: None
    return rf


def run(ref, mineral, second=None, source="both", ring_type="All", dist=50, max_results=100,
        min_hot=1, reserve="All", unvisited=False, same_ring=False):
    """Same arguments search_hotspots passes to _search_worker, then the display filters of
    _update_results (Unvisited, Reserve, Max Results)."""
    rf = make_finder()
    rf._search_generation += 1
    reserve_display = (t('ring_finder.all_reserves') if reserve == "All"
                       else t(f'ring_finder.reserve_{reserve.lower()}'))
    stop_at_limit = not (min_hot > 1 or unvisited or reserve != "All" or second)
    captured = {}
    rf._complete_search = lambda _g, hotspots, *_a: captured.update(rows=hotspots)
    rf._reset_search_button = lambda: None
    rf._show_error = lambda msg: captured.update(error=msg)
    out = io.StringIO()
    start = time.time()
    with contextlib.redirect_stdout(out):
        rf._search_worker(ref, ring_type, mineral, True, float(dist), None, max_results, min_hot,
                          False, False, source, False, rf._search_generation, 'Any', 'Any', False,
                          stop_at_limit, False, None, additional_minerals=[second] if second else (), same_ring=same_ring,
                          reserve_filter=reserve_display)
    rows = captured.get('rows', [])
    if unvisited:
        systems = list({h.get('systemName', h.get('system', '')) for h in rows})
        visits = rf.user_db.bulk_get_visit_counts(systems) if systems else {}
        rows = [h for h in rows if visits.get(h.get('systemName', h.get('system', '')), 0) == 0]
    if reserve != "All":
        rows = [h for h in rows if h.get('reserve', '') == reserve_display]
    with contextlib.redirect_stdout(io.StringIO()):
        rows = rf._limit_results_by_unique_rings(rows, max_results)
    rings = set()
    for h in rows:
        system = h.get('systemName', h.get('system', ''))
        body = rf.user_db._normalize_body_name(h.get('bodyName', h.get('ring', '')), system)
        rings.add((system.lower(), body, h.get('source') or 'Local'))
    pages = re.findall(r"Page (\d+): Distance range [\d.]+ - ([\d.]+)", out.getvalue())
    sizes = re.findall(r"Page \d+: Got (\d+) bodies", out.getvalue())
    return dict(rows=rows, rings=rings, secs=time.time() - start, error=captured.get('error'),
                spansh_last_page=pages[-1] if pages else None,
                spansh_last_page_full=bool(sizes) and int(sizes[-1]) in (200, 500),
                no_coords="coords_not_found" in str(rf.status_var.get()) or not captured)


def ring_keys(result):
    return {(s, b) for s, b, _src in result['rings']}


def systems(result):
    return {s for s, _b, _src in result['rings']}


def label(case):
    return ", ".join(f"{k}={v}" for k, v in case.items() if k != "mineral")


def main():
    refs = args.ref or DEFAULT_REFS
    filters = ([{}, {"reserve": "Pristine"}, {"dist": 150}] if args.quick else
               [{}, {"reserve": "Pristine"}, {"min_hot": 2}, {"unvisited": True},
                {"ring_type": "Metallic"}, {"ring_type": "Metal Rich"}, {"dist": 150},
                {"ring_type": "Metal Rich", "min_hot": 2, "dist": 200}])
    problems = []
    print(f"database copy: {tmp}  (from {args.db})")
    for ref in refs:
        print(f"\n=== {ref} ===")
        results = {}
        for source in ("database", "spansh", "both"):
            for f in filters:
                for second in (None, args.second):
                    case = dict(mineral=args.mineral, source=source, **f)
                    if second:
                        case["second"] = second
                    res = run(ref, **case)
                    if res['no_coords'] and not res['rows']:
                        print(f"  {label(case):70s} no coordinates for reference system")
                        continue
                    results[json.dumps(case, sort_keys=True)] = res
                    note = ""
                    if not args.no_repeat:
                        again = run(ref, **case)
                        if again['rings'] != res['rings']:
                            note = " REPEAT DIFFERS"
                            problems.append(f"{ref}: {label(case)} returned different rings on a repeat run")
                    max_dist = max((float(h['distance']) for h in res['rows']), default=0.0)
                    wanted = float(case.get("dist", 50))
                    page = res['spansh_last_page']
                    # A full last page short of the radius means paging stopped early
                    if (source != "database" and page and res['spansh_last_page_full']
                            and float(page[1]) < wanted and len(ring_keys(res)) < 100):
                        note += f" SPANSH STOPPED AT {page[1]} LY"
                        problems.append(f"{ref}: {label(case)} Spansh stopped at {page[1]} LY of {wanted:.0f} "
                                        f"with {len(ring_keys(res))} rings")
                    print(f"  {label(case):70s} rings={len(ring_keys(res)):4d} rows={len(res['rows']):4d} "
                          f"farthest={max_dist:6.1f} {res['secs']:5.1f}s{note}{' ' + res['error'] if res['error'] else ''}",
                          flush=True)

        def get(**case):
            return results.get(json.dumps(dict(mineral=args.mineral, **case), sort_keys=True))

        for source in ("database", "spansh", "both"):
            for f in filters:
                single, combined = get(source=source, **f), get(source=source, second=args.second, **f)
                if single and combined:
                    extra = systems(combined) - systems(single)
                    # Max Results keeps only the nearest 100 rings of one mineral; the pair search
                    # reaches the whole radius, so only a list under the limit must hold every system
                    if extra and len(ring_keys(single)) < 100:
                        problems.append(f"{ref}: {source} {f} two-mineral systems missing from "
                                        f"{args.mineral} alone: {sorted(extra)[:5]}")
        for f in filters:
            local, spansh, both = get(source="database", **f), get(source="spansh", **f), get(source="both", **f)
            if not (local and spansh):
                continue
            only_local = ring_keys(local) - ring_keys(spansh)
            only_spansh = ring_keys(spansh) - ring_keys(local)
            capped = " (a list hit Max Results, so differences can be distance only)" if max(
                len(ring_keys(local)), len(ring_keys(spansh))) >= 100 else ""
            print(f"  Local vs Spansh {label(f) or 'no filters':40s} both={len(ring_keys(local) & ring_keys(spansh)):3d} "
                  f"local only={len(only_local):3d} spansh only={len(only_spansh):3d}{capped}")
            if only_local:
                print(f"     local only sample: {sorted(only_local)[:4]}")
            if both and len(ring_keys(both)) < 100:
                missing = (ring_keys(local) | ring_keys(spansh)) - ring_keys(both)
                if missing:
                    problems.append(f"{ref}: Both {f} is missing rings Local/Spansh found: {sorted(missing)[:5]}")
            # Same ring from both sources should agree on hotspot count for the searched mineral
            local_counts = {}
            for h in local['rows']:
                key = (h['systemName'].lower(), _user_db._normalize_body_name(h['bodyName'], h['systemName']))
                local_counts[key] = h.get('count')
            mismatched = []
            for h in spansh['rows']:
                system = h['systemName']
                key = (system.lower(), _user_db._normalize_body_name(h['bodyName'], system))
                if key in local_counts and local_counts[key] != h.get('count'):
                    mismatched.append((key, local_counts[key], h.get('count')))
            if mismatched:
                print(f"     hotspot count differs (local, spansh) on {len(mismatched)} rings: {mismatched[:3]}")

    print("\n=== Problems ===")
    print("\n".join(problems) if problems else "none")


if __name__ == "__main__":
    main()
