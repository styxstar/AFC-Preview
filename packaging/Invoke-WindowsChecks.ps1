param(
    [Parameter(Mandatory=$true)][ValidateSet('Compile','Smoke','Runtime')][string]$Stage,
    [Parameter(Mandatory=$true)][string]$BuildRoot,
    [string]$RepositoryRoot=(Split-Path -Parent $PSScriptRoot)
)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
if ($env:OS -ne 'Windows_NT') { throw 'These checks require Windows.' }
$previewBuild=[IO.Path]::GetFullPath($BuildRoot)
$previewSource=[IO.Path]::GetFullPath($RepositoryRoot)
$previewReports=Join-Path $previewBuild 'reports'
$previewSpec=Join-Path $previewBuild 'inno\AFC-Preview-Setup.iss'
$previewInstallerName='AFC-Preview-2.0.0-alpha.52-Setup.exe'

function Invoke-Checked {
    param([string]$Exe,[string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed ($LASTEXITCODE): $Exe" }
}
function Write-Report {
    param([string]$Name,[hashtable]$Data)
    $Data['stage']=$Name
    $Data['windows']=$true
    $Data['utc']=[DateTime]::UtcNow.ToString('o')
    $Data['public_commit']=$env:GITHUB_SHA
    $json=$Data | ConvertTo-Json -Depth 12
    Set-Content -LiteralPath (Join-Path $previewReports "$Name.json") -Value $json -Encoding utf8
    Write-Output $json
}
function Run-Setup {
    param([string]$Exe,[string]$Destination,[string]$Log)
    $arguments=@('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/DIR="'+$Destination+'"'),('/LOG="'+$Log+'"'))
    $process=Start-Process -WindowStyle Hidden -FilePath $Exe -ArgumentList $arguments -Wait -PassThru
    return $process.ExitCode
}

if ($Stage -eq 'Compile') {
    $stagedPDFs=@(Get-ChildItem -LiteralPath (Join-Path $previewBuild 'inno\alpha') -Filter '*.pdf' -File -Recurse)
    if ($stagedPDFs.Count -ne 0 -or (Test-Path -LiteralPath (Join-Path $previewBuild 'inno\alpha\Dokumentation'))) {
        throw 'Program installer staging must not contain PDF manuals.'
    }
    foreach ($script in @(
        (Join-Path $previewBuild 'inno\alpha\Install-AFC2-Runtime.ps1'),
        (Join-Path $previewBuild 'inno\alpha\Install-AFC2-Smoke.ps1'),
        (Join-Path $previewBuild 'inno\alpha\AFC2-Upgrade.ps1')
    )) {
        $tokens=$null; $parseErrors=$null
        [void][System.Management.Automation.Language.Parser]::ParseFile($script,[ref]$tokens,[ref]$parseErrors)
        if ($parseErrors.Count) { $parseErrors | Format-List; throw 'Original PowerShell syntax check failed.' }
    }
    $compiler=Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
    if (!(Test-Path -LiteralPath $compiler -PathType Leaf)) {
        Invoke-Checked 'choco.exe' @('install','innosetup','-y','--no-progress')
    }
    if (!(Test-Path -LiteralPath $compiler -PathType Leaf)) { throw 'Inno Setup 6 compiler not found.' }
    $production=Join-Path $previewBuild 'inno\setup-out'
    $smoke=Join-Path $previewBuild 'inno\smoke-out'
    Invoke-Checked $compiler @("/O$production",$previewSpec)
    Invoke-Checked $compiler @('/DSmokeSetup',"/O$smoke",'/FAFC-Preview-Smoke',$previewSpec)
    $productionExe=Join-Path $production $previewInstallerName
    $smokeExe=Join-Path $smoke 'AFC-Preview-Smoke.exe'
    if (!(Test-Path $productionExe) -or !(Test-Path $smokeExe)) { throw 'Expected compiler outputs missing.' }
    Copy-Item -LiteralPath $productionExe -Destination (Join-Path $previewBuild ('release\'+$previewInstallerName))
    Write-Report 'compile' @{
        passed=$true; compiler_version=(Get-Item $compiler).VersionInfo.FileVersion;
        production_exe_sha256=(Get-FileHash $productionExe -Algorithm SHA256).Hash.ToLowerInvariant();
        smoke_exe_sha256=(Get-FileHash $smokeExe -Algorithm SHA256).Hash.ToLowerInvariant();
        production_uses_original_bootstrap=$true; smoke_bootstrap_not_distributed=$true; packaged_PDFs=0
    }
    exit 0
}

if ($Stage -eq 'Smoke') {
    $setup=Join-Path $previewBuild 'inno\smoke-out\AFC-Preview-Smoke.exe'
    $target=Join-Path $env:RUNNER_TEMP ('AFC Preview setup smoke '+[guid]::NewGuid().ToString('N'))
    $log=Join-Path $previewReports 'setup-smoke-install.log'
    $exitCode=Run-Setup $setup $target $log
    if ($exitCode -ne 0) {
        if (Test-Path $log) { Get-Content -LiteralPath $log -Tail 160 }
        throw "Smoke installation failed: $exitCode"
    }
    $required=@('AFC2-Install-OK','AFC2Portable.py','afc2-runtime-location.json',
        'flight-computers\A\EDAPGui.py','flight-computers\B\EDAPGui.py',
        'flight-computers\A\AFC2Standby.py','flight-computers\B\AFC2Standby.py',
        'flight-computers\A\AFC2CaptureReady.py','flight-computers\B\AFC2CaptureReady.py',
        'flight-computers\A\AFCRollShadow.py','flight-computers\B\AFCRollShadow.py',
        'venv\Scripts\pythonw.exe','unins000.exe')
    foreach ($name in $required) {
        if (!(Test-Path -LiteralPath (Join-Path $target $name) -PathType Leaf)) { throw "Missing installed file: $name" }
    }
    if ((Get-Content -LiteralPath (Join-Path $target 'AFC2-Install-OK') -Raw).Trim() -ne 'SMOKE-TEST-ONLY') {
        throw 'Smoke bootstrap was not the expected test-only original.'
    }
    $pdfs=@(Get-ChildItem -LiteralPath $target -Filter '*.pdf' -File -Recurse)
    if ($pdfs.Count -ne 0 -or (Test-Path -LiteralPath (Join-Path $target 'Dokumentation'))) {
        throw 'Program installer unexpectedly installed PDF manuals.'
    }
    if ((Test-Path (Join-Path $target 'flight-computers\SRS')) -or (Test-Path (Join-Path $target 'flight-computers\VSS'))) {
        throw 'Base installer unexpectedly installed an optional module.'
    }
    $sentinel=Join-Path $target 'local-user-data.txt'
    Set-Content -LiteralPath $sentinel -Value 'preserve' -Encoding ascii
    $again=Run-Setup $setup $target (Join-Path $previewReports 'setup-smoke-refusal.log')
    if ($again -eq 0) { throw 'Existing nonempty installation directory was not rejected.' }
    if ((Get-Content -LiteralPath $sentinel -Raw).Trim() -ne 'preserve') { throw 'Existing user data changed.' }
    $localData=Join-Path $target 'flight-computers\A\configs\test-local.json'
    Set-Content -LiteralPath $localData -Value '{}' -Encoding ascii
    $uninstall=Start-Process -WindowStyle Hidden -FilePath (Join-Path $target 'unins000.exe') -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART') -Wait -PassThru
    if ($uninstall.ExitCode -ne 0 -or !(Test-Path -LiteralPath $localData)) {
        throw 'Uninstall failed or did not preserve locally created FC data.'
    }
    Write-Report 'smoke' @{
        passed=$true; original_smoke_bootstrap=$true; fresh_installation=$true;
        nonempty_directory_refused=$true; user_data_preserved_on_refusal=$true;
        uninstall_preserves_generated_FC_data=$true; installed_PDFs=0;
        no_SRS_or_VSS_installed=$true; no_supervisor_or_flightcomputer_launched=$true;
        limitation='Installer control flow uses the original CI-only bootstrap; full production bootstrap is checked separately.'
    }
    exit 0
}

if ($Stage -eq 'Runtime') {
    Invoke-Checked 'python.exe' @('-c','import sys,struct,tkinter; assert sys.version_info[:2]==(3,11) and struct.calcsize("P")==8; print(sys.version)')
    $target=Join-Path $env:RUNNER_TEMP ('AFC Preview runtime '+[guid]::NewGuid().ToString('N'))
    Copy-Item -LiteralPath (Join-Path $previewBuild 'AFC-Preview-Alpha52') -Destination $target -Recurse
    $runtime=Join-Path $target 'Install-AFC2-Runtime.ps1'
    try {
        # Original bootstrap: creates its own venv, reads original UTF-16
        # requirements, installs dependencies, pip-checks, imports and loads
        # the two bundled YOLO models. No --launch or flight action is used.
        Invoke-Checked 'powershell.exe' @('-NoProfile','-ExecutionPolicy','Bypass','-File',$runtime,'-Root',$target)
    } finally {
        $log=Join-Path $target 'AFC2-install.log'
        if (Test-Path -LiteralPath $log) {
            Copy-Item -LiteralPath $log -Destination (Join-Path $previewReports 'runtime-install.log')
            Get-Content -LiteralPath $log -Tail 120
        }
    }
    $marker=(Get-Content -LiteralPath (Join-Path $target 'AFC2-Install-OK') -Raw).Trim()
    if ($marker -ne '2.0.0-alpha.52') { throw 'Production bootstrap did not write the Alpha52 success marker.' }
    $python=Join-Path $target 'venv\Scripts\python.exe'
    Invoke-Checked $python @((Join-Path $target 'AFC2Portable.py'),'--program')
    $packageJson=& $python -m pip list --format=json --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) { throw 'Could not record installed package versions.' }
    $packages=($packageJson -join "`n") | ConvertFrom-Json
    Set-Content -LiteralPath (Join-Path $previewReports 'runtime-packages.json') -Value ($packages | ConvertTo-Json -Depth 4) -Encoding utf8
    if ((Test-Path (Join-Path $target 'flight-computers\SRS')) -or (Test-Path (Join-Path $target 'flight-computers\VSS'))) {
        throw 'Production bootstrap unexpectedly installed an optional module.'
    }
    Write-Report 'runtime' @{
        passed=$true; original_bootstrap=$true; marker=$marker;
        python='3.11 x64 with tkinter'; original_UTF16_requirements=$true;
        pip_check=$true; imports_and_bundled_YOLO_model_loads=$true;
        original_Portable_program_check=$true; no_SRS_or_VSS_installed=$true;
        no_supervisor_or_flightcomputer_launched=$true;
        windows_capture=@($packages | Where-Object { ($_.name -replace '_','-') -eq 'windows-capture' });
        limitation='No Elite instance, capture stream, native AFC GUI or live flight is exercised.'
    }
    exit 0
}
