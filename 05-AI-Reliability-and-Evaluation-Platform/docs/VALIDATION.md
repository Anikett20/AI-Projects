# Local validation record

Verified on Windows using the project launchers and the existing E-drive CPython 3.12.15 runtime. The browser walkthrough used installed Microsoft Edge and Playwright 1.66.1. The project has no required pip dependencies for the local server or core suite.

| Check | Observed result |
|---|---|
| `.\run.cmd ci.py` | Exit 0. All 48 unittest cases passed in 5.123 seconds in the recorded CI invocation. The individual tests also passed on a separate run. |
| Core (30) | Dataset generation, schema rejection, redaction, retrieval scope, benign overrides, agent boundaries, exact and heuristic scores, aggregation, archived outcomes, paired gates. |
| Worker and storage (12) | WAL integrity, immutable revisions, competing submissions and claims, single-owner lock, restart recovery, stale attempt fencing, version drift, timeouts, retries, malformed plugins, cancellation, concurrency limits. |
| API (6) | Actual ephemeral loopback server, static path allowlist, host/origin controls, malformed inputs, separate sessions, private read/export/cancel/compare denial, import redaction, idempotency and comparison. |
| Reproducibility | [Independent replay summary](../evidence/replay.json) verifies 480 unique request IDs and 1,672 spans, including 29 archived inference calls. The evaluator uses the original scoring implementation and the verifier independently reconstructs inputs, traces, outputs and pairings. |
| Gate | Full lexical → guarded exited 0 with zero regressions. Reversing the pair exited 1 with 96 regressions. The offline CI driver explicitly requires that rejection. |
| Launcher | Ran `.\start.cmd`, contacted `http://127.0.0.1:8771/health` and observed `service=relay` and `worker=true`. |
| Browser | `.\browser-test.cmd` passed in headless Edge. Checked the recorded dashboard, trace filters, export, both gate outcomes, regression navigation, synthetic JSONL upload, a three-case run, persistence across page reload and audit events. Checked for horizontal overflow at 390 px on four pages. Screenshots at 1440 and 390 px are in this directory. |
| Live inference through the launcher | `.\run.cmd model_probe.py` submitted one development case on port 8771 after the hash-check changes. [Its separate trace](../evidence/model-probe.json) shows a real cold inference and seven metered tokens. The bridge and export worked. The prediction **failed** because choice 3 exceeded two retrieved entries. Relay returned `invalid_output` and no answer. Duration 11,049.7527 ms. This case is excluded from all five benchmark runs. |
| Static checks | Ruff checks passed on application, test and validation Python sources. Node syntax check passed for the dashboard script. |

## Reproduction boundaries

The offline gate executes fresh deterministic predictions. Replay uses saved model choices. Fresh live inference is a separate optional check and requires the local runtime. The one-case probe checks transport and metering, so it can succeed technically when the task score is zero. It writes only a synthetic local run and `var/model-probe.json`.

Recovery tests reopen a database with a deliberately unfinished attempt, exercising the durable crash state and fencing the old result. They do not simulate physical disk loss or a machine power failure. Concurrency tests use controlled async adapters to observe worker and model-lane limits. They do not measure simultaneous models, sustained load or network service scalability. Timeout and transient errors are deliberately injected. The primary benchmark recorded no retry.

No cloud deployment, GitHub-hosted Actions run, live external tools, human adjudication, real customer data, other operating systems, external security assessment, production traffic or performance guarantees were verified. Screenshot checks are limited to one installed browser at two widths.
