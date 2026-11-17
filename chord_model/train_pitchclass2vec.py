"""Train Pitchclass2vec-style whole-chord masked models.

Examples:
python chord_model/train_pitchclass2vec.py ^
  --data-dir chord_model/tokenize/output ^
  --artifacts-dir chord_model/artifacts ^
  --output-dir chord_model/artifacts/pitchclass2vec_transformer_v1 ^
  --model-type transformer

python chord_model/train_pitchclass2vec.py ^
  --data-dir chord_model/tokenize/output ^
  --artifacts-dir chord_model/artifacts ^
  --output-dir chord_model/artifacts/pitchclass2vec_bilstm_attention_v1 ^
  --model-type bilstm_attention
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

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
from chord_model.pitchclass2vec import Pitchclass2VecConfig, Pitchclass2VecMaskedModel


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--artifacts-dir", default="chord_model/artifacts")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--model-type", choices=["transformer", "bilstm_attention"], required=True)
    parser.add_argument("--seq-len", type=int, default=128)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument(
        "--epochs",
        type=int,
        default=0,
        help="Maximum epoch count. Use 0 to train until early stopping instead of a fixed epoch limit.",
    )
    parser.add_argument("--early-stopping-patience", type=int, default=3)
    parser.add_argument("--min-delta", type=float, default=1e-4)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--weight-decay", type=float, default=0.01)
    parser.add_argument("--mask-rate", type=float, default=0.15)
    parser.add_argument("--d-model", type=int, default=256)
    parser.add_argument("--n-heads", type=int, default=8)
    parser.add_argument("--n-layers", type=int, default=4)
    parser.add_argument("--lstm-layers", type=int, default=2)
    parser.add_argument("--dropout", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-train-batches", type=int, default=None)
    parser.add_argument("--max-val-batches", type=int, default=None)
    return parser.parse_args()


def load_vocab(artifacts_dir: Path) -> tuple[dict[str, int], dict[str, str]]:
    with open(artifacts_dir / "vocab.json", encoding="utf-8") as file:
        token_to_id = {str(key): int(value) for key, value in json.load(file).items()}
    if "<mask>" not in token_to_id:
        token_to_id["<mask>"] = len(token_to_id)
    id_to_token = {str(index): token for token, index in token_to_id.items()}
    return token_to_id, id_to_token


def build_pair_tables(token_to_id: dict[str, int], max_pairs: int = 12) -> tuple[np.ndarray, np.ndarray]:
    pair_ids = np.zeros((len(token_to_id), max_pairs), dtype=np.int64)
    pair_mask = np.zeros((len(token_to_id), max_pairs), dtype=np.bool_)

    for token, token_id in token_to_id.items():
        info = safe_parse_chord(token)
        if info is None:
            continue

        pitch_classes = [index for index, value in enumerate(info.pitch_vector) if value]
        for offset, pitch_pc in enumerate(pitch_classes[:max_pairs]):
            pair_ids[token_id, offset] = info.root_pc * 12 + pitch_pc
            pair_mask[token_id, offset] = True

    return pair_ids, pair_mask


class WholeChordPitchclass2VecDataset(Dataset):
    def __init__(
        self,
        x: np.ndarray,
        pair_ids_table: np.ndarray,
        pair_mask_table: np.ndarray,
        blocked_ids: set[int],
        pad_id: int,
        mask_id: int,
        mask_rate: float,
    ):
        self.x = x.astype(np.int64)
        self.pair_ids_table = pair_ids_table
        self.pair_mask_table = pair_mask_table
        self.blocked_ids = blocked_ids
        self.pad_id = pad_id
        self.mask_id = mask_id
        self.mask_rate = mask_rate
        self._blocked_array = np.asarray(sorted(blocked_ids), dtype=np.int64)

    def __len__(self) -> int:
        return len(self.x)

    def __getitem__(self, index: int) -> dict[str, torch.Tensor]:
        ids = self.x[index].copy()
        valid = ~np.isin(ids, self._blocked_array)
        valid_indices = np.flatnonzero(valid)
        labels = np.full_like(ids, -100)

        if len(valid_indices) > 0:
            chosen = valid_indices[np.random.random(len(valid_indices)) < self.mask_rate]
            if len(chosen) == 0:
                chosen = np.asarray([np.random.choice(valid_indices)])
            labels[chosen] = ids[chosen]
            ids[chosen] = self.mask_id

        attention_mask = (ids != self.pad_id).astype(np.int64)
        pair_ids = self.pair_ids_table[ids]
        pair_mask = self.pair_mask_table[ids]

        return {
            "input_ids": torch.tensor(ids, dtype=torch.long),
            "pair_ids": torch.tensor(pair_ids, dtype=torch.long),
            "pair_mask": torch.tensor(pair_mask, dtype=torch.bool),
            "attention_mask": torch.tensor(attention_mask, dtype=torch.long),
            "labels": torch.tensor(labels, dtype=torch.long),
        }


def write_log(output_dir: Path, event: dict[str, Any]) -> None:
    event = {"timestamp": datetime.now().isoformat(timespec="seconds"), **event}
    with open(output_dir / "operation_log.jsonl", "a", encoding="utf-8") as file:
        file.write(json.dumps(event, ensure_ascii=False) + "\n")


def _masked_metrics(label_logits, labels, blocked_ids: set[int], top_k: int = 10) -> dict[str, float]:
    active = labels != -100
    count = int(active.sum().item())
    if count == 0:
        return {"masked_positions": 0.0, "label_recall_at_10": 0.0, "label_mrr": 0.0}

    logits = label_logits.detach().clone()
    for blocked_id in blocked_ids:
        if 0 <= blocked_id < logits.shape[-1]:
            logits[..., blocked_id] = -float("inf")

    active_logits = logits[active]
    active_labels = labels[active]
    k = min(top_k, logits.shape[-1])
    top_ids = torch.topk(active_logits, k=k, dim=-1).indices
    hits = (top_ids == active_labels[:, None]).any(dim=-1).float().sum().item()

    target_scores = active_logits.gather(1, active_labels[:, None])
    ranks = (active_logits > target_scores).sum(dim=1).float() + 1.0
    reciprocal_rank = (1.0 / ranks).sum().item()

    return {
        "masked_positions": float(count),
        "label_recall_at_10": float(hits / count),
        "label_mrr": float(reciprocal_rank / count),
    }


def run_epoch(
    model,
    loader,
    optimizer,
    device,
    blocked_ids: set[int],
    max_batches: int | None,
    output_dir: Path,
    epoch: int,
) -> float:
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
            metrics = _masked_metrics(out["label_logits"], batch["labels"], blocked_ids)
            write_log(
                output_dir,
                {
                    "event": "train_step",
                    "epoch": epoch,
                    "step": step,
                    "loss": float(out["loss"].item()),
                    "masked_metrics": metrics,
                },
            )
    return total / max(steps, 1)


def evaluate(model, loader, device, blocked_ids: set[int], max_batches: int | None) -> dict[str, float]:
    model.eval()
    total_loss = 0.0
    steps = 0
    masked_positions = 0.0
    recall_weighted = 0.0
    mrr_weighted = 0.0

    with torch.no_grad():
        for step, batch in enumerate(loader):
            if max_batches is not None and step >= max_batches:
                break
            batch = {key: value.to(device) for key, value in batch.items()}
            out = model(**batch)
            total_loss += float(out["loss"].item())
            metrics = _masked_metrics(out["label_logits"], batch["labels"], blocked_ids)
            count = metrics["masked_positions"]
            masked_positions += count
            recall_weighted += metrics["label_recall_at_10"] * count
            mrr_weighted += metrics["label_mrr"] * count
            steps += 1

    return {
        "loss": total_loss / max(steps, 1),
        "label_loss": total_loss / max(steps, 1),
        "masked_positions": masked_positions,
        "label_recall_at_10": recall_weighted / max(masked_positions, 1.0),
        "label_mrr": mrr_weighted / max(masked_positions, 1.0),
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
    pair_ids_table, pair_mask_table = build_pair_tables(token_to_id, max_pairs=12)

    pad_id = token_to_id["<pad>"]
    start_id = token_to_id["<start>"]
    end_id = token_to_id["<end>"]
    unk_id = token_to_id["<unk>"]
    mask_id = token_to_id["<mask>"]
    blocked_ids = {pad_id, start_id, end_id, unk_id, mask_id}

    train_x = np.load(data_dir / "X_train.npy")
    val_x = np.load(data_dir / "X_val.npy")

    train_dataset = WholeChordPitchclass2VecDataset(
        train_x,
        pair_ids_table,
        pair_mask_table,
        blocked_ids,
        pad_id,
        mask_id,
        args.mask_rate,
    )
    val_dataset = WholeChordPitchclass2VecDataset(
        val_x,
        pair_ids_table,
        pair_mask_table,
        blocked_ids,
        pad_id,
        mask_id,
        args.mask_rate,
    )

    train_loader = DataLoader(train_dataset, batch_size=args.batch_size, shuffle=True)
    val_loader = DataLoader(val_dataset, batch_size=args.batch_size, shuffle=False)

    config = Pitchclass2VecConfig(
        vocab_size=len(token_to_id),
        pad_id=pad_id,
        start_id=start_id,
        end_id=end_id,
        unk_id=unk_id,
        mask_id=mask_id,
        seq_len=args.seq_len,
        d_model=args.d_model,
        max_pairs=12,
        model_type=args.model_type,
        n_heads=args.n_heads,
        n_layers=args.n_layers,
        lstm_layers=args.lstm_layers,
        dropout=args.dropout,
    )

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = Pitchclass2VecMaskedModel(config).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)

    with open(output_dir / "vocab.json", "w", encoding="utf-8") as file:
        json.dump(token_to_id, file, ensure_ascii=False)
    with open(output_dir / "vocab_decoder.json", "w", encoding="utf-8") as file:
        json.dump(id_to_token, file, ensure_ascii=False)
    np.save(output_dir / "pair_ids.npy", pair_ids_table)
    np.save(output_dir / "pair_mask.npy", pair_mask_table)
    with open(output_dir / "config.json", "w", encoding="utf-8") as file:
        json.dump(config.to_dict(), file, ensure_ascii=False, indent=2)

    write_log(
        output_dir,
        {
            "event": "run_start",
            "confirmed": {
                "masking": "whole_chord",
                "input_representation": "pitchclass2vec_root_x_absolute_pitch",
                "chord_time_step": "one_chord_is_one_sequence_step",
                "relative_interval_representation": "not_used",
                "component_token_split": "not_used",
                "masked_slot_original_root_pitch_visibility": "none",
                "outputs": ["chord_label_head"],
            },
            "inferred_settings": {
                "mask_rate": args.mask_rate,
                "pair_embedding_composition": "sum_over_root_x_absolute_pitch_pairs",
                "max_pairs": 12,
                "mask_representation": "zero_pair_mask_plus_learned_mask_state_embedding",
                "normal_chord_label_ids_used_as_input": False,
                "special_token_ids_used_only_for_start_end_unk_mask_pad_state": True,
                "optimizer": "AdamW",
                "lr": args.lr,
                "weight_decay": args.weight_decay,
                "d_model": args.d_model,
                "n_layers": args.n_layers,
                "n_heads": args.n_heads,
                "lstm_layers": args.lstm_layers,
                "dropout": args.dropout,
                "blocked_mask_ids": sorted(blocked_ids),
                "validation_label_metrics": ["label_recall_at_10", "label_mrr"],
                "epoch_stop_policy": "early_stopping_without_fixed_epoch_limit"
                if args.epochs <= 0
                else "fixed_epoch_cap_with_early_stopping",
                "epoch_cap": None if args.epochs <= 0 else args.epochs,
                "early_stopping_patience": args.early_stopping_patience,
                "early_stopping_min_delta": args.min_delta,
                "train_batches_per_epoch": "full_train_split" if args.max_train_batches is None else args.max_train_batches,
                "validation_batches_per_epoch": "full_validation_split" if args.max_val_batches is None else args.max_val_batches,
            },
            "seed": args.seed,
        },
    )

    best_val = float("inf")
    epochs_without_improvement = 0
    epoch = 0
    while args.epochs <= 0 or epoch < args.epochs:
        train_loss = run_epoch(model, train_loader, optimizer, device, blocked_ids, args.max_train_batches, output_dir, epoch)
        val_metrics = evaluate(model, val_loader, device, blocked_ids, args.max_val_batches)
        write_log(output_dir, {"event": "epoch_end", "epoch": epoch, "train_loss": train_loss, "validation": val_metrics})
        improvement = best_val - val_metrics["loss"]
        if improvement > args.min_delta:
            best_val = val_metrics["loss"]
            epochs_without_improvement = 0
            torch.save(model.state_dict(), output_dir / "best_model.pt")
            write_log(
                output_dir,
                {
                    "event": "best_model_saved",
                    "epoch": epoch,
                    "validation_loss": best_val,
                    "improvement": improvement if improvement != float("inf") else None,
                },
            )
        else:
            epochs_without_improvement += 1
            write_log(
                output_dir,
                {
                    "event": "no_validation_improvement",
                    "epoch": epoch,
                    "validation_loss": val_metrics["loss"],
                    "best_validation_loss": best_val,
                    "improvement": improvement,
                    "epochs_without_improvement": epochs_without_improvement,
                },
            )

        if args.early_stopping_patience > 0 and epochs_without_improvement >= args.early_stopping_patience:
            write_log(
                output_dir,
                {
                    "event": "early_stopping",
                    "epoch": epoch,
                    "best_validation_loss": best_val,
                    "epochs_without_improvement": epochs_without_improvement,
                    "patience": args.early_stopping_patience,
                    "min_delta": args.min_delta,
                },
            )
            break

        epoch += 1


if __name__ == "__main__":
    main()
