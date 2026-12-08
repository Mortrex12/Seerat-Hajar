"""Turn exported clips into train / test splits for Whisper fine-tuning.

Input: a folder produced by `python -m app.cli export-dataset OUT_DIR` (manifest.jsonl + clips/),
optionally merged with external corpora in the same format (e.g. licensed Gulf-Arabic speech).

The split is by SPEAKER: no narrator appears in both train and test. Otherwise the test score
measures memorised voices, not generalisation to the next grandfather the app meets.

    python prepare_dataset.py data/export --out data/splits --test-share 0.15
"""
import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from normalize import normalize


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sources", nargs="+", type=Path, help="folders with manifest.jsonl")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--test-share", type=float, default=0.15)
    ap.add_argument("--min-dur", type=float, default=1.0)
    ap.add_argument("--max-dur", type=float, default=30.0)
    ap.add_argument("--seed", type=int, default=13)
    a = ap.parse_args()

    by_speaker: dict[str, list[dict]] = defaultdict(list)
    dropped = 0
    for src in a.sources:
        for line in (src / "manifest.jsonl").read_text("utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if not (a.min_dur <= row["duration"] <= a.max_dur) or not normalize(row["text"]):
                dropped += 1
                continue
            row["audio"] = str((src / row["audio"]).resolve())
            by_speaker[f"{src.name}:{row['speaker']}"].append(row)

    speakers = sorted(by_speaker)
    random.Random(a.seed).shuffle(speakers)
    total = sum(len(v) for v in by_speaker.values())
    test, n = [], 0
    for sp in speakers:
        if n >= total * a.test_share:
            break
        test.append(sp)
        n += len(by_speaker[sp])
    test_set = set(test)

    a.out.mkdir(parents=True, exist_ok=True)
    hours = {"train": 0.0, "test": 0.0}
    for split in ("train", "test"):
        with open(a.out / f"{split}.jsonl", "w", encoding="utf-8") as f:
            for sp in speakers:
                if (sp in test_set) == (split == "test"):
                    for row in by_speaker[sp]:
                        f.write(json.dumps(row, ensure_ascii=False) + "\n")
                        hours[split] += row["duration"] / 3600
    print(f"speakers: {len(speakers)} ({len(test)} held out) · clips dropped: {dropped}")
    print(f"train {hours['train']:.2f} h · test {hours['test']:.2f} h -> {a.out}")


if __name__ == "__main__":
    main()
