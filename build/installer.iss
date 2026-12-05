; 鑫盈通达 FPC 工程自检工具 安装脚本
;
; 版本号唯一来源：build/version.py 的 VERSION。
; build/build.py 读取后生成 build/version.iss，本脚本通过 #include 引入；
; 发版只改 build/version.py，不要在这里手写版本号。
#include "version.iss"

#define MyAppName "鑫盈通达 FPC 工程自检工具"
#define MyAppPublisher "鑫盈通达"
#define MyAppExeName "FPCInspect.exe"
#define MyAppId "{{8F3A2C4E-7B1D-4E5A-9C2F-6D8B4A1E5F73}"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\FPCInspect
UsePreviousAppDir=yes
UsePreviousTasks=yes
DefaultGroupName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
OutputDir=..\dist\installer
OutputBaseFilename=FPC工程自检工具_安装_v{#MyAppVersion}
Compression=lzma2/ultra
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
DisableProgramGroupPage=yes
SetupIconFile=..\assets\app.ico
; force：旧进程（含托盘常驻）直接结束，避免文件被占用导致安装中断。
CloseApplications=force
AppMutex=FPCInspectMutex

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："

[InstallDelete]
; 覆盖升级时先清理旧版 QML 目录，避免已删除的旧视图/组件残留在安装目录。
Type: filesandordirs; Name: "{app}\ui\qml"; Check: UpgradingMachineInstall('ui\qml')
Type: filesandordirs; Name: "{app}\_internal\ui\qml"; Check: UpgradingMachineInstall('_internal\ui\qml')
Type: filesandordirs; Name: "{app}\_internal"; Check: UpgradingMachineInstall('_internal')
Type: filesandordirs; Name: "{app}\assets"; Check: UpgradingMachineInstall('assets')
Type: filesandordirs; Name: "{app}\PySide2"; Check: UpgradingMachineInstall('PySide2')
Type: files; Name: "{app}\version.json"; Check: UpgradingMachineInstall('version.json')

[Files]
; restartreplace / uninsrestartdelete：文件被旧进程或杀软锁定时登记「重启后替换/删除」，
; 安装流程不再因 MoveFile 错误 5 中断；重启一次完成升级。
Source: "..\dist\FPCInspect\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs restartreplace uninsrestartdelete
Source: "..\assets\app.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app.ico"; Tasks: desktopicon

[Run]
Filename: "{sys}\ie4uinit.exe"; Parameters: "-show"; Flags: runhidden skipifdoesntexist
Filename: "{app}\{#MyAppExeName}"; Description: "立即运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
{ 开机自启项由程序写入 HKCU\Software\Microsoft\Windows\CurrentVersion\Run
  （见 QML 入口共用的 ui/autostart.py）。卸载时在这里删除，
  否则会残留一个指向已删除 exe 的启动项。
  Inno 的 [UninstallDelete] 只能删文件和目录，删注册表值必须用 [Code]。 }
const
  AutostartRunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  AutostartValueName = 'FPCInspect';
  OldUninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{8F3A2C4E-7B1D-4E5A-9C2F-6D8B4A1E5F73}_is1';

var
  HadAutostartBeforeUpgrade, MachineUpgrade, UserMigrationDone: Boolean;

function GetFileAttributesW(Path: String): LongWord;
  external 'GetFileAttributesW@kernel32.dll stdcall';

function UpgradingMachineInstall(RelPath: String): Boolean;
var
  Path, Parent: String;
  Attr: LongWord;
begin
  Result := False;
  if not MachineUpgrade then Exit;
  Path := AddBackslash(ExpandConstant('{app}')) + RelPath;
  if (RelPath = '_internal') and DirExists(Path + '\mi_data') then Exit;
  repeat
    Attr := GetFileAttributesW(Path);
    if (Attr = $FFFFFFFF) or ((Attr and $400) <> 0) then Exit;
    Parent := ExtractFileDir(Path);
    if Parent = Path then Break;
    Path := Parent;
  until Path = '';
  Result := True;
end;

function PSString(const Value: String): String;
var
  I: Integer;
begin
  { 将路径作为 UTF-16 数据传递，目录名中的引号、空格或 PowerShell 字符不参与解析。 }
  Result := '(-join [char[]]@(';
  for I := 1 to Length(Value) do begin
    if I > 1 then Result := Result + ',';
    Result := Result + IntToStr(Ord(Value[I]));
  end;
  Result := Result + '))';
end;

{ 原用户进程自己解析 HKCU 和用户目录。管理员进程只接收退出码，不接收可执行路径。 }
function RunAsDesktopUser(const Body: String): Integer;
var
  Params: String;
  Code: Integer;
begin
  Params := '-NoLogo -NoProfile -NonInteractive -Command "' +
    '$ErrorActionPreference=''Stop''; try { ' +
    '$id=[Security.Principal.WindowsIdentity]::GetCurrent(); ' +
    '$who=New-Object Security.Principal.WindowsPrincipal($id); ' +
    '$elevated=$who.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator); ' +
    'if ($elevated) { ' +
      '$session=[Diagnostics.Process]::GetCurrentProcess().SessionId; ' +
      '$shells=@(Get-WmiObject Win32_Process -Filter (''Name='' + [char]39 + ''explorer.exe'' + [char]39 + '' AND SessionId='' + $session)); ' +
      'if (!$shells.Count) {exit 40}; foreach ($sh in $shells) { ' +
        'if ($sh.GetOwnerSid().Sid -ne $id.User.Value) {exit 40} } }; ' +
    '$hkcu=[Microsoft.Win32.Registry]::CurrentUser; ' +
    '$run=' + PSString(AutostartRunKey) + '; $name=' + PSString(AutostartValueName) + '; ' +
    Body + '; exit 0 } catch {exit 41}"';
  Result := -1;
  if ExecAsOriginalUser(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Params,
       ExpandConstant('{sys}'), SW_HIDE, ewWaitUntilTerminated, Code) then Result := Code;
  Log(Format('原用户操作退出码：%d', [Result]));
end;

function StopRunningApp(): Boolean;
var
  I: Integer;
begin
  Result := not CheckForMutexes('FPCInspectMutex');
  if Result then Exit;
  if SuppressibleMsgBox('FPC 工程自检工具仍在运行。请先保存正在编辑的 MI 单据。' + #13#10 +
       '已保存并允许关闭程序？选择“否”可退出安装或稍后重试。',
       mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) <> IDYES then Exit;
  RunAsDesktopUser(
    '$me=[Diagnostics.Process]::GetCurrentProcess(); ' +
    'foreach ($p in [Diagnostics.Process]::GetProcessesByName(''FPCInspect'')) { ' +
    'if ($p.SessionId -eq $me.SessionId) { $p.Kill() } }');
  for I := 1 to 10 do begin
    if not CheckForMutexes('FPCInspectMutex') then Break;
    Sleep(200);
  end;
  Sleep(300);
  Result := not CheckForMutexes('FPCInspectMutex');
  if not Result then
    SuppressibleMsgBox('程序仍在运行。请从托盘退出 FPC 工程自检工具后再安装。', mbError, MB_OK, IDOK);
end;

function InitializeSetup(): Boolean;
begin
  Result := StopRunningApp();
end;

function UninstallLegacyPerUserInstall(): Integer;
begin
  Result := RunAsDesktopUser(
    '$dest=' + PSString(ExpandConstant('{app}')) + '; $sub=' + PSString(OldUninstallKey) + '; ' +
    'foreach ($base in ''ApplicationData'',''LocalApplicationData'') { ' +
      '$data=[IO.Path]::Combine([Environment]::GetFolderPath($base),''FPCInspect''); ' +
      'if ($dest -ieq $data -or $dest.StartsWith($data+''\'',[StringComparison]::OrdinalIgnoreCase)) {exit 46} }; ' +
    '$dir=[IO.Path]::Combine([Environment]::GetFolderPath(''LocalApplicationData''),''Programs\FPCInspect''); ' +
    '$key=$hkcu.OpenSubKey($sub); $registered=$null -ne $key; ' +
    'if ($elevated) { ' +
      'if ($registered -or [IO.File]::Exists([IO.Path]::Combine($dir,''FPCInspect.exe''))) {exit 45}; exit 0 }; ' +
    'if ([IO.Directory]::Exists($dir)) { ' +
      '$node=New-Object IO.DirectoryInfo($dir); while ($node) { ' +
        'if ($node.Attributes -band [IO.FileAttributes]::ReparsePoint) {exit 44}; $node=$node.Parent } }; ' +
    'if ($registered) { ' +
      '$path=[string]$key.GetValue(''Inno Setup: App Path''); ' +
      '$cmd=[string]$key.GetValue(''UninstallString''); ' +
      'if (!$cmd) {$cmd=[string]$key.GetValue(''QuietUninstallString'')}; $key.Close(); ' +
      'if (!$path -or !$cmd) {exit 42}; ' +
      '$exe=$cmd.Trim(); if ($exe[0] -eq [char]34) { ' +
        '$end=$exe.IndexOf([char]34,1); if ($end -lt 2) {exit 42}; $exe=$exe.Substring(1,$end-1) }; ' +
      'if (![IO.Path]::IsPathRooted($exe) -or [IO.Path]::GetFileName($exe) -notmatch ''^unins[0-9]+\.exe$'' ' +
        '-or [IO.Path]::GetDirectoryName($exe) -ine $path.TrimEnd([char]92)) {exit 42}; ' +
      'if ([IO.File]::Exists($exe)) { ' +
        '$info=New-Object Diagnostics.ProcessStartInfo; $info.FileName=$exe; ' +
        '$info.Arguments=''/VERYSILENT /NORESTART /SUPPRESSMSGBOXES''; $info.UseShellExecute=$false; ' +
        '$p=[Diagnostics.Process]::Start($info); $p.WaitForExit(); ' +
        'if ($p.ExitCode -ne 0 -or $hkcu.OpenSubKey($sub)) {exit 43} ' +
      '} elseif ($path.TrimEnd([char]92) -ine $dir -and [IO.File]::Exists([IO.Path]::Combine($path,''FPCInspect.exe''))) {exit 44} ' +
    '}; ' +
    'if ([IO.Directory]::Exists($dir) -and $dir -ine $dest) { ' +
      'if ([IO.File]::Exists([IO.Path]::Combine($dir,''FPCInspect.exe''))) { ' +
        'if (!$registered) {exit 44}; ' +
        '[IO.File]::Delete([IO.Path]::Combine($dir,''FPCInspect.exe'')) ' +
      '}; ' +
      'if ($registered) { ' +
        'function RemovePackageTree($folder) { ' +
          '$node=New-Object IO.DirectoryInfo($folder); ' +
          'if ($node.Attributes -band [IO.FileAttributes]::ReparsePoint) {exit 44}; ' +
          'foreach ($child in $node.GetFileSystemInfos()) { ' +
            'if ($child.Attributes -band [IO.FileAttributes]::ReparsePoint) {exit 44}; ' +
            'if ($child -is [IO.DirectoryInfo]) {RemovePackageTree $child.FullName} else {$child.Delete()} }; ' +
          '$node.Delete() }; ' +
        'foreach ($rel in ''ui\qml'',''_internal'',''assets'',''PySide2'') { ' +
          '$folder=[IO.Path]::Combine($dir,$rel); ' +
          'if ($rel -eq ''ui\qml'' -and [IO.Directory]::Exists([IO.Path]::Combine($dir,''ui'')) -and ' +
            '([IO.File]::GetAttributes([IO.Path]::Combine($dir,''ui'')) -band [IO.FileAttributes]::ReparsePoint)) {exit 44}; ' +
          'if ($rel -eq ''_internal'' -and [IO.Directory]::Exists([IO.Path]::Combine($folder,''mi_data''))) {continue}; ' +
          'if ([IO.Directory]::Exists($folder)) {RemovePackageTree $folder} }; ' +
        'foreach ($file in [IO.Directory]::GetFiles($dir)) { ' +
          'if ([IO.Path]::GetFileName($file) -match ''^(version\.json|app\.ico|base_library\.zip|.+\.(dll|pyd))$'') { ' +
            '[IO.File]::Delete($file) } } }; ' +
      'if (!([IO.Directory]::GetFileSystemEntries($dir)).Length) { [IO.Directory]::Delete($dir) } ' +
    '}; ' +
    'if ($registered -and $hkcu.OpenSubKey($sub)) { $hkcu.DeleteSubKeyTree($sub) }; ' +
    'foreach ($folder in ''DesktopDirectory'',''Programs'') { ' +
      '$lnk=[IO.Path]::Combine([Environment]::GetFolderPath($folder),''{#MyAppName}.lnk''); ' +
      'if ([IO.File]::Exists($lnk)) { [IO.File]::Delete($lnk) } }');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
  PreviousDir: String;
