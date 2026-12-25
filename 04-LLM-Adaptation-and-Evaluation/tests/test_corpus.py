"""Synthetic family boundaries and reproducibility of the shipped splits."""

from collections import Counter, defaultdict
from itertools import product
import json

import pytest

from lab import ROOT
from lab.corpus import INTENTS, PRIORITIES, SPLITS, audit, encode, generate, read
from lab.metrics import parse


def test_byte_reproducible_partitions_and_balanced_families():
    parts = generate()
    assert audit(parts) == json.loads((ROOT / "data/manifest.json").read_text())
    references = set()
    for split in SPLITS:
        rows = read(split)
        assert (ROOT / f"data/{split}.jsonl").read_bytes() == encode(parts[split])
        n = {"train": 240, "validation": 40, "test": 100}[split]
        assert len(rows) == n
        assert Counter(r["gold"]["intent"] for r in rows) == {
            label: n // len(INTENTS) for label in INTENTS
        }
        families = defaultdict(list)
        for row in rows:
            families[row["family"]].append(row)
            gold = row["gold"]
            assert parse(json.dumps(gold)) == (gold, None)
            if gold["ref"] is not None:
                assert gold["ref"] not in references
                references.add(gold["ref"])
                assert "#" + gold["ref"] in row["text"]
        assert len(families) == n // 4
        for family in families.values():
            assert len({(r["issue"], r["gold"]["intent"]) for r in family}) == 1
            assert {
                (r["gold"]["priority"], r["gold"]["ref"] is not None) for r in family
            } == set(product(PRIORITIES, (False, True)))


@pytest.mark.parametrize("field", ["family", "issue", "message", "ref"])
def test_reject_cross_split_leak_even_when_ids_are_different(field):
    parts = generate()
    source, target = [
        next(r for r in parts[s] if r["gold"]["ref"]) for s in ("train", "test")
    ]
    if field == "family":
        target["family"] = source["family"]
    elif field == "issue":
        target["issue"] = source["issue"].upper() + "!"
        target["text"] = (
            "Another version " + target["issue"] + " #" + target["gold"]["ref"]
        )
    elif field == "message":
        # Keep the actual issue field distinct to isolate the normalized-message check.
        target["text"] = (
            source["text"].replace(source["gold"]["ref"], target["gold"]["ref"]).upper()
            + "!"
        )
        target["issue"] = target["text"].split()[0]
    else:
        target["text"] = target["text"].replace(
            target["gold"]["ref"], source["gold"]["ref"]
        )
        target["gold"]["ref"] = source["gold"]["ref"]
    with pytest.raises(ValueError, match=field + " leak"):
        audit(parts)


def test_reject_misaligned_references_and_duplicate_ids():
    parts = generate()
    row = next(x for x in parts["test"] if x["gold"]["ref"])
    row["gold"]["ref"] = None
    with pytest.raises(ValueError, match="Unaligned"):
        audit(parts)
    parts = generate()
    parts["test"][0]["id"] = parts["validation"][0]["id"]
    with pytest.raises(ValueError, match="Duplicate"):
        audit(parts)
