"""Commander figures from the journals and personal records from the saved reports (no UI).

Career figures come from the game's own login events. The game counts returning to the main
menu as a login, so "previous login" means the first login of an earlier game start that is at
least MIN_PLAYED_SECONDS of play time back; otherwise a relog would leave nothing to compare.
"""
import json
import os
import re
from bisect import bisect_left, bisect_right

import asteroid_log
import report_analysis as ra
from journal_reader import read_complete_journal_lines
from localization import t

MIN_PLAYED_SECONDS = 600
MIN_RECORD_HITS = 10
ELITE = 8
_ROMAN = ('I', 'II', 'III', 'IV', 'V')
CAREER_RANKS = ('Combat', 'Trade', 'Explore', 'Soldier', 'Exobiologist', 'CQC')
NAVY_RANKS = ('Federation', 'Empire')
REPUTATIONS = ('Federation', 'Empire', 'Alliance', 'Independent')
RECORD_KEYS = ('haul', 'tph', 'value', 'tpa', 'longest', 'cores')
EVENTS = frozenset({'Commander', 'LoadGame', 'Rank', 'Progress', 'Reputation', 'Statistics', 'Promotion'})
# Written for the commander's own Fleet Carrier at every login
_CARRIER_EVENTS = frozenset({'CarrierLocation', 'CarrierStats'})
_CRACKED = re.compile(rb'"timestamp":\s*"([^"]+)",\s*"event":\s*"AsteroidCracked"')
_PART = re.compile(r'\.(\d+)\.log$', re.IGNORECASE)


# ---------- journals ----------
def game_starts(files):
    """Journal files grouped per game start, oldest first; a long game continues in part 2, 3, ..."""
    runs = []
    for path in files:
        match = _PART.search(str(path))
        if runs and match and int(match.group(1)) > 1:
            runs[-1].append(path)
        else:
            runs.append([path])
    return runs


def read_logins(paths):
    """Logins of one game start, oldest first, each with the login events that followed it."""
    logins = []
    current = None

    def login(event, name):
        entry = {'fid': event.get('FID'), 'name': name, 'time': event.get('timestamp'), 'promotions': []}
        logins.append(entry)
        return entry

    for path in paths:
        try:
            lines, _offset = read_complete_journal_lines(path, 0)
        except OSError:
            continue
        for line in lines:
            event_name = asteroid_log._event_name(line)
            if event_name not in EVENTS and event_name not in _CARRIER_EVENTS:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = event['event']
            if kind == 'Commander':
                current = login(event, event.get('Name'))
            elif kind == 'LoadGame':
                if current is None or 'credits' in current:
                    current = login(event, event.get('Commander'))
                current['credits'] = event.get('Credits')
            elif current is None:
                continue
            elif kind in _CARRIER_EVENTS:
                if event.get('CarrierType', 'FleetCarrier') == 'FleetCarrier':
                    current.setdefault('carriers', set()).add(event.get('CarrierID'))
            elif kind == 'Promotion':
                current['promotions'].append(event)
            else:
                current[kind] = event
    return logins


def _time_played(statistics):
    return (statistics.get('Exploration') or {}).get('Time_Played') or 0


def load_career(folder, fid=None):
    """Latest login figures and the login to compare them with, for fid or the last commander logged in.

    None without any login. ranks is {rank: (level, progress %)}; progress is None after a promotion,
    because the game only reports it at the next login.
    """
    if not folder or not os.path.isdir(folder):
        return None
    career = None
    promoted = {}
    for paths in reversed(game_starts(asteroid_log.journal_files(folder))):
        logins = read_logins(paths)
        if fid is None:
            fid = next((entry['fid'] for entry in reversed(logins) if entry['fid']), None)
        logins = [entry for entry in logins if entry['fid'] and entry['fid'] == fid]
        if not logins:
            continue
        if career is None:
            career = {'fid': fid, 'name': None, 'credits': None, 'credits_time': None, 'ranks': {},
                      'reputation': None, 'statistics': None, 'statistics_time': None,
                      'previous': None, 'previous_time': None,
                      # Only the newest game start, so a sold carrier drops out
                      'carriers': set().union(*(entry.get('carriers', ()) for entry in logins))}
        elif career['statistics']:
            earlier = next((entry for entry in logins if 'Statistics' in entry), None)
            if earlier and (_time_played(career['statistics']) - _time_played(earlier['Statistics'])
                            >= MIN_PLAYED_SECONDS):
                career['previous'] = earlier['Statistics']
                career['previous_time'] = earlier['time']
        for entry in reversed(logins):
            career['name'] = career['name'] or entry['name']
            if career['credits'] is None and entry.get('credits') is not None:
                career['credits'], career['credits_time'] = entry['credits'], entry['time']
            if not career['ranks']:
                for event in reversed(entry['promotions']):
                    for key in CAREER_RANKS + NAVY_RANKS:
                        if key in event:
                            promoted.setdefault(key, event[key])
                if 'Rank' in entry:
                    career['ranks'] = _ranks(entry['Rank'], entry.get('Progress') or {}, promoted)
            if career['reputation'] is None and 'Reputation' in entry:
                career['reputation'] = {key: entry['Reputation'].get(key) for key in REPUTATIONS}
            if career['statistics'] is None and 'Statistics' in entry:
                career['statistics'], career['statistics_time'] = entry['Statistics'], entry['time']
        if career['previous']:
            break
    return career


