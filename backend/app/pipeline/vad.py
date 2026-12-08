"""Voice activity detection and chunking.

Elders speak with long pauses, breathing and trembling voices. Feeding long silences to
Whisper is the main cause of hallucinated text, so we:
  1. find speech regions with Silero VAD (ONNX, no torch), falling back to an energy VAD;
  2. drop silence/breath-only regions;
  3. pack speech regions into chunks of at most `max_seconds` (Whisper's 30 s window),
     cutting only at pauses.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)
SR = 16000
FRAME = 512  # 32 ms at 16 kHz
CONTEXT = 64


@dataclass
class Region:
    start: float  # seconds
    end: float

    @property
    def dur(self) -> float:
        return self.end - self.start


def _silero_model_path() -> Path | None:
    spec = find_spec("silero_vad")
    if spec is None or not spec.submodule_search_locations:
        return None
    p = Path(list(spec.submodule_search_locations)[0]) / "data" / "silero_vad_16k_sequence.onnx"
    return p if p.exists() else None


@lru_cache(maxsize=1)
def _silero_session():
    path = _silero_model_path()
    if path is None:
        return None
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.inter_op_num_threads = 1
    opts.intra_op_num_threads = 2
    return ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])


def silero_probs(audio: np.ndarray) -> np.ndarray | None:
    """Per-frame (32 ms) speech probabilities, or None if the model is unavailable."""
    sess = _silero_session()
    if sess is None:
        return None
    n = (audio.size + FRAME - 1) // FRAME
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    frames = np.zeros((n, FRAME), dtype=np.float32)
    frames.reshape(-1)[: audio.size] = audio
    ctx = np.zeros((n, CONTEXT), dtype=np.float32)
    if n > 1:
        ctx[1:] = frames[:-1, -CONTEXT:]
    blocks = np.concatenate((ctx, frames), axis=1)
    h = np.zeros((1, 1, 128), dtype=np.float32)
    c = np.zeros((1, 1, 128), dtype=np.float32)
    out = []
    for i in range(0, n, 512):
        probs, h, c = sess.run(["speech_probs", "hn", "cn"], {"input": blocks[i: i + 512], "h": h, "c": c})
        out.append(np.asarray(probs).reshape(-1))
    return np.concatenate(out)


def energy_probs(audio: np.ndarray) -> np.ndarray:
    """Fallback: frame RMS mapped to a pseudo-probability relative to the noise floor."""
    n = audio.size // FRAME
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    rms = np.sqrt(np.mean(audio[: n * FRAME].reshape(n, FRAME) ** 2, axis=1) + 1e-10)
    db = 20 * np.log10(rms)
    floor = np.percentile(db, 15)
    return np.clip((db - floor - 6) / 12, 0, 1).astype(np.float32)


def probs_to_regions(probs: np.ndarray, threshold: float = 0.5, min_speech_s: float = 0.25,
                     min_silence_s: float = 0.4, pad_s: float = 0.15, total_s: float | None = None) -> list[Region]:
    fs = FRAME / SR
    neg = max(threshold - 0.15, 0.01)
    regions: list[Region] = []
    in_speech, start, silence_run = False, 0, 0
    for i, p in enumerate(probs):
        if not in_speech:
            if p >= threshold:
                in_speech, start, silence_run = True, i, 0
        else:
            if p < neg:
                silence_run += 1
                if silence_run * fs >= min_silence_s:
                    end = i - silence_run + 1
                    if (end - start) * fs >= min_speech_s:
                        regions.append(Region(start * fs, end * fs))
                    in_speech = False
            else:
                silence_run = 0
    if in_speech and (len(probs) - start) * fs >= min_speech_s:
        regions.append(Region(start * fs, len(probs) * fs))
    limit = total_s if total_s is not None else len(probs) * fs
    padded = [Region(max(0.0, r.start - pad_s), min(limit, r.end + pad_s)) for r in regions]
    merged: list[Region] = []
    for r in padded:
        if merged and r.start <= merged[-1].end:
            merged[-1].end = max(merged[-1].end, r.end)
        else:
            merged.append(r)
    return merged


def pack_chunks(regions: list[Region], max_seconds: float = 28.0, max_gap: float = 2.5) -> list[Region]:
    """Join neighbouring speech regions into chunks <= max_seconds; split overlong regions."""
    chunks: list[Region] = []
    for r in regions:
        # split a single very long region (rare: a continuous monologue without a pause)
        pieces = []
        s = r.start
        while r.end - s > max_seconds:
            pieces.append(Region(s, s + max_seconds))
            s += max_seconds
        pieces.append(Region(s, r.end))
        for p in pieces:
            if chunks and p.end - chunks[-1].start <= max_seconds and p.start - chunks[-1].end <= max_gap:
                chunks[-1].end = p.end
            else:
                chunks.append(Region(p.start, p.end))
    return chunks


def detect(audio: np.ndarray, threshold: float = 0.5, max_seconds: float = 28.0) -> tuple[list[Region], str]:
    total = audio.size / SR
    probs = silero_probs(audio)
    method = "silero"
    if probs is None:
        log.warning("Silero VAD model not found — using energy VAD")
        probs, method = energy_probs(audio), "energy"
    regions = probs_to_regions(probs, threshold=threshold, total_s=total)
    return pack_chunks(regions, max_seconds=max_seconds), method
