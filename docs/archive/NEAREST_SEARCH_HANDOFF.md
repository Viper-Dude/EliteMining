# Nearest mining location search — handoff

Status: finished on 1 January 2027 for v5.9.5, not committed yet. The user tested the installed build in game: all tests passed, including "Plot option two". Plotting first failed because W and D were shared between the UI Panel and Galaxy Map camera keys; separate camera keys fixed it (see FAQ.md). Follow-up: [SELL_CARGO_VOICE_HANDOFF.md](../plans/SELL_CARGO_VOICE_HANDOFF.md), also for v5.9.5.

Target release: v5.9.5 (confirmed by the user).

Recommended model: stage 1 Sonnet, high effort (well specified, no UI or threading). Stage 2 Opus, high effort (threading, VoiceAttack contract, several components). No Plan mode: this file is the plan. Start a fresh chat between stages.

## Goal

A player asks for the nearest known hotspots of one mineral, by voice or from the app, and gets a short list to pick from and plot to. It extends the existing Hotspots search; it is not a second finder.

## Working principles

KISS and YAGNI, in planning and implementation:

- Reuse what exists. Add a function or module only when the agreed scope needs it.
- No event system, plugin layer, base classes, result-count setting or hooks for later ideas.
- Handle future requirements when they become actual requirements.

## Scope

| Stage | Content | Done when |
|---|---|---|
| 0 | User tests **Plot in game** with the game and VoiceAttack running | It plots to the right system several times in a row |
| 1 | Search logic and its checks, no UI and no VoiceAttack | Checks pass |
| 2 | Nearest view, speech, overlay, voice commands, both plotting options, docs | User has tested it in game |

If stage 0 fails, fix plotting before stage 2. Stage 1 can go ahead either way.

**Out of scope:** VR window, known overlaps, "Route set" confirmation, spoken Where to Mine results, spoken status commands (limpets, time until full, cargo value), Linux speech and overlay.

## Settled decisions

### Search

- One ring per system: the one with the most hotspots of the mineral. List the systems nearest first.
- Pristine rings only, for every mineral (user, 1 January 2027). Spansh filters on it too; a ring whose reserve neither source knows is left out.
- Platinum: Metallic rings only, never Metal Rich (user, 1 January 2027; `RING_TYPE_FOR_MINERAL`). Other minerals search every ring type. No spoken ring type for now.
- Three results by default: one constant, passed to the search as an argument.
- Search both sources in this order:
  1. Search local data and reduce it to one ring per system.
  2. With at least three systems, ask Spansh only up to the **third system's** distance. Count systems, not rings. Round the limit up so a tie is not cut off.
  3. With fewer than three, ask Spansh up to the full range.
  4. Merge, treat the same system and ring as one, reduce to one ring per system again, sort by distance, keep three.
- If Spansh fails or times out, still show the local results and say they come from local data only.
- Say "nearest known", never just "nearest".
- Voice searches start from the current system. Searches in the app start from the Reference System, like the other views in the tab.
- Maximum range: 200 LY, the largest distance the Hotspots tab offers. One constant.

### Newer searches win

- Each search gets its own number when it starts. A finished search is dropped without table, speech or overlay output unless its number is still the newest.
- A new search clears the old results at once, so "Plot option two" can never use the previous list.

### Nearest view

- A seventh view in the Hotspots view buttons, always visible. This replaces the earlier idea of showing it only once there are results, because players without VoiceAttack need it to start a search.
- It has a mineral dropdown, a Find button, the table and a result line with the mineral, the start system and whether only local data was used.
- Columns: option number, system, distance, ring, ring type, hotspots, reserve, LS. The option number stays with its row when the table is sorted.
- Right-click: **Plot in game** and **Plot in Route tab**, as in the other views.
- Voice results appear here too. A voice search opens the Hotspots tab and this view, and doesn't change Hotspots filters or results. A help line under the table lists the voice commands.

