# Reports Tab Audit Fixes — Handoff

Start a new session with: "Read docs/plans/REPORTS_AUDIT_HANDOFF.md and do the fixes in order."

## Context

The audit was done on 29 Nov 2026 (read-only) and covered Mining > Reports: `app/reports_tab.py`, `app/report_details_view.py`, `app/report_analysis.py`, `app/mineral_prices_dialog.py`, the Reports strings, `scripts/check_report_details.py`, and the Reports code still in `app/prospector_panel.py`. The audit changed no code. Line numbers below are from that date, so search by function name, because the files have changed since.

Read first: `AGENTS.md`, `docs/FEATURE_RULES.md` (Mining Sessions and Reports), `docs/UI_RULES.md` (Dialogs, Tables), `docs/MAIN_SPLIT_HANDOFF.md`.

The user's dev data has 441 reports in `app/Reports/Mining Session/`. Every timestamp is naive local time, there are no duplicate timestamps, and the CSV header is the 17 `CSV_FIELDS` with no extra columns. Treat this data as read-only. Checks must use temp folders and never write `app/config.json`.

## Settled decisions (do not change)

- There are two ratings: Session performance (T/hr) and Ring quality (tons per asteroid 70% + hit rate 30%). Limits are blended by cargo share. T/hr is compared with the player's own history once there are `HISTORY_MIN_SESSIONS` sessions with the same main mineral and ship.
- The table ranks all sessions together, or only one mineral's sessions when Source is By Commodity (the existing `_matches_commodity` rule: core minerals match on presence). Report Details rank tiles are per mineral. Sessions under `MIN_RANK_SECONDS` get no rank and sort last.
- Credits per hour uses one price per mineral, galaxy-wide by default or near the current system. Prices update only manually.
- Core and laser sessions share one T/hr ranking.

## Step 0 — Move first (no behaviour change)

Per `docs/MAIN_SPLIT_HANDOFF.md`, first move the Reports-only methods that steps 2, 10 and 11 change from `prospector_panel.py` into `ReportsTabMixin` in `reports_tab.py`, unchanged: `_rebuild_csv_from_files_tab`, `_force_rebuild_and_refresh`, `_export_csv`. Leave `_update_csv_with_session` (session stop) and `_auto_rebuild_csv_on_startup` in `prospector_panel.py`. Then run `py_compile`, a scope-aware undefined-name scan (`symtable`) of `reports_tab.py`, and `check_report_details.py`. Add a progress row "4e" to the handoff table. Don't make a separate commit.

## Fixes, in order

1. **Comment save from the table corrupts the report text** (`_update_comment_in_text_file`, reports_tab.py ~2745-2828; also reached from the Details "Edit comment" button via `_edit_comment`).
   - `re.sub` uses the comment as its replacement string, so `C:\Users` or `2\3` raises `re.error` and a typed `\n` becomes a newline. The pattern also stops at the first blank line, so editing a multi-paragraph comment leaves the old paragraphs behind (verified).
   - Fix: build the new content with `_replace_section(content, 'SESSION COMMENT', comment.split('\n'))`, or `_remove_section` when the comment is empty, from `report_details_view.py`. Write with `_atomic_write_text(..., allow_fallback=False)`.
   - Also write the txt before the CSV (as `save_report_corrections` does), so one failed write doesn't leave the two disagreeing. If the CSV write then fails, put the old txt back.

2. **CSV rewrites aren't atomic and can wipe the index.** Affected writers: `_update_comment_in_csv` (reports_tab.py ~2727), `delete_selected` inside `_create_reports_panel` (~1002-1012, one full rewrite per selected row), `_rebuild_csv_from_files_tab` (two writes), and `_update_csv_with_session` (prospector_panel.py ~3402).
   - Each opens the file with `'w'` (truncate) and uses `DictWriter` with the default `extrasaction='raise'`. Any extra key (a CSV saved from Excel, or a malformed line giving a `None` key) raises after the truncation, which leaves an empty index.
   - Fix: route all of them through `write_csv_rows()` / `read_csv_rows()` from `report_details_view.py` (atomic, `extrasaction='ignore'`), keeping the 17-field order. Delete removes every selected timestamp in one write. Keep dropping `total_finds` as today.

