@echo off
setlocal
set "STUDIO_PORT=8767"
if /I "%SUPPORT_MODEL%"=="qwen-cpu" set "STUDIO_PORT=8768"
cd /d "%~dp0"
set "UV_CACHE_DIR=%CD%\.cache"
set "UV_PYTHON_INSTALL_DIR=%CD%\.python"
if not exist .venv\Scripts\python.exe (
 uv venv --python 3.12 || exit /b 1
 uv pip install -r requirements.txt || exit /b 1
)
echo Open http://127.0.0.1:%STUDIO_PORT%
.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port %STUDIO_PORT%

