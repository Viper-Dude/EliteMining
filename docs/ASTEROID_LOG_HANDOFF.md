# Step 0: Asteroid log — handoff

Status (8 Dec 2026): implemented and pushed (0180c9d); app startup verified, in-game test pending. Open question settled: hook only, no move.

Results: `check_asteroid_log` 15 OK; `check_journal_reading`, `check_mining_tab` and `check_carrier_names` OK; `check_session_location` has the same 5 errors as HEAD. Timing run on the real journals with a temp DB: first catch-up 13.4 s for 2,672 files, giving 76,005 asteroids, 182,497 mineral rows and 744 rings; a repeat run takes 0.3 s; the one-time past-session link takes 5.8 s and links 14,416 rocks to 437 of 444 sessions (the CSV counted 15,596); the DB grows by about 12.5 MB with the compact layout (ring names in `asteroid_rings`), down from 24-26 MB with ring names repeated per rock. The dev DB's first-layout tables were dropped (backup in the session scratchpad), so the next app start rebuilds them in about 10 s.

Recommended: Opus with high effort. Planning is done, so no Plan mode is needed.

## Pending app test (needs the game)

1. Restart `app/main.py` and look in the log for `[ASTEROIDS] Journal catch-up: ... new asteroids` and then `[ASTEROIDS] Linked ... saved sessions` (first run about 15-20 s in the background; the app stays usable).
2. Prospect a few rocks, then print the latest 10 rows (read-only):
   `app\.venv\Scripts\python.exe -c "import sqlite3;c=sqlite3.connect('file:app/data/user_data.db?mode=ro',uri=True);[print(r) for r in c.execute('select timestamp,system_name,body_name,content,remaining,motherlode,tons_refined,session_key from prospected_asteroids order by id desc limit 10')]"`
3. Stop a mining session that saves a report and run the command again: those rocks should now show the session time in the last column.
4. Optional: delete that report in the Reports tab; its rocks' last column goes back to None.


## Done after Step 0: Report Details (9 Dec 2026, v5.8.3)

- New Prospector Log page (between Analysis and Graphs & Screenshots): Minerals Found (found in, average, lowest, best %) above the Asteroids list (time, Yield %, content, remaining, minerals), header tooltips, Columns button and saved widths on the Asteroids list.
- Yield % adds up the minerals mined plus those under Mineral Performance; tick settings were never saved, so this stands in for them.
- Only depleted rocks (Remaining < 0.01, shown "0% (Depleted)") are greyed and not counted. Duplicate prospects count, as in a live session; duplicate marking was tried and dropped (one-mineral % values recur on different rocks, and counts must match the report tiles).
- Analysis: reports without saved Yield Distribution sections get both tables worked out from the log, with a note; All Minerals has Average % and Best % columns from the log. Report files are never rewritten.
- Per-rock tons are not shown: MiningRefined lands on the wrong rock when prospecting back to back, and discarded minerals count too.
- User decided: keep the Prospector Log separate from Analysis, and keep Minerals Found above Asteroids.

## Ideas after Step 0 (not agreed, nothing planned)

1. **Ring history.** Per ring: rocks prospected, hit rate per mineral, median and best %, core rate, and recent sessions next to lifetime numbers (cracked cores stay gone for 6 days). Count Remaining < 100 rocks as repeats. It's the base the advisor and ring-relative announcements compare against. Open decision, settle in Plan mode: where it shows (a new view, a Bookmarks/Ring Finder column, or a line on the Session tab for the current ring).
2. **Best minimum % advisor:** suggest a minimum % per mineral from the ring's hit rates.
3. **Credits and tons per rock:** tons are already stored (approximate when the next rock is prospected before the last is finished); add mineral prices for credits.
4. **Announcements relative to the ring** (e.g. "top 10% for this ring"): last, since it touches announcement settings and VoiceAttack.

## Context

Every prospector report (minerals and %, Content, Remaining, core mineral, time) is shown live and then thrown away. Session reports keep only totals: the yield and mineral distributions in `mining_statistics.py` and the `sessions_index.csv` row. Most ideas from the 8 Dec 2026 brainstorm need the per-asteroid history:
- a best minimum % advisor
- ring history (hit rate, median %, the share of cores matching the hotspot)
- announcements relative to the ring
- estimated credits per rock
- tons actually mined per rock

Step 0 only builds that store, filled from new journals and from all past journals. It adds no UI and no features.

Asteroid respawn rules are in memory (`project_asteroid_respawn.md`). A rock with Remaining < 100 is a repeat, and later features filter those out. Step 0 stores every rock unfiltered.

## Facts found (8 Dec 2026)