### Voice commands

| Phrase | Command file text | Does |
|---|---|---|
| Find nearest [mineral] | `SEARCH:NEAREST:<mineral>` | Searches, then replies |
| Repeat results | `SEARCH:REPEAT` | Speaks and shows the list again |
| Plot option [1..5] | `SEARCH:PLOT:<n>` | Plots in game |
| Plan route to option [1..5] | `SEARCH:ROUTE:<n>` | Opens the Route tab and plots there |

- Options 1–5 are accepted from the start, so raising the count to five needs no profile re-import.
- Minerals: the 13 hotspot minerals. "LTD" also works for Low Temperature Diamonds.

### Replies

- Only voice requests are spoken and shown on the overlay. A search started in the app shows its results in the view only.
- Speech leaves out system names: "Option one, 32 light years, metallic ring, three hotspots." An unknown ring type is left out. The overlay lists the names.
- Each of these gets a short reply: searching, no results in range, local data only, current system unknown, no results yet, still searching, option not in the list, plotting failed.
- Example for a missing option: "There is no option four. Choose one to three."

### Existing preferences

- Speech uses the player's voice and volume through `announcer.say()`. There is no general on/off switch for the app's speech.
- **Voice Feedback** (VoiceAttack tab, `toggle_vars["Voice Feedback"]`) also controls these replies: when it is off they are not spoken, and the overlay still shows them. Check it only where these replies are spoken, not in `announcer.say()`, so prospector announcements and all other sounds stay as they are.
- Overlay: "Enable Text Overlay" controls it. It also follows the normal display time and the "hide in supercruise" and session rules, with no exemption like Auto Prices has.

## Done: open the Nearest view on a voice search

Agreed and built on 1 January 2027, in `_nearest_voice_search()`. Script-checked only.

- "Find nearest ..." opens the Hotspots tab and its Nearest view, like "Find best mining system" does (`SEARCH:BEST_MINING_SYSTEM` branch in `app/va_bridge.py`: `switch_to_tab('hotspots_finder')`, then `_bm_show_view()`). Hotspots filters and results stay unchanged.
- Only for the search command. "Repeat results" and "Plot option" were not discussed: leave them.
- A mineral that isn't recognised should not switch anything.
- The user rebuilds; the patch notes must not be edited while the build runs.

## Stage 1 result

- `app/nearest_search.py`: `find_nearest(finder, mineral, system, count, is_cancelled)` returns `(rows, local_only)`. `NearestResults` holds the list: `start()`, `is_newest()`, `finish()`, and `option(n)`, which gives `'searching'`, `'no_results'` or `'not_listed'`.
- `ring_finder_search.py`: `on_error` and `timeout` on the Spansh search, `ignore_search_filters` on the local search. Defaults behave as before.
- Spansh timed live on 1 January 2027: 0.7–0.8 s. Nearest reads one page only, with a 10 s timeout.
- `scripts/check_nearest_search.py` passes (15), as do the ring finder, search stop, view, route planner and VoiceAttack checks.

For stage 2:

- `mineral` is the English database name ("Void Opals", "Low Temperature Diamonds").
- Rows are the normal search rows: `distance` is text, Spansh `ring` names include the system name, and an unknown `reserve` is `''` or `'-'`.
- Pass `is_cancelled=lambda: not results.is_newest(number)`, and wait for `db_ready` in the worker as `_search_worker()` does.
- The Voice Feedback check from the list under Checks is still to write.
- `EliteMining v5.8.0-Profile.vap` was replaced on 1 January 2027 and checked against the committed one: same 309 commands, but it has joystick bindings (28 commands), keyboard shortcuts (19) and a changed Reset Headtracker command (Left Alt+F12 to TrackIR instead of a mouse click). Other action changes are editor numbering and captions. Settled with the user: build stage 2 on this file. The Reset Headtracker change is intentional (their own command and a TrackIR example), and `scripts/VA Profile/clear_keybinds.py` removes the bindings when a new profile version ships.

