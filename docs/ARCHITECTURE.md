# EliteMining — Architecture

How the application is built today, taken from the source code. Verified against revision `c1f1c41` (v5.9.1); Linux build, fonts and update check added on `linux-beta` after `9e4585f`; Discord sharing and the release steps updated after `5b6449c`; **Plot in game** added after `c540134`; EDData market source added after `40523dc`; VR window added after `e23474f`; EDData shared session added after `74b8e75`; Nearest view and its voice commands added after `2afa007`; cargo voice search added after `852e8de`; minimum window width added after `5cde3a5`; resize grip added after `7ae219a`.

This file covers structure and data flow. Rules live in [AGENTS.md](../AGENTS.md), PowerPlay lookup details in [ARCHITECTURE_NOTES.md](ARCHITECTURE_NOTES.md), VoiceAttack rules in [VOICEATTACK_RULES.md](VOICEATTACK_RULES.md) and the release workflow in [BUILD_RELEASE.md](BUILD_RELEASE.md).

## Overview

EliteMining is a single-process Windows desktop app. It reads the files Elite Dangerous writes, combines them with community market and system data, and exchanges small text files with VoiceAttack. There is no server component and no listening port.

```mermaid
flowchart LR
    Game[Elite Dangerous files] --> CM[CargoMonitor]
    Game --> FW[file_watcher]
    CM --> L[Journal listeners: tabs and sessions]
    CM --> UDB[(user_data.db)]
    CM --> MDB[(marketplace_cache.db)]
    FW --> MH[MarketHandler]
    MH --> ES[EDDN sender]
    CM --> ES
    EL[EDDN listener] --> MDB
    API[Spansh, Ardent, EDData, EDSM, Inara] <--> S[Search and market modules]
    S <--> MDB
    S <--> UDB
    S --> L
    L --> R[Reports: TXT, CSV, PNG]
    L <--> V[Variables/*.txt]
    V <--> VA[VoiceAttack profile]
```

## Technology and Entry Points

- Python (development environment: 3.13), Tkinter/ttk, SQLite, `requests`, `pyzmq`, `matplotlib`, Pillow, `pywin32` and optional `watchdog`. There is no requirements file; the versions in use exist only in `app/.venv`.
- `app/main.py` is the only application entry point. `Configurator.spec` packages it as one windowed `EliteMining.exe`.
- `tools/va_profile_reader` is a separate .NET Framework 4.8 helper that the app runs to read VoiceAttack's profile database.
- `scripts/` holds checks and release tools; it is not part of the running app.

## Application Lifecycle

**Startup** (`App.__init__` in `main.py`, on the UI thread):

1. Logging, localization and, in packaged builds, a single-instance mutex (an abstract socket on Linux).
2. Splash, config migration, theme, VoiceAttack folder detection.
3. `CargoMonitor`, which opens the user database and attaches to the current journal.
4. EDDN sender and listener, EDSM PowerPlay refresh, market handler.
5. `_build_ui()` creates every tab, then the file watcher starts.
6. Delayed work through `after()`: update check (4 s), journal catch-up (5 s), VoiceAttack profile check (12 s, packaged builds). The optional VR window opens 0.7 s after the main window's position is restored.

The order matters: later steps use objects created by earlier ones.

**Shutdown** (`App._on_close`): handles an active session and unsaved presets, saves the layout, stops services, flushes config, then destroys the window. A watchdog ends the process if this hangs for more than 5 seconds.

Two paths skip `_on_close`: restarting from the app (`theme_language.py`, which saves the session and config itself, then relaunches through a batch file, or `/bin/sh` on Linux) and the VoiceAttack close command (`_close_app_gracefully` in `va_bridge.py`, which destroys the window directly).

## Main Modules

Three large classes are assembled from mixins, one file per feature. A mixin shares its class's `self`, so method and attribute names must be unique across the class.

