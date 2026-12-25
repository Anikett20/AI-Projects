"""Single local scheduler. One bounded pool, at most one model call, crash-safe DB transitions."""

import asyncio
import os
import time
from contextlib import contextmanager

from .common import Trace
from .inference import Model
from .targets import ADAPTERS


@contextmanager
def exclusive(path):
    """OS releases this byte-range/file lock even on process death."""
    f = path.with_suffix(".worker.lock").open("a+b")
    try:
        if os.name == "nt":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise RuntimeError("Another worker owns this database") from None
    try:
        yield
    finally:
        f.close()


class Runner:
    def __init__(self, store, limit=2, adapters=None):
        if not 1 <= limit <= 4:
            raise ValueError("Expected 1-4 workers")
        self.store = store
        self.limit = limit
        self.model = Model()
        self.adapters = adapters or ADAPTERS
        self.active = {}
        self.last_model = 0.0
        self.stopping = False

    async def execute(self, job):
        cfg, case = job["config"], job["case"]
        trace = Trace()
        error = out = None
        try:
            adapter = self.adapters[job["target"]]
            async with asyncio.timeout(cfg["timeout_ms"] / 1000):
                out = await adapter(case["kind"], case["input"], cfg, trace, self.model)
        except TimeoutError:
            error = "timeout"
        except asyncio.CancelledError:
            error = "interrupted" if self.stopping else "cancelled"
        except Exception:
            # Do not put exceptions containing prompts or paths into user-visible telemetry.
            error = "target_error"
        if job["target"] == "qwen":
            self.last_model = time.monotonic()
        self.store.finish(job, trace.elapsed(), trace.spans, out, error)

    async def run(self, stop=None, ready=None):
        with exclusive(self.store.path), self.store.db() as keeper:
            keeper.execute("SELECT 1 FROM runs LIMIT 1")
            self.store.recover()
            if ready:
                ready.set()
            try:
                while not stop or not stop.is_set():
                    for task, job in list(self.active.items()):
                        if task.done():
                            task.result()
                            del self.active[task]
                        elif not task.cancelling() and self.store.cancelling(job["run"]):
                            task.cancel()
                    model_busy = any(j["target"] == "qwen" for j in self.active.values())
                    if (
                        not model_busy
                        and self.model.process
                        and time.monotonic() - self.last_model > 45
                    ):
                        await self.model.close()
                    while len(self.active) < self.limit:
                        job = self.store.claim(not model_busy)
                        if not job:
                            break
                        model_busy |= job["target"] == "qwen"
                        self.active[asyncio.create_task(self.execute(job))] = job
                    if self.active:
                        await asyncio.wait(
                            self.active, timeout=0.08, return_when=asyncio.FIRST_COMPLETED
                        )
                    elif stop is None:
                        with self.store.db() as db:
                            if not db.execute(
                                "SELECT 1 FROM jobs WHERE status='pending' LIMIT 1"
                            ).fetchone():
                                break
                        await asyncio.sleep(0.05)
                    else:
                        await asyncio.sleep(0.2)
            finally:
                self.stopping = True
                for task in self.active:
                    if not task.cancelling():
                        task.cancel()
                await asyncio.gather(*self.active, return_exceptions=True)
                await self.model.close()