def total_with_carrier(career, carrier):
    """Credits plus the carrier's balance; None unless the saved carrier belongs to this commander."""
    if (not career or career['credits'] is None or not carrier or carrier.get('balance') is None
            or carrier.get('carrier_id') not in career['carriers']):
        return None
    return career['credits'] + carrier['balance']


def _ranks(rank, progress, promoted):
    ranks = {}
    for key in CAREER_RANKS + NAVY_RANKS:
        level = promoted.get(key, rank.get(key))
        if level is not None:
            ranks[key] = (level, progress.get(key) if level == rank.get(key) else None)
    return ranks


def rank_name(key, level, navy=False):
    if navy:
        return t(f'commander.navy_{key.lower()}_{level}') if 0 <= level <= 14 else str(level)
    if level > ELITE:
        number = level - ELITE
        return t('commander.rank_elite') + ' ' + (_ROMAN[number - 1] if number <= len(_ROMAN) else str(number))
    return t('commander.rank_elite') if level == ELITE else t(f'commander.rank_{key.lower()}_{level}')


def reputation_level(value):
    """The game's level for a reputation of -100 to 100, as a localization key suffix."""
    for limit, level in ((-90, 'hostile'), (-35, 'unfriendly'), (4, 'neutral'), (35, 'cordial'), (90, 'friendly')):
        if value < limit:
            return level
    return 'allied'


# ---------- career figures ----------
# (section, ((row, kind, show change, ((Statistics group, field), ...)), ...)); several fields are added up
SECTIONS = (
    ('mining', (
        ('mining_profit', 'credits', True, (('Mining', 'Mining_Profits'),)),
        ('mining_tons', 'tons', True, (('Mining', 'Quantity_Mined'),)),
        ('mining_materials', 'count', True, (('Mining', 'Materials_Collected'),)))),
    ('trading', (
        ('trading_profit', 'credits', True, (('Trading', 'Market_Profits'),)),
        ('trading_tons', 'tons', True, (('Trading', 'Resources_Traded'),)),
        ('trading_largest', 'credits', False, (('Trading', 'Highest_Single_Transaction'),)))),
    ('exploration', (
        ('exploration_systems', 'count', True, (('Exploration', 'Systems_Visited'),)),
        ('exploration_distance', 'distance', True, (('Exploration', 'Total_Hyperspace_Distance'),)),
        ('exploration_profit', 'credits', True, (('Exploration', 'Exploration_Profits'),)))),
    ('combat', (
        ('combat_bounties', 'count', True, (('Combat', 'Bounties_Claimed'),)),
        ('combat_profit', 'credits', True, (('Combat', 'Bounty_Hunting_Profit'),)),
        ('combat_largest', 'credits', False, (('Combat', 'Highest_Single_Reward'),)))),
    ('ships', (
        ('ships_owned', 'count', True, (('Bank_Account', 'Owned_Ship_Count'),)),
        ('ships_spent', 'credits', True, (('Bank_Account', 'Spent_On_Ships'),
                                          ('Bank_Account', 'Spent_On_Outfitting'))),
        ('ships_rebuys', 'credits', True, (('Bank_Account', 'Spent_On_Insurance'),)))),
    ('time', (
        ('time_played', 'time', True, (('Exploration', 'Time_Played'),)),
        ('carrier_jumps', 'count', True, (('FLEETCARRIER', 'FLEETCARRIER_TOTAL_JUMPS'),)),
        ('carrier_distance', 'distance', True, (('FLEETCARRIER', 'FLEETCARRIER_DISTANCE_TRAVELLED'),)))),
)


def _figure(statistics, fields):
    values = [((statistics or {}).get(group) or {}).get(field) for group, field in fields]
    return None if None in values else sum(values)


