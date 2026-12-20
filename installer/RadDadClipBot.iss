#ifndef AppVersion
  #define AppVersion "0.7.0"
#endif
[Setup]
AppId={{9960CB68-A248-40F0-8D67-470A9F092E6C}
AppName=Rad Dad Clip Bot
AppVersion={#AppVersion}
AppPublisher=festaman
AppPublisherURL=https://github.com/festaman/rad-dad-clip-bot
AppUpdatesURL=https://github.com/festaman/rad-dad-clip-bot/releases
DefaultDirName={localappdata}\Programs\RadDadClipBot
DefaultGroupName=Rad Dad Clip Bot
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
OutputDir=..\dist\installer
OutputBaseFilename=RadDadClipBot-Setup-{#AppVersion}
SetupIconFile=..\build\rad-dad.ico
UninstallDisplayIcon={app}\RadDadClipBot.exe
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
AppMutex=Local\RadDadClipBotDesktop
CloseApplications=no
RestartApplications=no
[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: startup; Description: "Open the bot when I sign in to Windows"; GroupDescription: "Startup:"; Flags: unchecked
[Files]
Source: "..\dist\RadDadClipBot\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\Rad Dad Clip Bot"; Filename: "{app}\RadDadClipBot.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Rad Dad Clip Bot"; Filename: "{app}\RadDadClipBot.exe"; WorkingDir: "{app}"; Tasks: desktopicon
[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "RadDadClipBot"; ValueData: """{app}\RadDadClipBot.exe"""; Tasks: startup; Flags: uninsdeletevalue
[Run]
Filename: "{app}\RadDadClipBot.exe"; Description: "Open Rad Dad Clip Bot"; Flags: nowait postinstall skipifsilent
Filename: "{app}\RadDadClipBot.exe"; Flags: nowait; Check: RestartAfterUpdate
[Code]
function RestartAfterUpdate: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:RESTARTBOT|0}') = '1');
end;
