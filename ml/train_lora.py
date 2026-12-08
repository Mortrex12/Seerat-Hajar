"""LoRA fine-tuning of Whisper large-v3-turbo on Hasawi elderly speech.

    python train_lora.py --data data/splits --out output/hasawi-lora

LoRA rank 32 / alpha 64 on the attention and MLP projections of encoder and decoder.
Fits a 24 GB GPU in fp16 with batch 8 + gradient checkpointing; on smaller GPUs lower
--batch and raise --grad-accum. Evaluate with evaluate_wer.py, then merge_and_convert.py.
"""
import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from peft import LoraConfig, get_peft_model
from transformers import (Seq2SeqTrainer, Seq2SeqTrainingArguments, WhisperForConditionalGeneration,
                          WhisperProcessor)

from normalize import normalize

BASE = "openai/whisper-large-v3-turbo"
SR = 16000


class ClipDataset(torch.utils.data.Dataset):
    def __init__(self, path: Path, processor: WhisperProcessor):
        self.rows = [json.loads(l) for l in path.read_text("utf-8").splitlines() if l.strip()]
        self.p = processor

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        row = self.rows[i]
        audio, sr = sf.read(row["audio"], dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if sr != SR:  # clips from the export are already 16 kHz; external corpora may not be
            idx = np.linspace(0, len(audio) - 1, int(len(audio) * SR / sr))
            audio = np.interp(idx, np.arange(len(audio)), audio).astype(np.float32)
        feats = self.p.feature_extractor(audio, sampling_rate=SR).input_features[0]
        # train on lightly normalized text (no diacritics/punctuation), dialect spelling kept
        labels = self.p.tokenizer(normalize(row["text"])).input_ids
        return {"input_features": feats, "labels": labels}


@dataclass
class Collator:
    processor: WhisperProcessor
    decoder_start: int

    def __call__(self, batch):
        feats = self.processor.feature_extractor.pad([{"input_features": b["input_features"]} for b in batch],
                                                     return_tensors="pt")
        labels = self.processor.tokenizer.pad([{"input_ids": b["labels"]} for b in batch], return_tensors="pt")
        ids = labels["input_ids"].masked_fill(labels.attention_mask.ne(1), -100)
        if (ids[:, 0] == self.decoder_start).all():
            ids = ids[:, 1:]
        feats["labels"] = ids
        return feats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--epochs", type=float, default=5)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--grad-accum", type=int, default=2)
    ap.add_argument("--rank", type=int, default=32)
    ap.add_argument("--alpha", type=int, default=64)
    a = ap.parse_args()

    processor = WhisperProcessor.from_pretrained(BASE, language="arabic", task="transcribe")
    model = WhisperForConditionalGeneration.from_pretrained(BASE, torch_dtype=torch.float32)
    model.generation_config.language = "arabic"
    model.generation_config.task = "transcribe"
    model.generation_config.forced_decoder_ids = None
    model.config.use_cache = False

    lora = LoraConfig(r=a.rank, lora_alpha=a.alpha, lora_dropout=0.05, bias="none",
                      target_modules=["q_proj", "k_proj", "v_proj", "out_proj", "fc1", "fc2"])
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    train = ClipDataset(a.data / "train.jsonl", processor)
    test = ClipDataset(a.data / "test.jsonl", processor)
    args = Seq2SeqTrainingArguments(
        output_dir=str(a.out), per_device_train_batch_size=a.batch, per_device_eval_batch_size=a.batch,
        gradient_accumulation_steps=a.grad_accum, learning_rate=a.lr, warmup_ratio=0.05,
        num_train_epochs=a.epochs, fp16=torch.cuda.is_available(), gradient_checkpointing=True,
        eval_strategy="epoch", save_strategy="epoch", save_total_limit=2, logging_steps=20,
        load_best_model_at_end=True, metric_for_best_model="eval_loss", greater_is_better=False,
        remove_unused_columns=False, label_names=["labels"], report_to="none",
    )
    trainer = Seq2SeqTrainer(model=model, args=args, train_dataset=train, eval_dataset=test,
                             data_collator=Collator(processor, model.config.decoder_start_token_id))
    trainer.train()
    model.save_pretrained(a.out / "adapter")
    processor.save_pretrained(a.out / "adapter")
    print(f"LoRA adapter saved to {a.out / 'adapter'}")


if __name__ == "__main__":
    main()
