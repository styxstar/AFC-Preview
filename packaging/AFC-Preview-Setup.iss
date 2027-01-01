[Setup]
AppId={{E4908597-9E91-5590-9901-6725C609EF19}
AppName=AFC Preview
AppVersion=2.0.0-alpha.52
AppVerName=AFC Preview Alpha 52
AppPublisher=AFC Preview
AppPublisherURL=https://github.com/styxstar/AFC-Preview
AppSupportURL=https://github.com/styxstar/AFC-Preview
DefaultDirName={localappdata}\Programs\AFC-Preview
DefaultGroupName=AFC Preview
DisableDirPage=no
DisableProgramGroupPage=yes
UsePreviousAppDir=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
MinVersion=10.0
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
OutputDir=setup-out
OutputBaseFilename=AFC-Preview-2.0.0-alpha.52-Setup
VersionInfoVersion=2.0.0.52
AppMutex=Local\AFC2AlphaSupervisor,Local\AFC2AlphaFlightComputerA,Local\AFC2AlphaFlightComputerB,Local\AFC2AlphaFlightComputer
SetupMutex=Local\AFC2Setup
CloseApplications=no
RestartApplications=no
ExtraDiskSpaceRequired=8589934592
UninstallDisplayName=AFC Preview Alpha 52
SetupIconFile=AFC-Desktop-0.1.0.ico
UninstallDisplayIcon={app}\AFC-Desktop-0.1.0.ico
SetupLogging=yes

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "Desktop-Verknüpfung erstellen"

[Files]
Source: "alpha\AFC2Packages.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2SubMode.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2Survey.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2SurveyGate.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2SurveyFlight.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2SurveyCoordinator.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2SurveyStats.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2SurveyPanel.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2VSSRuntime.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2SurveyDeadline.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2Portable.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2Registry.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2Config.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2ConfigView.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2Web.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2Diagnostics.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\EDAPWebMirror.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\EDAPWebDesktop.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\EDAPDiagnosticFiles.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2NativeUI.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2UiBridge.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2Observation.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2OSD.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2SRS.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2RecoveryPolicy.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2ArrivalRecovery.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2TimerView.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2Upgrade.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\EDAPFlightStats.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2-Upgrade.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "AFC-Desktop-0.1.0.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFCAlphaSupervisor.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFCAlphaChild.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2Control.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2Logs.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\EDAPProgramSettings.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\directinput.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\EDAPUpdater.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC2SetupPrepare.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\Start-AFC-2.0-Alpha.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\AFC-2.0-Alpha-README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\payload\AFC-update.zip"; DestDir: "{app}\payload"; Flags: ignoreversion
Source: "alpha\payload\AFC-update.zip.sha256"; DestDir: "{app}\payload"; Flags: ignoreversion
#ifdef SmokeSetup
Source: "alpha\Install-AFC2-Smoke.ps1"; DestDir: "{app}"; DestName: "Install-AFC2-Runtime.ps1"; Flags: ignoreversion; AfterInstall: InstallRuntime
#else
Source: "alpha\Install-AFC2-Runtime.ps1"; DestDir: "{app}"; Flags: ignoreversion; AfterInstall: InstallRuntime
#endif

Source: "alpha\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\PREVIEW-PROVENANCE.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "alpha\licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\AFC Preview"; Filename: "{app}\venv\Scripts\pythonw.exe"; Parameters: """{app}\AFC2Portable.py"" --launch"; WorkingDir: "{app}"; IconFilename: "{app}\AFC-Desktop-0.1.0.ico"
Name: "{group}\AFC Preview deinstallieren"; Filename: "{uninstallexe}"
Name: "{userdesktop}\AFC Preview"; Filename: "{app}\venv\Scripts\pythonw.exe"; Parameters: """{app}\AFC2Portable.py"" --launch"; WorkingDir: "{app}"; IconFilename: "{app}\AFC-Desktop-0.1.0.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\venv\Scripts\pythonw.exe"; Parameters: """{app}\AFC2Portable.py"" --launch"; WorkingDir: "{app}"; Description: "AFC Preview starten"; Flags: nowait postinstall skipifsilent unchecked

[UninstallDelete]
Type: files; Name: "{app}\AFC2-Install-OK"
Type: filesandordirs; Name: "{app}\venv"

[Code]
var
  ImportPage: TWizardPage;
  SourceEdit: TNewEdit;
  PythonPage: TInputOptionWizardPage;

function GetFileAttributesW(lpFileName: String): LongWord;
  external 'GetFileAttributesW@kernel32.dll stdcall';

procedure BrowseSource(Sender: TObject);
var
  Selected: String;
begin
  Selected := SourceEdit.Text;
  if BrowseForFolder('Bisherige AFC-Installation auswählen', Selected, False) then
    SourceEdit.Text := Selected;
end;

procedure InitializeWizard;
var
  Info: TNewStaticText;
  Browse: TNewButton;
begin
  ImportPage := CreateCustomPage(wpSelectDir, 'Einstellungen übernehmen',
    'Optional: Einstellungen und Lerndaten aus AFC 0.1.x kopieren.');
  Info := TNewStaticText.Create(ImportPage);
  Info.Parent := ImportPage.Surface;
  Info.Caption := 'Bisherigen AFC-Installationsordner auswählen oder leer lassen.';
  Info.Left := 0;
  Info.Top := 0;
  Info.Width := ImportPage.SurfaceWidth;
  SourceEdit := TNewEdit.Create(ImportPage);
  SourceEdit.Parent := ImportPage.Surface;
  SourceEdit.Left := 0;
  SourceEdit.Top := ScaleY(30);
  SourceEdit.Width := ImportPage.SurfaceWidth - ScaleX(92);
  Browse := TNewButton.Create(ImportPage);
  Browse.Parent := ImportPage.Surface;
  Browse.Caption := 'Durchsuchen';
  Browse.Left := SourceEdit.Width + ScaleX(6);
  Browse.Top := SourceEdit.Top - ScaleY(2);
  Browse.Width := ScaleX(86);
  Browse.OnClick := @BrowseSource;
  Info := TNewStaticText.Create(ImportPage);
  Info.Parent := ImportPage.Surface;
  Info.Caption := 'Das Original bleibt unverändert. AFC 0.1.x vor der Installation beenden. Elite Dangerous kann geöffnet bleiben.';
  Info.AutoSize := False;
  Info.WordWrap := True;
  Info.Left := 0;
  Info.Top := ScaleY(65);
  Info.Width := ImportPage.SurfaceWidth;
  Info.Height := ScaleY(65);
  PythonPage := CreateInputOptionPage(ImportPage.ID, 'Python-Umgebung',
    'Voraussetzungen für die Flugsoftware', 'Die Bibliotheken werden in einer eigenen Python-Umgebung installiert. Internetzugang ist erforderlich. Vorhandenes Python wird weiterverwendet.', False, False);
  PythonPage.Add('Fehlendes Python 3.11 (64 Bit) bei Bedarf über winget installieren');
  PythonPage.Values[0] := True;
end;

function DirectoryHasEntries(const Dir: String): Boolean;
var
  R: TFindRec;
begin
  Result := False;
  if FindFirst(AddBackslash(Dir) + '*', R) then begin
    try
      repeat
        if (R.Name <> '.') and (R.Name <> '..') then begin
          Result := True;
          Break;
        end;
      until not FindNext(R);
    finally
      FindClose(R);
    end;
  end;
end;

function HasReparseAncestor(Dir: String): Boolean;
var
  P: String;
  A: LongWord;
begin
  Result := False;
  repeat
    A := GetFileAttributesW(Dir);
    if (A <> $FFFFFFFF) and ((A and $400) <> 0) then begin
      Result := True;
      Exit;
    end;
    P := ExtractFileDir(Dir);
    if (P = '') or (P = Dir) then Break;
    Dir := P;
  until False;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Dir, Src: String;
begin
  Result := '';
  Dir := RemoveBackslashUnlessRoot(ExpandConstant('{app}'));
  Src := RemoveBackslashUnlessRoot(Trim(SourceEdit.Text));
  if (Length(Dir) <= 3) or (Copy(Dir, 1, 2) = '\\') then
    Result := 'Bitte einen separaten lokalen Installationsordner auswählen.'
  else if HasReparseAncestor(Dir) then
    Result := 'Bitte einen echten lokalen Ordner ohne Verzeichnisverknüpfungen auswählen.'
  else if FileExists(Dir) or DirectoryHasEntries(Dir) then
    Result := 'Der Zielordner muss leer sein. Bestehende AFC-Installationen werden nicht überschrieben.'
  else if (Src <> '') and
    (not FileExists(AddBackslash(Src)+'EDAPGui.py') or not DirExists(AddBackslash(Src)+'configs')) then
    Result := 'Der gewählte alte AFC-Ordner ist ungültig. Bitte korrigieren oder leer lassen.';
end;

procedure InstallRuntime;
var
  Params, Root: String;
  Code: Integer;
begin
  Root := ExpandConstant('{app}');
  WizardForm.StatusLabel.Caption := 'Python, Flugcomputer A/B und Bibliotheken einrichten ...';
  Params := '-NoProfile -ExecutionPolicy Bypass -File "'+Root+'\Install-AFC2-Runtime.ps1" -Root "'+Root+'"';
  if Trim(SourceEdit.Text) <> '' then
    Params := Params + ' -ConfigSource "'+Trim(SourceEdit.Text)+'"';
  if PythonPage.Values[0] then Params := Params + ' -InstallPython';
#ifdef SmokeSetup
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Params, Root, SW_HIDE, ewWaitUntilTerminated, Code) then
#else
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Params, Root, SW_SHOWNORMAL, ewWaitUntilTerminated, Code) then
#endif
    RaiseException('Python-Einrichtung konnte nicht gestartet werden.');
  if (Code <> 0) or not FileExists(Root+'\AFC2-Install-OK') then
    RaiseException('Installation fehlgeschlagen. Siehe AFC2-install.log im Zielordner. Die alte AFC-Installation bleibt unverändert.');
end;
