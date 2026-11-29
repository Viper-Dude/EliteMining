"""Mining report analysis (ring rating, tons per asteroid, session comparison).

Moved out of the old HTML report generator so the Report Details view and Best Prices share it.
Pure functions with no Tk use.
"""

import glob
import json
import os
import re

# Each mineral yields at a different natural rate, so "Excellent" means a different T/hr.
MATERIAL_TPH_THRESHOLDS = {
    # Metallic ring (laser mining)
    'Platinum': {'excellent': 800, 'good': 600, 'fair': 400},
    'Painite': {'excellent': 600, 'good': 450, 'fair': 300},
    'Osmium': {'excellent': 400, 'good': 300, 'fair': 200},
    'Palladium': {'excellent': 400, 'good': 300, 'fair': 200},
    'Gold': {'excellent': 350, 'good': 250, 'fair': 150},
    'Silver': {'excellent': 350, 'good': 250, 'fair': 150},
    # Icy ring (laser mining)
    'Bromellite': {'excellent': 500, 'good': 350, 'fair': 200},
    'Tritium': {'excellent': 400, 'good': 300, 'fair': 200},
    # Core mining (any ring): much lower T/hr is normal
    'Void Opals': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Low Temperature Diamonds': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Alexandrite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Musgravite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Monazite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Benitoite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Serendibite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Grandidierite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
    'Rhodplumsite': {'excellent': 120, 'good': 90, 'fair': 60, 'is_core': True},
}
DEFAULT_THRESHOLDS = {'excellent': 800, 'good': 600, 'fair': 400}
CORE_THRESHOLDS = {'excellent': 120, 'good': 90, 'fair': 60}
TYPE_11_MULTIPLIER = 1.25
ICY_MATERIALS = ('Bromellite', 'Tritium', 'Low Temperature Diamonds')
_SUMMARY_NAMES = ('total cargo collected', 'total', 'cargo collected', 'total refined')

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
    'vo': 'Void Opals', 'void opals': 'Void Opals', 'voidopals': 'Void Opals',
    'alex': 'Alexandrite', 'alexandrite': 'Alexandrite',
    'musg': 'Musgravite', 'musgravite': 'Musgravite',
    'mono': 'Monazite', 'monazite': 'Monazite',
    'beni': 'Benitoite', 'benitoite': 'Benitoite',
    'seren': 'Serendibite', 'serendibite': 'Serendibite',
    'grand': 'Grandidierite', 'grandidierite': 'Grandidierite',
    'rhod': 'Rhodplumsite', 'rhodplumsite': 'Rhodplumsite',
}


def expand_material_name(name):
    if not name:
        return name
    return _ABBREVIATIONS.get(str(name).strip().lower(), name)


def primary_material(minerals, seconds):
    """(mineral with the highest T/hr, its thresholds, is core mineral)."""
    hours = seconds / 3600.0 if seconds else 0.0
    rates = {}
    for name, tons in (minerals or {}).items():
        if name.lower() in _SUMMARY_NAMES or not tons or tons <= 0 or hours <= 0:
            continue
        rates[expand_material_name(name)] = tons / hours
    if not rates:
        return None, DEFAULT_THRESHOLDS, False
    best = max(rates, key=rates.get)
    thresholds = MATERIAL_TPH_THRESHOLDS.get(best, DEFAULT_THRESHOLDS)
    return best, thresholds, bool(thresholds.get('is_core'))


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


def ring_quality(tph, tpa, minerals, seconds, ship_name='', core_asteroids=0, asteroids=0):
    """Ring rating from T/hr (70 points) and tons per asteroid (30 points), adjusted for the main mineral.

    Returns dict: rating (excellent/good/fair/poor), score, primary, tph_thresholds, tpa_thresholds,
    type_11, core. None when there's no duration or no tons.
    """
    if not seconds or not tph or tph <= 0:
        return None
    primary, base, is_core_material = primary_material(minerals, seconds)
    type_11 = 'type-11 prospector' in (ship_name or '').lower()
    asteroids = _num(asteroids, int) or 0
    core_asteroids = _num(core_asteroids, int) or 0
    core = is_core_material or (asteroids > 0 and core_asteroids / asteroids > 0.3)
    if core:
        tph_t = dict(CORE_THRESHOLDS)
    elif type_11:
        tph_t = {k: base[k] * TYPE_11_MULTIPLIER for k in ('excellent', 'good', 'fair')}
    else:
        tph_t = {k: base[k] for k in ('excellent', 'good', 'fair')}
    if type_11 and not core:
        tpa_t = ({'excellent': 18, 'good': 14, 'fair': 10} if primary in ICY_MATERIALS
                 else {'excellent': 25, 'good': 19, 'fair': 12})
    elif primary in ICY_MATERIALS and not core:
        # Icy ring minerals give about half the tons per asteroid of metallic ones
        tpa_t = {'excellent': 15, 'good': 11, 'fair': 8}
    else:
        tpa_t = {'excellent': 20, 'good': 15, 'fair': 10}
    score = (70 if tph >= tph_t['excellent'] else 50 if tph >= tph_t['good']
             else 30 if tph >= tph_t['fair'] else 10)
    tpa = tpa or 0.0
    score += (30 if tpa >= tpa_t['excellent'] else 20 if tpa >= tpa_t['good']
              else 10 if tpa >= tpa_t['fair'] else 5)
    rating = 'excellent' if score >= 85 else 'good' if score >= 65 else 'fair' if score >= 45 else 'poor'
    return {'rating': rating, 'score': score, 'primary': primary, 'tph_thresholds': tph_t,
            'tpa_thresholds': tpa_t, 'type_11': type_11 and not core, 'core': core}


def prospector_efficiency(asteroids, limpets):
    asteroids, limpets = _num(asteroids, int), _num(limpets, int)
    if asteroids and limpets and limpets > 0:
        return asteroids / limpets * 100.0
    return None


def session_comparison(timestamp, rows):
    """This session against all saved sessions: tonnage vs average, T/hr vs best, rank by tonnage.

    None when there are fewer than two sessions.
    """
    sessions = []
    for row in rows:
        tons, tph = _num(row.get('total_tons')), _num(row.get('overall_tph'))
        if tons is not None:
            sessions.append((row.get('timestamp_utc'), tons, tph or 0.0))
    current = next((s for s in sessions if s[0] == timestamp), None)
    if current is None or len(sessions) < 2:
        return None
    average = sum(s[1] for s in sessions) / len(sessions)
    best_tph = max(s[2] for s in sessions)
    return {
        'vs_average': ((current[1] - average) / average * 100.0) if average > 0 else None,
        'average_tons': average,
        'of_best_tph': (current[2] / best_tph * 100.0) if best_tph > 0 and current[2] > 0 else None,
        'best_tph': best_tph,
        'rank': 1 + sum(1 for s in sessions if s[1] > current[1]),
        'count': len(sessions),
    }


def core_asteroids_from_report(content):
    m = re.search(r'Core Asteroids Found:\s*(\d+)', content or '')
    return int(m[1]) if m else 0


def find_session_graphs(graphs_dir, session_prefix):
    """{'timeline': path, 'comparison': path} for this session's saved graphs (missing keys if none).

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
    for key, field, suffix in (('timeline', 'timeline_graph', 'Timeline'), ('comparison', 'comparison_graph', 'Comparison')):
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
