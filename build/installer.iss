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

type
  TProcessHandles = record
    Process, Thread: THandle;
    ProcessId, ThreadId: DWORD;
  end;
  TSidLabel = record
    Sid, Attributes: NativeUInt;
  end;
  TStartupBuffer = record
    Size: DWORD;
    Fields: array[0..24] of DWORD;
  end;

function ShellWindow(): HWND; external 'GetShellWindow@user32.dll stdcall';
function WindowProcess(Window: HWND; var Pid: DWORD): DWORD; external 'GetWindowThreadProcessId@user32.dll stdcall';
function OpenProcess(Access: DWORD; Inherit: BOOL; Pid: DWORD): THandle; external 'OpenProcess@kernel32.dll stdcall';
function CurrentProcess(): THandle; external 'GetCurrentProcess@kernel32.dll stdcall';
function CurrentPid(): DWORD; external 'GetCurrentProcessId@kernel32.dll stdcall';
function ProcessIdToSessionId(Pid: DWORD; var Session: DWORD): BOOL; external 'ProcessIdToSessionId@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): BOOL; external 'CloseHandle@kernel32.dll stdcall';
function OpenProcessToken(Process: THandle; Access: DWORD; var Token: THandle): BOOL; external 'OpenProcessToken@advapi32.dll stdcall';
function GetTokenInformation(Token: THandle; Kind: DWORD; Buffer: NativeUInt; Size: DWORD; var Needed: DWORD): BOOL; external 'GetTokenInformation@advapi32.dll stdcall';
function LocalAlloc(Flags: UINT; Bytes: NativeUInt): NativeUInt; external 'LocalAlloc@kernel32.dll stdcall';
function LocalFree(Buffer: NativeUInt): NativeUInt; external 'LocalFree@kernel32.dll stdcall';
procedure ReadPointer(var Value: NativeUInt; Source, Size: NativeUInt); external 'RtlMoveMemory@kernel32.dll stdcall';
procedure ReadDword(var Value: DWORD; Source, Size: NativeUInt); external 'RtlMoveMemory@kernel32.dll stdcall';
function EqualSid(Left, Right: NativeUInt): BOOL; external 'EqualSid@advapi32.dll stdcall';
function GetSidSubAuthority(Sid: NativeUInt; Index: DWORD): NativeUInt; external 'GetSidSubAuthority@advapi32.dll stdcall';

function TokenInfoBuffer(Token: THandle; Kind: DWORD): NativeUInt;
var
  Needed: DWORD;
begin
  Result := 0;
  Needed := 0;
  GetTokenInformation(Token, Kind, 0, 0, Needed);
  if Needed = 0 then Exit;
  Result := LocalAlloc(0, Needed);
  if Result <> 0 then
    if not GetTokenInformation(Token, Kind, Result, Needed, Needed) then begin
      LocalFree(Result);
      Result := 0;
    end;
end;

{ TOKEN_USER 内的 SID 引用原缓冲区，两个缓冲区须一直保留到 EqualSid 完成。 }
function TokenUserBuffer(Process: THandle): NativeUInt;
var
  Token: THandle;
begin
  Result := 0;
  if not OpenProcessToken(Process, $0008, Token) then Exit;
  try
    Result := TokenInfoBuffer(Token, 1);
  finally
    CloseHandle(Token);
  end;
end;

function DesktopAccountStatus(): Integer;
var
  Pid: DWORD;
  Shell: THandle;
  Left, Right, LeftSid, RightSid: NativeUInt;
begin
  Result := 41;
  if WindowProcess(ShellWindow(), Pid) = 0 then Exit;
  Shell := OpenProcess($1000, False, Pid); { PROCESS_QUERY_LIMITED_INFORMATION }
  if Shell = 0 then Exit;
  try
    Left := TokenUserBuffer(CurrentProcess());
    Right := TokenUserBuffer(Shell);
    try
      if (Left = 0) or (Right = 0) then Exit;
      ReadPointer(LeftSid, Left, SizeOf(LeftSid));
      ReadPointer(RightSid, Right, SizeOf(RightSid));
      if EqualSid(LeftSid, RightSid) then Result := 0 else Result := 40;
    finally
      LocalFree(Left);
      LocalFree(Right);
    end;
  finally
    CloseHandle(Shell);
  end;
