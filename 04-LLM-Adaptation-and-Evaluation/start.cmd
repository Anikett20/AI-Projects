@echo off
setlocal
cd /d "%~dp0"
set "TEMP=%CD%\.tmp"
set "TMP=%TEMP%"
if not exist "%TEMP%" mkdir "%TEMP%"
if not exist ".venv\Scripts\python.exe" goto missing
if not exist "models\model.safetensors" goto missing
".venv\Scripts\python.exe" launch.py %*
if errorlevel 1 goto failed
exit /b 0
:missing
echo Run setup.ps1 in PowerShell from this directory first.
:failed
if /i not "%~1"=="--no-browser" pause
exit /b 1
