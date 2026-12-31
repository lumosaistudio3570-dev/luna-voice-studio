# Run only on a newly restored Windows x64 VM, network adapters disconnected.
# This verifies the exact installer SHA256 and exercises the installed binary.
param([Parameter(Mandatory=$true)][string]$CandidateDir,[Parameter(Mandatory=$true)][string]$ReportDir,[ValidateRange(60,86400)][int]$QaTimeoutSeconds=14400)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'build_process.ps1')
$CandidateDir=(Resolve-Path -LiteralPath $CandidateDir).Path
$meta=Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $CandidateDir 'Build_Report.json') | ConvertFrom-Json
if($meta.build_id -notmatch '^[0-9a-f]{20}$' -or $meta.setup -notmatch '^LUNA_[A-Za-z0-9_.-]+_QA_Setup\.exe$'){throw 'Invalid candidate metadata'}
if(-not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64'){throw 'Windows x64 only'}
if(@(Get-NetAdapter | Where-Object Status -eq 'Up').Count -gt 0){throw 'Disconnect every active network adapter on the clean QA VM first'}
if($meta.installer_policy -eq 'LIGHTWEIGHT_EVERGREEN'){
    $key='SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
    $present=$false
    foreach($path in @('HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}',('HKLM:\'+$key),('HKCU:\'+$key))){
        $pv=(Get-ItemProperty -LiteralPath $path -Name pv -ErrorAction SilentlyContinue).pv
        if($pv -and $pv -ne '0.0.0.0'){$present=$true}
    }
    if(-not $present){throw 'Lightweight offline QA requires system Evergreen WebView2 already installed. Separately test online prerequisite install on a fresh VM without WebView2.'}
}
# Do not modify user data or claim that a previously used machine is clean.
foreach($rel in @('LUNA','LUNA Story Studio','LUNAVoiceStudio','Programs\LUNA Voice Studio QA')){if(Test-Path -LiteralPath (Join-Path $env:LOCALAPPDATA $rel)){throw ('Existing LUNA data; restore a fresh QA VM: '+$rel)}}
$setup=Join-Path $CandidateDir $meta.setup
if((Get-FileHash -Algorithm SHA256 -LiteralPath $setup).Hash.ToLowerInvariant() -ne $meta.setup_sha256){throw 'Installer hash mismatch'}
if(Test-Path -LiteralPath $ReportDir){throw 'Choose a new report directory'}
$ReportDir=[IO.Path]::GetFullPath($ReportDir);[void](New-Item -ItemType Directory -Path $ReportDir)
$install=Invoke-LunaProcess $setup @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/LOG='+ (Join-Path $ReportDir 'setup.log'))) 1800 $ReportDir
if($install.ExitCode -ne 0){throw ('Setup failed: '+$install.ExitCode)}
$exe=Join-Path $env:LOCALAPPDATA ('Programs\LUNA Voice Studio QA\'+$meta.build_id+'\LUNA Voice Studio.exe')
if(-not (Test-Path -LiteralPath $exe -PathType Leaf)){throw 'Installed executable missing'}
if($meta.scope -eq 'ON_DEMAND_QA'){
    $report=Join-Path $ReportDir 'Installed_Catalog_QA.json'
    $r=Invoke-LunaProcess $exe @('--on-demand-catalog-qa',$report) $QaTimeoutSeconds $ReportDir
    if($r.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $report)){throw ('Catalog QA failed: '+$r.ExitCode)}
    $q=Get-Content -Raw -Encoding UTF8 -LiteralPath $report | ConvertFrom-Json
    if($q.status -ne 'PASS_CATALOG_ONLY' -or $q.build_id -ne $meta.build_id -or $q.bundle_sha256 -ne $meta.bundle_sha256 -or $q.model_files -ne 0 -or $q.runtime_files -ne 0 -or $q.unique_visible_ids -le 0){throw 'Catalog evidence mismatch'}
    if($meta.patch -ge 31){
        $expectedPath=Join-Path $CandidateDir 'On_Demand_Report.json'
        if((Get-FileHash -Algorithm SHA256 -LiteralPath $expectedPath).Hash.ToLowerInvariant() -ne $meta.on_demand_report_sha256){throw 'Publisher catalog report hash mismatch'}
        $expected=Get-Content -Raw -Encoding UTF8 -LiteralPath $expectedPath | ConvertFrom-Json
        if($q.version -ne $meta.version -or $q.unique_visible_ids -ne $meta.visible_voice_count -or $q.unique_visible_ids -ne $expected.visible_voice_count -or @($q.ids).Count -ne @($expected.visible_ids).Count -or @(Compare-Object @($expected.visible_ids | Sort-Object) @($q.ids | Sort-Object) -CaseSensitive).Count -gt 0){throw 'Installed catalog differs from publisher clean catalog'}
    }
    if(@(Get-NetAdapter | Where-Object Status -eq 'Up').Count -gt 0){throw 'Network became active during QA'}
    Write-Host 'PASS_CATALOG_ONLY. Next: connect network, explicitly download selected voices, disconnect, generate fresh WAV. Not commercial approval.'
    return
}
$report=Join-Path $ReportDir 'Installed_Voice_QA.json'
$r=Invoke-LunaProcess $exe @('--offline-qa',$report) $QaTimeoutSeconds $ReportDir
if($r.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $report)){throw ('Installed technical QA failed: '+$r.ExitCode)}
$q=Get-Content -Raw -Encoding UTF8 -LiteralPath $report | ConvertFrom-Json
if($q.status -ne 'PASS_TECHNICAL' -or $q.build_id -ne $meta.build_id -or $q.bundle_sha256 -ne $meta.bundle_sha256 -or (@($q.voices).Count -ne @($meta.voices).Count)){throw 'Report identity/status mismatch'}
if(@(Compare-Object @($meta.voices | Sort-Object) @($q.voices.id | Sort-Object) -CaseSensitive).Count -gt 0){throw 'Voice list mismatch'}
foreach($v in @($q.voices)+@($q.mixed)){
    if($v.status -ne 'PASS' -or $v.file -notmatch '^audio/(\d{4,}|mixed)\.wav$'){throw 'Missing voice/mixed evidence'}
    if((Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $ReportDir $v.file)).Hash.ToLowerInvariant() -ne $v.sha256){throw 'Audio hash mismatch'}
}
if(@(Get-NetAdapter | Where-Object Status -eq 'Up').Count -gt 0){throw 'Network became active during QA'}
$evidence=@{schema=1;status='PASS_TECHNICAL_ONLY';setup_sha256=$meta.setup_sha256;build_id=$meta.build_id;os=(Get-CimInstance Win32_OperatingSystem).Caption;os_build=(Get-CimInstance Win32_OperatingSystem).BuildNumber;voice_report_sha256=(Get-FileHash -Algorithm SHA256 -LiteralPath $report).Hash.ToLowerInvariant();commercial_release_approved=$false;manual_checks_remaining=@('clean VM provenance','GUI launch and playback','human listening','long text and UI workflows','upgrade/uninstall','licenses and signing')}
$evidence | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $ReportDir 'Machine_QA.json')
Write-Host 'PASS_TECHNICAL_ONLY. Not commercial release approval.'