3. **Tons per asteroid has two definitions.**
   - The table's Tons/Asteroid and Total Hits columns (`_refresh_reports_tab`, ~2195-2263 and ~2320-2326) use the txt "Total Material Hits", which counts an asteroid once per mineral. The Rank by Tons per asteroid (`row_metrics` in report_analysis.py) and the Details tiles use `total_hits()` = asteroids × hit rate. In the user's data, 70 of 441 sessions differ by more than 10%, and the Rank #1 isn't the top row by the column.
   - Recommended fix (the user may override): make the table columns use `ra.total_hits(None, hit_rate, asteroids)` and `ra.tons_per_asteroid(...)`, the same as `row_metrics`, so table, rank and Details agree. Keep `core_hits` as it is.

4. **Every refresh re-reads all report files.** `@lru_cache(maxsize=256)` on `_read_session_report` (mining_statistics.py:24) is smaller than 441 reports, and the refresh reads them in the same order each time, so there are 0 cache hits (measured 0.6-1.5 s per pass on the UI thread).
   - Fix: raise it to `maxsize=2048`.
   - Also make `_get_unique_ships_from_csv` reuse `self._reports_ship_by_ts` (built in `_refresh_reports_tab`) when present, instead of resolving every ship again.

5. **The header-sort lookup rebuild isn't needed** (`sort_tab_col`, reports_tab.py ~396-414, "CRITICAL: Rebuild tab session_lookup after sorting"). `Treeview.move()` keeps item IDs, so the id→session map is still valid. The rebuild is O(n²), runs on every refresh with a saved sort, and maps rows with the same minute, duration, system and ring to the first session. Delete the block, and `reports_tab_original_sessions` with it.

6. **Summary "best t/hr" counts short sessions** (`_update_reports_summary`, ~2420-2446), against FEATURE_RULES. Skip sessions shorter than `ra.MIN_RANK_SECONDS` for `best` only. Count, tons and average stay as they are.

7. **Reports column widths** (`save_column_widths_tab`, ~529-545): `core_hits` is missing from the saved list, it saves config on every click, and it has 3 debug `print`s. Add `core_hits`, save only when a width actually changed (compare with the last saved dict, as `setup_column_visibility` does with `persist_widths`), and remove the prints. Keep the config key `mining_analysis_column_widths`.

8. **Deselect on empty click is lost**: `<Button-1>` at ~854 (`handle_single_click`) replaces the binding at ~547. Call `self._deselect_on_empty_click(event, self.reports_tree_tab)` at the start of `handle_single_click` (or bind with `add='+'`), keeping the comment-cell `"break"`.

