"""Offline checks after checkout. Only the API integration tests bind loopback."""

import json
import os
import subprocess
import sys
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    out = root / "var"
    tmp = out / "tmp"
    tmp.mkdir(exist_ok=True, parents=True)
    env = dict(os.environ, TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp), PYTHONUTF8="1")

    def run(*args, save=None):
        result = subprocess.run(
            [sys.executable, "-B", "-m", *args],
            cwd=root,
            env=env,
            stdout=subprocess.PIPE if save else None,
            check=False,
        )
        if save:
            (out / save).write_bytes(result.stdout)
            print(result.stdout.decode("utf8"), flush=True)
        return result.returncode

    for command, report in [
        (["relay.generate"], None),
        (["unittest", "discover", "-s", "tests", "-v"], None),
        (["relay.verify"], "replay.json"),
        (["relay", "gate", "--thresholds", "thresholds.json"], "gate.json"),
    ]:
        status = run(*command, save=report)
        if status:
            return status
    # A regression must block a release even though the evaluation process completed.
    status = run(
        "relay", "gate", "--base", "guarded", "--candidate", "lexical", save="negative-gate.json"
    )
    rejected = json.loads((out / "negative-gate.json").read_bytes())
    if status != 1 or rejected["passed"] is not False or not rejected["regressions"]:
        raise SystemExit("Negative gate did not reject the downgrade as expected")
    print("All offline checks passed, including a rejected downgrade.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
