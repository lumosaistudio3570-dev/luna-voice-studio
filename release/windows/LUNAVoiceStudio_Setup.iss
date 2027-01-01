; LUNA Voice Studio · bộ cài Windows x64 (Inno Setup 6)
; Build:  ISCC.exe /DSourceDir="<thư mục PyInstaller>" /DWebView2Boot="<MicrosoftEdgeWebview2Setup.exe>" LUNAVoiceStudio_Setup.iss
; - Cài cho người dùng hiện tại (không cần quyền Admin), dữ liệu người dùng KHÔNG nằm trong thư mục cài.
; - Nếu máy chưa có Microsoft WebView2 (Windows 10 cũ), Setup tự cài bằng bộ cài chính thức của Microsoft.
; - Model giọng KHÔNG đóng gói: khách chọn giọng nào thì tải giọng đó trong app.

#define AppName "LUNA Voice Studio"
#define AppExe "LUNA Voice Studio.exe"
#ifndef AppVersion
  #define AppVersion "3.0.36"
#endif
#ifndef SourceDir
  #error SourceDir chưa được truyền vào
#endif
#ifndef WebView2Boot
  #error WebView2Boot chưa được truyền vào
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif

[Setup]
AppId={{6B0E4C1A-6F2D-4B8B-9C51-3E2A7D5F9A10}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=LUNA
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} Setup
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#OutputDir}
OutputBaseFilename=LUNA_Voice_Studio_{#AppVersion}_Setup
SetupIconFile=..\assets\luna_voice_v3.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#WebView2Boot}"; DestName: "MicrosoftEdgeWebview2Setup.exe"; Flags: dontcopy

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
; Mở qua Explorer: chương trình do Setup mở trực tiếp sẽ mang theo RedirectionGuard của Setup, Windows chặn nó đọc
; thư mục nối do người dùng tạo (ví dụ Scoop) và việc cài bộ giọng báo lỗi WinError 448.
Filename: "{win}\explorer.exe"; Parameters: """{app}\{#AppExe}"""; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Chỉ dọn file tạm do chương trình tạo trong thư mục cài; KHÔNG xóa audio, workspace hay giọng đã tải của khách.
Type: filesandordirs; Name: "{app}\__pycache__"

[Code]
const
  WebViewKey = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function HasVersion(Root: Integer): Boolean;
var V: String;
begin
  Result := RegQueryStringValue(Root, WebViewKey, 'pv', V) and (V <> '') and (V <> '0.0.0.0');
end;

function WebViewReady(): Boolean;
begin
  Result := HasVersion(HKLM32) or HasVersion(HKLM64) or HasVersion(HKCU);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var ExitCode: Integer;
begin
  Result := '';
  if WebViewReady() then exit;
  WizardForm.StatusLabel.Caption := 'Đang cài Microsoft WebView2 (cần Internet, chỉ một lần)...';
  ExtractTemporaryFile('MicrosoftEdgeWebview2Setup.exe');
  if not Exec(ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'), '/silent /install', '', SW_SHOW, ewWaitUntilTerminated, ExitCode) then begin
    Result := 'Không chạy được bộ cài Microsoft WebView2. Hãy kết nối Internet rồi chạy lại Setup.';
    exit;
  end;
  if not WebViewReady() then
    Result := 'Máy chưa có Microsoft WebView2 (cần để hiển thị giao diện). Hãy kết nối Internet rồi chạy lại Setup. Mã lỗi: ' + IntToStr(ExitCode);
end;
