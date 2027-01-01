@echo off
setlocal
powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0Install-AFC-Portable.ps1" %*
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
