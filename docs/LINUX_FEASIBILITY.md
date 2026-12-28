# EliteMining on Linux: Feasibility Study

Verified against revision `f55534a` (v5.9.1) on 28 December 2026. No source code was changed.

**Goal:** run EliteMining natively on Linux next to Elite Dangerous running under Steam Proton, from the same codebase as Windows.

Each finding is marked with how it is known:

- **Tested**: run on real Linux (Ubuntu 26.04 in WSL2) or on Windows during this study.
- **Source**: read directly in the code.
- **External**: from outside documentation or community reports, not checked here.
- **Assumed**: a judgement that still needs testing.

## 1. Executive Summary

**Native Linux support is feasible and worth doing, as a beta without VoiceAttack.**

With the Windows-only modules replaced by empty stand-ins and three unsupported window settings skipped, the unmodified app started on Linux, opened every tab, followed a live journal from a Proton-style folder and closed cleanly. A packaged Linux build did the same.

| Question | Answer |
|---|---|
| Does it run on Linux today? | No. It stops on the first Windows-only import, and four more problems follow (section 4) |
| How much code is Windows-only? | Little: 13 of 118 modules fail to import, and 8 of those only because of `announcer.py` |
| Does the existing test suite work there? | 36 of 40 check scripts pass. The other 4 also fail on Windows at this revision |
| Can VoiceAttack stay optional? | Yes. The app already runs without it, and the installer already supports that |
| Hardest part | The in-game overlay, mainly on Wayland desktops |
| Main unknown | Nothing has been tested next to the real game on a Linux desktop |

What Linux players would get: sessions, reports, hotspots, market search, routes, bookmarks, carrier, commander, spoken announcements and, on most desktops, the overlay. What they would not get: VoiceAttack commands and ship automation.

## 2. Windows-Specific Dependency Inventory

### Stops the app

| Dependency | Location | Effect on Linux | Known |
|---|---|---|---|
| `win32com`, `pythoncom`, `winsound` imported at the top of the file | `announcer.py:1`, `:2`, `:7` | `main.py` cannot start; 8 modules fail to import | Tested |
| `winreg` imported at the top of the file | `va_process_manager.py:10`, reached through `route_tab.py:27` | `main.py` cannot start | Tested |
| `-transparentcolor` window setting | `overlays.py:184`, reached at startup from `main.py:751` | Startup crash, because the overlay is on by default | Tested |
| `win32event`, `win32api`, `winerror` for the single-instance check | `main.py:2119-2121`, outside the `try` block | Packaged build cannot start | Tested |
| Backslash in the script path | `Configurator.spec` (`'app\\main.py'`) | Linux build fails | Tested |

### Breaks a feature

| Dependency | Location | Effect on Linux | Known |
|---|---|---|---|
| Windows speech (SAPI) | `announcer.py:58`, `:299-302` | No spoken announcements | Tested |
| `winsound` playback | `announcer.py:230`, `:327`; `va_bridge.py:643-664` | No sounds, including the limpet warning | Source |
| Game window lookup (`user32`, `kernel32`) | `overlays.py:10-159` | The game is never found, so `main.py:1603-1625` keeps both overlays hidden | Tested |
| `-transparentcolor` on the cargo overlay | `overlays.py:686` | Error when the cargo overlay is created | Tested |
| Restart through a `.bat` file and `cmd` | `theme_language.py:570-626` | Theme, language and scale changes cannot restart the app. `CREATE_NO_WINDOW` does not exist, so it raises an error after the settings are saved | Tested |
| `os.startfile` without an alternative | `bookmarks_panel.py:1092`, `mining_card_mixin.py:216`, `ship_presets.py:80` | Opening a screenshot, saved card or presets folder fails | Source |
| `explorer /select` | `bookmarks_panel.py:1106` | "Open location" fails | Source |
| `<MouseWheel>` only | `app_utils.py:19` (used by 7 tabs), `voiceattack_controls_tab.py:85-88`, `:425-431`, `best_minerals_view.py:831`, `ui/checkbox_dropdown.py:163`, `ui/stepper.py:43` | Custom scroll areas ignore the wheel on Tk 8.6. Tk 9 sends the event normally | Tested |
| Journal folder as a Windows path | `cargo_monitor.py:120`, `:123`; `localization/__init__.py:96`; `ring_finder.py:1076`; `material_utils.py:53` | Becomes one meaningless file name; the folder is not found | Tested |
| Journal folder detection | `prospector_panel.py:1301-1335`, `app_preferences.py:500-504` | Only looks in the home folder, never in a Proton prefix | Tested |
| `WindowsError` | `va_process_manager.py:71`, `:82` | The name does not exist on Linux, so the error handler itself fails. Only reached by code that is not used today | Tested |
| `VoiceAttack.exe -command` | `va_process_manager.py:103-119` | "Plot next waypoint" cannot work | Source |