def format_figure(value, kind):
    if kind == 'credits':
        size = abs(value)
        if size >= 1e9:
            return t('commander.credits_billion', value=f'{value / 1e9:,.2f}')
        if size >= 1e6:
            return t('commander.credits_million', value=f'{value / 1e6:,.1f}')
        return f'{value:,.0f} CR'
    if kind == 'tons':
        return f'{value:,.0f} t'
    if kind == 'distance':
        return f'{value:,.0f} ly'
    if kind == 'time':
        minutes = int(value) // 60
        if minutes >= 1440:
            return t('commander.hours_days', hours=f'{minutes // 60:,}', days=minutes // 1440)
        return t('commander.hours_minutes', hours=minutes // 60, minutes=minutes % 60)
    return f'{value:,.0f}'


def career_rows(career):
    """{row: (value text, change text)}; the change is empty when unknown or nothing to show."""
    rows = {}
    for _section, items in SECTIONS:
        for row, kind, show_change, fields in items:
            value = _figure(career['statistics'], fields)
            before = _figure(career['previous'], fields) if show_change else None
            change = ''
            if value is not None and before is not None and round(value - before):
                difference = value - before
                change = ('+' if difference > 0 else '-') + format_figure(abs(difference), kind)
            rows[row] = ('—' if value is None else format_figure(value, kind), change)
    return rows


# ---------- records ----------
_cracks_by_file = {}  # {journal path: (size, crack times)}


def crack_times(folder, since):
    """UTC times of every core cracked, oldest first, from journals written after since (a timestamp).
    Each journal is read once and again only when it has grown."""
    times = []
    for path in asteroid_log.journal_files(folder) if folder and os.path.isdir(folder) else ():
        try:
            stat = path.stat()
            if stat.st_mtime < since:
                continue
            known = _cracks_by_file.get(path)
            if known is None or known[0] != stat.st_size:
                found = [match.decode('ascii', 'replace') for match in _CRACKED.findall(path.read_bytes())]
                known = _cracks_by_file[path] = (stat.st_size, found)
        except OSError:
            continue
        times += known[1]
    return sorted(times)


def core_counts(rows, folder, db_path=None):
    """{timestamp: cores cracked} for saved sessions.

    The journal lines inside a session are the exact count. The linked rocks cover deleted journals and
    the start of sessions with pauses, but credit a crack to the last prospected rock and can miss some.
    Neither counts too many, so the higher one is used."""
    counts = asteroid_log.session_cracked_counts(db_path)
    windows = {}
    for row in rows:
        try:
            windows[row['timestamp_utc']] = asteroid_log._session_window(row['timestamp_utc'], row['elapsed'])
        except (KeyError, ValueError, AttributeError, TypeError, OSError, OverflowError):
            continue
    if windows:
        times = crack_times(folder, min(start for start, _end in windows.values()).timestamp())
        for key, window in windows.items():
            start, end = map(asteroid_log._utc_text, window)
            cracked = bisect_right(times, end) - bisect_left(times, start)
            if cracked > counts.get(key, 0):
                counts[key] = cracked
    return counts


def is_local(row):
    """Reports saved before EliteMining stored the commander."""
    return not (row.get('commander') or '').strip()


def commander_rows(rows, fid, name):
    """The commander's reports plus those without one. The index holds the FID, or the name when it
    was rebuilt from the report text. Everything is kept while no commander is known."""
    return [row for row in rows if not fid or is_local(row) or row['commander'].strip() in (fid, name)]


def build_records(rows, prices, cores):
    """{record: {'value', 'row', 'mineral'}} for RECORD_KEYS; records without a result are left out.
    A tie goes to the older session, which set the record.

    cores comes from core_counts(). The report text can't supply it: its "Core Asteroids Found"
    counts prospected cores, cracked or not."""
    best = {}

    def offer(key, value, row, mineral):
        if value and value > 0 and (key not in best or value > best[key]['value']):
            best[key] = {'value': value, 'row': row, 'mineral': mineral}

    for row in sorted(rows, key=lambda r: r.get('timestamp_utc') or ''):
        m = ra.row_metrics(row, prices)
        offer('haul', m['tons'], row, m['primary'])
        offer('longest', m['seconds'], row, m['primary'])
        offer('cores', cores.get(row.get('timestamp_utc')), row, m['primary'])
        if m['value']:
            offer('value', m['value'] * m['seconds'] / 3600.0, row, m['primary'])
        if not m['short']:
            offer('tph', m['tph'], row, m['primary'])
        if m['hits'] and m['hits'] >= MIN_RECORD_HITS:
            offer('tpa', m['tpa'], row, m['primary'])
    return best
