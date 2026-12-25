@echo off
setlocal
cd /d "%~dp0"
if not defined RELAY_BROWSER_PYTHON set "RELAY_BROWSER_PYTHON=..\03-AI-Customer-Support-Agent\.venv\Scripts\python.exe"
if exist "%RELAY_BROWSER_PYTHON%" set "RELAY_PYTHON=%RELAY_BROWSER_PYTHON%"
call run.cmd browser_smoke.py
exit /b %errorlevel%
