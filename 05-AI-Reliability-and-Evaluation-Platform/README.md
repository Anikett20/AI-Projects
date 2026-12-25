# Relay | AI reliability, evaluation and observability

**Which change should ship, and what broke?** Relay runs a frozen set of retrieval and tool-routing scenarios, captures an execution trace per attempt, and compares a candidate with a baseline on exactly the same inputs. Everything runs locally. The two deterministic targets, dashboard, API, SQLite worker and release checks need only Python 3.12+. Optional inference uses an existing CPU runtime.

[Measured results](docs/BENCHMARK.md) · [System diagrams and tradeoffs](docs/DESIGN.md) · [Interview walkthrough](docs/INTERVIEW.md) · [Data, runtime and licensing](docs/PROVENANCE.md) · [Test record](docs/VALIDATION.md)

![Relay showing the measured guarded run, case latency, metric denominators and failed trace](docs/overview.png)

## Start on Windows

Double-click **start.cmd** in this project, keep its terminal open and visit [http://127.0.0.1:8771](http://127.0.0.1:8771). Stop with Ctrl+C. Bind only to the numeric loopback address. A second launcher cannot reuse the same port.

From PowerShell on this PC, use

```powershell
Set-Location -LiteralPath 'E:\AI Projects\05-AI-Reliability-and-Evaluation-Platform'
.\start.cmd
```

The launcher sets temporary paths under `var\tmp`, suppresses bytecode and uses the read-only Project 03 Python installation when available. For another E-drive checkout, set `$env:RELAY_PYTHON='E:\path\to\python.exe'` to an existing Python 3.12+ with SQLite JSON support. A project `.venv` also works. The Windows fallback is `py -3.12`. No pip installation is needed for normal use. On other systems with Python 3.12+, run `python -B -m relay serve --port 8771` from the repository. Only Windows was exercised here.

The dashboard opens an isolated workspace per browser profile and origin. A random bearer capability lives in local storage. Losing it loses access to that workspace. Browser sessions in one profile share it. Do not import private or real customer information. The service is intended for a trusted local computer.

## Try it in three minutes

1. Open **Guarded rules · 192 cases** under Recorded runs. Select **false answer**, then inspect `h-r01-ambiguous`. The question omits the product. A strong lexical match still produced an unsupported choice.
2. In **Compare**, start with lexical versus guarded on 192 cases. **Check gate** shows 96 gains, no regressions and a passing release decision. Ask why 100% Recall@2 coexists with 75% abstention.
3. Change the baseline to guarded on **32** cases and the candidate to Qwen on **32**. The gate rejects 11 regressions. Select `h-r01-direct` to inspect why the model rejected a correct first-ranked source. Open span attributes to see the model choice, cold flag and seven output tokens.
4. In **New run**, choose the development dataset, guarded rules and top k of 1. Submit and inspect a case. Repeat with top k of 2. Compare the two workspace runs, change the thresholds, then export the report.
5. Under **Datasets**, download either example, change its name in the import form and freeze a revision. Use a larger revision number after editing. **Audit log** lists your submissions, retries, comparisons and run exports.

See the [failure comparison](docs/compare.png), [trace waterfall](docs/trace.png) and [mobile layout](docs/mobile.png). Recorded runs are shared, read-only benchmark artifacts. Workspace runs come from the live local database.

## Reproduce and test

Run these commands in a second PowerShell window in the project directory.

| Command | Purpose |
|---|---|
| `.\run.cmd ci.py` | Regenerate in memory, run 48 tests, replay five recorded runs, execute both positive and negative full gates |
| `.\run.cmd -m unittest discover -s tests -v` | Unit, worker, database and real loopback API tests |
| `.\run.cmd -m relay.generate` | Compare the seeded generator with both frozen files without writing either |
| `.\run.cmd -m relay.verify` | Verify the archived inputs, outputs, traces and metrics using recorded model decisions |
| `.\run.cmd -m relay gate --thresholds thresholds.json` | Evaluate two deterministic targets on the holdout and print a machine-readable decision |
| `.\run.cmd -m relay gate --base guarded --candidate lexical` | Intentionally reject a downgrade, returning exit code 1 |
| `.\browser-test.cmd` | Separate Playwright walkthrough against an already running start.cmd, including a new synthetic workspace |
| `.\run.cmd -m relay benchmark` | Optional fresh full deterministic and matched sample evaluation, including local Qwen. **Replaces the two evidence files** on success. Run only in a disposable copy if preserving the measured archive. Restart the server to load a new archive. |

The CI driver writes `var/replay.json`, `var/gate.json` and `var/negative-gate.json`. The [workflow example](.github/workflows/evaluate.yml) uses GitHub checkout, then executes the same offline Python path without pip, inference downloads, API keys or remote judges. Direct `ci.py` works on a local checkout without GitHub. Exit status 0 passes a gate, 1 rejects quality and 2 reports a handled validation or comparison error.

The optional browser test uses installed Microsoft Edge and Project 03's existing Playwright 1.66.1. Override `RELAY_BROWSER_PYTHON` with an E-drive Python containing Playwright if needed. It uses a temporary profile, blocks off-origin page requests, and saves screenshots under `var`. The [runtime notes](docs/PROVENANCE.md) describe the independent Qwen dependency. Recorded traces and regression gates remain usable without it.

## Engineering map

| Code | Responsibility |
|---|---|
| `relay/generate.py`, `suites.py` | Seeded scenarios, strict JSONL schema, immutable revision and population digests |
| `relay/targets.py` | Candidate ranking, rules, model routing and simulated policy decisions |
| `relay/inference.py`, `model.mjs` | Lazy, serialized JSON-lines model bridge with two CPU threads |
| `relay/engine.py`, `storage.py`, `migrations/` | Bounded worker, retries, recovery, SQLite WAL, indexes and ownership |
| `relay/metrics.py` | Reference-based scoring, conditional denominators, paired regressions, release thresholds |
| `relay/server.py`, `web/` | Loopback API, responsive view, export and trace inspection |
| `relay/bench.py`, `verify.py` | Measured reference archive and offline replay |

## API contract

`POST /api/session` with body `{}` returns a capability. All other API requests require `Authorization: Bearer <token>`. POST also requires `X-Relay: 1` and `Content-Type: application/json`. The following example uses the PowerShell session only, without writing the token to a file.

```powershell
$base = 'http://127.0.0.1:8771/api'
$headers = @{'X-Relay'='1'}
$session = Invoke-RestMethod -Uri "$base/session" -Method Post -Headers $headers -ContentType 'application/json' -Body '{}'
$headers.Authorization = "Bearer $($session.token)"
$request = @{suite='dev'; target='guarded'; key=[guid]::NewGuid().ToString(); config=@{kind='rag'; cohort='sample'; k=2}} | ConvertTo-Json
$job = Invoke-RestMethod -Uri "$base/runs" -Method Post -Headers $headers -ContentType 'application/json' -Body $request
Invoke-RestMethod -Uri "$base/runs/$($job.id)" -Headers $headers
```

Reuse the same request and key after a network interruption. A conflicting body returns 409. Poll the returned ID for progress. GET `/api/index` returns datasets, recent runs and worker state. GET `/api/runs/{id}/export` returns the trace bundle. POST `/api/runs/{id}/cancel` takes `{}`. POST `/api/suites` expects `name`, integer `revision` and a `jsonl` string. POST `/api/compare` takes `base`, `candidate` and a `thresholds` object. GET `/api/audit` returns the last 150 workspace events. GET `/health` is public. Requests stay on loopback.

## What the results support

On 192 synthetic cases, the lexical baseline passed 81 and guarded rules passed 177. On the matched 32-case sample, guarded rules passed 29 and the Qwen pipeline passed 18. A better retriever or a valid JSON response alone cannot guarantee a good final decision. The benchmark measures this deliberately bounded task, with templated inputs, short documents, extractive answers and simulated tools. There is no human judge, production deployment, real financial transaction or measured monetary cost.
