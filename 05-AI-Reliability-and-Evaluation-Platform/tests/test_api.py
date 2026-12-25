"""HTTP tests use a real local listener on an ephemeral port and a fresh database."""

import json
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path

from relay.common import VAR, dump
from relay.server import application
from relay.suites import frozen


class LocalAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        VAR.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=VAR)
        cls.addClassCleanup(tmp.cleanup)
        cls.server = cls.enterClassContext(application(Path(tmp.name) / "api.sqlite"))
        thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, 3)
        cls.addClassCleanup(cls.server.shutdown)

    def call(self, path, data=None, token=None, status=200, headers=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=8)
        hdr = {"Content-Type": "application/json", "X-Relay": "1"}
        if token:
            hdr["Authorization"] = "Bearer " + token
        try:
            conn.request(
                "GET" if data is None else "POST",
                path,
                data if isinstance(data, bytes) else dump(data) if data is not None else None,
                hdr | (headers or {}),
            )
            resp = conn.getresponse()
            payload = resp.read()
            self.assertEqual(resp.status, status, payload[:130])
            self.assertIn("frame-ancestors 'none'", resp.headers["Content-Security-Policy"])
            self.assertEqual(resp.headers["Cache-Control"], "no-store")
            return (
                json.loads(payload)
                if "application/json" in resp.headers["Content-Type"]
                else payload
            )
        finally:
            conn.close()

    def setUp(self):
        self.a = self.call("/api/session", {})["token"]
        self.b = self.call("/api/session", {})["token"]
        self.body = {
            "suite": "dev",
            "target": "guarded",
            "config": {"cohort": "sample"},
            "key": "run1",
        }

    def test_static_allowlist_and_health(self):
        self.assertTrue(self.call("/health")["worker"])
        self.assertIn(b"Relay", self.call("/"))
        for path in ("/../run.cmd", "/var/relay.sqlite", "/relay/server.py"):
            self.call(path, token=self.a, status=404)

    def test_origin_host_content_type_and_size_limits(self):
        for headers in (
            {"Host": "untrusted.invalid"},
            {"Origin": "https://example.invalid"},
            {"Sec-Fetch-Site": "cross-site"},
            {"X-Relay": "0"},
        ):
            self.call("/api/session", {}, headers=headers, status=403)
        self.call("/api/session", {}, headers={"Content-Type": "text/plain"}, status=415)
        self.call("/api/session", b"{}", headers={"Content-Length": "2000001"}, status=413)
        self.call("/api/session", b"{", status=400)
        self.call("/api/session", b'{"foo":1,"foo":2}', status=400)

    def test_malformed_config_and_owner_override(self):
        for cfg in (
            {"k": False},
            {"k": 9},
            {"retries": -1},
            {"timeout_ms": 1},
            {"kind": "x"},
            {"cohort": "invalid"},
            {"owner": self.b},
        ):
            self.call("/api/runs", self.body | {"config": cfg}, self.a, 400)
        self.call("/api/runs", self.body | {"owner": self.b}, self.a, 400)
        self.call("/api/runs", self.body | {"target": "unknown"}, self.a, 400)

    def test_workspace_isolation_on_every_resource(self):
        self.call("/api/index", status=401)
        self.call("/api/index", token="x" * 43, status=401)
        s = self.call(
            "/api/suites",
            {"name": "private", "revision": 1, "jsonl": dump(frozen("dev")[0])},
            self.a,
        )
        body = self.body | {"suite": s["id"]}
        run = self.call("/api/runs", body, self.a)["id"]
        private = "/api/runs/" + run
        self.call(private, token=self.b, status=404)
        self.call(private + "/export", token=self.b, status=404)
        self.call(private + "/cancel", {}, self.b, 404)
        self.call("/api/runs", body, self.b, 404)
        self.call("/api/compare", {"base": run, "candidate": run, "thresholds": {}}, self.b, 404)
        self.assertNotIn(run, dump(self.call("/api/index", token=self.b)))
        self.assertNotIn(s["id"], dump(self.call("/api/index", token=self.b)))
        self.assertEqual(self.call("/api/audit", token=self.b), [])
        self.call("/api/runs/ref-guarded-all/cancel", {}, self.a, 404)

    def test_import_policy_and_redaction_in_export(self):
        row = frozen("dev")[0]
        row["input"]["query"] = "Email fake@sample.invalid token=abc123"
        upload = {"name": "masked", "revision": 1, "jsonl": dump(row)}
        suite = self.call("/api/suites", upload, self.a)
        self.call("/api/suites", upload | {"jsonl": dump(frozen("dev")[1])}, self.a, 409)
        self.call("/api/suites", upload | {"name": "holdout"}, self.a, 400)
        self.call("/api/suites", upload | {"jsonl": "bad"}, self.a, 400)
        key = self.call("/api/runs", self.body | {"suite": suite["id"]}, self.a)["id"]
        self.wait(key)
        result = dump(self.call("/api/runs/" + key + "/export", token=self.a))
        self.assertNotIn("abc123", result)
        self.assertNotIn("fake@", result)
        self.assertIn("[redacted]", result)

    def wait(self, key):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            run = self.call("/api/runs/" + key, token=self.a)
            if run["status"] == "completed":
                return run
            time.sleep(0.1)
        self.fail("Worker did not finish")

    def test_flow_idempotency_comparison_and_audit(self):
        def submit(body):
            return self.call("/api/runs", body, self.a)["id"]

        key = submit(self.body)
        self.assertEqual(submit(self.body), key)
        self.call("/api/runs", self.body | {"target": "lexical"}, self.a, 409)
        second = submit(self.body | {"target": "lexical", "key": "run2"})
        data = self.wait(key)
        self.assertEqual(len(data["results"]), data["total"])
        self.wait(second)
        self.assertTrue(data["results"][0]["attempts"][0]["spans"])
        pair = dict(base=key, candidate=second, thresholds={"min_task": 1})
        gate = self.call("/api/compare", pair, self.a)
        self.assertFalse(gate["passed"])
        self.assertTrue(gate["regressions"])
        self.call("/api/compare", pair | {"base": "ref-guarded-all"}, self.a, 409)
        self.assertIn("gate.checked", dump(self.call("/api/audit", token=self.a)))
