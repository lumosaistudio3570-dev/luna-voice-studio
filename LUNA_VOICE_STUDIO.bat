@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if not exist "voice_main.py" goto bundled
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys" >nul 2>nul
  if errorlevel 1 goto systempython
  ".venv\Scripts\python.exe" "%~dp0voice_main.py" %*
  goto result
)
:systempython
where py.exe >nul 2>nul
if not errorlevel 1 (
  py.exe -3 "%~dp0voice_main.py" %*
  goto result
)
where python.exe >nul 2>nul
if not errorlevel 1 (
  python.exe "%~dp0voice_main.py" %*
  goto result
)
:bundled
if exist "LUNA Voice Studio.exe" (
  start "" /wait "LUNA Voice Studio.exe"
  goto result
)
echo [LUNA] Python not found. Install Python 3.12 x64 and try again.
pause
exit /b 21
:result
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" exit /b 0
echo [LUNA] Startup exit code: %RC%
echo [LUNA] Runtime log: %%LOCALAPPDATA%%\LUNA\DesktopRuntime\^<project-id^>\startup.log
pause
exit /b %RC%
