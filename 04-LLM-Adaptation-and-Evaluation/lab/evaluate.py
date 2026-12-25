"""Held-out free generation. One warm request per arm then a rotating, paired test."""

import json
import time

from . import ROOT
from .corpus import read
from .engine import CAP, DEMO_IDS, INSTRUCTION, MODES, Engine
from .metrics import assess, paired, summarize
from .verify import check, digest

REPORT = ROOT / "reports" / "benchmark.json"


def evaluate():
    run = check()
    rows = read("test")
    engine = Engine()
    for mode in MODES:
        engine.infer("A warmup request.", mode)
    print("Warmup complete.", flush=True)
    started = time.perf_counter()
    with (ROOT / ".tmp" / "predictions.jsonl").open("w", encoding="utf8") as log:
        for i, row in enumerate(rows):
            outputs = {}
            k = i % len(MODES)
            for mode in MODES[k:] + MODES[:k]:
                outputs[mode] = assess(engine.infer(row["text"], mode), row["gold"])
            row["outputs"] = outputs
            log.write(json.dumps(row) + "\n")
            log.flush()
            if (i + 1) % 5 == 0 or not i:
                print(
                    "tickets",
                    i + 1,
                    "seconds",
                    round(time.perf_counter() - started, 1),
                    flush=True,
                )
    stats = {mode: summarize(rows, mode) for mode in MODES}
    report = dict(
        arms=stats,
        paired={mode: paired(rows, mode) for mode in MODES[:-1]},
        adapter_sha256=run["adapter_sha256"],
        base_sha256=run["base_sha256"],
        test_sha256=digest(ROOT / "data/test.jsonl"),
        demo_ids=DEMO_IDS,
        instruction=INSTRUCTION,
        max_tokens=CAP,
        seconds=round(time.perf_counter() - started, 2),
        rows=rows,
    )
    tmp = REPORT.with_suffix(".part")
    tmp.write_bytes((json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode())
    tmp.replace(REPORT)
    for mode, s in stats.items():
        print(
            mode,
            "schema",
            s["schema"],
            "exact",
            s["exact"],
            "macro F1",
            s["macro_f1"],
            "median ms",
            s["median_ms"],
        )


if __name__ == "__main__":
    evaluate()