begin
  Result := '请先保存并退出 FPC 工程自检工具，再重试安装。';
  if not StopRunningApp() then Exit;
  MachineUpgrade := RegQueryStringValue(HKLM, OldUninstallKey, 'Inno Setup: App Path', PreviousDir)
    and (CompareText(RemoveBackslashUnlessRoot(PreviousDir), ExpandConstant('{app}')) = 0);
  if not UserMigrationDone then begin
    Code := RunAsDesktopUser('$k=$hkcu.OpenSubKey($run); if ($k -and $null -ne $k.GetValue($name)) {exit 10}');
    if (Code <> 0) and (Code <> 10) then begin
      Result := '无法确认原登录用户。请用原用户双击安装包，让安装器请求提权。';
      Exit;
    end;
    HadAutostartBeforeUpgrade := HadAutostartBeforeUpgrade or (Code = 10);
    Code := UninstallLegacyPerUserInstall();
    if Code <> 0 then begin
      Result := Format('旧用户级安装未能安全迁移（%d）。请用原用户检查或修复旧安装后重试。', [Code]);
      Exit;
    end;
    UserMigrationDone := True;
  end;
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Condition: String;
begin
  if CurStep <> ssPostInstall then Exit;
  Condition := '$k -and $null -ne $k.GetValue($name)';
  if HadAutostartBeforeUpgrade then Condition := '$true';
  if RunAsDesktopUser('$k=$hkcu.OpenSubKey($run); if (' + Condition + ') { ' +
      '$k=$hkcu.CreateSubKey($run); $k.SetValue($name,[char]34+' +
      PSString(ExpandConstant('{app}\{#MyAppExeName}')) + '+[char]34+'' --background''); $k.Close() }') <> 0 then
    RaiseException('新版已复制，原登录用户的开机自启更新失败。请在程序设置中确认开机自启。');
end;

procedure RemoveAutostartEntry();
var
  Ignored: Boolean;
begin
  { 值本来就不存在时返回 False，属正常情况，忽略结果。 }
  Ignored := RegDeleteValue(HKCU, AutostartRunKey, AutostartValueName);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    RemoveAutostartEntry();
end;
