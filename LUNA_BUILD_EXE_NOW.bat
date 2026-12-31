@echo off
setlocal
cd /d "%~dp0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0release\windows\start_build_worker.ps1" -Action build
set "RESULT=%ERRORLEVEL%"
echo.
if "%RESULT%"=="0" (echo BUILD FINISHED. See RELEASE_EXE\LIGHTWEIGHT for the verified QA installer.) else (echo BUILD FAILED. See the error above and RELEASE_EXE\BUILD_DIAGNOSTICS.)
pause
exit /b %RESULT%
