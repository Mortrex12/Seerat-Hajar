"""Speech recognition backends.

faster_whisper — Whisper large-v3-turbo via CTranslate2. After LoRA fine-tuning on Hasawi
                 speech (see ml/), point WHISPER_MODEL at the merged+converted model folder.
mock           — no model; returns placeholder text. Used in tests and when faster-whisper
                 is not installed. Recordings processed this way are labelled "mock" in the UI.
"""
from __future__ import annotations

import logging
import os
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path

import numpy as np

from ..config import get_settings
from .vad import SR, Region

log = logging.getLogger(__name__)

# Phrases Whisper is known to invent on Arabic silence/noise (subtitle-credit artefacts).
HALLUCINATIONS = [
    "نانسي قنقر", "اشتركوا في القناة", "اشترك في القناة", "شكرا للمشاهدة", "شكراً للمشاهدة",
    "ترجمة نانسي", "لا تنسوا الاشتراك", "سبحان الله وبحمده",
]


@dataclass
class SegmentText:
    start: float
    end: float
    text: str
    avg_logprob: float | None = None


def _clean(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    for h in HALLUCINATIONS:
        if h in text:
            return ""
    # collapse a phrase repeated 3+ times (looping hallucination)
    text = re.sub(r"(\b.{4,40}?\b)(?:\s*\1){2,}", r"\1", text)
    return text


class MockASR:
    name = "mock"

    def transcribe(self, audio: np.ndarray, chunks: list[Region]) -> list[SegmentText]:
        demo = get_settings().mock_asr_text
        out = []
        for i, c in enumerate(chunks):
            text = demo if (demo and i == 0) else f"[مقطع {i + 1}: تفريغ تجريبي — نموذج التعرف الصوتي غير مفعّل]"
            out.append(SegmentText(c.start, c.end, text, None))
        return out


def _expose_cuda_dlls() -> None:
    """Windows: CTranslate2 loads cuBLAS/cuDNN (cublas64_12.dll, cudnn64_9.dll) by name at run time.
    A CUDA build of torch (installed for ALLaM) already ships them in torch/lib: put that on the
    DLL search path instead of requiring a separate CUDA toolkit install."""
    if sys.platform != "win32":
        return
    spec = find_spec("torch")
    if not spec or not spec.origin:
        return
    lib = Path(spec.origin).parent / "lib"
    if (lib / "cublas64_12.dll").exists():
        os.add_dll_directory(str(lib))
        if str(lib) not in os.environ.get("PATH", ""):
            os.environ["PATH"] = str(lib) + os.pathsep + os.environ.get("PATH", "")


# ALLaM-7B in 4-bit takes ~4.5 GB of VRAM and Whisper large-v3-turbo another ~1.5 GB with its
# workspace: on smaller cards (e.g. a 6 GB GTX 1660 Ti) loading both makes ALLaM fail.
_MIN_VRAM_GB_FOR_BOTH = 12


def _gpu_reserved_for_llm() -> bool:
    """True when ALLaM runs in this process on a GPU too small to share with Whisper."""
    from . import llm

    if llm.resolve_backend() != "transformers" or get_settings().llm_device.strip().lower() == "cpu":
        return False
    try:
        import torch

        if not torch.cuda.is_available():
            return False
        return torch.cuda.get_device_properties(0).total_memory / 1024**3 < _MIN_VRAM_GB_FOR_BOTH
    except Exception:  # noqa: BLE001
        return False


class FasterWhisperASR:
    def __init__(self, model: str, device: str, compute_type: str):
        _expose_cuda_dlls()
        from faster_whisper import WhisperModel

        if device == "auto":
            try:
                import ctranslate2

                device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            except Exception:  # noqa: BLE001
                device = "cpu"
            if device == "cuda" and _gpu_reserved_for_llm():
                log.info("Whisper on CPU: the GPU is too small to also hold ALLaM (set WHISPER_DEVICE=cuda to force)")
                device = "cpu"
        self.name = f"faster-whisper:{model}"
        try:
            self.model = WhisperModel(model, device=device, compute_type=compute_type)
        except Exception as e:  # noqa: BLE001  (e.g. CUDA libs missing on the host)
            if device == "cpu":
                raise
            log.warning("Whisper on %s failed (%s); falling back to CPU", device, e)
            self.model = WhisperModel(model, device="cpu", compute_type="int8")
        self.prompt = self._vocab_prompt()

    @staticmethod
    def _vocab_prompt() -> str:
        """Bias decoding toward local place names and vocabulary (initial_prompt, < 224 tokens)."""
        from .gazetteer import gazetteer

        g = gazetteer()
        words = [p["name_ar"] for p in g.places[:14]] + [t["term"] for t in g.terms[:16]]
        return "حكاية من الأحساء: " + "، ".join(words) + "."

    def transcribe(self, audio: np.ndarray, chunks: list[Region]) -> list[SegmentText]:
        out: list[SegmentText] = []
        for c in chunks:
            piece = audio[int(c.start * SR): int(c.end * SR)]
            if piece.size < SR * 0.3:
                continue
            segs, _info = self.model.transcribe(
                piece, language="ar", task="transcribe", beam_size=5, vad_filter=False,
                condition_on_previous_text=False,  # stops errors from snowballing across chunks
                initial_prompt=self.prompt, no_speech_threshold=0.6, compression_ratio_threshold=2.2,
                log_prob_threshold=-1.0, temperature=[0.0, 0.2, 0.4],
            )
            texts, lps = [], []
            for s in segs:
                if s.no_speech_prob > 0.7 and s.avg_logprob < -0.8:
                    continue
                texts.append(s.text)
                lps.append(s.avg_logprob)
            text = _clean(" ".join(texts))
            if text:
                out.append(SegmentText(c.start, c.end, text, float(np.mean(lps)) if lps else None))
        return out


@lru_cache(maxsize=1)
def get_asr():
    s = get_settings()
    backend = s.asr_backend
    if backend == "auto":
        backend = "faster_whisper" if find_spec("faster_whisper") else "mock"
    if backend == "faster_whisper":
        return FasterWhisperASR(s.whisper_model, s.whisper_device, s.whisper_compute_type)
    return MockASR()
