"""One frozen decoder, switchable additive LoRA updates, identical decoding for all arms."""

import hashlib
import json
import math
import time

import torch
from safetensors.torch import load_file
from torch import nn
from transformers import AutoModelForCausalLM, AutoTokenizer

from . import ROOT
from .corpus import compact, read

MODEL = "HuggingFaceTB/SmolLM2-135M-Instruct"
REVISION = "12fd25f77366fa6b3b4b768ec3050bf629380bac"
WEIGHTS = ROOT / "models" / "model.safetensors"
ADAPTER = ROOT / "adapter" / "relay.safetensors"
RANK, ALPHA, DEPTH = 8, 16, 12
TARGETS = ("self_attn.q_proj", "self_attn.v_proj", "self_attn.o_proj", "mlp.down_proj")
MODES = ("zero", "few", "lora")
THREADS, CAP = 3, 36
INSTRUCTION = (
    'Classify the ticket. Return only JSON with keys "intent" (billing, delivery, access, returns or other), '
    '"priority" (urgent if time-sensitive, else normal), "ref" (four digits after # as a string, else null).'
)
DEMO_IDS = ("access-02-1", "returns-04-2")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class LoRA(nn.Module):
    """W x + (alpha / rank) B A x. Train A and B only."""

    def __init__(self, linear):
        super().__init__()
        self.base = linear.requires_grad_(False)
        self.A = nn.Parameter(torch.empty(RANK, linear.in_features))
        self.B = nn.Parameter(torch.zeros(linear.out_features, RANK))
        nn.init.kaiming_uniform_(self.A, a=math.sqrt(5))
        self.enabled = True

    def forward(self, x):
        result = self.base(x)
        if self.enabled:
            result = result + nn.functional.linear(
                nn.functional.linear(x, self.A), self.B
            ) * (ALPHA / RANK)
        return result


class Engine:
    def __init__(self, training=False):
        torch.set_num_threads(THREADS)
        self.tok = AutoTokenizer.from_pretrained(
            ROOT / "models", local_files_only=True, trust_remote_code=False
        )
        self.model = AutoModelForCausalLM.from_pretrained(
            ROOT / "models",
            dtype=torch.float32,
            attn_implementation="sdpa",
            local_files_only=True,
            use_safetensors=True,
            trust_remote_code=False,
        )
        self.model.requires_grad_(False).eval()
        self.base_count = sum(p.numel() for p in self.model.parameters())
        self.modules = []
        for layer in self.model.model.layers[-DEPTH:]:
            for target in TARGETS:
                parent, name = target.split(".")
                block = getattr(layer, parent)
                update = LoRA(getattr(block, name))
                setattr(block, name, update)
                self.modules.append(update)
        self.params = {
            n: p for n, p in self.model.named_parameters() if p.requires_grad
        }
        self.examples = [
            next(r for r in read("train") if r["id"] == key) for key in DEMO_IDS
        ]
        if not training:
            if (
                sha(ADAPTER)
                != json.loads((ROOT / "adapter" / "run.json").read_text())[
                    "adapter_sha256"
                ]
            ):
                raise ValueError("Adapter and training record do not match")
            state = load_file(ADAPTER)
            if set(state) != set(self.params):
                raise ValueError("Unexpected adapter keys")
            with torch.no_grad():
                for name, p in self.params.items():
                    p.copy_(state[name])
        self.model.eval()

    def switch(self, on):
        for m in self.modules:
            m.enabled = on

    def prompt(self, text, few=False):
        messages = [dict(role="system", content=INSTRUCTION)]
        if few:
            for row in self.examples:
                messages.extend(
                    [
                        dict(role="user", content=row["text"]),
                        dict(role="assistant", content=compact(row["gold"])),
                    ]
                )
        messages.append(dict(role="user", content=text))
        return self.tok.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True
        )

    @torch.inference_mode()
    def infer(self, text, mode):
        if mode not in MODES:
            raise ValueError("Unknown arm")
        start = time.perf_counter()
        self.switch(mode == "lora")
        ids = self.prompt(text, mode == "few")
        x = torch.tensor([ids])
        output = self.model.generate(
            input_ids=x,
            attention_mask=torch.ones_like(x),
            max_new_tokens=CAP,
            do_sample=False,
            temperature=None,
            top_p=None,
            top_k=None,
            use_cache=True,
            pad_token_id=self.tok.eos_token_id,
            eos_token_id=self.tok.eos_token_id,
        )
        tokens = output[0, len(ids) :].tolist()
        stopped = tokens[-1] == self.tok.eos_token_id
        raw = self.tok.decode(
            tokens[:-1] if stopped else tokens, skip_special_tokens=False
        )
        return dict(
            raw=raw,
            ms=round(1000 * (time.perf_counter() - start), 2),
            tokens=len(tokens),
            input_tokens=len(ids),
            stop="eos" if stopped else "limit",
        )
