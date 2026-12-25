# Qwen CPU · optional cited excerpt mode

Stop any running Folio instance. Double-click **start-qwen.cmd** and open http://127.0.0.1:8766. Sign in using the printed demo code. Look for “Ask Qwen” and try the backup retention example. A successful call displays Qwen CPU, generated token count, selected excerpt, complete sentence, file and page. A rejected output shows a fallback warning. To return to standard extraction stop with Ctrl+C and run start.cmd from a fresh shell.

## Dependencies and isolation

Uses Project 02's regular Python environment. No additional Python package, network service, key or model download. By default reader.py reads the sibling 03-AI-Customer-Support-Agent/runtime directory. To use another trusted compatible installation set FOLIO_RUNTIME to the absolute runtime directory. Expected files are node/package/bin/node.exe (Node 24.24.0), node_modules/node-llama-cpp/dist/index.js (3.22.5 with Windows CPU binaries) and model.gguf (Qwen2.5-0.5B-Instruct Q5_K_M, revision 9217f5db79a29953eb74d5343926648285ec7e67, Apache-2.0). This path points to executable code. Never let an HTTP request select it. A missing runtime causes explicit extraction fallback on eligible questions. The standalone default does not require Project 03.

Project 02 owns reader.mjs. Each invocation starts a fresh four-thread CPU process with builds disabled, private stdin/stdout, a minimal environment, temp under .cache/reader, no exposed inference port and no retained model conversation. Only one local inference runs at a time per server. A two-second queue wait and 25-second process timeout bound contention. Repeated model loading costs latency but simplifies session isolation. The runtime and weights stay in their original location.

## Reproduce

From the Project 02 directory run the following commands. The evaluator uses a synthetic in-memory database and overwrites reader-results.json. The pilot file records a historical run before the stricter gate.

~~~powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python check_reader.py
# In another console while start-qwen.cmd is active
$env:EXPECT_QWEN='1'
.venv\Scripts\python smoke.py
~~~

Use the same FOLIO_DATA in both shells if overriding the default. The smoke test checks the generated token indicator and model label, then verifies refusal and both logins. The displayed model label requires successful validation. An enabled launcher alone does not establish inference.
