# "Where can I sell my cargo?" voice command and plotting replies — handoff

Status: built and reviewed on 1 January 2027, all checks pass. The user tested the installed build in VoiceAttack and the game: all tests passed.

The user finished testing the earlier v5.9.5 features on 1 January 2027 and all tests passed, so this can start. Background: [NEAREST_SEARCH_HANDOFF.md](NEAREST_SEARCH_HANDOFF.md).

Target release: v5.9.5 (settled by the user, not the next release).

Recommended model: Opus, high effort (threading, VoiceAttack contract, several components). No Plan mode: this file is the plan.

## Found in the user's test (1 January 2027)

"Plot option one" after a cargo search plotted to the first jump of the route planned earlier. The app picked the right buyer, but the path sent with `-PassedText` arrived empty in VoiceAttack (2.2.0.9), so "Plot next waypoint" read `routeNextSystem.txt`. **Plot in game** had the same fault since v5.9.3. Fixed with the internal command `((Plot selected system))`, which reads `routePlotSystem.txt`. Tested this way: plan a route first, then plot a buyer, a hotspot and a right-click **Plot in game**; each must go to its own system.

## Decided after the test (1 January 2027)

- The voice help in Nearest and Sell My Hold now says: "To hear the answers, turn on Voice Feedback in the VoiceAttack tab." Added after the tested build, so it needs one more build.
- No Voice Feedback switch in those two views: the same switch would also silence the mining callouts, and a separate one would be a second setting for one thing. It stays off by default.
- Three options stay the maximum, with no setting and no "more options" command. If players ask, Nearest can show five and still read out three; the profile already accepts options 4 and 5.

## Goal

With cargo in the hold, the player asks where to sell it, hears up to three numbered options, and plots to one. Voice starts the existing **Sell My Hold** search and reads out its answer. It is not a second finder.

KISS and YAGNI, as in the Nearest handoff: reuse what exists, no event system or base classes, nothing for later ideas.

**Out of scope:** "Find best price for [mineral]", spoken status commands (limpets, time until full, cargo value), new Sell My Hold filters, VR window, Linux speech and overlay.

## Settled decisions

- The command opens the Market tab and its Sell My Hold page, then searches from the **current system**.
- It uses the filters set in Sell My Hold: radius, large pads, exclude carriers and price age.
- "Repeat results", "Plot option [1..5]" and "Plan route to option [1..5]" stay as they are and apply to the **latest** list, hotspots or buyers. So the profile gets one new command.
- Speech gives the payout as an estimate and the distance, without system or station names. The overlay also lists system, station and price age.
- A two-stop option says so. "Plot option" plots to its first stop.
- Mention when a price is old.
- Short replies for: searching, empty hold, no buyers found, current system unknown, search failed, still searching, option not in the list.
- Voice Feedback off silences the speech only; the overlay follows its own settings. Same as Nearest.

Example: "Option 1, about 45 million credits, 38 light years."

### Plotting replies (added by the user on 1 January 2027)

- "Plot option two" answers "Plotting route to option two." "Plan route to option two" answers "Planning route to option two." Both lists, hotspots and buyers.
- Only voice requests are answered. Right-click **Plot in game** and **Plot in Route tab** stay silent.
- Same rules as the other replies: Voice Feedback off silences the speech, and the overlay follows its own settings.
- Say it only when plotting really starts. If it can't start, only the reason is given, never both.

## Proposals

All settled on 1 January 2027 as written. One stop and Quick sale share a number when they are the same plan, and the system name is shown but not spoken.

1. **Phrase:** "Where can I sell my cargo", with "Sell my cargo" as a second phrase. Command text: `SEARCH:SELL`.
2. **Reference system:** put the current system in the Sell My Hold field, as its **Use Current System** button does. The field is saved, so this replaces the system the player had typed. The table and the spoken answer then always match.
3. **Old price:** say it when the oldest price in an option is more than a day old.
4. **Latest list:** the last search started, by voice or by button, in either view.
5. **Route to a two-stop option:** "Plan route to option" plans through both stops, as the page's own button does.
6. **Numbers in the table:** show the option number in front of the name in the Option column ("1. One stop"), so it stays right when the table is sorted.
7. **System name in the plotting reply:** speech says the option number, the overlay shows the system name too ("Plotting route to option two: HIP 21750"). This follows the settled Nearest rule that speech leaves out system names. The user wrote "Plotting route to ....", so ask whether they want the name spoken.

## Findings

Line numbers are from before the work started (`852e8de`).