- **Journal data:** about 2,700 files and 791 MB on the dev machine, holding 76k `ProspectedAsteroid` events in 744 rings. All file names use the new `Journal.YYYY-MM-DDTHHMMSS.01.log` format. Other players may have the older `Journal.YYMMDDHHMMSS.01.log` names, so sort by a parsed time from either form, falling back to mtime.
- **Event shape:**
  - `{"Materials":[{"Name":"Platinum","Proportion":54.5}, ...], "Content":"$AsteroidMaterialContent_Low;", "Remaining":100.0, "MotherlodeMaterial":"Alexandrite"}`
  - Internal `Name` casing varies ("silver" or "Silver"); icy minerals are CamelCase (`LiquidOxygen`).
  - Content is always High, Medium or Low.
- **Mineral names:** `JournalParser.normalize_material_name()` (`app/journal_parser.py`) maps internal names, including `LowTemperatureDiamond` to "Low Temperature Diamonds" and `Opal` to "Void Opals". It doesn't map `liquidoxygen`, `methanolmonohydratecrystals`, `hydrogenperoxide`, `methaneclathrate` or `lithiumhydroxide`; those come out as "Liquidoxygen" and so on. Add those 5 lowercase keys to `MATERIAL_NAME_MAP` with their display names ("Liquid Oxygen", "Methanol Monohydrate Crystals", ...). Use the internal `Name`, never `Name_Localised` (AGENTS rule; German clients send German localised names).
- **Ring identity:** the user DB stores rings as (system, short body), with the short body from `UserDatabase._normalize_body_name(body, system)` (`app/user_database.py`, static). Journal `SupercruiseExit` and `Location` events give `StarSystem`, the full `Body` and `BodyType == 'PlanetaryRing'`. `app/ring_refill.py` `load_history()` already replays this ring context.
- **Pattern to copy: `app/carrier_names.py`.**
  - It keeps its own `ensure_tables()`.
  - A journal offsets table (`path PRIMARY KEY, offset`) drives `backfill()`, which reads with `journal_reader.read_complete_journal_lines(path, offset)`.
  - It writes rows and the offset checkpoint in one transaction, so each line is processed exactly once and journals from games played while the app was closed are picked up on the next start.
  - It is started from `CargoMonitor.start_carrier_names()` (`app/cargo_monitor.py`). A live listener comes from `add_journal_listener` (main thread). A rerun on journal folder change happens in `main.py` next to `backfill_carrier_names`.
- **User DB:** at `<app data>/data/user_data.db`, WAL mode, with short-lived connections per call. The instance is `main_app.cargo_monitor.user_db` (`.db_path`). Settings backup and restore already include this file (`main.py` near the `data/user_data.db` lines).
- **Sessions:**
  - `_session_start` sets `self.session_start = utcnow()`.
  - `_session_stop` (`app/prospector_panel.py`) builds `session_timestamp` (local, `%Y-%m-%d_%H-%M-%S`). `sessions_index.csv` `timestamp_utc` holds that as local `YYYY-MM-DDTHH:MM:SS`, which is the session key.
  - The CSV `body` is the short ring name.
  - `elapsed` is active time without pauses.
  - Reports are deleted in `reports_tab.py` `delete_selected()`. A discarded session is never saved.

## Design

### New module `app/asteroid_log.py`

It holds the tables, a pure event processor, the journal catch-up and session linking. It follows the `carrier_names.py` layout.

**Tables** in `user_data.db`, created by `ensure_tables(conn)`:

```
asteroid_rings(id INTEGER PRIMARY KEY, system_name TEXT NOT NULL, body_name TEXT NOT NULL,  -- short ring name
    UNIQUE(system_name, body_name))
prospected_asteroids(id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL,      -- journal UTC "...Z"
    ring_id INTEGER NOT NULL,                                               -- asteroid_rings.id
    content TEXT, remaining REAL, motherlode TEXT,                          -- content: High/Medium/Low
    tons_refined INTEGER NOT NULL DEFAULT 0, cracked INTEGER NOT NULL DEFAULT 0,
    session_key TEXT,                                                       -- sessions_index.csv timestamp_utc
    UNIQUE(ring_id, timestamp))
asteroid_minerals(asteroid_id INTEGER NOT NULL, mineral TEXT NOT NULL, pct REAL NOT NULL,
    PRIMARY KEY(asteroid_id, mineral)) WITHOUT ROWID
asteroid_log_offsets(path TEXT PRIMARY KEY, offset INTEGER NOT NULL)
asteroid_log_state(id INTEGER PRIMARY KEY CHECK(id = 1), state TEXT NOT NULL)  -- JSON
index: (session_key); UNIQUE(ring_id, timestamp) serves ring history
```

Mineral names are stored in English, as normalized above. The core mineral is stored only in `motherlode`; it is not added to the minerals table as 0%.

