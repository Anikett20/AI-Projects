"""Fail-closed schema scoring and paired resampling of complete issue families."""

import json
import math
import random
import re
from collections import Counter, defaultdict
from statistics import mean, median

from .corpus import FIELDS, INTENTS, PRIORITIES, SEED


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def parse(raw):
    try:
        obj = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        return None, "malformed JSON"
    if not isinstance(obj, dict) or set(obj) != set(FIELDS):
        return None, "wrong keys"
    if obj["intent"] not in INTENTS:
        return None, "invalid intent"
    if obj["priority"] not in PRIORITIES:
        return None, "invalid priority"
    ref = obj["ref"]
    if ref is not None and (
        not isinstance(ref, str) or not re.fullmatch("[0-9]{4}", ref)
    ):
        return None, "invalid reference"
    return obj, None


def assess(prediction, gold=None):
    obj, error = parse(prediction["raw"])
    result = {**prediction, "valid": obj is not None, "value": obj, "error": error}
    if gold is not None:
        result.update(
            exact=obj == gold,
            fields={f: obj is not None and obj[f] == gold[f] for f in FIELDS},
        )
    return result


def ratio(num, den):
    return num / den if den else 0.0


def percentile(data, q):
    return sorted(data)[math.ceil(len(data) * q) - 1]


def summarize(rows, arm):
    outputs = [r["outputs"][arm] for r in rows]
    times = [out["ms"] for out in outputs]
    pairs = [
        (r["gold"]["intent"], o["value"]["intent"] if o["valid"] else "invalid")
        for r, o in zip(rows, outputs)
    ]
    counts = Counter(pairs)
    classes = {}
    matrix = {}
    for label in INTENTS:
        tp = counts[label, label]
        support = sum(a == label for a, b in pairs)
        calls = sum(b == label for a, b in pairs)
        classes[label] = dict(
            support=support,
            precision=ratio(tp, calls),
            recall=ratio(tp, support),
            f1=ratio(2 * tp, support + calls),
        )
        matrix[label] = {b: counts[label, b] for b in (*INTENTS, "invalid")}

    def subset(ref):
        return [
            o for o, r in zip(outputs, rows) if (r["gold"]["ref"] is not None) == ref
        ]

    return dict(
        count=len(rows),
        schema=mean(o["valid"] for o in outputs),
        exact=mean(o["exact"] for o in outputs),
        fields={f: mean(o["fields"][f] for o in outputs) for f in FIELDS},
        ref_present=ratio(
            sum(o["fields"]["ref"] for o in subset(True)), len(subset(True))
        ),
        ref_absent=ratio(
            sum(o["fields"]["ref"] for o in subset(False)), len(subset(False))
        ),
        macro_f1=mean(c["f1"] for c in classes.values()),
        classes=classes,
        confusion=matrix,
        ood_recall=classes["other"]["recall"],
        false_abstention=ratio(
            sum(a != "other" and b == "other" for a, b in pairs),
            sum(a != "other" for a, b in pairs),
        ),
        ood_misroute=sum(
            a == "other" and b not in ("other", "invalid") for a, b in pairs
        ),
        median_ms=median(times),
        p95_ms=percentile(times, 0.95),
        mean_tokens=mean(o["tokens"] for o in outputs),
        truncated=sum(o["stop"] == "limit" for o in outputs),
        errors=dict(Counter(o["error"] for o in outputs if o["error"])),
    )


def paired(rows, base, draws=2000):
    rng = random.Random(SEED)
    groups = defaultdict(list)
    for row in rows:
        outputs = row["outputs"]
        groups[row["family"]].append(
            int(outputs["lora"]["exact"]) - int(outputs[base]["exact"])
        )
    group_means = [mean(v) for v in groups.values()]
    samples = [mean(rng.choices(group_means, k=len(group_means))) for _ in range(draws)]
    return dict(
        delta=mean(group_means),
        lo=percentile(samples, 0.025),
        hi=percentile(samples, 0.975),
        wins=sum(x > 0 for v in groups.values() for x in v),
        losses=sum(x < 0 for v in groups.values() for x in v),
        draws=draws,
        families=len(groups),
    )
