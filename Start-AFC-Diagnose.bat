@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0AFC-Start.ps1" -Mode adaptive -Console
if errorlevel 1 pause
