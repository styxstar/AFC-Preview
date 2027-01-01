@echo off
cd /d "%~dp0"
py -3.11 "%~dp0EDAPInstallManifest.py" uninstall
pause
