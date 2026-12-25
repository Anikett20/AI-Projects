"""Transactional storage. HTTP identities are hashes of opaque session capabilities."""

import json
import secrets
import sqlite3
import time
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

from .common import PUBLIC, ROOT, VERSION, digest, dump, iso, need, safe_object
from .metrics import score, summarize
from .suites import fingerprint, frozen, identifier, parse
from .targets import ADAPTERS

ACTIVE = ("queued", "running", "cancelling")
DEFAULTS = dict(k=2, cohort="all", kind="all", timeout_ms=30000, retries=1)
RUN_FIELDS = """r.id,r.target,r.suite,r.population,r.config,r.status,r.total,r.created,r.updated,r.version,
                 s.name,s.revision,s.sha256"""


def uid():
    return secrets.token_hex(12)


def event(db, owner, name, resource, detail=None):
    db.execute(
        "INSERT INTO audit(owner,at,event,resource,detail) VALUES(?,?,?,?,?)",
        (owner, iso(), name, resource, dump(detail or {})),
    )


def settings(options):
    need(type(options) is dict and not options.keys() - DEFAULTS.keys(), "Unknown configuration")
    cfg = DEFAULTS | options
    need(
        cfg["kind"] in ("all", "rag", "agent") and cfg["cohort"] in ("all", "sample"),
        "Invalid filter",
    )
    for key, low, high in (("k", 1, 3), ("timeout_ms", 10, 120000), ("retries", 0, 2)):
        need(
            type(cfg[key]) is int and low <= cfg[key] <= high,
            f"{key} must be between {low} and {high}",
        )
    return cfg


