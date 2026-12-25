"""Reproducible benchmarks share the same storage, scheduling, targets and scoring as the UI."""

import asyncio
import gzip
import hashlib
import json
import tempfile

from .common import ROOT, VAR, dump, need
from .engine import Runner
from .inference import MODEL, QWEN_HASH, available
from .metrics import compare
from .storage import Store
from .suites import fingerprint

ARCHIVE = ROOT / "evidence" / "reference.json.gz"


def archived():
    if not ARCHIVE.exists():
        return {}
    return {r["id"]: r for r in json.loads(gzip.decompress(ARCHIVE.read_bytes()))}


def evaluate(pairs):
    VAR.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=VAR) as folder:
        db = Store(folder + "/bench.sqlite")
        db.add_owner("cli")
        ids = [
            db.submit("cli", "holdout", name, dict(cohort=cohort), f"run{i}")
            for i, (name, cohort) in enumerate(pairs)
        ]
        asyncio.run(Runner(db).run())
        return [db.detail("cli", key) for key in ids]


def gate(base, candidate, params):
    runs = evaluate([(base, "all"), (candidate, "all")])
    return compare(*runs, params)


def benchmark():
    need(available(), "Qwen runtime not found")
    with MODEL.open("rb") as stream:
        need(hashlib.file_digest(stream, "sha256").hexdigest() == QWEN_HASH, "Model hash mismatch")
    # Separate batches avoid timing the CPU model during the full deterministic runs.
    full = evaluate([("lexical", "all"), ("guarded", "all")])
    sample = evaluate([("lexical", "sample"), ("guarded", "sample")])
    model = evaluate([("qwen", "sample")])[0]
    runs = full + sample + [model]
    for run in runs:
        need(
            run["status"] == "completed",
            f"{run['target']} stopped with {run['summary']['failures']}",
        )
        need(
            run["population"] == fingerprint([r["case"] for r in run["results"]]),
            "Population drift",
        )
        run["id"] = f"ref-{run['target']}-{run['config']['cohort']}"
        run["reference"] = True
    need(model["summary"]["metered"] > 0, "No model decisions")
    report = dict(
        runs=[{k: v for k, v in r.items() if k not in ("results", "unfinished")} for r in runs],
        gates=[compare(*full, {}), compare(sample[1], model, {})],
        model_sha256=QWEN_HASH,
    )
    ARCHIVE.write_bytes(gzip.compress(dump(runs).encode(), mtime=0))
    (ARCHIVE.parent / "benchmark.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    return report
