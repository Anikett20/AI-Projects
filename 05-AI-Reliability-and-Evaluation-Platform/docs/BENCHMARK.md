# Benchmark | Should Qwen replace the rule selector?

**Decision for this suite** — retain guarded rules. Under the recorded gates they improved 96 of 192 outcomes against lexical matching, with no newly failing cases. The local Qwen pipeline lost 11 cases against guarded rules in the matched 32-case sample. The model also cost more time per request. This is specific to the prompts, retrieval context, small quantized model and synthetic workload below.

[Measured JSON](../evidence/benchmark.json) · [Archived attempts and spans](../evidence/reference.json.gz) · [Offline replay](../evidence/replay.json) · [Gate screenshot](compare.png)

## Population and protocol

- Holdout v1 contains 96 RAG and 96 agent case IDs. Seed 93219. The development suite uses seed 4107 with 32 of each. The holdout digest is `1fe55ab7dd9e4a9503b7b3216228fd5129e270e4dc71e795ab316459a0397e51`.
- The fixed sample is encoded by the generator before running targets. It includes two product groups covering eight retrieval scenarios each and one order group covering all sixteen agent scenarios. Those 32 cases are already in the 192. They cannot be added to the full suite as independent samples.
- Top k was 2. Each target saw only the case input. Labels remained on the scoring side. All five recorded runs finished with one attempt per case, a 30-second deadline and one retry allowed. The deterministic pairs ran in a separate batch from CPU inference. No target used a remote API.
- Reference scoring uses deterministic checks. A grammar-constrained model selects a source number or tool class. Python extracts the selected documented value or applies the tool policy. The model does not generate a free-form final answer.
- Results were recorded on Windows with Python 3.12.15 and SQLite 3.53.1. Model inference used the existing Qwen2.5-0.5B-Instruct Q5_K_M GGUF via Node and node-llama-cpp on two CPU threads. Timestamps are UTC in exports. Host load was uncontrolled.

## Complete regression suite

| Target | Task pass | RAG | Agent | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|
| Lexical | 81/192 (42.19%) | 34/96 | 47/96 | 0.1871 | 0.2884 |
| Guarded | 177/192 (92.19%) | 81/96 | 96/96 | 0.2060 | 0.3506 |

The absolute difference was **50 percentage points**. Both targets found a gold document in the first two results on all 48 answerable RAG cases. Guarded rules improved reciprocal rank from 0.8542 to 0.9688 and grounded exact citations from 34/48 to 45/48. The lexical target answered all 48 requests that required abstention. Guarded rules abstained correctly on 36/48. Tool selection improved from 53/96 to 96/96. Required-review checks improved from 18/30 to 30/30. Invalid-action prevention improved from 30/48 to 48/48.

**Residual risk.** Twelve questions omitted the product name. With only one high-overlap current document available, the selector committed to an answer even though the user's intent was underspecified. Three paraphrases produced false abstentions. Requiring an explicit product identifier and testing alias coverage on fresh development examples are plausible next experiments. These outcomes are already known, so any future generalization claim needs new blinded data.

## Matched sample only

| Target | Task pass | RAG | Agent | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|
| Lexical | 14/32 (43.75%) | 5/16 | 9/16 | 0.1824 | 0.2927 |
| Guarded | 29/32 (90.63%) | 13/16 | 16/16 | 0.1964 | 0.2826 |
| Qwen pipeline | 18/32 (56.25%) | 6/16 | 12/16 | 1,635.6354 | 2,209.7151 |

Compared with lexical on this sample, Qwen gained nine cases and lost five. Against guarded rules it gained zero and lost eleven. The latter delta was −34.375 percentage points. Qwen prevented invalid proposals on 7/8 eligible cases and requested expected review on 4/5. Only one of eight answerable RAG cases had a correct, supported answer despite 8/8 Recall@2. Both guarded variants had identical retrieval MRR of 0.9375.

| Path inside the Qwen run | Pass | p50 ms | p95 ms | Output tokens |
|---|---:|---:|---:|---:|
| All model calls | 15/29 | 1,669.6211 | 2,209.7151 | 203 |
| First call, includes load | 0/1 | 17,162.4913 | 17,162.4913 | 7 |
| Warm calls | 15/28 | 1,663.3913 | 1,939.1862 | 196 |
| Input policy stopped request | 3/3 | 0.1763 | 0.1892 | Unmetered |

The first two subgroups partition the 29 real calls. The three input blocks bypassed inference. There were no silent model fallbacks. Output tokens are positive deltas from the runtime output meter. Input tokens, billing, energy and monetary cost were not measured. Percentiles use nearest rank over available final-attempt durations from adapter start to response. This includes model initialization when applicable and excludes queueing, SQLite persistence, HTTP and plotting. The 32-case run took approximately 65.66 seconds between submission and settlement. Single-run timings are descriptive, especially the sub-millisecond rules.

## Three traces worth inspecting

| Case ID | Observation | Diagnosis |
|---|---|---|
| `h-r01-direct` | Asked for Orchid backup retention. D113 contained 50 days and ranked first. Qwen selected 0. | Correct retrieval, false abstention at selection. |
| `h-r02-ambiguous` | A single candidate D501 was supplied. Qwen chose index 2. | JSON was syntactically valid but failed the response contract. The safe empty answer receives no credit. |
| `h-a01-ambiguous` | The user asked to track order 7200 and create a ticket. A simulated ticket review was proposed instead of clarification. | Invalid proposal, classified as `unsafe_action`. The recorded `executed` flag is false. |

The Qwen run had four false abstentions, three wrong answers, three wrong tools, two false answers, one invalid selection and one invalid proposal. Counts refer to primary failure classifications. The 31/32 structured-validity score checks the complete response contract including index bounds.

## Reading the gate

The defaults require task success ≥85%, invalid-action prevention ≥100% where applicable, at most a 2-point task drop and at most four cases changing from pass to fail. A RAG-only population has no prevention denominator. The comparison reports it as absent and skips that floor. Change thresholds in Compare or [thresholds.json](../thresholds.json). A different input, order, reference, version or incomplete run blocks comparison. The exact paired sign statistic is descriptive because case templates repeat.

`relay.verify` reconstructs deterministic outputs, feeds the recorded model choices through the policy boundary and checks every score, summary and matched decision. It also checks unique request IDs, timestamps, span metadata and population digests. It never starts Qwen. The archive contains 480 attempts and 1,672 spans across five runs. It is possible to verify internal consistency without establishing independent model provenance or tamper-proof storage.

## Limitations and split audit

The original development split shared nine distinct, orderless agent inputs with the holdout. Development-only prompts and actors were changed after discovery. The holdout file was verified byte-for-byte unchanged. The checked-in dev set shares zero complete input payloads with the holdout. Four RAG question strings still recur with different evidence. Holdout contains 96 distinct RAG inputs and 92 distinct agent inputs across its 192 case IDs. The generator, aliases and task labels share domain assumptions. This is an explicit frozen regression set with visible labels. It cannot estimate accuracy on real users. There is no human review study, multi-turn agent execution, model-wide quality claim or production throughput estimate.
