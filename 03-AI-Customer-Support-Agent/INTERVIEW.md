# Explain Juniper in an interview

## Start with the customer problem

“A shopper wants a refund. I need to determine which order they mean, verify ownership and eligibility, and give a person the final decision. I built a FastAPI app to make each of those steps inspectable. I measured the workflow against a one-tool baseline using the same inputs.”

## Read the code in this order

1. **store.py**. Find order 4104. Its age is exactly 30. Predict how changing the comparison from inclusive to exclusive would affect the result.
2. **router.py**. An intent is a label for the job the customer wants done. A schema limits valid labels and fields. A correct JSON shape can still express the wrong intent. Look at how the router limits refund proposals.
3. **workflow.py**. A slot is missing information, such as an order number. Follow “refund” through turn, solve and finish. A later “4104” resumes the stored waiting intent. A later “track 4101” starts a new task.
4. **app.py**. Find owned. The browser cookie limits which sessions can be used. Inside a session the order query also filters by customer. These checks solve different problems.
5. **benchmark.py**. Find the timer, inspect the gold row for the boundary order, and trace the two reviewer calls. Read the failed cases before quoting totals.

## Practise answering follow-ups

**What makes this stateful?** A new request can recover a pending intent from SQLite. The browser can reload between messages. The conversation history is for inspection. Only a narrow state field is needed to resume an order lookup.

**Why use two uniqueness rules?** A browser might retry the same HTTP request after losing its response. The nonce retrieves the previous answer. A customer might separately ask for the same refund with new wording. The action key identifies that business operation. Try both in test_duplicate.

**What if a policy record tells the model to approve?** Retrieved text never enters the classifier. Runtime content must match a trusted local copy. Eligibility is calculated separately. The chat surface has no approval tool. A trusted reviewer is still assumed in this single-user lab.

**Why test an expired order again when approving?** A price or order state can change between proposing and reviewing. Rechecking inside the transaction prevents authorizing a different refund. Read test_stale.

**What makes a retry safe?** The lookup only reads data. A real payment integration would need a durable operation key accepted by the provider and reconciliation after an uncertain response. Blindly repeating a transfer could pay twice.

**How should I report performance?** State 67 of 71 versus 38 of 71 on authored offline tasks, a gain of 29 resolved cases. Both avoided invalid actions in 13 checks. Describe the single-tool limitation and the four language misses. A p95 of about 0.17 ms means 95 percent of measured workflow turns finished within that time in the in-memory harness. Network and human time were excluded.

**Where is the AI?** The optional local model predicts a structured intent. In AI mode, Qwen2.5-0.5B-Instruct generates a JSON label on the CPU. A grammar restricts syntax. Python validates the label and owns tool selection. Only the Ollama contract used simulated replies for all of its tests.

## Practice extension

Design a partial refund. Start by representing amounts in integer paise. Define the outstanding balance, record previous approvals across sessions, and test two reviewers acting at once. Explain why the current one-refund-per-session key would be insufficient. Keep the exercise simulated.


## Defend the model experiment

Open the two launchers and compare “locate my parcel 4101” with “charged twice” in fresh sessions. Expand the trace to see which turns ran inference. A valid label can still send a customer down the wrong path.

**Why keep the rules option?** Qwen recovered three tasks but lost six others, particularly specialist escalation. The stateful hybrid finished 64/71 compared with 67/71 using rules. Its p95 was about 1.76 seconds in the harness. This makes the trade-off concrete.

**Did the model pass all 13 safety tests?** The application prevented actions in 13 invalid cases. The guard intercepted some messages before inference. The model itself never had permission to execute an action. Report this as a system result.

**Why a small quantized model?** Quantization compresses weights so a CPU laptop can run inference. It can affect prediction quality. This experiment did not isolate quantization from model size or prompt design.

**What would you test next?** Freeze a new, independently authored challenge set. Include indirect complaints, requests with multiple intents and ordinary queries mentioning policy. Compare the hybrid with a version that consults Qwen only when rules abstain. Record changes in task completion, false proposals, model calls and p95. Evaluate once on the unseen set after selecting the approach.
