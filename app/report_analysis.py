"""Mining report analysis (ring quality, session performance, ranks, tons per asteroid, comparison).

Moved out of the old HTML report generator so the Report Details view and Best Prices share it.
Pure functions with no Tk use.
"""

import bisect
import glob
import json
import os
import re
import statistics
from collections import defaultdict

# Each mineral yields at a different natural rate, so "Excellent" means a different T/hr.
# 'hit' is the hit rate (% of prospected asteroids holding the mineral) for the ring rating.
MATERIAL_TPH_THRESHOLDS = {
    # Metallic ring (laser mining)
    'Platinum': {'excellent': 800, 'good': 600, 'fair': 400, 'hit': (55, 45, 35)},
    'Painite': {'excellent': 600, 'good': 450, 'fair': 300, 'hit': (40, 30, 22)},
    'Osmium': {'excellent': 400, 'good': 300, 'fair': 200, 'hit': (28, 22, 15)},
    'Palladium': {'excellent': 400, 'good': 300, 'fair': 200},
    'Gold': {'excellent': 350, 'good': 250, 'fair': 150},
    'Silver': {'excellent': 350, 'good': 250, 'fair': 150},
    # Icy ring (laser mining)
    'Bromellite': {'excellent': 575, 'good': 450, 'fair': 250, 'hit': (55, 45, 35)},
    'Tritium': {'excellent': 400, 'good': 300, 'fair': 200, 'hit': (45, 35, 25)},
    # Laser mined in icy rings, or core mined; core limits apply when the report found core asteroids
    'Low Temperature Diamonds': {'excellent': 400, 'good': 300, 'fair': 200, 'core_possible': True},
    # Core mining (any ring): much lower T/hr is normal
    'Void Opals': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Alexandrite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Musgravite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Monazite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Benitoite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Serendibite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Grandidierite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Rhodplumsite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
}
# Minerals not in the table above (Bertrandite, Gallite, ...)
DEFAULT_THRESHOLDS = {'excellent': 500, 'good': 350, 'fair': 200}
DEFAULT_HIT_THRESHOLDS = (40, 30, 20)
CORE_THRESHOLDS = {'excellent': 120, 'good': 90, 'fair': 60}
TYPE_11_MULTIPLIER = 1.25
# Ships whose T/hr limits get TYPE_11_MULTIPLIER (matched in the report's ship line)
MINING_SHIPS = ('type-11 prospector', 'anaconda mk ii')
ICY_MATERIALS = ('Bromellite', 'Tritium', 'Low Temperature Diamonds')
_SUMMARY_NAMES = ('total cargo collected', 'total', 'cargo collected', 'total refined')
_LEVELS = ('excellent', 'good', 'fair')

# Shorter sessions are too noisy to rank or to count as a "best" T/hr
MIN_RANK_SECONDS = 600
# Comparable sessions (same main mineral and ship) needed before T/hr is judged against your own history
HISTORY_MIN_SESSIONS = 10
# Minerals worth less than this share of the cargo without a price leave credits per hour unknown
VALUE_MIN_PRICED_SHARE = 0.9
RANK_METRICS = ('tph', 'tpa', 'tons', 'hit_rate', 'value')
# These depend on the mineral, so they are ranked against sessions with the same main mineral
PER_MINERAL_METRICS = ('tph', 'tpa', 'hit_rate')

_ABBREVIATIONS = {
    'plat': 'Platinum', 'pt': 'Platinum', 'platinum': 'Platinum',
    'osmi': 'Osmium', 'os': 'Osmium', 'osmium': 'Osmium',
    'pain': 'Painite', 'pn': 'Painite', 'painite': 'Painite',
    'pd': 'Palladium', 'pall': 'Palladium', 'palladium': 'Palladium',
    'au': 'Gold', 'gold': 'Gold', 'ag': 'Silver', 'silver': 'Silver',
    'brom': 'Bromellite', 'bromellite': 'Bromellite',
    'trit': 'Tritium', 'tritium': 'Tritium',
    'ltd': 'Low Temperature Diamonds', 'low temperature diamonds': 'Low Temperature Diamonds',
    'lowtemperaturediamonds': 'Low Temperature Diamonds',
    'vo': 'Void Opals', 'void opals': 'Void Opals', 'voidopals': 'Void Opals', 'void opal': 'Void Opals',
    'alex': 'Alexandrite', 'alexandrite': 'Alexandrite',
    'musg': 'Musgravite', 'musgravite': 'Musgravite',
    'mono': 'Monazite', 'monazite': 'Monazite',
    'beni': 'Benitoite', 'benitoite': 'Benitoite',
    'seren': 'Serendibite', 'serendibite': 'Serendibite',
    'grand': 'Grandidierite', 'grandidierite': 'Grandidierite',
    'rhod': 'Rhodplumsite', 'rhodplumsite': 'Rhodplumsite',
}


