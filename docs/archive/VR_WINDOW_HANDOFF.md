# VR window: handoff

**Finished 31 Dec 2026.** Built, checked, tested by the user and committed for v5.9.4. Still a beta until VR players have confirmed it.

## Goal

Add one optional window that VR players can show in their cockpit with a tool such as Desktop+, OpenKneeboard or ED Overlay Board. It shows the last prospector result, cargo and Auto Prices.

Background: [VR_AUDIT.md](../audits/VR_AUDIT.md), and Codex's review of it, [VR_AUDIT_REVIEW.md](../audits/VR_AUDIT_REVIEW.md). Where they disagree, follow this plan, which was updated after the review.

Read first: `AGENTS.md`, `docs/UI_RULES.md`.

## Settled

- The user agreed to build the VR window. A native SteamVR overlay is not part of this.
- The OBS test passed on 31 Dec 2026, so the window can be built.
- The VR window works when "Enable Text Overlay" is off (agreed 31 Dec 2026). See step 3 for what that includes.
- The window title is "VR Mining Panel" (agreed 31 Dec 2026).
- The user confirmed the model (Opus, high effort) and the start of the build, so don't ask again.
- The background stays solid, and the window ignores the app's UI Scale: it has its own text size (agreed 31 Dec 2026).
- The existing text and cargo overlays keep their look and behavior.
- No new dependency. Windows only.
- The user has no headset and knows no VR player yet. They will ask for testers when there is a beta, so the window stays marked as beta until VR players have confirmed it.

## Order of work

1. **Done 31 Dec 2026, passed.** OBS test with a throwaway window.
2. **Done 31 Dec 2026.** Correct the VR answer in the FAQ.
3. **Done 31 Dec 2026.** The user answered yes to both questions below.
4. **Done 31 Dec 2026, not committed.** Window built and connected. See "Step 4: what was built".
5. **Done 31 Dec 2026, not committed.** `scripts/check_vr_window.py` (23 checks, real windows, temporary settings) and the documentation. The checks were confirmed to fail on eight deliberate faults in a copy of the code.
6. **Done 31 Dec 2026.** The user tested on a flat screen. Then move this file and `VR_AUDIT_HANDOFF.md` to `docs/archive/`, correct the links to them in the audit and its review, and commit once.

## Step 4: what was built

- **`app/vr_window.py`:** `VrWindow` (`app.vr_window`) plus the pure functions `fit_blocks`, `fit_text` and `prospector_block`. Every public method is wrapped by `_isolated`, which logs through `app._log_overlay_error_once` and carries on.
- **Settings:** `vr_window_enabled`, `vr_window_text_size` and `vr_window_geometry`. Handlers are in `app_preferences.py`, the controls at the top of the Overlay page (Windows only).
- **Shared code:** `cargo_text_lines()` in `overlays.py`, `_cargo_overlay_figures()` in `main.py`, `_enhanced_overlay_text()` in `prospector_overlay.py`, `_rank_overlay_prices()` and `vr_price_rows()` in `best_minerals_view.py`.
- **Opening:** `_restore_window_geometry` calls `vr_window.apply` after 700 ms. `SetWindowPos` shows the window without activating it, behind the game when the game has focus.
- **Clearing:** `set_system()` runs on `FSDJump`, `CarrierJump` and `Location`. A `Location` in the same system, or the first one after the start, clears nothing.
- **Cargo block:** left out only until the game has reported any cargo. After that an empty hold shows as empty, as on the overlay.
- **Too little room:** minerals, cargo rows and prices become "+3 more", longest block first. Headings, remaining share, content and core stay. A long station name is shortened before its system.

**Tried so far, with isolated settings:**

- The desktop cargo overlay text is the same as before for 7 holds in both languages. `scripts/fixtures/cargo_overlay_text.json` holds the text saved from the old code and `cargo_overlay_holds.py` the holds; use both in the check script.
- Same window after content and text size changes; no tool window, layered or topmost style; geometry saved and restored; X turns the setting off, closing does not; late prices ignored; a jump clears old data.
- `smoke_startup.py` passes with the window off and on. **Focus at app start:** the splash screen and main window take it from another program with the VR window off too. The VR window opened later and did not take it. Any lost focus at app start is therefore existing behavior and not part of this task.
- `check_cargo_tracking.py` and `check_best_prices_view.py` pass. `check_settings.py` has 1 error (`_start_exit_watchdog` missing in a test stub) that also occurs in the committed code.

