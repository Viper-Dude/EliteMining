<a name="top"></a>

# <img src="https://github.com/Viper-Dude/EliteMining/blob/main/app/Images/logo_multi.ico" width="32" height="32"> EliteMining
[![Discord](https://img.shields.io/badge/Discord%20Community-Join%20Server-5865F2?style=for-the-badge&logo=discord&logoColor=white)](https://discord.gg/5dsF3UshRR)

<p align="center">
  <img src="https://github.com/Viper-Dude/EliteMining/blob/main/app/Images/EliteMining_main_logo.png" alt="EliteMining Logo" width="100%">
</p>

**EliteMining** is a mining companion for Elite Dangerous. Find hotspots, compare sell prices, track mining sessions, and receive mineral announcements without VoiceAttack. Optional VoiceAttack integration adds voice commands, hotkeys, and automated mining sequences.

**VR (new, beta):** a separate window for showing your mining data in your headset, not yet tested by VR players. See [Using EliteMining in VR](#using-elitemining-in-vr-beta).

**Linux:** an experimental beta is available. See [Installation on Linux](#installation-on-linux-experimental-beta).

💡 **Tip:** Most tables throughout the app support right-click for additional options — copying data, opening systems in Inara/EDSM/Spansh, saving to your local database, exporting results, and more context-specific actions. Sorted columns show an up/down arrow, and hovering a comment or note shows its full text.

---

<details open>
<summary>Table of Contents</summary>

- [Features and Usage Options](#features-and-usage-options)
- [Requirements](#requirements)
- [Installation](#installation)
  - [Installation on Linux](#installation-on-linux-experimental-beta)
  - [Enable VoiceAttack Plugins](#enable-voiceattack-plugins)
  - [Keeping Your Shortcuts During Profile Updates](#keeping-your-shortcuts-during-profile-updates-v566)
- [VoiceAttack Controls](#voiceattack-controls)
  - [Firegroups & Fire Buttons](#firegroups--fire-buttons)
  - [Mining Controls](#mining-controls-voiceattack)
  - [Voice Feedback](#voice-feedback)
  - [Voice Commands](#voice-commands)
- [EliteMining App](#elitemining-app)
  - [Themes](#themes)
  - [Customize Table Columns](#customize-table-columns)
  - [Text Overlay](#text-overlay)
  - [Using EliteMining in VR](#using-elitemining-in-vr-beta)
- [Hotspot Finder](#hotspot-finder)
- [PowerPlay Merit Mining](#powerplay-merit-mining)
- [Commodity Market](#commodity-market)
  - [Sell My Hold](#sell-my-hold)
- [Route Planner](#route-planner)
  - [Fleet Carrier Route Planner](#fleet-carrier-route-planner)
- [Mining Missions](#mining-missions)
- [Ring Mining Reference](#ring-mining-reference)
- [Star Systems](#star-systems)
- [Distance Calculator](#distance-calculator)
- [Fleet Carrier](#fleet-carrier)
  - [Carrier Commodities](#carrier-commodities)
- [Commander](#commander)
- [Backup & Restore](#backup--restore)
- [Getting Started](#getting-started)
- [Mining Session](#mining-session)
  - [Session Options](#session-options)
  - [Analytics](#mining-analytics)
  - [Reports](#reports)
  - [Statistics](#mining-statistics)
- [Bookmarks](#bookmarks)
- [Ship Presets & Cargo Monitor](#ship-presets--cargo-monitor-sidebar)
- [Settings](#settings-tab)
  - [Limpet Warning](#limpet-warning)
  - [Announcements](#announcement-panel)
- [VoiceAttack Commands](#voiceattack-commands)
- [Mining Presets](#mining-presets)
- [Usage Tips](#usage-tips)
- [Compatibility](#compatibility)
- [Known Limitations](#known-limitations)
- [Training Speech Recognition](#training-speech-recognition)
- [FAQ](FAQ.md)
- [Community & Resources](#community--resources)
- [License](#license--third-party-notices)
- [Credits](#credits)

</details>

---

## Features and Usage Options

### Standalone (Without VoiceAttack)

- **Find mining spots** — Use the Hotspots tab to search 80,000+ hotspots and galaxy-wide ring data, including overlaps and RES sites.
- **Find buyers** — Compare mineral prices, trade goods, or sale options for your whole cargo hold.
- **Mine for Powerplay merits** — [Merit Miner](#powerplay-merit-mining) finds the nearest systems of your power where you can mine a mineral for merits, and where to sell it.
- **Track mining** — Live prospector reports, cargo and engineering materials, session history, charts, and reports.
- **Hear announcements** — Choose minerals and thresholds, with optional in-game text overlays.
- **Manage your setup** — Mining missions, bookmarks, ship presets, and backup/restore.

See [Session Options](#session-options) for automatic session start, resume, and end.

### With VoiceAttack Integration (Optional)

Adds voice/hotkey mining sequences, collector and prospector deployment, targeting, repeated mining cycles (1–10), and ship presets. The installer includes [EliteVA by Somfic](https://docs.somfic.dev/projects/eliteva).

[Back to Top](#top)

---

## Requirements
<details open>
<summary>Click to expand</summary>

**Essential:**  
- **Windows 10/11** (64-bit)
- **Elite Dangerous** (PC version)  
- **500 MB free disk space** (for installation and local data cache)

**For the Linux beta (instead of Windows):**  
- **64-bit PC** with Ubuntu 22.04 or newer, or another distribution of similar age
- **X11**, or Wayland with XWayland

**For VoiceAttack Integration (Windows only):**  
- **[EliteVA (API) by Somfic](https://docs.somfic.dev/projects/eliteva)** *(included in installer)*  
- **[VoiceAttack](https://voiceattack.com/)** – Paid version  
- **Microphone** for voice commands  


### Keybind Requirement for EliteVA

EliteVA requires a custom keybinds file (such as `Custom.binds`, `Custom.*.binds`, or an HCS `Custom.*.*.binds` file):

- If you already use a custom keybinds file (for example, from HCS VoicePacks or your own setup), you’re all set—no changes needed.
- If you don’t have a custom keybinds file yet:
  1. Open **Elite Dangerous → Options → Controls**
  2. Set preset to **Custom**
  3. For each controller you want to use (keyboard, mouse, joystick, HOTAS, gamepad), make sure to assign at least one key or button in each of the four controller sections (Keyboard, Mouse, Joystick, Gamepad).  
     - This ensures Elite Dangerous saves your bindings for all devices.
  4. Click **Save** — this will create or update your `Custom.binds` file (or a similarly named custom file).

**Tip:**  
If you use multiple controllers, always check that each one is recognized and has at least one binding set before saving. This prevents missing controls in your custom binds file.

### Custom Keybinds for Mining Control  
VoiceAttack profile includes a dedicated **"Custom Keybinds for Mining Control"** category. Configure your mining hotkeys here instead of searching through the entire profile.

**Note:** VoiceAttack is optional. EliteMining App can run standalone.  

</details>

[Back to Top](#top)

---

## Installation

- **Installer:** Run `EliteMiningSetup.exe` (includes VoiceAttack profile)  

> **Antivirus Notice:** If your antivirus flags the application, this is a common false positive with Python-compiled apps - simply add an exclusion for the installation folder.
> 
> **After Updates and New Installs:** System/ring location may appear empty until you relog into Elite Dangerous (one-time refresh).

### Included Components  
The installer bundles the **EliteVA plugin**. No separate download required.  

### VoiceAttack  Installation  
1. In VoiceAttack, click the small arrow next to the profile buttons and choose **Import Profile**  
2. Select the bundled **EliteMining profile** (`EliteMining v<version>-Profile.vap`)
3. Configure your mining hotkeys in the **"Custom Keybinds for Mining Control"** category

### Enable VoiceAttack Plugins
VoiceAttack must have plugin support enabled and the EliteAPI plugin activated:

1. Open **VoiceAttack → Options → General**
2. Enable **"Enable Plugin Support"** checkbox
3. Click **"Plugin Manager"**
4. Enable this plugin:
   - ✓ **EliteAPI (v4 EliteVA.dll)**
5. Click **OK** and **restart VoiceAttack** for changes to take effect

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/voiceattack_plugin.png" width="900"><br>
*Enable the EliteAPI plugin in VoiceAttack*

### Keeping Your Shortcuts During Profile Updates (v5.6.6+)
When a new VoiceAttack profile is available, EliteMining copies your key, joystick and mouse shortcuts into it automatically. No profile export is needed.
1. Start EliteMining after updating and click **Yes** on the profile update prompt
2. If asked, close VoiceAttack and click **Yes**
3. Check that the profile found is yours and click **Yes** to copy its shortcuts
4. Open VoiceAttack, click **Import Profile** and select the file shown in the confirmation
5. Select the new profile and delete the old EliteMining profile if you like

The confirmation lists any shortcut that could not be carried over (for example, if a command was renamed or removed), so you know which ones to set again.

**Run it again any time:** Settings → **Preserve / Re-apply Keybinds** copies your current shortcuts into the newest EliteMining profile file.

**Fallback:** If EliteMining cannot read your shortcuts automatically, or finds more than one profile that could be yours, it asks you to export your current profile instead (small arrow next to the profile buttons → **Export Profile**, save as *VoiceAttack Profile Expanded as XML*) and merges from that file.

**Tips:**
- Keep your profile name starting with "EliteMining" so it can be found automatically
- Keep only one EliteMining profile in VoiceAttack to avoid the export fallback
- Always check your key and joystick shortcuts after a profile update

### Adding Custom Commands

**Recommended:** Create a separate profile for your custom commands instead of editing the EliteMining profile directly.

1. In VoiceAttack, create a new profile (e.g., "My Custom Commands")
2. Add your custom commands to this profile
3. Open the EliteMining profile → **Profile Options** → **Include Commands from Other Profiles**
4. Select your custom profile from the list

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/voiceattack_profile_options.png" width="900"><br>
*Include custom profiles to add your own commands without modifying EliteMining*

Your custom commands stay separate and survive EliteMining profile updates and keybind merging.

**Note:** Commands in EliteMining profile take priority over included profiles if names conflict.

### Installation on Linux (experimental beta)

1. Download `EliteMining-<version>-linux.tar.gz` from [Releases](https://github.com/Viper-Dude/EliteMining/releases)
2. Extract it, for example to your home folder:
   ```bash
   tar -xzf EliteMining-*-linux.tar.gz -C ~
   ```
3. Start it:
   ```bash
   ~/EliteMining/Configurator/EliteMining
   ```

To update, close EliteMining and extract the new archive to the same place. Your settings and data are kept.

The journal folder of Steam (normal or Flatpak) is found automatically. With Lutris, Heroic, plain Wine or Snap Steam, choose it in **Settings**. More help, including how to report a problem, is in [EliteMining for Linux](docs/LINUX_INSTALL.md).

[Back to Top](#top)

---

## EliteMining App  

Use the app to track mining, search for locations and prices, and configure announcements and optional VoiceAttack automation.

*Screenshots in this guide may differ slightly from the current version, as the app is updated regularly. Layouts, labels and colours can change between releases.*

### Start EliteMining  
- EliteMining Desktop icon or direct: `\EliteMining\Configurator\EliteMining.exe`

### Themes

Choose **Classic Orange**, **Classic Dark**, **Navy**, **Modern Dark**, or **Modern Orange** using the theme button at the bottom of the app or in **Settings → Interface**. **Navy** is the default for new installs. Changing themes requires a restart; table functions and column customization work across all themes.

### Customize Table Columns

Click **Columns** above a table to open **Customize Columns**. Select a column and use **Move Left** or **Move Right** to change its position, and tick **Visible** for the columns you want to see.

- **Apply** saves the order and visibility separately for each table and keeps them between app restarts.
- **Cancel** discards changes.
- **Reset to Default** restores the original order and shows all available columns; click **Apply** to save the reset.

Column settings open only through the **Columns** button. Right-clicking rows still opens their usual action menus.

<img src="Screenshot/customize_columns.png" alt="Customize Columns dialog with ordering and visibility controls" width="420"><br>

[Back to Top](#top)

---

## VoiceAttack Controls

Configure automation sequences for VoiceAttack integration. These settings can be adjusted via GUI even if running standalone.

### Firegroups & Fire Buttons

Configure Elite Dangerous firegroups (A-H) and fire buttons (Primary/Secondary) for automated mining sequences:

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/voiceattack_firegroups.png" width="900"><br>
*Firegroups configuration for mining tools and fire button assignments.*

**Available Tools:**
- **Mining Lasers/MVR** – Automated laser mining with configurable duration
- **Discovery Scanner** – System honk on FSD arrival  
- **Prospector Limpet** – Launch and auto-target asteroids
- **Pulse Wave Analyser** – Core asteroid scanning
- **Seismic Charge Launcher** – Fissure targeting for core mining
- **Weapons** – Defense firegroup configuration
- **Sub-surface Displacement Missile** – Deposit extraction

### Mining Controls (VoiceAttack)

Control mining sequence timing and automated behaviors:

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/voiceattack_mining_controls.png" width="900"><br>
*Mining controls for automation sequences.*

**Timers:** Configure duration for laser periods, pauses, and delays (1-50 seconds range)

**Toggles:**
- **Cargo Scoop** – Auto-retract when mining completes
- **Headtracker Docking Control** – Toggle headtracker (F9) for docking
- **Laser Mining Extra** – Second laser period with cooldown pause
- **Night Vision** – Auto-enable when starting mining
- **Power Settings** – Max engines during mining, balance when complete
- **Prospector Sequence** – Auto-target prospector after launch
- **Pulse Wave Analyser** – Auto-switch to PWA firegroup after mining
- **Target** – Deselect prospector when mining completes

**FSD Jump Sequence:**
- **FSD Jump Sequence** – Auto-jumps to the next system after each FSD jump
- **Open System Map** – Optionally opens/closes the system map before the jump
- **FSD System Map Timer** (8-30s) – How long the map stays open, used when Open System Map is on
- **FSD Jump Pause Timer** (8-30s) – Pause before the next jump, used when Open System Map is off
- **Auto Honk** – Scan system automatically on FSD arrival; FSD Jump Sequence waits for this to finish, works independently of it

All FSD Jump Sequence settings above are saved as part of ship presets.

**Prospector:**
- **Prospector Sequence** – Master control; enables Target Prospector and Thrust Up
- **Continuous Seq.** – Keep repeating the prospector sequence automatically
- **Continuous Prospector Sequence Timer** (1-30s, decimals allowed e.g. 2.5) – Pause between each cycle of the Continuous Sequence; greyed out while Continuous Seq. is off
- **Prospector cooldown time** (1.0-6.0s, default 2.6s) – Time before you can fire the next prospector
- **Prospector Sound Effect** – Audio notification when the cooldown ends and the next limpet is ready to fire
- **Thrust Up** – Apply upward thrust when firing a prospector
  - **Thrust up duration** (0.5-3.5s, default 1.5s) – Duration of the upward thrust
  - **Delay Thrust up scoop retracted/closed** (0.0-5.0s, default 1.6s) – Delay before thrust up when the cargo scoop is retracted
  - **Delay Thrust up scoop deployed/open** (1.0-5.0s, default 3.8s) – Delay before thrust up when the cargo scoop is deployed

💡 **Tip:** Use "Stop all profile commands" in VoiceAttack to interrupt any active sequence.

💡 **Reset interrupted / out-of-sync sequences:** If a mining sequence is interrupted and a toggle ends up in the wrong state (e.g. lasers won't fire when they should), use the **"Stop and Reset"** command (also recognised: *"Stop and reset all profile commands"*, *"Stop all"*, *"Reset all"*) to clear every sequence flag and return the profile to a clean baseline.

### Voice Feedback

Plays a sound or spoken voice for mining events, such as starting or resetting the mining sequence. Pick a sound set and a female or male voice per event, or use a computer voice instead. Turning Voice Feedback off also silences the spoken answers to "Find nearest" and "Where can I sell my cargo"; the text overlay still shows them.

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/voice_feedback.png" width="900"><br>

### Voice Commands

Lists every voice command in the EliteMining profile, so you can look up what to say without opening VoiceAttack. Pick a group to browse, or type in Search to find a command in any group. Click a command to see what it does and the other ways you can say it.

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/voice_commands.png" width="900"><br>
*Voice Commands list with what each command does and its other phrases.*

[Back to Top](#top)

---

## Hotspot Finder

The Hotspots tab is an advanced mining search tool. Search saved hotspots and Spansh ring data by mineral, ring type, and distance. Right-click results for prices, bookmarks, and ring data.

### Key Features

#### Searching and Filters

- **Data Source** — Choose Local Database (saved rings and scans), Spansh, or Both. Ring Type Only finds rings without requiring hotspots.
- **Mineral and ring filters** — Choose a mineral, ring type, distance, and minimum hotspot count (1–20 when a mineral is selected).
- **Two minerals** — Use the **And** box under Mineral to find systems with a second mineral too, either anywhere in the **same system** or in the **same ring**. Rings are listed in ring-number order, shaded one colour per system. Not available with All Minerals, Overlaps Only, RES Only or Ring Search.
- **Search range** — Local searches support up to 500 LY; Spansh hotspot coverage is typically around 50 LY, and Ring Search reaches 300 LY.
- **Overlaps and RES sites** — Find double/triple hotspots and Resource Extraction Sites. The bundled data includes 161 overlaps and 71 RES locations.
- **Power/State** — With Local, Fortified and Stronghold search up to 500 LY; Exploited and Unoccupied cover the nearest systems and those already seen; Expansion and Contested only those already seen. With Spansh or Both, only Fortified and Stronghold are offered, within Max Distance.
- **PowerPlay column** — Filled from Spansh and saved PowerPlay information for every data source. Your own visits update information immediately; coverage elsewhere depends on other commanders. Double-click a System or PowerPlay cell to open Inara and refresh its PowerPlay information.

#### Prices and PowerPlay

- **Best Minerals to Mine** — Right-click a ring or system and choose **Show Best Prices** to compare sell prices for its hotspot minerals. The prices appear in the **Best Prices** view of the search results; switch back with **Hotspots**. Use **+ Add Minerals** to include minerals without hotspots, such as Osmium.
- **Auto Prices** — With Auto-Search enabled, fetch prices after arriving in a system with known hotspots and switch the results to **Best Prices**. They switch back to Hotspots after the Auto Prices display time unless you use the app (turn this off with **Return to Hotspots**). Use **Auto Options > Auto Prices Options** to choose in-system prices or [overlay results](#text-overlay).
- **Where to Mine** — Click the **Where to Mine** view of the search results to list the nearest mining systems around the Reference System, nearest first, with the best sell price for their hotspot minerals. **Sell Within** sets how far from each mining system the buyer may be.
- **Nearest** — Pick a mineral in the **Nearest** view and click **Find** to list the three nearest systems with known hotspots for it, measured from the Reference System, with the best ring in each and its ring type. Only Pristine rings are listed, and Platinum only in Metallic rings. It always searches local data and Spansh, up to 200 LY. With VoiceAttack, say "Find nearest Platinum" to open this view and search from your current system, then "Plot option two". See [App Control](#app-control).
- **Find Acquisition Systems** — Right-click a Fortified/Stronghold system and choose **Show Acquisition Systems**, or select one and click **Acquisition**, to list nearby Unoccupied systems buying the minerals mined there in the **Acquisition** view of the search results. Pick one mineral in the view to check only that one. The view says when the system belongs to another power. See [PowerPlay Merit Mining](#powerplay-merit-mining).
- **Merit Miner** — Pick your power and a mineral, then click **Search** in the **Merit Miner** view. It lists the nearest Fortified or Stronghold systems of your power with hotspots for that mineral, measured from the Reference System, and the best-paying Unoccupied system within 20 ly (Fortified) or 30 ly (Stronghold) to sell it for merits, with station, pad, demand and price. Your power is read from your game journal each time you log in; you can also pick it in the view. Right-click a result and choose **Show All Buyers** to see every buyer near that system in the **Acquisition** view.
- **Inara check** — Double-click a system in any search results view to open it on Inara. If Inara has newer PowerPlay information, the app saves it and shows it; Merit Miner and Acquisition mark results that no longer earn merits.

#### Saving and Automatic Updates

- Journal scans are imported automatically, and newly discovered hotspots are tracked.
- **Auto Options** (Hotspots tab) holds the Auto-Search, Auto Switch and Auto Prices checkboxes in one dropdown.
- **Auto-Search** searches after jumps and refreshes after ring scans; your choice is remembered.
- Right-click Spansh results to save up to 50 selected rows locally or update missing reserve levels.
- **Auto-Save** (Spansh/Both only, off by default) saves new hotspots without changing existing entries.

#### Surface Mining (beta)

Click the **Surface Mining** view to find landable bodies with surface mining locations for the Rhino, nearest to the Reference System. Filter by **Max Distance**, **Body Type** and **Volcanic only**, or tick **Favourites only** or **Mined only** to list just your starred or Rhino-mined bodies at any distance; **Mining Locations** shows how many sites each body has. **Mined** shows the tonnes of each mineral you have refined there with the Rhino, read from your journals including earlier runs, and **Last Mined** shows when you last mined there. Bodies the view finds and your own surface scans are saved, so earlier finds still show when Spansh is unavailable. Tick **My power's acquisition systems** to list only your power's Fortified systems within 20 Ly and Strongholds within 30 Ly of the Reference System, the range for Acquisition mining. Right-click a body to show Acquisition systems for it, mark it as a favourite or add a comment, for example the minerals you found there. Minerals at each location show in game after you map the body with the Detailed Surface Scanner. Click **Mining Guide** for a short Rhino guide: equipping your ship, choosing a mining location, finding and working a deposit, and transferring and selling the haul, with a link to CMDR Dunn Actual's full field guide. This is an early version and may change.

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/surface_mining.png" alt="Surface Mining view with nearby landable bodies, body type, volcanism and mining locations" width="900"><br>
*Surface Mining view: the nearest landable bodies with surface mining locations.*

### Setting & Managing Overlap/RES Data
- **Edit Ring Data** – Right-click a ring saved in your local database to set hotspot counts, reserve level, overlaps (2x, 3x), RES sites (Hazardous, High, Normal, Low), ring type, visit count and density
- **Remove Overlap/RES** – Select "None" for overlap, or untick the RES boxes, to remove existing entries
- **Bookmarks** – Overlap and RES data saved in bookmarks also syncs to the Ring Finder database
- Data is stored locally and appears in all future searches

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/ring_finder_edit_ring.png" width="400"><br>
*Edit Ring Data, opened from the right-click menu.*

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/ring_finder.png" width="900"><br>
*Hotspots tab showing search results with mineral filters, the second mineral box and distance calculations.*

<details>
<summary>View Where to Mine, Merit Miner, Nearest, acquisition searches and Best Prices examples</summary>

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/where_to_mine.png" alt="Where to Mine view with the nearest mining systems, best sell prices and demand" width="900"><br>
*Where to Mine view: the nearest mining systems with the best price and demand for their minerals within Sell Within.*

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/merit_miner.png" width="900"><br>
*Merit Miner view: the nearest mining systems of your power and where to sell for merits.*

<img src="Screenshot/ring_finder_nearest.png" alt="Nearest view with the three nearest systems with hotspots for the chosen mineral" width="900"><br>
*Nearest view: the three nearest known systems for a mineral, with the best Pristine ring in each.*

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/find_acquisition_targets.png" width="900"><br>
*Acquisition view: nearby Unoccupied systems and their buyers.*

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/best_minerals_ring.png" width="900"><br>
<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/best_minerals_add_ring.png" width="900"><br>
<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/best_minerals_system.png" width="900"><br>
*Best Prices view: prices for one ring or the whole system, and + Add Minerals for minerals without hotspots.*

</details>

[Back to Top](#top)

---

<a name="powerplay-merits-and-mining"></a>

## PowerPlay Merit Mining

Where you sell your mined goods matters just as much as where you mine them.
- **Reinforcing your own Power's system or Undermining a rival's** — you must mine and sell in that same system. Selling elsewhere earns no Powerplay merits for that cargo.
- **Acquiring an Unoccupied system** — you sell in the Unoccupied system itself, but the goods can be mined anywhere within 20 ly of it if your nearest system is Fortified, or 30 ly if it's a Stronghold.

How the app helps (all on the [Hotspots tab](#hotspot-finder)):
1. **Power/State filter** – find Fortified or Stronghold systems to mine in.
2. **Best Minerals to Mine / Auto Prices** – see the best sell prices for your minerals.
3. **Find Acquisition Systems** – right-click a Fortified or Stronghold system to list nearby Unoccupied systems buying your mineral in the **Acquisition** view.
4. **Merit Miner** – pick your power and a mineral to find the nearest Fortified or Stronghold system of your power to mine it in, and the Unoccupied system to sell it in.

[Back to Top](#top)

---

## Commodity Market

Find buyers for your mined cargo or stations selling trade goods. Choose a reference system, search mode, and filters, then click **Search**.

### Key Features

| Tab | Use it to |
|---|---|
| Mining Commodities | Find prices for one mining commodity, including Ruby, Iridium and Sapphire. |
| Multiple Prices | Compare buyers for up to five minerals at one station. |
| Sell My Hold | Compare one-stop, nearby, and two-stop sales for your cargo, reserving mission requirements. |
| Trade Commodities | Search trade goods across 15 categories. |

- **Near System / Galaxy-Wide** — Search around your reference system (up to 500 LY) or across the galaxy.
- **Sell / Buy** — Find stations buying your cargo or selling goods you want.
- **Filters** — Choose station type, landing pad size, and whether to include Fleet Carriers.
- **Results** — Compare prices, demand, distance, and price age. Click headers to sort. Double-click a System/Station cell for Inara; right-click for external links or copying.

Prices combine Ardent, EDData, Spansh, and reports from other commanders. Coverage varies, and prices and demand can change before you arrive. Check the price age before travelling.

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/commodity_market.png" width="900"><br>
*Market tab showing mining commodities search results with filters and distance calculations.*

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/commodity_market_multiple_prices.png" width="900"><br>
*Multiple Prices tab ranking stations by how many of your chosen minerals they buy, with demand and price per mineral. In Ring Finder, Find Sell Station opens it with a ring's minerals pre-selected.*

### Sell My Hold

Use **Current System** or enter another reference system, choose your search radius, pad size, carrier and price-age filters, then click **Search**. EliteMining reads your cargo and compares the best **One stop** payout, a **Quick sale** nearby, and **Two stops** when that earns more. Limpets are excluded, and cargo still needed for tracked mining missions is reserved automatically.

Select an option to see what to sell at each stop, including quantities, prices, demand and price age. Unsold cargo is shown separately. Click **Plot in Route tab** to plan a route through the stops of the selected option. Payouts are estimates; actual prices and demand may change. Distances are straight-line distances, not jump routes or travel times. Check a Fleet Carrier's docking access on Inara before travelling to it.

Drag the divider to resize the tables, and use **Columns** to reorder or hide columns. Hover over headers for explanations. Right-click either table to copy a system name or open Inara, EDSM or Spansh; double-click opens Inara for that row's system, or the first stop in a two-stop option. Search choices and table layout are remembered between restarts.

With VoiceAttack, say "Where can I sell my cargo" to search from your current system with the filters set here and hear the options. This replaces the reference system you entered. The numbers in the **Option** column are the ones to use in "Plot option two" and "Plan route to option two". See [App Control](#app-control).

<img src="Screenshot/sell_my_hold.png" alt="Sell My Hold comparing cargo sale options and showing the commodities to sell at each stop" width="900"><br>
*Sell My Hold showing cargo sale options and the selected plan's station and commodity details.*

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/commodity_market_trade.png" width="900"><br>
*Trade Commodities tab with 15 categories covering all tradeable goods in Elite Dangerous.*

[Back to Top](#top)

---

## Route Planner

Plot a jump route from one system to another in the **Route** tab. Enter a start and destination (or click **Use Current System**) and click **Plot Route**. EliteMining uses your current ship's jump range and cargo, so the route fits your ship.

- **Cargo** — Plans with your current cargo by default. Type a weight to plan with a different load, or clear the box to follow your hold again.
- **Use Supercharge / FSD Injection** — Use neutron stars and FSD injections to reach further per jump.
- **Route list** — Shows each stop, jump distance, star type, where to refuel or inject, and jumps left. Your current stop is marked, and the total jumps, distance and estimated time are shown below the list.
- **Copy next system** — Copies the next system's name so you can paste it into the Galaxy Map. Tick **Copy next system automatically** to do this after each jump.
- **Plot next system in game** — Sets the next stop in the Galaxy Map using VoiceAttack (needs the EliteAPI plugin). The VoiceAttack command **Show route** opens the Route tab.
- **Export route / Import route** — Save a route to a file or load one, including routes from Spansh.
- **Plot from other views** — Right-click a system in Hotspots, Market, Sell My Hold, Where to Mine or the other result views. **Plot in game** sets it in the Galaxy Map (needs VoiceAttack with the EliteAPI plugin), and **Plot in Route tab** opens the Route tab with the route plotted.

If you leave the route, plot a new one from where you are. Routes are planned with Spansh.

<img src="Screenshot/route_planner_ship.png" alt="Route tab showing a plotted route with stops, jump distances, scoopable stars and refuel stops" width="900"><br>
*Route tab with a plotted route, jump range and cargo, and the next-system buttons.*

### Fleet Carrier Route Planner

Open **Route → Fleet Carrier**, enter a destination in **To**, and click **Plot Route**. EliteMining fills in your carrier's location and used capacity when available. You can edit **From** and **Used Capacity** to plan a different trip. The planner uses your current Tritium tank level when it is known.

The route shows Tritium used and left after each jump, where and how much to restock, icy rings, known Tritium hotspots, and estimated jump time. EliteMining tracks your carrier's progress along the route. Use **Copy next system** to paste the next stop into the Galaxy Map.

<img src="Screenshot/route_planner_carrier.png" alt="Fleet Carrier route to Colonia showing Tritium levels, restock stops and estimated jump time" width="900"><br>
*Fleet Carrier route to Colonia with Tritium usage and restock stops.*

[Back to Top](#top)

---

## Mining Missions

Track your active mining missions and quickly find hotspots matching mission requirements.

### Key Features
- **Mission Tracking** – View all active mining missions with commodity requirements and progress
- **Find Hotspots** – Search for hotspots directly from mission commodity requirements
- **Auto-Import** – Missions automatically imported from Elite Dangerous journals

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/mining_missions.png" width="900"><br>
*Mining Missions tab showing active missions with quick search options.*

[Back to Top](#top)

---

## Ring Mining Reference

Quick reference guide for ring types and mining minerals, accessible from the Mining tab.

### Key Features
- **Ring Type Guides** – Expandable sections for Icy, Metallic, Metal-Rich, and Rocky rings
- **Mineral Categories** – Laser (High/Low) and Core (High/Low) minerals for each ring type
- **RES Sites Reference** – Resource Extraction Site types with pirate levels and mining bonus percentages

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/mining_reference.png" width="900"><br>
*Ring Mining Reference showing ring types and RES site bonuses.*

[Back to Top](#top)

---

## Star Systems

Search for nearby star systems with detailed status information. Perfect for finding systems with specific conditions for missions, bounty hunting, or exploration.

### Key Features
- **Current System Info** – View detailed status of your current system (security, allegiance, government, state, economy, population)
- **Nearby System Search** – Find systems within range of your reference system
- **Server-Side Filtering** – Filter by Security, Allegiance, Government, State, Economy, Population
- **My Power** – Your pledged power, set automatically from your game journal each time you log in. It is shared with the Merit Miner view on the Hotspots tab
- **Nearest Material Trader** – Find the closest Encoded, Manufactured, or Raw material trader, showing station name, type, landing pad size, and distance to arrival
- **Distance Sorting** – Results sorted by distance from reference system
- **Quick Actions:**
  - Right-click → **Find Hotspots** to jump directly to the Hotspots tab with the selected system as reference and trigger a search
  - Right-click to copy system name or open in Inara/EDSM/Spansh
  - Double-click a System cell to open the system on Inara
  - **Use Current System** fills the reference system instantly

**PowerPlay data in searches:** EliteMining has no access to Inara's data feed, so PowerPlay power and state come from EDDN (live reports from commanders visiting systems) and Spansh (which can lag behind the game and covers only Exploited, Fortified, Stronghold and Unoccupied). Expansion and Contested come from EDDN only. Systems you visit yourself update immediately, and double-clicking a row refreshes one system from Inara. Quiet systems may show outdated information or **No data**. See the [FAQ](FAQ.md).

**Note:** The Elite Dangerous journal does not report the Unoccupied Powerplay state. The app infers this state when no controlling Power is present and updates it automatically when newer EDDN data becomes available.

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/star_systems.png" width="900"><br>
*Systems tab showing current system info and nearby system search with filters.*

[Back to Top](#top)

---

## Distance Calculator

Calculate distances between any two systems using real-time EDSM data. Perfect for planning long-distance trips, tracking your home base, or finding your fleet carrier.

### Key Features
- **System Distance Calculator** – Calculate precise jump distances between any two star systems
- **Home System Tracking** – Save your home system and see distance from your current location in real-time
- **Fleet Carrier Tracking** – Auto-detect your fleet carrier location from journals or set manually
- **Coordinates & Sol Distance** – View galactic coordinates and distance to Sol for all systems
- **Live Updates** – Distances to Home and Fleet Carrier update automatically when you jump systems
- **Session Memory** – Remembers your last calculated systems and settings between app restarts
- **Quick Actions:**
  - "Use Current" button fills with your current system instantly
  - "Home" and "FC" buttons quickly fill destination field
  - Press Enter to calculate without clicking

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/distance_calculator.png" width="900"><br>
*Distance tab showing system distances with Home and Fleet Carrier tracking.*

[Back to Top](#top)

---

## Fleet Carrier

Monitor your fleet carrier status at a glance — populated automatically from your Elite Dangerous journal files.

### Key Features
- **Live Status** – Carrier name, callsign, current location, docking access and tritium fuel level
- **Jump Schedule** – Destination, body, departure time and live countdown timer
- **Finances** – Carrier balance, available funds, reserve balance and reserve percentage
- **Services** – All installed and active services listed; inactive/not-installed shown in grey
- **Cargo Capacity** – Total capacity, cargo in use, crew modules and free space
- **Jump History** – Last 10 jump destinations with timestamps
- **VoiceAttack** – Say *"Show fleet carrier tab"* to switch directly to this tab

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/fleet_carrier.png" width="900"><br>
*Fleet Carrier tab showing live status, finances, services and cargo.*

### Carrier Commodities

Open **Fleet Carrier → Commodities** to see what your carrier is selling and what you have brought to it.

- **Carrier Market** – Every commodity on your carrier's market with category, Sell and Demand, Buy and Supply (the same columns as the game's market and Inara), stock value and your buy order sizes. Open your carrier's market while docked to update it.
- **Delivered to Carrier** – Tons moved or sold to your carrier today, in the last 7 days and in total, counted from your journals.
- **Sorting and columns** – Click a column header to sort, and use **Columns** to show, hide or reorder columns.

<img src="Screenshot/fleet_carrier_commodity.png" alt="Fleet Carrier Commodities page showing carrier market stock and value, and cargo delivered to the carrier" width="900"><br>
*Fleet Carrier Commodities page with market stock, total value and delivered cargo.*

[Back to Top](#top)

---

## Commander

See your commander's career and your best mining sessions in one place — filled in automatically from your Elite Dangerous journal files and saved mining reports.

### Key Features
- **Career** – Ranks, navy ranks and reputation, plus lifetime figures for mining, trading, exploration, combat, ships, time played and Fleet Carrier
- **Changes since your previous login** – Shown in green next to the lifetime figures
- **Records** – Most tonnes mined, fastest mining, highest estimated value, most tonnes per asteroid, longest session and most cores cracked, each with **Open report**

<img src="Screenshot/commander_tab.png" alt="Commander tab showing ranks, reputation and lifetime career figures" width="900"><br>
*Commander → Career with ranks, reputation and lifetime figures.*

[Back to Top](#top)

---

## Getting Started

### Standalone Quick Start

1. Start EliteMining and log into Elite Dangerous so the app can read your current system and ship.
2. Use the [Hotspots tab](#hotspot-finder) to choose a mining location.
3. In **Mining → Session**, enable **Auto-start**, then fire a prospector limpet to begin tracking.
4. Configure minerals and thresholds in [Settings → Announcements](#announcement-panel).
5. End the session to save it, review [Reports](#reports), and use the [Market tab](#commodity-market) to find buyers.

### VoiceAttack Setup

Complete [VoiceAttack installation](#voiceattack--installation) first, then configure the firegroups and hotkeys below.

<details open>
<summary>Firegroups and hotkeys</summary>

### Firegroup (FG) Setup  
| Component | FG | Fire Button | Notes |
|-----------|----|-------------|-------|
| Mining Lasers (MVR) | Preset/Command | Primary | – |
| Discovery Scanner | Preset/Command | Secondary | Recommended, the honk fires it |
| Detailed Surface Scanner | Same as Discovery Scanner | Primary | Must set manually, manual fire (Fire Button 1) |
| Prospector Limpet Controller | Preset/Command | Secondary | Same firegroup as PWA for core mining |
| Pulse Wave Analyser | Preset/Command | Primary | – |
| Seismic Charge Launcher | Preset/Command | Primary | Manual fire (Fire Button 1) |
| Weapons | Preset/Command | Primary and Secondary | Manual fire |
| Sub-surface Displ Missile | Preset/Command | Primary | Manual fire (Fire Button 1) |
| Collector Limpet Controller | Same as Mining Lasers | – | Must set manually |

> **⚠️ Important for Automated Firegroup Switching:**  
> For the mining sequence automation to work correctly, **ALL firegroups (A through H) must be populated** in Elite Dangerous, even if you don't actively use them. Not populated firegroups will prevent automatic switching.
> 
> <img src="Screenshot/elite_dangerous_firegroups.png" width="900"><br>
> *Example: All 8 firegroups configured (A-H). Unused groups can have any weapon assigned.*

> **⚠️ Recommended setup for fire buttons and the Prospector Sequence:**  
> - Bind your stick's **Fire Button 1 to Primary Fire** in the Elite Dangerous controls. Seismic charges, displacement missiles and the Detailed Surface Scanner use this button.
> - Leave **Secondary Fire without a joystick binding** in game, and bind that stick button in the VoiceAttack profile instead.
> - Bind **"Start prospector sequence"** in VoiceAttack to a **different stick button than Primary Fire**.
> - Give both Primary Fire and Secondary Fire a **keyboard key** in the game controls. EliteVA reads those keys and the profile presses them (see [Keybind Requirement for EliteVA](#keybind-requirement-for-eliteva)).
>
> *Why:* the game reacts to a stick press straight away, in the firegroup you're in at that moment. If "Start prospector sequence" is on your Primary Fire button and you're in your seismic charge firegroup, one press fires a seismic charge and starts the prospector sequence at the same time.
> 
> <img src="Screenshot/elite_dangerous_fire_bindings.png" width="700"><br>
> *Example: JOY 1 is bound to Primary Fire. Secondary Fire has only a keyboard key.*

### Key / HOTAS Bindings  
| Action | Description |
|--------|-------------|
| Start mining sequence | Begin automated mining |
| Start prospector | Start prospector sequence |
| Reset mining sequence | Reset to default state |
| Deploy seismic charge launcher | Fire seismic charge |
| Deploy Sub-Surface Displacement Missile | Fire SSDM |
| Deploy weapons | Deploy hardpoints |
| Start Scanning for Cores | Enable PWA scanner |
| Stop Scanning for Cores | Disable PWA scanner |
| Clear and jump | Retract hardpoints and jump |
| Toggle Listening | Enable/disable voice recognition |
| Stop all | Emergency stop all sequences |

</details>

[Back to Top](#top)

---

## EliteMining GUI

### Mining Session Tab  

#### Mining Session  

Open **Mining → Session** to track prospector scans, mineral quality, cargo collected, and mining rate. Use **Start**, **Resume**, **End**, or **Discard** to control the session, or enable the automatic options below. **End** saves the session for Reports and Statistics; **Discard** throws it away.

<img src="Screenshot/mining_session.png" width="900"><br>
*Tracks time, prospector reports, minerals, and progress.*

#### Session Options
Tick these under the Start / End buttons:
- **Auto-start** – Starts a session when you fire your first prospector limpet. If a session is paused, firing a prospector resumes it.
- **Auto-end** – Ends and saves the session when you enter supercruise or jump. The refinery and comment questions are skipped, and anything still in your refinery is not counted. Sessions with nothing mined are discarded.
- **Prompt when full** – Asks if you want to end the session when your cargo hold has been 100% full and idle for 1 minute. Turn this off if you want Auto-end to run with no pop-ups.
- **Auto Switch** – Switches to the Mining Session tab when you fire a prospector and back to the Hotspots tab after the session ends, only after 10 seconds without app activity and while no search or modal dialog is open; skipped switches wait for the next trigger.

For a fully hands-free setup, tick **Auto-start** and **Auto-end** and turn off **Prompt when full**. Sessions then start and save by themselves.

#### Mining Analytics

Open **Mining → Analytics** to compare yields over time and the materials collected. Use the charts to review how your mining performance changes during a session.

<details>
<summary>View analytics charts</summary>

<img src="Screenshot/mining_analytics_yield_timeline.png" width="900"><br>
*Mineral percentages over the session timeline.*

<img src="Screenshot/mining_analytics_material_comparison.png" width="900"><br>
*Minerals collection comparisons.*

</details>

#### Reports

Open **Mining → Reports** to review saved sessions. Double-click a session to open its details, or right-click it for more options.

<img src="Screenshot/mining_reports.png" width="900"><br>
*Saved sessions with filters and search.*  
- **Ring Type** column next to Planet/Ring (blank if the ring isn't in your saved ring data)

#### Report Details

A session's details open inside the app. Use **Previous** and **Next** to step through your reports, and **Close** to return to the list. From here you can also create a mining card, share to Discord, bookmark the location or open the report file.

**Overview** – Tons, mining rate, yields and hits for each mineral, engineering materials and your comment.

<img src="Screenshot/mining_report_overview.png" alt="Report details overview with session totals and minerals table" width="900"><br>

**Analysis** – A ring rating from Excellent to Poor, tons per asteroid for each mineral and a comparison with your other sessions.

<img src="Screenshot/mining_report_Analysis.png" alt="Report analysis with ring rating, tons per asteroid and session comparison" width="900"><br>

**Prospector Log** – Every asteroid you prospected in the session, with its yield, content, remaining amount and minerals, plus a summary of how often each mineral was found and its average, lowest and best percentages.

<img src="Screenshot/prospector_log.png" alt="Prospector Log page with a Minerals Found summary and a list of every prospected asteroid" width="900"><br>

**Mineral Prices** – Estimate your credits per hour. **Update from Market** fetches the best sell price across the whole galaxy or near your system, or type your own price to use instead.

<img src="Screenshot/mining_report_prices.png" alt="Mineral Prices window with market prices, update dates and your own price for each mineral" width="900"><br>

**Graphs & Screenshots** – The graphs saved with the session, plus any screenshots you add.

<img src="Screenshot/mining_report_graphs.png" alt="Report graphs page with yield timeline, mineral comparison and screenshots" width="900"><br>

**Correcting a report** – Choose **Edit Report** to fix the ring, ship, duration or prospector limpets. Double-click a tons value to change it, or use **Add Mineral** and **Remove Mineral**. Totals and mining rate update from your changes. Choose **Save** to keep them or **Cancel** to discard them.

<img src="Screenshot/mining_report_edit.png" alt="Editing a report with fields for ring, ship, duration and prospector limpets, and the minerals table" width="900"><br>

**Restore Original** undoes your corrections. **Add Comment** or **Edit Comment** changes just your note, which Restore Original keeps.

If you created an HTML detailed report in an earlier version, **Old Detailed Report** opens it.

**File Locations:**
- Reports saved to: `Reports/Mining Session/`
- Screenshots: `Reports/Mining Session/Detailed Reports/Screenshots/`
- Performance graphs: `Reports/Mining Session/Graphs/`

#### Discord Integration
*Share your mining cards in the EliteMining Discord channel.*  

Select a session in Reports and click **Share to Discord**. EliteMining copies its mining card and opens the channel in the Discord app, or in your browser if the app isn't installed, where you paste the card with **Ctrl+V**. If the card can't be copied, its folder opens so you can drag the card into Discord. You need to be a member of the [EliteMining Discord server](https://discord.gg/5dsF3UshRR).

#### 📊 Mining Cards
Generate shareable PNG cards from your mining sessions.

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/mining_cards.png" width="300"><br>

**Features:**
- Session stats, performance metrics, and commodity breakdown
- Add your CMDR name and optional notes
- Right-click any session in Reports → "Mining Card"

Cards saved to: `app/Reports/Mining Session/Cards/`

#### Bookmarks  
<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/mining_bookmarks.png" width="900"><br>
*Save, search, and manage mining spots.*  
- **Last Visited** column (sortable) with a filter for systems visited in the last 30 days
- **Mineral** dropdown to show only bookmarks containing a chosen mineral
- **Type** dropdown to filter by ring type (Metallic, Icy, Rocky, Metal Rich)
- New columns: distance from current system, distance to Sol, Reserve level and Visits
- **Last Mined** updates automatically from your mining reports
- Bookmarking from a mining report fills in the Ring Type
- **T/hr** shows the session total, or the rate for the chosen Mineral (bookmarks made from a report; older bookmarks keep their old value)
- Hover a note to read the full text

#### Mining Statistics

Open **Mining → Statistics** to review saved mining sessions. Ship, Mineral, and Time filters apply to mining statistics. **Last 20 Visited Systems** and **My Mining Data** work independently of those filters.

- **Overview** — Session totals, averages, and records, plus your latest 10 sessions compared with the previous 10.
- **Top 20 Best Locations** — Locations ranked by their best session T/hr, with average and lowest rates, session counts, and mining time.
- **Last 20 Mining Locations** — Your latest mining locations, newest first. Each system/ring appears once.
- **Last 20 Visited Systems** — Your latest visited systems, with visit dates, distance from your current system, and visit counts.
- **My Mining Data** — Hotspots, rings, mined rings, 2x/3x overlaps, and Low, Normal, High and Haz RES rings for each mineral. **Coverage** shows the percentage of saved rings where you have mined that mineral.
- **Mineral Performance** — Select a mineral to see Avg %, Best %, and Hits from saved reports. These follow your announcement thresholds; T/hr still includes all mined minerals.

The My Mining Data heading shows your commander name when known, and the summary shows saved systems, unique mined locations and your total visited systems. Mined counts use saved mining sessions. The **Total** row sums each column and stays at the bottom when sorting; rings listed under several minerals count in each mineral, and total Coverage uses the summed mined rings divided by summed rings.

Both location tables include **Dist (LY)** from your current system and **LS** from the arrival star. Use **Columns** to reorder or hide columns, and hover over headers for descriptions.

Right-click a location to copy its system, open Inara/EDSM/Spansh, view its report, or search on the Hotspots tab. Double-click a system to open Inara, or another cell to open the report.

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/mining_statistics_overview.png" alt="Mining Statistics overview with session averages, records and recent progress" width="900"><br>
*Overview: totals, averages, records, and recent progress.*

<img src="Screenshot/mining_statistics_my_data.png" alt="My Mining Data with mineral totals, mined rings, coverage, overlaps and RES types" width="900"><br>
*My Mining Data: compare saved mining locations and your mined coverage by mineral.*

<details>
<summary>View location tables and visited systems</summary>

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/mining_statistics_top_20_locations.png" alt="Best Locations with mining rates and mineral performance" width="900"><br>
*Top 20 Best Locations: compare mining rates and mineral performance.*

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/mining_statistics_last_20_mining_locations.png" alt="Last 20 Mining Locations with dates, minerals mined and session details" width="900"><br>
*Last 20 Mining Locations: recent mining spots and session details.*

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/mining_statistics_last_20_visited_systems.png" alt="Last 20 Visited Systems with visit dates, distances and visit counts" width="900"><br>
*Last 20 Visited Systems: recent system visits, distances, and visit counts.*

</details>

---

#### Ship Presets & Cargo Monitor Sidebar
*The Ship Presets and Cargo Monitor panels share the sidebar on the right side of the app.*

- **Ship Presets** — double-click a preset to apply it to VoiceAttack; right-click for save, edit, duplicate, rename, export/import, and delete options. Includes the Anaconda Mk II.
- **Auto-load** — right-click a preset under any ship type and enable **Auto-load**. You can set up all ship types without switching ships in-game. Each ship type has one automatic preset; choosing another preset for that type replaces the previous choice. It loads at app startup and when you switch to a ship of that type. Unsaved changes still prompt before switching; uncheck **Auto-load** to remove the assignment.
- **Open Folder** — right-click a preset, ship group, or empty space in the preset list and choose **Open Folder** to open the ship preset folder in Windows Explorer.
- **Preset highlights** — the active preset stays highlighted and bold; a clicked row uses a separate selection color. Single-click selects, double-click loads.
- **Cargo Monitor** — live cargo hold status, updated in real time while mining.
- **Hide/Show Sidebar** — click the **Sidebar** button at the bottom of the app to toggle the sidebar and reclaim screen space.

---

#### Settings Tab

Open **Settings** and choose **Announcements** for mineral alerts and presets, **Interface** for themes, UI scale and language, **Overlay** for the text overlay and the VR window, **Mining** for automation, the limpet warning and the respawn timer, or **Data & Files** for journals, EDDN, screenshots and backup/restore. Hover over controls for individual explanations. See [Themes](#themes), [Session Options](#session-options), and [Text Overlay](#text-overlay) for details.

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/settings.png" width="900"><br>
*UI and announcement preferences.*  

#### Limpet Warning

**Settings → Mining → Warn when leaving with too few limpets** speaks a warning when you undock a mining ship with fewer limpets than the minimum set for that ship (at 0, only when you have none). Each ship remembers its own minimum. Pick a recorded voice or the computer voice, and use **Test** to hear it. It is played by EliteMining itself, so it works without VoiceAttack, at the volume set under **Announcements**.

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/mimimum_limpets.png" width="900"><br>
*Limpet warning settings in the Mining tab.*

#### Announcement Panel

Open **Settings → Announcements** to choose which minerals trigger alerts and their minimum percentages.

- Enable the announcement types you want, then select minerals and set their thresholds.
- Click a checkbox in the **Announce** column to turn a mineral on or off. Drag the column dividers to resize; sizes are remembered.
- **Set All** applies the shared percentage to all material thresholds. Core-only minerals do not use percentage thresholds. In the Minimal % column, values changed since the active preset was last saved or loaded are shown in color, and the mouse wheel changes a value only after you click into its box.
- Save different choices in announcement presets. Left-click a preset button to load it, right-click for Load / Save / Rename, and Ctrl+click or middle-click to rename. Link a preset to a ship preset through the sidebar's right-click menu if you want them to load together.
- Use [Voice Feedback](#voice-feedback) to choose sounds or spoken feedback for mining events.

<img src="Screenshot/mining_announcements.png" width="900"><br>
*Controls announcements, thresholds, and filters.*  

#### Text Overlay  
<img src="Screenshot/text_overlay.png" width="900"><br>
*Text overlay showing real-time mining announcements in-game.*

<details>
<summary>View the enhanced text overlay</summary>

<img src="Screenshot/text_overlay_enhanced.png" width="900"><br>
*Enhanced overlay with improved readability and detailed mining statistics.*

</details>

> **Note:** The text overlay automatically follows the game window across monitors. On high DPI scaling settings (above 150%), the overlay position may be slightly offset. For best results, use 100–150% display scaling on the monitor running the game.

> **Hide in Supercruise:** Enable "Hide in Supercruise" in **Settings → Overlay** to automatically hide all text overlays (including cargo status) while in supercruise. Overlays are instantly restored when you drop out of supercruise.

> **Only during Mining Session:** Enable "Only during Mining Session" to show overlays only while a mining session is active. When no session is running, overlays stay hidden to keep your screen clean.

**Auto Prices on the overlay:**

- On the Hotspots tab, open **Auto Options > Auto Prices Options** and tick **Show on overlay**, or enable it in **Settings → Overlay**.
- Requires **Enable Text Overlay**. The prices also appear in the **Best Prices** view on the Hotspots tab either way.
- Appears only in supercruise, ignores **Hide in Supercruise**, and uses its own display duration (10–60 seconds).
- Use **+ Add Minerals** in the Best Prices view to include minerals without hotspots.

<img src="Screenshot/text_overlay_auto_prices.png" width="900"><br>
*Auto Prices on the text overlay: best sell price, demand, station and distance for each mineral.*

<img src="Screenshot/text_overlay_settings.png" width="900"><br>
*Text overlay settings in the Overlay tab.*

[Back to Top](#top)

---

### Using EliteMining in VR (beta)
Spoken announcements and VoiceAttack commands should work in VR, but the text overlays show only on your monitor. To see your mining data in the headset, show an EliteMining window there with one of the tools below.

> **Not confirmed yet:** No VR player has tested any of these setups. If you play in VR, please tell us on [Discord](https://discord.gg/5dsF3UshRR) what works and what doesn't, with your headset and the tool you used.

**Try this first:** With SteamVR, use its own window tools to pin the normal EliteMining window in your cockpit. You need no extra program and no beta feature.

**The VR window (Windows, v5.9.4+):** If the normal window is too large or hard to read, open **Settings → Overlay** and tick **Show the VR window**. It is a separate window called **VR Mining Panel** with large text, showing:

- The last prospector result
- Your cargo
- **Auto Prices**: the best sell prices for the minerals in the system you jumped to (needs **Auto-Search** and **Auto Prices**)

It also works with **Enable Text Overlay** off. You can resize it and choose the text size.

The VR window is always visible while it is turned on. The options that hide the text overlays, such as in supercruise or outside a mining session, don't affect it, because a hidden window would disappear from your headset. The prospector result and Auto Prices clear when you jump to another system.

**Which tool to use:**

| How you run Elite in VR | What to try |
|---|---|
| SteamVR | SteamVR's own window tools, or [Desktop+](https://github.com/elvissteinjr/DesktopPlus) for more control over the placement |
| OpenComposite | [ED Overlay Board](https://github.com/Reddisch/ED-Overlay-Board). It installs a component that loads into OpenXR games. |
| Elite's Oculus mode | The tools above don't work here. Your headset's own option to pin a window may work. |

**Tips:**

- Don't minimize the VR window, or it disappears from the headset. It can stay behind the game.
- If your tool lets you choose how it finds the window, match the exact window title. Otherwise it may show the main EliteMining window after a restart.
- Tick **Auto-start** and **Auto-end** and turn off **Prompt when full** under [Session Options](#session-options). Saying "End mining" opens questions that you have to answer with the mouse.

[Back to Top](#top)

---

### Backup & Restore 
Open **Settings → Data & Files → Backup & Restore**.

- **Backup** — Choose what to include (or select everything), then save the ZIP file.
- **Restore** — Select an EliteMining backup ZIP and choose which available items to restore. Restoring replaces the selected saved data, so create a backup first.

Backups can include settings, ship presets, reports, bookmarks, ring data, journals, and the VoiceAttack profile.

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/settings_backup_restore.png" width="900"><br>

[Back to Top](#top)

---

## VoiceAttack Commands
<details open>
<summary>Click to expand</summary>

Control EliteMining with voice commands. These require VoiceAttack with the EliteMining profile.

### Mining Sequences (Custom Keybinds)
These commands trigger in-game actions. Configure your keybinds in the "Custom Keybinds for Mining Control" category.

#### Repeated Mining Cycles
Configure how many times the laser mining extra sequence runs:
- Adjustable repeat count (1-10 cycles)
- Set in the VoiceAttack tab → Mining Controls tab
- Default: 1 cycle (standard mining)
- Higher values: automated repeated mining without manual restart

| Voice Command | Action |
|---------------|--------|
| Start mining sequence | Begin automated mining |
| Start prospector | Start prospector sequence |
| Deploy Sub-Surface Displacement Missile | Fire SSDM |
| Start Scanning for Cores | Enable PWA scanner |
| Stop Scanning for Cores | Disable PWA scanner |
| Deploy seismic charge launcher | Fire seismic charge |
| Discovery scan / Honk | Scan the system without jumping |
| Clear and jump | Retract hardpoints and jump |
| Deploy weapons | Deploy hardpoints |
| Toggle Listening | Enable/disable voice recognition |
| Stop all | Emergency stop all sequences |
| Reset mining sequence | Reset to default state |

### App Control
| Voice Command | Action |
|---------------|--------|
| Open Elite Mining | Launch the app |
| Close Elite Mining | Close app gracefully |
| Minimize Elite Mining | Minimize to taskbar |
| Restore Elite Mining | Restore from taskbar |
| Hide sidebar | Hide Ship Presets and Cargo Monitor |
| Show sidebar | Show Ship Presets and Cargo Monitor |
| Swap sidebar panels | Swap Ship Presets and Cargo Monitor while the sidebar is visible |
| Find best mining system | Show the Where to Mine view on the Hotspots tab |
| Find nearest [mineral] | Open the Nearest view, find the nearest known hotspots in Pristine rings from your current system and hear up to three numbered options with distance, ring type and hotspots; the [text overlay](#text-overlay) also shows their names. Works with all 13 hotspot minerals; "LTD" also works |
| Where can I sell my cargo | Open [Sell My Hold](#sell-my-hold), search from your current system and hear up to three numbered options with the estimated payout and distance; the [text overlay](#text-overlay) also shows stations and price age. "Sell my cargo" also works |
| Repeat results | Hear and see the options from the last search again, hotspots or buyers |
| Plot option [1–3] | Plot to that option from the last search in the Galaxy Map; with two stops, to the first one |
| Plan route to option [1–3] | Plot to that option from the last search in the Route tab, through both stops if it has two |
| Bookmark this location | Open the bookmark dialog with the current system and body filled in |
| Plot next waypoint | Plot the next system of your planned route in the Galaxy Map |

### UI Navigation
| Voice Command | Action |
|---------------|--------|
| Show mining | Switch to Mining Session tab |
| Show mining reports | Switch to the mining Reports sub-tab |
| Show mining statistics | Switch to the mining Statistics sub-tab |
| Show mining missions | Switch to the Mining Missions sub-tab |
| Show hotspots | Switch to the Hotspots tab |
| Show market | Switch to the Market tab |
| Show route | Switch to the Route tab |
| Show systems | Switch to the Systems tab |
| Show fleet carrier | Switch to the Fleet Carrier tab |
| Show distance | Switch to the Distance tab |
| Show voiceattack tab | Switch to VoiceAttack tab |
| Show bookmarks | Switch to Bookmarks tab |
| Show settings | Switch to Settings tab |

### Mining Session Control
| Voice Command | Action |
|---------------|--------|
| Start mining | Start mining session |
| Pause mining | Pause/Resume session |
| Stop mining | Stop and save session |
| Cancel mining | Cancel without saving |

### Announcement Presets
| Voice Command | Action |
|---------------|--------|
| Load announcement 1-6 | Load announcement preset |

### Overlay Control
| Voice Command | Action |
|---------------|--------|
| Enable text overlay | Turn on the text overlay |
| Disable text overlay | Turn off the text overlay |
| Enable standard text overlay | Switch to standard text overlay mode |
| Disable standard text overlay | Switch off standard text overlay mode |
| Enable enhanced text overlay | Switch to enhanced prospector overlay mode |
| Disable enhanced text overlay | Switch off enhanced prospector overlay mode |
| Enable cargo monitor text overlay | Turn on the cargo status overlay |
| Disable cargo monitor text overlay | Turn off the cargo status overlay |

### Settings Control
Turn 15 EliteMining settings on or off, or hear how they are set, by voice. Most settings also have other phrases, such as "Turn on ..."; the Voice Commands tab lists them all.

| Setting | Turn on | Turn off | Hear the setting |
|---------|---------|----------|------------------|
| Cargo scoop retraction | Enable retraction of cargo scoop | Disable retraction of cargo scoop | Say settings for cargo scoop |
| Auto deselect prospector | Enable auto deselect prospector | Disable auto deselect prospector | Say settings for auto deselect prospector |
| Return to pulse wave analyser | Enable return to pulse wave analyser | Disable return to pulse wave analyser | Say settings for pulse wave analyser |
| Target prospector | Enable target prospector | Disable target prospector | Say settings for target prospector |
| Auto night vision | Enable auto night vision | Disable auto night vision | Say settings for night vision |
| Repeated mining cycles | Enable repeated mining cycles | Disable repeated mining cycles | Say settings for repeated mining cycles |
| Headtracker docking control | Enable headtracker docking control | Disable headtracker docking control | Say settings for headtracker |
| Auto honk | Enable auto honk | Disable auto honk | Say settings for auto honk |
| FSD jump sequence | Enable FSD jump sequence | Disable FSD jump sequence | Say settings for FSD jump sequence |
| Open system map | Enable open system map | Disable open system map | Say settings for open system map |
| Thrust up | Enable thrust up | Disable thrust up | Say settings for thrust up |
| Prospector sequence | Enable prospector sequence | Disable prospector sequence | Say settings for prospector sequence |
| Prospector sound effect | Enable prospector sound effect | Disable prospector sound effect | Say settings for prospector sound effect |
| Continuous pulse wave analyser | Enable continuous pulse wave analyser | Disable continuous pulse wave analyser | Say settings for continuous pulse wave analyser |
| Continuous prospector sequence | Enable continuous prospector sequence | Disable continuous prospector sequence | Say settings for continuous prospector sequence |

> 💡 **Tip:** The VoiceAttack profile contains many more commands including firegroup assignments, status checks, and custom sequences. To see all available commands:
> 1. Open VoiceAttack and export EliteMining profile
> 2. Select export → Save Profile to HTML (Quick Reference)

> This generates a complete reference document of all voice commands.

</details>

[Back to Top](#top)

---

## Mining Presets
<details>
<summary>Click to expand</summary>

### Customization  
- Create and manage ship presets via the **EliteMining App UI**
- Adjust firegroups/timers on-the-fly  
- Modify via built-in commands  
- Link a ship preset to an Announcement Preset (right-click a ship preset → Announcement Preset) so the right mineral announcements load automatically when you switch ships.

<img src="https://github.com/Viper-Dude/EliteMining/blob/main/Screenshot/ship_preset_announcement_link.png" width="900"><br>
*Link an Announcement Preset to a Ship Preset via the right-click menu.*

</details>

[Back to Top](#top)

---

## Usage Tips
- **Short press** → Starts command  
- **Long press** → Stops/resets command  
- Enable **"Shortcut is invoked when long-pressed"** in VoiceAttack  

[Back to Top](#top)

---


## Compatibility

- Works alongside EDCopilot.

### Linux (experimental beta)

A native Linux version is being tested. Some features of the Windows app are missing:

- No VoiceAttack or voice commands
- No speech or sound announcements
- No in-game overlay or VR window
- Some small icons show as empty boxes, and colour emoji are left out
- Opening a screenshot's location opens its folder without selecting the file
- **Share to Discord** copies the mining card only if `wl-clipboard` (Wayland) or `xclip` is installed; otherwise the card's folder opens

See [Installation on Linux](#installation-on-linux-experimental-beta) to get started and [EliteMining for Linux](docs/LINUX_INSTALL.md) for reporting problems.

## Known Limitations
- **Only works with in-game keybinds (HOTAS setup manual)**
- **DPI / Resolution changes require restart** — If you change your display DPI scaling or screen resolution, restart EliteMining for the text overlays to render correctly.

> **Note:** VoiceAttack startup warnings about EliteVA plugin bindings are normal due to recent Elite Dangerous changes and can be safely ignored – they don't impact EliteMining voice commands.

[Back to Top](#top)

---

## Training Speech Recognition
<details>
<summary>Click to expand</summary>

1. Open VoiceAttack  
2. Go to **Help → Utilities → Recognition Training**  
3. Train in a quiet environment  
4. Backup your speech profile: [SpProfileMgr.zip](https://voiceattack.com/filesend.aspx?id=SpProfileMgr.zip)  

</details>

[Back to Top](#top)

---

## Community & Resources

### Discord
Join our Discord server for real-time help, mining tips, and community discussions:  
[![Discord](https://img.shields.io/badge/EliteMining%20Community-Join%20Server-5865F2?style=for-the-badge&logo=discord&logoColor=white)](https://discord.gg/5dsF3UshRR)

**Your feedback is always appreciated!**

[Back to Top](#top)

---

## License & Third-Party Notices  

**EliteMining** © 2024-2026 CMDR ViperDude (Viper-Dude).  
Licensed under the [GNU General Public License v3.0](LICENSE).  

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for more details.

**Third-Party Components:**  
- **ELITEVA** © 2023 Somfic – MIT License  

For complete license terms, see the [LICENSE](LICENSE) file in the repository.  

[Back to Top](#top)

---

## Credits  
- [Somfic](https://docs.somfic.dev/projects/eliteva) – Creator of EliteVA  
- [Iain Collins](https://github.com/iaincollins/ardent-api) – Developer of Ardent API for Elite Dangerous market data  
- [gOOvER](https://github.com/EDDataAPI/eddata-api) – Developer of EDData API for Elite Dangerous market data  
- [EDCD/EDDN](https://github.com/EDCD/EDDN) – Elite Dangerous Data Network for real-time game data  
- **gOOvER | CMDR Shyvin** – For continued support and contributions to this project

[Back to Top](#top)

---

## FAQ

For detailed answers to common questions, see our [FAQ page](FAQ.md).

[Back to Top](#top)

---

## Support

EliteMining is free. If you'd like to support its development, you can donate here:

[![Support on Ko-fi](https://img.shields.io/badge/Ko--fi-Support-FF5E5B?style=for-the-badge&logo=kofi&logoColor=white)](https://ko-fi.com/viperdude54331)
[![Donate with PayPal](https://img.shields.io/badge/PayPal-Donate-00457C?style=for-the-badge&logo=paypal&logoColor=white)](https://www.paypal.com/donate/?hosted_button_id=NZQTA4TGPDSC6)

[Back to Top](#top)

---

**Disclaimer:** This project is not affiliated with, endorsed by, or associated with Frontier Developments plc. All trademarks and copyrights are the property of their respective owners.
