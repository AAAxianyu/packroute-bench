"""Explicit scripts and offline-only MLX generation. Never download or silently change driver."""

import os
from importlib import metadata
from pathlib import Path
from time import monotonic

from .common import Fault, canonical, checksum, digest, load, require, safe

PARAMETERS = dict(temp=0.35, top_p=0.9)
BUDGET = dict(rounds=16, response=160, generated=2560, context=4096, soft_seconds=180)
MODEL = "mlx-community/Qwen3-4B-Instruct-2507-4bit"
REVISION = "50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b"
WEIGHT = "2a73c6c248601ab904e035548abd8e6abb65ea27dcb5f342fb0a8910eb44173f"
FILES = load(Path(__file__).with_name("model-files.json"))


class Script:
    def __init__(self, actions):
        require(type(actions) is list and 1 <= len(actions) <= 16, "provide an array of 1–16 actions")
        self.actions = actions
        self.identity = dict(kind="script", script_hash=digest(actions))

    def start(self, seed):
        pass

    def generate(self, workspace, events, remaining, tokens):
        if len(events) >= len(self.actions):
            return None
        action = self.actions[len(events)]
        raw = action if type(action) is str else canonical(action)
        return dict(
            request=workspace.request(events, remaining, tokens),
            recent=2,
            raw=raw[:2048],
            stop="length" if len(raw) > 2048 else "stop",
            prompt_tokens=0,
            generation_tokens=0,
        )


class LocalModel:
    def __init__(self, root):
        root = safe(root)
        require(root.is_dir(), "supply the local model directory", "environment")
        for name, sha in FILES.items():
            require(checksum(root / name) == sha, f"model file mismatch {name}", "environment")
        require(
            not any(
                p.suffix in {".py", ".bin"}
                or p.is_symlink()
                or (p.suffix == ".safetensors" and p.name not in FILES)
                for p in root.iterdir()
            ),
            "unexpected model executable, weights or link",
            "environment",
        )
        os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
        import mlx.core as mx
        import mlx_lm
        from mlx_lm.sample_utils import make_sampler

        versions = {
            k: metadata.version(k) for k in ("mlx", "mlx-lm", "transformers", "tokenizers", "mlx-metal")
        }
        require(versions["mlx-lm"] == "0.32.2", "install the locked MLX-LM version", "environment")
        self.identity = dict(
            kind="model",
            name=MODEL,
            revision=REVISION,
            weights=WEIGHT,
            files=digest(FILES),
            engine=versions,
            decoding=PARAMETERS,
        )
        self.mx = mx
        self.model, self.tokenizer = mlx_lm.load(str(root), trust_remote_code=False)
        self.stream = mlx_lm.stream_generate
        self.sampler = make_sampler(**PARAMETERS)
        from mlx_lm.models.cache import make_prompt_cache

        from .workspace import PROMPT

        self.cache = make_prompt_cache(self.model)
        self.make_cache = make_prompt_cache
        self.prefix = self.tokenizer.apply_chat_template(
            [{"role": "system", "content": PROMPT}], tokenize=True, add_generation_prompt=False
        )
        mx.eval(self.model(mx.array([self.prefix]), cache=self.cache))
        self.identity["public_prefix_tokens"] = len(self.prefix)

    def start(self, seed):
        self.mx.random.seed(seed)
        self.started = monotonic()

    def generate(self, workspace, events, remaining, tokens):
        limit = min(BUDGET["response"], tokens)
        for recent in (2, 1, 0):
            request = workspace.request(events, remaining, tokens, recent)
            ids = self.tokenizer.apply_chat_template(request, tokenize=True, add_generation_prompt=True)
            if len(ids) + limit <= BUDGET["context"]:
                break
        else:
            raise Fault("context budget exceeded", "environment")
        require(list(ids[: len(self.prefix)]) == list(self.prefix), "public prefix mismatch", "environment")
        cache = self.make_cache(self.model)
        for frozen, working in zip(self.cache, cache, strict=True):
            require(frozen.offset == len(self.prefix), "public cache modified", "environment")
            # Copy exact-length tensors, never write decoded suffixes into the public prefix.
            keys, values = frozen.keys_and_values()
            working.update_and_fetch(self.mx.array(keys), self.mx.array(values))
        text = []
        for item in self.stream(
            self.model,
            self.tokenizer,
            prompt=ids[len(self.prefix) :],
            sampler=self.sampler,
            max_tokens=limit,
            prompt_cache=cache,
        ):
            text.append(item.text)
            if monotonic() - self.started > BUDGET["soft_seconds"]:
                break
        return dict(
            request=request,
            recent=recent,
            raw="".join(text),
            stop=item.finish_reason or "timeout",
            prompt_tokens=int(item.prompt_tokens) + len(self.prefix),
            generation_tokens=int(item.generation_tokens),
        )
