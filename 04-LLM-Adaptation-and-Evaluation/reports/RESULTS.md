# What changed after adapting SmolLM2?

The adapter got **83 of 100 complete tickets right**. Two demonstrations produced eight exact records on the same tickets. The adapted model always respected the response schema. Thirteen intent errors and four urgency errors remained. Each of the 17 misses was wrong on exactly one field.

## Experiment design

One frozen SmolLM2-135M-Instruct checkpoint, one chat template and the same 100 held-out ticket texts were used throughout. The test contained five distinct issue families per intent, four variants per family, 50 explicit references and 50 missing references. Each family crosses two priorities and two reference conditions. The stem is shared within a family. Training, validation and test have 60, 10 and 25 mutually disjoint families.

The three arms use greedy generation capped at 36 new tokens, including EOS if emitted. The base and LoRA zero-shot prompts differ only by whether low-rank updates are active. Two-shot adds exactly two labeled training examples for access and returns. This choice gives limited coverage of the five intents. The prompt, demonstration IDs, all raw strings and stop reasons are in [benchmark.json](benchmark.json). No grammar, fallback or post-generation repair was used.

| Measurement | Zero-shot | Two-shot | LoRA |
|---|---:|---:|---:|
| Valid schema | 0/100 | 80/100 | 100/100 |
| Entire parsed object correct | 0/100 | 8/100 | 83/100 |
| Correct intent | 0/100 | 31/100 | 87/100 |
| Correct priority | 0/100 | 45/100 | 96/100 |
| Correct reference | 0/100 | 46/100 | 100/100 |
| Present reference copied | 0/50 | 14/50 | 50/50 |
| Missing reference rendered null | 0/50 | 32/50 | 50/50 |
| Intent macro F1 | 0.0000 | 0.2429 | 0.8685 |
| Unrelated tickets labeled other | 0/20 | 0/20 | 20/20 |
| In-domain tickets labeled other | 0/80 | 0/80 | 5/80 |
| Median latency, ms | 2228.485 | 1350.525 | 1160.08 |
| p95 latency, ms | 2761.82 | 1901.13 | 1573.97 |
| Mean new tokens | 32.91 | 17.48 | 17.20 |
| Reached generation limit | 83 | 2 | 0 |

The validator rejects extra, missing and duplicate keys, malformed JSON, invalid enums and references other than null or a four-digit ASCII string. Key order and whitespace outside values are immaterial. Invalid outputs count as misses on all fields, including absent references. Zero-shot emitted prose or otherwise malformed JSON on all 100 cases. Two-shot failures included 16 invalid intents, two invalid references and two malformed outputs.

## Intent precision, recall and F1

Each cell lists P / R / F1. Every gold class has 20 tickets. A missing predicted class receives zero precision. Invalid outputs are false negatives for the true class. They never count as abstentions. Macro F1 is the unweighted average across five classes.

| Intent | Zero-shot | Two-shot | LoRA |
|---|---|---|---|
| Billing | 0 / 0 / 0 | 0 / 0 / 0 | 1.000 / 1.000 / 1.000 |
| Delivery | 0 / 0 / 0 | 1.000 / .100 / .182 | .778 / .700 / .737 |
| Access | 0 / 0 / 0 | .556 / .750 / .638 | 1.000 / .900 / .947 |
| Returns | 0 / 0 / 0 | .275 / .700 / .394 | .789 / .750 / .769 |
| Other | 0 / 0 / 0 | 0 / 0 / 0 | .800 / 1.000 / .889 |

Other is an explicit learned response, with no calibrated confidence threshold. Two-shot sent ten unrelated requests to support labels and produced ten invalid outputs. LoRA detected all 20 unrelated requests but also abstained on five legitimate requests, a 6.25% false-abstention rate. The unrelated topics are obvious and only cover five families.

## What the model gets wrong

| Test ID | Observation | Why it matters |
|---|---|---|
| delivery-16-1 | The customer requests tracking for a gift. LoRA returns returns and correctly copies 1545. | All four gift-tracking variants have the same routing error. |
| returns-15-2 | Mailing a faulty unit back is classified as delivery. Two-shot gets this ticket right. | All four variants of this issue reverse the direction of shipping. |
| access-14-1 | A replaced phone and lost authenticator are labeled other. | A real access problem could be missed by an automatic abstention path. |
| returns-18-0 | An overdue refund is marked urgent. | The annotation policy defaults to normal without an explicit cue. A human might reasonably disagree. |
| billing-16-3 | The phrase “right now” is missed, although billing and reference 2470 are correct. | A schema check alone cannot protect the urgency queue. |

The first two families explain eight of 17 errors. A useful next experiment would introduce more varied shipping direction and urgency examples in training, then pre-register a fresh test set. Reusing these specific failures as training examples would invalidate comparisons on this test.

## What the difference means

The paired improvement in full-record accuracy was 83 percentage points over zero-shot (95% percentile interval 70 to 94) and 75 points over two-shot (61 to 87). Against two-shot, 78 tickets improved, three regressed and 19 tied. Each of 2,000 seeded draws samples 25 entire families with replacement, preserving within-family correlation and pairing. The intervals quantify variation across these sampled issue families only. They do not cover optimizer seeds, alternative prompts, annotators or real-world drift.

The Windows CPU run used a Ryzen 7 7730U and three PyTorch threads. Warm-up ran once per arm. Generation order rotated, one request at a time. Latency includes tokenization, generation and text decoding, excluding initialization, scoring and HTTP overhead. p95 uses nearest rank. The 300 generations and scoring took 468.32 seconds after warm-up. Longer zero-shot completions and longer two-shot inputs affect timing. These observations do not establish a general adapter speedup.

## Optimization record

| Checkpoint | Step | Validation NLL in nats per answer token |
|---|---:|---:|
| Frozen base | 0 | 1.772934 |
| Epoch 1 | 60 | .121244 |
| **Selected epoch 2** | **120** | **.091055** |
| Epoch 3 | 180 | .093439 |
| Epoch 4 | 240 | .120060 |

Training took 284.98 seconds including setup and validation. Loss on later training batches fell even as validation loss rose. The retained checkpoint was chosen by minimum validation NLL. Teacher forcing supplies the correct answer prefix, so the loss is not a percentage of correct generated records. The [run record](../adapter/run.json) retains loss, learning rate and gradient norm for every step. The adapter is 2,000,432 bytes. Base weights occupy 269,060,552 bytes on disk. Both are required for inference and the FP32 runtime uses additional RAM.

## Live verification outside the benchmark

After launching start.cmd on port 8770, a fresh request used the text “My account is locked. Urgent! Ticket #6307.” Zero-shot produced prose, two-shot returned access and urgent with a null reference, and LoRA returned access, urgent and the string 6307. The API served the checkpoint whose SHA-256 starts with 9b8d323051cc. This smoke test has no effect on the reported scores.

The dataset covers a small synthetic English domain with one issue, at most one four-digit reference and a simple urgency policy. No claim is made about genuine customers, multilingual messages, multiple references, adversarial instructions or production readiness.
