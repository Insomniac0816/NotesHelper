; Inno Setup script for the Windows installer (task 5.6). Inno Setup 6.3 or later.
; installers\windows\build.ps1 compiles it after PyInstaller, passing:
;   /DAppVersion=0.1.0                    from pyproject.toml
;   /DSourceDir=...\dist\windows\NotesHelper   the PyInstaller app folder
;   /DLicenseDir=...\build\licenses       third-party notices (collect_notices.py)
;   /DIconFile=...\build\icons\NotesHelper.ico
;   /DOutputDir=...\dist\windows
;
; It installs for the current user by default (no administrator prompt); the first page
; offers "Install for all users" too. Uninstalling keeps the student's notebooks, which
; live in %APPDATA%\Notes Helper, not in the install folder.

#define AppName "Notes Helper"
#define AppExe "NotesHelper.exe"
#define AppPublisher "Insomniac0816"
#define RootDir AddBackslash(SourcePath) + "..\.."

#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z (installers\windows\build.ps1 does this).
#endif
#ifndef SourceDir
  #define SourceDir RootDir + "\dist\windows\NotesHelper"
#endif
#ifndef LicenseDir
  #define LicenseDir RootDir + "\build\licenses"
#endif
#ifndef IconFile
  #define IconFile RootDir + "\build\icons\NotesHelper.ico"
#endif
#ifndef OutputDir
  #define OutputDir RootDir + "\dist\windows"
#endif

[Setup]
; Never change AppId: Windows uses it to find an installed copy to upgrade or uninstall.
AppId={{ECC59036-5A83-40DB-802F-AC2E0F594CE4}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppCopyright=Copyright (c) 2026 {#AppPublisher}
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} installer
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=NotesHelper-{#AppVersion}-windows-x64-setup
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Close a running Notes Helper before replacing its files.
CloseApplications=yes
RestartApplications=no
#if FileExists(RootDir + "\LICENSE")
LicenseFile={#RootDir}\LICENSE
#endif

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; An upgrade replaces the whole library folder, so no file from an older version is left.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#LicenseDir}\*"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
