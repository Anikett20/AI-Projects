@echo off
setlocal
cd /d "%~dp0"
call run.cmd -m relay serve --port 8771
if errorlevel 1 pause
