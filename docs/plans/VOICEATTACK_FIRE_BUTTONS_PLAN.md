# Fully customisable stick fire buttons (DEFERRED)

Status: deferred on 3 Dec 2026. Not part of v5.8.0. No player has asked for it; revisit when someone reports needing a tool on a different fire button (for example missiles or the surface scanner on Secondary). The user has time to test in game; the reason for waiting is the lack of demand plus the binding changes every updating player would have to make.

## Goal
Players bind both stick fire buttons in the VoiceAttack profile and none in the game's controls. Any tool can then go on either Fire Button, in game and in the app's Firegroups & Fire Buttons tab. The profile decides from the situation what a press does. No new settings in the tab.

## How it works today (verified in the v5.8.0 profile)
Boolean `ConditionStartValue`: 1 = True, 0 = False (calibrated on the hardpoint/gear commands).
- Fire Button 1 is bound in game. The profile's "Primary Fire button" (tap `EliteAPI.PrimaryFire` 0.05 s) fires when (GuiFocus 0, not docked or landed) or GuiFocus 10 (Detailed Surface Scanner view). It sits in category "Commands - Weapons", so players never bind it.
- Fire Button 2: the stick button is bound in the profile to two commands.
  - "Secondary Fire button" taps `EliteAPI.SecondaryFire` (0.03 s) only in combat mode (AnalysisMode False), GuiFocus 0, not docked or landed. Its first condition group (startProspector, Supercruise) is redundant.
  - "Start prospector sequence" runs only in normal space, analysis mode, GuiFocus 0, with no sequence running.
- Holding works through the shortcut option "Repeat command while buttons are held down". It is on in the user's own setup but OFF in the shipped profile (cleared with the shortcuts). Binding carry-over copies it (`RepeatIfJoystickDown` in `app/va_keybind_applier.py`), so only new players miss it.
- The sequences switch firegroups themselves. `((Start single prospector sequence))` calls `((Setting FG for prospector limpet))`, deploys hardpoints, fires on `btnprospectorValue` (Primary or Secondary), targets, then calls `((Setting FG for pulse wave analyser or set FG to Prospector))`. The mining sequence does the same for lasers.
- "Discovery scan;Honk" runs only in supercruise and analysis mode, holding the key 7 s (`((AutoHonk))` 8 s). The Discovery scanner and Detailed Surface Scanner are supercruise only; the mining tools are normal space only.
- "Deploy seismic charge launcher" and "Deploy Sub-Surface Displacement missile" switch to their firegroups (`fgScl`, `fgSsm`) and stay in analysis mode. "Deploy weapons" switches to the weapons firegroup and combat mode.
- Because of this, seismic charges and missiles must be on Fire Button 1 in the in-game firegroup panel today, and the Detailed Surface Scanner must be on Primary.
- The current firegroup is `EliteAPI.FireGroup` (an integer, already used 59 times).

## Target behaviour (both stick buttons)
Never fire when docked, landed or with a panel open; the Detailed Surface Scanner view (GuiFocus 10) is allowed.

| Where | Mode | Prospector's button (tab setting) | Other button |
|---|---|---|---|
| Supercruise | any (honk, Detailed Surface Scanner) | Fires | Fires |
| Normal space | Combat (weapons) | Fires | Fires |
| Ring | Analysis, current firegroup = seismic or missile firegroup | Fires | Fires |
| Ring | Analysis, any other firegroup | Starts the prospector sequence (switches firegroup itself) | Fires |

The only rule left for players is to keep the Discovery scanner and the Detailed Surface Scanner on different Fire Buttons.

## Changes when implemented
1. Profile (`Voiceattack Profile/EliteMining v<version>-Profile.vap`). Keep the command names, so bindings carry over and no COMMAND_RENAMES entry is needed:
   - "Primary Fire button" / "Secondary Fire button": implement the table. Compare `EliteAPI.FireGroup` with `fgScl`/`fgSsm`, reusing the letter conversion in the `((Setting FG for ...))` commands. Start the prospector with ExecuteCommand "Start prospector sequence" so its guards stay. Keep the repeated tap for firing.
   - One prospector per press: set a flag when the button starts the sequence; the matching release command clears it. Repeats while the button is held do nothing.
   - Double-start guard: updating players may still have the stick button on "Start prospector sequence" too. Make sure two triggers from one press start only one sequence.
   - Release commands: drop their leftover conditions (Secondary only runs in combat while startProspector is True, which never happens; Primary only in combat) and use them to clear the flag. Preset "Shortcut is invoked only when all buttons are released" (`joystickUp`).
   - Preset "Repeat command while buttons are held down" (`RepeatIfJoystickDown`) on both press commands. Note: the user clears shortcuts before each release, so check the flags survive that.
   - Move all four commands to "Mining Control (assign your keys and buttons here)" with clear descriptions. Fix the stale "Start transfere cargo" description on "Primary Fire button release".
   - Remove the redundant condition group on "Secondary Fire button".
   - Any new XML element goes in `COMMAND_ELEMENT_ORDER`. Preserve the file's BOM state and CRLF, validate the XML and check condition pairing.
2. Tab (`app/voiceattack_controls_tab.py`, `strings_en.json`/`strings_de.json`): no new rows. Replace `voiceattack.tip_surface_scanner` with two tips: bind both stick fire buttons in the profile, not in game; and keep the Discovery scanner and the Detailed Surface Scanner on different Fire Buttons.
3. README:
   - Firegroup (FG) Setup table: Fire Button notes become "either".
   - Remove the "Important for Prospector Sequence" warning and its screenshot.
   - Keep the "all firegroups A–H populated" note.
   - Add "Primary Fire button" / "Secondary Fire button" to the Key / HOTAS Bindings table.
   - Add an update note: rebind Fire Button 1 in the profile, remove it in game, remove the stick binding from "Start prospector sequence".
   - Say that the stick fire buttons need VoiceAttack running.
4. Patch notes only (the installer notes and VA update notice are generated from them).
5. `Doc/EliteMining VoiceAttack Commands.docx/.pdf`: add the fire button commands.
6. Update the related memory.

## Low-risk middle step (if a smaller fix is wanted first)
Only let "Secondary Fire button" also fire in supercruise and in the Detailed Surface Scanner view, and preset the repeat option. This fixes the surface scanner case without changing anyone's bindings.

## Verification (in game, after re-import)
- Supercruise: honk and Detailed Surface Scanner on each button.
- Combat mode: weapons on each button, held fire keeps firing.
- Ring, analysis mode: the prospector button starts the sequence from the lasers, pulse wave and prospector firegroups. One prospector per press, even when held. In the seismic and missile firegroups both buttons fire.
- Long laser bursts and beam weapons through the repeated tap.
- How displacement missiles behave with a repeated tap (fire and detonate).
- No fire when docked, landed or with a panel open.
- An updating player with the old "Start prospector sequence" stick binding gets only one sequence.
- "Stop all" leaves no key held.
