"""Train the whole-chord masked Pitch-only model.

This model intentionally ignores chord labels as input. Chord labels are used
only offline to convert the existing tokenized dataset into 12-dimensional
pitch-class vectors.

Example:
python chord_model/train_masked_pitch_only.py ^
  --data-dir chord_model/tokenize/output ^
  --artifacts-dir chord_model/artifacts ^
  --output-dir chord_model/artifacts/masked_pitch_only_v1
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

try:
    import torch
    from torch.utils.data import DataLoader, Dataset
except Exception as exc:  # pragma: no cover
    raise SystemExit("PyTorch is required. Install requirements.txt first.") from exc

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from chord_model.chord_features import safe_parse_chord
from chord_model.masked_pitch_only import (
    MaskedPitchOnlyConfig,
    PitchOnlyMaskedTransformer,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--artifacts-dir", default="chord_model/artifacts")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--seq-len", type=int, default=128)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--weight-decay", type=float, default=0.01)
    parser.add_argument("--mask-rate", type=float, default=0.15)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-train-batches", type=int, default=None)
    parser.add_argument("--max-val-batches", type=int, default=None)
    parser.add_argument("--patience", type=int, default=None)
    parser.add_argument("--min-delta", type=float, default=1e-4)
    parser.add_argument("--min-epochs", type=int, default=0)
    return parser.parse_args()


def load_vocab(artifacts_dir: Path) -> tuple[dict[str, int], dict[str, str]]:
    with open(artifacts_dir / "vocab.json", encoding="utf-8") as file:
        token_to_id = {str(key): int(value) for key, value in json.load(file).items()}
    id_to_token = {str(index): token for token, index in token_to_id.items()}
    return token_to_id, id_to_token


def build_pitch_table(token_to_id: dict[str, int]) -> np.ndarray:
    table = np.zeros((len(token_to_id), 12), dtype=np.float32)
    for token, token_id in token_to_id.items():
        info = safe_parse_chord(token)
        if info is not None:
            table[token_id] = np.asarray(info.pitch_vector, dtype=np.float32)
    return table


class WholeChordPitchMaskDataset(Dataset):
    def __init__(
        self,
        x: np.ndarray,
        pitch_table: np.ndarray,
        blocked_ids: set[int],
        pad_id: int,
        mask_rate: float,
        deterministic_seed: int | None = None,
    ):
        self.x = x.astype(np.int64)
        self.pitch_table = pitch_table
        self.blocked_ids = blocked_ids
        self.pad_id = pad_id
        self.mask_rate = mask_rate
        self.deterministic_seed = deterministic_seed

    def __len__(self) -> int:
        return len(self.x)

    def __getitem__(self, index: int) -> dict[str, torch.Tensor]:
        ids = self.x[index].copy()
        valid = ~np.isin(ids, list(self.blocked_ids))
        valid_indices = np.flatnonzero(valid)
        loss_mask = np.zeros_like(ids, dtype=np.bool_)

        if len(valid_indices) > 0:
            rng = (
                np.random.default_rng(self.deterministic_seed + index)
                if self.deterministic_seed is not None
                else None
            )
            random_values = rng.random(len(valid_indices)) if rng is not None else np.random.random(len(valid_indices))
            chosen = valid_indices[random_values < self.mask_rate]
            if len(chosen) == 0:
                chosen = np.asarray([rng.choice(valid_indices) if rng is not None else np.random.choice(valid_indices)])
            loss_mask[chosen] = True

        pitch_inputs = self.pitch_table[ids].copy()
        pitch_labels = pitch_inputs.copy()
        pitch_inputs[loss_mask] = 0.0
        attention_mask = (ids != self.pad_id).astype(np.int64)

        return {
            "pitch_inputs": torch.tensor(pitch_inputs, dtype=torch.float32),
            "attention_mask": torch.tensor(attention_mask, dtype=torch.long),
            "pitch_labels": torch.tensor(pitch_labels, dtype=torch.float32),
            "loss_mask": torch.tensor(loss_mask, dtype=torch.bool),
        }


def write_log(output_dir: Path, event: dict) -> None:
    event = {"timestamp": datetime.now().isoformat(timespec="seconds"), **event}
    with open(output_dir / "operation_log.jsonl", "a", encoding="utf-8") as file:
        file.write(json.dumps(event, ensure_ascii=False) + "\n")


def run_epoch(model, loader, optimizer, device, max_batches: int | None, output_dir: Path, epoch: int) -> float:
    model.train()
    total = 0.0
    steps = 0
    for step, batch in enumerate(loader):
        if max_batches is not None and step >= max_batches:
            break
        batch = {key: value.to(device) for key, value in batch.items()}
        optimizer.zero_grad()
        out = model(**batch)
        out["loss"].backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        total += float(out["loss"].item())
        steps += 1
        if step % 100 == 0:
            write_log(output_dir, {"event": "train_step", "epoch": epoch, "step": step, "loss": float(out["loss"].item())})
    return total / max(steps, 1)


def evaluate(model, loader, device, max_batches: int | None) -> dict[str, float]:
    model.eval()
    total_loss = 0.0
    total_pitch_loss = 0.0
    steps = 0
    with torch.no_grad():
        for step, batch in enumerate(loader):
            if max_batches is not None and step >= max_batches:
                break
            batch = {key: value.to(device) for key, value in batch.items()}
            out = model(**batch)
            total_loss += float(out["loss"].item())
            total_pitch_loss += float(out["pitch_loss"].item()) if out["pitch_loss"] is not None else 0.0
            steps += 1
    return {
        "loss": total_loss / max(steps, 1),
        "pitch_loss": total_pitch_loss / max(steps, 1),
    }


def main() -> None:
    args = parse_args()
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)

    data_dir = Path(args.data_dir)
    artifacts_dir = Path(args.artifacts_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    token_to_id, id_to_token = load_vocab(artifacts_dir)
    pitch_table = build_pitch_table(token_to_id)

    pad_id = token_to_id["<pad>"]
    blocked_ids = {
        token_to_id[token]
        for token in ("<pad>", "<start>", "<end>", "<unk>")
        if token in token_to_id
    }

    train_x = np.load(data_dir / "X_train.npy")
    val_x = np.load(data_dir / "X_val.npy")

    train_dataset = WholeChordPitchMaskDataset(train_x, pitch_table, blocked_ids, pad_id, args.mask_rate)
    val_dataset = WholeChordPitchMaskDataset(
        val_x,
        pitch_table,
        blocked_ids,
        pad_id,
        args.mask_rate,
        deterministic_seed=args.seed + 1_000_003,
    )

    train_loader = DataLoader(train_dataset, batch_size=args.batch_size, shuffle=True)
    val_loader = DataLoader(val_dataset, batch_size=args.batch_size, shuffle=False)

    config = MaskedPitchOnlyConfig(seq_len=args.seq_len)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = PitchOnlyMaskedTransformer(config).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)

    with open(output_dir / "vocab.json", "w", encoding="utf-8") as file:
        json.dump(token_to_id, file, ensure_ascii=False)
    with open(output_dir / "vocab_decoder.json", "w", encoding="utf-8") as file:
        json.dump(id_to_token, file, ensure_ascii=False)
    np.save(output_dir / "pitch_table.npy", pitch_table)
    with open(output_dir / "config.json", "w", encoding="utf-8") as file:
        json.dump(config.to_dict(), file, ensure_ascii=False, indent=2)

    write_log(
        output_dir,
        {
            "event": "run_start",
            "confirmed": {
                "masking": "whole_chord",
                "input": "pitch_only",
                "outputs": ["pitch_head"],
                "label_usage": "labels_used_only_to_build_pitch_vectors_and_candidate_names",
            },
            "inferred_settings": {
                "mask_rate": args.mask_rate,
                "optimizer": "AdamW",
                "lr": args.lr,
                "weight_decay": args.weight_decay,
                "blocked_mask_ids": sorted(blocked_ids),
                "mask_representation": "all_zero_pitch_vector_with_attention_1",
                "early_stopping": {
                    "patience": args.patience,
                    "min_delta": args.min_delta,
                    "min_epochs": args.min_epochs,
                    "metric": "validation.loss",
                },
                "validation_masking": {
                    "deterministic": True,
                    "seed": args.seed + 1_000_003,
                    "reason": "stable convergence and overfitting checks",
                },
            },
            "seed": args.seed,
        },
    )

    best_val = float("inf")
    early_stop_best = float("inf")
    best_epoch = None
    epochs_without_improvement = 0
    stop_reason = "max_epochs_reached"
    last_epoch = -1
    for epoch in range(args.epochs):
        last_epoch = epoch
        train_loss = run_epoch(model, train_loader, optimizer, device, args.max_train_batches, output_dir, epoch)
        val_metrics = evaluate(model, val_loader, device, args.max_val_batches)
        write_log(output_dir, {"event": "epoch_end", "epoch": epoch, "train_loss": train_loss, "validation": val_metrics})
        val_loss = val_metrics["loss"]
        if val_loss < best_val:
            best_val = val_loss
            best_epoch = epoch
            torch.save(model.state_dict(), output_dir / "best_model.pt")
            write_log(output_dir, {"event": "best_model_saved", "epoch": epoch, "validation_loss": best_val})
        if val_loss < early_stop_best - args.min_delta:
            early_stop_best = val_loss
            epochs_without_improvement = 0
        else:
            epochs_without_improvement += 1
            write_log(
                output_dir,
                {
                    "event": "no_significant_validation_improvement",
                    "epoch": epoch,
                    "validation_loss": val_loss,
                    "early_stop_best": early_stop_best,
                    "epochs_without_improvement": epochs_without_improvement,
                    "min_delta": args.min_delta,
                },
            )
        if (
            args.patience is not None
            and epoch + 1 >= args.min_epochs
            and epochs_without_improvement >= args.patience
        ):
            stop_reason = "early_stopping_patience_reached"
            write_log(
                output_dir,
                {
                    "event": "early_stopping",
                    "epoch": epoch,
                    "best_epoch": best_epoch,
                    "best_validation_loss": best_val,
                    "patience": args.patience,
                    "min_delta": args.min_delta,
                },
            )
            break

    write_log(
        output_dir,
        {
            "event": "run_end",
            "stop_reason": stop_reason,
            "last_epoch": last_epoch,
            "best_epoch": best_epoch,
            "best_validation_loss": best_val,
        },
    )


if __name__ == "__main__":
    main()
