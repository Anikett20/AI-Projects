$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$env:TEMP="$PWD\.tmp"
$env:TMP=$env:TEMP
New-Item -ItemType Directory -Force runtime,.tmp | Out-Null
function Get-VerifiedFile($url,$file,$sha,$algorithm='SHA256') {
 if (!(Test-Path $file) -or (Get-FileHash $file -Algorithm $algorithm).Hash -ne $sha) {
   curl.exe -fLsS --retry 1 --max-time 420 -o "$file.part" $url
   if ($LASTEXITCODE -ne 0 -or (Get-FileHash "$file.part" -Algorithm $algorithm).Hash -ne $sha) { throw "Download failed verification for $file" }
   Move-Item "$file.part" $file -Force
 }
}
Get-VerifiedFile 'https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q5_k_m.gguf' 'runtime/model.gguf' '041474553fcabfc2a2d67903f9d2c2e50bd92528e670da4f33b5d0ce6e59fd55'
Get-VerifiedFile 'https://registry.npmjs.org/npm/-/npm-10.9.2.tgz' 'runtime/npm.tgz' '5CD1E5AB971EA6333F910BC2D50700167C5EF4E66DA279B2A3EFC874C6B116E4'
Get-VerifiedFile 'https://registry.npmjs.org/node-win-x64/-/node-win-x64-24.24.0.tgz' 'runtime/node.tgz' 'DD95F8E707359B6B53DCDFF0048A91D9696C9AB7632572668F1F7D891F0F79811D7F466761D4863D721309A9F19BD7D61BD7C64AF8BB61E3DE061A2233896ABF' SHA512
New-Item -ItemType Directory -Force runtime/node | Out-Null
tar -xzf runtime/node.tgz -C runtime/node
if ($LASTEXITCODE) { throw 'Node extraction failed' }
tar -xzf runtime/npm.tgz -C runtime
if ($LASTEXITCODE) { throw 'Extraction failed' }
$env:npm_config_cache="$PWD\.cache\npm"
$env:npm_config_prefix="$PWD\runtime"
Copy-Item model-deps/package*.json runtime/
runtime/node/package/bin/node.exe runtime/package/bin/npm-cli.js ci --prefix runtime --ignore-scripts --no-audit --no-fund --omit=optional
if ($LASTEXITCODE) { throw 'Runtime installation failed' }