### Cosmetic or already handled

| Dependency | Location | Effect on Linux | Known |
|---|---|---|---|
| `.ico` window icons | About 30 `iconbitmap` calls in 20 files, such as `main.py:613` | Default icon. `icon_utils.set_window_icon()` already handles PNG but picks the `.ico` first | Tested |
| `state("zoomed")` | `main_sidebar.py:673`, `:733`; `main.py:1925`; `theme_language.py:545` | Maximised state is not saved or restored; Linux uses the `-zoomed` attribute | Tested |
| Emoji used as icons | Cargo Monitor, Ship Presets, help icons | Shown as empty boxes with the default fonts | Tested |
| Fonts Segoe UI, Consolas and `arial.ttf` | About 50 places; `mining_card_generator.py:51` | Fallback fonts; the layout held up well | Tested |
| `-toolwindow` | `main.py:545` | One logged error, no effect | Tested |
| DPI setup, show without focus, mouse state | `main.py:34`, `main_sidebar.py:681-723`, `best_minerals_view.py:884` | Already caught | Source |
| Wake from sleep | `windows_resume.py`, skipped at `main.py:1854` | No instant service recheck after sleep | Source |
| Reading VoiceAttack bindings | `va_profile_reader.py:136`, `va_profile_update.py` | Not needed without VoiceAttack | Source |

`pywin32` is the only Windows-only package the running app needs. `requests`, `pyzmq`, `matplotlib`, `numpy`, Pillow, `psutil` and `watchdog` all installed and worked on Linux. `pythonnet` and `PyAutoGUI` are only used by modules nothing imports.

## 3. Feature Compatibility Matrix

"Works" means it ran on Linux in this study, with stand-ins for the Windows modules.

| Feature | Windows | Linux now | Linux after the port |
|---|---|---|---|
| Main window, all 11 tabs, themes | Yes | Blocked at startup | Works |
| Journal, cargo and location tracking | Yes | Works once the folder is set | Automatic Proton detection |
| Market and route file watching | Yes | Watcher starts | Works (assumed with the real game) |
| Sessions, reports, graphs | Yes | Check scripts pass | Works |
| Mining cards | Yes | Font falls back; opening the saved card fails | Works |
| Hotspots Finder and its six views | Yes | Check scripts pass | Works |
| Market, Star Systems, Distance, Route | Yes | Check scripts pass | Works, except "Plot next waypoint" |
| Fleet Carrier, Commander, Bookmarks | Yes | Check scripts pass | Works |
| Databases, settings, backup | Yes | Works | Works, in Linux folders |
| Online services and EDDN | Yes | Not tested (network was off on purpose) | Expected to work; no Windows code involved |
| Copy to clipboard, open web page | Yes | Clipboard works | Works |
| Spoken announcements | Yes | No | Yes, with Linux voices |
| Sound alerts | Yes | No | Yes |
| Overlay on X11 or XWayland | Yes | No | Yes (method tested) |
| Overlay in Steam Deck Game Mode | Not applicable | No | Not planned |
| VoiceAttack commands and automation | Yes | No | No |
| Announcement presets and Ship Presets | Yes | Works | Works, but fire groups only matter with VoiceAttack |
| Update check | Yes | Offers the `.exe` | Must offer the Linux file |

## 4. Blockers and Solutions

