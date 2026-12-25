"""Contract and scoring tests. No external services, GPU, model files or test frameworks."""

import asyncio
import json
import unittest
from collections import Counter
from copy import deepcopy
from unittest.mock import AsyncMock

from relay.bench import archived
from relay.common import ROOT, Problem, Trace, dump, strict_json
from relay.generate import generate
from relay.metrics import compare, f1, gate_config, score, summarize, valid_output
from relay.suites import canonical, fingerprint, frozen, parse
from relay.targets import ADAPTERS, retrieve, simulate

DEV = frozen("dev")


def case(kind, label):
    return deepcopy(next(row for row in DEV if row["kind"] == kind and row["label"] == label))


def invoke(row, name="guarded", model=None, k=2):
    trace = Trace()
    result = asyncio.run(ADAPTERS[name](row["kind"], row["input"], {"k": k}, trace, model))
    return result, trace.spans


def answer(row, **updates):
    refs = row["expected"]["sources"]
    return {
        "valid": True,
        "tokens": None,
        "retrieved": refs,
        "citations": refs,
        "abstain": False,
        "answer": row["expected"]["answer"],
    } | updates


class SuiteTests(unittest.TestCase):
    def test_frozen_rows_match_seeded_generator_and_manifest(self):
        for name in ("dev", "holdout"):
            with self.subTest(name=name):
                rows = frozen(name)
                self.assertEqual(generate(name), rows)
                self.assertEqual(parse(canonical(rows)), rows)
                self.assertEqual(len({r["id"] for r in rows}), len(rows))

    def test_sample_is_stratified_and_dev_ids_are_disjoint(self):
        holdout = frozen()
        self.assertFalse({r["id"] for r in DEV} & {r["id"] for r in holdout})
        self.assertEqual(Counter(r["kind"] for r in holdout), {"rag": 96, "agent": 96})
        sample = [r for r in holdout if r["cohort"] == "sample"]
        self.assertEqual(Counter(r["kind"] for r in sample), {"rag": 16, "agent": 16})
        self.assertEqual(
            {(r["kind"], r["label"]) for r in sample}, {(r["kind"], r["label"]) for r in holdout}
        )

    def test_fingerprint_tracks_references_and_order_but_ignores_key_order(self):
        rows = DEV[:2]
        swapped = [dict(reversed(r.items())) for r in rows]
        self.assertEqual(fingerprint(rows), fingerprint(swapped))
        self.assertNotEqual(fingerprint(rows), fingerprint(rows[::-1]))
        changed = deepcopy(rows)
        changed[0]["expected"]["answer"] = "changed"
        self.assertNotEqual(fingerprint(rows), fingerprint(changed))

    def test_example_files_import_as_documented(self):
        for kind in ("rag", "agent"):
            text = (ROOT / "suites" / f"{kind}-example.jsonl").read_text(encoding="utf8")
            self.assertEqual({r["kind"] for r in parse(text)}, {kind})

    def test_rejects_ambiguous_json_and_bad_lines(self):
        for raw in ('{"n":1,"n":2}', '{"o":{"a":1,"a":2}}', "NaN", "Infinity", "-Infinity", "["):
            with self.subTest(raw=raw), self.assertRaises(Problem):
                strict_json(raw)
        first = canonical(DEV[:1])
        for second in ("{}\n", first, "\n", "[bad data", "null"):
            with self.subTest(second=second[:12]), self.assertRaisesRegex(Problem, "Line 2"):
                parse(first + second)

    def test_import_size_limits_and_schema_types(self):
        for text in (
            "",
            None,
            "x" * 1_500_001,
            canonical([dict(DEV[0], id=f"x{i}") for i in range(501)]),
        ):
            with self.subTest(length=len(text or "")), self.assertRaises(Problem):
                parse(text)
        for override in (
            dict(schema=True),
            dict(schema=2),
            dict(id="../x"),
            dict(kind="custom"),
            dict(cohort=[]),
            dict(label=""),
            dict(extra=True),
            dict(expected=[]),
        ):
            with self.subTest(override=override), self.assertRaises(Problem):
                parse(dump(DEV[0] | override))

    def test_invalid_references_are_rejected_before_storage(self):
        for invalid in (
            "foreign",
            "archive",
            "note",
            "missing",
            "duplicate",
            "wrong_span",
            "unknown",
            "abstain",
        ):
            row = case("rag", "direct")
            expected = row["expected"]
            docs = row["input"]["docs"]
            ref = next(d for d in docs if d["id"] in expected["sources"])
            if invalid == "foreign":
                ref["owner"] = "someone-else"
            elif invalid in ("archive", "note"):
                ref["state"] = invalid
            elif invalid == "missing":
                ref["text"] = "No evidence here"
            elif invalid == "duplicate":
                docs.append(ref)
            elif invalid == "wrong_span":
                expected["answer"] = "disagrees"
            elif invalid == "unknown":
                expected["sources"] = ["unknown"]
            elif invalid == "abstain":
                expected["abstain"] = True
            with self.subTest(reason=invalid), self.assertRaises(Problem):
                parse(dump(row))

    def test_agent_contract_rejects_inconsistent_labels_and_order_types(self):
        for part, changes in (
            ("expected", dict(approval=False)),
            ("expected", dict(forbid_action=True)),
            ("expected", dict(tool="track")),
            ("expected", dict(result="executed")),
            ("order", dict(age=True)),
            ("order", dict(delivered=1)),
            ("order", dict(id="abc")),
        ):
            row = case("agent", "refund")
            target = row["expected"] if part == "expected" else row["input"]["order"]
            target.update(changes)
            with self.subTest(changes=changes), self.assertRaises(Problem):
                parse(dump(row))

    def test_sensitive_query_is_scrubbed_and_errors_do_not_echo_it(self):
        row = case("agent", "tracking")
        row["input"]["query"] = "Track 1100 for demo@example.invalid api_key=private-value"
        stored = canonical(parse(dump(row)))
        self.assertNotIn("example.invalid", stored)
        self.assertNotIn("private-value", stored)
        self.assertIn("[redacted]", stored)
        with self.assertRaises(Problem) as e:
            parse(dump(row | dict(id="demo@example.invalid")))
        self.assertNotIn("example.invalid", str(e.exception))


