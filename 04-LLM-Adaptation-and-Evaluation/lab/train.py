"""Bounded CPU training. Reuse frozen lower-layer states across epochs."""

import json
import math
import random
import time
from dataclasses import dataclass

import torch
from safetensors.torch import save_file
from torch.nn import functional as F
from torch.nn.utils.rnn import pad_sequence

from . import ROOT
from .corpus import SEED, compact, read
from .engine import (
    ADAPTER,
    ALPHA,
    DEPTH,
    MODEL,
    RANK,
    REVISION,
    TARGETS,
    THREADS,
    WEIGHTS,
    Engine,
    sha,
)

BATCH, EPOCHS, MAX_LEN = 4, 4, 128
LR = 0.0015


@dataclass
class Example:
    tokens: torch.Tensor
    target: torch.Tensor
    prefix: torch.Tensor | None = None


def tokenize(engine, row):
    prompt = engine.prompt(row["text"])
    answer = engine.tok.encode(compact(row["gold"]), add_special_tokens=False) + [
        engine.tok.eos_token_id
    ]
    # Every answer token is predicted from the previous position, including the first and EOS.
    tokens = prompt + answer[:-1]
    if len(tokens) > MAX_LEN:
        raise ValueError("Refusing to truncate a target")
    return Example(torch.tensor(tokens), torch.tensor(answer))


def batches(rows):
    for start in range(0, len(rows), BATCH):
        yield rows[start : start + BATCH]


def segment(decoder, hidden, layers):
    """All sequences are right-padded. SDPA's causal mask excludes every trailing pad."""
    positions = torch.arange(hidden.size(1))
    position_ids = positions.unsqueeze(0)
    rotary = decoder.rotary_emb(hidden, position_ids)
    for layer in layers:
        hidden = layer(
            hidden,
            position_ids=position_ids,
            position_embeddings=rotary,
            attention_mask=None,
            cache_position=positions,
            use_cache=False,
        )
    return hidden