| Class | File | Holds |
|---|---|---|
| `App` | `main.py` | Main window, sidebar, most tabs, settings, VoiceAttack bridge, startup and shutdown |
| `ProspectorPanel` | `prospector_panel.py` | Mining tab: sessions, reports, graphs, statistics; also Bookmarks |
| `RingFinder` | `ring_finder.py` | Hotspots Finder and its six views |

| Area | Modules |
|---|---|
| Game files | `cargo_monitor.py`, `journal_reader.py`, `journal_parser.py`, `journal_catchup.py`, `file_watcher.py`, `market_handler.py` |
| Sessions and reports | `session_lifecycle.py`, `session_reports.py`, `mining_statistics.py`, `asteroid_log.py`, `reports_tab.py`, `report_details_view.py`, `report_analysis.py`, `mining_charts.py`, `mining_card_*.py`, `mining_missions*.py` |
| Hotspots Finder | `ring_finder_*.py`, `best_minerals_view.py` (Best Prices), `best_mining_view.py` (Where to Mine), `acquisition_view.py`, `merit_miner_view.py`, `surface_mining_view.py`, `nearest_view.py` (Nearest), `nearest_search.py` (its search order, and the numbered option list Sell My Hold also uses) |
| Market | `marketplace_api.py`, `commodity_market_tab.py`, `multi_mineral_tab.py`, `cargo_sell_planner.py`, `commodity_catalog.py` |
| Systems and routes | `system_finder_api.py`, `star_systems_tab.py`, `system_tracking.py`, `system_info_cache.py`, `route_planner.py`, `route_tab.py`, `distance_calculator_tab.py`, `edsm_*.py` |
| Fleet carrier and commander | `fleet_carrier_*.py`, `carrier_names.py`, `commander_tab.py`, `commander_data.py` |
| VoiceAttack | `va_bridge.py`, `voice_replies.py` (spoken and overlay answers), `va_variables.py`, `voiceattack_controls_tab.py`, `ship_presets.py`, `announcements_tab.py`, `announcer.py`, `va_profile_update.py` |
| Storage | `config.py`, `user_database.py`, `eddn_listener.py`, `local_database.py`, `backup_restore.py` |
| Shared UI | `ui/` (theme, dialogs, themed widgets, table sorting, `content_width.py` for the minimum window width, `resize_grip.py`), `overlays.py`, `vr_window.py`, `column_visibility_helper.py`, `localization/` |
| App support | `app_startup.py`, `app_utils.py`, `logging_setup.py`, `update_checker.py`, `theme_language.py` |

## Internal Communication

- Tabs reach shared services through object references: `App` attributes, `ProspectorPanel.main_app` and `CargoMonitor.main_app_ref`. There is no event bus or service registry.
- Live journal events go through `CargoMonitor.add_journal_listener()`. Cargo processes each batch first, then the listeners receive it on the UI thread. One failing listener does not stop the others.
- `App` sets shared database paths as class attributes, such as `SystemFinderAPI.EDDN_CACHE_PATH`.
- No module imports `main.py`. Some imports are placed inside functions to avoid import cycles, so check for a cycle before moving one to the top of a file.

## Elite Dangerous Integration

| Source | Reader | Used for |
|---|---|---|
| `Journal.*.log` | `CargoMonitor`, every 0.5 s | Cargo, sessions, location, carrier, missions, PowerPlay |
| `Cargo.json`, `Status.json` | `CargoMonitor`, when modified | Hold contents, capacity, fuel |
| `Market.json` | `file_watcher.py` → `MarketHandler` | EDDN upload, carrier stock |
| `NavRoute.json` | `file_watcher.py` and `system_tracking.py` (every 2 s) | Route and jumps left |

- `journal_reader.py` reads by byte offset and returns only complete lines.
- `CargoMonitor` follows new journal files. `JournalParser` turns events into database records; it does not follow files itself.
- `journal_catchup.py` processes events written while the app was closed, resuming from `journal_scan_state.json`. A first install scans the full history.
- `asteroid_log.py` keeps its own offsets, so its history can be filled in independently.
- The app only reads the game's files, except for the manual limpet correction, which updates `Cargo.json`.

