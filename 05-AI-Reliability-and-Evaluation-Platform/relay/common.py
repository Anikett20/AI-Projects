"""Shared contracts. Keep user text out of errors, logs and identifiers."""

import hashlib
import json
import math
import re
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VAR = ROOT / "var"
PUBLIC = "reference"
VERSION = "1.0"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,47}")
SECRET = re.compile(
    r"(?i)\b(?:bearer\s+\S+|(?:token|password|api[_ -]?key|secret)\s*[:=]\s*\S+"
    r"|sk-[a-z0-9_-]{8,}|[\w.+-]+@[\w.-]+\.\w+|\+?\d[\d ()-]{8,}\d)\b"
)


class Problem(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def need(test, message, status=400):
    if not test:
        raise Problem(message, status)


def iso():
    return datetime.now(UTC).isoformat(timespec="microseconds")


def dump(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def scrub(text):
    return SECRET.sub("[redacted]", text)


def clean(obj):
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean(v) for v in obj]
    if isinstance(obj, str):
        return scrub(obj)
    return obj


def safe_object(obj):
    """Coerce untrusted JSON-shaped adapter data once, rejecting nonfinite and cyclic values."""
    try:
        if type(obj) is not dict or len(dump(obj)) > 64_000:
            return None
        return clean(json.loads(dump(obj)))
    except (TypeError, ValueError, RecursionError, OverflowError):
        return None


def strict_json(text):
    def finite(raw):
        number = float(raw)
        need(math.isfinite(number), "Non-finite number")
        return number

    def unique(pairs):
        value = dict(pairs)
        need(len(pairs) == len(value), "Duplicate JSON key")
        return value

    def reject(_):
        raise Problem("Non-finite number")

    try:
        return json.loads(text, object_pairs_hook=unique, parse_constant=reject, parse_float=finite)
    except (ValueError, RecursionError, UnicodeError):
        raise Problem("Invalid JSON") from None


class Trace:
    def __init__(self):
        self.started = time.perf_counter_ns()
        self.spans = []

    def elapsed(self):
        return round((time.perf_counter_ns() - self.started) / 1e6, 4)

    def span(self, name, **attrs):
        from contextlib import contextmanager

        @contextmanager
        def timing():
            item = dict(name=name, start=iso(), offset_ms=self.elapsed(), attrs=attrs)
            self.spans.append(item)
            try:
                yield attrs
                item["status"] = "ok"
            except BaseException:
                item["status"] = "interrupted"
                raise
            finally:
                item["ms"] = round(self.elapsed() - item["offset_ms"], 4)

        return timing()
