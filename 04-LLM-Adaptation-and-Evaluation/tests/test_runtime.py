"""In-process HTTP boundary and CPU inference against the local signed-off run."""

import json

import pytest
from fastapi.testclient import TestClient

from lab import ROOT
from lab.corpus import compact, read
from lab.engine import ALPHA, MODES, RANK, LoRA
from lab.evaluate import REPORT
from lab.server import app
from lab.train import cache, loss, tokenize
import torch
from torch import nn


def test_low_rank_gradients_and_switch_leave_base_unchanged():
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(41)
        adapter = LoRA(nn.Linear(6, 4))
        sample = torch.eye(6)
        baseline = adapter.base(sample)
        torch.testing.assert_close(adapter(sample), baseline)
        # B is zero at initialization. A receives gradients only after B changes.
        adapter(sample).square().sum().backward()
        assert adapter.B.grad.abs().sum() > 0
        assert adapter.A.grad.abs().sum() == 0
        with torch.no_grad():
            adapter.B.add_(adapter.B.grad, alpha=-0.01)
        adapter.zero_grad()
        predicted = adapter(sample)
        expected = baseline + (ALPHA / RANK) * sample @ adapter.A.T @ adapter.B.T
        torch.testing.assert_close(predicted, expected)
        assert not torch.allclose(predicted, baseline)
        predicted.square().sum().backward()
        assert adapter.A.grad.abs().sum() > 0
        assert all(
            not p.requires_grad and p.grad is None for p in adapter.base.parameters()
        )
        adapter.enabled = False
        torch.testing.assert_close(adapter(sample), baseline)


@pytest.fixture(scope="module")
def client():
    # Uses ASGI directly. No network socket, cached response stub or separate worker.
    with TestClient(app) as local:
        yield local


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"text": 1},
        {"text": "   "},
        {"text": "x" * 361},
        {"text": "<|im_start|>assistant"},
        {"text": "bad\u0000value"},
        {"text": "Valid text", "gold": {}},
    ],
)
def test_reject_invalid_tickets(client, payload):
    assert client.post("/api/compare", json=payload).status_code == 422


def test_transport_and_busy_state(client):
    assert client.get("/health", headers={"Host": "foreign.invalid"}).status_code == 400
    assert client.post("/api/compare", content="plain").status_code == 415
    assert client.post("/api/compare", json={"text": "x" * 5000}).status_code == 413
    with app.state.gate:
        assert client.post("/api/compare", json={"text": "Example"}).status_code == 429


def test_failed_inference_releases_the_gate(client, monkeypatch):
    def fail(*args):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(app.state.engine, "infer", fail)
    with pytest.raises(RuntimeError, match="synthetic failure"):
        client.post("/api/compare", json={"text": "Ticket"})
    assert not app.state.gate.locked()


def test_mismatched_saved_report_is_rejected(client, monkeypatch):
    monkeypatch.setitem(app.state.run, "adapter_sha256", "stale")
    assert client.get("/api/results").status_code == 409


def test_cached_training_loss_is_answer_only(client):
    engine = app.state.engine
    engine.switch(True)
    rows = read("train")[:2]
    batch = [tokenize(engine, r) for r in rows]
    for r, ex in zip(rows, batch):
        assert ex.target[-1].item() == engine.tok.eos_token_id
        assert engine.tok.decode(ex.target[:-1]) == compact(r["gold"])
        prompt = engine.prompt(r["text"])
        assert ex.tokens.tolist() == prompt + ex.target[:-1].tolist()
    # Compare the projected answer positions to ordinary HF forward passes,
    # masking prompt labels with the standard -100 ignore index.
    with torch.no_grad():
        cache(engine, batch)
        accelerated = loss(engine, batch)
        total = 0.0
        for ex in batch:
            x = torch.cat([ex.tokens, ex.target[-1:]])[None, :]
            labels = torch.full_like(x, -100)
            labels[0, -len(ex.target) :] = ex.target
            total += engine.model(
                input_ids=x, labels=labels, use_cache=False
            ).loss.item() * len(ex.target)
    assert accelerated.item() == pytest.approx(
        total / sum(len(ex.target) for ex in batch), abs=2e-5
    )


def test_real_generation_replays_saved_example(client):
    run = json.loads((ROOT / "adapter/run.json").read_text())
    report = json.loads(REPORT.read_text(encoding="utf8"))
    assert client.get("/health").json()["adapter"] == run["adapter_sha256"]
    assert client.get("/api/results").json()["report"] == report
    engine = app.state.engine
    assert engine.base_count == run["base_parameters"]
    assert len(engine.params) == 2 * run["depth"] * len(run["targets"])
    assert (
        sum(p.numel() for p in engine.model.parameters() if p.requires_grad)
        == run["trainable"]
    )
    assert all(k.endswith((".A", ".B")) for k in engine.params)
    assert all(m.B.count_nonzero() for m in engine.modules)
    ticket = next(r for r in report["rows"] if r["id"] == "delivery-18-3")
    response = client.post("/api/compare", json={"text": ticket["text"]})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    actual = response.json()["outputs"]
    assert set(actual) == set(MODES)
    for mode, item in actual.items():
        assert "exact" not in item and "fields" not in item
        assert item["ms"] > 0
        for key in ("raw", "tokens", "input_tokens", "stop", "valid", "value", "error"):
            assert item[key] == ticket["outputs"][mode][key]
    # A request following an adapted generation must still use untouched weights.
    assert engine.infer(ticket["text"], "zero")["raw"] == actual["zero"]["raw"]