end;

function AccountError(Code: Integer): String;
begin
  if Code = 40 then
    Result := '安装账户与桌面登录账户不同（40）。请用原用户双击安装包，让安装器请求提权。'
  else
    Result := '无法读取桌面登录账户，请在已登录的 Windows 桌面中运行安装包。';
end;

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

function CreateRestrictedToken(Source: THandle; Flags, DisableCount: DWORD; var DisableGroup: TSidLabel;
  DeleteCount: DWORD; DeletePrivileges: NativeUInt; RestrictCount: DWORD; RestrictSids: NativeUInt;
  var Token: THandle): BOOL; external 'CreateRestrictedToken@advapi32.dll stdcall';
function ConvertStringSidToSid(Sid: String; var Buffer: NativeUInt): BOOL; external 'ConvertStringSidToSidW@advapi32.dll stdcall';
function GetLengthSid(Sid: NativeUInt): DWORD; external 'GetLengthSid@advapi32.dll stdcall';
function SetTokenLabel(Token: THandle; Kind: DWORD; var LabelInfo: TSidLabel; Bytes: DWORD): BOOL; external 'SetTokenInformation@advapi32.dll stdcall';
function CreateProcessAsUser(Token: THandle; App, Cmd: String; ProcessAttr, ThreadAttr: NativeUInt;
  Inherit: BOOL; Flags: DWORD; Env: NativeUInt; Dir: String; var Startup: TStartupBuffer;
  var Handles: TProcessHandles): BOOL; external 'CreateProcessAsUserW@advapi32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: DWORD): DWORD; external 'WaitForSingleObject@kernel32.dll stdcall';
function GetExitCodeProcess(Handle: THandle; var Code: DWORD): BOOL; external 'GetExitCodeProcess@kernel32.dll stdcall';

function LimitIntegrityToMedium(Token: THandle): Boolean;
var
  Info, Sid: NativeUInt;
  Rid: DWORD;
  LabelInfo: TSidLabel;
begin
  Result := False;
  Info := TokenInfoBuffer(Token, 25); { TokenIntegrityLevel }
  if Info = 0 then Exit;
  try
    ReadPointer(Sid, Info, SizeOf(Sid));
    ReadDword(Rid, GetSidSubAuthority(Sid, 0), SizeOf(Rid));
  finally
    LocalFree(Info);
  end;
  if Rid <= $2000 then begin
    Result := True;
    Exit;
  end;
  if not ConvertStringSidToSid('S-1-16-8192', LabelInfo.Sid) then Exit;
  try
    LabelInfo.Attributes := $20; { SE_GROUP_INTEGRITY }
    Result := SetTokenLabel(Token, 25, LabelInfo, SizeOf(LabelInfo) + GetLengthSid(LabelInfo.Sid));
  finally
    LocalFree(LabelInfo.Sid);
  end;
end;

{ 禁用管理员组和额外特权，不添加限制 SID，以保留用户本人的 TEMP、HKCU 和程序目录访问权。 }
function FilterDesktopToken(var Token: THandle): Boolean;
var
  Source: THandle;
  AdminGroup: TSidLabel;
begin
  Result := False;
  { 新令牌句柄继承访问掩码，降低完整性及创建进程也需要 ADJUST_DEFAULT 和 ASSIGN_PRIMARY。 }
  if not OpenProcessToken(CurrentProcess(), $008B, Source) then Exit;
  try
    if not ConvertStringSidToSid('S-1-5-32-544', AdminGroup.Sid) then Exit;
    try
      AdminGroup.Attributes := 0;
      Result := CreateRestrictedToken(Source, 1, 1, AdminGroup, 0, 0, 0, 0, Token); { DISABLE_MAX_PRIVILEGE }
    finally
      LocalFree(AdminGroup.Sid);
    end;
  finally
    CloseHandle(Source);
  end;