**`AsteroidRecorder`** is a pure class that takes events in order, with its state as a dict (system, ring, current asteroid id):
- `Location` / `SupercruiseExit`: set the system from `StarSystem`. Set the ring to the short body when `BodyType == 'PlanetaryRing'`, otherwise None.
- `SupercruiseEntry`, `FSDJump`, `CarrierJump`, `Docked`: ring = None, current asteroid = None.
- `ProspectedAsteroid` in a ring: `INSERT OR IGNORE` the row and its minerals. The current asteroid becomes that row's id (look it up if the row was ignored as a duplicate). Outside a ring the event is skipped. Depleted rocks (Remaining 0) are stored too.
- `MiningRefined`: `tons_refined += 1` on the current asteroid. This is approximate: if a player prospects the next rock while collectors are still finishing the last one, the tons land on the newer rock. Say so in the module docstring.
- `AsteroidCracked`: `cracked = 1` on the current asteroid, since you prospect a core rock before cracking it.

**`catch_up(db_path, folder)`:**
- Go through the journal files oldest first.
- Read each from its stored offset and feed the lines to the recorder.
- Before `json.loads`, skip lines that don't contain one of the event names above.
- Per file, write the rows, the offset and the state JSON in one transaction. Each line is then counted once, even across restarts, and the ring context carries over a restart.

**Its own single worker thread** (a queue, like `CargoMonitor._queue_background_job`, but separate). The first run reads about 791 MB and must not hold up the shared cache-write worker. Every job runs on this one thread, so there are never two writers.
- **Startup:** queue `catch_up`. The first run covers the whole history; log the counts and the time taken.
- **Live:** the journal listener queues `catch_up` when a batch contains a relevant event. It never writes itself; the catch-up reads the new lines from the offsets.
- **Journal folder change:** queue `catch_up` from the same place in `main.py` as `backfill_carrier_names`.

**Session linking:**
- **New session:** at `_session_stop`, after `_update_csv_with_session`, queue `catch_up`, then `link_session(key, system, body, start_utc, stop_utc)`. This runs `UPDATE ... SET session_key=?` for the same ring (both sides normalized with `_normalize_body_name`) with timestamps between start and stop. Prospects made while the session was paused are linked too; accept that.
- **Past sessions:** once, after the first full catch-up (a flag in the state JSON), link each `sessions_index.csv` row using the window [end − elapsed, end], with end as local time converted to UTC. This is best effort: pauses make the window too short, so a few early rocks stay unlinked.
- **Deleted report:** in `reports_tab.py` `delete_selected()`, queue `unlink_session(key)`. A discarded session needs nothing.

### Small hooks in existing files

| File | Change |
|---|---|
| `app/journal_parser.py` | 5 icy keys added to `MATERIAL_NAME_MAP` |
| `app/cargo_monitor.py` | `start_asteroid_log(db_path)`: listener plus startup catch-up, like `start_carrier_names` |
| `app/main.py` | call `start_asteroid_log`; rerun on journal folder change |
| `app/prospector_panel.py` `_session_stop` | about 3 lines to queue the link |
| `app/reports_tab.py` `delete_selected` | 1 line to queue the unlink |

### Open question to settle at the start

The move-first rule covers tabs and dialogs. `_session_stop` is session logic, not a tab, so the plan only adds about 3 lines to it. If the user wants the rule applied strictly, move session start, stop and discard (about 340 lines) into `app/session_tab.py` or a new `session_control.py` first, without changing them, as with the other moves.

## Out of scope

- No UI and no new strings.
- No features using the data yet.
- No changes to reports, the CSV or the current statistics.
- No upload of the data anywhere.

## Verification

New check script `scripts/check_asteroid_log.py` (unittest, temp DB and temp journal folder only, never real data). It covers:
- ring context: in a ring, outside a ring, reset after a jump or docking
- Content parsing
- mineral names: internal casing, CamelCase icy names, Void Opals and LTD, `Name_Localised` ignored
- `MiningRefined` tons and `AsteroidCracked` landing on the current rock
- a duplicate prospect being ignored, with the current asteroid id still set
- running `catch_up` twice processing each line once, including after appending lines
- state carried into a new run (restart mid-session)
- file order for old-style and new-style journal names
- `link_session` with window and ring matching, and `unlink_session`
- the one-time past-session link from a sample CSV

Also:
- Run `check_journal_reading`, `check_mining_tab` and `check_session_location`. The last one has 5 errors that predate this work (its fake data has no yield distribution); compare against the code from before the change.
- Run `py_compile` and the undefined-name scan on the changed modules.
- Do a read-only timing run of `catch_up` against a copy of the real journals and a temp DB. Report how long it takes and the row counts (expect about 76k asteroids).
- The user restarts the app and checks the log for the catch-up summary. They mine a few rocks and confirm rows appear: query `user_data.db`, or have a small read-only script print the latest 10 rows.
