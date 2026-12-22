[Setup]
AppName=EliteMining
AppVersion=v5.9.1
AppPublisher=CMDR ViperDude
DefaultDirName={code:GetDefaultInstallDir}\EliteMining
DisableDirPage=no
DefaultGroupName=EliteMining
OutputBaseFilename=EliteMiningSetup
Compression=lzma
SolidCompression=yes
SetupIconFile=app\Images\logo_multi.ico
LicenseFile=LICENSE
; Disable Inno's built-in Restart Manager close-apps page (unreliable/slow with our
; PyInstaller onefile launcher+child process). We handle detection ourselves via the
; app's own mutex in PrepareToInstall (see [Code]).
CloseApplications=no
; VA profile update notice — shown before install as a reminder to keep the profile option ticked.
; ENABLE  when this release includes a new VA profile:   remove the leading semicolon below
; DISABLE when no VA profile update in this release:     add a semicolon at the start of the line below
;InfoBeforeFile=Voiceattack Profile\VA_PROFILE_UPDATE_NOTICE.txt

; Place uninstaller in app folder
UninstallFilesDir={app}
UninstallDisplayName=EliteMining
UninstallDisplayIcon={app}\Configurator\EliteMining.exe

[InstallDelete]
Type: filesandordirs; Name: "{app}\app\Images"
; Delete old Configurator.exe before installing new EliteMining.exe (v4.3.2+ rename)
Type: files; Name: "{app}\Configurator\Configurator.exe"
; Delete old MIT LICENSE.txt (replaced with GPLv3 LICENSE in v4.4.1+)
Type: files; Name: "{app}\LICENSE.txt"
Type: files; Name: "{app}\bookmarks_debug.log"
Type: files; Name: "{app}\app\bookmarks_debug.log"
Type: files; Name: "{app}\app\Reports\.v430_wipe_done"
; Older installers created an unused Cards folder one level too high; remove it only if empty
Type: dirifempty; Name: "{app}\app\Reports\Cards"
; The commands doc dropped its version from the filename in v5.8.0
Type: files; Name: "{app}\Doc\EliteMining VoiceAttack Commands v5.7.5.docx"
Type: files; Name: "{app}\Doc\EliteMining VoiceAttack Commands v5.7.5.pdf"
; Test presets shipped by mistake in v5.8.3
Type: files; Name: "{app}\app\Ship Presets\Copperhead TEst.json"
Type: files; Name: "{app}\app\Ship Presets\Copperhead Test build.json"
; Side files of an older galaxy database must not be applied to the replacement
Type: files; Name: "{app}\app\data\galaxy_systems.db-wal"
Type: files; Name: "{app}\app\data\galaxy_systems.db-shm"
; NOTE: Never delete profile files - user's choice what to keep
; The app handles profile version detection and keybind preservation
; v4.7.6+: Clean EliteAPI folder completely to ensure fresh install of all files (only if user confirmed)
Type: filesandordirs; Name: "{app}\..\EliteAPI\*"; Check: ShouldInstallEliteAPI
; Remove old sound packs so stale/renamed event wavs don't linger. Installed without VoiceAttack too: the app plays some sounds itself. Revisit if custom user voices are ever supported.
Type: filesandordirs; Name: "{app}\app\Sound_Packs"; Check: SoundsNeedUpdate

[Files]
Source: "docs\INSTALLER_RELEASE_NOTES.txt"; Flags: dontcopy
; Only include specific file types from needed subfolders (exclude .py files)
Source: "app\Images\*";    DestDir: "{app}\app\Images";    Flags: recursesubdirs createallsubdirs ignoreversion; Excludes: "*.py,*.pyc,__pycache__,EliteMining_splash_base.png,brasil.png,france.png,spain.png,Discord-Symbol-Blurple.png,Logo no version.png,logo256.png,EliteMining_main_logo.png"
; Localization files (v4.6.7+) - required for UI translations
Source: "app\localization\*.json";  DestDir: "{app}\app\localization";  Flags: ignoreversion
; VoiceAttack-specific files (only installed if VA detected)
; Only the shipped (default) presets; anything else in the dev folder is a test preset
Source: "app\Ship Presets\* (default).json";  DestDir: "{app}\app\Ship Presets";  Flags: onlyifdoesntexist; Check: IsVADetected
Source: "app\Sound_Packs\Sound_packs_For_install\*";  DestDir: "{app}\app\Sound_Packs";  Flags: recursesubdirs createallsubdirs ignoreversion; Check: IsVADetected and SoundsNeedUpdate
; Without VoiceAttack only the sounds the app plays itself; add any new app-played sound here
Source: "app\Sound_Packs\Sound_packs_For_install\limpet_stock_insufficient_for_mining.wav";  DestDir: "{app}\app\Sound_Packs";  Flags: recursesubdirs createallsubdirs ignoreversion; Check: (not IsVADetected) and SoundsNeedUpdate
; Reports folder intentionally excluded - users must earn their reports by mining! 😉

; New Configurator executable
Source: "dist\EliteMining.exe"; DestDir: "{app}\Configurator"; Flags: ignoreversion
; Reads the player's VoiceAttack bindings when the profile updates
; DLLs omit ignoreversion so an unchanged one that VoiceAttack has loaded is skipped instead of failing with "Access is denied"
Source: "tools\va_profile_reader\bin\Release\net48\*.dll"; DestDir: "{app}\Configurator\va_profile_reader"
Source: "tools\va_profile_reader\bin\Release\net48\*"; DestDir: "{app}\Configurator\va_profile_reader"; Excludes: "*.pdb,*.dll"; Flags: ignoreversion

