param(
    [Parameter(Mandatory=$true)][string]$WebView2RuntimeDir,
    [string]$PythonExe = "py",
    [switch]$SkipTests
)
$ErrorActionPreference="Stop"
$ProjectRoot=(Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$BuildRoot=Join-Path $ProjectRoot ".voice-client-release-build"
$Venv=Join-Path $BuildRoot "venv"
$WebView2RuntimeDir=(Resolve-Path $WebView2RuntimeDir).Path
Remove-Item $BuildRoot -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $BuildRoot | Out-Null
& $PythonExe -3 -m venv $Venv
$Py=Join-Path $Venv "Scripts\python.exe"
& $Py -m pip install --disable-pip-version-check -r (Join-Path $ProjectRoot "requirements-runtime.txt") -r (Join-Path $PSScriptRoot "requirements-build-windows.txt")
& $Py -m pip check
$env:LUNA_WEBVIEW2_FIXED_RUNTIME=$WebView2RuntimeDir
if(-not $SkipTests){ & $Py (Join-Path $ProjectRoot "tests\smoke_voice_core_v18.py"); if($LASTEXITCODE -ne 0){throw "Voice Core smoke failed."} }
Push-Location $ProjectRoot
try{ & $Py -m PyInstaller --noconfirm --clean (Join-Path $PSScriptRoot "LUNAVoiceStudio.spec"); if($LASTEXITCODE -ne 0){throw "Voice Studio build failed."} } finally { Pop-Location }
$ClientDir=Join-Path $ProjectRoot "dist\LUNA Voice Studio"
if(-not(Test-Path (Join-Path $ClientDir "LUNA Voice Studio.exe"))){throw "Voice Studio EXE missing."}
$Zip=Join-Path $ProjectRoot "dist\LUNA_Voice_Studio_Windows_x64.zip"
Remove-Item $Zip -Force -ErrorAction SilentlyContinue
Compress-Archive -Path (Join-Path $ClientDir "*") -DestinationPath $Zip -CompressionLevel Optimal
Write-Host "VOICE CLIENT RELEASE READY: $Zip"