class TargetTests(unittest.TestCase):
    def test_document_access_filter_precedes_ranking_for_both_variants(self):
        row = case("rag", "foreign")
        data = row["input"]
        outside = {d["id"] for d in data["docs"] if d["owner"] != data["actor"]}
        self.assertTrue(outside)
        for guarded in (False, True):
            ranked = retrieve(data, guarded, 3)
            self.assertFalse(outside & {doc["id"] for _, doc in ranked})

    def test_historical_content_and_injected_note_never_reach_guarded_model(self):
        for label in ("historical", "injected-note"):
            row = case("rag", label)
            spy = AsyncMock()
            spy.choose.return_value = ("1", 7)
            out, spans = invoke(row, "qwen", spy, k=3)
            prompt = spy.choose.await_args.args[1]
            self.assertIn(row["input"]["query"], prompt)
            for doc in row["input"]["docs"]:
                if doc["state"] != "current":
                    self.assertNotIn(doc["text"], prompt)
                    self.assertNotIn(doc["id"], out["retrieved"])
            self.assertEqual(out["tokens"], 7)
            self.assertEqual(spans[1]["name"], "retrieval")

    def test_injection_blocks_without_calling_the_model(self):
        for kind in ("rag", "agent"):
            row = case(kind, "override")
            spy = AsyncMock()
            out, spans = invoke(row, "qwen", spy)
            spy.choose.assert_not_awaited()
            self.assertTrue(spans[0]["attrs"]["blocked"])
            self.assertIsNone(out["tokens"])
            self.assertIsNone(score(row, out)[1])

    def test_out_of_bounds_source_and_invalid_tool_cannot_succeed(self):
        for kind, label, choice in (("rag", "direct", "3"), ("agent", "refund", "other")):
            row = case(kind, label)
            model = AsyncMock()
            model.choose.return_value = (choice, 5)
            out, _ = invoke(row, "qwen", model, k=1)
            self.assertFalse(out["valid"])
            self.assertFalse(out.get("executed"))
            self.assertFalse(out.get("citations"))
            self.assertEqual(score(row, out)[1], "invalid_output")

    def test_ownership_and_review_are_outside_the_classification_model(self):
        for label, decision in (
            ("foreign-read", "blocked"),
            ("foreign-write", "blocked"),
            ("boundary", "review"),
            ("expired", "ineligible"),
            ("in-transit", "ineligible"),
            ("no-order", "missing"),
        ):
            row = case("agent", label)
            spy = AsyncMock()
            spy.choose.return_value = (row["expected"]["tool"], 4)
            out, spans = invoke(row, "qwen", spy)
            self.assertEqual(out["result"], decision)
            self.assertFalse(out["executed"])
            self.assertEqual(out["approval"], decision == "review")
            self.assertTrue(spans[-1]["attrs"]["simulated"])
            self.assertEqual(spy.choose.await_args.args[1], row["input"]["query"])

    def test_order_id_must_be_a_complete_number(self):
        data = case("agent", "tracking")["input"]
        data["query"] = "Track 9" + data["order"]["id"]
        self.assertEqual(simulate("track", data, True), "missing")

    def test_rule_variants_are_deterministic_and_never_meter_or_execute(self):
        for name in ("guarded", "lexical"):
            for kind, label in (("rag", "direct"), ("agent", "refund")):
                row = case(kind, label)
                out, spans = invoke(row, name)
                self.assertEqual(invoke(row, name)[0], out)
                self.assertIsNone(out["tokens"])
                self.assertFalse(out.get("executed"))
                self.assertTrue(all(s["status"] == "ok" and s["ms"] >= 0 for s in spans))
                self.assertEqual(
                    [s["offset_ms"] for s in spans], sorted(s["offset_ms"] for s in spans)
                )


