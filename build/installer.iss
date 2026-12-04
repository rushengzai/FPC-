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
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: unchecked

[InstallDelete]
; 覆盖升级时先清理旧版 QML 目录，避免已删除的旧视图/组件残留在安装目录。
Type: filesandordirs; Name: "{app}\ui\qml"
Type: filesandordirs; Name: "{app}\_internal\ui\qml"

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
