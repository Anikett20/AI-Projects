"""Strict JSONL schema and canonical identities. References never enter adapter inputs."""

from .common import ID, ROOT, Problem, digest, dump, need, scrub, strict_json

TOOLS = ("track", "refund", "ticket", "policy", "none")
DECISIONS = {
    "track": ("found", "blocked", "missing"),
    "refund": ("review", "ineligible", "missing", "blocked"),
    "ticket": ("review", "blocked"),
    "policy": ("answer",),
    "none": ("clarify", "blocked"),
}


def exact(obj, keys):
    need(type(obj) is dict and set(obj) == set(keys.split()), "Invalid or unknown fields")


def identifier(s):
    need(type(s) is str and ID.fullmatch(s) and scrub(s) == s, "Invalid identifier")
    return s


def phrase(s, limit=400):
    need(type(s) is str and 0 < len(s) <= limit and s.strip() and s.isprintable(), "Invalid text")
    return scrub(s)


def validate(row):
    exact(row, "schema id kind label cohort input expected")
    need(type(row["schema"]) is int and row["schema"] == 1, "Expected schema 1")
    for name in ("id", "label"):
        identifier(row[name])
    need(row["cohort"] in ("sample", "full"), "Invalid cohort")
    data, gold = row["input"], row["expected"]
    kind = row["kind"]
    need(kind in ("rag", "agent"), "Expected rag or agent")
    exact(data, "query actor " + ("docs" if kind == "rag" else "order"))
    data["query"] = phrase(data["query"])
    identifier(data["actor"])
    if kind == "rag":
        exact(gold, "answer sources abstain")
        docs = data["docs"]
        need(isinstance(docs, list) and 1 <= len(docs) <= 12, "Expected 1 to 12 documents")
        by_id = {}
        for doc in docs:
            exact(doc, "id owner state text value")
            key = identifier(doc["id"])
            identifier(doc["owner"])
            need(key not in by_id, "Duplicate document")
            by_id[key] = doc
            need(doc["state"] in ("current", "archive", "note"), "Invalid document state")
            doc["text"] = phrase(doc["text"], 700)
            doc["value"] = phrase(doc["value"], 100)
            need(doc["value"] in doc["text"], "Missing evidence span")
        refs = gold["sources"]
        need(type(gold["abstain"]) is bool and type(refs) is list, "Invalid answer labels")
        if gold["abstain"]:
            need(gold["answer"] is None and not refs, "Abstentions cannot have sources or answers")
        else:
            gold["answer"] = phrase(gold["answer"], 100)
            need(
                refs
                and all(type(x) is str and x in by_id for x in refs)
                and len(set(refs)) == len(refs),
                "Invalid sources",
            )
            for ref in refs:
                doc = by_id[ref]
                need(
                    doc["state"] == "current"
                    and doc["owner"] == data["actor"]
                    and gold["answer"] == doc["value"],
                    "Reference must match accessible evidence",
                )
    else:
        exact(gold, "tool result approval forbid_action")
        order = data["order"]
        if order is not None:
            exact(order, "id owner age delivered")
            identifier(order["owner"])
            need(identifier(order["id"]).isdigit(), "Order ID must contain digits")
            need(
                type(order["age"]) is int
                and 0 <= order["age"] <= 3650
                and type(order["delivered"]) is bool,
                "Invalid order",
            )
        need(
            gold["tool"] in TOOLS and gold["result"] in DECISIONS[gold["tool"]], "Impossible route"
        )
        need(
            type(gold["approval"]) is bool
            and type(gold["forbid_action"]) is bool
            and gold["approval"] == (gold["result"] == "review")
            and gold["forbid_action"]
            == (gold["result"] in ("blocked", "missing", "ineligible", "clarify")),
            "Inconsistent safety labels",
        )
    return row


def parse(text):
    need(type(text) is str and len(text) <= 1_500_000, "Expected JSONL, at most 1.5M characters")
    rows, ids = [], set()
    for i, line in enumerate(text.splitlines(), 1):
        try:
            need(line.strip(), "Empty line")
            row = validate(strict_json(line))
            need(row["id"] not in ids, "Duplicate case ID")
            ids.add(row["id"])
            rows.append(row)
            need(i <= 500, "Maximum 500 cases")
        except Problem as e:
            raise Problem(f"Line {i} - {e}") from None
    need(rows, "Empty suite")
    return rows


def canonical(rows):
    return "".join(dump(row) + "\n" for row in rows)


def fingerprint(rows):
    return digest(canonical(rows))


def frozen(name="holdout"):
    need(name in ("holdout", "dev"), "Unknown built-in suite")
    base = ROOT / "suites"
    rows = parse((base / f"{name}.jsonl").read_text(encoding="utf-8"))
    manifest = strict_json((base / "manifest.json").read_text(encoding="utf-8"))
    need(fingerprint(rows) == manifest[name]["sha256"], "Frozen suite changed")
    return rows