**Mining sessions:** prospector events feed `SessionAnalytics`, and tonnage comes from cargo changes since the session started. Stopping a session writes a TXT report, a row in `sessions_index.csv` and graphs. The CSV is an index and can be rebuilt from the TXT reports.

## VoiceAttack Integration

Communication uses text files in `Variables/`:

- **App → VoiceAttack:** settings, fire groups, route values, session summary and `soundPath_<event>`.
- **VoiceAttack → app:** `eliteMiningCommand.txt` (checked every 250 ms, then cleared), `soundTrigger.txt` (every 300 ms), and changed settings files (every 500 ms). The `SEARCH:NEAREST`, `SELL`, `REPEAT`, `PLOT` and `ROUTE` commands are answered with speech and on the text overlay through `voice_replies.py`. `REPEAT`, `PLOT` and `ROUTE` go to the view that searched last, `nearest_view.py` or `cargo_sell_planner.py` (`App.sell_options_latest`).
- The app can also run a VoiceAttack command with `VoiceAttack.exe -command`: "Plot next waypoint" from the Route tab, which reads `routeNextSystem.txt`, and the internal `((Plot selected system))` for **Plot in game** and "Plot option", which reads `routePlotSystem.txt`. Text sent with `-PassedText` arrived empty in VoiceAttack 2, so it isn't used.

**Profile updates:** `va_profile_update.py` reads the player's bindings through `va_profile_reader.exe`, merges them into the shipped `.vap`, and the player imports the result in VoiceAttack.

**EliteVA (EliteAPI):** the shipped profile uses its variables, key bindings and events. The Python code does not. The installer offers it as an option; the ZIP always includes it.

`EliteMiningPlugin/` is a C# plugin that is not shipped; the installer entries are disabled.

## Storage

Development data lives in `app/`. Installed data lives in the `app` folder under the install directory, with `config.json` one level above it.

| Store | Owner | Contents |
|---|---|---|
| `data/user_data.db` | `user_database.py`, `asteroid_log.py` | Hotspots, visits, ring notes, surface bodies, asteroid log. **Player data, cannot be downloaded again** |
| `data/marketplace_cache.db` | `eddn_listener.py`; also written by market, PowerPlay and carrier-name code | Prices, stations, coordinates, PowerPlay, system info, carrier names |
| `data/edsm_powerplay.db` | `edsm_powerplay.py` | EDSM's daily PowerPlay file, replaced as a whole |
| `data/galaxy_systems.db` | `local_database.py` | Bundled populated systems, replaced by each install |
| `config.json` | `config.py` | Settings, window layout, table columns |
| `Reports/Mining Session/` | `session_reports.py`, `reports_tab.py` | Reports, CSV index, graphs, cards |
| `Ship Presets/`, `mining_bookmarks.json`, `mining_missions.json`, `last_carrier_data.json` | Their feature modules | Player data in JSON |

- Database code opens a short-lived connection per operation. The user database, market cache and EDSM file use WAL mode so readers do not block writers.
- `UserDatabase` runs its migrations at startup and records most of them in `migration_history`.
- Prices, stations and coordinates are deleted after 14 days, and the market cache has a 350 MB size check.
- Config writes are atomic and limited to one every 0.5 s. A delayed change stays in memory until the next save or `flush_config()`.

## External Services

