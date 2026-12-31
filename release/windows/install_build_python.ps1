# Publisher-only. Do not uninstall or modify any voice runtime.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$base = Join-Path $env:LOCALAPPDATA 'LUNA\BuildCenter'
$private = Join-Path $base 'python312'
$cache = Join-Path $base 'downloads'
New-Item -ItemType Directory -Force -Path $cache | Out-Null
$installer = Join-Path $cache 'python-3.12.10-amd64.exe'
$log = Join-Path $base ('python-setup-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff') + '.log')
function Test-Signature([string]$file) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { return $false }
    $s = Get-AuthenticodeSignature -LiteralPath $file
    return ($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -match '(^|,\s*)O=Python Software Foundation(,|$)')
}
$mutex = [System.Threading.Mutex]::new($false, 'Local\LUNA_BuildPythonSetup_022')
$locked = $false
try {
    try { $locked = $mutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { throw 'Another LUNA Python setup is running; do not launch concurrent installers.' }
    if (-not (Test-Signature $installer)) {
        $part = "$installer.part.exe"
        Remove-Item -LiteralPath $part -Force -ErrorAction SilentlyContinue
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 300 -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $part
        if (-not (Test-Signature $part)) { Remove-Item -LiteralPath $part -Force; throw 'Python installer signature invalid.' }
        Move-Item -LiteralPath $part -Destination $installer -Force
    }
    Write-Host "Python setup log: $log"
    $arguments = @('/quiet','/norestart','InstallAllUsers=0','PrependPath=0','AssociateFiles=0','Include_launcher=0','Include_test=0','Include_doc=0','Include_exe=1','Include_lib=1','Include_tcltk=1','Include_pip=1',('TargetDir="'+$private+'"'),'/log',('"'+$log+'"'))
    $p = Start-Process -FilePath $installer -ArgumentList $arguments -PassThru
    if (-not $p.WaitForExit(1200000)) { throw 'Python setup timed out; inspect Windows installer before retrying.' }
    $rc = $p.ExitCode
    Write-Host "Python setup exit: $rc"
    # Caller must rediscover and actually test Python, even if exit=0.
    exit $rc
} catch {
    Write-Host ('Python setup blocked: ' + $_.Exception.Message)
    exit 1
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