end;

function RunFiltered(const App, Params: String): Integer;
var
  Token: THandle;
  Handles: TProcessHandles;
  Startup: TStartupBuffer;
  Code: DWORD;
begin
  Result := 41;
  if not FilterDesktopToken(Token) then Exit;
  try
    if not LimitIntegrityToMedium(Token) then Exit;
    if SizeOf(Token) = 4 then Startup.Size := 68 else Startup.Size := 104;
    if not CreateProcessAsUser(Token, App, '"' + App + '" ' + Params, 0, 0, False,
         $08000000, 0, ExpandConstant('{sys}'), Startup, Handles) then Exit;
    CloseHandle(Handles.Thread);
    try
      if WaitForSingleObject(Handles.Process, $FFFFFFFF) = 0 then
        if GetExitCodeProcess(Handles.Process, Code) then Result := Integer(Code);
    finally
      CloseHandle(Handles.Process);
    end;
  finally
    CloseHandle(Token);
  end;
end;

function RunAsDesktopUser(const Body: String): Integer;
var
  Params, App: String;
  Code: Integer;
begin
  App := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
  Params := '-NoLogo -NoProfile -NonInteractive -Command "' +
    '$ErrorActionPreference=''Stop''; try { ' +
    '$id=[Security.Principal.WindowsIdentity]::GetCurrent(); ' +
    '$who=New-Object Security.Principal.WindowsPrincipal($id); ' +
    'if ($who.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {exit 47}; ' +
    '$hkcu=[Microsoft.Win32.Registry]::CurrentUser; ' +
    '$run=' + PSString(AutostartRunKey) + '; $name=' + PSString(AutostartValueName) + '; ' +
    Body + '; exit 0 } catch {exit 41}"';
  Result := 41;
  if ExecAsOriginalUser(App, Params, ExpandConstant('{sys}'), SW_HIDE, ewWaitUntilTerminated, Code) then begin
    Result := Code;
    { UAC 没有提供普通令牌时，首个进程在读取 HKCU 之前即返回 47。 }
    if Code = 47 then Result := RunFiltered(App, Params);
  end;
  Log(Format('原用户操作退出码：%d', [Result]));
end;

function WaitForAppExit(Attempts: Integer): Boolean;
var
  I: Integer;
begin
  for I := 1 to Attempts do begin
    if not CheckForMutexes('FPCInspectMutex') then Break;
    Sleep(200);
  end;
  Result := not CheckForMutexes('FPCInspectMutex');
end;

function StopRunningApp(): Boolean;
var
  Code: Integer;
  Session: DWORD;
  PowerShell, StopCommand, Params: String;
begin
  Result := not CheckForMutexes('FPCInspectMutex');
  if Result then Exit;
  if SuppressibleMsgBox('FPC 工程自检工具仍在运行。请先保存正在编辑的 MI 单据。' + #13#10 +
       '已保存并允许关闭程序？选择“否”可退出安装或稍后重试。',
       mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) <> IDYES then Exit;
  if ProcessIdToSessionId(CurrentPid(), Session) then begin
    PowerShell := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
    StopCommand := '-NoLogo -NoProfile -NonInteractive -Command "' +
      '$failed=0; foreach ($p in [Diagnostics.Process]::GetProcessesByName(''FPCInspect'')) { ' +
      'try { if ($p.SessionId -eq ' + IntToStr(Session) + ') { $p.Kill() } } catch { $failed=1 } }; exit $failed"';
    ExecAsOriginalUser(PowerShell, StopCommand, ExpandConstant('{sys}'), SW_HIDE, ewWaitUntilTerminated, Code);
    Result := WaitForAppExit(5);
    if not Result then begin
      Exec(PowerShell, StopCommand, ExpandConstant('{sys}'), SW_HIDE, ewWaitUntilTerminated, Code);
      Result := WaitForAppExit(10);
    end;
    if not Result then begin
      Params := '/F /FI "SESSION eq ' + IntToStr(Session) + '" /IM {#MyAppExeName}';
      Exec(ExpandConstant('{sys}\taskkill.exe'), Params, ExpandConstant('{sys}'), SW_HIDE, ewWaitUntilTerminated, Code);
      Result := WaitForAppExit(10);
    end;
  end;
  Sleep(300);
  if not Result then
    SuppressibleMsgBox('程序仍在运行。请从托盘退出 FPC 工程自检工具后再安装。', mbError, MB_OK, IDOK);
