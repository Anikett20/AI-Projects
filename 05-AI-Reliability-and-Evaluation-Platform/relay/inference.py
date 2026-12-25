"""A single scheduler lane owns this subprocess and reaps it on interruption."""

import asyncio
import hashlib
import os
from functools import lru_cache
from pathlib import Path

from .common import ROOT, VAR, dump, strict_json

DEFAULT = ROOT.parent / "03-AI-Customer-Support-Agent" / "runtime"
RUNTIME = Path(os.environ.get("RELAY_RUNTIME", DEFAULT)).resolve()
NODE = RUNTIME / "node/package/bin/node.exe"
MODEL = RUNTIME / "model.gguf"
LIB = RUNTIME / "node_modules/node-llama-cpp/dist/index.js"


QWEN_HASH = "041474553fcabfc2a2d67903f9d2c2e50bd92528e670da4f33b5d0ce6e59fd55"


@lru_cache(maxsize=2)
def verify_model(path, size, modified_ns):
    # Size and modification time form part of the cache key.
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != QWEN_HASH:
            raise ValueError("Unexpected GGUF digest")


def available():
    return all(x.is_file() for x in (MODEL, LIB, NODE)) and MODEL.stat().st_size == 522186592


class Model:
    process = None

    async def close(self):
        process, self.process = self.process, None
        if process:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
            await process.wait()

    async def choose(self, kind, text, trace):
        with trace.span(
            "inference", model="Qwen2.5-0.5B-Q5_K_M", cold=self.process is None
        ) as attrs:
            try:
                if self.process is None:
                    stat = MODEL.stat()
                    await asyncio.to_thread(verify_model, MODEL, stat.st_size, stat.st_mtime_ns)
                    tmp = VAR / "tmp"
                    tmp.mkdir(exist_ok=True, parents=True)
                    self.process = await asyncio.create_subprocess_exec(
                        str(NODE),
                        str(ROOT / "relay/model.mjs"),
                        str(RUNTIME),
                        stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.DEVNULL,
                        cwd=ROOT,
                        env={
                            **os.environ,
                            "TMP": str(tmp),
                            "TEMP": str(tmp),
                            "NODE_LLAMA_CPP_CACHE_DIR": str(tmp),
                            "OMP_NUM_THREADS": "2",
                        },
                    )
                p = self.process
                p.stdin.write((dump(dict(kind=kind, text=text)) + "\n").encode())
                await p.stdin.drain()
                result = strict_json((await p.stdout.readline()).decode())
                if (
                    type(result) is not dict
                    or set(result) != {"choice", "tokens"}
                    or type(result["tokens"]) is not int
                    or result["tokens"] <= 0
                    or type(result["choice"]) is not str
                ):
                    raise ValueError
                attrs.update(result)
                return result["choice"], result["tokens"]
            except BaseException:
                await self.close()
                raise
