"""Generate ticket families before expanding variants. No remote datasets or customer records."""

import hashlib
import json
import random
import re
from itertools import combinations

from . import ROOT

SEED = 5205
INTENTS = ("billing", "delivery", "access", "returns", "other")
PRIORITIES = ("normal", "urgent")
FIELDS = ("intent", "priority", "ref")
SPLITS = ("train", "validation", "test")
# One distinct issue per family. Last two blocks are reserved for validation and test.
ISSUES = {
    "billing": [
        "Why did you charge me twice?",
        "My invoice has the wrong amount.",
        "You billed me after cancellation.",
        "The payment was declined.",
        "My credit card shows two charges.",
        "I need a copy of my receipt.",
        "You took a payment I don't recognize.",
        "Please explain this fee.",
        "The total on my bill is incorrect.",
        "I am being charged every month.",
        "A discount is missing on the invoice.",
        "I need to change the card for payment.",
        "The amount debited is above the advertised price.",
        "Where can I download invoices for last year?",
        "My bank statement lists your fee three times.",
        "Can you send a tax receipt to accounting?",
        "The coupon worked but you still charged full price.",
        "A subscription renewal hit my card by mistake.",
        "My latest bill includes someone else's purchase.",
    ],
    "delivery": [
        "Where is my package?",
        "The parcel has not arrived.",
        "Please track my shipment.",
        "My delivery is late.",
        "The tracking link is broken.",
        "I want to change the shipping address.",
        "Has my order shipped yet?",
        "Which carrier will deliver my box?",
        "The courier missed my house.",
        "My package is stuck in transit.",
        "I never received the shipment.",
        "What is the delivery date?",
        "The post office has no record of this parcel.",
        "When should I expect the courier?",
        "It says delivered but the porch is empty.",
        "Can the driver leave the box with my neighbor?",
        "I need the tracking number for a gift.",
        "Shipping status hasn't moved since Monday.",
        "The estimated arrival window passed yesterday.",
    ],
    "access": [
        "I cannot sign in.",
        "Please reset my password.",
        "My account is locked.",
        "I lost my login details.",
        "The verification code never comes.",
        "Two factor authentication failed.",
        "I forgot my password.",
        "Login keeps failing.",
        "I can't access my account.",
        "The sign in page is looping.",
        "My reset link expired.",
        "I need help unlocking my profile.",
        "My passcode stopped working after an update.",
        "How do I regain entry to my account?",
        "I replaced my phone and lost the authenticator.",
        "The login form rejects my correct credentials.",
        "The password recovery email is missing.",
        "I get signed out every time I enter my code.",
        "Too many attempts and now I'm locked out.",
    ],
    "returns": [
        "I need a return label.",
        "How do I exchange this item?",
        "I want to send this back.",
        "Please refund a damaged product.",
        "The size is wrong and I need a swap.",
        "Can I return an opened box?",
        "Please start a return.",
        "I want a replacement for a broken item.",
        "I want to exchange the color.",
        "What is your return policy?",
        "I sent it back and need a refund.",
        "The product is defective and I want my money back.",
        "Is there a deadline for returning shoes?",
        "Can I trade this jacket for a bigger one?",
        "I changed my mind and want to return the purchase.",
        "What address do I mail a faulty unit back to?",
        "I received a cracked mug and need another one.",
        "Could I exchange these boots without the original box?",
        "My refund for the returned coat is overdue.",
    ],
    "other": [
        "Write a poem about the moon.",
        "What is the weather in Paris?",
        "How do I bake bread?",
        "Tell me a funny joke.",
        "Who won the match?",
        "Translate this into Spanish.",
        "Solve a math problem for me.",
        "Give me a pasta recipe.",
        "What is the capital of Brazil?",
        "Plan a holiday for me.",
        "How do I grow tomatoes?",
        "Recommend a movie.",
        "Teach me to play piano.",
        "Design a logo for a bakery.",
        "Write a bedtime story for my cat.",
        "What time is sunset in Tokyo?",
        "How can I learn to swim?",
        "Build me a website about dinosaurs.",
        "List the planets in order.",
    ],
}
# Urgency is explicitly expressed or defaults to normal. Domain and priority are independent.
CUES = {
    "train": (
        [
            "",
            "No rush.",
            "Whenever you can.",
            "It can wait.",
            "Routine request.",
            "No hurry.",
        ],
        [
            "Urgent!",
            "ASAP.",
            "Right away please.",
            "I need help now.",
            "This can't wait.",
            "Immediately please.",
        ],
    ),
    "validation": (
        ["No need to hurry.", "Tomorrow is fine."],
        ["Please hurry!", "Please prioritize this."],
    ),
    "test": (
        ["", "There's no rush.", "Take your time.", "Next week is fine."],
        [
            "Time sensitive!",
            "As soon as possible.",
            "Please treat this as urgent.",
            "I need this right now.",
        ],
    ),
}


