# Bootstrap for Alpha 5, which has no supervisor updater yet.
# Run with AFC 2.0 and legacy AFC closed. Elite can stay open.
param([string]$Root,[string]$Tag,[switch]$Recover,[switch]$Repair)
$ErrorActionPreference='Stop'
if (!$Root) {
    $default=Join-Path $env:LOCALAPPDATA 'Programs\EDAPGui-AFC-2'
    $Root=Read-Host "AFC 2.0 installation directory [$default]"
    if (!$Root) {$Root=$default}
}
$Root=[IO.Path]::GetFullPath($Root.Trim('"'))
$python=Join-Path $Root 'venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python -PathType Leaf) -or !(Test-Path -LiteralPath (Join-Path $Root 'AFC2-Install-OK'))) {throw 'Not an AFC 2.0 installation.'}
if ($Recover) {
    $runner=Join-Path $Root '.afc2-updates\upgrade-runner.py'
    if (!(Test-Path -LiteralPath $runner)) {throw 'No recovery runner found.'}
    & $python $runner --root $Root --recover
    exit $LASTEXITCODE
}
$gh=(Get-Command gh.exe -ErrorAction SilentlyContinue).Source
if (!$gh) {$gh=Join-Path $env:ProgramFiles 'GitHub CLI\gh.exe'}
if (!(Test-Path -LiteralPath $gh)) {throw 'GitHub CLI is required (gh auth login).'}
if (!$Tag) {
    $releases=& $gh release list --repo styxstar/EDAPGui-AFC-2 --limit 50 --json tagName,isDraft
    if ($LASTEXITCODE -ne 0) {throw 'GitHub release check failed.'}
    $latest=($releases | ConvertFrom-Json | Where-Object { !$_.isDraft -and $_.tagName -match '^v2\.0\.0-alpha\.\d+$' } | Sort-Object { [int]($_.tagName -split '\.')[-1] } -Descending | Select-Object -First 1)
    if (!$latest) {throw 'No AFC alpha release found.'}
    $Tag=$latest.tagName
}
if ($Tag -notmatch '^v2\.0\.0-alpha\.\d+$') {throw 'Invalid version tag.'}
$work=Join-Path $Root ('.afc2-updates\download-'+[guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work -Force | Out-Null
& $gh release download $Tag --repo styxstar/EDAPGui-AFC-2 --pattern 'AFC-update.zip*' --dir $work
if ($LASTEXITCODE -ne 0) {throw 'GitHub download failed. Check gh auth status.'}
$zip=Join-Path $work 'AFC-update.zip'
$hash=(Get-Content -LiteralPath "$zip.sha256" -Raw).Trim().Split()[0].ToLower()
if ($hash -notmatch '^[a-f0-9]{64}$' -or (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLower() -ne $hash) {throw 'SHA256 mismatch.'}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive=[IO.Compression.ZipFile]::OpenRead($zip)
$runner=Join-Path $Root '.afc2-updates\upgrade-runner.py'
try {
    $entry=$archive.GetEntry('AFC2Upgrade.py')
    if (!$entry -or $entry.Length -gt 1000000) {throw 'Update runner missing.'}
    [IO.Compression.ZipFileExtensions]::ExtractToFile($entry,$runner,$true)
} finally {$archive.Dispose()}
$argsList=@($runner,'--root',$Root,'--archive',$zip)
if ($Repair) {$argsList+='--repair'}
& $python @argsList
if ($LASTEXITCODE -ne 0) {throw 'AFC 2.0 update failed. See .afc2-updates\upgrade.log.'}
Write-Host 'AFC 2.0 updated. Start it using the existing shortcut.' -ForegroundColor Green