def decode(row):
    run = dict(row)
    run["config"] = json.loads(run["config"])
    return run


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            files = sorted((ROOT / "relay/migrations").glob("*.sql"))
            need(version <= len(files), "Database requires a newer application")
            for i, file in enumerate(files, 1):
                if i > version:
                    db.executescript(
                        "BEGIN IMMEDIATE;\n"
                        + file.read_text(encoding="utf8")
                        + f"\nPRAGMA user_version={i};\nCOMMIT;"
                    )
        self.add_owner(PUBLIC)
        for name in ("dev", "holdout"):
            self.install(PUBLIC, name, 1, frozen(name))

    @contextmanager
    def db(self, write=False):
        conn = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA temp_store=MEMORY")
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        finally:
            conn.close()

    def add_owner(self, owner):
        with self.db(True) as db:
            db.execute("INSERT OR IGNORE INTO owners VALUES(?,?)", (owner, iso()))

    def authorize(self, token):
        need(type(token) is str and 40 <= len(token) <= 48, "Session required", 401)
        owner = digest(token)
        with self.db() as db:
            need(
                db.execute("SELECT 1 FROM owners WHERE id=?", (owner,)).fetchone(),
                "Session required",
                401,
            )
        return owner

    def install(self, owner, name, revision, rows):
        identifier(name)
        need(type(revision) is int and 1 <= revision <= 99999, "Invalid revision")
        sha = fingerprint(rows)
        with self.db(True) as db:
            existing = db.execute(
                "SELECT * FROM suites WHERE owner=? AND name=? AND revision=?",
                (owner, name, revision),
            ).fetchone()
            if existing:
                need(
                    existing["sha256"] == sha, "Revision already frozen, increment its number", 409
                )
                return existing["id"]
            key = name if owner == PUBLIC else uid()
            db.execute(
                "INSERT INTO suites VALUES(?,?,?,?,?,?)", (key, owner, name, revision, sha, iso())
            )
            db.executemany(
                "INSERT INTO cases VALUES(?,?,?,?,?,?,?)",
                [
                    (key, r["id"], i, r["kind"], r["label"], r["cohort"], dump(r))
                    for i, r in enumerate(rows)
                ],
            )
            event(db, owner, "suite.frozen", key, dict(sha256=sha, n=len(rows)))
            return key

    def upload(self, owner, name, revision, text):
        need(name not in ("dev", "holdout"), "Reserved name")
        return self.install(owner, name, revision, parse(text))

    def suites(self, owner):
        with self.db() as db:
            return [
                dict(row)
                for row in db.execute(
                    """
                SELECT s.id,s.name,s.revision,s.sha256,COUNT(*) AS n,
                    SUM(c.cohort='sample') AS sample,SUM(c.kind='rag') AS rag
                FROM suites s JOIN cases c ON s.id=c.suite
                WHERE s.owner IN (?,?) GROUP BY s.id ORDER BY s.created DESC""",
                    (PUBLIC, owner),
                )
            ]

    def submit(self, owner, suite, target, options, key):
        cfg = settings(options)
        identifier(key)
        identifier(suite)
        need(type(target) is str and target in ADAPTERS, "Unknown target")
        signature = digest(dump([suite, target, cfg]))
        with self.db(True) as db:
            existing = db.execute(
                "SELECT id,signature FROM runs WHERE owner=? AND idem=?", (owner, key)
            ).fetchone()
            if existing:
                need(
                    existing["signature"] == signature,
                    "Idempotency key used with different parameters",
                    409,
                )
                return existing["id"]
            rows = [
                json.loads(r[0])
                for r in db.execute(
                    """
                SELECT c.body FROM cases c JOIN suites s ON c.suite=s.id
                WHERE s.id=? AND s.owner IN (?,?) AND (?='all' OR c.cohort=?)
                AND (?='all' OR c.kind=?) ORDER BY c.ordinal""",
                    (suite, PUBLIC, owner, cfg["cohort"], cfg["cohort"], cfg["kind"], cfg["kind"]),
                )
            ]
            need(rows, "No accessible cases for this selection", 404)
            active = db.execute(
                "SELECT COUNT(*) FROM runs WHERE owner=? AND status IN ('running','queued','cancelling')",
                (owner,),
            ).fetchone()[0]
            need(active < 8, "At most eight unfinished runs per workspace", 429)
            ident, now = uid(), iso()
            db.execute(
                """INSERT INTO runs(id,owner,suite,target,config,population,total,version,idem,signature,created,updated,status)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'queued')""",
                (
                    ident,
                    owner,
                    suite,
                    target,
                    dump(cfg),
                    fingerprint(rows),
                    len(rows),
                    VERSION,
                    key,
                    signature,
                    now,
                    now,
                ),
            )
            db.executemany(
                "INSERT INTO jobs(run,suite,case_id,ordinal,status) VALUES(?,?,?,?,'pending')",
                [(ident, suite, row["id"], i) for i, row in enumerate(rows)],
            )
            event(db, owner, "run.submitted", ident, dict(target=target, total=len(rows)))
            return ident

    def history(self, owner):
        with self.db() as db:
            return [
                decode(r)
                for r in db.execute(
                    f"""
                SELECT {RUN_FIELDS},
                 (SELECT COUNT(*) FROM results WHERE run=r.id) AS finished,
                 (SELECT COUNT(*) FROM results WHERE run=r.id AND failure IS NULL) AS passed
                FROM runs r JOIN suites s ON s.id=r.suite WHERE r.owner=? ORDER BY r.created DESC LIMIT 100""",
                    (owner,),
                )
            ]

    def log(self, owner):
        with self.db() as db:
            return [
                dict(r)
                for r in db.execute(
                    """SELECT at,event,resource,detail FROM audit
                                WHERE owner=? ORDER BY seq DESC LIMIT 150""",
                    (owner,),
                )
            ]

    def record(self, owner, action, resource, detail=None):
        with self.db(True) as db:
            event(db, owner, action, resource, detail)

    def detail(self, owner, ident):
        with self.db() as db:
            db.execute("BEGIN")
            row = db.execute(
                f"SELECT {RUN_FIELDS} FROM runs r JOIN suites s ON s.id=r.suite WHERE r.id=? AND r.owner=?",
                (ident, owner),
            ).fetchone()
            need(row, "Run not found", 404)
            run = decode(row)
            spans = defaultdict(list)
            for s in db.execute(
                """SELECT s.* FROM spans s JOIN attempts a ON s.request=a.request
                               WHERE a.run=? ORDER BY a.number,s.seq""",
                (ident,),
            ):
                entry = dict(s)
                entry["attrs"] = json.loads(entry["attrs"])
                spans[entry.pop("request")].append(entry)
            attempts = defaultdict(list)
            for a in db.execute(
                """SELECT request,case_id,number,started,ended,ms,outcome FROM attempts
                                 WHERE run=? ORDER BY number""",
                (ident,),
            ):
                attempts[a["case_id"]].append(dict(a, spans=spans[a["request"]]))
            results = []
            for r in db.execute(
                """SELECT t.*,a.ms,c.kind,c.label,c.body FROM results t
                JOIN attempts a ON t.request=a.request
                JOIN jobs j ON t.run=j.run AND t.case_id=j.case_id
                JOIN cases c ON j.suite=c.suite AND c.case_id=j.case_id
                WHERE t.run=? ORDER BY j.ordinal""",
                (ident,),
            ):
                results.append(
                    dict(
                        case_id=r["case_id"],
                        kind=r["kind"],
                        label=r["label"],
                        case=json.loads(r["body"]),
                        ms=r["ms"],
                        attempts=attempts.pop(r["case_id"]),
                        output=json.loads(r["output"]),
                        scores=json.loads(r["scores"]),
                        failure=r["failure"],
                    )
                )
            return dict(run, results=results, summary=summarize(results), unfinished=dict(attempts))

    def cancel(self, owner, ident):
        with self.db(True) as db:
            row = db.execute(
                "SELECT status FROM runs WHERE owner=? AND id=?", (owner, ident)
            ).fetchone()
            need(row, "Run not found", 404)
            if row[0] in ACTIVE:
                db.execute(
                    "UPDATE runs SET status='cancelling',updated=? WHERE id=?", (iso(), ident)
                )
                db.execute(
                    "UPDATE jobs SET status='cancelled' WHERE run=? AND status='pending'", (ident,)
                )
                event(db, owner, "run.cancel_requested", ident)
                self._settle(db, ident)

    def _settle(self, db, run):
        if db.execute(
            "SELECT 1 FROM jobs WHERE run=? AND status IN ('pending','running') LIMIT 1", (run,)
        ).fetchone():
            return
        row = db.execute("SELECT owner,status FROM runs WHERE id=?", (run,)).fetchone()
        error = db.execute(
            "SELECT 1 FROM jobs WHERE run=? AND status='error' LIMIT 1", (run,)
        ).fetchone()
        status = (
            "cancelled" if row["status"] == "cancelling" else "partial" if error else "completed"
        )
        db.execute("UPDATE runs SET status=?,updated=? WHERE id=?", (status, iso(), run))
        event(db, row["owner"], "run." + status, run)

    def claim(self, allow_model=True):
        with self.db(True) as db:
            record = db.execute(
                """
               SELECT j.run,j.case_id,j.tries,r.owner,r.target,r.config,c.body
               FROM jobs j JOIN runs r ON r.id=j.run
               JOIN cases c ON j.suite=c.suite AND j.case_id=c.case_id
               WHERE j.status='pending' AND j.ready<=? AND r.status IN ('queued','running')
               AND (? OR r.target!='qwen') ORDER BY r.updated,r.created,j.ordinal LIMIT 1""",
                (time.time(), allow_model),
            ).fetchone()
            if not record:
                return None
            job = dict(record, request=uid(), number=record["tries"] + 1)
            job["config"] = json.loads(job["config"])
            job["case"] = json.loads(job.pop("body"))
            pair = (job["run"], job["case_id"])
            now = iso()
            db.execute(
                "UPDATE jobs SET status='running',tries=tries+1 WHERE run=? AND case_id=?", pair
            )
            db.execute("UPDATE runs SET status='running',updated=? WHERE id=?", (now, job["run"]))
            db.execute(
                """INSERT INTO attempts(request,run,case_id,number,started,outcome)
                    VALUES(?,?,?,?,?,'running')""",
                (job["request"], *pair, job["number"], now),
            )
            return job

    def cancelling(self, run):
        with self.db() as db:
            return (
                db.execute("SELECT status FROM runs WHERE id=?", (run,)).fetchone()[0]
                == "cancelling"
            )

    def finish(self, job, ms, spans, output=None, error=None):
        run, key, request = job["run"], job["case_id"], job["request"]
        with self.db(True) as db:
            row = db.execute(
                """SELECT r.status,r.owner,r.config,a.number,c.body FROM runs r
                 JOIN attempts a ON r.id=a.run JOIN cases c ON c.suite=r.suite AND a.case_id=c.case_id
                 WHERE a.request=? AND a.run=? AND a.case_id=? AND a.ended IS NULL""",
                (request, run, key),
            ).fetchone()
            if not row:
                return
            if row["status"] == "cancelling":
                error = "cancelled"
            db.execute(
                "UPDATE attempts SET ended=?,ms=?,outcome=? WHERE request=?",
                (iso(), ms, error or "ok", request),
            )
            db.executemany(
                "INSERT INTO spans VALUES(?,?,?,?,?,?,?,?)",
                [
                    (
                        request,
                        i,
                        s["name"],
                        s["start"],
                        s["offset_ms"],
                        s["ms"],
                        s["status"],
                        dump(safe_object(s["attrs"]) or {}),
                    )
                    for i, s in enumerate(spans)
                ],
            )
            delay = 0
            if error == "cancelled":
                status = "cancelled"
            elif error and row["number"] <= json.loads(row["config"])["retries"]:
                status = "pending"
                delay = time.time() + 0.1 * 2 ** (row["number"] - 1)
                event(db, row["owner"], "case.retry", run, dict(case=key, reason=error))
            else:
                status = "error" if error else "done"
                safe = None if error else safe_object(output)
                scores, failure = score(json.loads(row["body"]), safe)
                db.execute(
                    "INSERT INTO results VALUES(?,?,?,?,?,?)",
                    (run, key, request, dump(scores), dump(safe), error or failure),
                )
            db.execute(
                "UPDATE jobs SET status=?,ready=? WHERE run=? AND case_id=?",
                (status, delay, run, key),
            )
            self._settle(db, run)

    def recover(self):
        with self.db() as db:
            mismatch = db.execute(
                "SELECT 1 FROM runs WHERE status IN ('queued','running','cancelling') AND version<>? LIMIT 1",
                (VERSION,),
            ).fetchone()
            need(not mismatch, "Unfinished runs require the original scoring version")
            stale = [
                dict(r)
                for r in db.execute("SELECT request,run,case_id FROM attempts WHERE ended IS NULL")
            ]
        for job in stale:
            self.finish(job, None, [], error="interrupted")
        return len(stale)
