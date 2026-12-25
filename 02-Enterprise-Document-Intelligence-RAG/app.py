import json, secrets, time, os
from pathlib import Path
from typing import Literal
from contextlib import closing
from fastapi import FastAPI, Request, HTTPException, Depends, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from engine import connect, ingest, visible, answer, folder
from samples import seed, content, manuals

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
)
root = Path(os.getenv("FOLIO_DATA", "data"))
root.mkdir(exist_ok=True)
path = root / "library.sqlite"
with closing(connect(path)) as db:
    seed(db)
keys = root / "codes.json"
if not keys.exists():
    keys.write_text(
        json.dumps({u: secrets.token_hex(12) for u in ("Ada", "Ben")}, indent=2)
    )
codes = json.loads(keys.read_text())
sessions = {}


@app.middleware("http")
async def protect(req: Request, call_next):
    if req.method == "POST" and (
        req.headers.get("x-folio") != "1"
        or req.headers.get("origin", str(req.base_url).rstrip("/"))
        != str(req.base_url).rstrip("/")
    ):
        return JSONResponse({"detail": "Invalid origin"}, 403)
    r = await call_next(req)
    r.headers["Cache-Control"] = "no-store"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    )
    return r


def identity(req: Request):
    user, end = sessions.get(req.cookies.get("sid"), (None, 0))
    if end < time.time():
        raise HTTPException(401, "Sign in with your local code")
    return user


@app.get("/")
def home():
    return FileResponse("index.html")


@app.get("/ui.js")
def script():
    return FileResponse("ui.js", media_type="text/javascript")


@app.post("/login")
def login(req: Request, res: Response):
    code = req.headers.get("x-code", "")
    for user, key in codes.items():
        if secrets.compare_digest(code.encode(), key.encode()):
            sid = secrets.token_urlsafe()
            sessions[sid] = (user, time.time() + 28800)
            res.set_cookie("sid", sid, httponly=True, samesite="strict", max_age=28800)
            return user
    raise HTTPException(401, "Invalid local code")


@app.post("/logout")
def logout(req: Request, res: Response):
    sessions.pop(req.cookies.get("sid"), None)
    res.delete_cookie("sid")
    return True


@app.get("/library")
def library(user=Depends(identity)):
    with closing(connect(path)) as db:
        docs = [
            dict(r)
            for r in db.execute(
                "select name,owner,count(*) as chunks,count(distinct page) as pages from passages where owner in ('*',?) group by name,owner",
                (user,),
            )
        ]
        history = [
            dict(question=r[0], result=json.loads(r[1]), created=r[2])
            for r in db.execute(
                "select question,result,created from history where owner=? order by id desc limit 20",
                (user,),
            )
        ]
    return dict(
        user=user,
        docs=docs,
        history=history,
        dense=(folder / "model_quantized.onnx").exists(),
        generation=bool(os.getenv("FOLIO_MODEL")),
        qwen=os.getenv("FOLIO_MODEL") == "qwen-cpu",
    )


@app.get("/sample/{name}")
def sample(name: str, user=Depends(identity)):
    if name not in manuals:
        raise HTTPException(404)
    return Response(
        content(name),
        media_type="application/pdf" if name.endswith(".pdf") else "text/plain",
    )


@app.post("/upload")
async def upload(req: Request, name: str, user=Depends(identity)):
    data = bytearray()
    async for part in req.stream():
        if len(data) + len(part) > 2000000:
            raise HTTPException(413, "Maximum 2 MB")
        data.extend(part)

    def save():
        with closing(connect(path)) as db:
            return ingest(db, user, name, bytes(data))

    try:
        return await run_in_threadpool(save)
    except Exception:
        raise HTTPException(
            422,
            "Rejected document. Check format, size, name, duplicate or unsafe instructions.",
        )


class Query(BaseModel):
    question: str = Field(min_length=2, max_length=400)
    mode: Literal["hybrid", "dense", "bm25"] = "hybrid"


@app.post("/ask")
def ask(q: Query, user=Depends(identity)):
    start = time.perf_counter()
    with closing(connect(path)) as db:
        rows = visible(db, user)
        try:
            result = answer(q.question, rows, q.mode, True)
        except Exception:
            raise HTTPException(503, "Search unavailable. Try BM25 or reinstall model.")
        result.update(ms=round((time.perf_counter() - start) * 1000, 1), mode=q.mode)
        with db:
            db.execute(
                "insert into history(owner,question,result) values(?,?,?)",
                (user, q.question, json.dumps(result)),
            )
    return result
