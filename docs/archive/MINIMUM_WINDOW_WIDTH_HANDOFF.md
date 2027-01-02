# Calculated minimum window width: handoff

Status (2 Jan 2027): implemented in `app/ui/content_width.py` and `app/main_sidebar.py`; user test passed.

Measured: the tabs area needs about 1048 px in English and 1077 px in German at 100% (Modern), so the window minimum is about 1330-1360 px with the sidebar. Hotspots decides it in both languages, after the Reports search box and the Commodity Market trade filters were shortened (they needed 1094 and 1101 px before). The classic themes need about 1051 px in English and 1095 px in German, where the tab names decide it. Exception: the extra Reports dropdown for By System / By Ship / By Commodity is not counted (`OPTIONAL_ATTR`), because it would add about 280 px; the search box next to it can be cut off at the minimum width. The Reports totals and notice texts are not counted either: the totals depend on the player's data, and with more than 100 sessions they widened the minimum to 1469 px. They now sit at the right end of the button row below the table. Mark any new data-dependent text in a button row the same way.

Recommended: Opus with medium effort. No Plan mode needed.

## Goal

Tab names, buttons and filter rows in the main window must never be cut off when the user makes the window narrower. Today they are: at the current minimum the tabs read "Minin", "Hotspc", "Mark", and Auto Options, Reset Filters, More filters, Nearest and Columns disappear off the right edge.

## Settled decisions

1. Measure the width the tab names and the button/filter rows need, in the current language and UI Scale. No fixed number.
2. Minimum window width = that content width, plus the sidebar when it is showing.
3. The divider between the tabs and the sidebar stops at the same content width.
4. With the sidebar hidden, the window may be narrower. Showing the sidebar again widens the window if needed.
5. The minimum is never wider than the screen. Some clipping may remain on a small screen with large text unless the sidebar is hidden.
6. Table columns keep scrolling sideways; their widths must not count towards the minimum.
7. No wrapping, shrinking or rearranging of tabs and buttons.

## Findings

- `app/main.py:551`: `self.minsize(1050, 680)`, a fixed value that ignores language and UI Scale. Keep 680 as the minimum height.
- `app/main.py:1011-1023`: `main_paned` (horizontal), `content_frame`, `self.notebook`. Tabs are added at 1077-1139. The sidebar is created at 1163.
- `app/main_sidebar.py`, where the content minimum is hardcoded as 600 in three places:
  - `_set_initial_sash` inside `_create_main_sidebar` (line 41)
  - `_reinitialize_sash_positions` (line 553)
  - `_constrain_sidebar_width` (line 737), which also limits divider drags and window resizes
- The sidebar is 280-500 px wide, scaled with UI Scale. `_last_sidebar_width` holds the current width.
- `_toggle_sidebar_visibility` (`app/main_sidebar.py:788`) shows and hides the sidebar. VoiceAttack also calls it (`app/va_bridge.py:250`).
- `_restore_window_geometry` (`app/main_sidebar.py:604`) restores the saved size, which may be below the new minimum. It runs from `app/app_startup.py:31`, after the splash, or from `app/main.py:2219` when there is no splash. `_reinitialize_sash_positions` follows 300 ms after the first one.
- `app/ring_finder_ui.py`: the Hotspots rows are `search_frame` (143), `buttons_frame` (197) and `results_header` with the view switch and Columns button (608). Everything sits in `scrollable_frame` inside a canvas, and `_on_canvas_configure` (`app/ring_finder.py:566`) forces it to the canvas width, so the tab's own requested width says nothing about the rows.
- Sizes from the user's setup (English, 100%, Modern theme): nothing is cut off at window width 1366 with the divider at 1068. At 1050 it is. Estimated need is about 1270-1370 with the sidebar. This comes from screenshots, not measurement.

## Open questions to settle by measuring

- Which tab needs the most width. Only Hotspots was looked at; check every main tab and sub-tab, in English and German.
- How to read the tab-strip width. `notebook.winfo_reqwidth()` may be inflated by wide tables inside the tabs; verify before relying on it.
- Rows that appear later, such as More filters and the filter rows of the other Hotspots views. Include their width too, so the minimum doesn't change while the app is in use.

## Watch out for

- Hide and show must set the new minimum in the right order, so the sidebar is not squeezed or the divider lost.
- Do not resize the window while it is maximized.
- Widening the window must keep it on the screen it is on; the user runs the app on a second monitor at negative or large X positions.
- A UI Scale change rescales the saved window and divider (`_ui_scale_resize_ratio`); the new minimum has to work with that.
- Classic themes get the same minimum width behavior, with no visual changes.
- `app/main.py` and `app/main_sidebar.py`: check line endings before patching.

## Checks

- `app\.venv\Scripts\python.exe -m py_compile` on the changed files.
- `app\.venv\Scripts\python.exe scripts\check_sidebar.py`. Extend it only if the minimum-width calculation is easy to test on its own.
- A measuring run in English and German at 100%, 125% and 150%, with config redirected to a temp file. Never write the real `app/config.json`.
- User test list: narrow the window to its limit, drag the divider left, hide and show the sidebar at the narrowest width, restart with a small saved window, switch to German, change UI Scale.

## When done

- Add one line under "New Features & Improvements" in `docs/patchnotes/PATCHNOTES_v5.9.6.md`.
- Move this file to `docs/archive/`.
- On 2 Jan 2027 the checkout already had uncommitted v5.9.6 version changes (`app/main.py`, `app/version.py`, the installer script, the splash image, `scripts/update_version.py`, the patch notes). They are not part of this task; leave them in place.
