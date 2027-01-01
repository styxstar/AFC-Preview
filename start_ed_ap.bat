@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0AFC-Start.ps1" -Mode adaptive
if errorlevel 1 pause