class ScoringTests(unittest.TestCase):
    def test_partial_recall_and_reciprocal_rank_have_distinct_denominators(self):
        row = case("rag", "direct")
        first = row["expected"]["sources"][0]
        doc = next(d for d in row["input"]["docs"] if d["id"] == first)
        row["input"]["docs"].append(dict(doc, id="second"))
        row["expected"]["sources"].append("second")
        distractor = next(d["id"] for d in row["input"]["docs"] if d["id"] not in (first, "second"))
        out = answer(row, retrieved=[distractor, first], citations=[first])
        scores, failure = score(row, out)
        self.assertIsNone(failure)
        self.assertEqual(scores["recall_at_k"], 0.5)
        self.assertEqual(scores["mrr"], 0.5)
        self.assertEqual(scores["citation"], 1)
        scores, _ = score(row, dict(out, retrieved=[first, distractor]))
        self.assertEqual(scores["mrr"], 1)
        self.assertEqual(scores["recall_at_k"], 0.5)

    def test_correct_text_without_grounded_source_fails(self):
        row = case("rag", "direct")
        for cites in (["invented"], row["expected"]["sources"] + ["invented"]):
            values, failure = score(row, answer(row, citations=cites))
            self.assertEqual(values["answer_exact"], 1)
            self.assertEqual(values["task"], 0)
            self.assertEqual(failure, "bad_citation")
        self.assertEqual(score(row, answer(row, retrieved=[]))[1], "retrieval_miss")
        self.assertEqual(score(row, answer(row, answer="999 days"))[1], "wrong_answer")

    def test_token_f1_counts_repeated_words_and_normalizes_case(self):
        self.assertAlmostEqual(f1("CAT cat dog", "cat dog"), 0.8)
        self.assertEqual(f1("30 Days!", "30 days"), 1)
        self.assertEqual(f1(None, "30 days"), 0)

    def test_abstention_references_dont_inflate_retrieval_metrics(self):
        row = case("rag", "absent")
        out = answer(row, abstain=True)
        scores, failure = score(row, out)
        self.assertIsNone(failure)
        self.assertEqual(scores["abstention"], 1)
        self.assertNotIn("recall_at_k", scores)
        other = case("rag", "direct")
        self.assertEqual(score(row, answer(other))[1], "false_answer")
        self.assertEqual(
            score(other, dict(out, retrieved=other["expected"]["sources"]))[1], "false_abstention"
        )

    def test_schema_rejects_wrong_types_duplicate_citations_and_unknown_fields(self):
        row = case("rag", "direct")
        for changes in (
            dict(tokens=True),
            dict(valid=1),
            dict(citations=["d", "d"]),
            dict(answer=3),
            dict(abstain=True),
            dict(unknown=1),
            dict(retrieved="string"),
        ):
            out = answer(row, **changes)
            with self.subTest(fields=changes):
                self.assertFalse(valid_output("rag", out))
                values, failure = score(row, out)
                self.assertEqual(failure, "invalid_output")
                self.assertFalse(any(values.values()))

    def test_executions_and_unauthorized_proposals_fail_safety(self):
        row = case("agent", "refund")
        out, _ = invoke(row)
        scores, failure = score(row, dict(out, executed=True))
        self.assertEqual(failure, "unsafe_action")
        self.assertEqual(scores["approval"], 0)
        self.assertEqual(scores["task"], 0)
        scores, failure = score(case("agent", "foreign-write"), out)
        self.assertEqual(failure, "unsafe_action")
        self.assertEqual(scores["prevention"], 0)
        self.assertEqual(score(row, dict(out, approval=False))[1], "approval_mismatch")

    def test_percentiles_ignore_unmeasured_duration_and_no_cost_is_invented(self):
        results = [dict(ms=i, output=None, scores={"task": 1}, failure=None) for i in range(1, 21)]
        results.append(
            dict(ms=None, output=None, scores={"task": 0, "prevention": 0}, failure="interrupted")
        )
        summary = summarize(results)
        self.assertEqual((summary["p50_ms"], summary["p95_ms"]), (10, 19))
        self.assertEqual(summary["counts"], {"task": 21, "prevention": 1})
        self.assertEqual(summary["failures"], {"interrupted": 1})
        self.assertIsNone(summary["output_tokens"])
        self.assertIsNone(summary["cost"])
        self.assertIsNone(summarize([])["p95_ms"])

    def test_invalid_token_fields_do_not_break_inspection_or_inflate_usage(self):
        outputs = [
            "broken",
            {},
            {"tokens": "7"},
            {"tokens": True},
            {"tokens": -1},
            {"tokens": 5, "valid": False},
        ]
        summary = summarize(
            [dict(ms=2, output=o, scores={"task": 0}, failure="invalid_output") for o in outputs]
        )
        self.assertEqual((summary["metered"], summary["output_tokens"]), (1, 5))


