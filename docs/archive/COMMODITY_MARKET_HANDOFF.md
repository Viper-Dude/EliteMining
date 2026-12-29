# Commodity Market Review — Handover

Start each new chat with: "Read docs/archive/COMMODITY_MARKET_HANDOFF.md and continue with the next step in the progress table."

Review date: 22 Nov 2026, at commit `cd40897`. Line numbers refer to that commit and move after step 1.

Since step 1, the `main.py` methods in the code map live unchanged in `app/commodity_market_tab.py` (`CommodityMarketTabMixin`). Search there by name.

## Recommended Order

The user's requirement: today's search works and must not break. Each step must show that it only changes what it is meant to change.

1. **Step 0:** the before/after comparison script (below).
2. **Step 2:** the data age window. Save the "before" results first.
3. **Steps 3 and 4.**
4. **Step E1:** EDDN coordinates.
5. **Step 6:** hardcoded text.
6. **Step 7b:** Station Type column in Multiple Prices (user request).
7. Optional later: 7, 8, E2 and E3. Postponed: 1, 5 and 9.
8. Added 23 Nov 2026 after step 9: **Step 10** (save a price only if it's newer), then **Step 11** (Galaxy-Wide Spansh filter).

Run the steps one after another, never in parallel. Steps 2, 3, 4 and E1 all change `marketplace_api.py`, and other chats may edit the same checkout. A subagent is only worth it for step 0, which is a new file of its own.

**Before each step:** name the step's recommended model and effort (given in each step section) and say whether Plan mode helps. Then wait until the user confirms they have switched, or tells you to go ahead. Never start a step on the wrong model or effort without asking.

After each step: the matching checks, the comparison run, the user's dev test, then one commit (`git add -A`, as AGENTS.md says). Update the progress table at the bottom.

**At the end of each chat:** give the user one ready-to-paste prompt for the next chat, naming the next step and its recommended model and effort. Use this form:

```
Read docs/archive/COMMODITY_MARKET_HANDOFF.md and continue with the next step in the progress table.
```

Recommended for the next chat: <model>, <effort>.

**When to start a new chat:** say so in one line when the current step is finished and committed, when the next step needs a different model or effort, or when the chat has grown long, for example after several large files or many test runs. Tell the user to type `/clear` (or `/new` in Codex) and paste the prompt above. Don't suggest it during a step or for follow-ups on the same step.

**Rule conflict to confirm with the user before step 2:** AGENTS.md says a tab in `main.py` must be moved into its own module (step 1) before it is changed. Step 2 needs one line changed in `_search_marketplace` (`api_days = 30`). The recommendation is to allow that one-line exception and postpone the move, but ask the user first.

## Step 0 — Before/After Comparison Script

- New `scripts/compare_market_search.py`. It runs a fixed set of searches through the same calls the tabs use (`search_buyers`/`search_sellers`, the galaxy-wide variants, `filter_results`, `sort_results`/`prepare_galaxy_results`):
  - Mining: Painite and Platinum, Sell and Buy.
  - Trade: one commodity, for example Gold.
  - Near System from Sol (bubble), Colonia (remote) and a system missing from the galaxy database (`HIP 67282`), plus Galaxy-Wide.
  - Max Age 8 hours and "Any".
- `--save before` stores the results as JSON (in the scratchpad or a git-ignored folder, never in the repo). `--compare before` lists, per search, the stations added, the stations lost and the change in row count and time.
- Live prices change between runs. Run "before" and "after" close together, and treat a lost station as a failure only if it is still in the latest raw source data.
- Work on a copy of `app/data/marketplace_cache.db`. The searches write back into the cache.
- **Model:** Sonnet, medium. A subagent is fine here.

## Scope

The Commodity Market tab and its four sub-tabs: Mining Commodities, Multiple Prices, Sell My Hold and Trade Commodities. The review covered the GUI and the speed of the search.

## Rules for Every Step

- One step per chat and one commit per step. Read [FEATURE_RULES.md](../FEATURE_RULES.md) "Commodity Market" before you change any search behaviour.
- `MarketplaceAPI` (`app/marketplace_api.py`) is shared with Ring Finder, Auto Prices and Find Best Mining System (`ring_finder.py` calls `search_buyers` with 7 days). Backend changes also affect those features. Changing what Ring Finder or Auto Prices request is a separate decision, so ask first.
- Baseline (22 Nov 2026): `check_marketplace` (28), `check_search_stop` (26), `check_cargo_sell_planner` (13) and `check_marketplace_indexes` (11) all pass. Run the ones that match each step, plus `py_compile` on every changed file.
- New UI text goes in both `strings_en.json` and `strings_de.json`.

## Code Map (at `cd40897`)

| What | Where |
|---|---|
| Sub-tab container | `main.py` `_build_marketplace_tab` (11280) |
| Mining Commodities UI | `_build_mining_commodities_tab` (11315), `_create_marketplace_results_table` (13084) |
| Trade Commodities UI | `_build_trade_commodities_tab` (11620), `_create_trade_results_table` (14143) |
| Context menus and preferences | 13309–14033 (`_create_marketplace_context_menu` … `_save_trade_preferences`) |
| Searches | `_search_trade_market` (14035), `_search_marketplace` (14435) |
| Result display, Powerplay fill-in, sorting | 14122–14912 |
| Multiple Prices | `app/multi_mineral_tab.py` |
| Sell My Hold | `app/cargo_sell_planner.py` |
| Backend | `app/marketplace_api.py`: `search_buyers`/`search_sellers` (1047/1144), galaxy-wide variants (1243/1304), `_fetch_spansh_nearby` (695), `_fetch_spansh_carriers` (301), `_fetch_eddn_cache` (448), `add_distances_to_results` (1364) |
| Stop and cancel | `app/ui/search_control.py` |
| Powerplay fill-in | `system_finder_api.py` `_fetch_spansh_powerplay_for_named_systems` (274) |

Star Systems (`_build_system_finder_tab`, 11915–13083) sits between these blocks but is a different tab. Leave it out of scope.

## How a Near System Search Works Now

1. Four sources run in parallel: Ardent nearby, Spansh nearby, Spansh carriers and the local EDDN cache.
2. **Then**, one after another, the Ardent "commodities in the reference system" request runs.
3. The results are merged by `marketId` (newest wins), written back into the EDDN cache, filtered locally (station type, pad, age), sorted and shown.
4. After the rows are shown, a background thread asks Spansh for Powerplay data for up to 50 result systems, one request each, at least 0.5 s apart.

Measured on 22 Nov 2026 (Painite near Sol, 500 LY):

| Source | Time | Rows |
|---|---|---|
| Ardent nearby, 30 days | 1.59 s | 1000 (capped) |
| Ardent nearby, 1 day | 0.46 s | 1000 (capped) |
| Ardent reference-system list | 0.64 s | 8437 |
| Spansh nearby (300 most recent stations anywhere) | 2.92 s | 153 within 500 LY |
| Spansh carriers (200 most recent carriers) | 0.72 s | 6 |
| EDDN cache, 30 days / 1 day | 0.26 s / 0.07 s | 4447 / 537 |
| Ardent galaxy-wide, 30 days / 2 days | 0.96 s / 0.42 s | 100 / 100 (capped) |

**Key finding:** Ardent returns at most 1000 nearby rows. Mining Commodities, Multiple Prices and Sell My Hold always ask for 30 days and then filter by age locally. In the bubble, 30 days of data fills the 1000-row cap, so fresh prices get cut off. For Sol with an 8-hour age limit, the 30-day request kept 183 (Painite) and 196 (Platinum) fresh stations. The 1-day request returned 723 and 710, and it is 3x faster. Outside the bubble (Colonia) nothing was lost. Trade Commodities already requests the matching window through `_convert_age_to_days`.

---

## Step 1 — Move Commodity Market Code out of main.py (move only)

**Why:** [MAIN_SPLIT_HANDOFF.md](../MAIN_SPLIT_HANDOFF.md) requires a tab in `main.py` to be moved to its own module, in a separate commit, before it is changed.

- Follow MAIN_SPLIT_HANDOFF's rules exactly. Use a mixin `CommodityMarketTabMixin` in `app/commodity_market_tab.py`, add it to `App`'s bases and keep the method bodies unchanged.
- Move the Commodity Market methods listed in the code map: 11280–11902, and 13084–14912 except the Star Systems methods. `_check_market_api_status` (7010) stays where it is.
- Do a scope-aware `symtable` scan for names the moved code takes from `main.py` (`t`, `log`, `ToolTip`, `ThemedRadiobutton`, `ThemedCheckbutton`, `create_action_button`, `StripedTreeview`, `SearchControl`, `MarketplaceAPI`, `displayed_column`, `modern_color`, `get_material`, `get_station_types`, `get_sort_options`, `get_age_options`, `_load_cfg`, `threading`, and so on).
- Point `scripts/check_marketplace.py` (`load_methods('app/main.py', 'App', …)` around line 345) and `scripts/check_search_stop.py` (lines 227 and 238, plus the file list at 490) to the new module.
- Remove the misleading banner "UNUSED MARKETPLACE SEARCH METHODS (Kept for reference)" in step 6, not here.
- **Checks:** `py_compile`, the undefined-name scan, `check_marketplace`, `check_search_stop`, `check_cargo_sell_planner`.
- **Dev test:** the app starts; each of the four sub-tabs opens; one Near System and one Galaxy-Wide search on Mining and Trade; right-click menu; column sort.
- **Model:** Opus, high effort. Plan mode isn't needed; the procedure is fixed.

## Step 2 — Request Only the Needed Age Window (largest speed and quality gain)

- Mining Commodities (`_search_marketplace`, `api_days = 30`), Multiple Prices (`multi_mineral_tab.py` line 316) and Sell My Hold (`cargo_sell_planner.py` line 329) pass the API window derived from the chosen Max Age instead of 30. Reuse `_convert_age_to_days` (Any → 30, up to 1 day → 1, 2 days → 2), and move it to `MarketplaceAPI` as a static helper so all three can call it.
- Keep the local hour-level filter (`filter_results` / `filter_results_by_age`). It still trims to the exact hours.
- Ring Finder and Auto Prices (7 days) are out of scope unless the user agrees.
- **Checks:** `check_marketplace`, `check_cargo_sell_planner`, `check_search_stop`.
- **Dev test:** Mining Commodities near a bubble system with Max Age 8 hours. Expect more rows than before, and a faster search. Max Age "Any" still works. Repeat for Multiple Prices and Sell My Hold.
- **Model:** Sonnet, medium.

## Step 3 — Run the Reference-System Lookup in Parallel

- In `search_buyers` and `search_sellers`, submit the "commodities in the reference system" Ardent request to the same pool as the four nearby sources instead of after them. This saves about 0.5–1 s per search, and per mineral in Multiple Prices and Sell My Hold.
- `search_sellers` doesn't use `_short_cached` for this request but `search_buyers` does. Cache it the same way (key `("ardent_local_exports", system, days)`).
- Keep the cancel check: if cancelled, return the merged nearby rows as now.
- **Checks:** `check_marketplace`, `check_search_stop`.
- **Dev test:** Near System Sell and Buy searches; results still include stations in the reference system at 0 LY.
- **Model:** Sonnet, medium.

## Step 4 — Share Spansh Carrier Pages Between Minerals

- `_fetch_spansh_carriers` downloads the 200 most recently updated carriers, which doesn't depend on the commodity, and then matches the commodity locally. Multiple Prices with 5 minerals sends the same 2 requests 5 times, and so do Sell My Hold, Auto Prices and Ring Finder.
- Wrap the raw page fetch in `_short_cached(("spansh_carriers",), …)` as `_fetch_spansh_nearby` does. Keep distance, age and commodity matching per call.
- **Checks:** `check_marketplace`, `check_search_stop`.
- **Dev test:** Multiple Prices with 5 minerals and Exclude Carriers off; carriers still appear and the search is faster.
- **Model:** Sonnet, low.

## Step 5 — Make the Powerplay Fill-in Stoppable and Avoid Repeat Lookups

- After every Mining or Trade search, `_backfill_commodity_pp_worker` makes up to 50 sequential Spansh requests (25 s or more). It can't be stopped, it starts again on every new search for the same systems, and it competes with the next search's Spansh requests.
- Pass an `is_cancelled` to `_fetch_spansh_powerplay_for_named_systems` that turns true when a new search starts on the same table or the user presses Stop. Use a per-table generation counter, and skip the UI update for an old generation.
- Skip systems that Spansh already answered in the last few minutes (in-memory TTL map in `system_finder_api.py`). The "newest data wins" comparison (`_spansh_pp_should_replace_cache`) stays as it is, and so does the `~none~` sentinel handling.
- Ring Finder and Star Systems use the same helper; check that they still pass no `is_cancelled` or their own.
- **Checks:** `check_marketplace`, `check_search_stop`, `check_ring_finder_search`.
- **Dev test:** run three searches quickly one after another; the log shows the older fill-ins stopping, and the Powerplay column still fills in for the last search.
- **Model:** Opus, high (threading plus DB writes through `_store_powerplay_batch`).

## Step 6 — Fix Hardcoded English and Dead Status Text

- `_display_marketplace_results` and `_display_trade_results` show "Avg: … CR", "Best Sell" and "Best Buy" in English. Add `t()` keys in both languages.
- `_populate_marketplace_results` writes "Found N stations to sell to. Best price …" in English, which `_display_marketplace_search_results` overwrites straight away. Remove it.
- "❌ Error displaying results" and "❌ Sort error" are hardcoded. Use `t()` keys.
- Mining Commodities in Buy mode shows the price without " CR", but Sell mode and Trade show it. Make them the same.
- Remove the wrong "UNUSED MARKETPLACE SEARCH METHODS" banner. Ask before deleting the unused `_open_edtools_market` (its button is commented out).
- **Checks:** `check_marketplace`, `check_search_stop`, and a JSON check that both string files load.
- **Dev test:** search in English and German; both summary labels are translated.
- **Model:** Sonnet, low.

## Step 7 — Make Trade Commodities Behave Like Mining Commodities

- Switching Sell/Buy on Trade changes the sort list but not the selected value, so "Best price (highest)" stays shown in Buy mode while results sort lowest first. Mirror `_update_marketplace_order_options` (13643), which remaps price and demand/supply.
- Selecting Station = Fleet Carrier on Trade unticks Exclude Carriers but doesn't disable the checkbox, unlike Mining and Multiple Prices.
- Trade's "Current System" button does nothing silently when no system is known. Mining shows `ring_finder.could_not_detect_system` via `_show_notice`; do the same.
- **Checks:** `check_marketplace`.
- **Dev test:** on Trade, switch Buy↔Sell with each sort option; select Fleet Carrier; press Current System before any journal location is known.
- **Model:** Sonnet, low.

## Step 7b — Station Type Column in Multiple Prices (user request)

- Audit (22 Nov 2026): Mining Commodities and Trade Commodities show `location, type, pad, distance, ls, demand, price, powerstate, updated`, and Sell My Hold's details table also has Type. Multiple Prices (`multi_mineral_tab.py`, `cols` around line 119) has the same columns except Type. Its grouped layout (one station row with a Mineral column and one child row per mineral) is intentional because one station can buy several of the chosen minerals, so keep it. Only the missing station column is the gap.
- Add `"type"` after `"location"` in `cols`, `headings` (reuse `t('marketplace.type')`, so no new strings), `widths` (95, as in Mining) and the station row values in `_complete`, filled with `format_market_station_type(info.get('stationType'))` from `app_utils` (the helper Mining and Sell My Hold use). Child mineral rows get `""` there.
- Check that `_sort` handles the new column (text sort, station rows only, like Location) and that the value indexes used by sorting and the context menu (Location at index 0, etc.) still point at the right columns after the insert.
- Column order is saved per table (`column_order` for `multiple_prices`). For players who reordered columns, `_cv_set_order` appends a new column at the end. Accept this, or insert `type` after `location` when the saved order lacks it; say which in the commit.
- Saved column widths (`multiple_prices_column_widths`) are by name, so they stay valid.
- **Checks:** `py_compile`, `check_marketplace` (and any check that lists Multiple Prices columns: search `scripts/` for `multiple_prices`).
- **Dev test:** Multiple Prices search; Type shows for every station (Fleet Carrier, Coriolis, settlements and so on); sort by Type both ways; Columns button can hide and show it; widths persist after restart; a previously reordered table still opens.
- **Model:** Sonnet, low.

## Step 8 — Column Sort Fixes and Faster Table Refresh

- Mining Commodities column sort: a distance of "-" (unknown) fails to parse and becomes 0, so unknown distances sort first in ascending order. Trade's `parse_value` sends unknown values to the end. Make Mining use one shared parse helper.
- `_sort_marketplace_column` re-tags row stripes manually; `StripedTreeview` already re-stripes on move, so that loop can go.
- Clear tables with `tree.delete(*tree.get_children())` instead of a per-row loop, and move the `from app_utils import …` out of the per-row loop in both populate methods (it runs once per row now).
- **Checks:** `check_marketplace`, `check_search_stop`.
- **Dev test:** Galaxy-Wide with Max Results "All", then sort every column both ways; unknown distances stay at the bottom.
- **Model:** Sonnet, low.

## Step 9 — Spansh Nearby Relevance (investigate first)

- `_fetch_spansh_nearby` downloads the 300 most recently updated stations **anywhere** for the commodity (no reference system) and keeps those within 500 LY. It is the slowest source (about 3 s). Outside the bubble it returns almost nothing, and in the bubble it overlaps heavily with Ardent and the EDDN cache.
- The shared raw cache (`("spansh_nearby", …)`, 5 min) was deliberate: Auto Prices reuses it after each jump. A reference-system request would lose that reuse.
- First measure what Spansh adds that the other sources don't (unique `marketId`s after the merge), for bubble and non-bubble systems. A quick test of `reference_system` + distance sort (1 page) returned only 33 stations within 500 LY of Sol; find out why before relying on it.
- Options to compare: keep as is; use a reference-system query only for Near System searches in Commodity Market; skip Spansh nearby when Ardent didn't hit its cap.
- **Model:** Opus, high, with Plan mode. **In-game test needed** if Auto Prices is affected (jump between systems with Auto Prices on).
- **Findings (23 Nov 2026):** Spansh ignores `buying_commodities`/`selling_commodities` (a nonsense name returns the same stations as no filter), so the old query was the 300 newest stations in the galaxy. The "33 stations" came from sorting by distance, which puts carriers with no market date first. The working query is `market: [{name, demand|supply >= 1}]` + `distance` + `reference_coords` (a name Spansh doesn't know returns HTTP 400). The LTD name was wrong (`Low Temperature Diamond`; Spansh says `Diamonds`), so Spansh never returned LTD for stations or carriers. The `market` filter also matches carriers, so `_fetch_spansh_carriers` (1000 newest carriers anywhere) could use the same query: optional follow-up, ask first.

## Step 10 — Save a Price Only If It Is Newer (recommended, found 23 Nov 2026)

- Within one search `_merge_by_freshness` keeps the newest price per `marketId`, but the local cache can still lose a newer price. Both writers into `commodity_prices_data` use a plain `INSERT OR REPLACE` on `UNIQUE(system_name, station_name, commodity_name)` with no date check:
  - the EDDN listener's price write (`eddn_listener.py`, around line 577)
  - `MarketplaceAPI._backfill_eddn_cache` (after every Near System and Galaxy-Wide search)
- Failure cases: a late EDDN message with an older market timestamp (for example a player uploading old journals) replaces a newer price; a search that read the cache finishes and writes back an older winner just after a fresher live price arrived.
- Fix: switch both to `INSERT ... ON CONFLICT(system_name, station_name, commodity_name) DO UPDATE SET ... WHERE <new is newer>` (the bundled SQLite 3.50 supports upsert). Stored timestamps mix formats (`...:39.000Z`, `...:39Z`, maybe `+00:00`), so compare with `julianday()` rather than as text, and let a row with a NULL or unreadable date be replaced. On equal dates keep the stored row. Decide whether a skipped older row may still fill a NULL `system_x/y/z` or `station_type` in the stored row; say which in the commit.
- Search `app/` for every other `INSERT` into `commodity_prices_data` and give it the same rule.
- **Checks:** `check_marketplace`, `check_marketplace_indexes`, `check_eddn_reconnect`, plus a new check: an older listener message and an older backfill row don't replace a newer stored price, a newer one does, mixed timestamp formats compare correctly, and a NULL date is replaced.
- **Dev test:** restart, run a Near System and a Galaxy-Wide search, and check the log has no `Database update error` or `Backfill error`.
- **Model:** Opus, high (writes on the listener thread).

## Step 11 — Galaxy-Wide Spansh Filter (recommended, found 23 Nov 2026)

- `search_buyers_galaxy_wide` and `search_sellers_galaxy_wide` call `MarketplaceAPI._fetch_spansh`, which still sends the `buying_commodities`/`selling_commodities` filter that Spansh ignores (see the step 9 findings). It gets the 300 newest stations anywhere, and only about half of them trade the commodity. That means fewer matches, not stale prices.
- Use the same `market` filter as `_fetch_spansh_nearby` (`demand` for buyers, `supply` for sellers). Keep the galaxy-wide behaviour, with no radius when `max_distance` is 0. Check how `_fetch_spansh` uses `reference_system` today, and whether it then needs `reference_coords` instead (Spansh returns HTTP 400 for names it doesn't know).
- `scripts/check_service_status.py` calls `_fetch_spansh('platinum', 'Sol', 'imports')` directly, so keep that signature or update the check.
- **Checks:** `py_compile`, `check_marketplace`, `check_service_status`, `check_search_stop`. Run the comparison (the Galaxy-Wide rows are capped at 250, so compare the raw counts in the log as well).
- **Dev test:** Galaxy-Wide Sell and Buy for Painite and Low Temperature Diamonds; results still appear and Best Sell looks sane.
- **Model:** Sonnet, medium.

## EDDN Listener Review (22 Nov 2026)

`app/eddn_listener.py` subscribes to the EDDN feed on its own thread and writes prices, station details, Powerplay and system status into `marketplace_cache.db` (WAL mode). An hourly thread deletes data older than 14 days.

Checked and fine:
- The log shows one clean connect per app start, with no errors and no "database is locked" messages.
- The search query uses its index (`idx_commodity_name_lower_updated`).
- The startup cleanup takes 0.04 s.
- No future timestamps are stored.
- All sources store timestamps in the same format.

How coordinates work today:
- Spansh and Ardent rows bring their own coordinates.
- EDDN price messages carry none. The listener reads the `system_coords` table when it saves a price, but **nothing ever writes that table** (0 rows).
- Near System reads the cache through `_fetch_eddn_cache`, which only looks in the bundled galaxy database (89,731 systems) and drops rows it can't place.
- Galaxy-Wide (`add_distances_to_results`) also uses other cache rows, `system_coords` and EDSM.
- The reference system's own coordinates come from the galaxy database, then EDSM. Spansh is never asked for coordinates directly.

Measured on a copy of the dev cache:
- 153,398 price rows. 44,888 of them (1,376 systems) have no coordinates and their system isn't in the galaxy database.
- 8,694 of those rows are less than 1 day old, and 1,197 are Painite, Platinum, Low Temperature Diamonds or Void Opals. Near System searches never show them today.
- Another cache row already holds coordinates for 441 of the 1,376 systems.
- Live feed sample (60 s): 1,296 messages. 51 were price messages (34 with tracked commodities, none from the Legacy galaxy). All 146 jump, location and docking messages carried `StarPos` coordinates.

### Step E1 — Store EDDN Coordinates and Use Them in Near System (recommended)

- In `_process_journal_message`, save `StarSystem` + `StarPos` from FSDJump, Location, CarrierJump and Docked into `system_coords` (`INSERT OR REPLACE`, one row per system). Coordinates belong to the system, never to a carrier (FEATURE_RULES).
- In `_fetch_eddn_cache`, after the galaxy database, also look up `system_coords` and coordinates from other rows of the same system. Reuse the lookup already in `add_distances_to_results` rather than writing a second one.
- Expected effect: more fresh stations in Near System results, mostly outside the bubble and in newly colonised systems. Nothing that shows today should disappear.
- Make the before/after comparison script first (see the risk notes) and check that only stations are added.
- **Checks:** `check_marketplace`, `check_marketplace_indexes`, `check_search_stop`, plus a new check: a journal message with StarPos fills `system_coords`, and a later price row in that system gets a distance.
- **Dev test:** restart, run a Mining Commodities Sell search near Sol or `HIP 67282` (Max Age Any) and one Galaxy-Wide search; after a few minutes `system_coords` holds rows from station events anywhere (no log line, check the table).
- **Model:** Opus, high (writes on the listener thread).

### Step E2 — Reconnect After a Silent Connection (optional)

- The feed sends about 20 messages per second, but the loop never reconnects after receive timeouts. A connection that dies without an error (sleep/resume, network change) would leave the cache going stale with no sign in the log. This hasn't been seen in the logs, but timeouts are only logged at debug level.
- After about 3 minutes with no message, close the socket and reconnect, logging it once at INFO.
- **Checks:** `py_compile`, a unit test with a fake socket that always times out.
- **Model:** Sonnet, medium.

### Step E3 — Ignore Legacy Galaxy Data Everywhere (optional, low value)

- System status already skips Legacy (`_process_system_info_from_event`), but prices, station details and Powerplay don't. None appeared in the sample, so the risk is small. The fix is a 3-line guard using the same check.
- **Model:** Sonnet, low.

## Considered and Left Out

- Merging the near-duplicate Mining and Trade builders and search methods (about 600 lines each): a worthwhile follow-up after step 1, but it is a refactor, so ask first.
- Hardcoded dark colours in the builders (`#1e1e1e`, `#ffffff`): the Modern themes recolour them. Only change them if a theme bug is reported.
- SQLite variable limit in `add_distances_to_results`: the bundled SQLite is 3.50 (limit 32766), so there's no real risk.
- Sell My Hold's 1-second cargo poll: it only reads in-memory data, so it's cheap.
- Stations that stop buying a mineral keep their last price in the cache until the 14-day cleanup. It is shown with its old date and Max Age hides it, so it was left as it is (23 Nov 2026).
- One database connection per EDDN message: about 3 per second, which is acceptable.
- EDDN size cap: the file never shrinks without VACUUM, so above 350 MB it would trim 20% of Powerplay data every hour. Today it's 72 MB with little free space, so this isn't reachable soon. Revisit if the file grows past about 250 MB.

## Risk Notes

- Nothing can be guaranteed safe. Step 0 is the safeguard, together with one commit per step so any step can be reverted on its own.
- Highest risk: 9 (changes which sources feed the results and affects Auto Prices), then 5 (background threads shared with Ring Finder and Star Systems) and 1 (a missed import crashes the tab).
- Step 2 changes results on purpose (more fresh stations). E1 should only add stations; anything lost is a bug.

## Progress

| Step | Status | Commit |
|---|---|---|
| 0 Comparison script | Done (`--quick` smoke run on Painite: identical rows between two runs apart from live changes) | see git log |
| 1 Move to module | Done (55 methods moved unchanged into `commodity_market_tab.py`, main.py 16,638 -> 14,275 lines; py_compile, standalone import and scope-aware scan clean; check_marketplace 28, check_cargo_sell_planner 13, check_marketplace_indexes 14 pass; check_search_stop 25/26, the one error also fails before the move (test mock lacks `tree['columns']` for the sort-arrow reset); dev tested) | see git log |
| 2 Age window | Done, dev tested (checks pass; comparison: Sol 8 h Painite sell 314 -> 819 rows, Platinum 355 -> 778, buy and Colonia unchanged) | see git log |
| 3 Parallel reference-system lookup | Done, dev tested (checks pass; Near Sol searches 2-3x faster, rows unchanged apart from live data) | see git log |
| 4 Carrier page sharing | Done, dev tested (checks pass; real carriers still appear with Station = Fleet Carrier). Found a separate bug: settlements labelled as carriers, see "Carrier Label Fix" | see git log |
| Carrier Label Fix (found in step 4) | Done, dev tested (checks pass incl. new settlement check; near Wregoe MD-K d8-38 carrier-labelled rows 349 -> 168, all real carriers) | — |
| 5 Powerplay fill-in | Done, dev tested (log showed 4 older fill-ins stopping, no errors; per-table generation stops older fill-ins at the next search and skips their row update; Spansh answers reused for 5 min, failures retried; only Commodity Market calls this helper now, Ring Finder uses its own backfill; check_search_stop 32 incl. 6 new, check_marketplace 28, check_ring_finder_search 51 pass) | see git log |
| 6 Hardcoded text | Done, dev tested in German (checks pass; removed dead status text, banner and unused `_open_edtools_market`; follow-up: Mining and Trade price columns show "Price (CR)" in the header and plain numbers in rows, Multiple Prices unchanged) | see git log |
| 7 Trade parity | Done, dev tested (py_compile, check_marketplace 28 pass) | see git log |
| 7b Station Type in Multiple Prices | Done (checks pass; Type column shown in the dev app; saved column orders without it get Type inserted after Station) | see git log |
| 8 Sort and refresh | Done, dev tested (checks pass; unknown values sort to the end on Mining like Trade; a new Mining search now clears the old sort arrow and direction, which made the first header click land on either order) | see git log |
| 9 Spansh nearby | Done, dev tested (LTD search and remote system OK); in-game Auto Prices test pending (user chose fix everywhere; commodity + radius query around the search system, LTD name fixed; comparison only adds stations, e.g. Sol 8 h Painite sell 823 -> 971, Colonia 8 h Platinum 15 -> 30, losses were age-outs; cost: no reuse across jumps, outside the bubble searches up to about 1 s slower; check_marketplace 29 incl. 1 new, check_search_stop 32, check_cargo_sell_planner 13, check_ring_finder_search 51, check_service_status 15, check_marketplace_indexes 14 pass) | see git log |
| 10 Save only newer prices | Done, dev tested (one shared upsert `EDDNListener.PRICE_UPSERT_SQL` for the listener and the search backfill, newer-only rule also in the unused `marketplace_finder.py`; prices, date and source change only for a newer report (julianday() compare, equal dates keep the stored price, a stored row with no readable date is replaced, a report with no date never replaces a dated one); station details are not prices: any report may fill a missing type, coordinates or arrival distance, and a report with type Unknown never erases a known one. First version skipped older rows entirely, which stopped search write-backs saving the type/LS merged in from Ardent/Spansh, so it was changed during the dev test. The '?' Pad/Type rows seen in Galaxy-Wide were older cache-only stations with no type, not caused by this step. New `check_price_newest_wins` 12 pass; `check_marketplace_indexes` 14 pass after two fixtures got an update time newer than their seed rows; `check_marketplace` 29, `check_eddn_reconnect` 2, `check_search_stop` 32, `check_cargo_sell_planner` 13 pass. `Backfill error` is a console print, not in the log) | see git log |
| Station Details Fill (found in step 10) | Done, dev tested (cached rows with no LS or type borrow them from the same station's other rows, same system only so a carrier's LS never follows a jump; journal `Bernal` = Ocellus and Spansh `Dodec Starport` / `Asteroid base` now map to known types, so their pad shows; docking reports with `LandingPads` store the real pad size. Cache read on a copy: LTD galaxy-wide no LS 534 -> 371, Unknown type 167 -> 105, pad ? 352 -> 275, no slowdown. Left: about 5% of rows are stations seen only in live price reports; filling them needs an online lookup per station (Spansh or EDSM), not done because it slows searches. `check_marketplace_indexes` 16 incl. 2 new, `check_price_newest_wins` 12, `check_marketplace` 29, `check_search_stop` 32, `check_cargo_sell_planner` 13, `check_eddn_reconnect` 2, `check_ring_finder_search` 51 pass) | — |
| 11 Galaxy-Wide Spansh filter | Done, dev tested (`_fetch_spansh` now sends the `market` filter, `demand` for buyers and `supply` for sellers, plus a `distance` filter only when a radius is set; Galaxy-Wide callers pass no radius so nothing else changes; signature unchanged; comparison run skipped, results looked fine; `check_marketplace` 29, `check_service_status` 15, `check_search_stop` 32 pass) | — |
| E1 EDDN coordinates | Done, dev tested (first minutes after restart: 348 systems stored, 834 of 864 new EDDN price rows saved with coordinates; checks pass incl. 2 new; comparison only adds stations, e.g. Sol Any Painite sell 4674 -> 5004, Colonia unchanged; losses were age-outs between runs. Coordinates are stored only for station events or systems with price records, because all jumps would add ~100k systems a day) | — |
| E2 EDDN reconnect | Done, dev tested (network off 5 min: reconnect logged at 20:26:40 after 180 s; reconnects after 180 s of silence, logs once at INFO; new `check_eddn_reconnect` 2 pass, `check_marketplace_indexes` 14 pass) | — |
| E3 Legacy guard | Done (checks pass; one guard in `_process_message` skips all Legacy messages; dev tested on a throwaway database with fake Legacy and Live prices and journal messages: only the Live ones were stored; no real Legacy message seen in the live feed) | see git log |
