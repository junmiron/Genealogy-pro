; Inno Setup 6 installer: per-machine into Program Files, shortcuts, uninstall entry,
; WebView2 runtime check with the Evergreen bootstrapper. Never writes user data
; (settings, library, models, runtime and logs stay under %LOCALAPPDATA% and Documents).

#define MyAppName "Genealogy Pro"
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#ifndef PayloadDir
  #define PayloadDir AddBackslash(SourcePath) + "..\..\.scratch\tmp\pyinstaller\dist\GenealogyPro"
#endif
#ifndef OutputDir
  #define OutputDir AddBackslash(SourcePath) + "..\..\.scratch\tmp\installer"
#endif

[Setup]
AppId={{7F4B2F5C-4C3E-4B6E-9D3A-6A1C2D9E8F10}
AppName={#MyAppName}
AppVersion={#AppVersion}
AppVerName={#MyAppName} {#AppVersion}
DefaultDirName={autopf}\Genealogy Pro
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
AllowNoIcons=yes
OutputDir={#OutputDir}
OutputBaseFilename=GenealogyPro-Setup-{#AppVersion}-x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
; Allow an explicit /CURRENTUSER install for non-elevated smoke runs; normal installs stay per-machine.
PrivilegesRequiredOverridesAllowed=commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\GenealogyPro.exe
VersionInfoVersion={#AppVersion}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#ifdef WebView2Bootstrapper
Source: "{#WebView2Bootstrapper}"; DestDir: "{tmp}"; DestName: "MicrosoftEdgeWebView2Setup.exe"; Flags: deleteafterinstall; Check: NeedsWebView2
#endif

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\GenealogyPro.exe"
Name: "{autoprograms}\{#MyAppName} (Command Line)"; Filename: "{app}\gpro.exe"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\GenealogyPro.exe"; Tasks: desktopicon

[Run]
#ifdef WebView2Bootstrapper
Filename: "{tmp}\MicrosoftEdgeWebView2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Installing Microsoft Edge WebView2 Runtime..."; Flags: waituntilterminated; Check: NeedsWebView2
#endif
Filename: "{app}\GenealogyPro.exe"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

[Code]
function IsWebView2Installed(): Boolean;
var
  Pv: String;
begin
  Result :=
    (RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Pv)
      and (Pv <> '') and (Pv <> '0.0.0.0'))
    or (RegQueryStringValue(HKLM, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Pv)
      and (Pv <> '') and (Pv <> '0.0.0.0'))
    or (RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Pv)
      and (Pv <> '') and (Pv <> '0.0.0.0'));
end;

function NeedsWebView2(): Boolean;
begin
  Result := not IsWebView2Installed();
end;
