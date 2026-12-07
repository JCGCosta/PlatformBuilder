; Inno Setup script: compile with ISCC.exe Installer\PlatformBuilder.iss  ->  dist\PlatformBuilder-Setup.exe
#define AppName "Platform Builder"
#ifndef AppVersion
  #define AppVersion "1.0.0"   ; overridden in CI with: ISCC /DAppVersion=1.2.3
#endif

[Setup]
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={localappdata}\PlatformBuilder
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=PlatformBuilder-Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
DisableProgramGroupPage=yes
WizardStyle=modern
DisableWelcomePage=no
WizardSizePercent=110,100
UninstallDisplayName={#AppName}
SetupIconFile=platform-builder-ico.ico
UninstallDisplayIcon={app}\platform-builder-ico.ico
; Optional branding: drop bitmaps in installer\ and uncomment
; WizardImageFile=wizard.bmp
; WizardSmallImageFile=wizard_small.bmp

[Files]
Source: "..\src\*"; DestDir: "{app}\src"; Excludes: "__pycache__,generated,testing_projects\*\generated"; Flags: recursesubdirs createallsubdirs
Source: "..\Engines\*"; DestDir: "{app}\Engines"; Excludes: "node_modules,__pycache__"; Flags: recursesubdirs createallsubdirs
Source: "..\requirements.txt"; DestDir: "{app}"
Source: "PlatformBuilder.bat"; DestDir: "{app}"
Source: "install.ps1"; DestDir: "{app}"
Source: "platform-builder-ico.ico"; DestDir: "{app}"

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\PlatformBuilder.bat"; WorkingDir: "{app}\src"; IconFilename: "{app}\platform-builder-ico.ico"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\PlatformBuilder.bat"; WorkingDir: "{app}\src"; IconFilename: "{app}\platform-builder-ico.ico"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[Run]
Filename: "{app}\PlatformBuilder.bat"; Description: "Launch {#AppName}"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\runtime"

[Code]
var
  ProgressPage: TOutputProgressWizardPage;

function RunStage(const Step, Caption: String; Percent: Integer): Boolean;
var
  ResultCode: Integer;
  Params: String;
begin
  ProgressPage.SetText(Caption, 'This can take a few minutes; an internet connection is required.');
  ProgressPage.SetProgress(Percent, 100);
  Params := '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\install.ps1') +
            '" -AppDir "' + ExpandConstant('{app}') + '" -Step ' + Step;
  Result := Exec('powershell.exe', Params, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
  if not Result then
    MsgBox('The "' + Caption + '" step failed. Details were written to:' + #13#10 +
           ExpandConstant('{app}\install.log'), mbError, MB_OK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    ProgressPage := CreateOutputProgressPage('Setting up dependencies', 'Preparing the runtime environment');
    ProgressPage.Show;
    try
      if RunStage('vcredist', 'Checking / installing Visual C++ runtime...', 5) and
         RunStage('python', 'Checking / installing Python...', 20) and
         RunStage('node',   'Checking / installing Node.js...', 35) and
         RunStage('venv',   'Creating environment and installing packages...', 50) then
        ProgressPage.SetProgress(100, 100)
      else
        Abort;
    finally
      ProgressPage.Hide;
    end;
  end;
end;
