@echo off
setlocal
cd /d "%~dp0"
if not exist "var\tmp" mkdir "var\tmp"
set "TEMP=%CD%\var\tmp"
set "TMP=%TEMP%"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "OMP_NUM_THREADS=2"
set "OPENBLAS_NUM_THREADS=1"
set "PY=..\03-AI-Customer-Support-Agent\.python\cpython-3.12-windows-x86_64-none\python.exe"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if defined RELAY_PYTHON set "PY=%RELAY_PYTHON%"
if exist "%PY%" (
  "%PY%" -B %*
) else (
  py -3.12 -B %*
)
exit /b %errorlevel%