_COMPACT_NAMES = {re.sub(r'[\s.]', '', key): value for key, value in _ABBREVIATIONS.items()}
_COMPACT_NAMES['lowtempdiamonds'] = 'Low Temperature Diamonds'


def expand_material_name(name):
    if not name:
        return name
    key = str(name).strip().lower()
    return _ABBREVIATIONS.get(key) or _COMPACT_NAMES.get(re.sub(r'[\s.]', '', key), name)


def _find_perf(name, perf):
    if not perf:
        return None
    if name in perf:
        return perf[name]
    norm = name.lower().strip()
    for key, value in perf.items():
        if key.lower().strip() == norm:
            return value
    for key, value in perf.items():
        low = key.lower().strip()
        if low.startswith(norm) or norm.startswith(low) or norm in low or low in norm:
            return value
    return None


def _perf_hits(entry):
    if isinstance(entry, dict):
        for key in ('finds', 'hits', 'find_count', 'finds_count'):
            if entry.get(key) is not None:
                try:
                    return int(entry[key])
                except (TypeError, ValueError):
                    return None
    return None


def _num(value, cast=float):
    try:
        return cast(str(value).replace('%', '').replace(',', '').strip())
    except (TypeError, ValueError):
        return None


def material_tons_per_asteroid(minerals, perf, total_hits=None, hit_rate=None, asteroids=None):
    """Per mineral: tons, hits, whether hits were estimated, and tons per asteroid (highest tons first)."""
    total_tons = sum(q for q in (minerals or {}).values() if q)
    hit_rate = _num(hit_rate)
    asteroids = _num(asteroids, int)
    entries = []
    for name, tons in (minerals or {}).items():
        if tons is None:
            continue
        hits = _perf_hits(_find_perf(name, perf))
        estimated = False
        if not hits:
            if total_hits and total_tons > 0:
                hits, estimated = max(1, int(round(total_hits * (tons / total_tons)))), True
            elif hit_rate is not None and asteroids and total_tons > 0:
                est = int(round(asteroids * (hit_rate / 100.0) * (tons / total_tons)))
                if est > 0:
                    hits, estimated = est, True
        if not hits:
            hits, estimated = 1, True
        entries.append({'material': name, 'display_name': expand_material_name(name), 'tons': tons,
                        'hits': hits, 'hits_estimated': estimated, 'tpa': tons / hits})
    return sorted(entries, key=lambda e: e['tons'], reverse=True)


def total_hits(explicit=None, hit_rate=None, asteroids=None, perf=None, entries=None):
    """Asteroids that held tracked minerals: explicit count, else derived from hit rate, else summed."""
    explicit = _num(explicit, int) if explicit not in (None, '', '—') else None
    if explicit and explicit > 0:
        return explicit
    hit_rate, asteroids = _num(hit_rate), _num(asteroids, int)
    if asteroids and hit_rate and asteroids > 0 and hit_rate > 0:
        derived = int(round(asteroids * hit_rate / 100.0))
        if derived > 0:
            return derived
    summed = sum(h for h in (_perf_hits(v) for v in (perf or {}).values()) if h)
    if summed > 0:
        return summed
    summed = sum(e['hits'] for e in entries or () if e['hits'] and not e.get('hits_estimated'))
    if summed > 0:
        return summed
    return explicit


def tons_per_asteroid(total_tons, hits=None, asteroids=None, entries=None):
    """Average tons per asteroid hit; falls back to asteroids prospected. None when unknown."""
    if not total_tons or total_tons <= 0:
        return None
    if hits and hits > 0:
        return total_tons / hits
    if entries:
        tons = sum(e['tons'] for e in entries if e['tons'])
        count = sum(e['hits'] for e in entries if e['hits'])
        if tons > 0 and count > 0:
            return tons / count
    asteroids = _num(asteroids, int)
    if asteroids and asteroids > 0:
        return total_tons / asteroids
    return None


