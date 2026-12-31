# VR audit handoff

## Goal

Run a VR audit of EliteMining: what a player using Elite Dangerous in VR can and cannot use today, and what it would take to support VR well.

## Settled decisions

- Research only. Do not change any app code, `.vap` profile or config.
- Deliverable is one report. Stop after it; don't start implementing.

## My setup

No VR headset, flat screens only. Nothing can be tested in VR here, so:

- Rank options by how much can be verified on a flat screen and how much depends on a VR tester.
- Check whether SteamVR or another tool can run without a headset (for example a null driver) for partial testing.
- Write the numbered test list for a volunteer VR player who only has an installed build.

## Starting findings

From a quick search, not an audit:

- `app/overlays.py`: `TextOverlay` (line 164) and `CargoTextOverlay` (line 664) are borderless, topmost, transparent-colour Tk desktop windows.
- Also check `app/prospector_overlay.py`.
- Sound goes through `winsound` (`app/announcer.py`, `app/va_bridge.py`).

## Questions to answer

1. Which features work unchanged in VR, which work with limits, and which are unusable?
2. What are the realistic ways to show EliteMining information inside the headset?
3. What is the smallest change that gives a VR player real value, and what is full VR support?

## What to check

- Overlays (`app/overlays.py`, `app/prospector_overlay.py`, and every caller): list each overlay, what it shows, when it appears, and the settings that control it. Confirm whether any of it can reach the headset.
- Everything that assumes a monitor: window positioning, screen size and multi-monitor handling, game-focus checks, supercruise-only rules, popups and dialogs that can open while the player is in the headset.
- Tasks that need mouse or keyboard during play, and whether each can be done hands-free through VoiceAttack or a stick button instead.
- Audio and speech (`announcer.py`, `va_bridge.py`, Voice Feedback): which information is already available by sound, which is only visual, and whether output can go to the headset audio device.
- Readability if the desktop window or an overlay is mirrored into VR: font sizes, contrast, transparency, UI Scale.
- Packaging and support impact of any new dependency: PyInstaller onefile, installer, antivirus false positives, the Linux beta in `..\EliteMining-Linux`.

## Options to compare

Research current facts on the web and cite sources; don't rely on memory.

- A: no code, a setup guide using a third-party desktop-capture tool.
- B: small changes so those tools capture our overlay well (for example a normal titled window with a solid background that can be picked from a window list).
- C: a native SteamVR overlay through OpenVR from Python.
- D: an OpenXR route.
- E: sending text to an overlay tool or plugin that other Elite Dangerous apps already use.

For each: what the player gets, which runtimes and headsets it covers, how Elite Dangerous itself runs in VR, new dependencies, licence, performance cost, effort, risks, and what can be tested without a headset.

## Method

- Search by name and read ranges; `app/main.py` and `app/ring_finder.py` are too large to read whole.
- Give file:line evidence for every claim about our code.
- Mark each finding as verified from code, verified from a source, or assumption that needs a headset test.

## Deliverable

One report in the folder `docs/README.md` assigns to audits, with:

- a short summary with one recommendation
- a feature table (feature, works / limited / unusable, reason, fix)
- the option comparison
- a phased plan with effort per phase
- a numbered test list for a VR user
- open questions for me

Keep it readable for a developer who knows the app but not VR.

## Checks

- `git status` shows only the new report and this file as changed.
- Every code claim has file:line evidence and every web claim has a source.

## Recommended model

Strongest model, high effort. No Plan mode.
