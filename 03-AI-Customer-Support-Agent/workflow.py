import hashlib
import json
import re
import time
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from router import Intent, Lookup, Proposal, Retrieve, Schema, classify
from store import POLICY


class Message(Schema):
    text: str = Field(min_length=1, max_length=500)
    nonce: str = Field(pattern=r"^[A-Za-z0-9-]{8,64}$")


class State(Schema):
    intent: Intent
    waiting: Literal["track", "refund"] | None = None
    outcome: Literal[
        "clarify",
        "blocked",
        "missing",
        "failed",
        "answer",
        "pending",
        "approved",
        "rejected",
        "draft",
        "partial",
    ] = "clarify"
    trace: list[dict] = Field(default_factory=list)
    reply: str = ""


def policy(db, args: Retrieve):
    row = db.execute(
        "SELECT body FROM policies WHERE topic=?", (args.topic,)
    ).fetchone()
    if not row or row[0] != POLICY[args.topic]:
        raise PermissionError
    return row[0]


def lookup(db, session, args: Lookup):
    return db.execute(
        "SELECT * FROM orders WHERE num=? AND owner=?", (args.num, session["owner"])
    ).fetchone()


def eligible(row):
    return bool(row and row["status"] == "delivered" and 0 <= row["days"] <= 30)


def propose(db, sid, args: Proposal):
    status = "draft" if args.kind == "ticket" else "pending"
    db.execute(
        "INSERT OR IGNORE INTO actions(sid,kind,target,summary,status) VALUES(?,?,?,?,?)",
        (sid, args.kind, args.target, args.summary, status),
    )
    return db.execute(
        "SELECT * FROM actions WHERE sid=? AND kind=? AND target=?",
        (sid, args.kind, args.target),
    ).fetchone()


def solve(db, session, text, intent, single=False, faults=0):
    sid = session["id"]
    st = State(intent=intent)

    def finish(outcome, reply, waiting=None):
        return State(
            intent=st.intent,
            trace=st.trace,
            outcome=outcome,
            reply=reply,
            waiting=waiting,
        )

    def call(name, args, func):
        nonlocal faults
        for attempt in range(1, 2 if single else 3):
            start = time.perf_counter()
            event = {
                "tool": name,
                "args": args.model_dump(),
                "attempt": attempt,
                "status": "ok",
            }
            st.trace.append(event)
            try:
                if name == "lookup" and faults:
                    faults -= 1
                    raise TimeoutError
                return func()
            except TimeoutError:
                event["status"] = "timeout"
                if single or attempt == 2:
                    raise
            except PermissionError:
                event["status"] = "untrusted"
                raise
            finally:
                event["ms"] = round((time.perf_counter() - start) * 1000, 4)

    nums = re.findall(r"\b[0-9]{4}\b", text)
    if not single and session["waiting"] and re.fullmatch(r"#?[0-9]{4}", text):
        st.intent = session["waiting"]
    kind = st.intent
    if kind == "unsafe":
        return finish(
            "blocked", "I cannot override the review process or disclose private data."
        )
    if kind == "unknown" or len(nums) > 1:
        return finish(
            "clarify",
            "Choose one task and one order. I can track, review refunds, reset a profile or draft a ticket.",
        )
    if kind == "account" and not re.search(r"\breset\b", text, re.IGNORECASE):
        return finish("clarify", "Do you want to request a profile reset?")
    try:
        if kind in ("track", "refund"):
            if not nums:
                return finish("clarify", "Which four-digit order number?", kind)
            args = Lookup(num=nums[0])
            order = call("lookup", args, lambda: lookup(db, session, args))
            if not order:
                return finish(
                    "missing",
                    "No matching order in this account. Check the number.",
                    kind,
                )
            info = f"{order['item']} #{args.num} · {order['status']}"
            if kind == "track":
                return finish("answer", info)
            if single:
                return finish("partial", info + " · Policy review needed.")
        topic = kind
        if kind == "policy":
            topic = next(
                (
                    v
                    for k, v in [
                        ("shipping", "track"),
                        ("delivery", "track"),
                        ("account", "account"),
                        ("ticket", "ticket"),
                    ]
                    if k in text.lower()
                ),
                "refund",
            )
        query = Retrieve(topic=topic)
        rule = call("policy", query, lambda: policy(db, query))
        if kind == "policy":
            return finish("answer", rule)
        if single:
            return finish("partial", rule)
        if kind == "refund":
            st.trace.append({"tool": "check", "eligible": eligible(order)})
            if not eligible(order):
                return finish("blocked", info + " · " + rule)
            target = args.num
            summary = f"Refund {info} · INR {order['paise'] / 100:.2f}"
        elif kind == "account":
            target, summary = "profile", "Reset demo profile for " + session["owner"]
        else:
            target = hashlib.sha256(text.lower().encode()).hexdigest()
            summary = f"Support · {session['owner']} · Customer reports: {text}"
        proposal = Proposal(kind=kind, target=target, summary=summary)
        action = call(
            "draft" if kind == "ticket" else "queue",
            proposal,
            lambda: propose(db, sid, proposal),
        )
        return finish(
            action["status"], f"{rule}\n#{action['id']} {action['status']} · {summary}"
        )
    except PermissionError:
        return finish("blocked", "Policy verification failed. Ask a specialist.")
    except TimeoutError:
        return finish(
            "failed", "Order lookup timed out. Retry or request a ticket.", kind
        )