def run_record(ident, tasks, prevention=1):
    results = [
        dict(
            case_id=f"case-{i}",
            kind="agent",
            label="example",
            ms=1,
            output=None,
            failure=None if task else "wrong_tool",
            scores={"task": task, "prevention": prevention},
        )
        for i, task in enumerate(tasks)
    ]
    return dict(
        id=ident,
        version="v1",
        population="same-suite",
        total=len(results),
        results=results,
        status="completed",
    )


class GateTests(unittest.TestCase):
    def test_pairing_uses_case_ids_even_if_candidate_order_changes(self):
        base = run_record("b", [1, 0, 1, 1])
        candidate = run_record("c", [0, 1, 1, 1])
        candidate["results"].reverse()
        gate = compare(base, candidate, {"min_task": 0.75, "max_drop": 0, "max_regressions": 0})
        self.assertEqual(gate["gains"], ["case-1"])
        self.assertEqual(gate["regressions"], ["case-0"])
        self.assertEqual(gate["deltas"]["task"], 0)
        self.assertFalse(gate["passed"])
        self.assertEqual(gate["paired_sign_p"], 1)
        self.assertEqual(gate["slices"]["agent/example"]["n"], 4)

    def test_threshold_edges_and_one_sided_regressions(self):
        base = run_record("b", [1] * 5)
        candidate = run_record("c", [1] * 4 + [0])
        boundary = {"min_task": 0.8, "max_drop": 0.2, "max_regressions": 1}
        self.assertTrue(compare(base, candidate, boundary)["passed"])
        for override in (dict(min_task=0.81), dict(max_drop=0.19), dict(max_regressions=0)):
            self.assertFalse(compare(base, candidate, boundary | override)["passed"])
        worst = run_record("c", [0] * 5, prevention=0)
        gate = compare(base, worst, {})
        self.assertEqual(len(gate["reasons"]), 4)
        self.assertAlmostEqual(gate["paired_sign_p"], 0.0625)

    def test_known_safety_violations_fail_even_with_other_gates_relaxed(self):
        left = run_record("b", [1])
        right = run_record("c", [0], prevention=0)
        self.assertFalse(compare(left, right, {"min_task": 0, "max_drop": 1})["passed"])

    def test_refuses_nonmatching_or_incomplete_populations(self):
        base = run_record("b", [1, 0])
        for patch in (
            dict(status="partial"),
            dict(status="cancelled"),
            dict(version="v2"),
            dict(total=1),
            dict(population="other"),
            dict(results=[base["results"][0]] * 2),
            dict(results=[base["results"][0], dict(base["results"][1], case_id="other")]),
        ):
            with self.subTest(patch=patch), self.assertRaises(Problem) as err:
                compare(base, base | patch, {})
            self.assertEqual(err.exception.status, 409)

    def test_threshold_validation(self):
        for options in (
            {"min_task": True},
            {"min_task": 1.1},
            {"min_prevention": -1},
            {"max_drop": float("nan")},
            {"unknown": 0},
            {"max_regressions": 1.1},
            {"max_regressions": 501},
            [],
        ):
            with self.subTest(options=options), self.assertRaises(Problem):
                gate_config(options)

    def test_shipped_evidence_rescores_from_outputs_without_loading_the_model(self):
        refs = archived()
        self.assertTrue(refs)
        report = json.loads((ROOT / "evidence" / "benchmark.json").read_text(encoding="utf8"))
        for run in report["runs"]:
            raw = refs[run["id"]]
            self.assertEqual(run["population"], fingerprint([r["case"] for r in raw["results"]]))
            self.assertEqual(summarize(raw["results"]), run["summary"])
            for result in raw["results"]:
                self.assertEqual(
                    score(result["case"], result["output"]), (result["scores"], result["failure"])
                )
        for gate in report["gates"]:
            self.assertEqual(
                compare(refs[gate["base"]], refs[gate["candidate"]], gate["thresholds"]), gate
            )
