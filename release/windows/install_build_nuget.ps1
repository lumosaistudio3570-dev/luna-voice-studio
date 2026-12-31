# Publisher only: unpack official signed CPython NuGet package into an isolated directory.
# No MSI registration, no PATH edits, no changes to installed voice runtimes.
$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue'
. (Join-Path $PSScriptRoot 'build_process.ps1')
[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
$base=Join-Path $env:LOCALAPPDATA 'LUNA\BuildCenter';$cache=Join-Path $base 'downloads';$target=Join-Path $base 'python312-nuget'
[void](New-Item -ItemType Directory -Force -Path $cache)
$nuget=Join-Path $cache 'nuget.exe';$package=Join-Path $cache 'python.3.12.10.nupkg'
$mutex=[System.Threading.Mutex]::new($false,'Local\LUNA_BuildPythonNuGet_023');$locked=$false;$stage=$null
function Test-NuGetSignature($p){if(-not(Test-Path -LiteralPath $p -PathType Leaf)){return $false};$s=Get-AuthenticodeSignature -LiteralPath $p;return ($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -match '(^|,\s*)O=Microsoft Corporation(,|$)')}
function Run-Logged($exe,[string[]]$arguments,[int]$seconds){
    $result=Invoke-LunaProcess $exe $arguments $seconds $base
    foreach($path in @($result.OutPath,$result.ErrPath)){if(Test-Path -LiteralPath $path){Get-Content -LiteralPath $path -Tail 100 | ForEach-Object {Write-Host $_}}}
    Write-Host "Process exit: $($result.ExitCode) | $exe"
    return $result.ExitCode
}
function Run-Checked($exe,[string[]]$arguments,[int]$seconds){
    $rc=Run-Logged $exe $arguments $seconds
    if($rc -ne 0){throw "Failed: $exe exit=$rc"}
}
function Download-Package {
    $part=$package+'.part';Invoke-WebRequest -UseBasicParsing -TimeoutSec 300 -Uri 'https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg' -OutFile $part
    Move-Item -LiteralPath $part -Destination $package -Force
}

try {
    try{$locked=$mutex.WaitOne(0)}catch [System.Threading.AbandonedMutexException]{$locked=$true};if(-not $locked){throw 'Another runtime preparation is running.'}
    if(-not(Test-NuGetSignature $nuget)){
        $part=Join-Path $cache 'nuget.part.exe';Invoke-WebRequest -UseBasicParsing -TimeoutSec 300 -Uri 'https://dist.nuget.org/win-x86-commandline/v6.12.1/nuget.exe' -OutFile $part
        if(-not(Test-NuGetSignature $part)){Remove-Item -LiteralPath $part -Force;throw 'NuGet tool signature invalid.'};Move-Item -LiteralPath $part -Destination $nuget -Force
    }
    $cached=Test-Path -LiteralPath $package -PathType Leaf
    if(-not $cached){Download-Package}
    # Only a real nonzero signature-verifier result permits quarantining a cached package.
    # A timeout or missing exit code throws, retains cache, and never permits extraction.
    $verifyArgs=@('verify','-Signatures',$package,'-NonInteractive')
    $verifyExit=Run-Logged $nuget $verifyArgs 180
    if($verifyExit -ne 0 -and $cached){
        $bad=$package+'.rejected-'+[Guid]::NewGuid().ToString('N')
        Move-Item -LiteralPath $package -Destination $bad
        Write-Host "Cached package failed verification (exit=$verifyExit). Retrying official download once."
        Download-Package
        $verifyExit=Run-Logged $nuget $verifyArgs 180
    }
    if($verifyExit -ne 0){throw "NuGet package signature verification failed (exit=$verifyExit)."}
    $stage=Join-Path $base ('python-stage-'+[Guid]::NewGuid().ToString('N'));Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::ExtractToDirectory($package,$stage)
    $exe=Join-Path $stage 'tools\python.exe';if(-not(Test-Path -LiteralPath $exe -PathType Leaf)){throw 'Python package has no interpreter.'}
    $probe=Join-Path $stage 'probe';$probeExe=Join-Path $probe 'Scripts\python.exe'
    Run-Checked $exe @('-I','-c','import sys,struct,venv,ensurepip; assert sys.version_info[:2]==(3,12) and struct.calcsize(''P'')==8') 30
    Run-Checked $exe @('-I','-m','venv',$probe) 180
    Run-Checked $probeExe @('-I','-m','pip','--version') 30
    Remove-Item -LiteralPath $probe -Recurse -Force
    $backup=$null
    if(Test-Path -LiteralPath $target){$backup=$target+'.backup-'+[Guid]::NewGuid().ToString('N');Move-Item -LiteralPath $target -Destination $backup}
    try{Move-Item -LiteralPath $stage -Destination $target;$stage=$null}catch{if($backup -and -not(Test-Path -LiteralPath $target)){Move-Item -LiteralPath $backup -Destination $target};throw}
    # Re-test the promoted location, not just the staging interpreter.
    try {
        $finalExe=Join-Path $target 'tools\python.exe'
        Run-Checked $finalExe @('-I','-c','import sys,struct,venv,ensurepip; assert sys.version_info[:2]==(3,12) and struct.calcsize(''P'')==8') 30
    } catch {
        $failed=$target+'.failed-'+[Guid]::NewGuid().ToString('N');Move-Item -LiteralPath $target -Destination $failed
        if($backup){Move-Item -LiteralPath $backup -Destination $target};throw
    }
    Write-Host 'Verified isolated Python NuGet runtime installed.';exit 0
}catch{Write-Host ('BLOCKED: '+$_.Exception.Message);exit 1}finally{if($stage -and (Test-Path -LiteralPath $stage)){Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue};if($locked){$mutex.ReleaseMutex()};$mutex.Dispose()}
