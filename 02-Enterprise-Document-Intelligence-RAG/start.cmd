@echo off
setlocal
cd /d "%~dp0"
set UV_CACHE_DIR=%CD%\.cache
if not exist .venv\Scripts\python.exe uv venv --python 3.14
if not exist .venv\Scripts\uvicorn.exe uv pip install -r requirements.txt
if not exist .cache\model\model_quantized.onnx .venv\Scripts\python model.py
.venv\Scripts\python -c "import app" || exit /b 1
echo Local demo codes
if not defined FOLIO_DATA set FOLIO_DATA=data
type "%FOLIO_DATA%\codes.json"
echo.
echo Open http://127.0.0.1:8766
.venv\Scripts\python -m uvicorn app:app --host 127.0.0.1 --port 8766 --no-access-log
if errorlevel 1 pause

