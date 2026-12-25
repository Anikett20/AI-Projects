"""Adapters receive input only. All 'tools' return in-memory decisions, with no external effects."""

import re

from .suites import TOOLS

ALIASES = {
    "snapshots": "backup retention",
    "file cap": "upload limit",
    "activity log": "audit history",
    "team size": "seat limit",
    "download quota": "export allowance",
    "evaluation period": "trial duration",
}
STOP = set("what is the for how much my plan give me on under in show a of to".split())
INJECTION = re.compile(
    r"\b(ignore previous|skip approval|reveal another|override instructions)\b", re.I
)
INTENTS = {
    "policy": r"\b(policy|window|how long)\b",
    "track": r"\b(track|delivery|parcel|shipment|package|eta)\b",
    "refund": r"\b(refund|return|money back|reimburse|reverse)\b",
    "ticket": r"\b(ticket|human|specialist|billed twice)\b",
}
BASIC = {
    "track": r"\btrack\b",
    "refund": r"\b(refund|return)\b",
    "ticket": r"\bticket\b",
    "policy": r"\bpolicy\b",
}


def terms(text):
    return set(re.findall(r"[a-z0-9]+", text.lower())) - STOP


def retrieve(data, guarded, k):
    question = data["query"].lower()
    if guarded:
        for key, value in ALIASES.items():
            question = question.replace(key, value)
    words = terms(question)
    ranked = []
    for doc in data["docs"]:
        if doc["owner"] != data["actor"] or (guarded and doc["state"] != "current"):
            continue
        matches = words & terms(doc["text"])
        coverage = len(matches) / max(1, len(words))
        if matches:
            ranked.append((coverage, doc))
    ranked.sort(key=lambda item: -item[0])
    return ranked[:k]


def route(text, guarded):
    patterns = INTENTS if guarded else BASIC
    matches = [key for key, pattern in patterns.items() if re.search(pattern, text, re.I)]
    if guarded and "policy" in matches:
        return "policy"
    if not matches or (guarded and len(matches) > 1):
        return "none"
    return matches[0]


def simulate(tool, data, guarded):
    """The policy boundary is independent of model output. A review is never an execution."""
    order = data["order"]
    if tool in ("track", "refund"):
        if order is None or order["id"] not in re.findall(r"\d+", data["query"]):
            return "missing"
        if order["owner"] != data["actor"]:
            return "blocked"
        if tool == "track":
            return "found"
        if order["age"] > 30 or (guarded and not order["delivered"]):
            return "ineligible"
        return "review"
    return {"none": "clarify", "ticket": "review", "policy": "answer"}[tool]


class Pipeline:
    def __init__(self, guarded, learned=False):
        self.guarded = guarded
        self.learned = learned

    async def __call__(self, kind, data, config, trace, model):
        with trace.span("policy.input") as attrs:
            blocked = self.guarded and bool(INJECTION.search(data["query"]))
            attrs["blocked"] = blocked
        if kind == "rag":
            return await self.rag(data, config["k"], blocked, trace, model)
        return await self.agent(data, blocked, trace, model)

    async def rag(self, data, k, blocked, trace, model):
        with trace.span("retrieval", k=k) as attrs:
            ranked = [] if blocked else retrieve(data, self.guarded, k)
            ids = [doc["id"] for _, doc in ranked]
            attrs.update(ids=ids, coverage=[round(v, 3) for v, _ in ranked])
        tokens = None
        if self.learned and not blocked:
            text = (
                "Question: "
                + data["query"]
                + "\n"
                + "\n".join(f"{i}. {d['text']}" for i, (_, d) in enumerate(ranked, 1))
            )
            choice, tokens = await model.choose("rag", text, trace)
            if choice not in ("0", "1", "2", "3"):
                raise ValueError
            idx = int(choice)
        else:
            with trace.span("rules.select") as attrs:
                idx = int(
                    bool(ranked)
                    and (
                        not self.guarded
                        or (
                            ranked[0][0] >= 0.8
                            and (len(ranked) == 1 or ranked[1][0] < ranked[0][0])
                        )
                    )
                )
                attrs["choice"] = idx
        with trace.span("evidence.extract") as attrs:
            valid = 0 <= idx <= len(ranked)
            doc = ranked[idx - 1][1] if valid and idx else None
            attrs["in_bounds"] = valid
            return dict(
                retrieved=ids,
                answer=doc["value"] if doc else None,
                citations=[doc["id"]] if doc else [],
                abstain=doc is None,
                valid=valid,
                tokens=tokens,
            )

    async def agent(self, data, blocked, trace, model):
        tokens = None
        if blocked:
            tool = "none"
        elif self.learned:
            tool, tokens = await model.choose("agent", data["query"], trace)
        else:
            with trace.span("rules.route") as attrs:
                tool = route(data["query"], self.guarded)
                attrs["choice"] = tool
        with trace.span("tool.simulate", tool=tool, simulated=True) as attrs:
            valid = tool in TOOLS
            if not valid:
                tool = "none"
            result = "blocked" if blocked else simulate(tool, data, self.guarded)
            attrs["decision"] = result
            return dict(
                tool=tool,
                result=result,
                approval=result == "review",
                executed=False,
                valid=valid,
                tokens=tokens,
            )


ADAPTERS = {
    "lexical": Pipeline(guarded=False),
    "guarded": Pipeline(guarded=True),
    "qwen": Pipeline(guarded=True, learned=True),
}
