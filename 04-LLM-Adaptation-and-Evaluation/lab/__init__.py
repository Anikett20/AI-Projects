"""Relay local ticket extraction experiment."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for key, value in {
    "HF_HOME": ROOT / ".cache" / "hf",
    "HF_HUB_OFFLINE": "1",
    "HF_HUB_DISABLE_TELEMETRY": "1",
    "TOKENIZERS_PARALLELISM": "false",
    "OMP_NUM_THREADS": "3",
    "MKL_NUM_THREADS": "3",
    "TMP": ROOT / ".tmp",
    "TEMP": ROOT / ".tmp",
}.items():
    os.environ[key] = str(value)
(ROOT / ".tmp").mkdir(exist_ok=True)
