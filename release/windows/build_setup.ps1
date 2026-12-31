# LUNA Voice Studio · build bộ cài Setup.exe một lệnh (chạy trên máy phát hành, Windows x64).
# Kết quả: dist\LUNA_Voice_Studio_<version>_Setup.exe  — cài được trên máy sạch Windows 10/11 x64.
#   - Python + pywebview được đóng băng vào bản cài (máy khách không cần Python).
#   - WebView2: dùng bản có sẵn của Windows; nếu thiếu, Setup tự cài bằng bộ cài chính thức Microsoft.
#   - Model giọng KHÔNG đóng gói: khách tải giọng nào dùng giọng đó ngay trong app.
param(
    [string]$BasePython = "",                 # Python 3.10–3.12 x64 dùng để tạo môi trường build
    [string]$WebView2Bootstrapper = "",       # MicrosoftEdgeWebview2Setup.exe (đã ký bởi Microsoft)
    [string]$InnoSetup = ""                   # ISCC.exe
)
# PowerShell 5.1 coi stderr của lệnh ngoài là lỗi khi "Stop": dùng Continue và tự kiểm tra $LASTEXITCODE.
$ErrorActionPreference = "Continue"
$Root  = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Build = Join-Path $Root ".build"
$Dist  = Join-Path $Root "dist"
$Version = (Get-Content -Raw -Encoding UTF8 (Join-Path $Root "config\voice_build_version.json") | ConvertFrom-Json).version

function Find-First([string[]]$candidates) { foreach ($c in $candidates) { if ($c -and (Test-Path -LiteralPath $c)) { return (Resolve-Path -LiteralPath $c).Path } } return $null }

if (-not $BasePython) {
    $BasePython = Find-First @(
        "$env:LOCALAPPDATA\Python\pythoncore-3.10-64\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python310\python.exe")
}
if (-not $BasePython) { throw "Không tìm thấy Python 3.10–3.12 x64. Truyền -BasePython <đường dẫn python.exe>." }
if (-not $InnoSetup) { $InnoSetup = Find-First @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") }
if (-not $InnoSetup) { throw "Không tìm thấy Inno Setup 6 (ISCC.exe). Cài Inno Setup 6 rồi chạy lại." }
if (-not $WebView2Bootstrapper) { $WebView2Bootstrapper = Find-First @("$env:LOCALAPPDATA\LUNA\BuildCenter\downloads\evergreen\MicrosoftEdgeWebview2Setup.exe", (Join-Path $Build "MicrosoftEdgeWebview2Setup.exe")) }
if (-not $WebView2Bootstrapper) { throw "Thiếu MicrosoftEdgeWebview2Setup.exe (tải từ https://go.microsoft.com/fwlink/p/?LinkId=2124703)." }
$sig = Get-AuthenticodeSignature -LiteralPath $WebView2Bootstrapper
if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "O=Microsoft Corporation") { throw "MicrosoftEdgeWebview2Setup.exe không có chữ ký Microsoft hợp lệ." }

Write-Host "== LUNA Voice Studio $Version · Python: $BasePython"
New-Item -ItemType Directory -Force -Path $Build, $Dist | Out-Null
$Venv = Join-Path $Build "venv"; $Py = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $Py)) { & $BasePython -m venv $Venv; if ($LASTEXITCODE) { throw "Không tạo được venv build." } }
& $Py -m pip install --disable-pip-version-check -q "pywebview==6.2.1" "pyinstaller>=6.11,<7"
if ($LASTEXITCODE) { throw "Không cài được công cụ build." }

Write-Host "== 1/4 Kiểm tra mã nguồn"
& $Py -m compileall -q (Join-Path $Root "app") (Join-Path $Root "voice_main.py") | Out-Null
if ($LASTEXITCODE) { throw "Có file Python lỗi cú pháp." }

Write-Host "== 2/4 Sinh Release Manifest"
& $Py -I (Join-Path $PSScriptRoot "make_voice_manifest.py") $Root (Join-Path $Root "release\generated\voice_release_manifest.json")
if ($LASTEXITCODE) { throw "Không sinh được Release Manifest." }
& $Py -I (Join-Path $PSScriptRoot "make_third_party_notices.py") (Join-Path $Root "release\generated\THIRD_PARTY_NOTICES.txt")
if ($LASTEXITCODE) { throw "Không sinh được danh sách giấy phép bên thứ ba." }

Write-Host "== 3/4 Đóng băng ứng dụng (PyInstaller)"
$env:LUNA_LIGHTWEIGHT_BUILD = "1"
Remove-Item Env:LUNA_WEBVIEW2_FIXED_RUNTIME -ErrorAction SilentlyContinue
Push-Location $Root
try { & $Py -m PyInstaller --noconfirm --clean --log-level WARN --distpath (Join-Path $Build "dist") --workpath (Join-Path $Build "work") (Join-Path $PSScriptRoot "LUNAVoiceStudio.spec"); if ($LASTEXITCODE) { throw "PyInstaller thất bại." } }
finally { Pop-Location }
$App = Join-Path $Build "dist\LUNA Voice Studio"
if (-not (Test-Path (Join-Path $App "LUNA Voice Studio.exe"))) { throw "Thiếu LUNA Voice Studio.exe sau khi build." }

Write-Host "== 4/4 Tạo bộ cài (Inno Setup)"
& $InnoSetup /Q "/DSourceDir=$App" "/DWebView2Boot=$WebView2Bootstrapper" "/DOutputDir=$Dist" "/DAppVersion=$Version" (Join-Path $PSScriptRoot "LUNAVoiceStudio_Setup.iss")
if ($LASTEXITCODE) { throw "Inno Setup thất bại." }
$Setup = Join-Path $Dist "LUNA_Voice_Studio_${Version}_Setup.exe"
$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $Setup).Hash.ToLowerInvariant()
"{0}  {1}" -f $hash, (Split-Path $Setup -Leaf) | Set-Content -Encoding ASCII -LiteralPath ($Setup + ".sha256.txt")
Write-Host ("SETUP READY: {0} ({1:N1} MB)" -f $Setup, ((Get-Item $Setup).Length / 1MB))
Write-Host "SHA256: $hash"