**Not tried:** anything with the real game or a capture tool, the settings page on screen, and the 2-second refresh with real mining data.

## Step 1: OBS test

No capture tool has been tried with a window like this yet. OBS is the best check without a headset: OpenKneeboard says a window that OBS can capture with its "Windows 10" method will generally work there too. It does not prove that the panel shows up inside Elite in VR.

Write a small script in the scratchpad, not in the repo, and don't import any app code. It opens:

- a small main window, and
- a second window built as described under "Window requirements", with a clock and a counter that change every second.

The user has Streamlabs Desktop 1.22.6, not OBS Studio. Its **Window Capture** settings have **Window**, **Capture Method** and **Window Match Priority**. The method to choose is **Windows 10 (1903 and up)**, not Automatic (confirmed from a screenshot).

Tell the user before starting the script, because it opens windows on their screen. Then give them these steps:

1. In OBS, add a **Window Capture** source and set the capture method to **Windows 10**. Is "VR Mining Panel" in the window list?
2. Is the whole window visible, with a solid background and moving numbers?
3. Put another window, or Elite, completely in front of it. Do the numbers in OBS keep moving?
4. Minimize the small main window. Do they still keep moving?
5. Close the script and start it again. Does OBS find the window by itself?

| Result | What to do |
|---|---|
| 1 to 4 work | Continue |
| 5 fails | Continue, but tell players to pick the window again after a restart |
| Any of 1 to 4 fails | Stop and report what failed |

**Result, 31 Dec 2026 (Streamlabs Desktop 1.22.6, Windows 10 method):**

- Steps 1 to 4 passed. As expected, the panel disappears from the capture while the panel itself is minimized, and returns when it is restored.
- Step 5 passed only with **Window Match Priority** set to **Window title must match**. With the default, "Match title, otherwise find window of same type", Streamlabs switched to EliteMining's main window when the panel closed, and stayed there after the panel came back. Every Tk window has the same type (`TkTopLevel`), so the VR window and the main window will always be mixed up this way. Matching by executable should have the same problem, because both windows belong to `EliteMining.exe` (not tested).
- The README section must therefore tell players to match by exact window title. How Desktop+, OpenKneeboard and ED Overlay Board match windows has not been checked.
- **Focus, for step 4:** the test panel was created withdrawn and shown with `ShowWindow(hwnd, 4)`, yet it was the foreground window 3 seconds after the script started. The script had just opened its own main window, so this may not be caused by the call itself. Find out which before relying on that method.

## Step 2: FAQ

- `wiki-content/Troubleshooting-&-FAQ.md:166-167` says "Yes, EliteMining fully supports VR mode. Text overlays position correctly and VoiceAttack commands work normally." Say instead that announcements and VoiceAttack should work in VR, but the text overlays show only on the monitor.
- The README links to `FAQ.md` in the main folder, which says nothing about VR. Add the same answer there.
- Mention the VR window only once it has been released.

## Step 3: questions, both answered yes

1. **Should the window work when "Enable Text Overlay" is off?** AGENTS.md makes that the master switch for every overlay. **Yes**, because VR players will want the desktop overlays off. This also means:
   - Add the exception to that rule in AGENTS.md.
   - The voice commands that turn the text overlay on and off affect only the desktop overlays.
   - These options must stay usable while the VR window is on, even if the desktop overlays are off: cargo value, time to full, and in-system prices only. They are greyed out today (`_apply_overlay_enabled_state` and `_apply_cargo_line_state` in `app_preferences.py`).
2. **Is "VR Mining Panel" fine as the window title?** **Yes.** Don't use "EliteMining" in it. The VoiceAttack profile sends commands to a target with that name, and a second window might receive them.

## Window requirements

