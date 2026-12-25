"""Validate offline assets without importing the ML stack."""

import hashlib
import json

from . import ROOT
from .corpus import SPLITS, audit, generate, read


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check():
    for line in (ROOT / "model.sha256").read_text().splitlines():
        code, name = line.split()
        if digest(ROOT / "models" / name) != code:
            raise ValueError(f"Model hash mismatch: {name}")
    parts = {s: read(s) for s in SPLITS}
    if parts != generate() or audit(parts) != json.loads(
        (ROOT / "data/manifest.json").read_text()
    ):
        raise ValueError("Data provenance check failed")
    run = json.loads((ROOT / "adapter/run.json").read_text())
    for name, key in [
        ("adapter/relay.safetensors", "adapter"),
        ("models/model.safetensors", "base"),
        ("data/train.jsonl", "training"),
        ("data/validation.jsonl", "validation"),
    ]:
        if digest(ROOT / name) != run[key + "_sha256"]:
            raise ValueError(f"Training hash mismatch: {key}")
    return run


if __name__ == "__main__":
    print(
        "Verified data partitions, model assets and LoRA checkpoint.",
        check()["adapter_sha256"],
    )
