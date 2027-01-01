param([string]$Root=$PSScriptRoot,[string]$ConfigSource,[switch]$InstallPython,[switch]$RepairRuntime)
$ErrorActionPreference='Stop'
function Invoke-Checked {
    param([string]$Exe,[string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed (exit $LASTEXITCODE): $Exe" }
}
function Test-PythonCandidate {
    param([string]$Exe,[switch]$Launcher)
    if (!$Exe -or $Exe -match '(?i)\\Microsoft\\WindowsApps\\') { return $null }
    if (!(Test-Path -LiteralPath $Exe -PathType Leaf)) { return $null }
    # Missing launcher version and Store aliases are ordinary detection failures.
    $ErrorActionPreference='Continue'
    try {
        $argsList=@()
        if ($Launcher) { $argsList+= '-3.11' }
        $argsList+=@('-c',"import sys,struct,tkinter; assert sys.version_info[:2]==(3,11) and struct.calcsize('P')==8; print(sys.executable)")
        $out=& $Exe @argsList 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) {
            $candidate=[string]($out | Select-Object -Last 1)
            if (Test-Path -LiteralPath $candidate -PathType Leaf) { return $candidate }
        }
    } catch { return $null }
    return $null
}
function Find-Python {
    # Prefer actual installation paths, including newly installed Python before PATH refresh.
    $paths=@("$env:LOCALAPPDATA\Programs\Python\Python311\python.exe","$env:ProgramFiles\Python311\python.exe")
    foreach ($key in @('HKCU:\Software\Python\PythonCore\3.11\InstallPath','HKLM:\Software\Python\PythonCore\3.11\InstallPath')) {
        if (Test-Path -LiteralPath $key) {
            $item=Get-Item -LiteralPath $key
            $exe=$item.GetValue('ExecutablePath')
            if ($exe) { $paths+=$exe }
            $dir=$item.GetValue('')
            if ($dir) { $paths+=(Join-Path $dir 'python.exe') }
        }
    }
    foreach ($p in $paths) {
        $found=Test-PythonCandidate $p
        if ($found) { return $found }
    }
    foreach ($launcher in @(Get-Command py.exe -All -ErrorAction SilentlyContinue)) {
        $found=Test-PythonCandidate $launcher.Source -Launcher
        if ($found) { return $found }
    }
    foreach ($cmd in @(Get-Command python.exe -All -ErrorAction SilentlyContinue)) {
        $found=Test-PythonCandidate $cmd.Source
        if ($found) { return $found }
    }
    return $null
}
function Install-Winget([string]$id) {
    $w=Get-Command winget.exe -ErrorAction SilentlyContinue
    if (!$w) { throw "winget unavailable. Install $id manually and restart setup." }
    Invoke-Checked $w.Source @('install','--id',$id,'--exact','--accept-package-agreements','--accept-source-agreements')
}

$transcript=$false
$backup=$null
$creating=$false
$guard=$null
try {
    $root=[IO.Path]::GetFullPath($Root)
    $environment=Join-Path $root 'venv'
    $marker=Join-Path $root 'AFC2-Install-OK'
    $repairLog=Join-Path $root 'AFC2-runtime-repair.log'
    if ($RepairRuntime) {
        if (!(Test-Path -LiteralPath $marker -PathType Leaf)) { throw 'Runtime repair requires a prepared AFC 2.0 installation.' }
        $slots=@('A','B')
        $registry=Join-Path $root 'afc2-modules.json'
        if (Test-Path -LiteralPath $registry) {
            $data=Get-Content -LiteralPath $registry -Raw | ConvertFrom-Json
            if ($data.protocol -ne 1 -or !$data.slots) {throw 'Invalid module registry'}
            $slots=@($data.slots)
        }
        foreach ($slot in $slots) {
            if ($slot -notmatch '^[A-Z][A-Z0-9_-]{0,15}$') {throw 'Invalid module ID'}
        }
        $mutexNames=@('Local\AFC2AlphaFlightComputer')+@($slots | ForEach-Object {'Local\AFC2AlphaFlightComputer'+$_})
        foreach ($name in $mutexNames) {
            try { $other=[System.Threading.Mutex]::OpenExisting($name); $other.Dispose(); throw "Close flight computers before repair." }
            catch [System.Threading.WaitHandleCannotBeOpenedException] {}
        }
        $created=$false
        $guard=[System.Threading.Mutex]::new($false,'Local\AFC2AlphaSupervisor',[ref]$created)
        if (!$created) { throw 'Close the supervisor before runtime repair.' }
        Start-Transcript -Path $repairLog -Append | Out-Null
    } else {
        if (!(Test-Path -LiteralPath (Join-Path $root 'payload\AFC-update.zip') -PathType Leaf)) { throw 'Bundled engine is missing.' }
        if ((Test-Path -LiteralPath $marker) -or (Test-Path -LiteralPath $environment) -or (Test-Path -LiteralPath (Join-Path $root 'flight-computers'))) { throw 'Existing installation or incomplete setup detected. Choose a new empty directory or repair a complete installation.' }
        Start-Transcript -Path (Join-Path $root 'AFC2-install.log') -Force | Out-Null
    }
    $transcript=$true
    Write-Host "AFC 2.0 - $root" -ForegroundColor Cyan
    $py=Find-Python
    if (!$py -and $ConfigSource) {
        $py=Test-PythonCandidate (Join-Path $ConfigSource 'venv\Scripts\python.exe')
    }
    if (!$py) {
        if (!$InstallPython) { throw 'Python 3.11 x64 not found. Enable installation of Python in the setup assistant.' }
        Write-Host 'Installing Python 3.11 x64 using winget...'
        Install-Winget 'Python.Python.3.11'
        $py=Find-Python
    }
    if (!$py) { throw 'Python 3.11 x64 not found after setup. Reopen setup after Python installation.' }
    Write-Host "Python: $py"
    Write-Host 'Creating separate AFC 2.0 Python environment...'
    if ($RepairRuntime -and (Test-Path -LiteralPath $environment)) {
        $backup=Join-Path $root ('venv-previous-'+[guid]::NewGuid().ToString('N'))
        Move-Item -LiteralPath $environment -Destination $backup
    }
    $creating=$true
    Invoke-Checked $py @('-m','venv',$environment)
    $venv=Join-Path $root 'venv\Scripts\python.exe'
    Invoke-Checked $venv @('-m','pip','install','--disable-pip-version-check','psutil==7.2.2')
    if (!$RepairRuntime) {
        Write-Host 'Verifying payload and preparing both flight computers...'
        $prepare=@((Join-Path $root 'AFC2SetupPrepare.py'),$root)
        if ($ConfigSource) {$prepare+=$ConfigSource}
        Invoke-Checked $venv $prepare
    }
    Write-Host 'Installing required flight software libraries. Internet connection required.'
    Invoke-Checked $venv @('-m','pip','install','--disable-pip-version-check','-r',(Join-Path $root 'flight-computers\A\requirements.txt'),'windows-capture')
    Invoke-Checked $venv @('-m','pip','check')
    Set-Location -LiteralPath (Join-Path $root 'flight-computers\A')
    Invoke-Checked $venv @('-c',"import tkinter,cv2,torch,paddle,paddleocr,win32gui,windows_capture,ultralytics; from windows_capture import WindowsCapture; import ED_AP; from ultralytics import YOLO; YOLO('Yolo/compass-model/weights/best.pt'); YOLO('Yolo/target-model/weights/best.pt'); print('Runtime and model checks passed')")
    Set-Location -LiteralPath $root
    Invoke-Checked $venv @((Join-Path $root 'AFC2Portable.py'),'--stamp')
    if (!$RepairRuntime) {
        # The bundled supervisor declares the version, not the host path.
        $code=Get-Content -LiteralPath (Join-Path $root 'AFCAlphaSupervisor.py') -Raw
        if ($code -notmatch '(?m)^VERSION="(2\.0\.0-alpha\.\d+)"') { throw 'Bundled version missing.' }
        Set-Content -LiteralPath $marker -Value $Matches[1] -Encoding ascii
    }
    $creating=$false
    if ($backup) {
        try { Remove-Item -LiteralPath $backup -Recurse -Force } catch { Write-Warning "Old runtime retained at $backup" }
    }
    Write-Host 'AFC 2.0 runtime ready.' -ForegroundColor Green
    exit 0
} catch {
    Write-Host "Installation failed: $_" -ForegroundColor Red
    if ($RepairRuntime -and $creating) {
        try {
            Set-Location -LiteralPath $root
            if (Test-Path -LiteralPath $environment) { Remove-Item -LiteralPath $environment -Recurse -Force }
            if ($backup -and (Test-Path -LiteralPath $backup)) { Move-Item -LiteralPath $backup -Destination $environment }
        } catch { Write-Warning "Runtime rollback needs attention: $_. Backup: $backup" }
    }
    Write-Host 'See AFC2-install.log or AFC2-runtime-repair.log. Flight computer data is not removed.'
    exit 1
} finally {
    if ($transcript) { Stop-Transcript | Out-Null }
    if ($guard) { $guard.Dispose() }
}
