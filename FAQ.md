# EliteMining — FAQ

## Setup / Installation

<details>
<summary><b>How do I install the app?</b></summary>

Run EliteMiningSetup.exe and follow the installer.
</details>

<details>
<summary><b>Can I use EliteMining without VoiceAttack?</b></summary>

Yes. All features work in standalone mode except automated mining sequence control.
</details>

<details>
<summary><b>Does EliteMining work with VR?</b></summary>

Partly. Spoken announcements and VoiceAttack commands should work in VR, but the text overlays show only on your monitor, not in the headset.

From v5.9.4, EliteMining has a separate VR window (beta) that you can show in your headset with a tool such as Desktop+. See [Using EliteMining in VR](README.md#using-elitemining-in-vr-beta).
</details>

<details>
<summary><b>How do I import the VoiceAttack profile?</b></summary>

In VoiceAttack, click the small arrow next to the profile buttons and choose **Import Profile**. Select EliteMining-Profile.vap from the install folder.

**Note:** Starting with v4.75, the profile is in XML format. You'll need to reconfigure your keybinds one time after importing.
</details>

<details>
<summary><b>How do I preserve my VoiceAttack keybinds during updates?</b></summary>

**Automatic Method (v4.76+):**
EliteMining will automatically detect when a new VoiceAttack profile is available and prompt you to preserve your keybinds. Simply follow the on-screen instructions:
1. Export your current profile as XML when prompted
2. Select the exported file
3. Your keybinds will be automatically merged into the new profile

**Manual Method:**
If you prefer to do it manually:
1. Open VoiceAttack
2. Select your EliteMining profile at the top, click the small arrow next to the profile buttons and choose **Export Profile**
3. Save as type: **"VoiceAttack Profile Expanded as XML (*.vap)"**
4. Save with a descriptive name (e.g., `EliteMining-Backup.vap`)
5. Install the update
6. Run EliteMining - it will detect the new profile and guide you through the merge process
</details>

<details>
<summary><b>Does EliteVA need any special setup?</b></summary>

Set your **keyboard** controls in Elite Dangerous to a saved Custom preset. This creates `Custom.binds` required by EliteVA to read your keyboard bindings.
</details>

## Features

<details>
<summary><b>How do I find mining hotspots?</b></summary>

Open the app → Hotspot Finder tab. Filter by minerals or ring type. Results show distance and overlap counts.
</details>

<details>
<summary><b>How do I see a report's details?</b></summary>

Double-click a mining session in the Reports tab. The Analysis page shows the ring rating, and Graphs & Screenshots shows the saved graphs and lets you add screenshots. Use Edit Report to correct a report, and Restore Original to undo your corrections.
</details>

<details>
<summary><b>How do I use bookmarks?</b></summary>

Mining Session tab → Bookmarks. Save current location or search saved spots. Includes system and ring details.
</details>

<details>
<summary><b>What are ship presets?</b></summary>

Saved firegroup and timer configurations for different ships. Create and switch between setups quickly.
</details>

<details>
<summary><b>My ship preset doesn't load timers or toggles correctly after an update. What should I do?</b></summary>

After major updates, existing ship presets may need to be re-saved to include new or renamed settings. To fix this:
1. Load your preset from the Ship Presets list
2. Verify all timers and toggles are set correctly (adjust if needed)
3. Right-click the preset → Save to update the preset file

This ensures your preset includes all current settings and works correctly with the latest version.
</details>

<details>
<summary><b>Where are reports stored?</b></summary>

Reports are saved to the `Reports/Mining Session/` folder inside the app installation folder.
</details>

<details>
<summary><b>How do I back up settings and reports?</b></summary>

Open the app → Backup & Restore. You can also copy the install folder to a safe location.
</details>

## Troubleshooting

<details>
<summary><b>VoiceAttack commands aren't working. What should I check?</b></summary>

Ensure VoiceAttack has plugin support enabled:
1. Open **VoiceAttack → Options → General**
2. Enable **"Enable Plugin Support"**
3. Open **Plugin Manager**
4. Verify this plugin is checked:
   - ✓ EliteAPI (EliteVA.dll)
5. Restart VoiceAttack

Without the EliteAPI plugin enabled, game integration won't work.
</details>

<details>
<summary><b>VoiceAttack recognizes the command, but the game does the wrong thing. What should I check?</b></summary>

Check for overlapping bindings in Elite Dangerous. VoiceAttack uses your in-game keyboard bindings through EliteAPI. If two controls that are active at the same time share a key, a command can trigger the wrong action or stop partway through.

For example, if **Plot next waypoint**, **Plot option** or **Plot in game** opens the Galaxy Map and moves the camera without entering a system, check whether **UI Panel Up** and **UI Panel Right** share keys with **Galaxy Cam Translate Forward** and **Galaxy Cam Translate Right**. Keep your panel bindings and assign the camera controls unused keys under **Options → General Controls → Galaxy Map**, then try again. If your panel keys are **W** and **D**, **Shift+W** and **Shift+D** are possible alternatives for the camera controls.
</details>

<details>
<summary><b>I can't snap the EliteMining window into a FancyZones zone. Why?</b></summary>

EliteMining is probably running as administrator. This happens when it is started by a program or script that runs as administrator, such as VoiceAttack set to run as administrator. FancyZones (part of Microsoft PowerToys) can't move administrator windows unless PowerToys also runs as administrator. Either:

- In PowerToys, open **Settings → General**, choose **Restart PowerToys as administrator** and turn on **Always run as administrator**, or
- Start EliteMining without administrator rights, for example from its own shortcut.

With the sidebar showing, the window also can't be made very narrow, so it may stick out of a small zone. Hide the sidebar to make it narrower.
</details>

<details>
<summary><b>A mining sequence got interrupted / out of sync — how do I reset it?</b></summary>

If a mining sequence is interrupted and a toggle ends up in the wrong state (e.g. lasers won't fire when they should), use the **"Stop and Reset"** command (also recognised: *"Stop and reset all profile commands"*, *"Stop all"*, *"Reset all"*) to clear every sequence flag and return the profile to a clean baseline.
</details>

<details>
<summary><b>The prospector sequence doesn't fire correctly — what should I check?</b></summary>

Make sure your **joystick or HOTAS fire button is not bound to the same fire button assigned to the Prospector Limpet Controller** in Elite Dangerous. If a physical joystick button shares that binding, it will interfere with the automated sequence and prevent it from working correctly. Remove the joystick binding from that fire button in the Elite Dangerous controls menu.
</details>

<details>
<summary><b>My custom keybind commands got disabled after updating the VoiceAttack profile?</b></summary>

If you bind app commands (like switching tabs) to a keyboard key in VoiceAttack, those commands may come back disabled after importing an updated profile — this is normal VoiceAttack behavior when it detects the same key is already used elsewhere. Just re-enable the affected commands in VoiceAttack after importing.

Using a joystick/HOTAS button instead of a keyboard key for these commands avoids this issue, since joystick bindings aren't affected by profile updates.
</details>

<details>
<summary><b>The app will not start. What should I try?</b></summary>

Run the app as Administrator. Add an antivirus exclusion for the install folder. Reboot and try again.
</details>

<details>
<summary><b>Automatic firegroup switching does not work.</b></summary>

Make sure all firegroups A–H are populated in Elite Dangerous. Empty firegroups prevent automated switching even if you don't use them.
</details>

<details>
<summary><b>Why does the PowerPlay column show 'No data ↗'?</b></summary>

PowerPlay data fills in instantly for systems you jump into yourself. For other systems, it comes from EDDN — live broadcasts from other commanders as they pass through — which is only received while EliteMining is running, so coverage can take hours or even days to build up in systems few commanders visit. If a system shows **No data ↗**, double-click the row to open it on Inara — the app will fetch and store the PowerPlay info automatically.
</details>

<details>
<summary><b>Where does PowerPlay data in searches come from, and why can it be wrong or missing?</b></summary>

EliteMining has no access to Inara's data feed, so searches in Hotspots Finder, Star Systems and Commodity Market rely on two sources:

- **EDDN** — live reports from commanders as they jump into systems. It is current, but only for systems someone has visited while EliteMining was running.
- **Spansh** — fills in Exploited, Fortified, Stronghold and Unoccupied systems, but its data can lag behind the game. Expansion and Contested systems only come from EDDN.

Systems you visit yourself update immediately. For a single system, double-click its row (or right-click → Open on Inara) to open Inara and refresh its PowerPlay info. A system can therefore show an out-of-date state or **No data ↗**, especially in quiet areas. The age shown next to the value, for example (3d), tells you how old it is.
</details>

<details>
<summary><b>Why is commodity market data missing for some stations?</b></summary>

Market data from EDDN is crowdsourced — it only appears once another commander has docked there and their client has broadcast the prices. Coverage can take hours or days to build up, especially for less-visited stations. Ardent and Spansh results fill the gap in the meantime, so you'll still get prices even before EDDN catches up.
</details>

<details>
<summary><b>Hotspot finder shows no data.</b></summary>

Log out and back into Elite Dangerous once. Make sure the game journal files are accessible to the app.
</details>

<details>
<summary><b>New hotspots not appearing in Hotspot Finder after scanning?</b></summary>

If you scan a ring and discover new hotspots but they don't appear in the Hotspot Finder results, the mining session may have been running during the scan.

**Solution:** 
1. Restart the app
3. Search in the Hotspot Finder - the new hotspots should now appear

**Prevention:** Stop your mining session before scanning rings for discovery purposes. You can restart the session after scanning is complete.
</details>

<details>
<summary><b>The mining text overlay is not showing in game.</b></summary>

The overlay can stop showing after a fresh install, a graphics settings change, or a driver update.

If the Cargo Monitor overlay disappears, fully or partly, turn it off and on again in the text overlay settings. This brings it back without restarting the app.

If that doesn't help, restart EliteMining — it will reposition the overlay correctly on startup.
</details>

<details>
<summary><b>The text overlay disappears when using Lossless Scaling.</b></summary>

In Lossless Scaling, set **Capture API** to **DXGI** — this restores the overlay.

If you have HDR disabled on your monitor and the game looks too dark after enabling Lossless Scaling, turn on HDR support for your monitor as well.
</details>

<details>
<summary><b>The sidebar (Ship Presets) has disappeared.</b></summary>

Click the **Sidebar** button at the bottom of the window, next to the theme button, to hide it, then click it again to show it. This brings the sidebar back at its normal width.
</details>

<details>
<summary><b>Mining announcements not working?</b></summary>

Check Settings → Interface → Text-to-Speech. Test voice and volume. Enable announcement filters.
</details>

<details>
<summary><b>Session data missing after update?</b></summary>

Relog into Elite Dangerous once. The app refreshes location data on first login.
</details>

<details>
<summary><b>How do I change TTS voice or volume?</b></summary>

Open the app → Settings → Interface → Text-to-Speech. Choose a voice and set the volume.
</details>

## Support

<details>
<summary><b>How do I report bugs or get help?</b></summary>

Join the Discord server or open a GitHub issue. Include steps to reproduce and any relevant log files from the install folder.
</details>

<details>
<summary><b>Any other tips?</b></summary>

Keep the app updated. Create backups before major changes or updates.
</details>
