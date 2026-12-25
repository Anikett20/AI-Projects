# Relay · Project 04

**Can a laptop adapt a small language model to extract reliable support-ticket JSON?** This lab trained a 2.00 MB LoRA adapter on 240 fictional English tickets. On 100 held-out tickets it generated 83 completely correct records. The two-example base prompt generated eight. All 100 adapted responses passed schema validation, including 17 with incorrect values.

[Experiment report](reports/RESULTS.md) · [Training evidence](adapter/run.json) · [All 300 outputs](reports/benchmark.json) · [Learning and interview guide](docs/GUIDE.md)

## Run the demo on this PC

Double-click **start.cmd** in **E:\AI Projects\04-LLM-Adaptation-and-Evaluation**. It loads the CPU model and opens [Relay on port 8770](http://127.0.0.1:8770). Leave the console open while using the lab. Ctrl+C stops a foreground server. For a terminal-only launch use `start.cmd --no-browser`. A second launch reuses an existing Relay process. The launcher stops if another service owns the port.

1. Open **Compare**. The saved example asks about a late arrival with reference 7725. Inspect the expected record and all three completions. A saved row has a ticket ID.
2. Click **Run all three** to generate fresh outputs from the local model. The label changes to Live. Try `My parcel is missing. Please help right away. Case #6307.` Custom tickets have no gold labels, so only the schema is checked.
3. Click **LoRA misses**. Try the **Out of domain** button and filter the ticket table by expected intent. The table always represents the original test set.
4. **Evaluation** compares exact matches, field accuracy, latency and class metrics. Change the model selector to inspect the confusion matrix. **Training** shows the 240-step loss curve, epoch choice, split counts and hashes.

Use fictional input only. There are no customer records, account operations, external generation services or automated routing actions. The API does not save live ticket text. This single-user educational demo listens on IPv4 loopback.

## What was measured

| Test metric | Base, zero-shot | Base, two-shot | LoRA, zero-shot |
|---|---:|---:|---:|
| Schema valid | 0% | 80% | 100% |
| Entire record correct | 0% | 8% | 83% |
| Intent macro F1 | 0.000 | 0.243 | 0.868 |
| Correct intent / priority / reference | 0 / 0 / 0% | 31 / 45 / 46% | 87 / 96 / 100% |
| Median latency | 2,228 ms | 1,351 ms | 1,160 ms |
| p95 latency | 2,762 ms | 1,901 ms | 1,574 ms |

Invalid objects miss every field. Zero-shot failed the schema on all tickets and reached the 36-token cap on 83. This is a result for one specific prompt and decoding budget. It says little about the best possible prompting strategy. Tickets share four variants per issue. Only 25 test families are independent units for the paired uncertainty calculation. The model should not make unattended support decisions.

## Architecture

~~~text
Original issue families + seed 5205
    |-- 60 training families ----> teacher-forced LoRA updates
    |-- 10 validation families --> minimum validation NLL --> adapter/relay.safetensors
    +-- 25 test families --------> frozen evaluation protocol
                                       |
One offline SmolLM2 decoder <----------+
    |-- adapter off + instructions
    |-- adapter off + instructions + two training demonstrations
    +-- adapter on  + instructions
                 |
    greedy completion --> strict parser --> field and intent scoring
                 |                             |
    FastAPI live comparison            reports/benchmark.json
                 +-------------> browser dashboard
~~~

- [Corpus](lab/corpus.py) assigns each issue stem to one split before expanding urgency and reference variants. Its audit checks family, normalized issue, normalized message, ID, exact text and non-null reference collisions. Shared vocabulary and reference syntax are intentional. The manifest stores file hashes.
- [Engine](lab/engine.py) loads a pinned safetensors checkpoint from local disk with remote code disabled. LoRA wraps Q, V, attention output and MLP down projections in the final 12 of 30 decoder blocks. The same weights serve all three modes. Two-shot uses training IDs access-02-1 and returns-04-2.
- [Training](lab/train.py) keeps all 134,515,008 original parameters frozen. Only 497,664 low-rank parameters receive gradients. Frozen lower states are cached in RAM. Causal masking protects real tokens from later right padding. Cross-entropy is computed over assistant tokens and EOS only. Split and whole decoder states are checked before optimization.
- [Evaluation](lab/evaluate.py) rotates arm order between tickets, preserves raw completions and measures warm single-request latency. [Scoring](lab/metrics.py) treats invalid output as a distinct confusion column and resamples whole issue families.
- [FastAPI](lab/server.py) checks the model, dataset and adapter at startup. A lock covers the complete three-arm transaction so concurrent calls cannot switch adapters mid-response. A busy CPU returns 429. The browser uses only bundled HTML, CSS and JavaScript.

## Local API

With the server running, try this in PowerShell.

~~~powershell
$base = "http://127.0.0.1:8770"
Invoke-RestMethod "$base/health"
$body = @{ text = "My account is locked. Urgent! Ticket #6307." } | ConvertTo-Json
$r = Invoke-RestMethod "$base/api/compare" -Method Post -ContentType "application/json" -Body $body
$r.outputs | ConvertTo-Json -Depth 6
(Invoke-RestMethod "$base/api/results").report.arms.lora
~~~

POST accepts one text string of 1–360 characters after trimming. Send JSON with a content length of at most 4096 bytes. Extra fields, chat delimiters and disallowed control characters are rejected. Each output exposes raw text, parsed value, error, token counts, stop reason and elapsed milliseconds. The schema requires exactly these keys.

| Field | Contract |
|---|---|
| intent | billing, delivery, access, returns or other. Other means abstain from the four support intents. |
| priority | urgent when the ticket expresses urgency, normal otherwise |
| ref | A string of four ASCII digits copied from a # reference, or JSON null |

## Reproduce on Windows x64

This PC already has the environment and weights. A fresh checkout needs uv, PowerShell, curl.exe, internet access for setup and several GB free for the Python runtime and CPU wheels. Keep the checkout on E:. Use a fresh checkout after a path change because Windows Python launchers embed paths. Do not copy a virtual environment between folders.

~~~powershell
Set-Location "E:\AI Projects\04-LLM-Adaptation-and-Evaluation"
.\setup.ps1
.\start.cmd
~~~

Setup provisions managed CPython 3.12.15, installs pinned dependencies from PyPI and PyTorch's CPU wheel index into .venv and verifies the six model files against model.sha256. Python, model weights, caches and temporary files stay under the project and outside Git. No account or paid API is required. The committed small adapter is sufficient once the base is installed.

To verify the saved experiment without retraining, run the following in the project folder.

~~~powershell
. .\environment.ps1
& $python -m lab.verify
& $python -m pytest -q tests
.\.venv\Scripts\ruff.exe check lab tests launch.py
~~~

For an independent full reproduction, stop the server and work in a separate copy of the tracked source. The commands below replace generated data, adapter and evaluation files. Version-control any work you need to keep first.

~~~powershell
. .\environment.ps1
& $python -m lab.corpus
& $python -m lab.train
& $python -m lab.evaluate
& $python -m lab.verify
& $python -m pytest -q tests
~~~

The measured training and validation run took 284.98 seconds. Evaluation after warm-up took 468.32 seconds. Allow for initial imports, hardware variation and competing workloads. Fixed seeds do not guarantee bit-identical floating-point results across machines. Repeat the full evaluation after changing weights, prompt, schema or data. Restart the server to load a new checkpoint.

## Provenance

The base is [HuggingFaceTB/SmolLM2-135M-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/tree/12fd25f77366fa6b3b4b768ec3050bf629380bac), revision 12fd25f77366fa6b3b4b768ec3050bf629380bac, under [Apache License 2.0](docs/APACHE-2.0.txt). The lab adds separately stored LoRA matrices learned on original synthetic examples. The original weights remain unmodified and are excluded from Git. The adapter metadata identifies the model, revision and Apache-2.0 license. No private customer data or third-party ticket dataset was used.
