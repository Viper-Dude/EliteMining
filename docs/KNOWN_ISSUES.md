# EliteMining — Known Issues

Found by reading the code at revision `c1f1c41` (v5.9.1). None of these has been reproduced by running the app or installer. Remove an entry when it is fixed.

| # | Issue | Severity | Status |
|---|---|---|---|
| 1 | Closing by voice can lose an active mining session | High | Confirmed in code, not tested |
| 2 | Uninstall may delete settings and the player's database | High | Needs verification |
| 3 | A ZIP update can overwrite the player's database and Variables | High | Confirmed in code, not tested |

## 1. Closing by voice can lose an active mining session

- **Source:** `_va_handle_app` and `_close_app_gracefully` in `app/va_bridge.py`; the normal path is `App._on_close` in `app/main.py`.
- **Cause:** the `APP:CLOSE` command calls `destroy()` directly. It skips the active-session and unsaved-preset prompts, the layout save and the final config save.
- **Next step:** decide whether a voice close should ask or save automatically, then use the normal close path. Test with an active session.

## 2. Uninstall may delete settings and the player's database

- **Source:** `[Files]` entries for `config.json`, `user_data.db`, `Variables` and `Ship Presets` in `EliteMiningInstaller.iss`.
- **Cause:** these entries use `onlyifdoesntexist` but not `uninsneveruninstall`, so Inno Setup may remove the files it installed. The uninstall message says configuration and Variables are kept.
- **Next step:** install, change settings, uninstall on a test machine and see what remains. If files are removed, add `uninsneveruninstall` to those entries.

## 3. A ZIP update can overwrite the player's database and Variables

- **Source:** `create_zip_package` in `app/create_release.py`.
- **Cause:** the ZIP contains `app/data/user_data.db` and `Variables/` at their live locations. Extracting it over an existing copy and choosing to replace files overwrites the player's data.
- **Next step:** tell ZIP users to back up or skip these files when updating. For a lasting fix, ship them as starter copies that the app uses only when none exist.
