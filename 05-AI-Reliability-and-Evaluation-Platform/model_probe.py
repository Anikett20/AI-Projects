"""Optional one-case live validation through the running launcher, outside the archived benchmark."""

import json
import time
import uuid
from http.client import HTTPConnection
from pathlib import Path

from relay.common import ROOT, dump
from relay.suites import frozen


def request(path, body=None, token=None):
    conn = HTTPConnection("127.0.0.1", 8771, timeout=8)
    headers = {"Content-Type": "application/json", "X-Relay": "1"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        conn.request(
            "POST" if body is not None else "GET",
            "/api/" + path,
            dump(body) if body is not None else None,
            headers,
        )
        result = conn.getresponse()
        data = json.loads(result.read())
        if result.status != 200:
            raise RuntimeError(data.get("error", "Request failed"))
        return data
    finally:
        conn.close()


def probe():
    token = request("session", {})["token"]
    row = frozen("dev")[0]
    suite = request("suites", {"name": "probe", "revision": 1, "jsonl": dump(row)}, token)
    run = request(
        "runs",
        dict(
            suite=suite["id"],
            target="qwen",
            key=str(uuid.uuid4()),
            config={"retries": 0, "timeout_ms": 60000},
        ),
        token,
    )
    path = "runs/" + run["id"]
    deadline = time.monotonic() + 85
    while time.monotonic() < deadline:
        data = request(path, token=token)
        if data["status"] in ("partial", "cancelled"):
            raise RuntimeError(data["summary"]["failures"])
        if data["status"] == "completed":
            result = data["results"][0]
            spans = result["attempts"][0]["spans"]
            models = [s for s in spans if s["name"] == "inference" and s["status"] == "ok"]
            tokens = data["summary"]["output_tokens"]
            if len(models) != 1 or not tokens or models[0]["attrs"]["tokens"] != tokens:
                raise RuntimeError("No verified model response")
            export = request(path + "/export", token=token)
            if export != data:
                raise RuntimeError("Export and detail differ")
            destination = Path(ROOT / "var" / "model-probe.json")
            destination.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
            print(
                json.dumps(
                    dict(
                        case=result["case_id"],
                        inference=models[0]["attrs"],
                        ms=result["ms"],
                        task=result["scores"]["task"],
                        failure=result["failure"],
                    )
                )
            )
            return
        time.sleep(0.5)
    request(path + "/cancel", {}, token)
    raise RuntimeError("Probe exceeded deadline")


if __name__ == "__main__":
    probe()
