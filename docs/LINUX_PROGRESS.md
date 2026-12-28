# Linux beta: progress

Approved 28 December 2026. Background: [LINUX_FEASIBILITY.md](LINUX_FEASIBILITY.md) (read only the sections a task needs).

**Next: task 5**, after the user has tested overlays, speech and sound on Windows.

## Rules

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
- Use subagents only with a clear benefit. No commit or push without approval.

## Approach for tasks 3 and 4

Neither moving nor keeping the code is decided in advance. Choose the smallest, safest and most maintainable change, and justify it briefly before implementing. Keep Windows code in place where simple platform guards are enough; use `app/host/` where isolation gives a clear practical benefit. Never move code only for architectural consistency. This overrides the study's "platform checks only in `app/host/`".

## After each task

Update this file and relevant docs; report changes, test results and limitations; ask for commit approval; give the next task's number, model, effort, Plan mode yes/no and exact start prompt; remind the user to `/clear`. Do not start the next task.

## Tasks

| # | Task | Model, effort | Done when | Status |
|---|---|---|---|---|
| 1 | Fix Windows journal folder detection (`main`) | Sonnet, low | A moved Saved Games folder is found | Done |
| 2 | Worktree and branch, requirements file, WSL setup, startup smoke script (temp settings, EDDN off), check the code parses as Python 3.10 | Sonnet, medium | Passes on Windows, stops at the known first problem on Linux | Done |
| 3 | Make Windows speech and sound safe to load on Linux (approach chosen at task start) | Sonnet, high | Speech and sounds work as before on Windows | Done |
| 4 | Make overlay and game detection safe to load on Linux (approach chosen at task start) | Opus, high, Plan mode | Overlays behave as before. **User tests Windows before task 5**, including audible speech and sound playback (not tested in task 3) | Done, user's Windows test pending |
| 5 | Start on Linux: Windows-only imports, single instance, restart, open file or folder | Sonnet, high | Smoke script passes on Linux | Not started |
| 6 | One journal folder function with Proton and Flatpak detection | Sonnet, medium | A sample Proton folder is found | Not started |
| 7 | Hide VoiceAttack features on Linux; mouse wheel, icons, maximised window | Sonnet, medium | Smoke script passes, wheel scrolls | Not started |
| 8 | Cargo Monitor touching Tk from a background thread. **Only if confirmed** in the code path, a test run or a tester log | Opus, high | Cargo updates work on both systems | Not started |
| 9 | First beta package: build script, first-start database copy, update check, install instructions | Sonnet, high | Starts in WSL on 22.04, goes to testers | Not started |
| 10 | Linux sound and speech | Sonnet, medium | Testers hear announcements | Not started |
| 11 | Linux overlay and game detection | Opus, high, Plan mode | Testers see it over the game | Not started |
| 12 | Known limitations, README, final Windows pass | Sonnet, low | Beta ready to publish | Not started |

## Working setup

- Worktree: `Releases\EliteMining-Linux`, branch `linux-beta`. It has no `.venv` or `discord_secrets.py`.
- Smoke test on Windows, from the worktree: `..\EliteMining-Dev\app\.venv\Scripts\python.exe scripts\smoke_startup.py`
- Smoke test on Linux (WSL `Ubuntu` 26.04, from the worktree): `~/.venvs/elitemining/bin/python scripts/smoke_startup.py`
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

## Known limitations

- No VoiceAttack on Linux.
- No speech or sound until task 10: the voice list is empty, the voice and sound test buttons do nothing, "Reset TTS" only logs an error and the cargo-full beep logs a warning.
- No overlay until task 11. The overlay settings can be changed and are saved, but nothing is shown. Mention this in the task 9 install instructions.
