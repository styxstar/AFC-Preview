# CI only: replaces the real bootstrap in a non-distributed smoke-test installer.
param([string]$Root,[string]$ConfigSource,[switch]$InstallPython)
$ErrorActionPreference='Stop'
$py=(Get-Command python.exe).Source
& $py -m venv --system-site-packages (Join-Path $Root 'venv')
if ($LASTEXITCODE -ne 0) { exit 1 }
$venv=Join-Path $Root 'venv\Scripts\python.exe'
$prepare=@((Join-Path $Root 'AFC2SetupPrepare.py'),$Root)
if ($ConfigSource) { $prepare+=$ConfigSource }
& $venv @prepare
if ($LASTEXITCODE -ne 0) { exit 1 }
& $venv (Join-Path $Root 'AFC2Portable.py') --stamp
if ($LASTEXITCODE -ne 0) { exit 1 }
Set-Content -LiteralPath (Join-Path $Root 'AFC2-Install-OK') -Value 'SMOKE-TEST-ONLY' -Encoding ascii
exit 0
