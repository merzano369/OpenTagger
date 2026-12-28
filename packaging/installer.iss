; Інсталятор Inno Setup. Версію передає збірка: iscc /DVersion=0.1.0 packaging\installer.iss
#ifndef Version
  #error Version is not defined
#endif

[Setup]
AppId={{6F0C1B0E-6B0B-4C39-9D0B-0D7E1B6A6C55}
AppName=OpenTagger
AppVersion={#Version}
DefaultDirName={autopf}\OpenTagger
DefaultGroupName=OpenTagger
; Встановлення для одного користувача не потребує прав адміністратора.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=OpenTagger-{#Version}-setup
SetupIconFile=..\opentagger\gui\icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\OpenTagger.exe

[Languages]
Name: "uk"; MessagesFile: "compiler:Languages\Ukrainian.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "..\dist\OpenTagger\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\OpenTagger"; Filename: "{app}\OpenTagger.exe"
Name: "{autodesktop}\OpenTagger"; Filename: "{app}\OpenTagger.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\OpenTagger.exe"; Description: "{cm:LaunchProgram,OpenTagger}"; Flags: nowait postinstall skipifsilent
