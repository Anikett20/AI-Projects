"""Read-only verification of the five versioned reference runs. Never starts a model."""

import asyncio
import gzip
import hashlib
import json
from datetime import datetime

from .bench import ARCHIVE, QWEN_HASH
from .common import ROOT, VERSION, Trace, dump, need, strict_json
from .generate import SEEDS, generate
from .metrics import compare, score, summarize
from .suites import fingerprint, frozen
from .targets import ADAPTERS

PLAN = [
    ("lexical", "all"),
    ("guarded", "all"),
    ("lexical", "sample"),
    ("guarded", "sample"),
    ("qwen", "sample"),
]


def same(actual, expected, context):
    """Canonical JSON comparison also distinguishes booleans from integers."""
    need(dump(actual) == dump(expected), f"Mismatch in {context}")


def check_suites():
    manifest = strict_json((ROOT / "suites/manifest.json").read_text(encoding="utf8"))
    rows = {}
    for split, seed in SEEDS.items():
        data = rows[split] = frozen(split)
        same(data, generate(split), split + " seeded generation")
        same(
            manifest[split],
            dict(seed=seed, count=len(data), version=1, sha256=fingerprint(data)),
            split + " manifest",
        )
    need(
        not ({r["id"] for r in rows["dev"]} & {r["id"] for r in rows["holdout"]}),
        "Case IDs cross splits",
    )
    need(not any(count["shared"] for count in input_counts(rows).values()), "Inputs cross splits")
    return rows


def input_counts(rows):
    """Measure repeated input payloads independently of identifiers, labels and references."""
    stats = {}
    for kind in ("rag", "agent"):

        def keys(split, task=kind):
            return {dump(row["input"]) for row in rows[split] if row["kind"] == task}

        dev, test = keys("dev"), keys("holdout")
        questions = [
            {r["input"]["query"] for r in rows[split] if r["kind"] == kind}
            for split in ("dev", "holdout")
        ]
        stats[kind] = dict(
            unique_dev=len(dev),
            unique_holdout=len(test),
            shared=len(dev & test),
            shared_query_strings=len(questions[0] & questions[1]),
        )
    return stats


class RecordedDecision:
    """Replay the archived enum at the inference boundary without claiming fresh inference."""

    def __init__(self, spans):
        self.choices = [s["attrs"] for s in spans if s["name"] == "inference"]

    async def choose(self, kind, text, trace):
        need(len(self.choices) == 1, "Expected exactly one model decision")
        attrs = self.choices[0]
        need(
            attrs["model"] == "Qwen2.5-0.5B-Q5_K_M"
            and type(attrs["cold"]) is bool
            and type(attrs["tokens"]) is int
            and attrs["tokens"] > 0,
            "Invalid model metadata",
        )
        with trace.span("inference", **attrs):
            return attrs["choice"], attrs["tokens"]


def stamp(value):
    result = datetime.fromisoformat(value)
    need(result.utcoffset() is not None, "Timestamp missing time zone")
    return result


def check_trace(run, result, requests, context):
    # The published reference batch completed without retries.
    need(len(result["attempts"]) == 1, f"Unexpected attempt count in {context}")
    a = result["attempts"][0]
    key = a["request"]
    need(key and key not in requests, f"Missing or duplicate request ID in {context}")
    requests.add(key)
    need(
        a["case_id"] == result["case_id"]
        and a["outcome"] == "ok"
        and a["number"] == 1
        and a["ms"] == result["ms"]
        and a["ms"] >= 0,
        f"Invalid attempt in {context}",
    )
    start, end = stamp(a["started"]), stamp(a["ended"])
    need(
        stamp(run["created"]) <= start <= end <= stamp(run["updated"]),
        f"Attempt clock in {context}",
    )
    previous = 0
    for i, s in enumerate(a["spans"]):
        need(
            s["seq"] == i and s["status"] == "ok" and start <= stamp(s["start"]) <= end,
            f"Invalid span in {context}",
        )
        # Durations and offsets use a monotonic clock, rounded to 0.0001 ms.
        need(
            s["ms"] >= 0 and s["offset_ms"] + 0.0002 >= previous,
            f"Out-of-order timing in {context}",
        )
        previous = s["ms"] + s["offset_ms"]
    need(previous <= a["ms"] + 0.0002, f"Span exceeds attempt duration in {context}")
    return a["spans"]