; EliteMiningPlugin.dll - DISABLED: Plugin is not used, all commands use direct file writes
; Source: "EliteMiningPlugin\bin\Release\net48\EliteMiningPlugin.dll"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist; Check: ShouldInstallPlugin
; Source: "app\elitemining_plugin_version.txt"; DestDir: "{app}\app"; Flags: ignoreversion; Check: IsVADetected

; Local systems database (~14 MB) - populated systems within the bubble for fast searches
Source: "app\data\galaxy_systems.db"; DestDir: "{app}\app\data"; Flags: ignoreversion skipifsourcedoesntexist

; v4.6.0+: Overlap and RES site data CSV files for migration
Source: "app\data\overlaps.csv"; DestDir: "{app}\app\data"; Flags: ignoreversion skipifsourcedoesntexist
Source: "app\data\res_sites.csv"; DestDir: "{app}\app\data"; Flags: ignoreversion skipifsourcedoesntexist

; v4.7.7+: Trade commodities data
Source: "app\data\commodities.json"; DestDir: "{app}\app\data"; Flags: ignoreversion skipifsourcedoesntexist

; v4.1.8+: Fresh installs get the full bundled dataset as their live database
Source: "app\data\UserDb for install\user_data.db"; DestDir: "{app}\app\data"; Flags: onlyifdoesntexist

; v5.2.5+: Always refresh the bundled reference copy (never the live db) so the in-app
; hotspot merge migration has a current dataset to read from after upgrades
Source: "app\data\UserDb for install\user_data.db"; DestDir: "{app}\app\data\UserDb for install"; Flags: ignoreversion

; Version checking utilities
Source: "scripts\installer\config_installer.py"; DestDir: "{tmp}"; Flags: deleteafterinstall
Source: "scripts\installer\check_db_version.py"; DestDir: "{tmp}"; Flags: deleteafterinstall
Source: "scripts\installer\set_db_version.py"; DestDir: "{tmp}"; Flags: deleteafterinstall

; Documentation (always installed)
Source: "Doc\*"; DestDir: "{app}\Doc"; Flags: recursesubdirs createallsubdirs uninsneveruninstall skipifsourcedoesntexist
; VoiceAttack-specific files (only installed if VA detected)
Source: "Variables\*"; DestDir: "{app}\Variables"; Flags: recursesubdirs createallsubdirs onlyifdoesntexist; Check: IsVADetected
; v4.7.6+: Update profile only if newer - app detects version changes and prompts user
; Profile filename includes version for clarity (EliteMining v4.76-Profile.vap)
; v4.7.8+: Use profile from Voiceattack Profile folder instead of root
Source: "Voiceattack Profile\EliteMining v*-Profile.vap"; DestDir: "{app}"; Flags: uninsneveruninstall; Tasks: installvaprofile
; v4.1.5+: Never overwrite config.json - preserves user settings
; NOTE: Use template file to avoid including developer's personal paths
Source: "app\config.json.template"; DestDir: "{app}"; DestName: "config.json"; Flags: onlyifdoesntexist
Source: "app\mining_bookmarks.json"; DestDir: "{app}\app"; Flags: onlyifdoesntexist skipifsourcedoesntexist
; EliteAPI files - v4.7.6+: Force complete replacement of all files (only if user confirmed)
; Destination is dynamic - uses existing installation path if found, otherwise defaults to EliteAPI
Source: "app\EliteAPI\*"; DestDir: "{code:GetEliteAPIDestDir}"; Flags: recursesubdirs createallsubdirs ignoreversion; Check: ShouldInstallEliteAPI
Source: "LICENSE"; DestDir: "{app}"
Source: "NOTICE"; DestDir: "{app}"

[Tasks]
; Offer optional desktop icon
Name: "desktopicon"; Description: "Create a &desktop icon"; GroupDescription: "Additional icons:"
; VoiceAttack integration options (only shown if VA detected)
Name: "installeliteva"; Description: "Install EliteVA v5.0.12 (VoiceAttack plugin)"; GroupDescription: "VoiceAttack Integration:"; Check: IsVADetected
Name: "installvaprofile"; Description: "Install/Update VoiceAttack profile (v5.8.0)"; GroupDescription: "VoiceAttack Integration:"; Check: IsVADetected

[Icons]
; Start Menu shortcut
Name: "{group}\EliteMining"; Filename: "{app}\Configurator\EliteMining.exe"; WorkingDir: "{app}\Configurator"
; Desktop shortcut (optional)
Name: "{commondesktop}\EliteMining"; Filename: "{app}\Configurator\EliteMining.exe"; WorkingDir: "{app}\Configurator"; Tasks: desktopicon
; Uninstall shortcut
Name: "{group}\Uninstall EliteMining"; Filename: "{app}\Apps\unins000.exe"

[Dirs]
; Create Cards folder for mining card PNGs (v4.4.3+)
Name: "{app}\app\Reports\Mining Session\Cards"; Permissions: users-modify

[Run]
; Create symbolic link to uninstaller
Filename: "{cmd}"; Parameters: "/C mklink ""{app}\Apps\Uninstall_EliteMining.exe"" ""{app}\Apps\unins000.exe"""; Description: "Creating custom uninstaller link"; Flags: runhidden

