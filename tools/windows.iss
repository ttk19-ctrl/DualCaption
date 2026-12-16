; Compile with tools/build_installer.py and Inno Setup 7.1.1.
; The only local payload is an isolated staging directory created by the builder.
[Setup]
AppId=DualCaption.ttk19-ctrl
AppName=DualCaption
AppVersion={#AppVersion}
AppPublisher=DualCaption contributors
AppPublisherURL=https://github.com/ttk19-ctrl/DualCaption
AppSupportURL=https://github.com/ttk19-ctrl/DualCaption/issues
AppUpdatesURL=https://github.com/ttk19-ctrl/DualCaption/releases
SetupArchitecture=x64
ArchitecturesAllowed=x64os
MinVersion=10.0.22000
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\DualCaption
DefaultGroupName=DualCaption
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=yes
DisableReadyPage=no
DisableFinishedPage=yes
AllowNoIcons=yes
AppMutex=Local\DualCaption_Desktop_v1
SetupMutex=Local\DualCaption_Setup
CloseApplications=no
RestartApplications=no
WizardStyle=modern dynamic
Compression=lzma2
SolidCompression=yes
ArchiveExtraction=auto
OutputBaseFilename=DualCaption-v{#AppVersion}-win-x64-Setup
SetupIconFile=payload\DualCaption.ico
UninstallDisplayIcon={app}\DualCaption.ico
VersionInfoVersion={#AppVersion}.0
VersionInfoDescription=DualCaption Windows Installer

[Languages]
Name: "zh"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Messages]
WizardReady=安装 DualCaption 双语字幕助手
ReadyLabel1=安装到当前用户。自动下载并核对约 94 MB 的 Python 和界面组件，安装后直接打开使用指南。
ReadyLabel2b=不含游戏或游戏字幕库。可从兼容的本机游戏生成中英对照，或导入自己的字幕表。
ButtonInstall=一键安装(&I)

[Files]
; The destination extension tells the extraction engine that wheels are ZIP archives.
Source: "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"; DestName: "Python-3.12.10.zip"; DestDir: "{app}\runtime"; Hash: "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"; ExternalSize: 22501299; Flags: external download extractarchive recursesubdirs ignoreversion
Source: "https://files.pythonhosted.org/packages/d7/6e/afda9ab9c5a148af65ac154815b1a857407e35c3b9a629bf08bceb308ff2/shiboken6-6.12.1-cp310-abi3-win_amd64.whl"; DestName: "Shiboken-6.12.1.zip"; DestDir: "{app}\runtime"; Hash: "2f1946526681a6b18c5cb9bc3dd40c30d1eb1e074d5ae092ab05ecdd9b50b8ff"; ExternalSize: 3359358; Flags: external download extractarchive recursesubdirs ignoreversion
Source: "https://files.pythonhosted.org/packages/6f/f0/8db372b4730d9a847edd7c1007f23a468e5ee529a322a2e7d26fc788186f/pyside6_essentials-6.12.1-cp310-abi3-win_amd64.whl"; DestName: "PySide6-6.12.1.zip"; DestDir: "{app}\runtime"; Hash: "b5b31abbf2d5c64e8b756d81b198744ef62b0a3c47f0e33ca87523fdd369a9ea"; ExternalSize: 220163661; Flags: external download extractarchive recursesubdirs ignoreversion
Source: "payload\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{group}\DualCaption 图文教程"; Filename: "{app}\docs\start.html"
Name: "{group}\DualCaption"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-I -B -X utf8 ""{app}\dualcaption.py"""; WorkingDir: "{app}"; IconFilename: "{app}\DualCaption.ico"
Name: "{userdesktop}\DualCaption"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-I -B -X utf8 ""{app}\dualcaption.py"""; WorkingDir: "{app}"; IconFilename: "{app}\DualCaption.ico"; Check: not WizardSilent

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-I -B -X utf8 ""{app}\dualcaption.py"""; WorkingDir: "{app}"; Flags: nowait skipifsilent
