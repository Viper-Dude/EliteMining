# Linux beta: progress

Approved 28 December 2026. Background: [LINUX_FEASIBILITY.md](LINUX_FEASIBILITY.md) (read only the sections a task needs).

**Next: task 10, once the first tester feedback is in.**

No testers were found (28 December 2026). The beta goes out as an extra file on the v5.9.2 Windows release: merge `main` first, the user builds, and the release description says it is experimental. Tasks 10 and 11 wait for feedback from someone who downloads it.

## Rules

- Linux is released as an experimental beta. Real Linux users give the feedback; do not solve speculative compatibility problems.
- Ask only for a real blocker, technical risk or significant decision. Keep reports short.
- Raise concerns about any decision, requirement or approach before implementing: explain why and recommend a simpler, safer or more efficient alternative. Do not follow an instruction blindly when it carries a real technical risk.
- KISS and YAGNI, one shared codebase, Windows behaviour preserved, VoiceAttack optional, no VR, no unrelated refactoring or new dependencies.
- Linux work stays off `main` (the Windows release branch). Task 1 is a Windows fix and goes to `main`.
- From task 2, work in a separate git worktree on branch `linux-beta`, so the main folder never switches branch. Move this file and the study there. Merge `main` into `linux-beta` at the start of each task.
- First beta is a `tar.gz`. No AppImage, Flatpak or separate Linux data folders.
- The archive must contain no player data (`config.json`, `user_data.db`, presets, reports, bookmarks). The starter database is copied on first start only, so extracting an update cannot overwrite anything.
- PyInstaller is allowed only for temporary Linux test builds in WSL. The user builds releases.
- Install Ubuntu 22.04 in WSL at task 9, not before.
- Recruit 2-3 Linux testers before task 9.
- Test only what changed and what it directly affects. Disable EDDN sending in synthetic tests. Leave unrelated failing checks alone. Keep the smoke test lightweight; extend it only when a later task needs it.
- Use subagents only with a clear benefit. Local commits on `linux-beta` are pre-approved for completed, verified tasks. Never push, or commit to `main`, without approval.

## Approach

Choose the smallest, safest and most maintainable change, and justify it briefly before implementing. Keep Windows code in place where simple platform guards are enough; use `app/host/` where isolation gives a clear practical benefit. Never move code only for architectural consistency. This overrides the study's "platform checks only in `app/host/`".

## After each task

Update this file and relevant docs; report changes, test results and limitations; commit on `linux-beta`; give the next task's number, model, effort, Plan mode yes/no and exact start prompt; remind the user to `/clear`. Do not start the next task.

## Tasks

| # | Task | Model, effort | Done when | Status |
|---|---|---|---|---|
| 1 | Fix Windows journal folder detection (`main`) | Sonnet, low | A moved Saved Games folder is found | Done |
| 2 | Worktree and branch, requirements file, WSL setup, startup smoke script (temp settings, EDDN off), check the code parses as Python 3.10 | Sonnet, medium | Passes on Windows, stops at the known first problem on Linux | Done |
| 3 | Make Windows speech and sound safe to load on Linux (approach chosen at task start) | Sonnet, high | Speech and sounds work as before on Windows | Done |
| 4 | Make overlay and game detection safe to load on Linux | Opus, high, Plan mode | Overlays behave as before | Done |
| 5 | Start on Linux: Windows-only imports, single instance, restart, open file or folder | Sonnet, high | Smoke script passes on Linux | Done |
| 6 | One journal folder function with Proton and Flatpak detection; hide VoiceAttack features on Linux; mouse wheel | Sonnet, medium | A sample Proton folder is found and the wheel scrolls | Done |
| 7 | Merged into task 6. Icons and maximised window dropped until testers report them | | | Removed |
| 8 | Cargo Monitor touching Tk from a background thread: no task; fix only if a test run or tester log shows it | | | Removed |
| 9 | First beta package: build script, first-start database copy, update check, install instructions, known limitations, README note | Sonnet, high | Starts in WSL on 22.04, goes to testers | Built and tested; not yet with testers |
| 10 | Linux sound and speech (after first tester feedback) | Sonnet, medium | Testers hear announcements | Not started |
| 11 | Linux overlay and game detection (after first tester feedback) | Opus, high, Plan mode | Testers see it over the game | Not started |
| 12 | Final Windows checkpoint, before `linux-beta` is merged to `main`: user tests audible speech and sounds and both overlays in game; agent runs the checks for changed areas | Sonnet, low | Windows behaves as before | Merged into `main`; user's app test and builds pending |