async def check_result(run, result, case, requests):
    context = run["id"] + "/" + case["id"]
    same(result["case"], case, context + " case")
    same(
        [result["case_id"], result["kind"], result["label"]],
        [case["id"], case["kind"], case["label"]],
        context + " metadata",
    )
    spans = check_trace(run, result, requests, context)
    model = RecordedDecision(spans)
    trace = Trace()
    output = await ADAPTERS[run["target"]](case["kind"], case["input"], run["config"], trace, model)
    same(result["output"], output, context + " adapter output")
    same(
        [(s["name"], s["attrs"]) for s in spans],
        [(s["name"], s["attrs"]) for s in trace.spans],
        context + " span attributes",
    )
    same(
        output["tokens"],
        sum(s["tokens"] for s in model.choices) or None,
        context + " output tokens",
    )
    same([result["scores"], result["failure"]], score(case, output), context + " scores")


def compact(results):
    stats = summarize(results)
    return {
        key: stats[key] for key in ("n", "passed", "p50_ms", "p95_ms", "metered", "output_tokens")
    }


def model_paths(results):
    paths = {k: [] for k in ("inferred", "cold", "warm", "bypassed")}
    for r in results:
        choices = RecordedDecision(r["attempts"][0]["spans"]).choices
        if choices:
            paths["inferred"].append(r)
            paths["cold" if choices[0]["cold"] else "warm"].append(r)
        else:
            paths["bypassed"].append(r)
    need(paths["inferred"] and len(paths["cold"]) == 1, "Expected one cold model start")
    need(paths["cold"][0] is paths["inferred"][0], "First inference must be cold")
    return {name: compact(group) for name, group in paths.items()}


async def verify():
    rows = check_suites()
    holdout = rows["holdout"]
    sample = [row for row in holdout if row["cohort"] == "sample"]
    compressed = ARCHIVE.read_bytes()
    runs = strict_json(gzip.decompress(compressed).decode())
    report = strict_json((ARCHIVE.parent / "benchmark.json").read_text(encoding="utf8"))
    need(len(runs) == len(PLAN), "Unexpected number of runs")
    requests = set()
    summaries = {}
    for run, (target, cohort) in zip(runs, PLAN, strict=True):
        expected = holdout if cohort == "all" else sample
        name = f"ref-{target}-{cohort}"
        same(
            [run["id"], run["target"], run["config"], run["version"]],
            [
                name,
                target,
                dict(cohort=cohort, k=2, kind="all", retries=1, timeout_ms=30000),
                VERSION,
            ],
            name + " configuration",
        )
        same(
            [run["suite"], run["revision"], run["sha256"], run["population"]],
            ["holdout", 1, fingerprint(holdout), fingerprint(expected)],
            name + " population",
        )
        need(
            run["reference"]
            and run["status"] == "completed"
            and not run["unfinished"]
            and len(run["results"]) == run["total"] == len(expected),
            name + " incomplete",
        )
        for result, case in zip(run["results"], expected, strict=True):
            await check_result(run, result, case, requests)
        same(run["summary"], summarize(run["results"]), name + " aggregation")
        summaries[name] = compact(run["results"]) | {
            kind: sum(r["scores"]["task"] for r in run["results"] if r["kind"] == kind)
            for kind in ("rag", "agent")
        }
    checks = [compare(runs[0], runs[1], {}), compare(runs[3], runs[4], {})]
    metadata = [
        {k: v for k, v in run.items() if k not in {"results", "unfinished"}} for run in runs
    ]
    same(report, dict(model_sha256=QWEN_HASH, runs=metadata, gates=checks), "published report")
    pairs = checks + [compare(runs[2], runs[3], {}), compare(runs[2], runs[4], {})]
    return dict(
        verified=True,
        archive_sha256=hashlib.sha256(compressed).hexdigest(),
        cases_checked=len(requests),
        spans_checked=sum(
            len(a["spans"]) for run in runs for r in run["results"] for a in r["attempts"]
        ),
        input_counts=input_counts(rows),
        runs=summaries,
        model_paths=model_paths(runs[-1]["results"]),
        gates=[
            dict(
                base=c["base"],
                candidate=c["candidate"],
                passed=c["passed"],
                gains=len(c["gains"]),
                regressions=len(c["regressions"]),
            )
            for c in pairs
        ],
    )


if __name__ == "__main__":
    try:
        print(json.dumps(asyncio.run(verify()), indent=2))
    except (OSError, ValueError, TypeError, KeyError, IndexError, EOFError) as e:
        print(json.dumps({"verified": False, "error": str(e)}))
        raise SystemExit(1) from None
