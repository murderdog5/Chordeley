"""Train a full-data bidirectional context baseline without deep-learning deps.

This is not the final neural Label+Pitch model. It is a serious, reproducible
fallback baseline trained on the full train split:

- forward_counts[prev_chord, target_chord]
- backward_counts[next_chord, target_chord]
- unigram target counts

It supports masked replacement scoring from left and right neighbors and gives
us a real validation/test baseline even when Torch cannot be installed.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import numpy as np


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="chord_model/tokenize/output")
    parser.add_argument("--artifacts-dir", default="chord_model/artifacts")
    parser.add_argument("--output", default="chord_model/artifacts/context_baseline.npz")
    parser.add_argument("--alpha", type=float, default=0.1)
    return parser.parse_args()


def load_vocab(artifacts_dir: Path) -> dict[str, int]:
    with open(artifacts_dir / "vocab.json", encoding="utf-8") as file:
        return json.load(file)


def add_pairs(matrix: np.ndarray, left: np.ndarray, right: np.ndarray, vocab_size: int) -> None:
    flat = left.astype(np.int64) * vocab_size + right.astype(np.int64)
    counts = np.bincount(flat, minlength=vocab_size * vocab_size)
    matrix += counts.reshape(vocab_size, vocab_size).astype(matrix.dtype, copy=False)


def train_counts(x: np.ndarray, token_to_id: dict[str, int]) -> dict[str, np.ndarray]:
    vocab_size = len(token_to_id)
    pad_id = token_to_id["<pad>"]
    start_id = token_to_id["<start>"]
    end_id = token_to_id["<end>"]
    unk_id = token_to_id["<unk>"]
    blocked = np.zeros(vocab_size, dtype=bool)
    blocked[[pad_id, start_id, end_id, unk_id]] = True

    forward = np.zeros((vocab_size, vocab_size), dtype=np.uint32)
    backward = np.zeros((vocab_size, vocab_size), dtype=np.uint32)
    unigram = np.zeros(vocab_size, dtype=np.uint64)

    valid_targets = ~blocked[x]
    unigram += np.bincount(x[valid_targets].astype(np.int64), minlength=vocab_size).astype(np.uint64)

    prev = x[:, :-1]
    curr = x[:, 1:]
    mask = (~blocked[prev]) & (~blocked[curr])
    add_pairs(forward, prev[mask], curr[mask], vocab_size)

    curr = x[:, :-1]
    nxt = x[:, 1:]
    mask = (~blocked[curr]) & (~blocked[nxt])
    add_pairs(backward, nxt[mask], curr[mask], vocab_size)

    return {
        "forward": forward,
        "backward": backward,
        "unigram": unigram,
        "blocked": blocked,
    }


def main() -> None:
    args = parse_args()
    data_dir = Path(args.data_dir)
    artifacts_dir = Path(args.artifacts_dir)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    token_to_id = load_vocab(artifacts_dir)
    x_train = np.load(data_dir / "X_train.npy")
    counts = train_counts(x_train, token_to_id)

    np.savez_compressed(
        output_path,
        forward=counts["forward"],
        backward=counts["backward"],
        unigram=counts["unigram"],
        blocked=counts["blocked"],
        alpha=np.asarray([args.alpha], dtype=np.float32),
    )

    summary = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "input": str(data_dir / "X_train.npy"),
        "output": str(output_path),
        "shape": list(counts["forward"].shape),
        "train_rows": int(x_train.shape[0]),
        "seq_len": int(x_train.shape[1]),
        "forward_nonzero": int(np.count_nonzero(counts["forward"])),
        "backward_nonzero": int(np.count_nonzero(counts["backward"])),
        "unigram_total": int(counts["unigram"].sum()),
        "alpha": args.alpha,
        "inferred_settings": {
            "model_type": "bidirectional_bigram_count_baseline",
            "smoothing": "add-alpha during inference",
            "role": "non-neural fallback and ablation baseline",
        },
    }
    summary_path = output_path.with_suffix(".summary.json")
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