## Working setup

- Worktree: `Releases\EliteMining-Linux`, branch `linux-beta`. It has no `.venv`.
- Smoke test on Windows, from the worktree: `..\EliteMining-Dev\app\.venv\Scripts\python.exe scripts\smoke_startup.py`
- Smoke test on Linux (WSL `Ubuntu` 26.04, from the worktree): `~/.venvs/elitemining/bin/python scripts/smoke_startup.py`
- WSL `Ubuntu-22.04` is the build system ([BUILD_RELEASE.md](../BUILD_RELEASE.md)). It was installed without a user account; test tools and a venv are under root (`/root/elvenv`, linked as `~/.venvs/elitemining-build` for the release script, with `xvfb`, `xdotool` and colour emoji fonts).
- WSL needed `sudo apt install python3-tk python3-venv`; the venv comes from `requirements.txt`. No `xvfb`, as WSL has a display.
- Add `--verbose` to see the app output after a passing run.
- Python 3.10 check is compile-only: `uv run --no-project --python 3.10` with `compile()` over `app/` and `scripts/`.

## Test results

- Task 1: `py_compile` passes. With the folder-name fallback disabled, detection finds the journal folder through the Windows lookup alone. Not tested with a moved Saved Games folder. `app_preferences.py` needs no change: it only guesses paths and has no lookup call.
- Task 2, Windows (Python 3.13): smoke test passes; the real `config.json` was not touched.
- Task 2, Linux (Python 3.14): stops at `announcer.py:1`, `No module named 'win32com'`, as expected.
- Task 2, Python 3.10.22: 200 files compile, 0 errors. Nothing was run on 3.10.
- A first start with no database logs migration warnings (`no column named data_source`, `no such column: reserve_level`) and continues. Matters for the first-start copy in task 9.
- Task 3: platform guards in `announcer.py` and `va_bridge.py`, no `app/host/` yet (the SAPI objects are part of the speech queue, and the Linux backend is task 10). `session_lifecycle.py` needs no change: its beep is already inside a `try`.
- Task 3, Windows: voice list and rendered speech identical before and after; limpet reminder, session location and VoiceAttack controls checks pass; smoke test passes. Audible playback not tested.
- Task 3, Linux: modules failing to import went from 13 to 6; speech and sound calls run without errors. Startup now stops at `va_process_manager.py`, `No module named 'winreg'` (task 5).
- Task 4: one platform check in `overlays.py`: `set_enabled()` never turns an overlay on outside Windows, and nothing shows one while it is off. Saved overlay settings are not changed. No `app/host/` yet; task 11 decides. The game lookups needed no change: on Linux they already report "not found".
- Task 4, Windows: overlay window state identical before and after in a scripted run; cargo tracking checks and smoke test pass. In-game look not tested.
- Task 4, Linux: enable, message, cargo update, rebuild, disable and destroy run without errors, and no window is created.
- Task 4, Linux startup: still stops at `winreg`. With a temporary stand-in for `winreg` in `va_process_manager.py` only, the smoke test passes, so that import is the only thing stopping a start from source. Packaged builds also need the single-instance fix. The stand-in must not be visible to other modules: `dateutil` then assumes Windows and fails.
- Task 5: `winreg` loads only on Windows; Linux branches for single instance (`main.py`, packaged builds only) and restart (`theme_language.py`); `open_path()` in `path_utils.py` replaces the Windows-only open calls; packaged builds restore `LD_LIBRARY_PATH` at startup so `xdg-open` and the browser work. No `app/host/`.
- Task 5, Windows: smoke test and bookmarks checks pass. Restart, single instance and opening files were not tried in the app.
- Task 5, Linux: the smoke test passes, with no errors in the log. Run directly: a second instance is refused and a new one starts after the first is killed; restart relaunches once the old process has ended; `open_path()` passes a path with spaces to `xdg-open`. Not tested in a packaged build (task 9).
- Task 5, checks failing for other reasons: `check_settings.py` restart check (its stand-in app lacks `_start_exit_watchdog`; also fails on `main`) and `check_route_planner.py` export header (line endings of the fixture in this worktree).
- For task 6: with VoiceAttack running under Wine, `VAProcessManager.send_command` would fail on `CREATE_NO_WINDOW`. Hiding the VoiceAttack features (including the Route tab call) covers it.
- Task 6: `detect_journal_dir()` and `default_journal_dir()` in `path_utils.py` replace the separate journal path copies. Windows lookup order unchanged. Linux checks the Proton folder in standard and Flatpak Steam and in the `libraryfolders.vdf` libraries, newest journal wins. A saved folder that exists is still used first.
- Task 6: outside Windows the VoiceAttack tab is hidden (still built, presets use its settings), along with "Plot next system in game", the profile update check, the Settings profile section and the profile boxes in backup and restore. No `app/host/`.
- Task 6: `enable_x11_mousewheel()` in `app_utils.py` turns Tk 8.6 wheel buttons into `<MouseWheel>`; tables, lists, text and scrollbars keep their own scrolling. With Tk 9 it never fires.
- Task 6, Windows: the real journal folder is found; smoke test and mining tab checks pass. The app was not looked at.
- Task 6, Linux (Tk 8.6.17): sample standard, Flatpak and second-library folders are found; synthetic wheel events scroll a canvas and its children, and tables and lists scroll once. A full start with no saved folder found the sample Proton folder, with the tab and button hidden. Real Steam folders and a physical mouse wheel not tested.
- Task 9: `scripts/build_linux.py` builds `Output/EliteMining-<version>-linux.tar.gz` from a fixed file list. First start copies the bundled hotspot database (`seed_user_database()` in `path_utils.py`). The Linux update check reads all releases, pre-releases included, and opens the page of the newest one holding a Linux archive. Install guide: [LINUX_INSTALL.md](../LINUX_INSTALL.md).
- Task 9, found on 22.04 and fixed: colour emoji fonts crashed the app at startup with a real desktop (`app/linux_fonts.conf` leaves them out); the spec excluded `unittest` and `difflib`, so graphs did not load in the package, and the window then never finished building.
- Task 9, package on 22.04: starts on a virtual screen and on WSLg; 43,221 hotspot rows on first start; second instance refused; restart from the theme menu works; extracting over an install kept settings, database, presets, reports, bookmarks and Variables; the archive holds no player files. Also starts on 26.04 without colour emoji fonts installed.
- Task 9, Windows: smoke test and `py_compile` pass; update check (Windows and Linux) and database copy checked with stand-in data. The PyInstaller spec changed, so the next Windows release build is its first real test.
- Task 9, not tested: a real Linux desktop (GNOME, KDE, Wayland), a real Steam journal folder, a Linux update notice from GitHub.

## Known limitations

- No VoiceAttack on Linux.
- Emoji without a plain version in an installed font show as empty boxes.
- Journal folders under Lutris, Heroic, plain Wine or Snap Steam are not detected; choose the folder in Settings.
- Opening a screenshot's location opens its folder without selecting the file.
- No speech or sound until task 10: the voice list is empty, the voice and sound test buttons do nothing, "Reset TTS" only logs an error and the cargo-full beep logs a warning.
- No overlay until task 11. The overlay settings can be changed and are saved, but nothing is shown. Mention this in the task 9 install instructions.
- Task 12, Windows: 25 changed Python files compile; smoke test passes; settings, VoiceAttack controls and reference, sidebar, mining tab, report details, bookmarks, cargo tracking, journal reading, session location, limpet reminder, route planner and status, ring finder search and config saving checks run. Two known failures, both not from this branch: the `check_settings.py` restart check (also on `main`) and the `check_route_planner.py` export header (CRLF fixture in this worktree; passes on `main`). A trial merge with `main`, including the v5.9.2 version bump, has no conflicts.
