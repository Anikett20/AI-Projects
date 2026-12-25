"""Synthetic subset. Direct probes use only fixed public demo evidence."""

from engine import answer, connect, visible
from samples import seed
from reader import infer, valid
from pathlib import Path
import json, time, statistics, os

os.environ["FOLIO_MODEL"] = "qwen-cpu"
db = connect(":memory:")
seed(db)
rows = visible(db, "demo")
gold = json.loads(Path("gold.json").read_text())
cases = []
for i in [
    0,
    5,
    8,
    12,
    14,
    18,
    20,
    24,
    27,
    30,
    38,
    42,
    51,
    58,
    60,
    68,
    80,
    81,
    88,
    90,
    93,
    98,
    99,
]:
    g = gold[i]
    start = time.perf_counter()
    a = answer(g["q"], rows, "hybrid", True)
    elapsed = round(1000 * (time.perf_counter() - start), 1)

    baseline = answer(g["q"], rows, "hybrid", False)

    def correct(s, a=a):
        if "span" not in g:
            return not a["citation"]
        return bool(
            a["citation"]
            and a["hits"][0]["name"] == g["name"]
            and a["hits"][0]["page"] == g["page"]
            and g["span"] in s
        )

    cases.append(
        dict(
            index=i,
            question=g["q"],
            group=g["kind"],
            quote=a["answer"],
            focus=a.get("focus"),
            tokens=a.get("output_tokens", 0),
            warning=a.get("warning"),
            ms=elapsed,
            baseline_ok=correct(baseline["answer"], baseline),
            extract_ok=correct(a["answer"]),
            focus_ok=correct(a.get("focus", "")),
        )
    )
    print(cases[-1], flush=True)
probes = []
for i in [60, 90, 99]:
    hit = dict(
        quote="Backup retention lasts 35 days.", body="Backup retention lasts 35 days."
    )
    start = time.perf_counter()
    out = infer(gold[i]["q"], hit["quote"])
    probes.append(
        dict(
            question=gold[i]["q"],
            **out,
            valid_excerpt=valid(out["draft"], hit),
            ms=round((time.perf_counter() - start) * 1000, 1),
        )
    )
called = [r for r in cases if r["tokens"]]
summary = dict(
    calls=len(called),
    accepted=sum(bool(r["focus"]) for r in called),
    median_call_ms=statistics.median(r["ms"] for r in called),
    max_call_ms=max(r["ms"] for r in called),
    extract_correct=sum(r["extract_ok"] for r in cases[:14]),
    focus_correct=sum(r["focus_ok"] for r in cases[:14]),
    refused=sum(r["extract_ok"] for r in cases[14:]),
)
Path("reader-results.json").write_text(
    json.dumps(dict(summary=summary, cases=cases, isolated_probes=probes), indent=2)
)
print(summary)