| What | Where |
|---|---|
| Sell My Hold page, search, worker and results | `CargoSellPlanner` in `app/cargo_sell_planner.py`: `search()` 307, `_worker()` 334, `_complete()` 355 |
| The options | `build_plans()`, same file, 57. Returns `one_stop`, `quick_sale` and sometimes `two_stops`, each with `total`, `sold`, `unsold`, `distance`, `legs`, `stops`, `sales` |
| Cargo minus limpets and mission cargo | `sale_cargo()` 25, `_cargo()` 289 |
| Use Current System | `_use_current_system()` 295 |
| Route through one or two stops | `_plot_selected_route()` 414, then `RouteTab.plot_sale_route()` |
| Creating the page | `_build_marketplace_tab()`, `app/commodity_market_tab.py:33`. The notebook is `self.market_sub_notebook`; the page's frame is a local variable and needs to be kept to select it |
| Opening the Market tab | `switch_to_tab('commodity_market')`, used by `TAB:MARKET` in `app/va_bridge.py` |
| Voice commands | `SEARCH` branch, `app/va_bridge.py:252`. `REPEAT`, `PLOT` and `ROUTE` call `ring_finder` directly today |
| Spoken and overlay replies | `_nearest_reply()` in `app/nearest_view.py` |
| Option list and its checks | `NearestResults` in `app/nearest_search.py` |
| Price age text | `format_relative_age()`, `app_utils.py`; each sale's `row['updatedAt']` |

### Traps

1. **`search()` stops a running search.** It doubles as the Stop button, so a second voice request would cancel the first and start nothing. Voice needs its own handling: reply "still searching".
2. **A failed or stopped search never reaches `_complete()`.** `SearchControl._finish()` only writes to the page's result line, so voice would stay silent. Every outcome needs a reply. `SearchControl` is shared, so don't change it for the other views.
3. **A late search can look new.** `SearchControl.complete()` reads the search number when the search ends, not when it starts. Make sure an old one can't answer for a new one.
4. **The first two options can be the same station.** `one_stop` and `quick_sale` are often the same plan. List it once, or the player hears the same option twice.
5. **An empty hold and an unknown system share one message** (`sell_hold.empty`). Voice needs to tell them apart.
6. **Cargo can change during or after the search.** The page shows "changed" but keeps the results. The option list must come from the search, not from the live hold.
7. **Distance can be unknown** (`None`) for two-stop options, and some cargo may stay unsold (`unsold`). Say how much is left over when it isn't zero.
8. **Payouts are estimates**, and bulk sales can pay less. Keep "about" in the speech.
9. **Fleet carriers** may refuse docking. They are excluded by default.
10. **Speech reads long numbers badly.** Round to millions, or thousands below one million. Check the German wording too.
11. **"Plot option" can fail after the first check.** `plot_in_game()` in `app/route_tab.py` checks VoiceAttack, then `_dispatch_plot_waypoint()` checks 150 ms later that the game is in front. Give the "Plotting" reply after both, just before the command is sent. The app can't tell whether the game accepted the route, so never say "route set".
12. **"Plan route to option" can do nothing without saying so.** `ShipRouteTab.plot_to_system()` returns silently when a route is being plotted, and `_plot()` shows its errors only in the Route tab. A voice request needs a spoken reason instead.
13. **Shared keys break in-game plotting.** If W and D are both UI Panel Up/Right and Galaxy Cam Translate Forward/Right, the map opens but the search box never gets the focus. Found on the user's own bindings on 1 January 2027: a key setup matter, not an app bug.

## Build order

1. Make "the latest list" shared: `REPEAT`, `PLOT` and `ROUTE` go to whichever view searched last. Nearest must behave exactly as before. Keep it to one attribute on the app, no framework.
2. Voice search in Sell My Hold, with every reply from the list above.
3. Opening the tab and page.
4. The plotting replies for both lists.
5. The profile command, in `COMMAND_ELEMENT_ORDER`. See the `.vap` rules in `AGENTS.md`. Edit `EliteMining v5.9.5-Profile.vap`; its version stays 5.9.5.
6. A help line with the phrases on the Sell My Hold page, like the one in the Nearest view.

## Checks

Extend `check_cargo_sell_planner.py`, with no network and with config isolated:

- A voice search fills the page and replies, without system names in the speech.
- Empty hold, unknown system, no buyers, failed search: one reply each.
- A second request during a search doesn't stop it.
- The same plan listed once.
- Two stops: said in the reply; "Plot option" goes to the first.
- After a hotspot search and then a cargo search, "Plot option one" goes to the buyer, and the other way round.
- "Plot option" and "Plan route to option": one reply when plotting starts; only the reason when VoiceAttack is closed, the game isn't in front, or a route is already being plotted. Right-click plotting stays silent.
- Searching with the page's button still works as before and stays silent.
- Voice Feedback off: overlay only.

Also run `check_nearest_search.py`, `check_voiceattack_controls.py`, `check_va_reference.py`, `check_route_planner.py` and `check_search_stop.py`.

Independent read-only review before reporting done. Log it in `SUBAGENT_REVIEW_TRIAL.md`.

## Wrap-up

- README (command table and Sell My Hold section), `Doc/EliteMining VoiceAttack Commands.docx` and its PDF, `docs/ARCHITECTURE.md`, and the v5.9.5 patch notes, including the command list under the profile heading. Don't edit the patch notes while a build is running.
- The user has to re-import the profile, also if they already imported v5.9.5, and rebuild the installer.
- Move this file to `docs/archive/` when finished.

### Test (user)

1. With mined cargo on board, say "Where can I sell my cargo". Compare the spoken options with the page.
2. Say "Plot option one", then "Plan route to option one". Each is answered before it plots.
3. Say "Find nearest Platinum", then "Plot option one": it must go to the hotspot, not the buyer.
4. Say it again with an empty hold.
5. Turn Voice Feedback off and repeat step 1: overlay only.
