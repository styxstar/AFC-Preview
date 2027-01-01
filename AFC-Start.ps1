param([ValidateSet('adaptive','legacy','no-widget')][string]$Mode='adaptive',[switch]$Console)
$ErrorActionPreference='Stop'
try {
    Set-Location -LiteralPath $PSScriptRoot
    if (!(Test-Path -LiteralPath 'AFC-Install-OK')) { throw 'Installation not completed successfully.' }
    $running = @(Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^python(w|[0-9.]*)?\.exe$' -and $_.CommandLine -match '(?i)EDAPGui\.py' })
    if ($running.Count -gt 0) { throw 'Another EDAPGui is running. Close it first.' }
    $env:EDAP_AFC_DISABLED = if ($Mode -eq 'legacy') {'1'} else {'0'}
    $env:EDAP_AFC_WIDGET_DISABLED = if ($Mode -eq 'no-widget') {'1'} else {'0'}
    if ($Console) { & '.\venv\Scripts\python.exe' EDAPGui.py; exit $LASTEXITCODE }
    $exe = Join-Path $PSScriptRoot 'venv\Scripts\pythonw.exe'
    if (!(Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'pythonw.exe missing; use Start-AFC-Diagnose.bat.' }
    Start-Process -FilePath $exe -ArgumentList 'EDAPGui.py' -WorkingDirectory $PSScriptRoot
    exit 0
} catch {
    $msg = "AFC startup failed: $_"
    Add-Content -LiteralPath (Join-Path $PSScriptRoot 'afc_console.log') -Value $msg
    if ($Console) { Write-Host $msg -ForegroundColor Red } else { $ws=New-Object -ComObject WScript.Shell; [void]$ws.Popup($msg,0,'EDAPGui AFC',16) }
    exit 1
}
