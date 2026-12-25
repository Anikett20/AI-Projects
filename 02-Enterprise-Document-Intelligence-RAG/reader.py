"""One isolated process per question, bounded CPU concurrency and lifetime."""

import os, json, subprocess, threading, re
from pathlib import Path

base = Path(__file__).resolve().parent
slot = threading.BoundedSemaphore(1)


def infer(question, quote):
    runtime = Path(
        os.getenv(
            "FOLIO_RUNTIME", base.parent / "03-AI-Customer-Support-Agent" / "runtime"
        )
    ).resolve()
    temp = base / ".cache" / "reader"
    temp.mkdir(parents=True, exist_ok=True)
    if not slot.acquire(timeout=2):
        raise TimeoutError
    try:
        p = subprocess.run(
            [runtime / "node/package/bin/node.exe", base / "reader.mjs", runtime],
            input=json.dumps({"question": question, "S1": quote}),
            text=True,
            encoding="utf8",
            cwd=base,
            env={
                "SystemRoot": os.environ["SystemRoot"],
                "TEMP": str(temp),
                "TMP": str(temp),
            },
            timeout=25,
            capture_output=True,
            check=True,
        )
        return json.loads(p.stdout.strip().splitlines()[-1])
    finally:
        slot.release()


def valid(draft, hit):
    if (
        not isinstance(draft, dict)
        or set(draft) != {"answer", "source"}
        or draft["source"] != "S1"
    ):
        return False
    phrase = draft["answer"]
    quote = hit["quote"]
    return (
        isinstance(phrase, str)
        and 2 <= len(phrase) <= 400
        and bool(re.search(r"\w", phrase))
        and quote in hit["body"]
        and bool(re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", quote))
    )


def apply(result, question, run=None):
    hit = result["hits"][0]
    try:
        out = (run or infer)(question, hit["quote"])
        result["output_tokens"] = int(out["tokens"])
        if (
            result["output_tokens"] > 0
            and valid(out["draft"], hit)
            and hit["id"] == result["citation"]
        ):
            result.update(
                method="Qwen CPU · cited excerpt", focus=out["draft"]["answer"]
            )
        else:
            result["warning"] = (
                "Model citation or excerpt rejected. Showing extractive answer."
            )
    except Exception:
        result["warning"] = "Local reader unavailable. Showing extractive answer."
    return result
