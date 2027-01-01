@echo off
setlocal
set "ROOT=D:\Tools\Elite\EDAPGui-AFC"
if not exist "%ROOT%\EDAPGui.py" goto fail
if not exist "%ROOT%\venv\Scripts\python.exe" goto fail
if not exist "%~dp0AFC-update.zip" goto fail
if not exist "%~dp0AFC-update.zip.sha256" goto fail
echo Close all EDAPGui instances before continuing.
choice /M "Install AFC 0.1.15 into %ROOT%"
if errorlevel 2 exit /b 0
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; if (Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^python(w|[0-9.]*)?\.exe$' -and $_.CommandLine -match 'EDAPGui\.py' }) { exit 1 }"
if errorlevel 1 goto fail
"%ROOT%\venv\Scripts\python.exe" "%~dp0Install-AFC.py" "%ROOT%" "%~dp0AFC-update.zip"
if errorlevel 1 goto fail
echo Installation completed. Start EDAPGui normally.
pause
exit /b 0
:fail
echo Installation not completed. Read the error above.
pause
exit /b 1
