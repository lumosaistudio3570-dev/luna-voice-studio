# Native GUI starts without Python.
& (Join-Path $PSScriptRoot 'native_build_center.ps1')
exit $LASTEXITCODE
