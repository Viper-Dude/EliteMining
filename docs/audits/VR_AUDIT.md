# VR audit

31 December 2026, v5.9.3 code. Research only; nothing was changed. Brief: [VR_AUDIT_HANDOFF.md](../archive/VR_AUDIT_HANDOFF.md).

**Evidence marks**

- **[C]** read in our code. Paths are relative to `app/` unless they say otherwise.
- **[M]** measured on this PC with a throwaway script outside the repo.
- **[S]** stated by a linked source.
- **[H]** assumption; needs a test in a headset.

## Summary

EliteMining does not work fully in VR today. Sound and voice commands do. **Nothing we draw on screen reaches the headset by itself**, and the usual tools for showing a desktop window in VR will most likely not offer our overlays in their list.

**Recommendation: add one optional "VR window", plus a short setup guide (options A and B).** It is an ordinary titled window with a solid dark background and large text, showing the last prospector result, cargo and prices. Players show it in the cockpit with a tool they may already have. It needs no new dependency, covers more VR setups than a native SteamVR overlay, and most of it can be checked on a flat screen. Consider a native SteamVR overlay (option C) only if testers ask for it.

**Do these first, whatever you decide about VR:**

1. The wiki says "Yes, EliteMining fully supports VR mode. Text overlays position correctly" (`wiki-content/Troubleshooting-&-FAQ.md:166-167`). The overlay part is wrong and should be corrected.
2. Saying "End mining" opens a question that needs the mouse and takes focus away from the game. Auto-end avoids it, and the guide should say so.

## How Elite Dangerous runs in VR

