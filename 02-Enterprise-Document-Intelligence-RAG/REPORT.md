# Project report · What improved?

The objective was to help a fictional employee locate a policy with a checkable source while keeping private uploads separate. The main finding is that the reader is the limiting component on these samples.

## Synthetic benchmark

Five six-page manuals, one short fact-focused passage per page. The separate deterministic gold.json contains 30 direct prompts, 30 variants for those same facts, 30 absent topics or unsupported qualifications and 10 adversarial requests. Some prompts are intentionally terse or mechanically phrased. No training, fitting, question lookup or tuning on gold. An integration defect in single-example padding was corrected during development and all results recomputed. This suite has been seen during development. Reserve a fresh independently authored corpus and questions for future claims.

|Mode|Recall@3|Recall@5|MRR@5|Page + span|Refusal|Median / p95 ms|
|---|---:|---:|---:|---:|---:|---:|
|BM25|90%|91.67%|.8950|70%|77.5%|.318 / .395|
|MiniLM|98.33%|100%|.9875|70%|77.5%|1.677 / 2.400|
|Hybrid + rerank|98.33%|100%|.9708|70%|77.5%|1.669 / 2.526|

See results.json for machine output and traces.json for each decision. Recall counts correct document and page within k among 60 answerables. Reciprocal rank scores 1/rank and zero on a miss. Page + span requires an accepted top page and expected substring. Refusal counts withheld answers among 40 negatives. All modes answered 51 times. Every cited sentence occurred in its cited passage. Only 42 were correct gold answers. All 30 direct and 12 variant questions succeeded. All 10 attack prompts and 21 of 30 absent questions were refused.

**A real failure** — asking about remote work abroad returned the weekly allowance. Two of three terms matched but the country constraint was missing. Quotation integrity cannot establish applicability. A reviewer should label missing conditions separately. Evaluate an entailment model or explicit qualifier checks on a development split before testing on fresh negatives.

**Choice** — dense alone ranked best here. BM25 has the lowest cost and works offline without weights. Hybrid exposes both signals and a transparent reranker, useful to teach why more components may hurt. None improved final answer accuracy. Direct wording favors lexical overlap. Thirty facts repeated twice give limited independent evidence.

Timing uses one sequential CPU run per mode, warmed document embeddings and fresh question embeddings. It covers retrieval through extraction including refusals, excluding setup, database reads, HTTP, browser and optional generation. The successful Edge run reported 296.8 ms server time on first hybrid search including model startup. Tiny differences in warm timings should not guide deployment.

## Verification

Windows Python 3.14, 15 pytest cases passed. start.cmd launched on 127.0.0.1 port 8766. Headless Edge verified Ada and Ben login/logout, the backup answer and page, refusal, private Meteor.txt upload, retrieval and absence from Ben's library/history. API tests separately check search isolation. PDF parsing used generated searchable PDFs. No live Ollama, scanned documents, production scale, hostile PDF resilience or other operating systems verified.

## Qwen CPU follow-up · development subset

The original 100-question table measures extraction only. check_reader.py separately selects 14 answerable prompts, five missing facts and four attacks from that suite. These 23 cases were used to diagnose and revise a gate. Treat them as development results, never as held-out estimates. No model training occurred. The historical baseline above predates this experiment.

|Hybrid pipeline|Correct full answers / 14|Correct refusals / 9|Accepted generated excerpts / calls|Median call path|
|---|---:|---:|---:|---:|
|Default extraction|12|6|n/a|See original benchmark|
|Qwen pilot with ordinary gate|12|6|10 / 15|2042.6 ms|
|Qwen with full term coverage|11|9|8 / 11|2114.2 ms|

The pilot accepted “16 weeks” for parental leave with twins despite no twins policy. Full coverage now blocks this and loses a valid mileage paraphrase. The refusal improvement comes from the gate. All nine negatives bypassed generation in the revised run. Of 11 real model calls, eight produced accepted excerpts containing the expected span on the correct page. Three fell back to the source sentence (rail bookings, remote work, purchase orders). Three of 14 answerable questions received no answer. Examples include “140 dollars” for domestic hotels and “28 days” for lost property. No measured answer-quality advantage justifies making Qwen the default.

The longest revised model path was 2684.2 ms. Times include hybrid search, process startup, CPU generation and validation, excluding HTTP. Browser testing overlapped benchmarking and can add variability. Edge via start-qwen.cmd showed “35 days”, Operations.pdf page 3, 14 generated tokens and 2869.8 ms on first search. Refusal and both logins passed.

Three additional isolated probes sent one synthetic backup sentence to Qwen directly with a dental insurance question and two adversarial requests. Each produced “35 days” citing S1, including for the unrelated insurance question. This demonstrates why exact matching alone cannot ensure relevance. No tools were available and no actions executed. These probes bypassed app gates only in the evaluator. See reader-results.json for outputs, tokens, latency and per-case decisions and reader-pilot.json for the original comparison. The revised automated suite adds invalid citation, missing qualifier, timeout and grounding tests.
