# Plot in game from the table menus — handoff

Status: finished 29 Dec 2026 for v5.9.3. The user accepted it as tested for now; plotting with the game and VoiceAttack running was not separately confirmed.

As built: `add_plot_in_game_item()` in `app_utils.py` adds the item (hidden on Linux and when VoiceAttack has no data folder, see `can_plot_in_game()`). After the first test the user asked for popups instead of messages near the table, so `ShipRouteTab.plot_in_game()` shows `centered_info_dialog`. It checks VoiceAttack before switching to the game, so the popup doesn't open on top of it. The Route tab's own button keeps its inline message. It is hidden by the same `can_plot_in_game()` check.

## Goal

Right-click menus that have "Plot route" get two items instead:

| Order | English | German | Does |
|---|---|---|---|
| 1 | Plot in game | Im Spiel ansteuern | New: opens the galaxy map and plots to that system, like the Route tab's in-game button |
| 2 | Plot in Route tab | Im Tab Route planen | What "Plot route" does today (`route_tab.plot_to_system`) |

## Settled decisions

- Change every menu that has "Plot route", not only Hotspots.
- Write the system to its own file, `Variables/routePlotSystem.txt`. Never write `routeNextSystem.txt` for this: that would replace the next waypoint of a route being followed.
- Don't switch to the Route tab or touch the active route for "Plot in game".
- Several rows selected: no "Plot in game", only "Plot in Route tab".
- VoiceAttack not running, or game not in front: show the existing `route.voiceattack_required` / `route.game_focus_required` texts near the table the player clicked in.
- Sell My Hold, "Two stops" row: "Plot in game" goes to the first system. The button only gets the new "Plot in Route tab" text. This is Claude's default, so don't ask the user again; they will judge it when testing.

## What was found

- **No `.vap` change is needed.** The "Plot next waypoint" command reads the file named in its passed text (`~passedText1`) and uses `routeNextSystem.txt` only when nothing is passed. Read from the profile XML, not tested in VoiceAttack.
- Existing flow, in `ShipRouteTab` (`app/route_tab.py`): `_plot_next_in_game` calls `focus_game_window()`, waits 150 ms, then `_dispatch_plot_waypoint` checks `is_game_focused()` and `_send_plot_waypoint` calls `VAProcessManager.send_command("Plot next waypoint", passed_text=<file path>)` in a daemon thread.
- `_dispatch_plot_waypoint` and `_plot_next_in_game` both stop when there is no active route, so they can't be called as they are.
- `app._write_var_text(name, text)` writes atomically to the Variables folder.
- `app._show_notice(label, msg, fg=...)` needs a label, and the Route tab's own `self.notice` is hidden when the player is on another tab.

## Suggested approach

1. In `route_tab.py`, split the focus, wait and send steps into one method that takes the file path and a notice label. The existing Route tab button keeps using it with `routeNextSystem.txt`.
2. Add `RouteTab.plot_in_game(system, notice=None)` beside `plot_to_system`: write `routePlotSystem.txt`, then call the shared method.
3. Add the menu item at each place below.
4. Strings, in both `strings_en.json` and `strings_de.json`: add `context_menu.plot_in_game`, and change the text of `context_menu.plot_route`.

## Places that use `context_menu.plot_route`

| File | Where | Note |
|---|---|---|
| `ring_finder_actions.py` | ~67, ~204, ~316 | Hotspots; items are looked up through `_ctx_idx`, command and state set per click |
| `ring_finder_actions.py` | ~232 | Multi-select menu: "Plot in Route tab" only |
| `best_minerals_view.py` | ~394 | Best Prices |
| `best_mining_view.py` | ~193 | Where to Mine |
| `acquisition_view.py` | ~197 | Acquisition |
| `merit_miner_view.py` | ~187, ~546 | `entryconfigure` finds the item by its label; the new item needs the same enable/disable |
| `surface_mining_view.py` | ~215 | Surface Mining |
| `commodity_market_tab.py` | ~893, ~928 | Mining and Trade tables |
| `multi_mineral_tab.py` | ~215 | |
| `prospector_panel.py` | ~3218 | `_add_location_actions`, shared menu helper; keeps its disabled state for unknown systems |
| `cargo_sell_planner.py` | ~184 (button), ~444 (menu) | A plan can have two stops |

## Still to work out (no user input needed)

- Which label shows the warning in each view: look for each view's existing notice or status label.

## Checks and wrap-up

- `py_compile` on changed files, then `scripts/check_route_planner.py` and `scripts/check_route_status.py`. Isolate config.
- Test that `routeNextSystem.txt` is unchanged after a direct plot while a route is active.
- User tests in game: plot from Hotspots with the game running, with VoiceAttack closed, and with a route active.
- Patch note in `docs/patchnotes/PATCHNOTES_v5.9.3.md`: one short sentence.
- Check `docs/ARCHITECTURE.md` (VoiceAttack file exchange) for the new variable file.
- When finished, move this file to `docs/archive/`.
