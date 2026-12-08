"""Merge the LoRA adapter into Whisper and convert to CTranslate2 for faster-whisper serving.

    python merge_and_convert.py --adapter output/hasawi-lora/adapter --out output/hasawi-ct2

Then on the API server: WHISPER_MODEL=/path/to/output/hasawi-ct2
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import torch
from peft import PeftModel
from transformers import WhisperForConditionalGeneration, WhisperProcessor

BASE = "openai/whisper-large-v3-turbo"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--quantization", default="int8_float16")
    a = ap.parse_args()

    merged = a.out.parent / (a.out.name + "-hf")
    base = WhisperForConditionalGeneration.from_pretrained(BASE, torch_dtype=torch.float16)
    model = PeftModel.from_pretrained(base, str(a.adapter)).merge_and_unload()
    model.save_pretrained(merged)
    WhisperProcessor.from_pretrained(a.adapter).save_pretrained(merged)

    cmd = ["ct2-transformers-converter", "--model", str(merged), "--output_dir", str(a.out),
           "--copy_files", "tokenizer.json", "preprocessor_config.json", "--quantization", a.quantization, "--force"]
    if shutil.which(cmd[0]) is None:
        sys.exit("ct2-transformers-converter not found: pip install ctranslate2")
    subprocess.run(cmd, check=True)
    print(f"CTranslate2 model ready: {a.out}  (set WHISPER_MODEL to this path)")


if __name__ == "__main__":
    main()