| # | Blocker | Solution |
|---|---|---|
| B1 | Windows modules imported at startup | Move speech, sound and VoiceAttack process code behind adapters that load only on Windows |
| B2 | Overlay setting crashes startup | Move transparency into the overlay adapter. If it cannot be created, turn the overlay off and tell the player |
| B3 | Packaged build needs `win32event` | Use a file lock (`fcntl.flock`) on Linux; keep the mutex on Windows, because the installer relies on it |
| B4 | Journal folder not found | One shared function that returns the folder on both systems and replaces the five separate copies |
| B5 | Game window not found, so the overlay stays hidden | Ask the X server for the active window and window list (tested with a window named like the game's) |
| B6 | Program files and player data share one folder | Separate the two on Linux (section 5). Needed because an AppImage is read-only |
| B7 | Restart uses a `.bat` file | On Linux, release the lock and use `os.execv` |
| B8 | No Linux speech | `espeak-ng` can write a WAV, which fits the existing volume boost code. Use `spd-say` if it is missing |

### Overlay

Tk on Linux has no transparent colour. This study tested a replacement on X11: the X SHAPE extension cuts the window to the letters and lets clicks pass through. The text showed correctly over another window, and a click on it reached the window below.

Limits:

- The edges of the text are hard, not smoothed.
- The shape must be set on the wrapper window that Tk creates around the overlay, not on the overlay itself.
- On Wayland desktops, both the game and Tk normally run through XWayland, so it should work (assumed). It may not stay above a fullscreen game; borderless is the safer setting.
- It cannot show inside Gamescope, which Steam Deck Game Mode uses. Other tools report the same problem: [EDMCModernOverlay issue](https://github.com/SweetJonnySauce/EDMCModernOverlay/issues/146).

### VoiceAttack and EliteAPI

- The Python app does not use EliteAPI at all. Only the VoiceAttack profile does (Source).
- App and VoiceAttack exchange small text files in `Variables/`. Nothing fails when no one reads them, so the feature can simply be hidden (Tested: the app ran without VoiceAttack).
- VoiceAttack is reported as unsupported on Linux because it needs Windows speech recognition, with only unconfirmed reports of it working through Wine: [Frontier forum](https://forums.frontier.co.uk/threads/got-a-question-on-linux-ed-and-voiceattack-w-hcs-voicepacks.644017/) (External).
- On Linux, hide the VoiceAttack tab, "Plot next waypoint" and the profile update check. Announcements are a Settings page and stay.
- A Linux voice tool could use the same text files later, but pressing keys in the game would be a new project.

### Journal folder under Proton

The Elite Dangerous app ID is 359320. The usual location is:

`<Steam>/steamapps/compatdata/359320/pfx/drive_c/users/steamuser/Saved Games/Frontier Developments/Elite Dangerous`

| Install type | `<Steam>` |
|---|---|
| Standard | `~/.local/share/Steam` or `~/.steam/steam` |
| Flatpak | `~/.var/app/com.valvesoftware.Steam/.local/share/Steam` |
| Other drives | Listed in `steamapps/libraryfolders.vdf` |
| Lutris, Heroic, plain Wine | No fixed location; use the existing folder button |

Sources: [EDMarketConnector wiki](https://github.com/EDCD/EDMarketConnector/wiki/Installation-&-Setup) and [EDFleetCarrierAnnouncer](https://github.com/TexNevada/EDFleetCarrierAnnouncer) (External). When several exist, choose the one with the newest journal.

### Files, locking and threads

- **Upper and lower case:** no mismatches that matter were found between the code and the shipped files. The `Variables` watcher already ignores case (Source).
- **Locking:** the app never uses Windows file locks. SQLite and atomic file replacement worked on Linux (Tested).
- **Threads:** same model on both systems. The known case where `CargoMonitor` touches Tk from a worker thread is a risk on Linux too, and should be fixed in the port.
- **Permissions:** nothing needs administrator rights. The "Try running as Administrator" text should not show on Linux.

## 5. Recommended Architecture

Keep one codebase, with a small package that holds everything system-specific. Suggested name: `app/host/` (not `platform`, which would hide a standard Python module).

```text
app/host/
  __init__.py   picks the right module once, at startup
  windows.py    today's code, moved without changes
  linux.py      new code
```

| Function group | Windows | Linux |
|---|---|---|
| `speech`: list voices, turn text into WAV | SAPI | `espeak-ng`, then `spd-say` |
| `sound`: play WAV, stop, beep | `winsound` | `pw-play`, `paplay` or `aplay` |
| `game_window`: find, focus, position | `user32` | X11 through `python-xlib` |
| `overlay_surface`: transparent, click-through | `-transparentcolor` | X SHAPE |
| `paths`: program files, player data, cache, logs, journals | Current folders | Linux folders below |
| `process`: single instance, restart, open file or folder | Mutex, `.bat`, `startfile` | `flock`, `execv`, `xdg-open` |
| `voiceattack_available` | True | False |

Rules that protect Windows:

1. Move the Windows code first, unchanged, and release it before adding Linux behaviour.
2. System checks such as `sys.platform` belong only in `app/host/`.
3. Windows data folders, the mutex name and the installer stay as they are.
4. `python-xlib` is installed on Linux only.

### Linux folders

| Content | Folder |
|---|---|
| `config.json` | `$XDG_CONFIG_HOME/elitemining` (`~/.config`) |
| `user_data.db`, Reports, Ship Presets, bookmarks, missions, Variables | `$XDG_DATA_HOME/elitemining` (`~/.local/share`) |
| `marketplace_cache.db`, `edsm_powerplay.db` | `$XDG_CACHE_HOME/elitemining` (`~/.cache`) |
| Logs (today `~/.elitemining/logs`) | `$XDG_STATE_HOME/elitemining` (`~/.local/state`) |
| Images, translations, sounds, `galaxy_systems.db`, starter database | Program folder, read-only |

This is the widest change: the path helpers are called 77 times in 26 files and exist twice (`app_utils.py` and `path_utils.py`), `va_root` appears 36 times, and packaged-build checks are spread over 21 files. On first start, the app must copy the starter `user_data.db`; without it, database updates log errors (Tested).

## 6. Packaging Recommendation

**Ship an AppImage from the GitHub release page, built with PyInstaller.** Add Flatpak later if there is demand.

| Option | For | Against | Verdict |
|---|---|---|---|
| AppImage | One download, no install, closest to today's ZIP | Read-only, so B6 must be done first | **First choice** |
| `tar.gz` of the same build | Almost free to add | No menu entry | Second download |
| Flatpak on Flathub | Easy updates and Steam Deck install; [EDMarketConnector does this](https://github.com/EDCD/EDMarketConnector/wiki/Installation-&-Setup) | Sandbox needs access to Steam folders; review process | Later |
| `.deb`, `.rpm`, AUR | Fits each system | Ongoing work for each | Leave to the community |
| Windows version through Proton | Works without a port, in theory; the README describes it as untested | Overlay, speech and support are uncertain | Keep as a fallback |

Build notes, all from the test build:

- The Linux build was one 108 MB file and took under a minute.
- `PIL._tkinter_finder` must be added to `hiddenimports`, or the Mining tab fails.
- Do not build with conda-forge Python: its certificate file is missing from the build, and every online search fails.
- Do not build with the portable Python that `uv` downloads: its built-in Tk crashes with Pillow images and on X11.
- Build on the oldest system you want to support, such as Ubuntu 22.04, because Linux programs do not run on older system libraries (assumed; not tested).
- `update_checker.py:98` picks the first `.exe`, so it must choose the file for the current system.
- The project has no requirements file. Add one that marks `pywin32` as Windows-only and `python-xlib` as Linux-only.

## 7. Roadmap, Effort and Risk

Time is for Claude to write and check the code. It does not include testing with the game, which only people can do and which will decide the real schedule.

| Phase | Work | Size | Claude's time | Risk to Windows | Linux risk |
|---|---|---|---|---|---|
| **0. Prepare** | Requirements file, repair the 4 failing check scripts, run checks on GitHub for both systems | Small | About 15 min | None | Low |
| **1. Move Windows code** | Create `app/host/`, move code unchanged, replace the five journal path copies | Medium, about 12 files | About 30 min | **Medium**: touches speech, overlay and startup | Low |
| **2. Linux core** | Proton detection, Linux folders, lock, restart, open file, wheel, icons, hide VoiceAttack | Medium to large, about 30 files | About 45 min | Medium: path helpers are used everywhere | Medium |
| **3. Sound and speech** | Playback and `espeak-ng` | Small | About 15 min | Low | Medium: depends on what the player has installed |
| **4. Overlay** | X SHAPE window, game detection | Medium | About 30 min | Low | **High**: differs between desktops |
| **5. Package and beta** | AppImage, update check, README, beta notes | Small to medium | About 30 min | Low | Medium |

**Decision points**

- After phase 1: release on Windows with no visible change. If anything regresses, stop there.
- After phase 2: the app is usable on Linux without sound or overlay. This is the smallest version worth giving to testers.
- After phase 4: if the overlay is unreliable, ship it off by default.

Phase 1 has value even if Linux is dropped, because it gathers scattered Windows code in one place.

## 8. Testing Strategy

**Automatic, on every push (GitHub Actions)**

- Run all `scripts/check_*.py` on Windows and on Linux with a virtual display (`xvfb`). On Linux, 40 scripts took about 40 seconds in this study.
- Start the app with a sample Proton folder, open every tab, add journal lines, check cargo and system, then close. The study did exactly this and it caught every startup blocker.
- Start the packaged build the same way. This caught three problems that running from source did not.
- Add a check that no file outside `app/host/` imports a Windows-only module.

**By people**

| Setup | Confirms |
|---|---|
| Ubuntu or Mint, X11, Steam Proton | Everything |
| Fedora or Kubuntu, Wayland | Overlay above the game, focus detection |
| Steam Deck, Desktop Mode | Flatpak Steam paths, small screen |
| Second Steam library, German client | Folder and language detection |
| Windows 11 with VoiceAttack | No change, after every phase |

At least one regular Linux player is needed as a tester. WSL cannot replace this.

### Current check results

907 tests ran on Linux, on Python 3.13 (Tk 8.6.13) and mostly also on 3.14 (Tk 8.6.17), with the same results.

| Script | On Linux | On Windows |
|---|---|---|
| `check_network_responsiveness.py` | 3 errors | Same 3 errors |
| `check_visited_systems.py` | 2 errors | Same 2 errors |
| `check_settings.py` | 1 error: `CREATE_NO_WINDOW` in restart | 1 error in the same test: the test object lacks `_start_exit_watchdog` |
| `check_route_planner.py` | 1 error: `CREATE_NO_WINDOW` for VoiceAttack, 1 line-ending failure | Same line-ending failure, probably caused by the exported copy used here |

Only the two `CREATE_NO_WINDOW` errors are Linux problems. Both are in Windows-only functions.

## 9. Confirmed, Assumed and Open

**Confirmed**

- The app starts, builds every tab, tracks journals and closes on Linux once B1 and B2 are bypassed.
- It can be packaged for Linux.
- VoiceAttack is not needed to run the app.
- A transparent, click-through overlay and game window detection are possible on X11.

**Assumed**

- File change events arrive when the game writes through Proton. If not, the existing polling fallback can be used.
- Online services behave the same as on Windows.
- `espeak-ng` and the listed sound players work with the existing WAV code. None were installed on the test system.
- The overlay works through XWayland.

**Open questions**

1. Does the overlay stay above Elite in borderless and fullscreen mode on GNOME and KDE?
2. What window title and process name does the game report under Proton? The code expects "Elite - Dangerous" and a process starting with `elitedangerous` (`overlays.py:67-71`).
3. Is `espeak-ng` good enough, or will players expect a more natural voice?
4. How many players would use a Linux version? No data was available.
5. Who will test on real Linux systems before each release?

The original brief ended mid-sentence at "alongside Elite". This study assumes Elite Dangerous under Steam Proton.

## 10. Recommendation

**Go ahead, in stages, with a Linux beta that leaves out VoiceAttack.**

1. Ask on Discord for two or three Linux players willing to test. Without them, stop here.
2. Do phases 0 and 1 and release them on Windows as normal.
3. Do phase 2 and give testers an early build.
4. Continue with phases 3 to 5 if their feedback is good.

**Why it is worth it:** the difficult parts of the app (journals, databases, searches, reports, interface) already work on Linux. The remaining work is limited and well understood.

**Why only a beta:** VoiceAttack automation is a main feature on Windows and will be missing. The overlay will vary between desktops, and every release will need testing on a second system.

**Do not** port the VoiceAttack profile, support Steam Deck Game Mode, or replace Tkinter as part of this work.

## Appendix: Windows Issue Found on the Way

Fixed 28 December 2026 (task 1).

`prospector_panel.py:1311` passes the Saved Games folder ID to Windows as text instead of binary, so the lookup always fails (Tested: error `0x80070002`; the binary form succeeds). The app then guesses by folder name in the user's home folder. Players who moved Saved Games to another drive therefore have to choose the journal folder by hand. B4 would replace this code.
