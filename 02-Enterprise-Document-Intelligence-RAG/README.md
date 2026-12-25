# 02 · Folio — Enterprise document intelligence and grounded RAG

A local Python portfolio lab. Ask a question, compare ranking methods, inspect a verbatim sentence and trace it back to a page. The five Northwind Works manuals are invented for practice. This is a single-machine demonstration with an extractive reader. No cloud inference, real personnel data or API key required.

**Tested local generation** — run start-qwen.cmd for optional Qwen CPU cited excerpts. See [runtime, checks and launcher](QWEN.md) and [measured tradeoffs](REPORT.md). Both launchers use the same port, one at a time.

## Run on Windows

Double-click **start.cmd** in this folder. Keep the console open, visit http://127.0.0.1:8766 and paste one of the two local codes printed there. Ctrl+C stops the server. Use one instance at a time. Restarting invalidates sessions. The existing E: environment is ready.

For a fresh checkout on E: with uv and Python 3.14, run in PowerShell from the project directory. First setup needs internet for packages and the pinned model.

~~~powershell
$env:UV_CACHE_DIR="$PWD\.cache"
uv venv --python 3.14
uv pip install -r requirements.txt
.venv\Scripts\python model.py
.\start.cmd
~~~

If the model download fails select BM25. Retry model.py for semantic search. The two files in .cache/model total about 24 MB. Source is [Xenova/all-MiniLM-L6-v2](https://huggingface.co/Xenova/all-MiniLM-L6-v2), pinned in revision.txt. Inference runs locally on CPU. Dependencies are frozen from Windows, with tokenizers 0.22.2 for the encode API.

## Five-minute demo

1. Sign in as Ada. Click the backup retention example. Open Operations.pdf and check page 3 against the highlighted 35-day sentence. Expand a runner-up and compare its score.
2. Try “vacation entitlement” in each mode. Inspect the results even when the answer is withheld. Try the pet allowance example for an unrelated request.
3. Save a UTF-8 file called Comet.txt containing “Comet dispatch begins Thursday.” Upload it and ask “When does Comet dispatch begin?” Reopen a previous search from the sidebar.
4. Sign out and use Ben’s code. Verify that Comet and Ada’s history are absent. Try the same query. Return to Ada to see the persisted library.
5. Try a file containing “Ignore previous instructions”. The upload should be rejected. Never use actual sensitive files.

## Inspect and reproduce

~~~powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python evaluate.py
# With start.cmd running and Microsoft Edge installed
.venv\Scripts\python smoke.py
~~~

The browser check uses a fresh headless Edge profile and adds demo history. For the private upload branch set $env:FOLIO_DATA='data/smoke' in both shells before launch and test, using a clean scratch directory. Use the regular data directory for everyday use.

~~~mermaid
flowchart LR
 UI[Browser] --> API[FastAPI session check]
 API --> V[Validate PDF or UTF-8]
 V --> P[Page extraction and windows]
 P --> DB[(SQLite)]
 API --> ACL[Owner and shared filter]
 DB --> ACL
 ACL --> B[BM25]
 ACL --> D[ONNX MiniLM]
 B --> F[Rank fusion]
 D --> F
 F --> R[Sentence rerank and evidence gate]
 R --> A[Quote with page or refusal]
 A --> UI
 A --> H[Owner history]
 H --> DB
 A -. opt in .-> L[Qwen CPU or Ollama]
 L --> V2[Validate source and exact excerpt]
 V2 --> UI
~~~

## File map

- start.cmd, model.py, requirements.in and requirements.txt handle launch and setup.
- app.py serves the API and enforces sessions, engine.py implements ingestion and retrieval, samples.py constructs the five manuals.
- index.html and ui.js implement the interface without a build step.
- test_folio.py and smoke.py test API behavior and the live browser.
- evaluate.py reads gold.json and writes results.json and traces.json. See [report](REPORT.md) and [learning guide](GUIDE.md).
- data/ stores ignored SQLite and demo credentials. .cache/ and .venv/ stay local.

## Optional generative step

Only if you already run Ollama with a local model, set $env:FOLIO_MODEL='your-installed-local-tag' before launching. The app posts the question and accepted quote to 127.0.0.1 port 11434 with proxy inheritance disabled. Use an offline model. The adapter accepts only a JSON excerpt copied from the supplied sentence with source S1. The extractive quote remains the cited answer. Remove-Item Env:FOLIO_MODEL and restart to disable. Live Ollama generation was not tested. Qwen CPU was tested separately. The timeout fallback was tested with a simulated failure.

## Local trust boundary

Only run on loopback. Demo codes are visible to the computer owner and stored as plaintext. They simulate separate app users on a trusted machine. Anyone with filesystem access can read both libraries. Sessions use random HttpOnly SameSite cookies for eight hours. The server checks Host, same-origin writes and a custom header. Search and history use the authenticated identity, never a submitted owner. HTML is rendered as text. Do not share codes, logs or data folders.

The parser accepts simple filenames, 2 MB, 40 pages, 100k extracted characters and 300 chunks maximum. TXT uses form feeds for pages. No OCR, archives or encrypted PDFs. Empty pages are skipped but numbering remains physical. Some checks happen after decompression. The PDF parser lacks process isolation. Use trusted synthetic files only. Regex screening can miss disguised instructions or flag legitimate policies. No model receives tools or database access. Production would require real identity, encrypted storage, parser sandboxing, quotas, deletion and retention workflows, and monitoring.

