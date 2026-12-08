"""Audio normalization and field-noise cleanup with ffmpeg.

Every upload (m4a from phones, wav, mp3, ogg/opus from WhatsApp...) becomes 16 kHz mono
16-bit PCM WAV, which is what both the VAD and Whisper expect.

Cleanup chain (lightweight, CPU-only):
  highpass 80 Hz   — removes AC hum, wind rumble, handling noise
  lowpass 7.5 kHz  — speech band only
  afftdn           — FFT spectral denoiser for steady background noise (fans, AC units)
  dynaudnorm       — evens out a quiet elder voice vs. a loud grandchild close to the phone
A neural denoiser (e.g. DeepFilterNet) can replace this chain later behind the same function.
"""
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000
CLEAN_FILTERS = "highpass=f=80,lowpass=f=7500,afftdn=nf=-25,dynaudnorm=f=250:g=15"


class AudioError(RuntimeError):
    pass


def ffmpeg_path() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise AudioError("ffmpeg غير مثبت على الخادم")
    return exe


def to_clean_wav(src: Path, dst: Path, denoise: bool = True) -> None:
    cmd = [ffmpeg_path(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vn", "-ac", "1",
           "-ar", str(SAMPLE_RATE)]
    if denoise:
        cmd += ["-af", CLEAN_FILTERS]
    cmd += ["-c:a", "pcm_s16le", str(dst)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if proc.returncode != 0 or not dst.exists():
        raise AudioError(f"تعذّر قراءة الملف الصوتي: {proc.stderr.strip()[:300]}")


def read_wav(path: Path) -> np.ndarray:
    """Read 16-bit mono WAV into float32 in [-1, 1]."""
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise AudioError("expected 16-bit mono WAV")
        frames = w.readframes(w.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def write_wav(path: Path, audio: np.ndarray, sr: int = SAMPLE_RATE) -> None:
    pcm = np.clip(audio * 32768.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def to_mp3_bytes(wav_path: Path) -> bytes:
    """Compressed copy for streaming to the browser/phone."""
    proc = subprocess.run(
        [ffmpeg_path(), "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(wav_path), "-c:a", "libmp3lame",
         "-b:a", "64k", "-f", "mp3", "pipe:1"],
        capture_output=True, timeout=600,
    )
    if proc.returncode != 0:
        raise AudioError(proc.stderr.decode(errors="ignore")[:300])
    return proc.stdout


def to_stream_bytes(wav_path: Path) -> tuple[bytes, str]:
    """Return MP3 bytes when ffmpeg is installed, else uncompressed WAV bytes for serverless environments."""
    if shutil.which("ffmpeg"):
        return to_mp3_bytes(wav_path), "audio/mpeg"
    return wav_path.read_bytes(), "audio/wav"