9. **By Commodity main mineral** (`_matches_commodity`, non-core branch ~1322-1330) splits only on `;`, so rows using `, ` (43 in the user's data) read only the first mineral. Replace the parsing with `ra.expand_material_name(primary) == selected` where `primary = ra.main_mineral(ra.minerals_from_breakdown(cargo_raw))`, comparing case-insensitively. The core-presence branch stays.

10. **Rebuild CSV does double work**: `_rebuild_csv_from_files_tab` already refreshes Reports and Statistics, and `_force_rebuild_and_refresh` refreshes both again. Remove the second pair. Remove the `print("[REBUILD...` debug lines, including the two printed per CSV row. Don't move the rebuild to a thread in this task.

11. **Hardcoded English and dialog rule breaks**:
    - the comment "Update Failed" texts in `_edit_comment` (~2547-2564);
    - the rebuild error `Toplevel` in `_force_rebuild_and_refresh` (no `withdraw()`, default colours);
    - `messagebox.showerror("Rebuild Failed", ...)`;
    - the `_export_csv` dialogs ("Export Complete", "Export Failed") and the `asksaveasfilename` title "Export Session Data".

    Replace the dialogs with `centered_info_dialog` / `centered_yesno_dialog` from `ui/dialogs.py`, and move every string into `strings_en.json` and `strings_de.json` (section `reports`, natural German, `{placeholders}` identical). `_set_status` texts are log-only, so leave them.

12. **"vs average" includes the session itself** (`session_comparison`, report_analysis.py ~425-443). Recommended fix (the user may override): compute `average_tons` and `count` from the other full-length sessions, excluding `current`. Keep `best_tph` including the current session, so 100% means it is your best.

13. **Dead code**: remove `_edit_cell_tab`, `_edit_comment_tab`, `_edit_comment_inline`, `_edit_body`, `_update_body_in_csv`, `_update_body_in_text_file` and `_on_date_filter_changed` from reports_tab.py. Grep `app/` and `scripts/` first to confirm none has callers (none did at audit time). Leave `_ensure_comment_and_eng_cells`, `_get_comment_by_timestamp` and the extra `.set()` calls alone.

14. **Tests**: add focused cases to `scripts/check_report_details.py`, in temp folders with config patched:
    - the table comment save with a backslash comment and a two-paragraph comment, then re-reading via the rebuild's comment regex;
    - CSV writers that keep all rows when a row has an extra key;
    - multi-row delete in one write;
    - table Tons/Asteroid equals `row_metrics` `tpa`;
    - summary best skips short sessions;
    - `_matches_commodity` with a `, ` breakdown;
    - `session_comparison` excluding self;
    - `best_price` ignoring demand under `MIN_DEMAND`;
    - `history_limits` cut points.

    Also patch `reports_tab._load_cfg` in `ViewChecks.setUp` so the tests don't depend on the user's saved sort and Rank by.

## Editing and validation

- Keep each file's existing line endings: check CRLF/LF before patching (`report_analysis.py` and `strings_*.json` were LF in the working copy). For multi-line patches, use a script outside the repo that asserts one match each.
- After each step, `py_compile` the changed files. At the end, run `app\.venv\Scripts\python.exe scripts\check_report_details.py` plus a failure-path check for the CSV writers (step 2). Run no other check scripts unless a changed file is used by them.
- Don't run the app, build, or touch the real Reports folder or `app/config.json`.
- Report what was and wasn't verified. The user restarts the app and tests the UI.
- Add one patch-note line per player-visible fix to `docs/patchnotes/PATCHNOTES_v5.7.7.md` under "Bug Fixes" (plain player language, headline only): comment saving, faster Reports with many sessions, Tons/Asteroid matching rank and details, Core Hits width remembered, best T/hr ignoring short sessions. Internal items (dead code, atomic writes, tests) get no patch note.
- Don't commit. The user commits once when the task is done.

## Not verified by the audit

- Visual appearance (themes, Modern recolouring, dialogs).
- Real in-app refresh time; only the file reads were timed in a script.
- Whether `_update_csv_with_session` can run at the same time as a UI-thread CSV write.
- German wording beyond spot checks.

## Progress

| Step | Status |
|---|---|
| 4e (Step 0) Move rebuild/export into reports_tab.py | Done; py_compile, symtable, 23 checks |
| 1 Save comments without corrupting report text | Done; py_compile |
| 2 Write the CSV index atomically | Done; py_compile |
| 3 Align Tons/Asteroid and Total Hits | Done; py_compile |
| 4 Reuse cached reports and ship names | Done; py_compile |
| 5 Keep row lookups when sorting | Done; py_compile |
| 6 Exclude short sessions from best T/hr | Done; py_compile |
| 7 Persist Reports column widths on change | Done; py_compile |
| 8 Deselect on empty click | Done; py_compile |
| 9 Recognize comma-separated cargo | Done; py_compile |
| 10 Refresh once after rebuild | Done; py_compile |
| 11 Localize and center Reports dialogs | Done; py_compile |
| 12 Compare with other sessions | Done; py_compile |
| 13 Remove unused Reports editors | Done; py_compile |
| 14 Add regression and CSV failure-path checks | Done; py_compile, 33 Reports checks, and CSV failure-path check passed |
