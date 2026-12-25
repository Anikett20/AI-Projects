import json, time, statistics
from pathlib import Path
from engine import connect, visible, answer, embed
from samples import seed

db = connect(":memory:")
seed(db)
rows = visible(db, "test")
gold = json.loads(Path("gold.json").read_text())
report = {}
traces = []
for mode in ("bm25", "dense", "hybrid"):
    embed.cache_clear()
    if mode != "bm25":
        for r in rows:
            embed(r["body"])
    ranks = []
    elapsed = []
    quoted = []
    correct = []
    reject = []
    groups = {}
    for g in gold:
        start = time.perf_counter()
        a = answer(g["q"], rows, mode)
        elapsed.append(1000 * (time.perf_counter() - start))
        hit = a["citation"] is not None
        if hit:
            quoted.append(
                any(r["id"] == a["citation"] and a["answer"] in r["body"] for r in rows)
            )
        rank = None
        if "name" in g:
            rank = next(
                (
                    i
                    for i, r in enumerate(a["hits"], 1)
                    if (r["name"], r["page"]) == (g["name"], g["page"])
                ),
                0,
            )
            ranks.append(rank)
            ok = hit and rank == 1 and g["span"] in a["answer"]
            correct.append(ok)
        else:
            ok = not hit
            reject.append(ok)
        groups.setdefault(g["kind"], []).append(ok)
        traces.append(
            dict(mode=mode, q=g["q"], rank=rank, answer=a["answer"], passed=ok)
        )

    def rate(values):
        return round(statistics.mean(values), 4)

    report[mode] = dict(
        recall3=rate([0 < i <= 3 for i in ranks]),
        recall5=rate([bool(i) for i in ranks]),
        mrr5=rate([1 / i if i else 0 for i in ranks]),
        quote_support=rate(quoted) if quoted else None,
        answered=len(quoted),
        span_page_accuracy=rate(correct),
        refusal=rate(reject),
        by_group={k: rate(v) for k, v in groups.items()},
        median_ms=round(statistics.median(elapsed), 3),
        p95_ms=round(sorted(elapsed)[94], 3),
    )
for key, data in [("results", report), ("traces", traces)]:
    Path(key + ".json").write_text(json.dumps(data, indent=2))
print(report)
