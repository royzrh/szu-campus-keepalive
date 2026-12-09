; Windows installer (Inno Setup 6). Built in CI from the PyInstaller folder:
;   iscc /DAppVersion=1.0.0 /DSourceDir=<folder> /DOutputDir=<dist> tools\windows_installer.iss
; Add /DGallery for the image-rotation edition (its own install folder, data and uninstaller).
#ifndef AppVersion
  #error AppVersion is required
#endif
#ifndef SourceDir
  #error SourceDir is required
#endif
#ifndef OutputDir
  #define OutputDir SourcePath + "..\dist"
#endif

#ifdef Gallery
  #define AppName "SZU 校园网保活 图片轮换版"
  #define AppId "{{6D2E9C47-1B8A-4F35-A0C2-7E4B9D13F582}"
  #define ExeName "校园网保活-版本2.exe"
  #define OutputBase "szu-campus-keepalive-" + AppVersion + "-windows-gallery-setup"
#else
  #define AppName "SZU 校园网保活"
  #define AppId "{{8B3F2A61-5C1E-4D7A-9E2B-3F6C1D0A7B41}"
  #define ExeName "校园网保活.exe"
  #define OutputBase "szu-campus-keepalive-" + AppVersion + "-windows-setup"
#endif

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=royzrh
AppPublisherURL=https://github.com/royzrh/szu-campus-keepalive
AppSupportURL=https://github.com/royzrh/szu-campus-keepalive/issues
; Per-user install: no administrator prompt, and data/ beside the EXE stays writable.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename={#OutputBase}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#ExeName}
UninstallDisplayName={#AppName}
CloseApplications=yes

[Languages]
#ifexist "ChineseSimplified.isl"
Name: "chs"; MessagesFile: "ChineseSimplified.isl"
#else
Name: "en"; MessagesFile: "compiler:Default.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#ExeName}"
Name: "{group}\使用说明"; Filename: "{app}\使用说明.md"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#ExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#ExeName}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';

{ Remove only this installation's login autostart entries, never another copy's. }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Names: TArrayOfString;
  Value: String;
  I: Integer;
begin
  if CurUninstallStep <> usUninstall then
    exit;
  if RegGetValueNames(HKCU, RunKey, Names) then
    for I := 0 to GetArrayLength(Names) - 1 do
      if (Pos('SZUCampusKeepalive', Names[I]) = 1) and
         RegQueryStringValue(HKCU, RunKey, Names[I], Value) and
         (Pos(Lowercase(ExpandConstant('{app}')), Lowercase(Value)) > 0) then
        RegDeleteValue(HKCU, RunKey, Names[I]);
end;