def compact(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def normalize(s):
    return " ".join(re.findall("[a-z]+", s.lower()))


def generate():
    rng = random.Random(SEED)
    refs = iter(rng.sample(range(1000, 10000), 500))
    result = {s: [] for s in SPLITS}
    for name, issues in ISSUES.items():
        for idx, issue in enumerate(issues):
            split = "train" if idx < 12 else "validation" if idx < 14 else "test"
            family = f"{name}-{idx:02}"
            for variant in range(4):
                ref = str(next(refs)) if variant % 2 else None
                cue = rng.choice(CUES[split][variant // 2])
                reference = (
                    rng.choice(["Ref", "Case", "Ticket"]) + " #" + ref + "."
                    if ref
                    else ""
                )
                pieces = [issue, cue, reference]
                rng.shuffle(pieces)
                result[split].append(
                    dict(
                        id=f"{family}-{variant}",
                        family=family,
                        issue=issue,
                        text=" ".join(p for p in pieces if p),
                        gold=dict(
                            intent=name, priority=PRIORITIES[variant // 2], ref=ref
                        ),
                    )
                )
    for rows in result.values():
        rng.shuffle(rows)
    return result


def audit(parts):
    checks = dict(
        family=lambda row: row["family"],
        issue=lambda row: normalize(row["issue"]),
        message=lambda row: normalize(row["text"]),
        ref=lambda row: row["gold"]["ref"],
    )
    ids, raw = set(), set()
    summary = {}
    for split in SPLITS:
        rows = parts[split]
        for row in rows:
            if row["id"] in ids or row["text"] in raw:
                raise ValueError("Duplicate ID or text")
            ids.add(row["id"])
            raw.add(row["text"])
            if row["issue"] not in row["text"] or re.findall(
                r"#([0-9]{4})", row["text"]
            ) != ([row["gold"]["ref"]] if row["gold"]["ref"] else []):
                raise ValueError("Unaligned extraction target")
        summary[split] = dict(
            tickets=len(rows),
            families=len({r["family"] for r in rows}),
            sha256=hashlib.sha256(encode(rows)).hexdigest(),
        )
    for left, right in combinations(SPLITS, 2):
        for key, fn in checks.items():
            overlap = {fn(r) for r in parts[left]} & {fn(r) for r in parts[right]}
            if overlap - {None}:
                raise ValueError(f"{key} leak between {left} and {right}")
    return summary


def encode(rows):
    return "".join(compact(r) + "\n" for r in rows).encode()


def read(split):
    return [
        json.loads(line)
        for line in (ROOT / "data" / (split + ".jsonl"))
        .read_text(encoding="utf8")
        .splitlines()
    ]


def build():
    parts = generate()
    report = audit(parts)
    for split, rows in parts.items():
        (ROOT / "data" / (split + ".jsonl")).write_bytes(encode(rows))
    (ROOT / "data" / "manifest.json").write_bytes(
        (json.dumps(report, indent=2) + "\n").encode()
    )
    print(report)


if __name__ == "__main__":
    build()
