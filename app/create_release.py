#!/usr/bin/env python3
"""
EliteMining Release Builder
Automates the process of building and creating installer for EliteMining
"""

import os
import sys
import subprocess
import time
import zipfile
import shutil
import re
from pathlib import Path

# Add the app directory to the path to import version
sys.path.insert(0, str(Path(__file__).parent))
try:
    from version import get_version
except ImportError:
    def get_version():
        return "unknown"

# Build-only and unused artwork; also excluded in EliteMiningInstaller.iss
IMAGE_EXCLUSIONS = ("EliteMining_splash_base.png", "brasil.png", "france.png", "spain.png",
                    "Discord-Symbol-Blurple.png", "Logo no version.png", "logo256.png",
                    "EliteMining_main_logo.png")

class ReleaseBuilder:
    def __init__(self):
        self.script_dir = Path(__file__).parent.absolute()
        self.project_root = self.script_dir.parent  # Go up one level from app folder
        self.build_bat = self.project_root / "build_eliteMining_with_icon.bat"
        self.installer_iss = self.project_root / "EliteMiningInstaller.iss"
        self.va_reader_project = self.project_root / "tools" / "va_profile_reader" / "va_profile_reader.csproj"
        self.va_reader_output = self.project_root / "tools" / "va_profile_reader" / "bin" / "Release" / "net48"

    def print_step(self, step_num, description):
        """Print a formatted step message"""
        print(f"\n{'='*60}")
        print(f"STEP {step_num}: {description}")
        print('='*60)
        
    def run_command(self, command, cwd=None, shell=True):
        """Run a command and return success status"""
        try:
            print(f"Running: {command}")
            if cwd:
                print(f"Working directory: {cwd}")
            
            result = subprocess.run(
                command,
                cwd=cwd,
                shell=shell,
                capture_output=True,
                text=True,
                timeout=600  # 10 minute timeout
            )
            
            if result.stdout:
                print("STDOUT:", result.stdout)
            if result.stderr:
                print("STDERR:", result.stderr)
                
            if result.returncode == 0:
                print("✅ Command completed successfully")
                return True
            else:
                print(f"❌ Command failed with return code: {result.returncode}")
                return False
                
        except subprocess.TimeoutExpired:
            print("❌ Command timed out after 10 minutes")
            return False
        except Exception as e:
            print(f"❌ Error running command: {e}")
            return False
    
    def check_prerequisites(self):
        """Check if required files exist"""
        self.print_step(1, "Checking Prerequisites")
        
        missing_files = []
        
        if not self.build_bat.exists():
            print(f"⚠️  Build script not found: {self.build_bat}")
            print("Will use PyInstaller directly from spec file")
            
        if not self.installer_iss.exists():
            print(f"⚠️  Installer script not found: {self.installer_iss}")
            print("Will skip installer creation")
            
        print("✅ Prerequisites check complete")
        return True
    
    def clear_profile_keybinds(self):
        sys.path.insert(0, str(self.project_root))
        from scripts.update_version import VA_PROFILE_VERSION

        if not VA_PROFILE_VERSION:
            return True

        print("Clearing keybinds from the updated VoiceAttack profile...")
        cleaner = self.project_root / "scripts" / "VA Profile" / "clear_keybinds.py"
        profile = self.project_root / "Voiceattack Profile" / f"EliteMining v{VA_PROFILE_VERSION}-Profile.vap"
        return self.run_command(
            [sys.executable, str(cleaner), str(profile)],
            cwd=str(self.project_root),
            shell=False,
        )

    def build_va_reader(self):
        """Build the VoiceAttack binding reader that the installer and ZIP ship beside EliteMining.exe"""
        print("Building VoiceAttack binding reader...")
        if not self.run_command(
            ["dotnet", "build", str(self.va_reader_project), "-c", "Release"],
            cwd=str(self.project_root),
            shell=False,
        ):
            return False
        if not (self.va_reader_output / "va_profile_reader.exe").exists():
            print(f"❌ Missing: {self.va_reader_output / 'va_profile_reader.exe'}")
            return False
        return True

    def run_build_script(self):
        """Execute PyInstaller build (cleans build/dist dirs first)"""
        self.print_step(2, "Building Executable")
        
        # Clean previous build artifacts (same as batch file)
        for d in [self.project_root / "build", self.project_root / "dist"]:
            if d.exists():
                if d.resolve().parent != self.project_root.resolve():
                    print(f"Cannot clean folder outside the project: {d}")
                    return False
                print(f"Cleaning: {d}")
                try:
                    shutil.rmtree(d)
                except OSError as e:
                    print(f"Could not clean {d}: {e}")
                    return False
        
        spec_file = self.project_root / "Configurator.spec"
        if not spec_file.exists():
            spec_file = self.script_dir / "Configurator.spec"
        
        if spec_file.exists():
            print(f"Running PyInstaller with spec: {spec_file}")
            return self.run_command(f"\"{sys.executable}\" -m PyInstaller --clean \"{spec_file}\"", cwd=str(self.project_root))
        else:
            print("❌ No spec file found")
            return False
    
    def build_linux_archive(self):
        """Build the Linux archive in WSL; the setup is described in docs/BUILD_RELEASE.md"""
        self.print_step(3, "Building Linux Archive")
        archive = self.project_root / "Output" / self.linux_archive_name()
        # An archive left from an earlier build must not pass for this one
        archive.unlink(missing_ok=True)
        os.environ["WSL_UTF8"] = "1"  # readable wsl.exe errors
        if not self.run_command(
            ["wsl.exe", "-d", "Ubuntu-22.04", "--cd", str(self.project_root), "--exec", "bash", "-c",
             "exec ~/.venvs/elitemining-build/bin/python scripts/build_linux.py"],
            shell=False,
        ):
            archive.unlink(missing_ok=True)
            return False
        if not archive.exists():
            print(f"❌ Missing: {archive}")
            return False
        return True

    @staticmethod
    def linux_archive_name():
        return f"EliteMining-{get_version().replace(' ', '-')}-linux.tar.gz"

    def create_zip_package(self):
        """Create a ZIP package with the executable and necessary files"""
        self.print_step(4, "Creating ZIP Package")
        
        try:
            # Get version for filename
            version = get_version()
            
            # Create output directory if it doesn't exist
            output_dir = self.project_root / "Output"
            output_dir.mkdir(exist_ok=True)
            
            zip_filename = f"EliteMining {version}.zip"
            zip_path = output_dir / zip_filename
            
            print(f"Creating ZIP package: {zip_path}")
            print(f"Version: {version}")
            
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                # Add the main executable in EliteMining/Configurator/ folder
                exe_path = self.project_root / "dist" / "EliteMining.exe"
                if exe_path.exists():
                    zipf.write(exe_path, "EliteMining/Configurator/EliteMining.exe")
                    print(f"✅ Added: EliteMining/Configurator/EliteMining.exe")
                else:
                    print(f"❌ Missing: {exe_path}")
                    return False

                for file_path in sorted(self.va_reader_output.iterdir()):
                    if file_path.is_file() and file_path.suffix.lower() != ".pdb":
                        zipf.write(file_path, f"EliteMining/Configurator/va_profile_reader/{file_path.name}")
                print("✅ Added: EliteMining/Configurator/va_profile_reader/")

                # Add configuration files in EliteMining root
                config_files = [
                    ("app/config.json.template", "config.json.template"),
                    ("LICENSE", "LICENSE"),
                    ("NOTICE", "NOTICE")
                ]
                
                profile_dir = self.project_root / "Voiceattack Profile"
                if not profile_dir.exists():
                    profile_dir = self.project_root
                # The profile keeps the version of the release that last changed it, not the app version
                profile_files = list(profile_dir.glob("EliteMining v*-Profile.vap"))
                if len(profile_files) == 1:
                    profile_file = profile_files[0]
                    zipf.write(profile_file, f"EliteMining/{profile_file.name}")
                    print(f"✅ Added: EliteMining/{profile_file.name}")
                else:
                    print(f"❌ Expected one VoiceAttack profile in {profile_dir}, found {len(profile_files)}")
                    return False

                for source_file, dest_file in config_files:
                    config_path = self.project_root / source_file
                    if config_path.exists():
                        zipf.write(config_path, f"EliteMining/{dest_file}")
                        print(f"✅ Added: EliteMining/{dest_file}")
                
                # Add EliteAPI directory at VoiceAttack Apps level
                eliteapi_dir = self.project_root / "app" / "EliteAPI"
                if eliteapi_dir.exists():
                    for root, dirs, files in os.walk(eliteapi_dir):
                        for file in files:
                            file_path = Path(root) / file
                            arc_path = f"EliteAPI/{file_path.relative_to(eliteapi_dir)}"
                            zipf.write(file_path, arc_path)
                    print(f"✅ Added: EliteAPI/ (directory)")
                
                # Add app folder contents (Images, Settings, Reports, etc.) under EliteMining/app/
                app_dir = self.project_root / "app"
                for item in ["Images", "Ship Presets", "Sound_Packs"]:
                    item_path = app_dir / item
                    if item == "Sound_Packs":
                        item_path = item_path / "Sound_packs_For_install"
                    if item_path.exists():
                        if item_path.is_dir():
                            # Add directory and all its contents
                            for file_path in item_path.rglob('*'):
                                if file_path.is_file():
                                    if item == "Images" and file_path.name in IMAGE_EXCLUSIONS:
                                        continue
                                    if item == "Ship Presets" and not file_path.name.endswith(" (default).json"):
                                        continue
                                    arc_name = f"EliteMining/app/{item}/{file_path.relative_to(item_path)}"
                                    zipf.write(file_path, arc_name)
                            print(f"✅ Added: EliteMining/app/{item}/ (directory)")

                # The dev Reports folder holds the developer's own sessions, so ship only the empty structure
                zipf.writestr("EliteMining/app/Reports/Mining Session/", "")
                zipf.writestr("EliteMining/app/Reports/Mining Session/Cards/", "")
                print("✅ Added: EliteMining/app/Reports/ (empty structure)")
                
                # Add localization folder (required for UI translations)
                localization_dir = app_dir / "localization"
                if localization_dir.exists():
                    for file_path in localization_dir.glob('*.json'):
                        arc_name = f"EliteMining/app/localization/{file_path.name}"
                        zipf.write(file_path, arc_name)
                    print(f"✅ Added: EliteMining/app/localization/ (JSON files)")
                
                # Skip adding protection scripts to ZIP - installer handles these separately
                
                # Add Variables folder if it exists under EliteMining/
                variables_dir = self.project_root / "Variables"
                if variables_dir.exists():
                    for file_path in variables_dir.rglob('*'):
                        if file_path.is_file():
                            arc_name = f"EliteMining/Variables/{file_path.relative_to(variables_dir)}"
                            zipf.write(file_path, arc_name)
                    print(f"✅ Added: EliteMining/Variables/ (directory)")
                
                # Add Doc folder if it exists under EliteMining/
                doc_dir = self.project_root / "Doc"
                if doc_dir.exists():
                    for file_path in doc_dir.rglob('*'):
                        if file_path.is_file():
                            arc_name = f"EliteMining/Doc/{file_path.relative_to(doc_dir)}"
                            zipf.write(file_path, arc_name)
                    print(f"✅ Added: EliteMining/Doc/ (directory)")
                
                # Add galaxy systems database if it exists
                galaxy_db_path = self.project_root / "app" / "data" / "galaxy_systems.db"
                if galaxy_db_path.exists():
                    arc_name = "EliteMining/app/data/galaxy_systems.db"
                    zipf.write(galaxy_db_path, arc_name)
                    size_mb = galaxy_db_path.stat().st_size / 1024 / 1024
                    print(f"✅ Added: EliteMining/app/data/galaxy_systems.db ({size_mb:.1f} MB)")
                else:
                    print("⚠️  Galaxy systems database not found - ZIP users may need to download separately")
                
                # Add user database (pre-populated with hotspots) if it exists
                user_db_path = self.project_root / "app" / "data" / "UserDb for install" / "user_data.db"
                if user_db_path.exists():
                    arc_name = "EliteMining/app/data/user_data.db"
                    zipf.write(user_db_path, arc_name)
                    size_kb = user_db_path.stat().st_size / 1024
                    print(f"✅ Added: EliteMining/app/data/user_data.db ({size_kb:.1f} KB) - Pre-populated with hotspots")
                else:
                    print("⚠️  User database not found - ZIP users will start with empty database")
                
                commodities_path = self.project_root / "app" / "data" / "commodities.json"
                zipf.write(commodities_path, "EliteMining/app/data/commodities.json")
                print("✅ Added: EliteMining/app/data/commodities.json")
                
                # Add overlap and RES site CSV files for migration
                overlaps_csv = self.project_root / "app" / "data" / "overlaps.csv"
                if overlaps_csv.exists():
                    arc_name = "EliteMining/app/data/overlaps.csv"
                    zipf.write(overlaps_csv, arc_name)
                    print(f"✅ Added: EliteMining/app/data/overlaps.csv")
                
                res_csv = self.project_root / "app" / "data" / "res_sites.csv"
                if res_csv.exists():
                    arc_name = "EliteMining/app/data/res_sites.csv"
                    zipf.write(res_csv, arc_name)
                    print(f"✅ Added: EliteMining/app/data/res_sites.csv")
            
            print(f"✅ ZIP package created successfully: {zip_path}")
            return True
            
        except Exception as e:
            print(f"❌ Error creating ZIP package: {e}")
            return False
    
    def generate_installer_notices(self):
        sys.path.insert(0, str(self.project_root))
        from scripts.update_version import VA_PROFILE_VERSION

        patchnotes = self.project_root / "docs" / "patchnotes" / f"PATCHNOTES_v{get_version()}.md"
        highlights = []
        profile_highlights = []
        important = []
        section = highlights
        sections = []
        for line in patchnotes.read_text(encoding="utf-8").splitlines():
            if line.startswith("#"):
                level = len(line) - len(line.lstrip('#'))
                heading = line.lstrip('#').strip().lower()
                while sections and sections[-1][0] >= level:
                    sections.pop()
                section = sections[-1][1] if sections else highlights
                if heading.startswith("voiceattack profile"):
                    section = profile_highlights
                elif heading.startswith("important notes"):
                    section = important
                elif section is highlights and level > 1:
                    if highlights:
                        section.append("")
                    section.append(line.lstrip('#').strip())
                sections.append((level, section))
            elif section is not None:
                item = re.match(r"^\s*(?:[-*+]|\d+[.)])\s+(.+)", line)
                if item:
                    # The template's standing bindings reminder only matters for profile updates.
                    if section is important and "joystick bindings" in item.group(1):
                        continue
                    section.append("- " + item.group(1))
                elif line.strip() and not line.lstrip().startswith(("[", "<", "**Release Date:")):
                    section.append(line.strip())
        if important:
            highlights += ["", "Important Notes"] + important
        release_notice =self.project_root / "docs" / "INSTALLER_RELEASE_NOTES.txt"
        release_notice.write_text(
            f"What's new in EliteMining v{get_version()}\n\n"
            + re.sub(r"\*\*(.+?)\*\*", r"\1", "\n".join(highlights)) + "\n",
            encoding="utf-8-sig",
        )

        if VA_PROFILE_VERSION:
            notice_file = self.project_root / "Voiceattack Profile" / "VA_PROFILE_UPDATE_NOTICE.txt"
            notice = notice_file.read_text(encoding="utf-8")
            notice = re.sub(r'(EliteMining v)[\d.]+', lambda m: m.group(1) + VA_PROFILE_VERSION, notice)
            notice = re.sub(r'(VoiceAttack profile \(v)[\d.]+', lambda m: m.group(1) + VA_PROFILE_VERSION, notice)
            notice = re.sub(
                r"(?:What's changed:\n.*?\n)?(?=Keep the VoiceAttack profile option)",
                lambda m: "What's changed:\n" + "\n".join(profile_highlights) + "\n\n",
                notice,
                count=1,
                flags=re.DOTALL,
            )
            notice_file.write_text(notice, encoding="utf-8")

    def run_installer_script(self):
        """Execute the Inno Setup installer script"""
        self.print_step(5, "Creating Installer")

        if not self.installer_iss.exists():
            print("⚠️  Installer script not found - skipping installer creation")
            print("ZIP package is available for manual installation")
            return True

        self.generate_installer_notices()
        
        # Verify the executable exists and show its timestamp
        exe_path = self.project_root / "dist" / "EliteMining.exe"
        if exe_path.exists():
            import datetime
            mod_time = datetime.datetime.fromtimestamp(exe_path.stat().st_mtime)
            print(f"✅ Using executable: {exe_path}")
            print(f"   Last modified: {mod_time}")
            print(f"   File size: {exe_path.stat().st_size:,} bytes")
        else:
            print(f"❌ Executable not found at: {exe_path}")
            return False
        
        # Force clean any existing installer output
        output_dir = self.project_root / "Output"
        existing_installer = output_dir / "EliteMiningSetup.exe"
        if existing_installer.exists():
            print(f"🗑️  Removing existing installer: {existing_installer}")
            try:
                # Try to delete, retry a few times if locked
                for attempt in range(3):
                    try:
                        existing_installer.unlink()
                        print("✅ Existing installer removed")
                        break
                    except PermissionError:
                        if attempt < 2:
                            print(f"⏳ File locked, waiting... (attempt {attempt + 1}/3)")
                            time.sleep(2)
                        else:
                            print("⚠️  Could not delete existing installer (file may be in use)")
                            print("   Continuing anyway - Inno Setup will overwrite it")
            except Exception as e:
                print(f"⚠️  Could not delete existing installer: {e}")
                print("   Continuing anyway - Inno Setup will overwrite it")
        
        # Try to find Inno Setup compiler
        possible_inno_paths = [
            r"C:\Program Files\Inno Setup 7\ISCC.exe",
            r"C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
            r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
            r"C:\Program Files\Inno Setup 6\ISCC.exe",
            r"C:\Program Files (x86)\Inno Setup 5\ISCC.exe",
            r"C:\Program Files\Inno Setup 5\ISCC.exe",
        ]
        
        inno_compiler = None
        for path in possible_inno_paths:
            if os.path.exists(path):
                inno_compiler = path
                break
        
        if not inno_compiler:
            print("❌ Inno Setup compiler not found in standard locations.")
            print("Trying to run ISS file directly (assuming Inno Setup is in PATH)...")
            return self.run_command(f'"{self.installer_iss}"', cwd=str(self.project_root))
        else:
            print(f"Found Inno Setup compiler: {inno_compiler}")
            print(f"Working directory: {self.project_root}")
            
            command = f'"{inno_compiler}" "{self.installer_iss}"'
            result = self.run_command(command, cwd=str(self.project_root))
            
            # Verify the new installer was created and show its info
            if result and existing_installer.exists():
                import datetime
                new_mod_time = datetime.datetime.fromtimestamp(existing_installer.stat().st_mtime)
                print(f"✅ New installer created: {existing_installer}")
                print(f"   Created: {new_mod_time}")
                print(f"   Size: {existing_installer.stat().st_size:,} bytes")
            
            return result
    
    def resize_splash_image(self):
        """Resize splash (max 1200x675) and main logo (max 1600x900) before building"""
        self.print_step(0, "Resizing Splash/Logo Images")
        for name, max_size in (("EliteMining_splash.png", (1200, 675)), ("EliteMining_main_logo.png", (1600, 900))):
            img_path = self.script_dir / "Images" / name
            if not img_path.exists():
                print(f"⚠️  Image not found: {img_path} — skipping")
                continue
            try:
                from PIL import Image
                with Image.open(img_path) as source:
                    img = source.copy()
                orig_size = img.size
                img.thumbnail(max_size, Image.LANCZOS)
                if img.size != orig_size:
                    img.save(img_path, optimize=True)
                    print(f"✅ Resized {name}: {orig_size} → {img.size}")
                else:
                    print(f"✅ {name} already fits ({orig_size}) — no resize needed")
            except Exception as e:
                print(f"⚠️  Could not resize {name}: {e}")

    def build_release(self):
        """Main method to build the complete release"""
        print("🚀 EliteMining Release Builder")
        print(f"Project root: {self.project_root}")
        sys.path.insert(0, str(self.project_root))
        from scripts.update_version import VA_PROFILE_VERSION
        profile = f"v{VA_PROFILE_VERSION}" if VA_PROFILE_VERSION else "not updated in this release"
        print(f"App version: v{get_version()} | VA profile: {profile}")

        if not self.clear_profile_keybinds():
            print("VoiceAttack keybind cleanup failed. Aborting release process.")
            return False
        
        # Step 0: Resize splash image
        self.resize_splash_image()

        # Step 1: Check prerequisites
        has_build_script = self.check_prerequisites()
        
        # Step 2: Run build script or fallback to direct PyInstaller
        if has_build_script:
            if not self.run_build_script():
                print("❌ Build script failed. Aborting release process.")
                return False
        else:
            # Fallback to direct PyInstaller execution
            if not self.run_pyinstaller_direct():
                print("❌ PyInstaller execution failed. Aborting release process.")
                return False

        if not self.build_va_reader():
            print("❌ VoiceAttack binding reader build failed. Aborting release process.")
            return False

        # Before the Windows packages, so a failure leaves no new ones that look ready to publish
        if not self.build_linux_archive():
            print("❌ Linux build failed. Aborting release process.")
            return False

        # Wait a moment for file operations to complete
        print("\nWaiting 3 seconds for build to finalize...")
        time.sleep(3)
        
        # Step 4: Create ZIP package
        if not self.create_zip_package():
            print("❌ ZIP package creation failed.")
            return False
        
        # Step 5: Run installer script
        if not self.run_installer_script():
            print("❌ Installer creation failed.")
            return False
        
        # Success!
        self.print_step(6, "Release Complete!")
        print("✅ EliteMining release has been successfully created!")
        
        # Get version for display
        version = get_version()
        print(f"📦 ZIP Package: Output/EliteMining {version}.zip")
        print(f"🐧 Linux archive: Output/{self.linux_archive_name()}")
        if self.installer_iss.exists():
            print(f"💿 Installer: Output/EliteMiningSetup.exe")
        else:
            print("⚠️  No installer created (missing installer script)")
        print(f"Check the Output directory for your release files.")
        
        return True

def main():
    """Main entry point"""
    try:
        builder = ReleaseBuilder()
        success = builder.build_release()
        
        if success:
            print("\n🎉 Release process completed successfully!")
            sys.exit(0)
        else:
            print("\n💥 Release process failed!")
            sys.exit(1)
            
    except KeyboardInterrupt:
        print("\n\n⏹️  Release process interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n💥 Unexpected error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
