"""Hand-computed examples guard the scoring conventions independent of the model."""

import json

import pytest

from lab.metrics import assess, paired, parse, summarize


def gold(intent="billing", ref=None):
    return {"intent": intent, "priority": "normal", "ref": ref}


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "[]",
        '{"intent":"access","priority":"normal"}',
        '{"intent":"other","intent":"access","priority":"normal","ref":null}',
        "prefix " + json.dumps(gold()),
        json.dumps(gold()) + " extra",
        json.dumps({**gold(), "extra": "anything"}),
        json.dumps({**gold(), "priority": "medium"}),
        json.dumps(gold("Billing")),
        json.dumps(gold("unknown")),
        *(
            json.dumps(gold(ref=x))
            for x in [
                1234,
                True,
                "123",
                "12345",
                "1234\n",
                "１２３４",
                "null",
                ["1234"],
            ]
        ),
    ],
)
def test_invalid_output_gets_no_field_credit(raw):
    result = assess({"raw": raw}, gold())
    assert result["error"]
    assert result["value"] is None
    assert not result["valid"] and not result["exact"]
    assert result["fields"] == {"intent": False, "priority": False, "ref": False}


def test_key_order_whitespace_and_leading_zeros():
    raw = '  {"priority": "normal", "ref": "0071", "intent":"billing"}\n'
    assert parse(raw) == (gold(ref="0071"), None)
    assert assess({"raw": raw}, gold(ref="0071"))["exact"]
    assert assess({"raw": raw}, gold())["fields"] == {
        "intent": True,
        "priority": True,
        "ref": False,
    }
    assert "exact" not in assess({"raw": raw})


def test_invalid_is_distinct_from_abstention_and_misroute():
    cases = [
        (gold(ref="2233"), gold(ref="2233")),
        (gold(), gold("other")),
        (gold("other"), gold("other")),
        (gold("other"), gold()),
        (gold("other"), None),
    ]
    rows = []
    for elapsed, (target, prediction) in enumerate(cases, start=1):
        result = assess(
            {"raw": json.dumps(prediction), "ms": elapsed, "tokens": 3, "stop": "eos"},
            target,
        )
        rows.append({"gold": target, "outputs": {"arm": result}})
    score = summarize(rows, "arm")
    assert score["schema"] == 4 / 5 and score["exact"] == 2 / 5
    assert score["fields"] == {"intent": 2 / 5, "priority": 4 / 5, "ref": 4 / 5}
    assert score["classes"]["other"] == {
        "support": 3,
        "precision": 1 / 2,
        "recall": 1 / 3,
        "f1": 2 / 5,
    }
    assert score["confusion"]["other"]["invalid"] == 1
    assert score["ood_misroute"] == 1
    assert score["ood_recall"] == 1 / 3
    assert score["false_abstention"] == 1 / 2
    assert score["ref_present"] == 1 and score["ref_absent"] == 3 / 4
    assert score["macro_f1"] == pytest.approx((1 / 2 + 2 / 5) / 5)
    assert score["median_ms"] == 3 and score["p95_ms"] == 5


def test_resampling_keeps_correlated_variants_together():
    # Every family has two wins and two losses. Any sample of whole families
    # must give a point interval at zero, unlike independent ticket sampling.
    rows = [
        {
            "family": family,
            "outputs": {"lora": {"exact": i < 2}, "base": {"exact": i >= 2}},
        }
        for family in range(5)
        for i in range(4)
    ]
    report = paired(rows, "base", draws=60)
    assert report == {
        "delta": 0,
        "lo": 0,
        "hi": 0,
        "wins": 10,
        "losses": 10,
        "families": 5,
        "draws": 60,
    }
