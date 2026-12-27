[Setup]
AppId={{8F91A9C6-9B17-4C0B-BEAF-0C6B8E9C9B40}
AppName=Selfprompter Desktop
AppVersion=1.0.0
AppPublisher=Selfprompter Desktop
DefaultDirName={localappdata}\Programs\Selfprompter Desktop
DefaultGroupName=Selfprompter Desktop
OutputDir=..\packaging\installer
OutputBaseFilename=SelfprompterDesktop-Setup
SetupIconFile=..\assets\app_icon.ico
UninstallDisplayIcon={app}\Selfprompter Desktop.exe
LicenseFile=TERMS.txt
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest

[Files]
Source: "..\dist\Selfprompter Desktop.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Selfprompter Desktop"; Filename: "{app}\Selfprompter Desktop.exe"; IconFilename: "{app}\Selfprompter Desktop.exe"
Name: "{autodesktop}\Selfprompter Desktop"; Filename: "{app}\Selfprompter Desktop.exe"; IconFilename: "{app}\Selfprompter Desktop.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"
