"""A serialized, time-bounded JSON-lines bridge to the local CPU worker."""

import atexit
import json
import os
import subprocess
import threading
from pathlib import Path
from queue import Empty, Queue

lock = threading.Lock()
worker = None


def close():
    global worker
    if worker is not None:
        if worker.poll() is None:
            worker.kill()
        worker.wait()
        worker.stdin.close()
        worker.stdout.close()
        worker = None


atexit.register(close)


def predict(text):
    global worker
    with lock:
        if worker is None or worker.poll() is not None:
            close()
            temp = Path(".tmp").resolve()
            temp.mkdir(exist_ok=True)
            worker = subprocess.Popen(
                [
                    str(Path("runtime/node/package/bin/node.exe").resolve()),
                    "intent.mjs",
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                encoding="utf8",
                env={**os.environ, "TEMP": str(temp), "TMP": str(temp)},
            )
        try:
            worker.stdin.write(json.dumps(text) + "\n")
            worker.stdin.flush()
            lines = Queue()
            stream = worker.stdout
            threading.Thread(
                target=lambda: lines.put(stream.readline()), daemon=True
            ).start()
            return json.loads(lines.get(timeout=15))
        except (Empty, ValueError, OSError) as exc:
            close()
            raise RuntimeError("Local inference unavailable") from exc
