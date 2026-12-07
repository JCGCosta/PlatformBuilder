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
Type: files; Name: "{app}\progress.txt"
Type: files; Name: "{app}\done.txt"
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\runtime"

[Code]
var
  ProgressPage: TOutputProgressWizardPage;

{ The last non-empty line of a text, shortened to fit the wizard. }
function LastLine(const Text: String): String;
var
  I, Stop: Integer;
begin
  Stop := Length(Text);
  while (Stop > 0) and ((Text[Stop] = #10) or (Text[Stop] = #13) or (Text[Stop] = ' ')) do
    Stop := Stop - 1;
  I := Stop;
  while (I > 0) and (Text[I] <> #10) do
    I := I - 1;
  Result := Trim(Copy(Text, I + 1, Stop - I));
  if Length(Result) > 90 then
    Result := Copy(Result, 1, 87) + '...';
end;

{ Runs one stage of install.ps1 hidden and shows what it is doing: the script appends its progress (and pip's output) to
  progress.txt, which is polled here. A cmd wrapper writes OK or FAIL to done.txt when PowerShell ends, even if the script
  crashes before writing anything, so this can never wait forever. }
function RunStage(const Step, Caption: String; Percent: Integer): Boolean;
var
  ResultCode: Integer;
  Params, StatusFile, DoneFile, Script: String;
  Status, Outcome: AnsiString;
begin
  StatusFile := ExpandConstant('{app}\progress.txt');
  DoneFile := ExpandConstant('{app}\done.txt');
  DeleteFile(StatusFile);
  DeleteFile(DoneFile);
  ProgressPage.SetText(Caption, 'Starting... an internet connection is required and this can take a few minutes.');
  ProgressPage.SetProgress(Percent, 100);
  Script := '"powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\install.ps1') +
            '" -AppDir "' + ExpandConstant('{app}') + '" -Step ' + Step + ' -StatusFile "' + StatusFile + '"';
  Params := '/S /C "' + Script + ' && echo OK>"' + DoneFile + '" || echo FAIL>"' + DoneFile + '""';
  Result := False;
  if Exec(ExpandConstant('{cmd}'), Params, '', SW_HIDE, ewNoWait, ResultCode) then
  begin
    while not FileExists(DoneFile) do
    begin
      Sleep(200);
      if LoadStringFromFile(StatusFile, Status) and (LastLine(String(Status)) <> '') then
        ProgressPage.SetText(Caption, LastLine(String(Status)));
      ProgressPage.SetProgress(Percent, 100);  { also lets the wizard process its messages, so the text repaints }
    end;
    Sleep(100);
    LoadStringFromFile(StatusFile, Status);  { the final lines, such as an ERROR message }
    if LoadStringFromFile(DoneFile, Outcome) then
      Result := Pos('OK', String(Outcome)) = 1;
  end;
  if not Result then
  begin
    ProgressPage.Hide;
    MsgBox('The "' + Caption + '" step failed. The last message was:' + #13#10 + #13#10 +
           LastLine(String(Status)) + #13#10 + #13#10 + 'Details were written to:' + #13#10 +
           ExpandConstant('{app}\install.log'), mbError, MB_OK);
    ProgressPage.Show;
  end;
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
