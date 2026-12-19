; Inno Setup Script for Hypee (Windows x64)

#define MyAppName "Hypee"
#define MyAppVersion "1.1.0"
#define MyAppExeName "Hypee.exe"

[Setup]
; Keep this AppId unchanged across future versions so upgrades replace the old install cleanly
AppId="{{8F4E2B19-6A3C-4D7E-9B2A-1C5F8D3E7A90}}"
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppName}
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
; Installs per-user by default (no Admin UAC prompt required), with option for all users
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Outputs directly into your gitignored release\ folder
OutputDir=release
OutputBaseFilename=Hypee-Setup-v{#MyAppVersion}
SetupIconFile=hypee.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
; Warns the user to close Hypee before upgrading or uninstalling (matches hypee.py)
AppMutex=Local\HypeeVoiceAgentSingleInstance
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
; Checked by default so users get a Desktop shortcut automatically
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\Hypee\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
