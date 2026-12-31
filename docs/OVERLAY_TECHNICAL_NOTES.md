# Overlay Technical Notes

## Architecture

Two overlay classes in `app/overlays.py`:
- **TextOverlay** — event-driven (mining events, prospector results). Shows temporarily, auto-hides after duration.
- **CargoTextOverlay** — persistent. Updates every 2 seconds while enabled, from `_periodic_integrated_cargo_update` in `app/main.py`.

Both render on the **game monitor** using `get_game_monitor_offset()` which finds the Elite Dangerous window via `EnumWindows`.

## Critical Rules

### TextOverlay: Must use `withdraw()` / `deiconify()`
- `withdraw()` to hide, `deiconify()` to show
- **Must call `_set_window_position()` after `_fit_window_to_content()` every time before showing** — Windows can reset the window position to the parent app's monitor otherwise
- Do NOT hide it with `-alpha 0`. The only use of alpha is in `_show_on_top()`: a newly created window is revealed after 60 ms, so its first-draw outline isn't visible
- Never resize a live window to a new size. `_prepare_window()` rebuilds it through `reinstate()` and `_base_size` when the size must change

### CargoTextOverlay: hide by destroying the window
- `hide()` destroys the window and `update_cargo()` builds a new one when it is about to show. A window kept on screen at alpha 0 gets a black ghost copy from Windows when the UI thread stalls, and a hidden leftover window can reappear or render oversized
- `create_overlay()` starts at `-alpha 0`, and `update_cargo()` sets `-alpha 1` after the text is drawn
- Uses a **fixed-size window** (700x600) with transparent background (`#000001` + `-transparentcolor`)
- Text is right-aligned (`anchor="ne"`, `justify="left"`) so it hugs the right edge of the screen
- When the game window moves, the overlay is rebuilt at the new position, not moved

### Font Size Changes (CargoTextOverlay)
- `set_font_size()` clears the canvas (`canvas.delete("all")`) and resets `_outline_items = []`; the next update draws the text again
- Keep the window size fixed; do not resize it to fit the content

## Game Focus / Visibility Logic

The periodic update loop (`_periodic_integrated_cargo_update`) manages overlay visibility:

### When "Only show when game focused" is ENABLED:
- **Game focused** → show overlays (`_game_hidden = False`)
- **Game not focused** → hide overlays (`_game_hidden = True`)

### When "Only show when game focused" is DISABLED:
- **Game window exists** → show overlays (`_game_hidden = False`)
- **Game not running** → hide overlays (`_game_hidden = True`)
- Overlays should NEVER show when the game is not running

### Other hide rules
- "Hide in Supercruise" sets `_sc_hidden`, and "Only during Mining Session" sets `_session_hidden`. Auto Prices ignores both
- All flags are worked out again every 2 seconds
- The VR window (`app/vr_window.py`) ignores all of these rules

## DPI Awareness

- Uses `SetProcessDpiAwareness(1)` = System DPI Aware (locks to primary monitor DPI at startup)
- `SetProcessDpiAwareness(2)` (Per-Monitor) is NOT safe with tkinter
- DPI or resolution changes require app restart — documented in README Known Limitations

## Multi-Monitor Debugging Checklist

If overlays stop appearing on the correct monitor:
1. Verify `_find_game_window_rect()` returns valid coordinates
2. Verify `_set_window_position()` is called AFTER `_fit_window_to_content()` in TextOverlay's `_prepare_window()`
3. Check that `_game_hidden` flag is being set/cleared correctly in the periodic update loop
4. Confirm the correct show/hide method is used for each overlay type (see Critical Rules above)