; Clean up old installations and shortcuts AFTER successful installation
Filename: "{cmd}"; Parameters: "/C if exist ""C:\Program Files\Elite Mining"" rmdir /s /q ""C:\Program Files\Elite Mining"""; Description: "Cleaning up old installation"; Flags: runhidden skipifdoesntexist
Filename: "{cmd}"; Parameters: "/C if exist ""C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Elite Mining"" rmdir /s /q ""C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Elite Mining"""; Description: "Cleaning up old shortcuts"; Flags: runhidden skipifdoesntexist

; Launch application after installation
Filename: "{app}\Configurator\EliteMining.exe"; Description: "&Launch EliteMining"; Flags: nowait postinstall skipifsilent unchecked

[UninstallRun]
; Remove symbolic link on uninstall
Filename: "{cmd}"; Parameters: "/C del ""{app}\Apps\Uninstall_EliteMining.exe"""; Flags: runhidden

[Messages]
SelectDirDesc=Install EliteMining to your VoiceAttack folder. If auto-detection failed, click Browse and select your VoiceAttack root folder (contains VoiceAttack.exe).
UninstalledAll=EliteMining has been successfully uninstalled.%n%nNOTE: Some files have been intentionally left behind to preserve your data:%n• Mining reports and detailed reports%n• Configuration files (config.json, mining_bookmarks.json)%n• Settings folder%n• Variables folder%n• Documentation folder%n• VoiceAttack profile (EliteMining-Profile.vap)%n%nTo completely remove all EliteMining data, manually delete the folder:%n%1

[Code]
var
  VADetected: Boolean;
  ReleasePage: TOutputMsgMemoWizardPage;
  NoticeFormatted: Boolean;
  { InstallPlugin: Boolean; }  { DISABLED - plugin not used }
  ProfileNeedsUpdate: Boolean;
  VABasePath: String;  { Store VoiceAttack base path for EliteAPI checking }
  ExistingEliteAPIPath: String;  { Store actual path where EliteAPI.dll was found }
  VersionFile: String;  { Path to EliteAPI_Version.txt }
  ExistingVersion: AnsiString;  { Version string from EliteAPI_Version.txt }
  { PluginVersionFile: String; }  { DISABLED - plugin not used }
  { ExistingPluginVersion: AnsiString; }  { DISABLED - plugin not used }
  { NewPluginVersion: AnsiString; }  { DISABLED - plugin not used }

function IsVADetected: Boolean;
begin
  Result := VADetected;
end;

function BundledSoundVersion: String;
begin
  Result := '5.8.7';
end;

{ Without VoiceAttack only the app-played sounds are installed; the suffix makes a later VoiceAttack install fetch the full packs }
function InstalledSoundMarker: String;
begin
  Result := BundledSoundVersion;
  if not IsVADetected then
    Result := Result + ' app-only';
end;

function SoundsNeedUpdate: Boolean;
var
  InstalledSoundVersion: AnsiString;
begin
  Result := True;
  if LoadStringFromFile(ExpandConstant('{app}\app\Sound_Packs\sound_version.txt'), InstalledSoundVersion) then
    Result := Trim(String(InstalledSoundVersion)) <> InstalledSoundMarker;
end;

function BoolToStr(Value: Boolean): String;
begin
  if Value then
    Result := 'True'
  else
    Result := 'False';
end;

function ShouldInstallEliteAPI: Boolean;
begin
  Result := IsVADetected and WizardIsTaskSelected('installeliteva');
end;

{ DISABLED - plugin not used
function ShouldInstallPlugin: Boolean;
begin
  Result := InstallPlugin and IsVADetected;
end;
}


function GetEliteAPIDestDir(Param: String): String;
begin
  { If we found existing installation, use that path; otherwise default to EliteAPI }
  if ExistingEliteAPIPath <> '' then
    Result := ExistingEliteAPIPath
  else
    Result := ExpandConstant('{app}\..\EliteAPI');
end;

function FindEliteAPIInDirectory(const BasePath: String): String;
var
  FindRec: TFindRec;
  SubPath: String;
begin
  Result := '';
  
  { Search for EliteAPI.dll in base directory }
  if FileExists(BasePath + '\EliteAPI.dll') then
  begin
    Result := BasePath;
    Exit;
  end;
  
  { Search recursively in subdirectories }
  if FindFirst(BasePath + '\*', FindRec) then
  begin
    try
      repeat
        if (FindRec.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0) and
           (FindRec.Name <> '.') and (FindRec.Name <> '..') then
        begin
          SubPath := BasePath + '\' + FindRec.Name;
          
          { Check for EliteAPI.dll or EliteVA.dll in this subdirectory }
          if FileExists(SubPath + '\EliteAPI.dll') or FileExists(SubPath + '\EliteVA.dll') then
          begin
            Result := SubPath;
            Exit;
          end;
          
          { Recursively search deeper }
          Result := FindEliteAPIInDirectory(SubPath);
          if Result <> '' then
            Exit;
        end;
      until not FindNext(FindRec);
    finally
      FindClose(FindRec);
    end;
  end;
end;

function GetDefaultInstallDir(Default: String): String;
var
  SteamPath: String;
  Drive: String;
  I: Integer;
