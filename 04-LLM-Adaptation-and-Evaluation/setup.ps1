. "$PSScriptRoot\environment.ps1"
if (!(Test-Path $python)) {
    uv venv --python 3.12.15 --managed-python .venv
    if ($LASTEXITCODE) { throw "Could not provision Python via uv" }
}
uv pip sync --python $python --system-certs --index-strategy unsafe-best-match requirements.txt
if ($LASTEXITCODE) { throw "Dependency installation failed" }
$root='https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/resolve/12fd25f77366fa6b3b4b768ec3050bf629380bac'
foreach ($line in Get-Content model.sha256) {
    $digest,$name = $line -split ' '
    if ($name -notmatch '^[a-z_.]+$') { throw "Invalid filename" }
    $path="models\$name"
    if ((Test-Path $path) -and ((Get-FileHash $path).Hash -eq $digest)) {continue}
    curl.exe --fail --silent --show-error --location --retry 2 --max-time 600 -o "$path.part" "$root/$name"
    if ($LASTEXITCODE -or ((Get-FileHash "$path.part").Hash -ne $digest)) {throw "Failed verification for $name"}
    Move-Item -LiteralPath "$path.part" -Destination $path -Force
}
& $python -m lab.verify
if ($LASTEXITCODE) {throw "Verification failed"}
Write-Host "Relay is ready. Run start.cmd."
