param([ValidateSet('prepare','build')][string]$Action='prepare')
# Minimal Windows seed discovery. The Python bootstrap performs the full verification.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'build_process.ps1')
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8:backslashreplace'
$env:PYTHONUNBUFFERED = '1'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$boot = Join-Path $PSScriptRoot 'build_bootstrap.py'
$base = Join-Path $env:LOCALAPPDATA 'LUNA\BuildCenter'
$probe = "import sys,subprocess,ctypes,tempfile,winreg; assert sys.version_info >= (3,10); print('LUNA_SEED_OK')"
function Test-Seed([string]$exe, [string[]]$prefix) {
    $p = New-Object System.Diagnostics.Process
    try {
        $p.StartInfo.FileName = $exe
        $p.StartInfo.Arguments = (($prefix -join ' ') + ' -I -c "' + $probe + '"').Trim()
        $p.StartInfo.UseShellExecute = $false
        $p.StartInfo.CreateNoWindow = $true
        $p.StartInfo.RedirectStandardOutput = $true
        $p.StartInfo.RedirectStandardError = $true
        if (-not $p.Start()) { return $false }
        $handle = $p.Handle
        $stdout = $p.StandardOutput.ReadToEndAsync()
        $stderr = $p.StandardError.ReadToEndAsync()
        if (-not $p.WaitForExit(20000)) {
            try { $p.Kill() } catch {}
            return $false
        }
        return ($null -ne $p.ExitCode -and $p.ExitCode -eq 0 -and $stdout.Wait(2000) -and $stdout.Result.Trim() -eq 'LUNA_SEED_OK')
    } catch { return $false } finally { $p.Dispose() }
}
# Do not inherit broken engine Python/Tcl paths from a parent process.
foreach ($name in @('PYTHONHOME','PYTHONPATH','PYTHONSTARTUP','PYTHONUSERBASE','PYTHONOPTIMIZE','TCL_LIBRARY','TK_LIBRARY','VIRTUAL_ENV')) {
    Remove-Item -Path ('Env:' + $name) -ErrorAction SilentlyContinue
}
function Find-Seed {
    $paths = @(
        (Join-Path $base 'python312-nuget\tools\python.exe'),
        (Join-Path $base 'python312\python.exe'),
        (Join-Path $root '.venv\Scripts\python.exe'),
        (Join-Path $root 'venv\Scripts\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312-64\python.exe')
    )
    foreach ($reg in @('HKCU:\SOFTWARE\Python\PythonCore','HKLM:\SOFTWARE\Python\PythonCore','HKLM:\SOFTWARE\WOW6432Node\Python\PythonCore')) {
        foreach ($key in @(Get-ChildItem -LiteralPath $reg -ErrorAction SilentlyContinue)) {
            $ip = Get-Item -LiteralPath ($key.PSPath+'\InstallPath') -ErrorAction SilentlyContinue
            if ($ip) {
                $direct = $ip.GetValue('ExecutablePath')
                $folder = $ip.GetValue('')
                if ($direct) { $paths += $direct }
                if ($folder) { $paths += (Join-Path $folder 'python.exe') }
            }
        }
    }
    foreach ($dir in @(Get-ChildItem -LiteralPath (Join-Path $env:LOCALAPPDATA 'LUNA\DesktopRuntime') -Directory -ErrorAction SilentlyContinue)) {
        $paths += (Join-Path $dir.FullName 'venv\Scripts\python.exe')
    }
    foreach ($cmd in @(Get-Command python.exe,python3.exe -CommandType Application -All -ErrorAction SilentlyContinue)) { $paths += $cmd.Source }
    # Embedded interpreter is only a seed for stdlib code, not the build runtime.
    foreach ($engine in @('piper','kokoro_onnx','vieneu','vieneu350')) {
        $paths += (Join-Path $env:LOCALAPPDATA ('LUNA\VoiceCore\runtimes\'+$engine+'\python312\python.exe'))
    }
    foreach ($exe in @($paths | Select-Object -Unique)) {
        if (-not $exe -or $exe -match '(?i)\\WindowsApps\\' -or -not (Test-Path -LiteralPath $exe -PathType Leaf)) { continue }
        if (Test-Seed $exe @()) { return @{exe=$exe;prefix=@()} }
    }
    $launcher = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($launcher -and $launcher.Source -notmatch '(?i)\\WindowsApps\\') {
        foreach ($tag in @('-3.12','-3')) {
            if (Test-Seed $launcher.Source @($tag)) { return @{exe=$launcher.Source;prefix=@($tag)} }
        }
    }
    return $null
}
try {
    [void](New-Item -ItemType Directory -Force -Path $base)
    Test-LunaProcess $base
    $seed = Find-Seed
    $extra = @('--native')
    if ($Action -eq 'build') { $extra += '--build' }
    if (-not $seed) {
        Write-Host 'LUNA: no Python seed found. Preparing signed isolated Python NuGet runtime once...'
        $ps = Join-Path $PSHOME 'powershell.exe'
        & $ps -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'install_build_nuget.ps1')
        $setupExit = $LASTEXITCODE
        $seed = Find-Seed
        if (-not $seed) { throw "No Python seed after setup exit=$setupExit. See Python setup logs in $base" }
        $extra += '--no-install'
    }
    $seedExe = $seed.exe
    $prefix = $seed.prefix
    & $seedExe @prefix -I -X utf8 -u $boot @extra
    exit $LASTEXITCODE
} catch {
    $message = 'LUNA Build Center: ' + $_.Exception.Message
    Write-Host $message
    exit 1
}
