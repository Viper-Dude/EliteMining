"""Per-ring respawn timers for your own mining: laser-mined asteroids and cracked cores.

The journal gives asteroids no ID, so asteroids are tracked per ring: all asteroids you laser-mined
there respawn a set time after your last refined fragment (you must drop in again to see them).
Cracked cores respawn a set number of days after each AsteroidCracked event.
"""

import json
import logging
import os
import threading
from datetime import datetime, timedelta, timezone

log = logging.getLogger("EliteMining")

DEFAULT_ROCK_HOURS = 3.0
DEFAULT_CORE_DAYS = 6
ROCK_HOURS_RANGE = (0.5, 24.0)
CORE_DAYS_RANGE = (1, 30)
# A respawned-asteroids notice stays this long, so the player sees the timer finished
ROCKS_READY_SECONDS = 10 * 60
# Refined tons this soon after a cracked core are its chunks, not laser mining
CORE_CHUNK_SECONDS = 5 * 60
# Fragments older than the longest asteroid timer can't matter any more
_FRAGMENT_KEEP = timedelta(hours=25)

# Events that can change what the Session tab's refill label shows
REFILL_LABEL_EVENTS = frozenset(('MiningRefined', 'AsteroidCracked', 'SupercruiseExit', 'SupercruiseEntry',
                                 'FSDJump', 'CarrierJump', 'Location', 'Docked', 'Undocked'))
_HISTORY_EVENTS = ('"AsteroidCracked"', '"MiningRefined"', '"SupercruiseExit"', '"SupercruiseEntry"',
                   '"FSDJump"', '"CarrierJump"', '"Location"', '"Docked"')


def parse_time(value):
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def refill_settings(cfg):
    """(rock hours, core days) from config, clamped to the allowed ranges."""
    def num(key, default, lo, hi):
        try:
            value = float(cfg.get(key, default))
        except (TypeError, ValueError):
            value = default
        return max(lo, min(hi, value))
    return (num('refill_rock_hours', DEFAULT_ROCK_HOURS, *ROCK_HOURS_RANGE),
            num('refill_core_days', DEFAULT_CORE_DAYS, *CORE_DAYS_RANGE))


class RingRefillTracker:
    def __init__(self):
        self._lock = threading.Lock()
        self._fragments = {}  # ring -> set of datetimes a ton was refined
        self._cracks = {}  # ring -> set of datetimes a core was cracked

    def add_fragment(self, ring, when):
        if not ring or when is None:
            return
        with self._lock:
            fragments = self._fragments.setdefault(ring, set())
            fragments.add(when)
            newest = max(fragments)
            fragments.difference_update([f for f in fragments if newest - f > _FRAGMENT_KEEP])

    def _last_laser_fragment(self, ring):
        """Newest refined ton in a ring that wasn't a chunk from a core you had just cracked."""
        cracks = self._cracks.get(ring, ())
        for when in sorted(self._fragments.get(ring, ()), reverse=True):
            if not any(0 <= (when - c).total_seconds() <= CORE_CHUNK_SECONDS for c in cracks):
                return when
        return None

    def add_crack(self, ring, when):
        if not ring or when is None:
            return
        with self._lock:
            self._cracks.setdefault(ring, set()).add(when)

    def add_event(self, evt, current_ring):
        """Record one journal event; current_ring is the ring you are in (MiningRefined names none)."""
        ev = evt.get('event')
        if ev == 'MiningRefined':
            self.add_fragment(current_ring, parse_time(evt.get('timestamp')))
        elif ev == 'AsteroidCracked':
            self.add_crack(evt.get('Body') or current_ring, parse_time(evt.get('timestamp')))

    def rings_in_system(self, system):
        """Rings of a system you mined in, most recently active first."""
        if not system:
            return []
        prefix = system.lower() + ' '
        with self._lock:
            latest = {}
            for ring, fragments in self._fragments.items():
                if fragments:
                    latest[ring] = max(fragments)
            for ring, cracks in self._cracks.items():
                if cracks:
                    latest[ring] = max(latest.get(ring, max(cracks)), max(cracks))
        return sorted((r for r in latest if r.lower().startswith(prefix)), key=lambda r: latest[r], reverse=True)

    def status(self, ring, now, rock_hours, core_days):
        """{'rocks_left', 'rocks_ready', 'cores', 'next_core_left'} for a ring; None when nothing is running."""
        if not ring:
            return None
        with self._lock:
            last = self._last_laser_fragment(ring)
            cracks = sorted(self._cracks.get(ring, ()))
        rocks_left = rocks_ready = None
        if last is not None:
            left = (last + timedelta(hours=rock_hours) - now).total_seconds()
            if left > 0:
                rocks_left = left
            elif -left <= ROCKS_READY_SECONDS:
                rocks_ready = True
        waiting = [(c + timedelta(days=core_days) - now).total_seconds() for c in cracks]
        waiting = [w for w in waiting if w > 0]
        if rocks_left is None and not rocks_ready and not waiting:
            return None
        return {'rocks_left': rocks_left, 'rocks_ready': bool(rocks_ready),
                'cores': len(waiting), 'next_core_left': min(waiting) if waiting else None}

    def load_history(self, journal_dir, days, now=None):
        """Replay recent journals; safe to repeat, since events are stored by timestamp."""
        if not journal_dir or not os.path.isdir(journal_dir):
            return
        now = now or datetime.now(timezone.utc)
        since = now - timedelta(days=days, hours=1)
        try:
            names = sorted(f for f in os.listdir(journal_dir) if f.startswith('Journal.') and f.endswith('.log'))
        except OSError as e:
            log.warning(f"[REFILL] Could not list journals: {e}")
            return
        ring = None
        for name in names:
            path = os.path.join(journal_dir, name)
            try:
                if datetime.fromtimestamp(os.path.getmtime(path), timezone.utc) < since:
                    continue
                with open(path, encoding='utf-8', errors='ignore') as fh:
                    for line in fh:
                        if not any(key in line for key in _HISTORY_EVENTS):
                            continue
                        try:
                            evt = json.loads(line)
                        except ValueError:
                            continue
                        ev = evt.get('event')
                        if ev in ('SupercruiseExit', 'Location'):
                            ring = evt.get('Body') if evt.get('BodyType') == 'PlanetaryRing' else None
                        elif ev in ('SupercruiseEntry', 'FSDJump', 'CarrierJump', 'Docked'):
                            ring = None
                        else:
                            when = parse_time(evt.get('timestamp'))
                            if when is not None and when >= since:
                                self.add_event(evt, ring)
            except OSError as e:
                log.warning(f"[REFILL] Could not read {name}: {e}")