def _score(value, limits):
    """0-100: meeting Fair, Good and Excellent gives 40, 60 and 80; 1.5x Excellent gives 100."""
    anchors = [(0.0, 0.0), (limits['fair'], 40.0), (limits['good'], 60.0),
               (limits['excellent'], 80.0), (limits['excellent'] * 1.5, 100.0)]
    value = max(0.0, float(value))
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
        if value <= x1:
            return y1 if x1 <= x0 else y0 + (y1 - y0) * (value - x0) / (x1 - x0)
    return 100.0


def _rating(score):
    return 'excellent' if score >= 80 else 'good' if score >= 60 else 'fair' if score >= 40 else 'poor'


def _shares(minerals):
    """{full mineral name: share of the session's tons}, summary lines left out."""
    tons = defaultdict(float)
    for name, qty in (minerals or {}).items():
        if name and name.lower() not in _SUMMARY_NAMES and qty and qty > 0:
            tons[expand_material_name(name)] += qty
    total = sum(tons.values())
    return {name: qty / total for name, qty in tons.items()} if total > 0 else {}


def main_mineral(minerals):
    """Full name of the mineral with the most tons, or None."""
    shares = _shares(minerals)
    return max(shares, key=shares.get) if shares else None


def _is_core(name, core_found):
    info = MATERIAL_TPH_THRESHOLDS.get(name, {})
    return bool(info.get('is_core') or (info.get('core_possible') and core_found))


def _blend(shares, limits_for):
    """Limits weighted by each mineral's share of the cargo; limits_for(name) returns a dict or None."""
    blended, weight = dict.fromkeys(_LEVELS, 0.0), 0.0
    for name, share in shares.items():
        limits = limits_for(name)
        if limits:
            weight += share
            for level in _LEVELS:
                blended[level] += share * limits[level]
    return {level: value / weight for level, value in blended.items()} if weight > 0 else None


def _tph_limits(name, type_11, core_found):
    if _is_core(name, core_found):
        return dict(CORE_THRESHOLDS)
    base = MATERIAL_TPH_THRESHOLDS.get(name, DEFAULT_THRESHOLDS)
    factor = TYPE_11_MULTIPLIER if type_11 else 1.0
    return {level: base[level] * factor for level in _LEVELS}


def _tpa_limits(name, core_found):
    # Ring richness, so the same for every ship
    if _is_core(name, core_found):
        return {'excellent': 20, 'good': 15, 'fair': 10}
    if name in ICY_MATERIALS:
        # Icy ring minerals give about three quarters of the tons per asteroid of metallic ones
        return {'excellent': 18, 'good': 14, 'fair': 10}
    return {'excellent': 25, 'good': 19, 'fair': 12}


def _hit_limits(name, core_found):
    if _is_core(name, core_found):
        return None
    return dict(zip(_LEVELS, MATERIAL_TPH_THRESHOLDS.get(name, {}).get('hit', DEFAULT_HIT_THRESHOLDS)))


def _session_kind(minerals, ship_name, core_asteroids):
    shares = _shares(minerals)
    core_found = (_num(core_asteroids, int) or 0) > 0
    core = sum(share for name, share in shares.items() if _is_core(name, core_found)) >= 0.5
    ship = (ship_name or '').lower()
    type_11 = any(name in ship for name in MINING_SHIPS)
    return shares, core_found, core, type_11


def history_limits(tph_values):
    """T/hr limits from your own comparable sessions: Fair, Good and Excellent at your 10th, 40th and
    75th percentile, so only your weakest tenth rate Poor. None with fewer than HISTORY_MIN_SESSIONS."""
    values = sorted(v for v in tph_values if v and v > 0)
    if len(values) < HISTORY_MIN_SESSIONS:
        return None
    cuts = statistics.quantiles(values, n=20, method='inclusive')
    return {'excellent': cuts[14], 'good': cuts[7], 'fair': cuts[1]}


def session_performance(tph, minerals, seconds, ship_name='', core_asteroids=0, history=None):
    """How well the session went, from T/hr.

    Judged against your own comparable sessions (history: their T/hr values) once there are enough,
    otherwise against the mineral table blended by each mineral's share of the cargo.
    Returns dict: rating, score, primary, thresholds, basis ('history'/'table'), count, type_11, core, short.
    None when there's no duration or no tons.
    """
    if not seconds or not tph or tph <= 0:
        return None
    shares, core_found, core, type_11 = _session_kind(minerals, ship_name, core_asteroids)
    own = history_limits(history or ())
    limits = own or _blend(shares, lambda name: _tph_limits(name, type_11, core_found)) or dict(DEFAULT_THRESHOLDS)
    score = round(_score(tph, limits))
    return {'rating': _rating(score), 'score': score, 'primary': main_mineral(minerals), 'thresholds': limits,
            'basis': 'history' if own else 'table', 'count': len([v for v in history or () if v and v > 0]),
            'type_11': type_11 and not core and not own, 'core': core and not own,
            'short': seconds < MIN_RANK_SECONDS}


