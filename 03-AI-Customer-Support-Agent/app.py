import json
import os
import secrets
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from store import connection, init
from workflow import Message, Schema, review, turn

DB = "studio.db"
MODEL = os.getenv("SUPPORT_MODEL")
app = FastAPI(title="Juniper · Support lab")
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
)
with connection(DB) as db:
    init(db)


class New(Schema):
    owner: Literal["Mira", "Dev"]


class Decision(Schema):
    approve: bool


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.method == "POST" and (
        request.headers.get("x-studio") != "1"
        or request.headers.get("origin", str(request.base_url).rstrip("/"))
        != str(request.base_url).rstrip("/")
    ):
        return Response(status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/")
def index():
    return FileResponse("index.html")


def owned(db, sid, request):
    session = db.execute(
        "SELECT * FROM sessions WHERE id=? AND browser=?",
        (sid, request.cookies.get("studio")),
    ).fetchone()
    if not session:
        raise HTTPException(404, "Session unavailable")
    return session


@app.get("/desk")
def desk(request: Request, response: Response):
    key = request.cookies.get("studio") or secrets.token_urlsafe(32)
    response.set_cookie(
        "studio", key, httponly=True, samesite="strict", max_age=2592000
    )
    with connection(DB) as db:
        sessions = [
            dict(r)
            for r in db.execute(
                "SELECT id,owner FROM sessions WHERE browser=? ORDER BY rowid DESC",
                (key,),
            )
        ]
    path = Path("results.json")
    report = Path("qwen-results.json")
    return {
        "sessions": sessions,
        "model": MODEL,
        "qwen": json.loads(report.read_text())["summary"] if report.exists() else {},
        "metrics": json.loads(path.read_text())["summary"] if path.exists() else {},
    }


@app.post("/sessions")
def create(data: New, request: Request):
    key = request.cookies.get("studio")
    if not key:
        raise HTTPException(403, "Open desk first")
    sid = secrets.token_hex(16)
    with connection(DB) as db:
        db.execute(
            "INSERT INTO sessions(id,browser,owner) VALUES(?,?,?)",
            (sid, key, data.owner),
        )
    return sid


@app.get("/sessions/{sid}")
def dashboard(sid: str, request: Request):
    with connection(DB) as db:
        s = owned(db, sid, request)
        return {
            "owner": s["owner"],
            "reset": s["reset"],
            "waiting": s["waiting"],
            "orders": [
                dict(r)
                for r in db.execute("SELECT * FROM orders WHERE owner=?", (s["owner"],))
            ],
            "events": [
                dict(
                    message=r["message"],
                    created=r["created"],
                    **json.loads(r["result"]),
                )
                for r in db.execute(
                    "SELECT * FROM events WHERE sid=? ORDER BY id", (sid,)
                )
            ],
            "actions": [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM actions WHERE sid=? ORDER BY id DESC", (sid,)
                )
            ],
        }


@app.post("/sessions/{sid}/messages")
def chat(sid: str, data: Message, request: Request):
    with connection(DB) as db:
        owned(db, sid, request)
        return turn(db, sid, data, MODEL)


@app.post("/sessions/{sid}/review/{aid}")
def decide(sid: str, aid: int, data: Decision, request: Request):
    with connection(DB) as db:
        owned(db, sid, request)
        return review(db, sid, aid, data.approve)
