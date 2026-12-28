"""Build the Linux beta archive: Output/EliteMining-<version>-linux.tar.gz

Run on Ubuntu 22.04, the oldest system the archive supports, with a venv holding
requirements.txt and pyinstaller. See docs/BUILD_RELEASE.md.

Only the files named here go into the archive, so no player data can get in and
extracting a newer archive over an old one replaces none of it.
"""
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
sys.path.insert(0, str(APP))
from create_release import IMAGE_EXCLUSIONS, ReleaseBuilder

# Created on extraction; the app writes the player's own files into them
EMPTY_DIRS = ("Variables", "app/Ship Presets", "app/Reports/Mining Session/Cards")


def archive_files(executable):
    """(source file, path inside the EliteMining folder)"""
    yield executable, "Configurator/EliteMining"
    for name in ("LICENSE", "NOTICE"):
        yield ROOT / name, name
    yield ROOT / "docs" / "LINUX_INSTALL.md", "README-LINUX.md"
    yield APP / "config.json.template", "config.json.template"
    for path in sorted((APP / "Images").rglob("*")):
        if path.is_file() and path.suffix not in (".py", ".pyc") and path.name not in IMAGE_EXCLUSIONS:
            yield path, path.relative_to(ROOT).as_posix()
    for path in sorted((APP / "localization").glob("*.json")):
        yield path, path.relative_to(ROOT).as_posix()
    sounds = APP / "Sound_Packs" / "Sound_packs_For_install"
    for path in sorted(sounds.rglob("*.wav")):
        yield path, "app/Sound_Packs/" + path.relative_to(sounds).as_posix()
    for name in ("galaxy_systems.db", "commodities.json", "overlaps.csv", "res_sites.csv",
                 "UserDb for install/user_data.db"):
        yield APP / "data" / name, "app/data/" + name
    # Kept apart from the player's Ship Presets folder; the first start copies them there
    for path in sorted((APP / "Ship Presets").glob("* (default).json")):
        yield path, "app/data/Ship Presets for install/" + path.name


def tar_entry(info):
    """Same owner and permissions whatever the build folder reports."""
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    executable = info.isdir() or info.name == "EliteMining/Configurator/EliteMining"
    info.mode = 0o755 if executable else 0o644
    return info


def main():
    if sys.platform != "linux":
        sys.exit("Run this on Linux.")
    with tempfile.TemporaryDirectory(prefix="elitemining_build_") as temp:
        temp = Path(temp)
        subprocess.run(
            [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm",
             "--distpath", str(temp / "dist"), "--workpath", str(temp / "build"),
             "Configurator.spec"],
            cwd=ROOT, check=True)

        output = ROOT / "Output" / ReleaseBuilder.linux_archive_name()
        output.parent.mkdir(exist_ok=True)
        with tarfile.open(output, "w:gz") as tar:
            for source, name in archive_files(temp / "dist" / "EliteMining"):
                tar.add(source, f"EliteMining/{name}", filter=tar_entry)
            for name in EMPTY_DIRS:
                folder = tarfile.TarInfo(f"EliteMining/{name}")
                folder.type = tarfile.DIRTYPE
                tar.addfile(tar_entry(folder))
    print(f"Created {output} ({output.stat().st_size / 1024 / 1024:.0f} MB)")


if __name__ == "__main__":
    main()
