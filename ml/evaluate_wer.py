"""Word / character error rate on the held-out test speakers.

Run it on the base model first: that number replaces any guessed baseline in the pitch.

    python evaluate_wer.py --data data/splits --model large-v3-turbo            # baseline
    python evaluate_wer.py --data data/splits --model output/hasawi-ct2         # fine-tuned (CTranslate2 folder)
"""
import argparse
import json
from pathlib import Path

import jiwer
from faster_whisper import WhisperModel

from normalize import normalize


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--device", default="auto")
    ap.add_argument("--compute-type", default="int8")
    ap.add_argument("--report", type=Path)
    a = ap.parse_args()

    model = WhisperModel(a.model, device=a.device, compute_type=a.compute_type)
    rows = [json.loads(l) for l in (a.data / "test.jsonl").read_text("utf-8").splitlines() if l.strip()]
    refs, hyps, samples = [], [], []
    for r in rows:
        segs, _ = model.transcribe(r["audio"], language="ar", beam_size=5, vad_filter=False,
                                   condition_on_previous_text=False)
        hyp = " ".join(s.text for s in segs)
        refs.append(normalize(r["text"]))
        hyps.append(normalize(hyp))
        samples.append({"ref": r["text"], "hyp": hyp})
    wer = jiwer.wer(refs, hyps)
    cer = jiwer.cer(refs, hyps)
    print(f"{a.model}: WER {wer:.1%} · CER {cer:.1%} on {len(rows)} clips")
    if a.report:
        a.report.write_text(json.dumps({"model": a.model, "wer": wer, "cer": cer, "n": len(rows),
                                        "samples": samples[:50]}, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
