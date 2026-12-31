# Docs cleanup: handoff

Agreed 31 Dec 2026, not started. **Start only after the VR window is committed**, so the two stay in separate commits. Check with `git log` that `app/vr_window.py` is committed.

Recommended: Sonnet, medium effort. Plan mode isn't needed. The user has approved the three steps, so don't ask again before starting. Ask before committing and pushing.

## Goal

Small cleanup of `docs/`. The folder layout stays as it is.

## Steps

1. **Archive the finished plan.** Move `docs/plans/REPORTS_AUDIT_HANDOFF.md` to `docs/archive/`. All its steps are marked done.
2. **Fix outdated guides.**
   - `docs/DIALOG_GUIDELINES.md`: the full example (around line 110) calls `dialog.transient(self)`, which the same file and AGENTS.md forbid. Compare the file with `docs/UI_RULES.md`, merge only what is still useful and missing there, then move it to `docs/archive/`. Where the two disagree, `UI_RULES.md` and AGENTS.md win.
   - Point its mentions to `UI_RULES.md`: `.github/copilot-instructions.md`, and comments in `app/app_utils.py`, `app/cargo_monitor.py` and `app/session_lifecycle.py`. Change comments only, no code.
   - `docs/OVERLAY_TECHNICAL_NOTES.md` says the overlay classes are in `main.py`. They are in `app/overlays.py`. Check the rest of the file against the code too.
3. **Rename two permanent guides** with `git mv`, and correct every link:
   - `docs/MAIN_SPLIT_HANDOFF.md` to `docs/MAIN_SPLIT.md`
   - `docs/VOICEATTACK_UPDATE_HANDOFF.md` to `docs/VOICEATTACK_UPDATE.md`

Update `docs/README.md` for all three steps.

## Leave where they are

- `INSTALLER_RELEASE_NOTES.txt` and `LINUX_INSTALL.md`: build scripts use these paths.
- `Terms_of_Service.md`: Discord may link to its GitHub address.
- `docs/plans/ASTEROID_LOG_HANDOFF.md`: its in-game test is still pending.
- `docs/feature-ideas/journals` (165 MB, not in git): the user decides whether to delete it.

## Checks

- `git grep` for each old name finds only mentions in `docs/archive/` and this file. Links inside moved files still work from their new folder.
- `py_compile` on the three changed `app/` files, and CRLF line endings kept (see "Editing" in AGENTS.md).

When finished, move this file to `docs/archive/`.