end;

function InitializeSetup(): Boolean;
var
  Code: Integer;
begin
  Code := DesktopAccountStatus();
  if Code <> 0 then begin
    SuppressibleMsgBox(AccountError(Code), mbError, MB_OK, IDOK);
    Result := False;
    Exit;
  end;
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
    'function TestLegacyKey { $k=$hkcu.OpenSubKey($sub); if (!$k) {return $false}; $k.Close(); return $true }; ' +
    'function CheckAncestors($folder) { ' +
      '$node=New-Object IO.DirectoryInfo($folder); while ($node) { ' +
        'if ($node.Exists -and ($node.Attributes -band [IO.FileAttributes]::ReparsePoint)) {exit 44}; $node=$node.Parent } }; ' +
    'CheckAncestors $dir; $standard=$false; ' +
    '$key=$hkcu.OpenSubKey($sub); $registered=$null -ne $key; ' +
    'if ($registered) { ' +
      '$path=[string]$key.GetValue(''Inno Setup: App Path''); ' +
      '$cmd=[string]$key.GetValue(''UninstallString''); ' +
      'if (!$cmd) {$cmd=[string]$key.GetValue(''QuietUninstallString'')}; $key.Close(); ' +
      'if (!$path -or !$cmd) {exit 42}; ' +
      '$exe=$cmd.Trim(); if ($exe[0] -eq [char]34) { ' +
        '$end=$exe.IndexOf([char]34,1); if ($end -lt 2) {exit 42}; $exe=$exe.Substring(1,$end-1) }; ' +
      'if (![IO.Path]::IsPathRooted($exe) -or [IO.Path]::GetFileName($exe) -notmatch ''^unins[0-9]+\.exe$'' ' +
        '-or [IO.Path]::GetDirectoryName($exe) -ine $path.TrimEnd([char]92)) {exit 42}; ' +
      '$standard=$path.TrimEnd([char]92) -ieq $dir; CheckAncestors $path; ' +
      '$oldApp=[IO.Path]::Combine($path,''FPCInspect.exe''); ' +
      'if ([IO.File]::Exists($exe)) { ' +
        'if ([IO.File]::GetAttributes($exe) -band [IO.FileAttributes]::ReparsePoint) {exit 44}; ' +
        '$info=New-Object Diagnostics.ProcessStartInfo; $info.FileName=$exe; ' +
        '$info.Arguments=''/VERYSILENT /NORESTART /SUPPRESSMSGBOXES''; $info.UseShellExecute=$false; ' +
        'try { $p=[Diagnostics.Process]::Start($info); try {$p.WaitForExit()} finally {$p.Dispose()} } ' +
        'catch { if (!$standard) {exit 43} }; ' +
        'for ($i=0; $i -lt 50; $i++) { ' +
          'if (!(TestLegacyKey) -and ![IO.File]::Exists($exe) -and ![IO.File]::Exists($oldApp)) {break}; ' +
          '[Threading.Thread]::Sleep(200) }; ' +
        'if (!$standard -and ((TestLegacyKey) -or [IO.File]::Exists($exe) -or [IO.File]::Exists($oldApp))) {exit 43} ' +
      '} elseif (!$standard -and [IO.File]::Exists($oldApp)) {exit 43} ' +
    '}; ' +
    'if ([IO.Directory]::Exists($dir) -and $dir -ine $dest) { ' +
      'CheckAncestors $dir; ' +
      'if (!$standard -and [IO.File]::Exists([IO.Path]::Combine($dir,''FPCInspect.exe''))) {exit 44}; ' +
      'if ($standard) { ' +
        'function RemovePackageTree($folder) { ' +
          '$node=New-Object IO.DirectoryInfo($folder); ' +
          'if ($node.Attributes -band [IO.FileAttributes]::ReparsePoint) {exit 44}; ' +
          'foreach ($child in $node.GetFileSystemInfos()) { ' +
            'if ($child.Attributes -band [IO.FileAttributes]::ReparsePoint) {exit 44}; ' +
            'if ($child -is [IO.DirectoryInfo]) {RemovePackageTree $child.FullName} else {$child.Delete()} }; ' +
          '$node.Delete() }; ' +
        'foreach ($rel in ''ui\qml'',''ui'',''_internal'',''assets'',''PySide2'',''shiboken2'',''contourpy'',''ezdxf'',''fontTools'',' +
                       '''kiwisolver'',''matplotlib'',''matplotlib.libs'',''numpy'',''PIL'') { ' +
          '$folder=[IO.Path]::Combine($dir,$rel); ' +
          'CheckAncestors $folder; ' +
          'if ($rel -eq ''_internal'' -and [IO.Directory]::Exists([IO.Path]::Combine($folder,''mi_data''))) {continue}; ' +
          'if ($rel -eq ''ui'' -and [IO.Directory]::Exists($folder) -and [IO.Directory]::GetFileSystemEntries($folder).Length) {continue}; ' +
          'if ([IO.Directory]::Exists($folder)) {RemovePackageTree $folder} }; ' +
        'foreach ($file in [IO.Directory]::GetFiles($dir)) { ' +
          'if ([IO.Path]::GetFileName($file) -match ''^(FPCInspect\.exe|version\.json|app\.ico|base_library\.zip|unins[0-9]+\.(exe|dat)|.+\.(dll|pyd))$'') { ' +
            'if ([IO.File]::GetAttributes($file) -band [IO.FileAttributes]::ReparsePoint) {exit 44}; ' +
            '[IO.File]::Delete($file) } } }; ' +
      'if (!([IO.Directory]::GetFileSystemEntries($dir)).Length) { [IO.Directory]::Delete($dir) } ' +
    '}; ' +
    'if ($registered -and (TestLegacyKey)) { $hkcu.DeleteSubKeyTree($sub) }; ' +
    'foreach ($folder in ''DesktopDirectory'',''Programs'') { ' +
      '$lnk=[IO.Path]::Combine([Environment]::GetFolderPath($folder),''{#MyAppName}.lnk''); ' +
      'if ([IO.File]::Exists($lnk)) { [IO.File]::Delete($lnk) } }');
end;

function UnderUserData(const Dest, Base: String): Boolean;
var
  Data: String;
begin
  Data := AddBackslash(ExpandConstant(Base + '\FPCInspect'));
  Result := CompareText(Copy(AddBackslash(Dest), 1, Length(Data)), Data) = 0;
end;

function HasUserInstallArtifacts(): Boolean;
begin
  Result := RegKeyExists(HKCU, OldUninstallKey)
    or DirExists(ExpandConstant('{localappdata}\Programs\FPCInspect'))
    or FileExists(ExpandConstant('{userdesktop}\{#MyAppName}.lnk'))
    or FileExists(ExpandConstant('{userprograms}\{#MyAppName}.lnk'));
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
    if UnderUserData(ExpandConstant('{app}'), '{userappdata}') or
       UnderUserData(ExpandConstant('{app}'), '{localappdata}') then begin
      Result := '安装目录指向用户数据目录（46），请选择程序目录。';
      Exit;
    end;
    HadAutostartBeforeUpgrade := HadAutostartBeforeUpgrade or RegValueExists(HKCU, AutostartRunKey, AutostartValueName);
    if HasUserInstallArtifacts() then begin
      Code := UninstallLegacyPerUserInstall();
      if Code <> 0 then begin
        Result := Format('旧用户级安装未能安全迁移（%d）。请用原用户检查旧安装和 Windows PowerShell 后重试。', [Code]);
        Exit;
      end;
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
  if not HadAutostartBeforeUpgrade and not RegValueExists(HKCU, AutostartRunKey, AutostartValueName) then Exit;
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
