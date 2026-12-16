; WildCode 工具箱 安装包脚本（Inno Setup 6）
; 构建：python tools\build_installer.py
; 参数由构建脚本传入：MyAppVersion / MyAppDir（目录版产物）/ MySourceRoot（仓库根）
; AppId 本版换为新 GUID；换 GUID 后旧安装认不出新版，本机旧版需先卸载再覆盖装。

#define MyAppName "WildCode 工具箱"
#define MyAppShort "WildCodeToolbox"
#define MyAppExeName "WildCodeToolbox.exe"
#define MyPublisher "WildCode"
#define MyAppId "D1DF9CF3-8C00-4B2B-A7CB-F749DF8B80FD"

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0.0"
#endif
#ifndef MyAppDir
  #define MyAppDir "..\..\dist\WildCodeToolbox"
#endif
#ifndef MySourceRoot
  #define MySourceRoot "..\.."
#endif

[Setup]
AppId={{{#MyAppId}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyPublisher}
AppSupportURL=https://github.com/
DefaultDirName={autopf}\{#MyAppShort}
DefaultGroupName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} {#MyAppVersion}
OutputDir={#MySourceRoot}\dist
OutputBaseFilename=WildCodeToolbox-Setup-{#MyAppVersion}
SetupIconFile={#MySourceRoot}\assets\app.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern dark
; 免 UAC 提权：默认装到用户程序目录（{autopf} 在 lowest 下 = {userpf}），目录选择页保留，可浏览改到其他盘。
PrivilegesRequired=lowest
DisableDirPage=no
; 品牌画板：modern 风格用整页背景图（WizardBackImageFile），竖条大图是 classic 布局、modern 不渲染。
; 素材由 tools\installer\make_wizard_images.py 生成；右上小图仍保留。
WizardBackImageFile={#MySourceRoot}\assets\installer\wizard_back.png
WizardSmallImageFile={#MySourceRoot}\assets\installer\wizard_small.bmp
WizardBackColor=#161b1d
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no
AllowNoIcons=yes
DisableProgramGroupPage=yes
VersionInfoVersion={#MyAppVersion}
VersionInfoCompany={#MyPublisher}
VersionInfoDescription={#MyAppName} 安装程序
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}

[Languages]
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加图标："; Flags: unchecked

[Files]
Source: "{#MyAppDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; 升级时不删旧文件：Inno 只装新清单，改名前的旧 exe（WinToolbox.exe）和旧日志会一直躺在目录里。
; 这里点名清掉，顺便扫掉 Installer 自己留下的 is-*.tmp。
Type: files; Name: "{app}\WinToolbox.exe"
Type: files; Name: "{app}\wintoolbox.log"
Type: files; Name: "{app}\is-*.tmp"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Registry]
; 文件粉碎的右键菜单是程序运行时写的，装的时候不创建，卸载时整条删掉
Root: HKCU; Subkey: "Software\Classes\*\shell\WildCodeShred"; Flags: uninsdeletekey dontcreatekey
Root: HKCU; Subkey: "Software\Classes\Directory\shell\WildCodeShred"; Flags: uninsdeletekey dontcreatekey

[UninstallDelete]
; 只清程序目录里 Inno 没记录到的残留，配置目录 %APPDATA%\WildCodeToolbox 保留
Type: filesandordirs; Name: "{app}\logs"
