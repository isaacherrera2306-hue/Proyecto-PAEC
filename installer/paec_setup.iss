; Inno Setup script — Primaria Nezahualcóyotl (PAEC)
; 1) Ejecuta antes: build_exe.bat
; 2) Abre este archivo en Inno Setup Compiler y pulsa Compile
; Requiere Inno Setup 6: https://jrsoftware.org/isinfo.php

#define MyAppName "Primaria Nezahualcoyotl"
#define MyAppVersion "1.0"
#define MyAppPublisher "Primaria Nezahualcoyotl"
#define MyAppExeName "PrimariaNezahualcoyotl.exe"
#define DistDir "..\dist\PrimariaNezahualcoyotl"

[Setup]
AppId={{A8C3E2F1-9B4D-4E7A-8C21-PAECNEZA2026}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\dist_installer
OutputBaseFilename=PrimariaNezahualcoyotl_Setup_{#MyAppVersion}
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear icono en el escritorio"; GroupDescription: "Accesos directos:"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\config_bd.ejemplo.json"; DestDir: "{app}"; DestName: "config_bd.ejemplo.json"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Abrir {#MyAppName}"; Flags: nowait postinstall skipifsilent
