"""ALLaM (humain-ai/ALLaM-7B-Instruct-preview) chat backends.

LLM_BACKEND:
  auto         -> "openai" when LLM_BASE_URL is set, else "transformers" when torch+transformers
                  are installed, else "off"
  openai       -> any OpenAI-compatible /chat/completions endpoint (vLLM, TGI, a gateway...)
  transformers -> load ALLaM in this process with Hugging Face Transformers (GPU if available;
                  4-bit on GPUs with < 16 GB so it fits a 6-8 GB card)
  off          -> no language model; understanding falls back to rules + lexicon

`chat()` never raises: it returns None on any failure so the pipeline keeps going.
"""
from __future__ import annotations

import importlib.util
import logging
import os
import threading
from functools import lru_cache

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)

# Transformers 5 otherwise downloads and runs compiled kernels from the Hub at inference time.
# Keep inference to the local model files only (works offline, nothing fetched at run time).
os.environ.setdefault("USE_HUB_KERNELS", "NO")

_load_lock = threading.Lock()
_generate_lock = threading.Lock()  # one generation at a time on a single GPU
_local: tuple | None = None  # (tokenizer, model) once loaded
_load_error: str | None = None


def _installed(*mods: str) -> bool:
    return all(importlib.util.find_spec(m) is not None for m in mods)


@lru_cache
def resolve_backend() -> str:
    s = get_settings()
    b = s.llm_backend.strip().lower()
    if b == "auto":
        if s.llm_base_url:
            return "openai"
        return "transformers" if _installed("torch", "transformers") else "off"
    if b not in {"openai", "transformers", "off"}:
        raise ValueError(f"LLM_BACKEND must be auto|openai|transformers|off, got {s.llm_backend!r}")
    return b


def status() -> dict:
    backend = resolve_backend()
    out = {"backend": backend, "model": get_settings().llm_model if backend != "off" else None}
    if backend == "transformers":
        out["loaded"] = _local is not None
        if _load_error:
            out["error"] = _load_error
    return out


# --- OpenAI-compatible endpoint ---------------------------------------------------------------

def _chat_openai(messages: list[dict], max_tokens: int) -> str:
    s = get_settings()
    headers = {"Authorization": f"Bearer {s.llm_api_key}"} if s.llm_api_key else {}
    body = {"model": s.llm_model, "temperature": 0.1, "max_tokens": max_tokens, "messages": messages}
    r = httpx.post(s.llm_base_url.rstrip("/") + "/chat/completions", json=body, headers=headers,
                   timeout=s.llm_timeout_seconds)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


# --- In-process Transformers ------------------------------------------------------------------

def _load_local():
    global _local, _load_error
    if _local is not None:
        return _local
    with _load_lock:
        if _local is not None:
            return _local
        if _load_error:
            raise RuntimeError(_load_error)
        try:
            _local = _build_local()
        except Exception as e:  # noqa: BLE001 — remember the failure, don't retry every story
            _load_error = f"{type(e).__name__}: {e}"
            raise
        return _local


def _build_local():
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    s = get_settings()
    device = s.llm_device.strip().lower()
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"

    quant = s.llm_quantization.strip().lower()
    if quant == "auto":
        quant = "none"
        if device == "cuda" and _installed("bitsandbytes"):
            vram_gb = torch.cuda.get_device_properties(0).total_memory / 1024**3
            if vram_gb < 16:  # 7B in bf16 needs ~15 GB
                quant = "4bit"

    kwargs: dict = {}
    if quant in {"4bit", "8bit"}:
        from transformers import BitsAndBytesConfig

        if quant == "4bit":
            # GTX 16xx / RTX 20xx (compute < 8.0) have no fast bf16: compute in fp16 there.
            major = torch.cuda.get_device_capability(0)[0] if device == "cuda" else 0
            kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
                bnb_4bit_compute_dtype=torch.bfloat16 if major >= 8 else torch.float16)
        else:
            kwargs["quantization_config"] = BitsAndBytesConfig(load_in_8bit=True)
        kwargs["device_map"] = "auto"
    elif quant == "none":
        if device == "cuda":
            kwargs["dtype"] = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
            kwargs["device_map"] = "auto"
        else:
            kwargs["dtype"] = torch.bfloat16
    else:
        raise ValueError(f"LLM_QUANTIZATION must be auto|none|4bit|8bit, got {s.llm_quantization!r}")

    log.info("Loading %s on %s (quantization=%s)...", s.llm_model, device, quant)
    tokenizer = AutoTokenizer.from_pretrained(s.llm_model)
    model = AutoModelForCausalLM.from_pretrained(s.llm_model, **kwargs)
    if "device_map" not in kwargs:
        model.to(device)
    model.eval()
    log.info("%s loaded", s.llm_model)
    return tokenizer, model


def _apply_template(tokenizer, messages: list[dict]):
    kw = dict(add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt")
    try:
        return tokenizer.apply_chat_template(messages, **kw)
    except Exception:  # noqa: BLE001 — template without a system role: fold it into the first user turn
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        rest = [dict(m) for m in messages if m["role"] != "system"]
        if system and rest:
            rest[0]["content"] = f"{system}\n\n{rest[0]['content']}"
        return tokenizer.apply_chat_template(rest, **kw)


def _chat_transformers(messages: list[dict], max_tokens: int) -> str:
    import torch

    tokenizer, model = _load_local()
    inputs = _apply_template(tokenizer, messages).to(model.device)
    with _generate_lock, torch.inference_mode():
        outputs = model.generate(**inputs, max_new_tokens=max_tokens, do_sample=False,
                                 repetition_penalty=1.05,
                                 pad_token_id=tokenizer.pad_token_id or tokenizer.eos_token_id)
    return tokenizer.decode(outputs[0][inputs["input_ids"].shape[-1]:], skip_special_tokens=True)


# --- Public -----------------------------------------------------------------------------------

def chat(messages: list[dict], max_tokens: int | None = None) -> str | None:
    """Send a chat to ALLaM and return the reply text, or None if unavailable/failed."""
    backend = resolve_backend()
    if backend == "off":
        return None
    max_tokens = max_tokens or get_settings().llm_max_new_tokens
    try:
        if backend == "openai":
            return _chat_openai(messages, max_tokens)
        return _chat_transformers(messages, max_tokens)
    except Exception as e:  # noqa: BLE001 — the pipeline must survive an LLM outage
        log.warning("LLM (%s) failed: %s", backend, e)
        return None
