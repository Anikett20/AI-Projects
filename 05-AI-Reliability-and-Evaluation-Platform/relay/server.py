"""Bounded loopback HTTP service. Never log raw URLs, tokens or request bodies."""

import asyncio
import re
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .bench import archived
from .common import ROOT, VAR, Problem, digest, dump, need, strict_json
from .engine import Runner
from .inference import available
from .metrics import DEFAULT_GATE, compare
from .storage import Store
from .suites import exact, identifier

STATIC = {
    "/": ("web/index.html", "text/html"),
    "/app.js": ("web/app.js", "text/javascript"),
    "/style.css": ("web/style.css", "text/css"),
    "/rag-example.jsonl": ("suites/rag-example.jsonl", "application/x-ndjson"),
    "/agent-example.jsonl": ("suites/agent-example.jsonl", "application/x-ndjson"),
}
RUN_PATH = re.compile(r"/api/runs/([A-Za-z0-9-]{1,48})(/export|/cancel)?")
MAX_BYTES = 2_000_000


class Service:
    def __init__(self, db, refs):
        self.db = db
        self.refs = refs
        self.online = False

    def detail(self, owner, key):
        identifier(key)
        return self.refs[key] if key in self.refs else self.db.detail(owner, key)

    def api(self, method, path, token, body):
        if path == "/api/session" and method == "POST":
            exact(body, "")
            token = secrets.token_urlsafe(32)
            self.db.add_owner(digest(token))
            return {"token": token}
        owner = self.db.authorize(token)
        if method == "GET":
            if path == "/api/index":
                examples = [
                    dict(
                        {
                            k: v
                            for k, v in r.items()
                            if k not in ("results", "unfinished", "summary")
                        },
                        passed=r["summary"]["passed"],
                        finished=r["total"],
                    )
                    for r in self.refs.values()
                ]
                return dict(
                    suites=self.db.suites(owner),
                    runs=self.db.history(owner) + examples,
                    worker=self.online,
                    model=available(),
                    thresholds=DEFAULT_GATE,
                )
            if path == "/api/audit":
                return self.db.log(owner)
        if method == "POST":
            if path == "/api/suites":
                exact(body, "name revision jsonl")
                return {"id": self.db.upload(owner, body["name"], body["revision"], body["jsonl"])}
            if path == "/api/runs":
                exact(body, "suite target config key")
                need(self.online, "Worker offline", 503)
                need(body["target"] != "qwen" or available(), "Local model files unavailable", 409)
                return {
                    "id": self.db.submit(
                        owner, body["suite"], body["target"], body["config"], body["key"]
                    )
                }
            if path == "/api/compare":
                exact(body, "base candidate thresholds")
                left = self.detail(owner, body["base"])
                right = self.detail(owner, body["candidate"])
                report = compare(left, right, body["thresholds"])
                self.db.record(
                    owner,
                    "gate.checked",
                    right["id"],
                    {
                        "base": left["id"],
                        "passed": report["passed"],
                        "thresholds": report["thresholds"],
                    },
                )
                return report
        match = RUN_PATH.fullmatch(path)
        if match:
            key, op = match.groups()
            if method == "GET" and op in (None, "/export"):
                data = self.detail(owner, key)
                if op:
                    self.db.record(owner, "run.exported", key)
                return data
            if method == "POST" and op == "/cancel":
                exact(body, "")
                self.db.cancel(owner, key)
                return {"id": key}
        raise Problem("Not found", 404)


class Handler(BaseHTTPRequestHandler):
    server_version = "Relay"
    sys_version = ""

    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def reply(self, status, payload, mime="application/json"):
        data = payload if isinstance(payload, bytes) else dump(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
            "img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def handle_request(self):
        method, path = self.command, self.path
        host = f"127.0.0.1:{self.server.server_port}"
        need(self.headers.get_all("Host") == [host], "Invalid host", 403)
        origins = self.headers.get_all("Origin", [])
        need(not origins or origins == ["http://" + host], "Invalid origin", 403)
        need(
            self.headers.get("Sec-Fetch-Site") in (None, "none", "same-origin"),
            "Cross-site request",
            403,
        )
        svc = self.server.service
        if method == "GET":
            if path in STATIC:
                name, mime = STATIC[path]
                return self.reply(200, (ROOT / name).read_bytes(), mime)
            if path == "/health":
                return self.reply(
                    200 if svc.online else 503, {"service": "relay", "worker": svc.online}
                )
        body = None
        if method == "POST":
            need(self.headers.get("X-Relay") == "1", "Missing local request header", 403)
            need(self.headers.get_content_type() == "application/json", "Expected JSON", 415)
            sizes = self.headers.get_all("Content-Length", [])
            need(
                len(sizes) == 1
                and re.fullmatch("[0-9]{1,9}", sizes[0])
                and "Transfer-Encoding" not in self.headers,
                "Invalid body length",
                400,
            )
            length = int(sizes[0])
            need(length <= MAX_BYTES, "Payload too large", 413)
            raw = self.rfile.read(length)
            need(len(raw) == length, "Incomplete body")
            body = strict_json(raw.decode("utf8"))
        auth = self.headers.get("Authorization", "")
        token = auth[7:] if auth.startswith("Bearer ") else None
        return self.reply(200, svc.api(method, path, token, body))

    def dispatch(self):
        try:
            self.handle_request()
        except Problem as e:
            self.reply(e.status, {"error": str(e)})
        except (ValueError, UnicodeError, RecursionError):
            self.reply(400, {"error": "Malformed request"})
        except sqlite3.OperationalError:
            self.reply(503, {"error": "Storage unavailable"})
        except (TimeoutError, ConnectionError):
            return
        except Exception:
            self.reply(500, {"error": "Internal error"})

    do_POST = dispatch
    do_GET = dispatch


class LocalServer(ThreadingHTTPServer):
    def __init__(self, port, svc):
        self.service = svc
        self.slots = threading.BoundedSemaphore(12)
        super().__init__(("127.0.0.1", port), Handler)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, *args):
        try:
            super().process_request_thread(*args)
        finally:
            self.slots.release()


@contextmanager
def application(path, port=0, refs=None):
    service = Service(Store(path), archived() if refs is None else refs)
    stop, ready = threading.Event(), threading.Event()
    runner = Runner(service.db)
    with LocalServer(port, service) as server:

        def work():
            try:
                asyncio.run(runner.run(stop, ready))
            finally:
                service.online = False

        thread = threading.Thread(target=work, name="relay-worker", daemon=True)
        thread.start()
        try:
            need(ready.wait(6) and thread.is_alive(), "Worker failed to start")
            service.online = True
            yield server
        finally:
            stop.set()
            thread.join(timeout=8)


def serve(port):
    need(1 <= port <= 65535, "Invalid port")
    try:
        with application(VAR / "relay.sqlite", port) as server:
            print(f"Relay is ready at http://127.0.0.1:{port}  |  Ctrl+C to stop", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        print("Relay stopped")
    except OSError:
        raise Problem("Cannot bind the local port. Close any other instance and retry.") from None
