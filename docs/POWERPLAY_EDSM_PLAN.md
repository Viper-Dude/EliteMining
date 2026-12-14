# EDSM PowerPlay data: plan

Status: built 14 Dec 2026, checks and a live download passed, not yet tested in the app. One addition to the table: with several powers, a newer file entry also keeps `~none~` when the state matches.

## Goal

Fill gaps and refresh stale PowerPlay data with EDSM's daily file, without ever writing it over what the app already has.

## The file

`https://www.edsm.net/dump/powerPlay.json.gz`: about 3.7 MB, rebuilt nightly (seen at 03:42 UTC on 14 Dec), covers the last 30 days.

- Fields: `name`, `power`, `powerState`, `date`, plus ids, coordinates and faction data.
- One entry for each power present in a system. **No controlling-power field.**
- States: Unoccupied, Exploited, Fortified, Stronghold.
- On 14 Dec 2026: 94,813 entries, 47,887 systems, 61,260 entries dated since the 10 Dec tick.
- Most local rows were older than the tick (6,271 of 43,176 since it), so freshness matters as much as gaps.
- No documentation was found, so the format can change without notice.

## 0. Fix first (existing bugs, independent of the file)

- `_batch_get_powerplay`: `IN (...) COLLATE NOCASE` still matches case-sensitively. Use `system_name COLLATE NOCASE IN (...)`, return the keys as the caller spelled them (all spellings asked for), and pick the newest row when stored names differ only in case.
- `_store_powerplay_batch`: it replaces rows unconditionally, so an older Spansh entry can overwrite newer local data when the local power name is blank. Inside the write transaction, re-read the stored row. If it is newer, only fill a blank power name (never `~none~`) when the state matches, keeping its state and date.

## 1. Store: new module `app/edsm_powerplay.py`

- Own database `edsm_powerplay.db` in the app data folder (`get_app_data_dir()/data`), WAL mode.
- One row per system: name (primary key, `COLLATE NOCASE`), controlling power, state, powers (JSON), updated (ISO, UTC). Plus a row recording the file's `Last-Modified`.
- One entry for a system: its `power` is the power name. Several entries: the name is blank and all go in powers. For Unoccupied the name means the power present, as the app already does with Spansh.
- Import only entries dated since the last tick (Thursday 07:00 UTC). Treat `date` as UTC. Skip entries with a missing or invalid date.
- Parse and validate everything before writing. Keep the old rows if the download or parse fails, fewer than 90% of entries have the needed fields, or the file has fewer than 10,000 entries in total. A few bad entries are skipped.
- Replace all rows and the download record in one transaction.
- Store power names through `_normalize_power_name`.

## 2. Download

- A daemon thread started from `main.py` next to the EDDN listener. No Tk calls.
- At start and then hourly: ask for the file's `Last-Modified` and download only when it changed.
- Use the app's usual User-Agent, a timeout, and `tracked_request('edsm', ...)`.
- A failure is logged and retried at the next hourly check.
- On by default, no new setting and no new UI text.

## 3. Reading: newest wins

Merge inside `SystemFinderAPI._batch_get_powerplay` and `_get_powerplay_from_cache`. The other reads of `system_powerplay` support writes and stay unmerged. File rows older than the last tick are ignored here too. Short read timeout, since some callers are on the UI thread.

| Case | Result |
|---|---|
| Only one side has the system | That side |
| File entry newer, one power | File |
| File entry newer, several powers, same state, own power name is among them | File's date and state, own power name kept |
| File entry newer, several powers, otherwise | File's state, no power name |
| Own data newer or equal | Own |
| Own power name blank, file has one power for the same state | Fill in the name, keeping own date |

- `~none~` in own data means "confirmed no controller". An older file entry must not fill it.
- The merge is for reading only. Nothing from the file is written to `system_powerplay`.

## 4. Inara

`fetch_and_store_powerplay_from_inara` returns its own value. Run both of its return paths through the merged read, keeping `system_info`, so the value shown after opening Inara matches the next search. Its current-time stamp for undated pages stays as it is.

## 5. Checks

New `scripts/check_edsm_powerplay.py`, using temporary databases only:

- Every row of the table above, plus `~none~`, mixed time formats and names differing in capitalisation.
- Entries before the tick ignored, including around the Thursday 07:00 boundary.
- One entry and several entries for a system.
- Older Spansh entry against a newer stored row.
- File data never appears in `system_powerplay` after a Spansh or Inara write.
- Failed, truncated, malformed, too-small and interrupted imports keep the old rows.
- Missing or locked file database, and no EDDN cache path, leave today's behaviour unchanged.
- Inara return value.

Then run the existing checks that use PowerPlay data: best mining, surface mining, acquisition, ring finder search, star systems, marketplace, marketplace indexes, search stop and merit miner.

## 6. Finish

- Make sure git ignores `edsm_powerplay.db`. The installer and ZIP list their data files, so it is not shipped.
- One patch note line: "PowerPlay information is filled in for more systems and refreshed daily."
- Add the file to `docs/ARCHITECTURE_NOTES.md`.

## Limits and risks

- Searches find the same systems as today. The file only fills in PowerPlay details and filters for them.
- A single-entry controlling power matched local data in 820 of 833 cases.
- With several entries, the known controller was among them in 2,507 of 2,524 cases.
- Spansh lookups continue as before in Commodity Market and Hotspots.
- From the Thursday tick until the next nightly file, the file adds nothing.
- How much this adds beyond Spansh during live searches has not been measured.
