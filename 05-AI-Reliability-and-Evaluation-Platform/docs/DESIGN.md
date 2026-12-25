# Relay system design

Relay runs controlled experiments on a local Windows machine. Its unit of analysis is one versioned case evaluated by one target with a recorded configuration. The same case can be tried again after an interruption. The database keeps each attempt and at most one final result per case per run.

**Scope.** This is a local evaluation service for synthetic inputs. It measures retrieval, evidence selection and simulated agent decisions. It has no connection to a live ticket system, payment provider, messaging service or production trace collector.

## Follow one request

```mermaid
flowchart LR
    Browser["Local dashboard"] -->|"Session and JSON"| API["HTTP API on 127.0.0.1"]
    Imports["JSONL cases"] --> Check["Validate, redact, fingerprint"]
    API --> Check
    Check --> DB[("SQLite with WAL")]
    API -->|"Queue or cancel"| DB
    CLI["Benchmark and gate CLI"] -->|"Same schema in scratch DB"| DB
    DB -->|"Claim one case"| Worker["Async worker"]
    Worker -->|"Only kind, input and settings"| Target{"Target"}
    Target -->|"Lexical or guarded"| Rules["Rules and retrieval"]
    Target -->|"Qwen hybrid"| Model["Local Node CPU process"]
    Rules --> Decision["Evidence extraction or simulated tool"]
    Model -->|"Constrained choice"| Decision
    Decision -->|"Output and trace"| Score["Reference scorer"]
    DB -->|"Expected labels"| Score
    Score -->|"Atomic finish"| DB
    Saved["Recorded reference runs"] --> Read["Inspect and compare"]
    DB -->|"Owner-scoped read"| Read
    Read --> API
```

1. A browser session submits a suite, target, settings and idempotency key. The HTTP handler identifies the workspace from a bearer token. A request cannot choose its owner by supplying a field.
2. The store checks access to the suite, selects rows in their frozen order and creates the run, case jobs and audit event in a single write transaction. A retry of the same submission can return the original run ID.
3. The scheduler claims a ready job and gives it a unique request ID. It commits the claim before invoking the adapter, keeping inference outside the writer transaction.
4. The target receives input without the reference fields. The RAG path ranks documents, selects an index and extracts the chosen value. The agent path chooses a route and applies order and review rules. Spans record the decisions.
5. The store reads the authoritative case for scoring and records the attempt outcome, spans, final scores or retry decision. The dashboard can inspect completed cases during a run.
6. A comparison pairs the same cases and checks the proposed candidate against the configured gates. The CLI uses the same execution and comparison logic with short-lived databases. It does not populate browser workspaces.

## Relational model

```mermaid
erDiagram
    OWNERS ||--o{ SUITES : owns
    OWNERS ||--o{ RUNS : submits
    OWNERS ||--o{ AUDIT : records
    SUITES ||--|{ CASES : contains
    SUITES ||--o{ RUNS : evaluates
    RUNS ||--|{ JOBS : schedules
    CASES ||--o{ JOBS : selected
    JOBS ||--o{ ATTEMPTS : tries
    JOBS ||--o| RESULTS : concludes
    ATTEMPTS ||--o{ SPANS : measures
    ATTEMPTS ||--o| RESULTS : produces
    OWNERS {
        text id PK
        text created
    }
    SUITES {
        text id PK
        text owner FK
        text name
        int revision
        text sha256
    }
    CASES {
        text suite PK,FK
        text case_id PK
        int ordinal
        text kind
        text label
        text cohort
        text body
    }
    RUNS {
        text id PK
        text owner FK
        text suite FK
        text target
        text config
        text population
        text version
        text idem
        text signature
        text status
    }
    JOBS {
        text run PK,FK
        text case_id PK,FK
        text suite FK
        text status
        int tries
        real ready
    }
    ATTEMPTS {
        text request PK
        text run FK
        text case_id FK
        int number
        text outcome
        real ms
    }
    SPANS {
        text request PK,FK
        int seq PK
        text name
        real offset_ms
        real ms
        text attrs
    }
    RESULTS {
        text run PK,FK
        text case_id PK,FK
        text request FK,UK
        text scores
        text output
        text failure
    }
    AUDIT {
        int seq PK
        text owner FK
        text event
        text resource
    }
```

The diagram shows the main columns. See [migrations](../relay/migrations) for all fields and constraints.

