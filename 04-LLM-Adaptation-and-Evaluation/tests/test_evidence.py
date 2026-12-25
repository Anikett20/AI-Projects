"""Reconstruct every saved decision from the raw responses, then aggregate again."""

import json
import math
from statistics import median

import pytest

from lab import ROOT
from lab.corpus import SEED, read
from lab.engine import (
    ADAPTER,
    CAP,
    DEMO_IDS,
    INSTRUCTION,
    MODEL,
    MODES,
    REVISION,
    WEIGHTS,
)
from lab.evaluate import REPORT
from lab.metrics import assess, paired, summarize
from lab.verify import digest


def test_training_record_matches_checkpoint_and_validation_selection():
    run = json.loads((ROOT / "adapter/run.json").read_text())
    assert (run["model"], run["revision"], run["seed"]) == (MODEL, REVISION, SEED)
    assert run["base_bytes"] == WEIGHTS.stat().st_size
    assert run["adapter_sha256"] == digest(ADAPTER)
    assert run["adapter_bytes"] == ADAPTER.stat().st_size
    assert run["training_sha256"] == digest(ROOT / "data/train.jsonl")
    assert run["validation_sha256"] == digest(ROOT / "data/validation.jsonl")
    assert run["steps"] == run["epochs"] * math.ceil(len(read("train")) / run["batch"])
    assert [p["step"] for p in run["curve"]] == list(range(1, run["steps"] + 1))
    assert all(
        0 <= s[k] < math.inf for s in run["curve"] for k in ("loss", "grad_norm", "lr")
    )
    assert len(run["validation"]) == run["epochs"]
    selected = min(run["validation"], key=lambda s: s["loss"])
    assert selected["epoch"] == run["best_epoch"]
    assert selected["loss"] < run["initial_nll"]


def test_raw_prediction_replay_and_paired_statistics():
    report = json.loads(REPORT.read_text(encoding="utf8"))
    rows = report["rows"]
    train_ids = {r["id"] for r in read("train")}
    assert report["demo_ids"] == list(DEMO_IDS)
    assert set(report["demo_ids"]) <= train_ids
    assert report["instruction"] == INSTRUCTION and report["max_tokens"] == CAP
    assert report["test_sha256"] == digest(ROOT / "data/test.jsonl")
    assert report["adapter_sha256"] == digest(ADAPTER)
    assert (
        report["base_sha256"]
        == json.loads((ROOT / "adapter/run.json").read_text())["base_sha256"]
    )
    assert [{k: v for k, v in r.items() if k != "outputs"} for r in rows] == read(
        "test"
    )
    for row in rows:
        out = row["outputs"]
        assert set(out) == set(MODES)
        assert (
            out["zero"]["input_tokens"]
            == out["lora"]["input_tokens"]
            < out["few"]["input_tokens"]
        )
        for item in out.values():
            assert item["stop"] in ("limit", "eos")
            assert 0 < item["tokens"] <= CAP
            if item["stop"] == "limit":
                assert item["tokens"] == CAP
            assert 0 < item["ms"] < math.inf
            raw = {k: item[k] for k in ("raw", "tokens", "ms", "input_tokens", "stop")}
            assert assess(raw, row["gold"]) == item
    for mode in MODES:
        scores = report["arms"][mode]
        assert scores == summarize(rows, mode)
        elapsed = [r["outputs"][mode]["ms"] for r in rows]
        assert scores["median_ms"] == median(elapsed)
        assert scores["p95_ms"] == sorted(elapsed)[math.ceil(len(elapsed) * 0.95) - 1]
        # Count exact object matches independently of the stored per-field flags.
        matches = 0
        for r in rows:
            try:
                obj = json.loads(r["outputs"][mode]["raw"])
            except ValueError:
                continue
            matches += int(obj == r["gold"])
        assert scores["exact"] == matches / len(rows)
        if mode != "lora":
            comparison = report["paired"][mode]
            assert comparison == paired(rows, mode)
            assert comparison["delta"] == pytest.approx(
                report["arms"]["lora"]["exact"] - scores["exact"]
            )
            assert comparison["families"] == len({r["family"] for r in rows})