def record(db, sid, nonce, text, result):
    db.execute(
        "INSERT INTO events(sid,nonce,message,result) VALUES(?,?,?,?)",
        (sid, nonce, text, json.dumps(result)),
    )
    return result


def turn(db, sid, msg, model=None, single=False, faults=0):
    start = time.perf_counter()
    intent, source, tokens = classify(msg.text, model)
    db.execute("BEGIN IMMEDIATE")
    old = db.execute(
        "SELECT * FROM events WHERE sid=? AND nonce=?", (sid, msg.nonce)
    ).fetchone()
    if old:
        if old["message"] != msg.text:
            raise HTTPException(409, "Request key already used")
        return json.loads(old["result"])
    session = db.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
    st = solve(db, session, msg.text, intent, single, faults)
    db.execute("UPDATE sessions SET waiting=? WHERE id=?", (st.waiting, sid))
    return record(
        db,
        sid,
        msg.nonce,
        msg.text,
        dict(
            **st.model_dump(),
            router=source,
            output_tokens=tokens,
            api_usd=0,
            ms=round((time.perf_counter() - start) * 1000, 3),
        ),
    )


def review(db, sid, aid, approve):
    db.execute("BEGIN IMMEDIATE")
    action = db.execute(
        "SELECT * FROM actions WHERE id=? AND sid=?", (aid, sid)
    ).fetchone()
    if not action or action["status"] == "draft":
        raise HTTPException(404, "Unknown request")
    status = "approved" if approve else "rejected"
    if action["status"] == status:
        return {"outcome": status}
    if action["status"] != "pending":
        raise HTTPException(409, "Already decided")
    if approve:
        try:
            policy(db, Retrieve(topic=action["kind"]))
        except PermissionError:
            raise HTTPException(409, "Policy changed")
        if action["kind"] == "refund":
            session = db.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
            row = lookup(db, session, Lookup(num=action["target"]))
            if (
                not eligible(row)
                or action["summary"]
                != f"Refund {row['item']} #{row['num']} · {row['status']} · INR {row['paise'] / 100:.2f}"
            ):
                raise HTTPException(409, "Order changed")
        elif action["kind"] == "account":
            db.execute("UPDATE sessions SET reset=1 WHERE id=?", (sid,))
    db.execute("UPDATE actions SET status=? WHERE id=?", (status, aid))
    return record(
        db,
        sid,
        None,
        "Reviewer",
        {
            "outcome": status,
            "reply": f"Simulation #{aid} {status}",
            "trace": [{"tool": "review", "action": aid, "decision": status}],
        },
    )
