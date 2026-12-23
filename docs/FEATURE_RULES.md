# EliteMining — Feature Rules

Detailed behavior rules for specific features. Read the matching section before changing that feature. General rules live in [AGENTS.md](../AGENTS.md).

## Mining Sessions and Reports

- Session timestamps without a timezone offset represent local time, despite the historical `timestamp_utc` field name. Use `session_date()` from `app/mining_statistics.py` to normalize local, UTC, and offset timestamps for comparisons; convert to local time for display.
- Use `read_session_report()` from `app/mining_statistics.py` when reading reports for display or analysis. Its bounded cache checks file modification time and size so edits are picked up without repeatedly reading unchanged files.
- Report corrections (Details view, `app/report_details_view.py`) rewrite the txt and its CSV row together, keep the original once in `Reports/Original Reports/` for Restore Original, fold REFINED CARGO TRACKING into the cargo amounts so a rebuild gives the same numbers, and rename linked cards, graphs and mapping keys after a ring change.
- Ring quality, session performance, ranks, tons per asteroid and session comparison live in `app/report_analysis.py` (moved from the removed HTML report generator; Best Prices uses its `MATERIAL_TPH_THRESHOLDS`). Old HTML files are only opened, never created.
- Ratings blend each mineral's limits by its share of the cargo. Session performance uses your own T/hr history (same main mineral and ship, at least `HISTORY_MIN_SESSIONS`) before the fixed table. Sessions under `MIN_RANK_SECONDS` get no rank and don't count as a best T/hr. Estimated credits per hour use one price per mineral (`mineral_prices` in config: market price plus an optional player price that wins), edited in `app/mineral_prices_dialog.py`; Update from Market fetches both galaxy-wide and near-system prices at once (`galaxy`/`near` keys, `near_system`; older saves keep one `market` price), and `mineral_prices_scope` (saved on Save) picks which set `effective_prices` uses; market prices leave out carriers and stations under `MIN_DEMAND` and are the median of the top `TOP_BUYERS` buyers (10 galaxy-wide, 5 nearby) so one boom station can't set the price.
- Normal session completion updates `sessions_index.csv` incrementally and refreshes Reports and Statistics once each. Full rebuilds are for repair or recovery of a missing or inconsistent index, not routine session saves.
- Mining Missions and Reference use widget-local mousewheel bindings through `bind_mousewheel_recursive()` in `app/app_utils.py`; do not replace or remove global wheel bindings.
- Mark changed graphs dirty and combine visible refreshes. Defer hidden graph updates until shown, and refresh dirty graphs before saving or exporting them.

### Known legacy data

- Report file names saved before 17 November 2026 can contain the wrong body (the System/Body field at stop time instead of the mined ring), and `graph_mappings.json` lacks entries for many older sessions. Find a session's graphs or cards by timestamp and system, or by the body in the report header or `sessions_index.csv`, not by the report file name.

## Commander

- `app/commander_data.py` holds the logic, `app/commander_tab.py` the UI. Career figures are read from the journals each time; nothing is stored.
- "Previous login" is the first login of an earlier game start at least `MIN_PLAYED_SECONDS` of play time back, because returning to the main menu also logs a login.
- `sessions_index.csv` has a `commander` column: the FID, or the name when the index was rebuilt from the report's `Commander:` line. An empty value means local mining history, shown for every commander.
- "With carrier" adds the saved carrier balance only when its ID appears in this commander's newest login (`CarrierLocation`, `CarrierStats`), because the carrier data isn't stored per commander.
- Cores cracked are the `AsteroidCracked` journal lines within the session, or the asteroid log's linked rocks when that is higher (deleted journals, pauses). A report's "Core Asteroids Found" counts prospected cores, cracked or not.
- German rank names follow `docs/elite_dangerous_german_ranks.md`; Mercenary and Exobiologist aren't in it and are unconfirmed.

## Commodity Market

- Local coordinate databases are a shortcut to save API calls; missing coordinates must fall back to APIs. For large result sets, batch requests and reuse coordinates per system rather than requesting each row separately. Match returned system names case-insensitively.
- Near System Mining and Trade searches display all matching returned results. Galaxy-Wide has its own age preference (default two days) and an explicit 100/250/500/All result limit (default 250), with shown/total counts. Apply station, pad and age filters before selecting results. Distance sorting measures all matches before limiting; other sorts select their best matches before calculating distances. All keeps every match. Near System preferences and behavior remain independent.
- When merging market records, retain coordinates from another record only if both name the same system; a Fleet Carrier may have jumped since the older record. Stations in the reference system have a distance of zero even when their market record lacks coordinates.
- Multiple Prices uses `MARKET_COMMODITY_ORDER` from `app/core/constants.py`, matching the Mining Commodities dropdown. Its mineral choices wrap across the available width to preserve space for results.
