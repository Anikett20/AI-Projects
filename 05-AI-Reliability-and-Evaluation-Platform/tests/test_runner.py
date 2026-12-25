"""Integration tests against fresh on-disk WAL databases. No model calls."""

import asyncio
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from relay.common import VAR, Problem, dump
from relay.engine import Runner, exclusive
from relay.storage import Store
from relay.suites import canonical, frozen
from relay.targets import ADAPTERS


class DurableJobs(unittest.TestCase):
    def setUp(self):
        VAR.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=VAR)
        self.addCleanup(tmp.cleanup)
        self.db = Store(Path(tmp.name) / "test.sqlite")
        self.db.add_owner("one")
        self.db.add_owner("two")
        self.rows = frozen("dev")[:4]
        self.suite = self.db.upload("one", "small", 1, canonical(self.rows))

    def job(self, **opts):
        return self.db.submit("one", self.suite, "guarded", opts, "example")

    def inspect(self, key):
        return self.db.detail("one", key)

    def drain(self, target):
        asyncio.run(Runner(self.db, adapters={"guarded": target}).run())

    def test_reopen_migrations_indices_and_immutability(self):
        db = Store(self.db.path)
        with db.db(True) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            names = {
                r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")
            }
            self.assertTrue({"queue", "active_attempt", "run_history", "audit_history"} <= names)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE cases SET label='changed'")
        self.assertEqual(self.suite, db.upload("one", "small", 1, canonical(self.rows)))
        with self.assertRaises(Problem):
            db.upload("one", "small", 1, canonical(self.rows[:-1]))
        self.assertNotEqual(self.suite, db.upload("one", "small", 2, canonical(self.rows[:-1])))

    def test_concurrent_idempotent_submission_and_conflict(self):
        with ThreadPoolExecutor(4) as pool:
            ids = list(pool.map(lambda _: self.job(), range(8)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(len(self.db.history("one")), 1)
        with self.assertRaises(Problem) as err:
            self.job(k=3)
        self.assertEqual(err.exception.status, 409)
        self.db.submit("two", "dev", "guarded", {}, "example")
        with self.assertRaises(Problem):
            self.db.submit("two", self.suite, "guarded", {}, "different")

    def test_concurrent_claims_are_unique(self):
        self.job()
        with ThreadPoolExecutor(4) as pool:
            claims = list(pool.map(lambda _: self.db.claim(), range(4)))
        for key in ("case_id", "request"):
            self.assertEqual(len({x[key] for x in claims}), 4)
        self.assertIsNone(self.db.claim())

    def test_only_one_worker_recovers_database(self):
        with exclusive(self.db.path), self.assertRaises(RuntimeError), exclusive(self.db.path):
            self.fail("a second worker acquired the lock")

    def test_crash_recovery_retries_interrupted_only_and_fences_stale_finish(self):
        key = self.job()
        complete = self.db.claim()
        asyncio.run(Runner(self.db).execute(complete))
        stale = self.db.claim()
        self.db = Store(self.db.path)
        asyncio.run(Runner(self.db).run())
        before = self.inspect(key)
        self.db.finish(stale, 42, [], error="target_error")
        self.assertEqual(before, self.inspect(key))
        self.assertEqual(before["status"], "completed")
        self.assertEqual([len(r["attempts"]) for r in before["results"]], [1, 2, 1, 1])
        attempts = before["results"][1]["attempts"]
        self.assertEqual([a["outcome"] for a in attempts], ["interrupted", "ok"])
        self.assertNotEqual(attempts[0]["request"], attempts[1]["request"])

    def test_unmeasured_interrupted_attempt_exhausts_budget(self):
        key = self.job(retries=0)
        self.db.claim()
        asyncio.run(Runner(self.db).run())
        data = self.inspect(key)
        self.assertEqual(data["status"], "partial")
        self.assertIsNone(data["results"][0]["ms"])
        self.assertEqual(data["summary"]["failures"]["interrupted"], 1)

    def test_recovery_refuses_version_drift(self):
        self.job()
        with self.db.db(True) as c:
            c.execute("UPDATE runs SET version='older'")
        with self.assertRaises(Problem):
            self.db.recover()

    def test_timeout_keeps_partial_results_and_interrupted_spans(self):
        key = self.job(timeout_ms=25, retries=1)

        async def slow(kind, data, cfg, trace, model):
            if data == self.rows[0]["input"]:
                with trace.span("test"):
                    await asyncio.sleep(5)
            return await ADAPTERS["guarded"](kind, data, cfg, trace, model)

        self.drain(slow)
        report = self.inspect(key)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["summary"]["n"], 4)
        case = report["results"][0]
        self.assertEqual(case["failure"], "timeout")
        self.assertEqual([a["outcome"] for a in case["attempts"]], ["timeout", "timeout"])
        self.assertEqual(case["attempts"][1]["spans"][0]["status"], "interrupted")

    def test_transient_error_resumes_and_does_not_log_exception(self):
        key = self.job()
        first = True

        async def flaky(*args):
            nonlocal first
            if first:
                first = False
                raise RuntimeError("sensitive payload")
            return await ADAPTERS["guarded"](*args)

        self.drain(flaky)
        report = self.inspect(key)
        self.assertEqual(report["status"], "completed")
        self.assertNotIn("sensitive payload", dump(report))
        self.assertEqual(report["results"][0]["attempts"][0]["outcome"], "target_error")

    def test_malformed_plugin_data_stays_inspectable(self):
        key = self.job()

        async def broken(kind, data, cfg, trace, model):
            with trace.span("bad", unknown=object()):
                return {"tokens": float("nan")}

        self.drain(broken)
        report = self.inspect(key)
        self.assertEqual(report["summary"]["failures"], {"invalid_output": 4})
        self.assertIsNone(report["summary"]["output_tokens"])

    def test_running_cancellation_keeps_settled_results(self):
        key = self.job()

        async def scenario():
            await Runner(self.db).execute(self.db.claim())

            async def stopper(*args):
                self.db.cancel("one", key)
                await asyncio.sleep(2)

            await Runner(self.db, limit=1, adapters={"guarded": stopper}).run()

        asyncio.run(scenario())
        data = self.inspect(key)
        self.assertEqual(data["status"], "cancelled")
        self.assertEqual(data["summary"]["n"], 1)
        self.assertEqual(next(iter(data["unfinished"].values()))[0]["outcome"], "cancelled")

    def test_bounded_pool_and_serial_model_lane(self):
        for target, expected in [("lexical", 2), ("qwen", 1)]:
            key = self.db.submit("one", self.suite, target, {}, target)
            active = peak = 0

            async def counted(*args):
                nonlocal active, peak
                active += 1
                peak = max(active, peak)
                await asyncio.sleep(0.03)
                active -= 1
                return await ADAPTERS["guarded"](*args)

            asyncio.run(Runner(self.db, limit=2, adapters={target: counted}).run())
            self.assertEqual(peak, expected)
            self.assertEqual(self.inspect(key)["status"], "completed")
