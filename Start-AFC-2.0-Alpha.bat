@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 exit /b 1
if not exist "AFC2-Install-OK" goto firstsetup
if not exist "venv\Scripts\python.exe" goto repair
"venv\Scripts\python.exe" -c "import sys; assert sys.version_info[:2]==(3,11)" >AFC2-launch-check.log 2>&1
if errorlevel 1 goto repair
if not exist "AFC2Portable.py" goto repairprogram
"venv\Scripts\python.exe" AFC2Portable.py --program >>AFC2-launch-check.log 2>&1
if errorlevel 3 goto repairprogram
if errorlevel 2 goto repair
if errorlevel 1 goto repairprogram
goto launch

:firstsetup
if not exist "payload\AFC-update.zip" (
  echo Installation not completed. Use the full setup or portable bundle.
  pause
  exit /b 1
)
echo Prepare this AFC folder and its Python runtime? Internet may be required.
choice /C YN /M "Initialize AFC here"
if errorlevel 2 exit /b 1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-AFC2-Runtime.ps1" -InstallPython
if errorlevel 1 goto failed
goto launch

:repairprogram
type AFC2-launch-check.log
echo Program files are missing or damaged. Flight data stays unchanged.
choice /C YN /M "Repair AFC program files using the latest verified update"
if errorlevel 2 exit /b 1
if not exist "AFC2-Upgrade.ps1" (
  echo Download AFC2-Upgrade.ps1 from the latest AFC release and run it with -Repair.
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0AFC2-Upgrade.ps1" -Root "%~dp0." -Repair
if errorlevel 1 goto failed
goto launch

:repair
type AFC2-launch-check.log 2>nul
echo Python runtime check failed.
echo Only the Python environment will be rebuilt. Settings, logs and FCs stay.
choice /C YN /M "Repair runtime in this folder"
if errorlevel 2 exit /b 1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-AFC2-Runtime.ps1" -RepairRuntime -InstallPython
if errorlevel 1 goto failed

:launch
start "" "venv\Scripts\pythonw.exe" "%~dp0AFC2Portable.py" --launch
if errorlevel 1 goto failed
exit /b 0

:failed
echo AFC start or repair failed. See AFC2-launch-check.log, AFC2-startup.log or .afc2-updates\upgrade.log.
pause
exit /b 1