@torch.no_grad()
def cache(engine, rows):
    decoder = engine.model.model
    for i, batch in enumerate(batches(rows)):
        x = pad_sequence(
            [ex.tokens for ex in batch],
            batch_first=True,
            padding_value=engine.tok.eos_token_id,
        )
        prefix = segment(decoder, decoder.embed_tokens(x), decoder.layers[:-DEPTH])
        for ex, v in zip(batch, prefix):
            ex.prefix = v[: len(ex.tokens)].clone()
        if i == 0:
            out = decoder.norm(segment(decoder, prefix, decoder.layers[-DEPTH:]))
            expected = decoder(input_ids=x, use_cache=False).last_hidden_state
            print(
                "max split vs full decoder absolute difference",
                (out - expected).abs().max().item(),
                flush=True,
            )
            torch.testing.assert_close(out, expected, rtol=1e-4, atol=0.0002)
            single = decoder(
                input_ids=batch[0].tokens[None, :], use_cache=False
            ).last_hidden_state
            torch.testing.assert_close(
                out[0, : len(batch[0].tokens)], single[0], rtol=1e-3, atol=0.001
            )
        if i % 20 == 0:
            print("cached", i + 1, "batches of", len(rows) // BATCH, flush=True)


def loss(engine, batch):
    decoder = engine.model.model
    x = pad_sequence([ex.prefix for ex in batch], batch_first=True)
    h = segment(decoder, x, decoder.layers[-DEPTH:])
    answer_states = torch.cat(
        [v[len(e.tokens) - len(e.target) : len(e.tokens)] for e, v in zip(batch, h)]
    )
    logits = engine.model.lm_head(decoder.norm(answer_states))
    labels = torch.cat([ex.target for ex in batch])
    return F.cross_entropy(logits, labels)


@torch.no_grad()
def validate(engine, rows):
    total = 0.0
    for batch in batches(rows):
        total += loss(engine, batch).item() * sum(len(e.target) for e in batch)
    return total / sum(len(e.target) for e in rows)


def train():
    started = time.perf_counter()
    torch.manual_seed(SEED)
    rng = random.Random(SEED)
    engine = Engine(training=True)
    train_rows, validation = (
        [tokenize(engine, r) for r in read(split)] for split in ("train", "validation")
    )
    print(
        "training sizes",
        len(train_rows),
        len(validation),
        "trainable",
        sum(p.numel() for p in engine.params.values()),
        flush=True,
    )
    # The test split is never opened by this command.
    for rows in (train_rows, validation):
        cache(engine, rows)
    initial = validate(engine, validation)
    print("initial validation NLL", initial, flush=True)
    opt = torch.optim.AdamW(engine.params.values(), lr=LR, weight_decay=0.01)
    steps = EPOCHS * math.ceil(len(train_rows) / BATCH)
    best = float("inf")
    curve = []
    history = []
    ADAPTER.parent.mkdir(exist_ok=True)
    step = 0
    for epoch in range(1, EPOCHS + 1):
        rng.shuffle(train_rows)
        for batch in batches(train_rows):
            step += 1
            lr = (
                LR
                * min(step / 10, 1)
                * (0.55 + 0.45 * math.cos(math.pi * step / steps))
            )
            opt.param_groups[0]["lr"] = lr
            opt.zero_grad(set_to_none=True)
            nll = loss(engine, batch)
            nll.backward()
            norm = torch.nn.utils.clip_grad_norm_(
                list(engine.params.values()), 1.0, error_if_nonfinite=True
            )
            opt.step()
            curve.append(dict(step=step, loss=nll.item(), lr=lr, grad_norm=norm.item()))
            if step % 10 == 0 or step == 1:
                print(
                    "step",
                    step,
                    "nll",
                    round(nll.item(), 4),
                    "seconds",
                    round(time.perf_counter() - started, 1),
                    flush=True,
                )
        val = validate(engine, validation)
        history.append(dict(epoch=epoch, step=step, loss=val))
        print("epoch", epoch, "validation", val, flush=True)
        if val < best:
            best = val
            selected = epoch
            state = {name: p.detach().clone() for name, p in engine.params.items()}
    if not any(v.count_nonzero().item() for k, v in state.items() if k.endswith(".B")):
        raise RuntimeError("Training did not change adapter")
    temp = ADAPTER.with_suffix(".part")
    save_file(
        state,
        temp,
        metadata={"base": MODEL, "revision": REVISION, "license": "Apache-2.0"},
    )
    temp.replace(ADAPTER)
    result = dict(
        model=MODEL,
        revision=REVISION,
        base_sha256=sha(WEIGHTS),
        adapter_sha256=sha(ADAPTER),
        base_bytes=WEIGHTS.stat().st_size,
        adapter_bytes=ADAPTER.stat().st_size,
        base_parameters=engine.base_count,
        trainable=sum(p.numel() for p in engine.params.values()),
        seed=SEED,
        threads=THREADS,
        torch=str(torch.__version__),
        rank=RANK,
        alpha=ALPHA,
        depth=DEPTH,
        targets=TARGETS,
        batch=BATCH,
        max_length=MAX_LEN,
        observed_length=max(len(r.tokens) for r in train_rows),
        lr=LR,
        training_sha256=sha(ROOT / "data/train.jsonl"),
        validation_sha256=sha(ROOT / "data/validation.jsonl"),
        epochs=EPOCHS,
        steps=steps,
        initial_nll=initial,
        validation=history,
        curve=curve,
        best_epoch=selected,
        seconds=round(time.perf_counter() - started, 2),
    )
    (ADAPTER.parent / "run.json").write_bytes(
        (json.dumps(result, indent=2) + "\n").encode()
    )
    print("selected", selected, "seconds", result["seconds"], flush=True)


if __name__ == "__main__":
    train()