## Stage 2 result

- `app/nearest_view.py` has the view, the worker, and the spoken and overlay replies. The `SEARCH` branch in `va_bridge.py` only calls it. `plot_in_game()` takes a `notify` function.
- `find_nearest()` got an optional `coords`, so a voice search uses the journal's position when no database knows the system.
- The seventh button made the view row too wide: it clipped the Columns button. `SegmentedSelector` got `fit_labels`, used only by this switch, so each button is as wide as its own text.
- The four commands were added to the v5.8.0 profile, after "Find best mining system". The file has no BOM, and neither does the committed one.
- Patch notes are in v5.9.5.
- The profile is now `EliteMining v5.9.5-Profile.vap` (checked: 313 commands, the four new ones included), and `VA_PROFILE_VERSION` is set to 5.9.5.

Checked with scripts, and in an isolated copy of the app with the network blocked: the commands reach the view, and Hotspots stays unchanged (before the voice search opened the view). Not checked: VoiceAttack itself, speech, the overlay over the game, and plotting.

### Stage 2 test (user)

1. Re-import the profile. Say "Find nearest Platinum". If nothing happens, look in the app log for "unknown mineral": then `{CMDSEGMENT:1}` is not filled in by the Write Text action.
2. Say "Find nearest LTD" and "Find nearest Low Temperature Diamonds".
3. Say "Plot option two", then "Plan route to option one".
4. Say "Plot option five" with three results: it should name the valid options.
5. Say "Find hotspots" and "Find best mining system": both must still do their own job.
6. Turn Voice Feedback off and repeat step 1: overlay only.

## Findings

Line numbers are from commit `781bd03`.

### Search code

| What | Where |
|---|---|
| Local search, already sorted by distance, ignores its result limit | `_search_user_database_first()`, `app/ring_finder_search.py:1278` |
| Spansh search, sorted by distance, 500 bodies a page | `_search_spansh_with_filters()`, `app/ring_finder_search.py:796` |
| Both together | `_get_hotspots()`, `app/ring_finder_search.py:1173`. It can't use the local distance to limit Spansh, so call the two searches directly |
| Example of a view using the local search | `_reverse_search_worker()`, `app/best_mining_view.py` |

Local searches took 0.05–0.3 s at 50–200 LY around Sol (measured November 2026). Spansh has not been timed.

### Traps

1. **Hotspots filters leak into the local search.** `_get_user_database_hotspots()` reads `self._favourites_search` and `self._mined_search_systems`, left over from the last Hotspots search. After a Favourites Only or Mined Only search, Nearest would look only at those systems. Add an optional argument that ignores them and keep the default behaviour.
2. **A Spansh failure looks like "nothing found".** `_search_spansh_with_filters()` catches errors and returns the rows it has. The caller needs to know it failed.
3. **The Spansh search writes to the Hotspots result line** (`status_var`). Nearest must not do that. One optional argument could cover traps 2 and 3.
4. **Spansh waits up to 30 s.** That is long for a spoken reply. Time it live first, then pass a shorter timeout if needed.
5. **`SearchControl` doesn't protect against a restart while running.** `complete()` reads the search number when the old search finishes, not when it started, so an old result would pass as new. Take the number at the start and give it to the worker.
6. **Distances are text** ("32.4") in both result lists. Convert before comparing.
7. **Ring names differ between sources:** Spansh includes the system name. Normalise them before matching, as `_get_hotspots()` does.
8. **Reserve is missing on some local rows.** When both sources have the ring, fill it from Spansh.

### Plotting

