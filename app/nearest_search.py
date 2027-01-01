# -*- coding: utf-8 -*-
"""
Nearest known hotspots of one mineral: search order, merging and the result list.
No Tk, speech, overlay or VoiceAttack code.
"""
import math

from ring_finder_search import translate_reserve_level

NEAREST_COUNT = 3
NEAREST_MAX_DISTANCE = 200.0  # the largest distance the Hotspots tab offers
SPANSH_TIMEOUT_SECS = 10  # Spansh normally answers within a second, and a spoken reply waits on it
# Metal Rich rings have Platinum hotspots too, but yield too little to be worth the trip
RING_TYPE_FOR_MINERAL = {'Platinum': 'Metallic'}
NEAREST_RESERVE = 'Pristine'  # the only reserve level worth a trip
UNKNOWN_VALUES = (None, '', '-', 'No data', 'Unknown')  # of a row's reserve or ring_type


def find_nearest(finder, mineral: str, system: str, count: int = NEAREST_COUNT, is_cancelled=None, coords=None):
    """Nearest known Pristine rings with a hotspot of mineral: one per system, nearest first.

    finder is the RingFinder, for its local and Spansh searches; mineral is the English
    name the hotspot database uses. coords is the position of system, looked up when left
    out. Blocks, so call it from a worker thread.

    Returns (rows, local_only). local_only means Spansh failed and was left out.
    """
    ring_type = RING_TYPE_FOR_MINERAL.get(mineral, 'All')
    local = _within_range(finder._search_user_database_first(
        system, ring_type, mineral, NEAREST_MAX_DISTANCE, is_cancelled=is_cancelled,
        reference_coords=coords, ignore_search_filters=True))

    limit = NEAREST_MAX_DISTANCE
    nearest_local = _one_ring_per_system(_pristine(local))
    if len(nearest_local) >= count:
        # Spansh only has to beat the last local result. Rounded up past it: local
        # distances carry one decimal, and a tie must not be cut off.
        limit = min(limit, math.floor(float(nearest_local[count - 1]['distance'])) + 1)

    failures = []
    # Results are sorted by distance and one page holds hundreds of systems, so stop there
    spansh = finder._search_spansh_with_filters(
        system, ring_type, mineral, limit, count, coords, is_cancelled=is_cancelled,
        stop_at_limit=True, on_error=failures.append, timeout=SPANSH_TIMEOUT_SECS, reserve_level=NEAREST_RESERVE)
    if failures:
        return nearest_local[:count], True

    # Filtered after merging: Spansh fills in reserve levels the local rows lack
    rings = _pristine(_merge_rings(finder, local, _within_range(spansh)))
    return _one_ring_per_system(rings)[:count], False


def _within_range(rows):
    return [row for row in rows if float(row['distance']) <= NEAREST_MAX_DISTANCE]


def _pristine(rows):
    reserve = translate_reserve_level(NEAREST_RESERVE)  # rows hold the translated level
    return [row for row in rows if row.get('reserve') == reserve]


def _merge_rings(finder, local, spansh):
    """One row per ring. The local row wins; Spansh fills in a missing reserve level or ring type."""
    rings = {}
    for row in local + spansh:
        system = row['systemName']
        # Spansh ring names include the system name, local ones mostly don't
        key = (system.lower(), finder.user_db._normalize_body_name(row['bodyName'], system))
        kept = rings.setdefault(key, row)
        missing = {field: row[field] for field in ('reserve', 'ring_type')
                   if kept.get(field) in UNKNOWN_VALUES and row.get(field) not in UNKNOWN_VALUES}
        if missing:
            rings[key] = {**kept, **missing}
    return list(rings.values())


def _one_ring_per_system(rows):
    """The ring with the most hotspots in each system (then the shortest flight), nearest first."""
    def preference(row):
        return -row['count'], float(row.get('ls_distance') or math.inf)

    best = {}
    for row in rows:
        key = row['systemName'].lower()
        if key not in best or preference(row) < preference(best[key]):
            best[key] = row
    return sorted(best.values(), key=lambda row: (float(row['distance']), row['systemName'].lower()))


class NearestResults:
    """The list the option numbers refer to. Only the newest search may fill it.

    Use from the UI thread only.
    """

    def __init__(self):
        self.number = 0
        self.searching = False
        self.rows = []
        self.local_only = False

    def start(self) -> int:
        """Clear the old list and return the new search's number."""
        self.number += 1
        self.searching = True
        self.rows = []
        self.local_only = False
        return self.number

    def is_newest(self, number: int) -> bool:
        return number == self.number

    def finish(self, number: int, rows, local_only: bool) -> bool:
        """Store a finished search. False means a newer one has started: show nothing."""
        if not self.is_newest(number):
            return False
        self.searching = False
        self.rows = list(rows)
        self.local_only = local_only
        return True

    def option(self, option: int):
        """(row, None), or (None, 'searching' | 'no_results' | 'not_listed')."""
        if self.searching:
            return None, 'searching'
        if not self.rows:
            return None, 'no_results'
        if not 1 <= option <= len(self.rows):
            return None, 'not_listed'
        return self.rows[option - 1], None