def ring_quality(tpa, hit_rate, minerals, ship_name='', core_asteroids=0):
    """How rich the ring was: tons per asteroid (70%) and hit rate (30%), limits blended by cargo share.

    Uses whichever of the two is known. Returns dict: rating, score, primary, tpa_thresholds,
    hit_thresholds, core. None when neither is known.
    """
    shares, core_found, core, _mining_ship = _session_kind(minerals, ship_name, core_asteroids)
    if not shares:
        return None
    tpa_t = _blend(shares, lambda name: _tpa_limits(name, core_found))
    # Hit rate says little about core mining, so it only counts when most of the cargo was laser mined
    hit_t = None if core else _blend(shares, lambda name: _hit_limits(name, core_found))
    parts = []
    if tpa and tpa > 0 and tpa_t:
        parts.append((0.7, _score(tpa, tpa_t)))
    hit_rate = _num(hit_rate)
    if hit_rate and hit_rate > 0 and hit_t:
        parts.append((0.3, _score(hit_rate, hit_t)))
    if not parts:
        return None
    score = round(sum(w * s for w, s in parts) / sum(w for w, _s in parts))
    return {'rating': _rating(score), 'score': score, 'primary': main_mineral(minerals),
            'tpa_thresholds': tpa_t, 'hit_thresholds': hit_t if hit_rate else None, 'core': core}


def prospector_efficiency(asteroids, limpets):
    asteroids, limpets = _num(asteroids, int), _num(limpets, int)
    if asteroids and limpets and limpets > 0:
        return asteroids / limpets * 100.0
    return None