| Requirement | Why |
|---|---|
| Ordinary `tk.Toplevel` with title bar and taskbar button; no `overrideredirect`, `-toolwindow`, `-transparentcolor` or `transient()` | Capture tools need to find it in their list |
| Not a dialog: no `grab_set`, `focus_force`, topmost or lift loop, despite the dialog rules in `UI_RULES.md` | It must never get in the way of the game |
| Fixed title, the same text in both string files | Tools find the window again by its title |
| One window that stays open; only its text changes, also when the text size changes | A closed or hidden window drops out of the headset |
| Ignores the game focus, supercruise and mining session rules | It must keep showing whatever the player does |
| Must not take focus from the game when it opens, including at app start | Elite may ignore the controls without focus |
| Solid dark background from the theme, light text, no outline | Transparency is lost in capture |
| Large text: start with 20, 24 and 28 as Small, Normal and Large | An estimate; VR testers decide the final sizes |
| Never resizes itself to fit its content. The player can resize it; size and position are saved | A changing size makes the panel jump in the headset |
| Text that doesn't fit is cut off cleanly, for example "+3 more" | Long German names, a full hold, or the largest text |
| Closing it with X turns the setting off. Closing the app does not | Otherwise it returns after X, or is gone after a restart |

**Opening without taking focus.** In a separate test, `deiconify()` took focus, and creating the window withdrawn and showing it with `ShowWindow(hwnd, 4)` did not. That test did not cover the real app start, where the splash screen, main window and startup prompts can take focus too. So:

- Create the window after the settings are loaded and the main window is in place (`_restore_window_geometry`, called from `app_startup.py:31` and `main.py:2197`).
- Use the outer window handle, and check that Tk still draws and resizes the content after `ShowWindow`.
- Compare an app start with the VR window off and on, to see which window took focus.

**Position.** If the saved position is not on any connected screen, open the window on the main screen. The check for the main window (beyond ±10,000 pixels) doesn't notice a disconnected monitor, so don't copy it.

## Content

Three blocks, in this order. Leave out an empty block. When all are empty, show one line such as "Waiting for mining data".

1. **Last prospector result.** Always the enhanced text, also in Standard mode and for asteroids below the threshold. Follow the "show all" setting. Keep it until the next result, and clear it on arrival in another system.
2. **Cargo.** The same information as the cargo overlay, following its value and time-to-full options.
3. **Auto Prices.** The system they were looked up for as a heading, then the top 5 minerals: mineral, price, station, and the station's system when it is a different one. Clear them on arrival in another system and when Auto Prices is turned off.

## Where it was connected (done)

Line numbers are from v5.9.3, so search by name. Paths are in `app/`.

| What | Where | Note |
|---|---|---|
| New module | `vr_window.py` | Window class plus the text it shows. Keep new code out of `main.py` where possible |
| Close | `_on_close` (`main.py:1924`) | Next to the overlay cleanup |
| Prospector text | `_show_prospector_overlay_or_standard` in `prospector_overlay.py` | Has all the data. Reuse `_format_enhanced_overlay` and `_format_enhanced_overlay_ex`. Update the VR window before the overlay mode is checked |
| Cargo text | `CargoTextOverlay.update_cargo` (`overlays.py:803`) | Share only the line building (from `lines = []` to `message = ...`). Its headings and "Empty" are fixed English text: pass translated labels in for the VR window and leave the overlay's output as it is |
| Cargo refresh | `_periodic_integrated_cargo_update` (`main.py:1589`, every 2 s) | T/hr, time and value are worked out inside the condition for the desktop overlay (from line 1681). Work them out before it, when either window needs them |
| Prices | `_present_auto_prices` (`best_minerals_view.py:1201`) | Update right after `_show_best_prices`, before the "Show on overlay" and supercruise conditions |
| Price lines | `_build_prices_overlay_text` (`best_minerals_view.py:41`) | Lines are made for a 1300-pixel width. Reuse the ranking and the in-system option, not the layout |
| Clearing old data | `_check_journal_event_for_auto_search` (`ring_finder_auto.py:43`), on `FSDJump` | Must run before the early return for Auto-Search and Auto Prices both off. A system without known hotspots never reaches `_present_auto_prices` (`_prefetch_prices_lookup` returns early), so the new prices can't be relied on to replace the old ones |
| Settings | Overlay page in `general_settings_tab.py` (from line 360) | New group "VR window (beta)": on/off, text size, one sentence of explanation. Mention that prices need Auto-Search and Auto Prices |
| Load and save settings | `app_preferences.py`, next to `_save_text_overlay_preference` | Use `update_config_values`. Off by default |