begin
  { Initialize VA detection flag }
  VADetected := False;
  VABasePath := '';
  
  { Method 1: Check Windows Registry for VoiceAttack installation }
  if RegQueryStringValue(HKLM, 'SOFTWARE\VoiceAttack', 'InstallPath', Result) then
  begin
    if DirExists(Result) and FileExists(Result + '\VoiceAttack.exe') then
    begin
      VADetected := True;
      VABasePath := Result;
      Result := Result + '\Apps';
      Exit;
    end;
  end;
  
  if RegQueryStringValue(HKCU, 'SOFTWARE\VoiceAttack', 'InstallPath', Result) then
  begin
    if DirExists(Result) and FileExists(Result + '\VoiceAttack.exe') then
    begin
      VADetected := True;
      VABasePath := Result;
      Result := Result + '\Apps';
      Exit;
    end;
  end;
  
  { Method 2: Check Steam registry for library folders }
  if RegQueryStringValue(HKCU, 'SOFTWARE\Valve\Steam', 'SteamPath', SteamPath) then
  begin
    StringChangeEx(SteamPath, '/', '\', True);
    if DirExists(SteamPath + '\steamapps\common\VoiceAttack 2') then
    begin
      VADetected := True;
      VABasePath := SteamPath + '\steamapps\common\VoiceAttack 2';
      Result := VABasePath + '\Apps';
      Exit;
    end
    else if DirExists(SteamPath + '\steamapps\common\VoiceAttack') then
    begin
      VADetected := True;
      VABasePath := SteamPath + '\steamapps\common\VoiceAttack';
      Result := VABasePath + '\Apps';
      Exit;
    end;
  end;
  
  { Method 3: Scan common drives (C, D, E, F) for VoiceAttack installations }
  for I := 0 to 3 do
  begin
    case I of
      0: Drive := 'C';
      1: Drive := 'D';
      2: Drive := 'E';
      3: Drive := 'F';
    end;
    
    { Check Steam locations }
    if DirExists(Drive + ':\Program Files (x86)\Steam\steamapps\common\VoiceAttack 2') then
    begin
      VADetected := True;
      VABasePath := Drive + ':\Program Files (x86)\Steam\steamapps\common\VoiceAttack 2';
      Result := VABasePath + '\Apps';
      Exit;
    end
    else if DirExists(Drive + ':\Program Files\Steam\steamapps\common\VoiceAttack 2') then
    begin
      VADetected := True;
      VABasePath := Drive + ':\Program Files\Steam\steamapps\common\VoiceAttack 2';
      Result := VABasePath + '\Apps';
      Exit;
    end
    else if DirExists(Drive + ':\SteamLibrary\steamapps\common\VoiceAttack 2') then
    begin
      VADetected := True;
      VABasePath := Drive + ':\SteamLibrary\steamapps\common\VoiceAttack 2';
      Result := VABasePath + '\Apps';
      Exit;
    end
    else if DirExists(Drive + ':\Program Files (x86)\Steam\steamapps\common\VoiceAttack') then
    begin
      VADetected := True;
      VABasePath := Drive + ':\Program Files (x86)\Steam\steamapps\common\VoiceAttack';
      Result := VABasePath + '\Apps';
      Exit;
    end
    else if DirExists(Drive + ':\Program Files\Steam\steamapps\common\VoiceAttack') then
    begin
      VADetected := True;
      VABasePath := Drive + ':\Program Files\Steam\steamapps\common\VoiceAttack';
      Result := VABasePath + '\Apps';
      Exit;
    end
    else if DirExists(Drive + ':\SteamLibrary\steamapps\common\VoiceAttack') then
    begin
      VADetected := True;
      VABasePath := Drive + ':\SteamLibrary\steamapps\common\VoiceAttack';
      Result := VABasePath + '\Apps';
      Exit;
    end;
  end;
  
  { Method 4: Check standard Program Files locations }
  { Check 64-bit Program Files explicitly first (C:\Program Files) }
  if DirExists('C:\Program Files\VoiceAttack 2') then
  begin
    VADetected := True;
    VABasePath := 'C:\Program Files\VoiceAttack 2';
    Result := VABasePath + '\Apps';
  end
  else if DirExists('C:\Program Files\VoiceAttack') then
  begin
    VADetected := True;
    VABasePath := 'C:\Program Files\VoiceAttack';
    Result := VABasePath + '\Apps';
  end
  { Then check using Inno Setup constants }
  else if DirExists(ExpandConstant('{pf}\VoiceAttack 2')) then
  begin
    VADetected := True;
    VABasePath := ExpandConstant('{pf}\VoiceAttack 2');
    Result := VABasePath + '\Apps';
  end
  else if DirExists(ExpandConstant('{pf32}\VoiceAttack 2')) then
  begin
    VADetected := True;
    VABasePath := ExpandConstant('{pf32}\VoiceAttack 2');
    Result := VABasePath + '\Apps';
  end
  else if DirExists(ExpandConstant('{pf}\VoiceAttack')) then
  begin
    VADetected := True;
    VABasePath := ExpandConstant('{pf}\VoiceAttack');
    Result := VABasePath + '\Apps';
  end
  else if DirExists(ExpandConstant('{pf32}\VoiceAttack')) then
  begin
    VADetected := True;
    VABasePath := ExpandConstant('{pf32}\VoiceAttack');
    Result := VABasePath + '\Apps';
  end
  else
  begin
    { Fallback to standalone installation in user AppData (no admin rights required) }
    VADetected := False;
    VABasePath := '';
    Result := ExpandConstant('{localappdata}');
  end;
end;

function IsVersionNewer(const NewVer, OldVer: String): Boolean;
{ Returns True only if NewVer is strictly greater than OldVer (e.g. "5.1.5" > "5.1.4") }
var
  N, O: String;
  NDot, ODot: Integer;
  NPart, OPart: Integer;
begin
  Result := False;
  N := NewVer;
  O := OldVer;
  repeat
    NDot := Pos('.', N);
    ODot := Pos('.', O);
    if NDot > 0 then
    begin
      NPart := StrToIntDef(Copy(N, 1, NDot - 1), 0);
      N := Copy(N, NDot + 1, Length(N));
    end else
    begin
      NPart := StrToIntDef(N, 0);
      N := '';
    end;
    if ODot > 0 then
    begin
      OPart := StrToIntDef(Copy(O, 1, ODot - 1), 0);
      O := Copy(O, ODot + 1, Length(O));
    end else
    begin
      OPart := StrToIntDef(O, 0);
      O := '';
    end;
    if NPart > OPart then begin Result := True; Exit; end;
    if NPart < OPart then Exit;
  until (N = '') and (O = '');
end;

function BuildNoticeRtf(Lines: TArrayOfString; ColonHeadings: Boolean): String;
var
  I, J: Integer;
  Ch: Char;
  Text, Trimmed: String;
  IsHeading: Boolean;
begin
  Result := '{\rtf1\ansi\deff0{\fonttbl{\f0\fnil Segoe UI;}}\f0\fs18 ';
  for I := 0 to GetArrayLength(Lines) - 1 do
  begin
    Text := '';
    for J := 1 to Length(Lines[I]) do
    begin
      Ch := Lines[I][J];
      if (Ch = '\') or (Ch = '{') or (Ch = '}') then
        Text := Text + '\' + Ch
      else if Ord(Ch) > 127 then
        Text := Text + '\u' + IntToStr(Ord(Ch)) + '?'
      else if Ord(Ch) <> $FEFF then
        Text := Text + Ch;
    end;
    Trimmed := Trim(Text);
    if ColonHeadings then
      IsHeading := (Trimmed <> '') and ((Copy(Trimmed, Length(Trimmed), 1) = ':') or (Copy(Trimmed, 1, 13) = 'EliteMining v'))
    else
      IsHeading := (Trimmed <> '') and (Copy(Trimmed, 1, 2) <> '- ');
    if IsHeading then
      Result := Result + '\b ' + Text + '\b0\par '
    else
      Result := Result + Text + '\par ';
  end;
  Result := Result + '}';
end;

procedure InitializeWizard;
var
  InstalledProfileVersion: String;
  FindRec: TFindRec;
  ProfileFilename: String;
  ProfileVersion: String;
  BundledProfileVersion: String;
  StateFilePath: String;
  StateContent: AnsiString;
  ReleaseLines: TArrayOfString;
begin
  ExtractTemporaryFile('INSTALLER_RELEASE_NOTES.txt');
  ReleasePage := CreateOutputMsgMemoPage(wpLicense, 'What''s new',
    'Highlights of this EliteMining release.', 'Click Next to continue.', '');
  if LoadStringsFromFile(ExpandConstant('{tmp}\INSTALLER_RELEASE_NOTES.txt'), ReleaseLines) then
    ReleasePage.RichEditViewer.RTFText := AnsiString(BuildNoticeRtf(ReleaseLines, False));
  ExistingEliteAPIPath := '';
  ProfileNeedsUpdate := False;
  BundledProfileVersion := '5.8.0';
  
  { DISABLED - plugin not used }
  { InstallPlugin := VADetected; }
  
  Log('VADetected: ' + BoolToStr(VADetected));
  Log('VABasePath: ' + VABasePath);
  
  { DISABLED - plugin not used, all commands use direct file writes
  if VADetected and (VABasePath <> '') then
  begin
    PluginVersionFile := VABasePath + '\Apps\EliteMining\app\elitemining_plugin_version.txt';
    
    Log('Checking plugin version file: ' + PluginVersionFile);
    
    if FileExists(PluginVersionFile) then
    begin
      if LoadStringFromFile(PluginVersionFile, ExistingPluginVersion) then
      begin
        ExistingPluginVersion := Trim(ExistingPluginVersion);
        Log('Existing plugin version: ' + String(ExistingPluginVersion));
        
        if ExistingPluginVersion = '1.0.0' then
        begin
          Log('Plugin version unchanged (1.0.0) - skipping plugin update');
          InstallPlugin := False;
        end
        else
        begin
          Log('Plugin version different - will update plugin');
          InstallPlugin := True;
        end;
      end
      else
      begin
        Log('Could not read existing plugin version - will install');
        InstallPlugin := True;
      end;
    end
    else
    begin
      Log('No existing plugin version file - will install');
      InstallPlugin := True;
    end;
  end;
  
  Log('InstallPlugin: ' + BoolToStr(InstallPlugin));
  }
  
  { Search for existing EliteAPI installation for path detection }
  if VADetected and (VABasePath <> '') then
  begin
    Log('Searching for EliteAPI in: ' + VABasePath);
    ExistingEliteAPIPath := FindEliteAPIInDirectory(VABasePath);
    Log('ExistingEliteAPIPath: ' + ExistingEliteAPIPath);
    
    if ExistingEliteAPIPath <> '' then
    begin
      VersionFile := ExistingEliteAPIPath + '\EliteAPI_Version.txt';
      if FileExists(VersionFile) then
      begin
        if LoadStringFromFile(VersionFile, ExistingVersion) then
        begin
          ExistingVersion := Trim(ExistingVersion);
          Log('Existing EliteAPI version: ' + ExistingVersion);
        end;
      end
      else
        Log('No version file found - old EliteAPI installation');
    end
    else
      Log('No existing EliteAPI installation found');
  end;
  
  { Check if bundled VA profile is newer than installed profile }
  if VADetected and (VABasePath <> '') then
  begin
    InstalledProfileVersion := '';

    { Primary: read installed_version from va_profile_state.json }
    StateFilePath := VABasePath + '\Apps\EliteMining\app\va_profile_state.json';
    if FileExists(StateFilePath) then
    begin
      if LoadStringFromFile(StateFilePath, StateContent) then
      begin
        if Pos('"installed_version"', StateContent) > 0 then
        begin
          ProfileVersion := Copy(StateContent, Pos('"installed_version"', StateContent), Length(StateContent));
          ProfileVersion := Copy(ProfileVersion, Pos(':', ProfileVersion) + 1, Length(ProfileVersion));
          ProfileVersion := Trim(ProfileVersion);
          if (Length(ProfileVersion) > 0) and (ProfileVersion[1] = '"') then
            ProfileVersion := Copy(ProfileVersion, 2, Pos('"', Copy(ProfileVersion, 2, Length(ProfileVersion))) - 1);
          Log('Profile version from va_profile_state.json: ' + ProfileVersion);
          InstalledProfileVersion := ProfileVersion;
        end;
      end;
    end;

    { No state file = fresh install; state file found but empty = treat as fresh install too }
    if InstalledProfileVersion = '' then
    begin
      Log('No profile state found - treating as fresh install, profile update needed');
      ProfileNeedsUpdate := True;
    end
    else if IsVersionNewer(BundledProfileVersion, InstalledProfileVersion) then
    begin
      Log('Profile update available: ' + InstalledProfileVersion + ' -> ' + BundledProfileVersion);
      ProfileNeedsUpdate := True;
    end
    else
    begin
      Log('Profile is up to date: ' + InstalledProfileVersion);
      ProfileNeedsUpdate := False;
    end;
  end;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  { Skip the VA profile update notice if the profile is already up to date }
  if PageID = wpInfoBefore then
    Result := not ProfileNeedsUpdate;
end;

procedure CurPageChanged(CurPageID: Integer);
var
  I: Integer;
  NoticeArr: TArrayOfString;
begin
  if CurPageID = ReleasePage.ID then
  begin
    ReleasePage.RichEditViewer.SelStart := 0;
    ReleasePage.RichEditViewer.SelLength := 0;
    SendMessage(ReleasePage.RichEditViewer.Handle, $00B7, 0, 0);
  end;
  if CurPageID = wpInfoBefore then
  begin
    if not NoticeFormatted then
    begin
      SetArrayLength(NoticeArr, WizardForm.InfoBeforeMemo.Lines.Count);
      for I := 0 to WizardForm.InfoBeforeMemo.Lines.Count - 1 do
        NoticeArr[I] := WizardForm.InfoBeforeMemo.Lines[I];
      WizardForm.InfoBeforeMemo.RTFText := AnsiString(BuildNoticeRtf(NoticeArr, True));
      NoticeFormatted := True;
    end;
    WizardForm.InfoBeforeMemo.SelStart := 0;
    WizardForm.InfoBeforeMemo.SelLength := 0;
    SendMessage(WizardForm.InfoBeforeMemo.Handle, $00B7, 0, 0);
  end;
  { Toggle task checkboxes based on version detection }
  if CurPageID = wpSelectTasks then
  begin
    for I := 0 to WizardForm.TasksList.Items.Count - 1 do
    begin
      if Pos('VoiceAttack profile', WizardForm.TasksList.ItemCaption[I]) > 0 then
      begin
        WizardForm.TasksList.Checked[I] := ProfileNeedsUpdate;
      end;
      if Pos('EliteVA', WizardForm.TasksList.ItemCaption[I]) > 0 then
      begin
        { Only pre-check if EliteVA is not installed or version differs from bundled 5.0.12 }
        WizardForm.TasksList.Checked[I] := VADetected and (ExistingVersion <> '5.0.12');
      end;
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  OldEliteVAPath: String;
  StateFilePath: String;
  OldProfilePath: String;
  StateContent: AnsiString;
  ProfileVersion: String;
  FindRec: TFindRec;
  ProfileFilename: String;
begin
  { Rename old EliteVA or EliteApi folders to EliteAPI (standardize naming) }
  if (CurStep = ssInstall) and (VABasePath <> '') then
  begin
    { Check for EliteVA folder }
    OldEliteVAPath := VABasePath + '\Apps\EliteVA';
    if DirExists(OldEliteVAPath) then
    begin
      Log('Found old EliteVA folder, renaming to EliteAPI: ' + OldEliteVAPath);
      if RenameFile(OldEliteVAPath, VABasePath + '\Apps\EliteAPI') then
      begin
        Log('Successfully renamed EliteVA to EliteAPI');
        ExistingEliteAPIPath := VABasePath + '\Apps\EliteAPI';
      end
      else
        Log('Warning: Failed to rename EliteVA folder, will try to delete and reinstall');
    end;
    
    { Also check for EliteApi folder (wrong casing) }
    OldEliteVAPath := VABasePath + '\Apps\EliteApi';
    if DirExists(OldEliteVAPath) and not DirExists(VABasePath + '\Apps\EliteAPI') then
    begin
      Log('Found EliteApi folder (wrong casing), renaming to EliteAPI: ' + OldEliteVAPath);
      if RenameFile(OldEliteVAPath, VABasePath + '\Apps\EliteAPI') then
      begin
        Log('Successfully renamed EliteApi to EliteAPI');
        ExistingEliteAPIPath := VABasePath + '\Apps\EliteAPI';
      end
      else
        Log('Warning: Failed to rename EliteApi folder');
    end;
  end;
  
  { Create VA profile state file only on TRUE FIRST INSTALL }
  { If old profile (EliteMining-Profile.vap) exists, this is an upgrade - let app handle it }
  if (CurStep = ssPostInstall) and IsVADetected then
  begin
    StateFilePath := ExpandConstant('{app}\app\va_profile_state.json');
    OldProfilePath := ExpandConstant('{app}\EliteMining-Profile.vap');
    
    { Only create state file if:
      1. State file doesn't already exist
      2. AND no old profile exists (true first install, not upgrade from v4.75) }
    if (not FileExists(StateFilePath)) and (not FileExists(OldProfilePath)) then
    begin
      ProfileVersion := '';
      
      { Find installed profile file and extract version from filename }
      { Pattern: EliteMining v4.76-Profile.vap -> extract "4.76" }
      { Skip Dev profiles - only use production profiles }
      if FindFirst(ExpandConstant('{app}\EliteMining v*-Profile.vap'), FindRec) then
      begin
        try
          ProfileFilename := FindRec.Name;
          
          { Skip if this is a Dev profile }
          if Pos('Dev', ProfileFilename) > 0 then
          begin
            Log('Skipping Dev profile: ' + ProfileFilename);
          end
          else
          begin
            Log('Found production profile file: ' + ProfileFilename);
          
            { Extract version between "v" and "-Profile.vap" }
            { Example: "EliteMining v4.76-Profile.vap" -> "4.76" }
            if Pos('v', ProfileFilename) > 0 then
            begin
              ProfileVersion := Copy(ProfileFilename, Pos('v', ProfileFilename) + 1, Length(ProfileFilename));
              ProfileVersion := Copy(ProfileVersion, 1, Pos('-Profile.vap', ProfileVersion) - 1);
              Log('Extracted profile version: ' + ProfileVersion);
            end;
          end;
        finally
          FindClose(FindRec);
        end;
      end;
      
      { Fallback to app version if profile version extraction failed }
      if ProfileVersion = '' then
      begin
        ProfileVersion := '4.76';
        Log('Warning: Could not extract profile version from filename, using default: ' + ProfileVersion);
      end;
      
      StateContent := '{"installed_version": "' + ProfileVersion + '"}';
      Log('True first install - Creating VA profile state file: ' + StateFilePath);
      if SaveStringToFile(StateFilePath, StateContent, False) then
        Log('Successfully created va_profile_state.json with version ' + ProfileVersion)
      else
        Log('Warning: Failed to create va_profile_state.json');
    end
    else if FileExists(OldProfilePath) then
    begin
      Log('Upgrade detected - Old profile exists (EliteMining-Profile.vap), app will handle keybind preservation');
    end
    else
    begin
      Log('Update detected - Preserving existing va_profile_state.json, app will detect profile changes');
    end;
  end;
  
  { Clean existing EliteAPI folder before installing new version }
  if (CurStep = ssInstall) and ShouldInstallEliteAPI and (ExistingEliteAPIPath <> '') then
  begin
    if DirExists(ExistingEliteAPIPath) then
    begin
      Log('Cleaning existing EliteAPI installation at: ' + ExistingEliteAPIPath);
      
      { Delete all files and subdirectories in the existing folder }
      { Parameters: Path, DeleteFiles, DeleteSubdirs, BreakOnError }
      if not DelTree(ExistingEliteAPIPath + '\*', True, True, True) then
      begin
        Log('Warning: Failed to completely clean EliteAPI folder');
        { Continue anyway - installer will overwrite what it can }
      end
      else
        Log('Successfully cleaned EliteAPI folder');
    end;
  end;

  { VoiceAttack keeps replaced sound files loaded until it restarts }
  if (CurStep = ssPostInstall) and SoundsNeedUpdate then
  begin
    SaveStringToFile(ExpandConstant('{app}\app\Sound_Packs\sound_version.txt'), InstalledSoundMarker, False);
    if IsVADetected and not WizardSilent then
      MsgBox('Sound files were updated. If VoiceAttack is running, restart it so it uses the new sounds.', mbInformation, MB_OK);
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  SelectedPath: String;
  ParentPath: String;
begin
  Result := True;
  if CurPageID = wpSelectDir then
  begin
    SelectedPath := WizardForm.DirEdit.Text;
    
    { Remove trailing \EliteMining if present to check parent folder }
    if Copy(SelectedPath, Length(SelectedPath) - Length('EliteMining') + 1, Length('EliteMining')) = 'EliteMining' then
      ParentPath := Copy(SelectedPath, 1, Length(SelectedPath) - Length('\EliteMining'))
    else
      ParentPath := SelectedPath;
    
    { Validate if user selected a VoiceAttack folder }
    if FileExists(ParentPath + '\VoiceAttack.exe') then
    begin
      { Valid VoiceAttack installation - update detection }
      VADetected := True;
      VABasePath := ParentPath;
      Log('VA re-detected via browse: ' + VABasePath);
      { Re-detect EliteAPI path }
      ExistingEliteAPIPath := FindEliteAPIInDirectory(VABasePath);
      Log('EliteAPI re-detection: ' + ExistingEliteAPIPath);
    end
    else if (Pos('VoiceAttack', SelectedPath) > 0) and (Pos('\Apps\EliteMining', SelectedPath) > 0) then
    begin
      { VA install path detected - keep VA flag as-is }
      { VADetected already set by GetDefaultInstallDir }
    end
    else if Pos('EliteMining', SelectedPath) > 0 then
    begin
      { Standalone installation - ensure VA flag is false }
      VADetected := False;
    end
    else
    begin
      { User selected custom path without VoiceAttack.exe - confirm }
      if MsgBox('The selected folder does not appear to be a VoiceAttack installation (VoiceAttack.exe not found).' + #13#13 +
                'Voice command features will not work unless you install to your VoiceAttack folder.' + #13#13 +
                'VoiceAttack-specific files (Ship Presets, Variables, EliteVA) will NOT be installed.' + #13#13 +
                'Selected path: ' + SelectedPath + #13#13 +
                'Do you want to continue with this location anyway?',
                mbConfirmation, MB_YESNO) = IDNO then
      begin
        Result := False;
        Exit;
      end
      else
      begin
        { User confirmed - this is a standalone installation }
        VADetected := False;
      end;
    end;
  end;
end;

{ Clean up old installations before installing new version }
function IsEliteMiningRunning: Boolean;
begin
  Result := CheckForMutexes('Global\EliteMining_SingleInstance_Mutex');
end;

{ Belt-and-braces check alongside the mutex: some older/test builds may not
  create the single-instance mutex (e.g. it was briefly disabled for testing
  in a beta build), so a live process could go undetected by IsEliteMiningRunning.
  Windows lets you RENAME a running EXE even while it's mapped for execution -
  only DELETING it is actually blocked, since delete requires no outstanding
  section mapping. So renaming is not a valid lock test; we try to delete the
  file directly instead. DeleteFile is atomic (it either removes the file or
  leaves it untouched), and no backup/restore is needed: if it does succeed,
  the file is gone but Setup's own [Files] copy step writes a fresh one right
  after PrepareToInstall returns, so there's nothing to restore either way. }
function IsExeFileLocked(const ExePath: String): Boolean;
begin
  Result := False;
  if not FileExists(ExePath) then
    Exit;
  Result := not DeleteFile(ExePath);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ExePath: String;
begin
  Result := '';
  ExePath := ExpandConstant('{app}\Configurator\EliteMining.exe');

  { Ask the user to close EliteMining before installing. The mutex check catches
    normal builds instantly; IsExeFileLocked is a build-independent backstop for
    stray/test builds that might not create the mutex. Each retry re-checks both
    right away - no silent internal wait, so the wizard never appears to freeze. }
  while IsEliteMiningRunning or IsExeFileLocked(ExePath) do
  begin
    if MsgBox('EliteMining is currently running.' + #13#10 + #13#10 +
       'Please close it, then click OK to continue installing.',
       mbError, MB_OKCANCEL) = IDCANCEL then
    begin
      Result := 'Setup was cancelled because EliteMining is still running.';
      Exit;
    end;
  end;

  { Remove old installation directory if it exists }
  if DirExists('C:\Program Files\Elite Mining') then
  begin
    if not DelTree('C:\Program Files\Elite Mining', True, True, True) then
      Result := 'Warning: Could not completely remove old installation. Some files may remain.';
  end;
  
  { Remove old Start Menu shortcuts }
  if DirExists(ExpandConstant('{commonprograms}\Elite Mining')) then
    DelTree(ExpandConstant('{commonprograms}\Elite Mining'), True, True, True);
end;

{ Show information about preserved files during uninstall }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  LeftoverPath: String;
  MsgText: String;
  ErrorCode: Integer;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    LeftoverPath := ExpandConstant('{app}');
    
    { Only show message if the directory still exists (contains preserved files) }
    if DirExists(LeftoverPath) then
    begin
      MsgText := 'EliteMining has been uninstalled, but some files were left behind to preserve your data:' + #13#13 +
                 '• Mining reports and detailed reports' + #13 +
                 '• Screenshots from mining sessions' + #13 +
                 '• Mining performance graphs and charts' + #13 +
                 '• Configuration files (config.json, mining_bookmarks.json)' + #13 +
                 '• Settings folder' + #13 +
                 '• Variables folder' + #13 +
                 '• Documentation folder' + #13 +
                 '• VoiceAttack profile (EliteMining-Profile.vap)' + #13#13 +
                 'These files are located at:' + #13 +
                 LeftoverPath + #13#13 +
                 'To completely remove all EliteMining data, manually delete this folder.' + #13#13 +
                 'Would you like to open the folder location now?';
                 
      if MsgBox(MsgText, mbInformation, MB_YESNO) = IDYES then
      begin
        Exec('explorer.exe', '/select,"' + LeftoverPath + '"', '', SW_SHOW, ewNoWait, ErrorCode);
      end;
    end;
  end;
end;
