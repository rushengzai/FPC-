#include "version.iss"

#define MyAppName "FPC 工程自检工具（通用版）"
#define MyAppPublisher "FPCInspect"
#define MyAppExeName "FPCInspect.exe"
#define MyAppId "{{9E4B3D5F-8C2E-4F6B-8D3A-7E9C5B2F6A84}"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\FPCInspect_Generic
UsePreviousAppDir=yes
DefaultGroupName={#MyAppName}
UninstallDisplayIcon={app}\app.ico
OutputDir=..\dist\installer
OutputBaseFilename=FPC工程自检工具_通用版_安装_v{#MyAppVersion}
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2/ultra
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
SetupIconFile=..\assets\app.ico
CloseApplications=force
AppMutex=FPCInspectGenericMutex

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："

[InstallDelete]
Type: filesandordirs; Name: "{app}\ui\qml"; Check: UpgradingGenericInstall('ui\qml')
Type: filesandordirs; Name: "{app}\_internal\ui\qml"; Check: UpgradingGenericInstall('_internal\ui\qml')
Type: filesandordirs; Name: "{app}\_internal"; Check: UpgradingGenericInstall('_internal')
Type: filesandordirs; Name: "{app}\assets"; Check: UpgradingGenericInstall('assets')
Type: filesandordirs; Name: "{app}\PySide2"; Check: UpgradingGenericInstall('PySide2')
Type: files; Name: "{app}\version.json"; Check: UpgradingGenericInstall('version.json')
Type: files; Name: "{app}\mi_edition.json"; Check: UpgradingGenericInstall('mi_edition.json')

[Files]
Source: "..\dist\FPCInspect_Generic\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs restartreplace uninsrestartdelete
Source: "..\assets\app.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app.ico"; AppUserModelID: "FPCInspect.Generic"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app.ico"; AppUserModelID: "FPCInspect.Generic"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Description: "立即运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
const
  AutostartRunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  AutostartValueName = 'FPCInspectGeneric';
  GenericUninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{9E4B3D5F-8C2E-4F6B-8D3A-7E9C5B2F6A84}_is1';
  XytdUninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{8F3A2C4E-7B1D-4E5A-9C2F-6D8B4A1E5F73}_is1';
  InstallPathValue = 'Inno Setup: App Path';

var
  GenericUpgrade: Boolean;

function GetFileAttributesW(Path: String): LongWord;
  external 'GetFileAttributesW@kernel32.dll stdcall';

function ContainsPath(const Base, Path: String): Boolean;
var
  Prefix: String;
begin
  Prefix := AddBackslash(ExpandFileName(Base));
  Result := CompareText(Copy(AddBackslash(ExpandFileName(Path)), 1, Length(Prefix)), Prefix) = 0;
end;

function OverlapsPath(const Left, Right: String): Boolean;
begin
  Result := ContainsPath(Left, Right) or ContainsPath(Right, Left);
end;

function HasReparsePoint(Path: String): Boolean;
var
  Attr: LongWord;
  Parent: String;
begin
  Result := True;
  while Path <> '' do begin
    Attr := GetFileAttributesW(Path);
    if (Attr <> $FFFFFFFF) and ((Attr and $400) <> 0) then Exit;
    Parent := ExtractFileDir(Path);
    if Parent = Path then Break;
    Path := Parent;
  end;
  Result := False;
end;

function OverlapsXytdInstall(RootKey: Integer; const Dest: String): Boolean;
var
  Path: String;
begin
  Result := RegQueryStringValue(RootKey, XytdUninstallKey, InstallPathValue, Path)
    and (Path <> '') and OverlapsPath(Path, Dest);
end;

function IsSafeInstallDir(const Dest: String): Boolean;
begin
  Result := (Dest <> '') and not HasReparsePoint(Dest)
    and not OverlapsPath(ExpandConstant('{userappdata}\FPCInspect'), Dest)
    and not OverlapsPath(ExpandConstant('{localappdata}\FPCInspect'), Dest)
    and not OverlapsPath(ExpandConstant('{autopf}\FPCInspect'), Dest)
    and not OverlapsPath(ExpandConstant('{localappdata}\Programs\FPCInspect'), Dest)
    and not OverlapsXytdInstall(HKLM64, Dest)
    and not OverlapsXytdInstall(HKLM32, Dest)
    and not OverlapsXytdInstall(HKCU, Dest);
end;

function PreviousGenericDir(): String;
begin
  if not RegQueryStringValue(HKLM, GenericUninstallKey, InstallPathValue, Result) then
    Result := '';
end;

function UpgradingGenericInstall(RelPath: String): Boolean;
var
  Path: String;
begin
  Path := ExpandConstant('{app}\') + RelPath;
  Result := GenericUpgrade and not HasReparsePoint(Path);
  if (RelPath = '_internal') and DirExists(Path + '\mi_data') then
    Result := False;
end;

function PSString(const Value: String): String;
var
  I: Integer;
begin
  { 路径中的 PowerShell 字符按原字符传递。 }
  Result := '(-join [char[]]@(';
  for I := 1 to Length(Value) do begin
    if I > 1 then Result := Result + ',';
    Result := Result + IntToStr(Ord(Value[I]));
  end;
  Result := Result + '))';
end;

function StopRunningApp(const Dest, PreviousDir: String): Boolean;
var
  Params, Paths: String;
  Code, I: Integer;
begin
  Result := not CheckForMutexes('FPCInspectGenericMutex');
  if Result then Exit;
  if SuppressibleMsgBox('{#MyAppName}正在运行。请先保存正在编辑的单据。' + #13#10 +
       '是否关闭通用版并继续安装？', mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO)
       <> IDYES then Exit;

  Paths := '';
  if IsSafeInstallDir(Dest) then
    Paths := PSString(AddBackslash(Dest) + '{#MyAppExeName}');
  if IsSafeInstallDir(PreviousDir) then begin
    if Paths <> '' then Paths := Paths + ',';
    Paths := Paths + PSString(AddBackslash(PreviousDir) + '{#MyAppExeName}');
  end;
  if Paths = '' then Exit;

  Params := '-NoLogo -NoProfile -NonInteractive -Command "' +
    '$allowed=@(' + Paths + '); ' +
    'foreach ($p in [Diagnostics.Process]::GetProcessesByName(''FPCInspect'')) { ' +
      'try { $path=$p.MainModule.FileName } catch { continue }; ' +
      'if ($path -and ($allowed -contains $path)) { $p.Kill() } }"';
  if Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Params,
          '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Log(Format('关闭通用版进程的 PowerShell 退出码：%d', [Code]))
  else
    Log(Format('无法启动 Windows PowerShell：%d', [Code]));

  for I := 1 to 15 do begin
    if not CheckForMutexes('FPCInspectGenericMutex') then Break;
    Sleep(200);
  end;
  Result := not CheckForMutexes('FPCInspectGenericMutex');
  if not Result then
    SuppressibleMsgBox('请从托盘退出通用版后重试。', mbError, MB_OK, IDOK);
end;

function InitializeSetup(): Boolean;
var
  PreviousDir: String;
begin
  { Inno 在目标目录选定前先检查 AppMutex，此时只使用已登记的安装目录。 }
  PreviousDir := PreviousGenericDir();
  if PreviousDir <> '' then
    Result := StopRunningApp('', PreviousDir)
  else
    Result := True;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Dest, PreviousDir: String;
begin
  Dest := ExpandFileName(ExpandConstant('{app}'));
  PreviousDir := PreviousGenericDir();
  GenericUpgrade := (PreviousDir <> '') and
    (CompareText(AddBackslash(ExpandFileName(PreviousDir)), AddBackslash(Dest)) = 0);

  Result := '安装目录与专用版或用户数据目录重叠，或指向重解析点。请选择其他目录。';
  if not IsSafeInstallDir(Dest) then Exit;
  Result := '此目录已包含其他 FPCInspect 程序。请选择其他目录。';
  if not GenericUpgrade and FileExists(AddBackslash(Dest) + '{#MyAppExeName}') then Exit;
  Result := '请先退出通用版，再重试安装。';
  if StopRunningApp(Dest, PreviousDir) then Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usUninstall) and
     RegValueExists(HKCU, AutostartRunKey, AutostartValueName) then
    if not RegDeleteValue(HKCU, AutostartRunKey, AutostartValueName) then
      Log('无法删除通用版开机自启项。');
end;
