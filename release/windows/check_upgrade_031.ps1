$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
Write-Host "Project: $root"
try {
    $v=Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $root 'config\voice_build_version.json') | ConvertFrom-Json
    $m=Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $root ('docs\PATCH_'+('{0:000}' -f [int]$v.patch)+'_INVENTORY.json')) | ConvertFrom-Json
    Write-Host ('Version: '+$v.version+' | Patch: '+$v.patch)
    if($v.version -ne $m.version -or $v.patch -ne $m.patch){throw 'Version mismatch'}
    $bad=0
    foreach($item in $m.files.PSObject.Properties){
        $path=Join-Path $root $item.Name
        if(-not (Test-Path -LiteralPath $path -PathType Leaf)){Write-Host ('MISSING '+$item.Name);$bad++;continue}
        if((Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash.ToLowerInvariant() -ne $item.Value){Write-Host ('DIFFERENT '+$item.Name);$bad++}
    }
    if($bad -gt 0){throw "$bad mismatched file(s). Back up custom code and reapply current PATCH."}
    Write-Host ('PATCH '+('{0:000}' -f [int]$v.patch)+' INTEGRITY OK | '+@($m.files.PSObject.Properties).Count+' files')
    Write-Host 'Use LUNA_BUILD_CENTER.bat in this exact project folder. Old installed EXE is not updated by a source patch.'
    exit 0
} catch {Write-Host ('BLOCKED: '+$_.Exception.Message);exit 1}
