# EliteMining — Build & Release

The user handles all installer and release-package builds. Agents do not run PyInstaller, the release builder, or the installer compiler. This file documents the user's workflow.

```powershell
# CRITICAL: Clean PyInstaller cache before every build
Remove-Item -Recurse -Force dist, build -ErrorAction SilentlyContinue
python app/create_release.py
```

- Version constants in `app/version.py`: `__version__`, `__config_version__`, `__build_date__`
- `Configurator.spec` → PyInstaller → exe at `VoiceAttack\Apps\EliteMining\Configurator\`
- `EliteMiningInstaller.iss` → Inno Setup installer with VoiceAttack path auto-detection
- Output in `Output/`: the ZIP, the installer and the Linux archive
- The Linux archive is built in WSL before the ZIP and installer. If it fails, the error is shown and the release stops without making them. Publish only after the script reports success.
- `app/create_release.py` builds the VoiceAttack binding reader (`dotnet build tools/va_profile_reader -c Release`, needs the .NET SDK) and aborts if that fails. The installer and ZIP ship its output, without the `.pdb`, to `Configurator\va_profile_reader\`.

## Linux Beta Archive

`app/create_release.py` builds this in the WSL distro `Ubuntu-22.04`. Building on a newer system makes an archive that older ones cannot start.

One-time setup, as the distro's default user:

```bash
sudo apt install python3-venv python3-tk python3-dev binutils
python3 -m venv ~/.venvs/elitemining-build
~/.venvs/elitemining-build/bin/pip install -r requirements.txt pyinstaller
```

To build only this archive, run in WSL from the main folder:

```bash
~/.venvs/elitemining-build/bin/python scripts/build_linux.py
```

This writes `Output/EliteMining-<version>-linux.tar.gz`. Only the files named in the script go in. Keep the archive name: the Linux update check looks for it and takes the version from it.

Publishing on GitHub: attach the archive to a Windows release, or publish it on its own release marked **pre-release**. A normal release without the Windows installer would become "latest" and be offered to Windows players.

A newer beta is announced to testers only when the version number goes up.

## Galaxy Database Refresh

Before a release, when new colonies matter (each refresh grows the repository by the size of the file):

1. Run `app\.venv\Scripts\python.exe scripts\build_galaxy_db.py`. It downloads about 550 MB from EDSM and builds in a temp folder.
2. Check that the last line says `READY` and the counts look sensible.
3. Close the app and copy the built `galaxy_systems.db` over `app\data\galaxy_systems.db`.

## Splash Version Labels

- Set `NEW_VERSION` in `scripts/update_version.py` and run that script before `app/create_release.py`.
- Set `VA_PROFILE_VERSION` when releasing a new VoiceAttack profile; otherwise leave it empty so the splash uses the version from the bundled `.vap` filename.
- When `VA_PROFILE_VERSION` is set, `app/create_release.py` automatically runs `clear_keybinds.py` on that profile before building and aborts if cleanup fails.
- The version script generates `app/Images/EliteMining_splash.png` from `app/Images/EliteMining_splash_base.png`, adding both version labels each time. It requires Pillow and the installed `Orbitron-VariableFont_wght.ttf` font (Medium weight).
- When changing the splash artwork in Affinity, export the complete artwork with only the version labels hidden and refresh `EliteMining_splash_base.png` with that clean export. Keep the base at full resolution; never replace it with the generated splash containing version labels.
- The release builder resizes the generated splash to fit 1200 × 675 and the main logo to fit 1600 × 900; it leaves the splash base unchanged.
- Every installer clears only the installed `{app}\app\Images` folder before copying the current runtime images. ZIP extraction does not remove old files.
- Build-only and unused artwork stays in the project but is excluded from both packages, including the clean splash base and README main logo. Keep `EliteMining_txt_logo_transp_resize.png` in both packages: non-Modern status bars, About screens, and generated mining cards still use it.
