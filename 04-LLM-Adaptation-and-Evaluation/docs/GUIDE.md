# Relay learning and interview guide

## Trace a single prediction

Open [the saved experiment](../reports/benchmark.json) and search for delivery-18-3. The customer reports a late arrival, asks for help as soon as possible and supplies reference 7725. The target is a delivery request with urgent priority and a string reference.

1. Locate the same ID in [the test data](../data/test.jsonl). The input to the engine is only the text. The ID and family encode the answer and must stay outside the prompt.
2. Inspect Engine.prompt in [engine.py](../lab/engine.py). Zero-shot and LoRA receive the same instructions. Two-shot inserts two training dialogues before the ticket. Examine the input token counts for this case, 88 versus 171.
3. In Engine.infer, a switch controls all low-rank branches. Greedy generation is limited to 36 tokens. The base echoes the message. Two-shot predicts returns and drops the reference. LoRA predicts the correct record.
4. Read parse and assess in [metrics.py](../lab/metrics.py). Try changing the quoted reference to a number. The parser rejects the entire record. Change only the priority to normal instead. The object remains valid and gets two fields right but fails exact match.
5. Find returns-15-2. Two-shot succeeds where LoRA fails. Explain why a single good demonstration is insufficient evidence for choosing a model.

## How the adapter learns

For a frozen matrix W of shape output by input, the additional branch is (alpha / rank) B(Ax). A has shape rank by input and B has shape output by rank. B starts at zero, so the base prediction is initially unchanged. The first backward pass can update B while A has a zero gradient through that branch. Later steps update both.

Rank is 8 and alpha is 16. At each adapted decoder block the four input/output sizes are 576/576 for Q, 576/192 for V, 576/576 for O and 1536/576 for MLP down. Each pair adds rank times the sum of its dimensions.

~~~text
8 × (1152 + 768 + 1152 + 2112) = 41,472 parameters per block
12 × 41,472 = 497,664 trainable parameters
497,664 / 134,515,008 ≈ 0.370% of the frozen base count
~~~

This is a custom PyTorch LoRA implementation with FP32 computation. There is no quantized training or full-weight update. The adapter is stored separately in safetensors with this implementation's module names. Load it through the supplied engine.

### Why training fits a CPU

The first 18 decoder blocks are frozen and provide identical hidden states for each fixed teacher-forced input. Cache these states once per example in RAM. Recompute the last 12 blocks at each update. Reusing outputs from a trainable layer would give stale activations. During generation the prefix changes with the model's own tokens, so this training cache cannot replace autoregressive decoding.

The trainer concatenates the prompt and answer except its final token. The last prompt position predicts the first answer token. The last answer position predicts EOS. Prompt and padding positions receive no direct loss. Earlier real positions cannot attend to later padding under the causal mask. Inspect the decoder parity checks and [runtime tests](../tests/test_runtime.py) before trusting this optimization.

The run uses four examples per step, 60 steps per epoch, four epochs, a 128-token safety cap and an observed maximum of 109. AdamW uses weight decay 0.01, gradient clipping at norm 1, a ten-step warm-up factor and cosine decay with an LR scale of 0.0015. Seed 5205 controls shuffling and initialization. The held-out test is outside checkpoint selection.

## Interview questions

**How do you know the improvement comes from adaptation?** Compare LoRA with the zero-shot arm. Both share the same exact prompt, underlying checkpoint, held-out inputs and greedy decoder. Only the low-rank branch changes. The two-shot arm tests a separate, limited prompting strategy. The experiment lacks a broad search of prompt designs and multiple adaptation seeds.

**Why split templates before generating examples?** Each issue produces four closely related tickets. A random row split could place the same issue in training and test with only an urgency cue changed. Grouping and checking normalized messages, issues and references prevents that shortcut. Shared vocabulary and similar meanings can still cross splits.

**Why choose epoch two?** Validation NLL reached its minimum there. Epoch four saw a higher validation loss even as training loss became very small. The checkpoint rule uses validation observations only. The 83% exact-match score comes from separately generating complete answers on the test examples.

**How can schema accuracy be perfect with poor routing?** A syntactically permitted value can still be wrong. Thirteen adapted intents and four priorities were wrong. An invalid answer is also a missed gold class. It has no predicted support label and does not receive abstention credit.

**How do you compute delivery F1?** Fourteen correct delivery outputs, 18 predicted deliveries and 20 expected deliveries give precision 14/18 and recall 14/20. F1 is 28/38, approximately 0.737. Macro F1 averages the five per-class scores.

**What does the 75-point advantage over two-shot mean?** On the same 100 tickets, 78 changed from incorrect to correct and three changed the other way. The paired bootstrap samples all four variants of a family together. Twenty-five families are a small basis for generalization. The uncertainty interval describes this synthetic sample only.

**Would you put the system into production?** Start with human review. Investigate reversals between outbound delivery and inbound returns. Check copied values against the input, define escalation rules, measure multilingual and noisy data, evaluate ambiguous requests, and compare stronger baselines on a new authorized validation set. A valid JSON object alone should never authorize an account change.

## Practical exercises

- In Compare, change just an urgency phrase, then remove the reference. Inspect which fields change. Record new examples separately from the frozen benchmark.
- Use the Evaluation selector to find 20 correct other predictions and five false abstentions. Compute other precision and decide whether abstention is appropriate for a lost authenticator.
- Plot the curves in Training. Explain why a monotonically falling training loss is compatible with a worsening validation score.
- Read [the evidence tests](../tests/test_evidence.py) to see how metric drift can be detected without another 300 generations. Keep the original adapter and evidence together before trying any new experiment.