A headset does not show the Windows desktop. The game sends a picture for each eye to a *VR runtime* (the headset's driver software), and only that runtime, or something hooked into the game, can add a panel on top. A "topmost" desktop window is on top of the monitor only.

Elite supports two VR interfaces, OpenVR (SteamVR) and Oculus, and not the newer OpenXR standard ([forum](https://forums.frontier.co.uk/threads/a-few-quick-vr-things.618890/page-2), [ED Overlay Board](https://github.com/Reddisch/ED-Overlay-Board)) [S]. Players therefore use one of four routes, and the route decides which overlay tools work:

| Route | SteamVR overlay tools and option C | OpenXR overlay tools |
|---|---|---|
| 1. SteamVR | Yes | OpenKneeboard also supports [Elite through SteamVR](https://openkneeboard.com/compatibility/games/) [S] |
| 2. Elite's Oculus mode | [No](https://store.steampowered.com/app/1068820/OVR_Toolkit/) [S] | OpenKneeboard lists [Elite as unsupported here](https://openkneeboard.com/compatibility/games/) [S] |
| 3. [OpenComposite](https://gitlab.com/znixian/OpenOVR), which replaces SteamVR | [No](https://forums.frontier.co.uk/threads/has-anybody-managed-to-run-opencomposite-and-another-software-like-ovr-toolkit.614428) [S, forum] | Yes, for example [ED Overlay Board](https://github.com/Reddisch/ED-Overlay-Board) [S] |
| 4. [ED-UP](https://github.com/characterecho-sean/ed-unofficial-patch) (formerly EDVR), an unofficial graphics patch with its own OpenXR session | Only if SteamVR is the active OpenXR runtime [H] | Probably [H] |

- Official VR covers the ship and SRV; on foot is a flat screen. ED-UP adds unofficial on-foot VR [S]. Mining happens in the ship or SRV, so this hardly affects us.
- Audience: 1.58% of Steam users had a VR headset in [November 2026](https://vr.org/articles/steam-frame-november-survey-8-76-percent-vr-share-falls-1-58-2026) [S]. The share among Elite players is unknown and probably higher.
- Windows Mixed Reality headsets stopped working with [Windows 11 24H2](https://www.uploadvr.com/windows-11-24h2-kills-windows-mr-support/) [S]. Ignore them.

## 1. What works today

| Feature | In VR | Reason | Fix |
|---|---|---|---|
| Journal tracking, sessions, reports, hotspots, database | Works | Reads files, no screen needed [C] | None |
| Spoken prospector results | Works | `prospector_panel.py:2526-2538` [C] | None |
| Limpet warning when undocking | Works | `limpet_reminder.py:51-59` [C] | None |
| VoiceAttack mining sequences and Voice Feedback | Works | Keys go to the game, which must have focus [C, H] | None |
| Auto-start, Auto-end | Works | Auto-end asks nothing: `prospector_panel.py:2088-2090`, `session_lifecycle.py:556-574` [C] | Recommend both in the guide |
| Voice commands that start, pause or cancel a session, or load an announcement preset | Works | `va_bridge.py:328-366` [C] | None |
| Ship presets by voice | Unusable | No phrase in the shipped VoiceAttack profile, and the function the bridge looks for does not exist (`va_bridge.py:315-326`) [C] | Choose the preset before putting the headset on |
| Plot next waypoint by voice | Works | Handled in the VoiceAttack profile [C, H] | None |
| "End mining" by voice | Limited | Asks about the refinery, then a comment: `session_lifecycle.py:573-584, 677-684` [C] | Use Auto-end, or see question 3 |
| Voice commands that switch tabs | Limited | They work, but the player cannot see the result (`va_bridge.py:279-313`) [C] | Mirror the main window |
| Main window (searches, market, routes, reports) | Limited | A normal window, so tools can mirror it, but its text is small [C, H] | Guide: UI Scale 150% |
| "Bookmark this location" by voice | Unusable | Opens a form to type in: `va_bridge.py:258-265` [C] | Later: save without the form |
| Prospector text overlay | Unusable | Desktop window only | VR window |
| Cargo overlay | Unusable | Desktop window only | VR window |
| Auto Prices overlay | Unusable | Desktop window only | VR window |
| Prompt when full | Unusable | Needs a mouse click; off by default (`app_preferences.py:246`) [C] | Keep off in VR |

### Overlays

There are two overlay windows, and "Enable Text Overlay" is the master switch for both. `prospector_overlay.py` has no window of its own; it formats text for the first one.

| Overlay | Shows | Appears | Settings |
|---|---|---|---|
| `TextOverlay` (`overlays.py:164`) | Prospector result, standard or enhanced (`prospector_overlay.py:44-59`) | On each prospector result (enhanced), or only when an announcement triggers (standard); 5-30 s | Mode, show all, brightness, color, size, duration |
| Same window | Auto Prices (`best_minerals_view.py:1213-1221`) | After a jump, while in supercruise; 10-60 s | Show on overlay, own duration |
| Same window | Previews while changing settings (`app_preferences.py:688-746`) | On change | None |
| `CargoTextOverlay` (`overlays.py:664`) | Cargo, T/hr, time to full, value, materials | Always; refreshed every 2 s (`main.py:1692`) | Cargo overlay, value and time lines |

Both also follow "Only when game is focused" (on by default, `app_preferences.py:761`), "Hide in Supercruise" and "Only during Mining Session" (`main.py:1623-1677`). Auto Prices ignores the last two.

**None of it can reach the headset directly [C].** Both are Tk desktop windows, and no code in the app talks to a VR runtime. Mirroring them with a tool also fails, for four reasons:

1. **Not in the tool's list.** Our overlay style is a "tool window" with no taskbar button [M]. OpenKneeboard says a window [usually has to appear in the taskbar](https://openkneeboard.com/faq/third-party-developers/) to be captured, and names this exact style [S]. EDMC Modern Overlay had the [same problem](https://github.com/SweetJonnySauce/EDMCModernOverlay/blob/main/docs/plans/standalone-mode-support.md) and added a "standalone mode" to solve it [S].
2. **Transparency is lost.** Windows passes [only plain RGB](https://openkneeboard.com/faq/third-party-developers/) for windows like ours [S], so the panel would probably have an almost black background [H].
3. **The window keeps disappearing.** The text overlay is hidden or rebuilt between messages (`overlays.py:244-245, 367-368`), and the cargo overlay is destroyed whenever it hides (`overlays.py:760-765`) [C]. A tool sees that as a closed window.
4. **The focus rule.** Clicking a mirrored window can take focus from Elite, which hides the overlays by default [C, H].

### Things that assume a monitor

- **Position:** overlays are placed from the game's desktop window (`overlays.py:150-160, 523-533, 699-710`). In VR that is the small mirror window, so the overlays land on the monitor [C].
- **Game detection:** needs a visible window titled "Elite - Dangerous" (`overlays.py:67-76`). The VR mirror window probably matches [H]. Otherwise the overlays stay hidden and "Plot in game" refuses to run (`route_tab.py:516-519`).
- **Supercruise rule:** uses journal events and `Status.json`, not the screen, so it works in VR (`main.py:1596-1608`) [C].
- **Screen size:** used only to centre dialogs and restore the main window (`app_utils.py:404-408`, `main_sidebar.py:639-711`). No VR effect.

### Pop-ups that can open while wearing the headset

Our shared dialogs take keyboard focus and stay on top (`ui/dialogs.py:118-126`) [C]. Elite [ignores input without focus](https://forums.frontier.co.uk/threads/win11-losing-focus-of-ed-window-results-in-loss-of-hotas-control.638872) [S, forum], so a pop-up the player cannot see may look like dead controls.

| Pop-up | When | Avoid it by |
|---|---|---|
| Refinery and comment questions | "End mining" by voice or button | Using Auto-end |
| Cargo full prompt | Hold full and idle for 15 s (`session_lifecycle.py:29, 231-236`) | Leaving "Prompt when full" off |
| Update available, journal import, profile update | At app start | Starting EliteMining before putting the headset on |
| Session still active | Closing the app, also by voice (`main.py:1924-1934`) | Ending the session first |
| Plot in game needs VoiceAttack or game focus | Plotting from a table (`route_tab.py:493-519`) | Having VoiceAttack running |

### Mouse and keyboard tasks

- **Hands-free already:** all mining sequences, fire groups, timers and toggles; session start, pause and cancel; announcement presets; tab switching; overlay on and off; next waypoint. The mining, ship and miscellaneous commands can also go on stick buttons [C: `.vap` categories].
- **Mouse or keyboard only:** loading a ship preset, entering a search, picking a result, plotting to a table row, editing bookmarks, refinery amounts, settings. These are mostly done while docked, and mirroring tools offer a laser pointer or typing into a window.

### Sound

| Information | By sound today | On screen only |
|---|---|---|
| Prospector: minerals above the threshold, cores | Yes | |
| Prospector: below threshold, remaining %, content | | Yes |
| Limpets low when undocking | Yes | |
| Cargo amount, T/hr, time to full, value | | Yes |
| Auto Prices | | Yes |
| Mining sequence steps, toggle status | Yes, through VoiceAttack | |

- **Headset audio:** speech and recorded sounds are played with `winsound`, which has no device choice in our code (`announcer.py:336`, `va_bridge.py:645-666`) [C]. They should follow the Windows default device [H]. SteamVR has switched that to the headset [since version 1.8](https://www.geeky-gadgets.com/steamvr-update-06-11-2019/) [S]. On other routes the player picks the headset in Windows. VoiceAttack has its own output setting.
- **A cheap gain:** a spoken "cargo status" would work on every route, including Oculus mode, where no overlay tool above works.

### Readability

Estimates for a Quest 3 at [25 pixels per degree](https://www.meta.com/blog/vr-display-optics-pancake-lenses-ppd/) [S]; all need a headset test [H].

- **Overlay text:** sizes are 10, 13 and 15 (`main.py:738-742`). A 750-pixel-wide panel shown 60 cm wide at 80 cm gets about 1.4 headset pixels per source pixel, so "Normal" is readable. At half that width it is not.
- **Main window:** opens 1350 pixels wide (`main_sidebar.py:610`), mostly with size 9 text. At 1.2 m wide and 1 m away that is about 1.15 headset pixels per source pixel: borderline. UI Scale goes up to 150% (`general_settings_tab.py:173`) and will help.
- **For a VR window:** size 20 or more, solid dark grey background, light text, no outline, fixed window size.

## 2. Options compared

| | A: guide only | B: VR window | C: native SteamVR overlay | D: own OpenXR overlay | E: use another Elite overlay |
|---|---|---|---|---|---|
| Player gets | Mirrored main window; sound | A clean mining panel, placed where they like | The same panel with no extra tool | The same, on OpenXR routes | Our text inside EDMC's overlay |
| Routes covered | 1, 3; probably 4 | 1, 3; probably 4 | 1; 4 only through SteamVR | 3; probably 4 | As B |
| Player also needs | A capture tool | A capture tool | SteamVR | OpenComposite or similar | EDMC, its plugin and a capture tool |
| New dependency | None | None | `openvr` package, 1.4 MB, BSD | C++ DLL loaded into the game | None in our app |
| Performance cost | Tool only | Tool only | Very low | Low, but inside the game | Tool only |
| Effort | Small | Small to medium | Medium to large | Very large | Medium |
| Main risk | Small text | Differences between tools | Cannot be judged without testers | Can crash the game | Relies on another project |
| Testable on a flat screen | Mostly | Mostly | Partly | Hardly | Mostly |

### A: setup guide

Tools to describe:

| Tool | Route | Cost and licence | Notes |
|---|---|---|---|
| [Desktop+](https://github.com/elvissteinjr/DesktopPlus) | 1 | Free, GPL-3.0 | Mirrors single windows, also when covered by others; can restore a window that closes and reopens; v3.7 from November 2026 |
| [OVR Toolkit](https://store.steampowered.com/app/1068820/OVR_Toolkit/) | 1 | $10.99 | States clearly that it only works through SteamVR |
| [OpenKneeboard](https://openkneeboard.com/) | 1; 3 [per forum users](https://forums.frontier.co.uk/threads/has-anybody-managed-to-run-opencomposite-and-another-software-like-ovr-toolkit.614428) | Free, open source | No mouse in VR; hooks into games and [warns about anti-cheat](https://openkneeboard.com/) |
| [ED Overlay Board](https://github.com/Reddisch/ED-Overlay-Board) | 3; probably 4 | Free, MIT | Made for Elite, joystick buttons, layout per ship; new (November 2026) and little used |

Recommend Desktop+ for SteamVR and ED Overlay Board for OpenXR. Elite's Oculus mode has no answer beyond sound; those players can switch route.

### B: VR window

One new window, separate from the overlays, which stay as they are:

- Ordinary titled window with a fixed title such as "EliteMining VR", a taskbar button and a solid background. A test window built this way has none of the styles that block capture [M].
- Stays open and only its text changes. It ignores the focus, supercruise and session rules.
- Never takes focus and is not topmost. It can sit behind the game, but must not be minimised [H].
- Shows the last prospector result, cargo lines and latest prices, reusing the text the overlays already build (`prospector_overlay.py:61-205`, `overlays.py:822-873`, `best_minerals_view.py:1221`).
- Settings: on/off and text size. Existing toggles decide which cargo lines show.

EDMC Modern Overlay did the same in [version 0.7.7](https://github.com/SweetJonnySauce/EDMCModernOverlay/releases), and a user reports it [working as a headset panel](https://github.com/SweetJonnySauce/EDMCModernOverlay/issues/193) through SteamVR with Elite running, on Linux [S]. That is the best evidence available that this approach works.

Two side benefits: streamers can capture it in OBS, and it may give Linux players an overlay, since it needs no transparency (today `overlays.py:11-12, 449` turns overlays off there).

### C: native SteamVR overlay

SteamVR lets a separate program [draw a panel over any game](https://github.com/ValveSoftware/openvr/wiki/IVROverlay_Overview) [S]. The Python package [`openvr`](https://pypi.org/project/openvr/) is current (2.18.401, 13 December 2026, BSD, Python 3.9+) [S].

Checked here without SteamVR installed [M]:

- The package loads on our Python 3.13 and reports cleanly that SteamVR is missing, so other players would not be affected.
- Drawing a 1024x512 text panel with Pillow, which we already ship, takes about 3 ms, and is only needed when the text changes.

Costs and risks:

- Leaves out routes 2 and 3 completely.
- We would have to build position, size and distance settings, which the tools in option A already have.
- Needs a background thread, waiting for SteamVR to start, and a clean exit when SteamVR closes, because [SteamVR ends programs that do not respond](https://github.com/ValveSoftware/openvr/blob/master/headers/openvr.h#L2715) [S].
- **Packaging:** the DLL (0.8 MB) must be added to `Configurator.spec` by hand; PyInstaller's community hooks have [none for this package](https://github.com/pyinstaller/pyinstaller-hooks-contrib/tree/master/_pyinstaller_hooks_contrib/stdhooks). One more DLL in an unsigned single-file exe adds some antivirus risk, so rescan before release.
- **Linux:** the package includes a Linux library, but the Linux plan rules out VR (`docs/plans/LINUX_PROGRESS.md:14`).
- **Licence:** BSD is compatible with our GPL-3.0; add the notice.

### D: own OpenXR overlay: not recommended

The OpenXR extension for separate overlay programs is experimental. [Khronos' own list](https://github.khronos.org/OpenXR-Inventory/runtime_extension_support.html) shows it only for Monado, Pico and Snapdragon, not for SteamVR or Meta on PC [S]. The alternative is a C++ DLL loaded into the game, which is what OpenKneeboard and ED Overlay Board already do well. Option B feeds both without us owning that code. The Python package `pyopenxr` is also 57 MB, next to our 71 MB exe.

### E: use another Elite overlay: not recommended

[EDMCOverlay](https://github.com/inorton/EDMCOverlay) accepts simple text messages from other programs on local port 5010, and [EDMC Modern Overlay](https://github.com/SweetJonnySauce/EDMCModernOverlay) keeps that compatibility [S]. But the original draws only on the flat game window, and the newer one still needs a capture tool to reach the headset. The player would install EDMC and a plugin to end up where option B starts.

## 3. Plan

| Phase | Work | Effort | Flat-screen check | Needs a VR tester |
|---|---|---|---|---|
| 0 | Correct the wiki FAQ; ask for VR testers | Very small: one text | All | No |
| 1 | Setup guide: tools per route, Auto-start and Auto-end on, Prompt when full off, UI Scale, headset audio | Small: one page | Tool steps up to the headset | Test list 1 |
| 2 | VR window | Small to medium: one new module, small hooks in `main.py`, `prospector_overlay.py` and `best_minerals_view.py`, settings and strings in two languages, one check script | Nearly all, with OBS | Test list 2 |
| 3 | Hands-free gaps: spoken cargo status; "End mining" and bookmarks without dialogs | Medium: app plus `.vap` profile and command docs | All | Only comfort |
| 4 | Native SteamVR overlay, only if testers ask | Medium to large: new module, thread, settings, packaging | Drawing and start/stop | Everything visible |

- **Smallest change with real value:** phases 0 to 2.
- **Full VR support:** all phases. Even then, Elite's Oculus mode gets sound only.

### Testing without a headset

- **OBS Studio is the best check for phase 2.** OpenKneeboard says that if OBS can capture a window with its "Windows 10" method, OpenKneeboard [generally can too](https://openkneeboard.com/faq/third-party-developers/) [S].
- **SteamVR can run without a headset** through its built-in "null driver", by [editing its settings files](https://github.com/username223/SteamVRNoHeadset) [S, community guide]. It shows the view in a desktop window but has no head tracking. That should be enough to see whether Desktop+ lists our window and whether an option C panel appears [H]. SteamVR is not installed on this PC, so this was not tried, and older guides disagree on the settings.
- **Never testable here:** readability, comfort, position in the cockpit, headset audio, and focus behaviour with real VR hardware.

## 4. Test lists for a VR player

Ask first for: headset, how it connects (cable, Link, Virtual Desktop, Steam Link), how Elite starts in VR (SteamVR, Oculus, OpenComposite, ED-UP), Windows version, and any overlay tool already used.

### List 1: today's installed version

1. Start EliteMining, then Elite in VR. Is any EliteMining text visible in the headset? (Expected: no.)
2. Look at the monitor. Does the cargo overlay appear over the Elite window there?
3. Go to **Settings > Announcements** and click **Test Voice**. Does it come from the headset?
4. Fire a prospector limpet at an asteroid with an announced mineral. Do you hear the result in the headset?
5. Say "Start mining". Does the session start, and do your ship controls still work?
6. Say "End mining". Do your ship controls stop responding? Look at the monitor: is a question waiting?
7. Turn on **Auto-start** and **Auto-end** and turn off **Prompt when full**. Mine a little, then enter supercruise. Is the session saved with no question?
8. Open your overlay tool's window list. Is the main EliteMining window there? Are "Mining Announcements" or "Cargo Monitor" there? (Expected: only the main window.)
9. Show the main window in the cockpit. Can you read a results table at a comfortable size? Try again with **UI Scale** at 150%.
10. Click something in the mirrored window. Do your ship controls still work afterwards?
11. With a route active, say "Plot next waypoint". Is it plotted?
12. Send us the newest log from `%LOCALAPPDATA%\EliteMining\logs`.

### List 2: a build with the VR window

1. Turn on the VR window. Does your overlay tool list it by name?
2. Place it in the cockpit. Is the background solid, with nothing cut off?
3. Fire three prospector limpets. Does the panel update each time without vanishing or flickering?
4. Which text size is readable at a glance, and how large is the panel?
5. Enter and leave supercruise, and dock. Does the panel stay?
6. Click on another window on the desktop. Does the panel stay?
7. Cover the VR window with another window. Does the panel keep updating?
8. Close and restart EliteMining. Does the panel come back by itself?
9. Do you notice lower frame rate or stutter with the panel on?
10. What is missing from the panel, and what would you remove?

## 5. Questions for you

1. Go ahead with phases 0 to 2?
2. Is `wiki-content/` published as it is? If so, the wrong VR answer is live now.
3. Should "End mining" by voice save without questions, as Auto-end does? That suits VR and flat players, but minerals still in the refinery are then not counted.
4. Do you know any VR players? No testers were found for Linux, and phase 2 should not be called VR support until at least one player on SteamVR and one on OpenXR have tried it.
5. Should the VR window be offered for streaming too? That would make it useful to more players.

## Limits of this audit

- Nothing was seen in a headset, and neither SteamVR nor any overlay tool was run.
- The game-side facts come mostly from forum posts and tool authors. No current Frontier page on VR was found.
- [M] results come from copies of our window settings, not from the running app.