| Service | Used for | Notes |
|---|---|---|
| EDDN (ZeroMQ) | Live prices, PowerPlay, system info, carrier names | Always on, receive only |
| EDDN (upload) | Market and jump/location data | On by default, can be turned off in Settings; includes the commander name as uploader ID |
| Spansh | Ring, system and surface searches, market data, routes, name suggestions | |
| Ardent | Market data | |
| EDData | Market data | Same paths and fields as Ardent. 180 requests per minute; skipped for 60 s after a failure, or for as long as a rate limit asks |
| EDSM | Coordinates, ring details, daily PowerPlay file | |
| Inara | PowerPlay and system info | HTML page, limited batches |
| GitHub | Update check at startup | Opens the browser; the app does not download or run installers. Linux looks for the newest release, pre-releases included, that holds a Linux archive |
| Discord | Sharing a mining card | Only when the player clicks Share: copies the card image and opens the channel in the Discord app, or the browser without it. The app sends nothing and holds no webhook |

- **Market searches** query Ardent, EDData, Spansh and the local EDDN cache in parallel, keep the newest price per station, and save results back to the cache. If one source fails, the others are still used. EDData runs in its own thread pool over a shared session that keeps connections open (a dropped one is retried once), and a search waits at most 1 s for it after the others are done.
- **Service status** in the footer lists Ardent and EDData separately, but market data counts as offline only when neither answers.
- **PowerPlay** merges the app's own records with the EDSM file; the newest wins.
- `api_uploader.py` is off by default, and nothing currently sends new sessions through it.

## Threading

- Tkinter runs on the main thread. Slow work runs in daemon threads that return results with `after(0, ...)`.
- Searches use a stop event or request number, so late results from an older search are ignored.

| Long-running worker | Module |
|---|---|
| Journal, cargo and status monitor | `cargo_monitor.py` |
| Journal cache writes (one queue, keeps journal order) | `cargo_monitor.py` |
| Asteroid log writer | `asteroid_log.py` |
| EDDN listener and hourly cleanup | `eddn_listener.py` |
| EDDN journal upload queue | `eddn_sender.py` |
| EDSM PowerPlay refresh | `edsm_powerplay.py` |
| Market and route file watcher | `file_watcher.py` |

VoiceAttack and route polling are `after()` timers on the main thread, so they must stay fast.

**Known exception:** when `CargoMonitor` detects a new cargo capacity, it calls `App._on_cargo_capacity_detected` directly from its worker thread, and that method uses Tk variables. Do not copy this pattern.

## Build and Installer

`app/create_release.py` runs these steps in order:

1. Clears shortcuts from the `.vap` profile, when a new profile version is set.
2. Resizes the splash image.
3. Runs PyInstaller with `Configurator.spec`.
4. Builds `va_profile_reader` with `dotnet`.
5. Builds the Linux archive in WSL with `scripts/build_linux.py`; a failure stops the release.
6. Creates the ZIP.
7. Compiles `EliteMiningInstaller.iss` with Inno Setup.

The installer looks for VoiceAttack and offers the profile and EliteVA when it finds it. On upgrade:

- **Kept:** `config.json`, `Variables/`, ship presets and the live `user_data.db`.
- **Replaced:** the program, images, translations and `galaxy_systems.db`. Sound packs are replaced when their version changes.
- A reference copy of the hotspot database is installed for the app to merge from, then removed by the app.

The ZIP has no upgrade logic: it contains a starting `user_data.db` and `Variables/`, so extracting it over an existing copy replaces the player's files.

`scripts/build_linux.py` builds the Linux beta archive with the same spec file. It contains no player files: the packaged Linux app copies the bundled hotspot database to `data/user_data.db` on first start, and the default ship presets when the player has none, so extracting a newer archive keeps the player's data. On Linux the app leaves colour emoji fonts out (`app/linux_fonts.conf`), because Tk can crash on them.

## Unreferenced Code

No import of these modules was found at the verified revision. Check again before relying on or removing them: `marketplace_finder.py`, `va_database.py`, `va_binary_reader.py`, `va_keybind_manager.py`, `va_profile_helper.py`, `va_profile_updater.py`, `va_profile_importer.py`, `va_export_helper.py`, `check_tables.py`, and `app/fix_metalic_typo.py` (the version in `migrations/` is used).