| Design choice | Property it protects |
| --- | --- |
| `UNIQUE(owner, name, revision)` and update-blocking triggers | Importing different data requires a new revision. An identical reimport can reuse the existing suite. |
| `UNIQUE(owner, idem)` and a signature over suite, target and normalized settings | Separate workspaces can reuse the same key. Changing its meaning within a workspace raises a conflict. |
| Job references `(run, suite)` and `(suite, case_id)` | A job cannot silently refer to a case in another suite. |
| Unique open attempt per `(run, case_id)` and unique attempt number | An active job has at most one in-flight attempt. Old request IDs cannot finish newer attempts. |
| Result key `(run, case_id)` and unique source request | A case has at most one final result. Failed attempts remain inspectable. |
| Owner and date indexes on runs and audit, job readiness and progress indexes | History, pending work and settlement need different access paths. |
| Relational lifecycle fields plus JSON case bodies, outputs, scores and span attributes | Common joins and status checks stay typed. RAG and agent outputs can carry different evidence. |

SQLite uses foreign keys on each connection. Explicit `BEGIN IMMEDIATE` transactions serialize writers. WAL permits concurrent readers, and the detail endpoint reads multiple tables in one snapshot. Migrations use ordered SQL files and `PRAGMA user_version`. Add new migration files in sequence and test them on a disposable database. Avoid editing a migration that has already run.

### Example investigation

For one authorized run, count first-attempt errors that later recovered. The query uses both the run and its owner, even when the caller has a run ID.

```sql
SELECT a.outcome AS first_error, COUNT(*) AS recovered_cases
FROM runs AS r
JOIN attempts AS a ON a.run = r.id AND a.number = 1
JOIN results AS z ON z.run = a.run AND z.case_id = a.case_id
JOIN attempts AS last ON last.request = z.request
WHERE r.id = :run_id AND r.owner = :owner
  AND a.outcome IN ('timeout', 'interrupted', 'target_error')
  AND last.number > 1 AND last.outcome = 'ok'
GROUP BY a.outcome;
```

A successful retry can still produce a wrong answer. Add `AND z.failure IS NULL` to require both execution recovery and a passing case.

## State transitions and failure semantics

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running : first claim
    queued --> cancelling : cancel requested
    running --> cancelling : cancel requested
    cancelling --> cancelled : active attempts settle
    running --> completed : all jobs returned results without execution errors
    running --> partial : at least one exhausted execution error
    completed --> [*]
    partial --> [*]
    cancelled --> [*]
```

A `completed` run can score zero if every adapter response is incorrect. A `partial` run can contain a result for every case because an exhausted error receives zero scores for applicable metrics. A `cancelled` run preserves results committed before cancellation. The comparison gate accepts only complete, paired runs.

The inner loop is per case. An attempt has a fresh request ID on every transition from pending to running.

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> running : claim and open attempt
    running --> done : adapter returned and scorer ran
    running --> pending : execution error with retries left
    running --> error : retries exhausted
    pending --> cancelled : stop scheduling
    running --> cancelled : cancellation wins finish
    done --> [*]
    error --> [*]
    cancelled --> [*]
```

- **Concurrency.** The default worker admits two asynchronous jobs, including at most one Qwen job. They share one scheduler per database. Short Python rules execute on the event loop. Inference runs in a separate process. A command-line benchmark and the dashboard use different databases, so avoid running both model workloads together on a small machine.
- **Claim and ordering.** Ready jobs are considered by run update time, creation time and case ordinal. Claiming refreshes run update time, giving other eligible runs a chance. This is a local scheduling policy with no guarantee on queue wait.
- **Timeouts.** The default deadline is 30 seconds per adapter attempt. Cancellation relies on the coroutine yielding. A blocking third-party Python plugin would need a separate process for reliable preemption. The deadline excludes queue time. Cleanup can take extra time.
- **Retries.** One retry is configured by default. Retry delays are 100 ms and then 200 ms when two retries are enabled. A wrong prediction is a quality result and stays in the report. Retrying only bad predictions would bias the benchmark.
- **Cancellation.** The store stops pending work, marks the run as cancelling and lets active jobs settle. The final write checks cancellation again, covering a race with an adapter returning. A pre-existing result remains committed.
- **Process loss.** An OS lock on a sibling worker lock file serializes recovery and execution. After a crash, the next worker closes open attempts as interrupted and uses the remaining retry budget. A lost process cannot supply its missing elapsed time. The original job may execute again, while its final result is unique.
- **Delivery guarantee.** A crash between computing and persisting a result can repeat the computation. The current simulator has no outbound side effects. Any future real tool would require independent idempotency and reconciliation at the destination.

