@echo off
cd /d "%~dp0"
if not exist ".afc-updates\runner.py" (
 echo No updater backup found.
 pause
 exit /b 1
)
echo Close all EDAPGui instances before continuing.
choice /M "Restore previous version"
if errorlevel 2 exit /b 0
powershell -NoProfile -Command "if (Get-CimInstance Win32_Process ^| Where-Object { $_.Name -match '^python(w|[0-9.]*)?\.exe$' -and $_.CommandLine -match 'EDAPGui\.py' }) { exit 1 }"
if errorlevel 1 (
 echo EDAPGui still running or process check failed.
 pause
 exit /b 1
)
"venv\Scripts\python.exe" ".afc-updates\runner.py" --worker "%CD%" rollback 0 ""
echo See .afc-updates\update.log if recovery failed.
pause
