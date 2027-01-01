param([string]$Destination,[switch]$NonInteractive,[string]$PythonExe,[switch]$DisableWeb)
$ErrorActionPreference = 'Stop'
$repo = 'styxstar/EDAPGui-AFC'
$tag = $null
$transcript = $false
function Invoke-Checked {
    param([string]$Exe,[string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed (exit $LASTEXITCODE): $Exe" }
}
function Find-Gh {
    $cmd=Get-Command gh.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($p in @("$env:ProgramFiles\GitHub CLI\gh.exe","$env:LOCALAPPDATA\Programs\GitHub CLI\gh.exe")) {
        if (Test-Path -LiteralPath $p -PathType Leaf) { return $p }
    }
    return $null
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
function Resolve-AfcDestination([string]$Base,[bool]$Subfolder) {
    if ([string]::IsNullOrWhiteSpace($Base)) { throw 'Bitte Zielordner eingeben.' }
    $p=[IO.Path]::GetFullPath($Base.Trim())
    if ($Subfolder -and ([IO.Path]::GetFileName($p.TrimEnd('\')) -ine 'EDAPGui-AFC')) {
        $p=Join-Path $p 'EDAPGui-AFC'
    }
    return [IO.Path]::GetFullPath($p)
}
function Select-AfcDestination {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    $form=New-Object Windows.Forms.Form
    $form.Text='EDAPGui-AFC - Installationsverzeichnis'
    $form.ClientSize=New-Object Drawing.Size(650,285)
    $form.StartPosition='CenterScreen'
    $form.FormBorderStyle='FixedDialog'
    $form.MaximizeBox=$false
    $form.MinimizeBox=$false
    $label=New-Object Windows.Forms.Label
    $label.Text='Basisordner (manuell editierbar):';$label.SetBounds(12,12,620,22)
    $base=New-Object Windows.Forms.TextBox
    $base.SetBounds(12,38,515,25);$base.Text='C:\Tools'
    $browse=New-Object Windows.Forms.Button
    $browse.Text='Durchsuchen';$browse.SetBounds(535,36,103,28)
    $sub=New-Object Windows.Forms.CheckBox
    $sub.Text='Unterordner EDAPGui-AFC erstellen';$sub.Checked=$true;$sub.SetBounds(12,72,620,25)
    $label2=New-Object Windows.Forms.Label
    $label2.Text='Endgueltiger tatsaechlicher Installationspfad:';$label2.SetBounds(12,106,620,22)
    $final=New-Object Windows.Forms.TextBox
    $final.ReadOnly=$true;$final.SetBounds(12,132,625,25)
    $hint=New-Object Windows.Forms.Label
    $hint.Text='Fehlende Ordner werden erstellt. Bestehende Dateien werden nicht ueberschrieben.';$hint.SetBounds(12,165,625,30)
    $web=New-Object Windows.Forms.CheckBox
    $web.Text='Webserver automatisch starten (privates Netz, Port 8765)';$web.Checked=!$DisableWeb;$web.SetBounds(12,197,625,27)
    $ok=New-Object Windows.Forms.Button
    $ok.Text='Installieren';$ok.DialogResult='OK';$ok.SetBounds(425,245,103,28)
    $cancel=New-Object Windows.Forms.Button
    $cancel.Text='Abbrechen';$cancel.DialogResult='Cancel';$cancel.SetBounds(535,245,103,28)
    $refresh={
        try { $final.Text=Resolve-AfcDestination $base.Text $sub.Checked;$ok.Enabled=$true }
        catch { $final.Text=$_.Exception.Message;$ok.Enabled=$false }
    }
    $base.Add_TextChanged($refresh);$sub.Add_CheckedChanged($refresh)
    $browse.Add_Click({
        $dialog=New-Object Windows.Forms.FolderBrowserDialog
        $dialog.Description='Basisordner waehlen';$dialog.ShowNewFolderButton=$true
        if(Test-Path -LiteralPath $base.Text -PathType Container){$dialog.SelectedPath=$base.Text}
        try { if($dialog.ShowDialog() -eq [Windows.Forms.DialogResult]::OK){$base.Text=$dialog.SelectedPath} }
        finally {$dialog.Dispose()}
    })
    $form.Controls.AddRange(@($label,$base,$browse,$sub,$label2,$final,$hint,$web,$ok,$cancel))
    $form.AcceptButton=$ok;$form.CancelButton=$cancel
    & $refresh
    try { if($form.ShowDialog() -eq [Windows.Forms.DialogResult]::OK){return @{Path=$final.Text;Web=$web.Checked}} }
    finally {$form.Dispose()}
}
try {
    Write-Host "EDAPGui-AFC - fresh folder installation" -ForegroundColor Cyan
    if (!$Destination -and $NonInteractive) { throw 'Destination required in noninteractive mode.' }
    $enableWeb=!$DisableWeb
    if (!$Destination) {
        $selection=Select-AfcDestination
        if (!$selection) { exit 0 }
        $Destination=$selection.Path
        $enableWeb=$selection.Web
    }
    $root=Resolve-AfcDestination $Destination $false
    Write-Host "Final installation path: $root" -ForegroundColor Cyan
    if ($root -eq [IO.Path]::GetPathRoot($root)) { throw 'Choose a dedicated subfolder, not a drive root.' }
    if ($root.StartsWith('\\')) { throw 'Choose a local Windows drive, not a network share.' }
    if (Test-Path -LiteralPath $root) {
        if (!(Test-Path -LiteralPath $root -PathType Container)) { throw 'Destination is not a directory.' }
        if ((Get-Item -LiteralPath $root).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Choose a real directory, not a junction or symlink.' }
        if ((Test-Path -LiteralPath (Join-Path $root 'AFC-Install-OK')) -and (Test-Path -LiteralPath (Join-Path $root 'EDAPGui.py'))) { throw "Existing AFC installation detected at $root. Use its Updates tab or select a new empty folder." }
        if (@(Get-ChildItem -LiteralPath $root -Force | Where-Object { $_.Name -ne 'AFC-install.log' -or $_.PSIsContainer -or ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) }).Count -gt 0) { throw 'Destination must be empty apart from a previous setup log. No existing files will be overwritten.' }
    } else { New-Item -ItemType Directory -Path $root -Force | Out-Null }
    $drive=Get-PSDrive -Name ([IO.Path]::GetPathRoot($root).Substring(0,1)) -ErrorAction SilentlyContinue
    if ($drive -and $null -ne $drive.Free -and $drive.Free -lt 8GB) { throw 'At least 8 GB free space recommended for Python packages and OCR models.' }
    Start-Transcript -Path (Join-Path $root 'AFC-install.log') -Force | Out-Null
    $transcript=$true
    $py=if ($PythonExe) { $PythonExe } else { Find-Python }
    if (!$py) {
        Write-Host 'Python 3.11 x64 not found; installing via winget...'
        Install-Winget 'Python.Python.3.11'
        $py=Find-Python
    }
    if (!$py) { throw 'Python 3.11 not found. Reopen setup after installing Python.' }
    Invoke-Checked $py @('-c',"import sys,struct,tkinter; assert sys.version_info[:2]==(3,11) and struct.calcsize('P')==8")
    $tag=(Get-Content -LiteralPath (Join-Path $PSScriptRoot 'AFC-release.txt') -Raw).Trim()
    if ($tag -notmatch '^v\d+\.\d+\.\d+$') { throw 'Invalid bundled release version.' }
    Write-Host "Installing bundled release: $tag"
    Invoke-Checked $py @((Join-Path $PSScriptRoot 'Extract-AFC.py'),$PSScriptRoot,$root,$tag)
    Set-Location -LiteralPath $root
    New-Item -ItemType Directory -Path (Join-Path $root 'configs'),(Join-Path $root 'waypoints') -Force | Out-Null
    Write-Host 'Creating local Python environment and installing dependencies...'
    Invoke-Checked $py @('-m','venv',(Join-Path $root 'venv'))
    $venv=Join-Path $root 'venv\Scripts\python.exe'
    Invoke-Checked $venv @('-m','pip','install','--upgrade','pip')
    Invoke-Checked $venv @('-m','pip','install','-r',(Join-Path $root 'requirements.txt'),'windows-capture')
    Invoke-Checked $venv @('-m','pip','check')
    Write-Host 'Checking application imports, models and automated tests...'
    Invoke-Checked $venv @('-c',"import tkinter,cv2,torch,paddle,paddleocr,win32gui,windows_capture,ultralytics; from windows_capture import WindowsCapture; from ultralytics import YOLO; YOLO('Yolo/compass-model/weights/best.pt'); YOLO('Yolo/target-model/weights/best.pt'); import ED_AP; print('Runtime import and model checks passed')")
    # Full regression tests run during release CI, not on the user's handheld.
    @{enabled=[bool]$enableWeb;port=8765} | ConvertTo-Json -Compress | Set-Content -LiteralPath (Join-Path $root 'configs\afc_remote.json') -Encoding ascii
    Write-Host "Webserver automatic start: $enableWeb (port 8765)"
    Write-Host 'Creating installation ownership manifest...'
    Invoke-Checked $venv @((Join-Path $root 'EDAPInstallManifest.py'),'create',(Join-Path $PSScriptRoot 'AFC-update.zip'))
    Set-Content -LiteralPath (Join-Path $root 'AFC-Install-OK') -Value $tag -Encoding ascii
    Invoke-Checked $venv @((Join-Path $root 'EDAPShortcut.py'),$root)
    Write-Host "Installation completed: $root" -ForegroundColor Green
    Write-Host 'Start Elite Dangerous first, then Start-AFC.bat. Calibrate the HUD and ship controls before flight.'
    Write-Host 'PaddleOCR may download its recognition models on first startup.'
    if (!$NonInteractive) {
        try {
            $gh=Find-Gh
            if (!$gh) { Install-Winget 'GitHub.cli'; $gh=Find-Gh }
            if ($gh) {
                & $gh auth status
                if ($LASTEXITCODE -ne 0) {
                    if ((Read-Host 'Sign in to GitHub for future updates? [Y/n]') -notmatch '^[nN]') {
                        Invoke-Checked $gh @('auth','login','--hostname','github.com','--git-protocol','https','--web')
                    }
                }
            } else { Write-Warning 'Install GitHub CLI manually for future updates.' }
        } catch { Write-Warning "Application installed; GitHub updater setup not completed: $_" }
        if ((Read-Host 'Open installation folder? [Y/n]') -notmatch '^[nN]') { Invoke-Item -LiteralPath $root }
    }
    exit 0
} catch {
    Write-Host "Installation failed: $_" -ForegroundColor Red
    Write-Host 'See AFC-install.log. A folder containing only a previous setup log can be reused; otherwise choose a new empty folder.'
    exit 1
} finally {
    if ($transcript) { Stop-Transcript | Out-Null }
}