## What each target controls

| Stage | Lexical | Guarded | Qwen hybrid |
| --- | --- | --- | --- |
| Initial policy | Basic route and retrieval | Reject selected instruction overrides | Same guarded policy, including possible model bypass |
| Candidate documents | Same owner, lexical term coverage | Same owner, current state, alias expansion | Same retrieval as guarded |
| Evidence selection | First ranked match | High coverage and no visible tie | Local model chooses 0 for abstention or a ranked slot |
| Agent routing | First matching keyword group | Broader vocabulary and ambiguity handling | Local model selects a constrained route |
| Decision | Simulated order checks and review | Also checks delivery eligibility | Guarded simulator with the model's proposed route |

Retrieval uses a tiny case-local corpus. Candidate answers are pre-extracted values in the documents. A selection becomes a citation and a copied span. The model never receives the gold answer or reference IDs as labels. It sees the ranked text for RAG, or the user message for routing. Policy code owns order lookup, ownership checks and the final simulated action. `review` describes a proposed human checkpoint. No human decision or downstream execution occurs.

The optional Node bridge exchanges one JSON object per line over process pipes. It loads weights locally, uses two CPU threads, clears sequence history between calls and restricts generation with a grammar. A grammar can permit a syntactically valid slot that is absent from the current ranked list. The adapter checks the actual bounds. An interrupted inference closes the child so a later request cannot accidentally consume an earlier reply. The bridge is also released after an idle period.

## Traces and measurement

- Each attempt stores UTC start and end times, an outcome and a request ID. A monotonic clock measures span offsets, durations and elapsed attempt time. The spans are an ordered waterfall, with attributes such as document IDs, coverage, selected slot, simulated decision or model choice.
- Execution success (`ok`) describes the adapter completing. The final case failure field explains an evaluation miss such as `wrong_tool` or `false_abstention`. Both are useful in the same trace.
- Summary p50 and p95 use nearest-rank quantiles of available final-attempt durations. They include any cold start inside the attempt. Queue time, earlier retries, database writes, scoring and browser rendering are outside this measurement. Summarize recovered cases separately when studying user-perceived latency.
- Output token counts come from the model runtime's output meter. An absent measurement stays unknown. See the number of metered cases before interpreting a sum. Monetary cost is unknown.
- The comparison checks population fingerprints, scorer versions, completed counts and matching case IDs. The fingerprint includes canonical inputs, order, metadata and labels. A change to retrieval depth is a legitimate comparison on the same population. A change to the sampled rows requires a new matching baseline.
- Scores are automated checks against synthetic labels. The two-sided sign test summarizes discordant task pairs. Reused scenario templates limit the statistical independence of these observations. See [the measured report](BENCHMARK.md).

## Boundaries and operational limits

| Boundary | Current behavior | Remaining risk |
| --- | --- | --- |
| Browser workspace | A bearer capability lives in browser storage. SQLite holds the derived owner digest. Private reads and actions check ownership. Built-in suites and recorded reference runs are shared. | Anyone holding the capability can use that workspace. Browsers sharing the same profile and origin share storage. Clearing storage can lose access. |
| Local HTTP | Loopback binding, host and origin checks, JSON request checks and a fixed static asset list | A local program can reach the service. There is no internet-facing identity provider, TLS termination or perimeter defense. |
| Fixture ownership | The actor and order or document owner are synthetic attributes inside each fixture. They drive the policy evaluation. | Passing these simulated isolation checks says nothing about protection from an operating-system administrator. Test HTTP workspace isolation separately. |
| Redaction | Selected credential, email and phone patterns are scrubbed. Logs, inputs and exported traces should be reviewed before sharing. | Pattern matching can miss sensitive text and can change equality between synthetic examples. Use only artificial data. Local SQLite and exports remain readable files. |
| Trusted code | Targets and the model runtime are local code installed by the operator. Imports supply case data only. | The process lacks a plugin sandbox. A custom adapter runs with the service's permissions. |
| Durability | SQLite transactions protect state changes. Audit history records selected actions. | Host failure, disk loss, storage exhaustion and tampering are outside this design. There is no replication, retention service or tamper-proof audit trail. |

For a larger deployment, first measure queue wait, write contention and payload sizes. Add authenticated identities and retention controls before accepting private traffic. Introduce transactional job leases with expiration and fencing before adding remote workers. Keep inference behind its own capacity limit. Preserve the frozen population and the per-attempt audit trail while changing the execution infrastructure.
