# From first search to interview

## 1 · Follow one document

Start in samples.py. Operations.pdf is built from six lines, each rendered as a physical page. The parser extracts strings, preserving page numbers before splitting. A chunk is a searchable window. For 150 words, the first window contains words 1–100, the next 81–150. Twenty words repeat to preserve context at the boundary. Overlap costs storage and can crowd the top five with near duplicates. Page boundaries take priority so a citation never spans two pages. A sentence crossing pages can be lost.

Read the passages schema in engine.py. The generated ID identifies a window. The owner controls access. The filename and page support inspection. The body is whitespace-normalized text. Saving normalized text keeps the database simple but loses layout, images and table structure. An upload transaction inserts every window together. A duplicate filename in the same library is rejected. SQLite survives restarts. The in-memory vector cache is reconstructed on demand.

**Exercise** — upload two pages separated by a form feed. Put a different project code on each page. Check that the returned page follows the code. Then try an image-only PDF and explain why OCR would need its own quality checks.

## 2 · Learn the two search signals

BM25 splits the question into terms, removes common words and counts occurrences. Rare terms distinguish pages. A term seen on every page contributes little. The score for each term multiplies inverse document frequency by tf × 2.5 / (tf + 1.5 × (0.25 + 0.75 × length / average length)). Doubling frequency eventually adds little. Length normalization prevents long chunks from winning simply through repetition. Try an exact internal product code. Then replace it with a synonym and inspect how the signal changes.

MiniLM turns subword tokens into contextual vectors. Single-example inference truncates at 256 tokens and disables padding. The encoder produces a vector per token. Mean pooling averages them into 384 numbers, then division by vector length gives a unit vector. The dot product of two unit vectors equals cosine similarity. Similar meaning may survive a vocabulary change. Similarity is neither a probability nor a guarantee that two numbers or dates agree.

A debugging lesson from this build involved a saved tokenizer that padded a tiny input to 128 positions. Treating those positions as words distorted vectors. The regression test checks attention length and unit norm. With batched inputs use an attention mask in both inference and pooling. A hundred whitespace words may exceed 256 subwords for technical text, so truncation still matters.

## 3 · Trace a question

For “What is backup retention?” the useful words are backup and retention. SQL first returns shared and owned chunks. This order matters. Filtering after a global top five can hide legitimate results and leak private metadata. Each ranker sorts the permitted rows. In hybrid mode each positive result earns 1/(10 + rank) per list. First in both earns 2/11. Reciprocal rank fusion avoids adding raw BM25 values to cosine values with unrelated scales. It also discards the margin between first and second.

For each of eight candidates, split into sentences and keep the one covering the largest fraction of distinct query terms. Hybrid adds that fraction to the fusion score and sorts again. The UI shows the underlying search score and coverage separately. The first five remain inspectable. The reader requires two distinct terms and at least .66 coverage in the winning sentence. This is a heuristic. It misses synonyms, can accept an incorrect qualifier and cannot combine two policies. A refused result can still show candidates so the user can audit the decision.

**Exercise** — ask “vacation entitlement”. Inspect whether the annual leave page appears. A retriever can find it while the literal reader refuses it. Record the first failing stage before changing any model.

## 4 · Understand generation and safety

RAG retrieves context at question time and supplies it to an answer component. It does not retrain the model when an employee uploads a policy. This lab uses sentence extraction by default. Optional Ollama generation receives one accepted quote and the question. Only validated source excerpts may appear. Even a correctly cited passage can be misinterpreted.

Treat every document as data. A sentence telling a model to disclose other documents is an indirect prompt injection. A keyword filter is a warning layer. The important boundaries are authorization before search, minimal model context, no tool execution, text-only rendering and independent citation display. Test the same filename across owners and verify that private passages never appear in another user's candidates. Keep secrets out of source control, test fixtures and logs.

## 5 · Measure and defend the design

Read evaluate.py next to REPORT.md. Suppose the correct page ranks first, third and outside five for three questions. Recall@3 is 2/3 and MRR@5 is (1 + 1/3 + 0)/3, about .444. Recall measures availability while MRR rewards ordering. The page-plus-span test additionally asks whether the final quote contains the target. Substring checks may accept a negated statement or miss a valid paraphrase. Quote support checks provenance only. For real use add blinded human review of correctness, completeness, refusals and harmful errors.

Latency percentiles describe the waiting experience. In 100 sorted observations the nearest-rank p95 is item 95. Separate cold startup, warm retrieval and generation. Report corpus size, question mix and machine before comparing experiments.

**Interview prompts**

- Why SQLite? Transactions and simple owner filters keep a small demo inspectable. Every search still scans all allowed text. At scale precompute versioned embeddings, use an inverted index and permission-aware approximate nearest neighbor search, then measure lost recall against exact search.
- How would you handle policy revisions? Store document hashes, effective dates and immutable versions. Reindex changed pages atomically. Retire outdated vectors and preserve the version cited by each historical response subject to deletion policy.
- How would you improve abstention? Collect near-miss questions with exceptions, dates and jurisdictions. Tune thresholds only on development data. Freeze settings and evaluate a separate untouched set. Track false answers and false refusals separately.
- What would you show in a demo? One successful citation, one semantic retrieval with a reader failure, one access-control test and a measured latency tradeoff. Explain the limits before discussing expansion.

## 6 · Why generate an excerpt?

Follow reader.py and reader.mjs. A generative model predicts one output token at a time. The grammar limits the shape of its JSON. The model still chooses the answer string and a source label, S1 or NONE. This uses real autoregressive generation for short span selection. It cannot publish free-form synthesis. The original sentence stays authoritative.

1. Filter by ownership and run retrieval. Keep the ordinary two-term requirement. In Qwen mode also require every distinct non-stopword query term in the winning sentence. This conservative rule sacrifices paraphrases. It also cannot understand negation.
2. Send the question and that single allowed sentence to the worker. S1 has meaning only within this request. The model has no database, history or action interface.
3. Reject missing fields, extra fields, a different source, zero output tokens, an empty phrase, partial words or text absent from the sentence. Check the sentence belongs to the returned chunk and its ID matches the server citation. Bind the display to the actual document and page on the server. Never accept a generated path or page number.
4. Keep the whole sentence visible. A valid excerpt can omit a negation or a unit. Validation establishes textual provenance alone. When validation fails the server discards the draft and displays the extractive answer with a warning. If retrieval fails, no worker starts.

Interview exercise — compare cases 5 and 81 in reader-pilot.json and reader-results.json. Which component changed? The extra coverage rule rejects a valid mileage paraphrase and a missing twins qualification. The model weights stayed fixed. Test an independently labeled set before attributing any gains to generation.

