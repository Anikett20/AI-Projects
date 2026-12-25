"""The only mutable model state is a switch. Serialize it for a whole three-arm request."""

import json
import threading
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import ROOT
from .engine import MODES, Engine
from .evaluate import REPORT
from .metrics import assess
from .verify import check, digest


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[
        str,
        StringConstraints(
            strict=True, strip_whitespace=True, min_length=1, max_length=360
        ),
    ]

    @field_validator("text")
    @classmethod
    def plain_text(cls, text):
        if "<|" in text or any(ord(ch) < 32 and ch not in "\r\n\t" for ch in text):
            raise ValueError("Remove chat delimiters or control characters")
        return text


@asynccontextmanager
async def startup(app):
    app.state.run = check()
    app.state.engine = Engine()
    app.state.gate = threading.Lock()
    yield
    app.state.engine = None


app = FastAPI(
    title="Relay • Ticket extraction", lifespan=startup, docs_url=None, redoc_url=None
)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
)
app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")


@app.middleware("http")
async def local_only(request, call_next):
    if request.method == "POST":
        if (
            request.headers.get("content-type", "").split(";")[0].lower()
            != "application/json"
        ):
            from fastapi.responses import JSONResponse

            return JSONResponse({"detail": "Use application/json"}, status_code=415)
        size = request.headers.get("content-length", "")
        if not size.isdigit() or len(size) > 6 or int(size) > 4096:
            from fastapi.responses import JSONResponse

            return JSONResponse(
                {"detail": "Body over 4096 bytes or missing length"}, status_code=413
            )
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
    )
    return response


@app.get("/")
def home():
    return FileResponse(ROOT / "web" / "index.html")


@app.get("/health")
def health():
    return dict(service="relay-04", ready=True, adapter=app.state.run["adapter_sha256"])


@app.get("/api/results")
def results():
    data = json.loads(REPORT.read_text(encoding="utf8"))
    run = app.state.run
    if data["adapter_sha256"] != run["adapter_sha256"] or data["test_sha256"] != digest(
        ROOT / "data/test.jsonl"
    ):
        raise HTTPException(
            409, "The model or data changed. Rerun python -m lab.evaluate and restart."
        )
    return dict(
        run=run,
        report=data,
        splits=json.loads((ROOT / "data/manifest.json").read_text()),
    )


@app.post("/api/compare")
def compare(ticket: Ticket):
    gate = app.state.gate
    if not gate.acquire(blocking=False):
        raise HTTPException(429, "The CPU is busy. Try again in a few seconds.")
    try:
        outputs = {
            mode: assess(app.state.engine.infer(ticket.text, mode)) for mode in MODES
        }
        return dict(text=ticket.text, outputs=outputs)
    finally:
        gate.release()
