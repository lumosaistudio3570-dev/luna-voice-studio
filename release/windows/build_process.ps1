# Shared process runner for Windows PowerShell 5.1. Dot-source only.
# Start the .NET Process ourselves, retaining its original handle. Drain both pipes
# asynchronously into files: no PowerShell event callbacks, no deadlock on full pipes.
function ConvertTo-LunaArgument([AllowEmptyString()][string]$Value) {
    if ($Value.Length -gt 0 -and $Value -notmatch '[\s"]') { return $Value }
    # Windows CRT quoting: escape backslashes before quotes and at the closing quote.
    $v = [regex]::Replace($Value, '(\\*)"', '$1$1\"')
    $v = [regex]::Replace($v, '(\\+)$', '$1$1')
    return '"' + $v + '"'
}
function Start-LunaProcess([string]$Exe, [string[]]$Arguments, [string]$OutPath, [string]$ErrPath) {
    $p = New-Object System.Diagnostics.Process
    $out = $null; $err = $null; $started = $false
    try {
        $p.StartInfo.FileName = $Exe
        $p.StartInfo.Arguments = (($Arguments | ForEach-Object { ConvertTo-LunaArgument $_ }) -join ' ')
        $p.StartInfo.UseShellExecute = $false
        $p.StartInfo.CreateNoWindow = $true
        $p.StartInfo.RedirectStandardOutput = $true
        $p.StartInfo.RedirectStandardError = $true
        $out = [IO.FileStream]::new($OutPath,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::ReadWrite,1,$true)
        $err = [IO.FileStream]::new($ErrPath,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::ReadWrite,1,$true)
        if (-not $p.Start()) { throw "Cannot start: $Exe" }
        $started = $true
        # Access and retain original handle before any wait or HasExited call.
        $handle = $p.Handle
        if ($handle -eq [IntPtr]::Zero) { throw "No process handle: $Exe" }
        $ot = $p.StandardOutput.BaseStream.CopyToAsync($out)
        $et = $p.StandardError.BaseStream.CopyToAsync($err)
        return @{ Process=$p; Handle=$handle; Out=$out; Err=$err; OutTask=$ot; ErrTask=$et; Exe=$Exe }
    } catch {
        if ($started) { try { if (-not $p.HasExited) { $p.Kill(); [void]$p.WaitForExit(5000) } } catch {} }
        if ($out) { $out.Dispose() }; if ($err) { $err.Dispose() }; $p.Dispose(); throw
    }
}
function Close-LunaProcess($Job) {
    if ($null -eq $Job) { return }
    try { if (-not $Job.Process.HasExited) { $Job.Process.Kill(); [void]$Job.Process.WaitForExit(5000) } } catch {}
    $Job.Out.Dispose(); $Job.Err.Dispose(); $Job.Process.Dispose()
}
function Complete-LunaProcess($Job, [int]$TimeoutMs) {
    if (-not $Job.Process.WaitForExit($TimeoutMs)) { throw "Timed out: $($Job.Exe)" }
    $rc = $Job.Process.ExitCode
    # Fail closed: an unknown exit status is never cast to zero.
    if ($null -eq $rc) { throw "Exit status unavailable: $($Job.Exe)" }
    if (-not $Job.OutTask.Wait(10000) -or -not $Job.ErrTask.Wait(10000)) { throw "Output drain timed out: $($Job.Exe)" }
    $Job.Out.Flush(); $Job.Err.Flush()
    return [int]$rc
}
function Invoke-LunaProcess([string]$Exe,[string[]]$Arguments,[int]$Seconds,[string]$LogDir) {
    $id = [Guid]::NewGuid().ToString('N')
    $op = Join-Path $LogDir ('process-'+$id+'.log'); $ep = Join-Path $LogDir ('process-'+$id+'.err.log')
    $job = $null
    try {
        $job = Start-LunaProcess $Exe $Arguments $op $ep
        $rc = Complete-LunaProcess $job ($Seconds*1000)
        return @{ ExitCode=$rc; OutPath=$op; ErrPath=$ep }
    } finally {
        if ($job) { Close-LunaProcess $job }
        Write-Host "Process log: $op | $ep"
    }
}
function Test-LunaProcess([string]$LogDir) {
    $ps = Join-Path $PSHOME 'powershell.exe'
    foreach ($expected in @(0,17)) {
        $result = Invoke-LunaProcess $ps @('-NoLogo','-NoProfile','-NonInteractive','-Command',"[Console]::WriteLine('LUNA_PROCESS_OK'); [Console]::Error.WriteLine('LUNA_STDERR_OK'); exit $expected") 30 $LogDir
        if ($result.ExitCode -ne $expected -or (Get-Content -Raw -LiteralPath $result.OutPath) -notmatch 'LUNA_PROCESS_OK' -or (Get-Content -Raw -LiteralPath $result.ErrPath) -notmatch 'LUNA_STDERR_OK') { throw "Process self-test failed: expected $expected got $($result.ExitCode)" }
    }
    Write-Host 'LUNA_PROCESS_SELFTEST_OK (exit 0, exit 17, stdout, stderr)'
}