def duration_seconds(text):
    """Seconds from 'h:mm:ss' or 'mm:ss'; 0 when it can't be read."""
    try:
        parts = [int(float(p)) for p in str(text or '').strip().split(':')]
    except ValueError:
        return 0
    if not parts or len(parts) > 3:
        return 0
    while len(parts) < 3:
        parts.insert(0, 0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


_PAIR_RE = re.compile(r'([^:;,]+?):\s*([\d.]+)\s*t')


def minerals_from_breakdown(text):
    """{mineral: tons} from the index's 'Platinum: 205.0t, Osmium: 72.0t' column."""
    minerals = {}
    for name, tons in _PAIR_RE.findall(text or ''):
        try:
            minerals[name.strip()] = minerals.get(name.strip(), 0.0) + float(tons)
        except ValueError:
            pass
    return minerals


def market_price(entry, scope):
    """Market price for 'galaxy' or 'near'; saves from before both were kept only have 'market'."""
    if 'galaxy' in entry or 'near' in entry:
        return entry.get(scope)
    return entry.get('market')


def effective_prices(stored, scope='galaxy'):
    """{mineral: price per ton}: your own price when set, otherwise the market price for scope."""
    prices = {}
    for name, entry in (stored or {}).items():
        if isinstance(entry, dict):
            price = entry.get('user') or market_price(entry, scope)
            if price and price > 0:
                prices[expand_material_name(name)] = price
    return prices


def value_per_hour(minerals, seconds, prices):
    """Estimated credits per hour at the given prices; None when too much of the cargo has no price."""
    hours = seconds / 3600.0 if seconds else 0.0
    shares = _shares(minerals)
    total = sum(q for n, q in (minerals or {}).items() if n and n.lower() not in _SUMMARY_NAMES and q and q > 0)
    if hours <= 0 or not shares or not prices:
        return None
    priced = sum(share for name, share in shares.items() if prices.get(name))
    if priced < VALUE_MIN_PRICED_SHARE:
        return None
    return sum(share * total * prices.get(name, 0) for name, share in shares.items()) / hours


def row_metrics(row, prices=None, ship=''):
    """Figures used for ranking and comparison, from one sessions index row."""
    seconds = duration_seconds(row.get('elapsed'))
    minerals = minerals_from_breakdown(row.get('materials_breakdown'))
    tons = _num(row.get('total_tons'))
    if tons is None:
        tons = sum(minerals.values())
    tph = _num(row.get('overall_tph'))
    if not tph and seconds and tons:
        tph = tons / (seconds / 3600.0)
    hit_rate = _num(row.get('hit_rate_percent'))
    hits = total_hits(None, hit_rate, row.get('asteroids_prospected'))
    return {
        'timestamp': row.get('timestamp_utc'), 'seconds': seconds, 'short': seconds < MIN_RANK_SECONDS,
        'tons': tons, 'tph': tph, 'hit_rate': hit_rate,
        'hits': hits, 'tpa': tons_per_asteroid(tons, hits),
        'primary': main_mineral(minerals), 'ship': ship or '',
        'value': value_per_hour(minerals, seconds, prices) if prices else None,
    }


def comparable_tph(metrics, primary, ship, exclude=None):
    """T/hr of your other full-length sessions with the same main mineral and ship."""
    if not primary or not ship:
        return []
    return [m['tph'] for m in metrics if m['timestamp'] != exclude and not m['short'] and m['tph']
            and m['primary'] == primary and m['ship'] == ship]


def session_ranks(metrics, metric, per_mineral=True):
    """{timestamp: (rank, count)} for one of RANK_METRICS. Sessions under MIN_RANK_SECONDS and those
    without the figure get no rank; with per_mineral, PER_MINERAL_METRICS rank against the same main
    mineral only."""
    groups = defaultdict(list)
    for m in metrics:
        value = m.get(metric)
        if m['short'] or value is None or value <= 0 or not m['timestamp']:
            continue
        groups[m['primary'] if per_mineral and metric in PER_MINERAL_METRICS else None].append((m['timestamp'], value))
    ranks = {}
    for items in groups.values():
        ascending = sorted(v for _ts, v in items)
        for ts, value in items:
            ranks[ts] = (1 + len(ascending) - bisect.bisect_right(ascending, value), len(ascending))
    return ranks


def session_comparison(timestamp, metrics):
    """This session against your other full-length sessions: tons vs average and T/hr vs best.

    None when there is nothing to compare with.
    """
    current = next((m for m in metrics if m['timestamp'] == timestamp), None)
    if current is None or current['tons'] is None:
        return None
    others = [m for m in metrics if m is not current and not m['short'] and m['tons'] is not None]
    if not others:
        return None
    average = sum(m['tons'] for m in others) / len(others)
    tph = current['tph'] or 0.0
    best_tph = max((m['tph'] or 0.0 for m in others), default=0.0)
    if not current['short']:
        best_tph = max(best_tph, tph)
    return {
        'vs_average': ((current['tons'] - average) / average * 100.0) if average > 0 else None,
        'average_tons': average,
        'of_best_tph': (tph / best_tph * 100.0) if best_tph > 0 and tph > 0 else None,
        'best_tph': best_tph,
        'count': len(others),
    }


def core_asteroids_from_report(content):
    m = re.search(r'Core Asteroids Found:\s*(\d+)', content or '')
    return int(m[1]) if m else 0


def find_session_graphs(graphs_dir, session_prefix):
    """{'timeline', 'comparison', 'distribution': path} for this session's saved graphs (missing keys if none).

    session_prefix is Session_<YYYY-MM-DD_HH-MM-SS>_<System>_<Body> as the graph saver builds it.
    """
    found = {}
    mappings = {}
    try:
        with open(os.path.join(graphs_dir, "graph_mappings.json"), 'r', encoding='utf-8') as f:
            mappings = json.load(f)
    except (OSError, ValueError):
        pass
    entry = mappings.get(session_prefix)
    if entry is None:
        parts = session_prefix.split('_')
        if len(parts) >= 4:
            minute = (parts[1], parts[2].split('-')[:2], parts[3:])
            for key, value in mappings.items():
                other = key.split('_')
                if len(other) >= 4 and (other[1], other[2].split('-')[:2], other[3:]) == minute:
                    entry = value
                    break
    for key, field, suffix in (('timeline', 'timeline_graph', 'Timeline'), ('comparison', 'comparison_graph', 'Comparison'),
                               ('distribution', 'distribution_graph', 'Distribution')):
        name = (entry or {}).get(field) if isinstance(entry, dict) else None
        path = os.path.join(graphs_dir, name) if name else None
        if not path or not os.path.exists(path):
            parts = session_prefix.split('_', 3)
            path = None
            if len(parts) == 4:
                hour_min = '-'.join(parts[2].split('-')[:2])
                pattern = f"Session_{parts[1]}_{hour_min}-??_{glob.escape(parts[3])}_{suffix}.png"
                matches = sorted(glob.glob(os.path.join(graphs_dir, pattern)))
                path = matches[0] if matches else None
        if path:
            found[key] = path
    return found
