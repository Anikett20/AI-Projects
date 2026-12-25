$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
New-Item -ItemType Directory -Force -Path .tmp,.cache,models | Out-Null
$env:TEMP="$PWD\.tmp"
$env:TMP=$env:TEMP
$env:UV_CACHE_DIR="$PWD\.cache\uv"
$env:UV_PYTHON_INSTALL_DIR="$PWD\.python"
$env:UV_PYTHON_BIN_DIR="$PWD\.python\bin"
$env:HF_HOME="$PWD\.cache\hf"
$env:UV_HTTP_TIMEOUT="600"

$env:UV_NO_PROGRESS="true"
$env:UV_PROJECT_ENVIRONMENT="$PWD\.venv"
$env:VIRTUAL_ENV="$PWD\.venv"
$python="$PWD\.venv\Scripts\python.exe"