- **Late prices:** ignore prices that arrive for a system the player has already left.
- **Errors:** give the VR window its own error handling. A failure there must not stop the 2-second refresh or the desktop overlays, and the other way round.
- **UI thread:** make all window updates there; from a journal event, use `after(0, ...)`.
- Skip a redraw when the text has not changed.
- New strings go in both `strings_en.json` and `strings_de.json`.

## Checks

One new script, `scripts/check_vr_window.py`, with config isolated in a temp file:

- **Window:** it has a title bar and none of the tool window, layered or topmost styles, and stays the same window after content and text size changes.
- **Cargo overlay unchanged:** save its text for a few typical holds before the change, and compare with that saved text afterwards. Don't compare the shared function with itself.
- **Desktop overlays off:** the VR window still gets prospector results, and cargo with T/hr, time and value.
- **Prospector:** below threshold, Standard mode without speech, and "show all" on and off.
- **Prices:** cleared on a jump to a system without hotspots and when Auto Prices is turned off; late prices for the previous system are ignored.
- **Errors:** a failing VR window update leaves the desktop overlays and the refresh running.
- **Closing:** X turns the setting off, closing the app doesn't. Size and position are restored, also with a saved position on a missing screen.

Also run `check_cargo_tracking.py`, `check_best_prices_view.py` and `check_settings.py`, plus `py_compile` on changed files.

**For the user, on a flat screen:**

1. Turn the VR window on and start Elite. Do the ship controls work without clicking the game first?
2. Restart EliteMining while Elite has focus. Does Elite keep focus? If not, does it also lose it with the VR window off?
3. Repeat the OBS steps with the real window while firing prospector limpets.
4. Turn "Enable Text Overlay" off. Does the VR window keep working, including T/hr and value?
5. With Auto Prices on, jump to a system with known hotspots, then to one without. Do the old prices disappear?
6. Do the normal text and cargo overlays look and behave as before?

## Documentation

1. **README:** a short "Using EliteMining in VR (beta)" section:
   - **Try first:** pin the normal EliteMining window with SteamVR's own window tools. That needs no beta and no extra program.
   - **SteamVR:** Desktop+ if more control over placement is needed.
   - **OpenComposite:** ED Overlay Board. Say that it adds a component that loads into OpenXR games.
   - **Elite's Oculus mode:** the tools above don't work there. The headset's own option to pin a window may work, but is untested.
   - Say which setups are confirmed by players. At first that is none.
   - Do not minimize the VR window; it can sit behind the game.
   - If the tool lets you choose how it finds the window, match the exact window title. Otherwise it may show EliteMining's main window after a restart.
   - Turn Auto-start and Auto-end on, and Prompt when full off. Saying "End mining" opens questions that need the mouse.
   - Ask VR players for feedback.
2. **FAQ:** add the VR window to both answers.
3. **Patch notes:** one sentence in the next version's file. Done in `PATCHNOTES_v5.9.4.md`, which assumes the next version is 5.9.4. The release date there is still `[DATE]`: `update_version.py` doesn't fill it in when the file already exists.
4. **ARCHITECTURE.md:** add the new module and update the verified revision.

## VR testers

The user posts the request once there is a beta. Send testers "List 2" from [VR_AUDIT.md](../audits/VR_AUDIT.md), and also ask them to:

- Pin the normal main window with SteamVR's own tools and compare it with the VR window.
- Give the headset, connection, how Elite runs in VR, Windows version, and the capture tool with its version.
- Check whether the ship controls still work after they touch the panel, and whether the game stutters.

Aim for at least one player on SteamVR and one on OpenComposite or ED-UP.

## Not part of this task

- "End mining" and bookmarks by voice without dialogs, and spoken cargo status (phase 3 in the audit).
- Ship presets by voice, which don't work today (`va_bridge.py:315-326`).
- A SteamVR or OpenXR overlay of our own.

When finished, move this file and `VR_AUDIT_HANDOFF.md` to `docs/archive/`. The audit and its review stay in `docs/audits/`.
