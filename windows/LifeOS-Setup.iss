; Inno Setup 6 script for Family Life OS (Per-User Windows Installer)
; Installs to %LOCALAPPDATA%\LifeOS with no Administrator/UAC prompt required.
; Keeps server.py and web\ as plain editable files so AI IDEs can still customize them.
; Never touches %USERPROFILE%\life-os-data on install, upgrade, or uninstall.

#ifndef AppVersion
  #define AppVersion "2.14.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\LifeOS"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif
#ifndef OutputBaseName
  #define OutputBaseName "LifeOS-Setup"
#endif

[Setup]
AppId={{8E9B7D42-5C3A-4F6D-9B2E-7A1C4E8F2D10}}
AppName=Life OS
AppVersion={#AppVersion}
AppPublisher=Life OS
DefaultDirName={localappdata}\LifeOS
DefaultGroupName=Life OS
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=lifeos.ico
UninstallDisplayIcon={app}\LifeOS.exe
OutputDir={#OutputDir}
OutputBaseFilename={#OutputBaseName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
CloseApplicationsFilter=LifeOS.exe,pythonw.exe,python.exe
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Additional shortcuts:"
Name: "autostart"; Description: "Start Life OS silently in the system tray when Windows starts"; GroupDescription: "Startup:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Life OS"; Filename: "{app}\LifeOS.exe"; IconFilename: "{app}\windows\lifeos.ico"
Name: "{group}\Uninstall Life OS"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Life OS"; Filename: "{app}\LifeOS.exe"; IconFilename: "{app}\windows\lifeos.ico"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "LifeOS"; ValueData: """{app}\LifeOS.exe"" --background"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\LifeOS.exe"; Description: "Launch Life OS now"; Flags: nowait postinstall skipifsilent
