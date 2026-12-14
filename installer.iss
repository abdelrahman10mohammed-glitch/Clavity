#define MyAppName "Clavity"
#define MyAppVersion "1.1.0"
#define MyAppPublisher "Clavity Audio"
#define MyAppURL "https://github.com/abdelrahman10mohammed-glitch/Clavity"
#define MyAppExeName "Clavity.exe"

[Setup]
AppId={{8C4A9B1E-3F2D-4C6A-9E12-7A1B5C3D9E01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\Clavity
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=D:\Clavity\_installer_out
OutputBaseFilename=Clavity-Setup
SetupIconFile=D:\Clavity\Clavity-icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "D:\Clavity\_slim_dist\Clavity\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\Clavity-icon.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\Clavity-icon.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