- `ShipRouteTab.plot_in_game(system)` (`app/route_tab.py:492`) shows a popup when it fails. `_focus_game_and_plot()` already takes a `notify` function, so let `plot_in_game()` accept one too. Voice requests pass the spoken and overlay reply.
- It writes `routePlotSystem.txt`, so a route being followed isn't touched.
- It was never separately confirmed in game (`docs/archive/PLOT_IN_GAME_HANDOFF.md`), hence stage 0.
- `route_tab.plot_to_system(system, source_view=...)` opens the Route tab and shows its own errors there. It does nothing while another route is being plotted.

### View and VoiceAttack

- View list and tooltips: `app/ring_finder_ui.py:614-634`. Views are built around line 964.
- Switching: `_on_results_view_click()` and `_apply_results_view()`, `app/best_minerals_view.py:1069-1142`. Nearest also goes in the `_lock_hotspot_filters()` list there.
- Search button and Enter: `_search_active_view()`, `app/ring_finder.py:1902`.
- Voice commands: the `SEARCH` branch of `_execute_va_command()`, `app/va_bridge.py`. Commands arrive in upper case.
- The profile already uses `{CMDSEGMENT:1}` for one bracketed list ("Set firegroup for weapons to [...]"), but only in conditions. Confirm in VoiceAttack that it also works in a Write Text action before building the other commands.
- "Find hotspots" and "Find best mining system" already exist. Check that VoiceAttack tells "Find nearest ..." apart from them.

## Files

- New `app/nearest_search.py`: search order, merging and the result list. No Tk, speech, overlay or VoiceAttack code.
- New `app/nearest_view.py`: mixin for `RingFinder` with the view, the background thread and the spoken and overlay replies.
- Small changes: `ring_finder_search.py` (optional arguments), `ring_finder.py`, `ring_finder_ui.py`, `best_minerals_view.py`, `route_tab.py`, `va_bridge.py`, both string files, the `.vap` profile.

`va_bridge.py` only turns a command into a call. Only in-game plotting needs VoiceAttack.

## Stage 0 test (user)

1. Start the game and VoiceAttack with the EliteMining profile. Be in normal space or supercruise.
2. In Hotspots, right-click a result and choose **Plot in game**. Check that the route goes to that system.
3. Repeat with a long system name, such as a "Col 285 Sector" one.
4. Repeat while following a route from the Route tab. Its next stop must stay the same.
5. Repeat while docked.

Result: passed on 1 January 2027, as part of the stage 2 test.

## Checks

New `scripts/check_nearest_search.py`, with no network and with config and databases isolated:

- Several rings in one system count as one result, including when setting the Spansh distance.
- A closer Spansh system replaces a local one.
- Fewer than three local systems: Spansh gets the full range.
- The same ring from both sources appears once.
- Spansh failure: local results, marked as local only.
- An old search finishing late changes nothing.
- A previous Favourites Only or Mined Only search has no effect.
- Options 0, 4 and 5 with three results, and any option with none or during a search: a reply and no plotting.
- Hotspots filters, results and result line stay unchanged.
- Voice Feedback off: no spoken reply, the overlay still gets it, and other announcements still speak.

Also run `check_ring_finder_search.py`, `check_search_stop.py`, `check_best_mining_view.py`, `check_best_prices_view.py`, `check_route_planner.py`, `check_voiceattack_controls.py` and `check_va_reference.py`.

Independent read-only review before reporting stage 2 done (threading and VoiceAttack contract). Log it in `SUBAGENT_REVIEW_TRIAL.md`.

## Wrap-up

- Follow the `.vap` rules in `AGENTS.md`, including element order, and remind the user to re-import the profile.
- Update the README (commands and Hotspots views), `Doc/EliteMining VoiceAttack Commands.docx` and its PDF, `docs/ARCHITECTURE.md` and the patch notes.
- Move this file to `docs/archive/`.

## Related bug, not part of this task

Where to Mine uses the same local search, so trap 1 should affect it too: after a Favourites Only or Mined Only search in Hotspots, it would look only at those systems. Found by reading the code, not reproduced. Ask the user before fixing it.
