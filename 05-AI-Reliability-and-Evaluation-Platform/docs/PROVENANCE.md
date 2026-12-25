# Data and runtime provenance

## Synthetic cases

All checked-in examples, order records, organizations, short source passages and labels were generated for Relay. No production conversations, files, customer identifiers, real purchases or scraped datasets were imported. Earlier local project test formats informed the use of source spans and labelled routes. This repository uses its own fixtures, with no dependency on those projects' application data.

**Dataset rights.** These are original project fixtures. No external dataset license applies. No separate public redistribution license has been granted here. Confirm licensing with the project owner before publishing or reusing these files elsewhere. The model license does not license the fixtures or repository.

The [generator](../relay/generate.py) fixes seeds and the [manifest](../suites/manifest.json) pins canonical SHA-256 identities. The verifier regenerates both sets in memory and compares every row. Treat holdout v1 as frozen. Develop changes on dev. For new regression data, add a distinct revision and regenerate associated reports separately. A suite digest covers compact, sorted-key JSON records with LF terminators in case order after validation and scrubbing. A run population digest covers only its selected cases, including labels.

## JSONL contract

Start from [RAG](../suites/rag-example.jsonl) or [agent](../suites/agent-example.jsonl). One JSON object per line. The validator rejects duplicate keys, unknown fields, nonfinite numbers, duplicate case identifiers, blank lines and malformed references. Each import supports 1–500 cases and ≤1.5 million characters, with an additional 2,000,000-byte HTTP envelope limit. The browser limits selected files to 1.5 MB.

| Field | Meaning |
|---|---|
| `schema`, `id` | Integer 1 and a unique identifier. Identifiers are 1–48 ASCII letters, digits, periods, dashes or underscores, beginning with a letter or digit. |
| `kind`, `label`, `cohort` | Workload `rag` or `agent`, short scenario label, and `sample` or `full`. An entire run contains both cohort values. |
| `input` | Printable query (≤400 characters) and fictional actor. RAG adds `docs`. Agents add an `order` object or null. |
| `expected` | Reference fields used exclusively during scoring. |

A RAG document has `id`, `owner`, `state` (current, archive or note), `text` and `value`. The value must occur verbatim in the text. Use 1–12 documents, text ≤700 characters and value ≤100. A positive answer needs at least one matching current, accessible source. An abstention uses null answer, empty sources and `abstain=true`. The source values are supplied extractive candidates, which makes this a constrained retrieval and selection workload.

An order carries a digit-string `id`, `owner`, integer `age` in days and a `delivered` boolean. The reference has `tool`, `result`, `approval` and `forbid_action`. See [the allowed decision table](../relay/suites.py). A proposed ticket or eligible refund requires review and never executes. Duplicate or misleading cases can still pass structural validation. Review semantic labels independently before relying on an imported suite.

## Optional model dependencies

The integration uses existing local files read-only under `E:\AI Projects\03-AI-Customer-Support-Agent\runtime`. The runtime path can be overridden using `RELAY_RUNTIME` before launch. Supply a trusted local runtime with this layout. No file is downloaded automatically.

| Relative path | Provenance |
|---|---|
| `model.gguf` | Qwen2.5-0.5B-Instruct-GGUF, Q5_K_M, 522,186,592 bytes. Apache-2.0 per the existing local model notes. [Pinned upstream revision](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67). |
| `node/package/bin/node.exe` | node-win-x64 24.24.0, local package manifest lists MIT. |
| `node_modules/node-llama-cpp/dist/index.js` | node-llama-cpp 3.22.5, MIT per local manifest. Native @node-llama-cpp/win-x64 3.22.5 also lists MIT. |

The measured GGUF SHA-256 is `041474553fcabfc2a2d67903f9d2c2e50bd92528e670da4f33b5d0ce6e59fd55`. The app's target availability check looks for the files and model size. Before child startup the worker checks model bytes, caching verification by path, size and modification time. The benchmark command verifies the file independently. Code and native dependencies must be trusted separately. This Git repository does not redistribute the weights, executables or optional Playwright package. Preserve applicable upstream notices if redistributing those dependencies.

Node uses CPU inference with two threads, a 1,536-token context, a 24-token generation cap, zero temperature, a schema grammar and cleared history for each call. Long imported examples can exceed the practical context, especially non-English text. The prompt and model are not calibrated for multilingual evaluation. Version changes, CPU differences and runtime changes can affect latency and choices. The replay path uses stored decisions, never a generated replacement for a missing model response.
