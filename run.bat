
@echo off
setlocal
title Eezee Attendance Monitoring System
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto setup
if not exist "frontend\dist\index.html" goto setup
".venv\Scripts\python.exe" -B run.py
if errorlevel 1 goto failed
exit /b 0

:setup
echo Setup is incomplete. Run setup.ps1 in PowerShell.
:failed
pause
exit /b 1
