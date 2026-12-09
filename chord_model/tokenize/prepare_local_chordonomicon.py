"""Prepare Chordonomicon arrays from the downloaded CSV without HF Datasets.

Input:
- `chordonomicon_v2.csv` with a `chords` column.

Outputs:
- songs.json
- vocab.json
- vocab_decoder.json
- token_counts.json
- X.npy / Y.npy
- X_train.npy / X_val.npy / X_test.npy
- Y_train.npy / Y_val.npy / Y_test.npy
- prepare_summary.json
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np


SPECIAL_TOKENS = ["<pad>", "<start>", "<unk>", "<end>"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default="chord_model/tokenize/output/chordonomicon_v2.csv")
    parser.add_argument("--output-dir", default="chord_model/tokenize/output")
    parser.add_argument("--seq-len", type=int, default=128)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--min-song-len", type=int, default=4)
    return parser.parse_args()


def is_annotation(token: str) -> bool:
    return re.fullmatch(r"<.*?>", token) is not None


def read_songs(csv_path: Path, min_song_len: int) -> tuple[list[list[str]], collections.Counter]:
    songs: list[list[str]] = []
    counter: collections.Counter[str] = collections.Counter()
    with open(csv_path, newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        if "chords" not in (reader.fieldnames or []):
            raise ValueError("CSV does not contain a 'chords' column")
        for row in reader:
            raw_chords = row.get("chords") or ""
            chord_list = [token for token in raw_chords.split() if not is_annotation(token)]
            if len(chord_list) < min_song_len:
                continue
            songs.append(chord_list)
            counter.update(chord_list)
    return songs, counter


def build_vocab(counter: collections.Counter) -> tuple[dict[str, int], dict[int, str]]:
    token_to_id = {token: index for index, token in enumerate(SPECIAL_TOKENS)}
    for chord, _count in counter.most_common():
        token_to_id[chord] = len(token_to_id)
    id_to_token = {index: token for token, index in token_to_id.items()}
    return token_to_id, id_to_token


def encode_song(song: list[str], token_to_id: dict[str, int]) -> list[int]:
    ids = [token_to_id["<start>"]]
    ids.extend(token_to_id.get(chord, token_to_id["<unk>"]) for chord in song)
    ids.append(token_to_id["<end>"])
    return ids


def pack(ids: list[int], seq_len: int, pad_id: int, end_id: int) -> list[int]:
    if len(ids) > seq_len + 1:
        ids = ids[:seq_len]
        ids.append(end_id)
    if len(ids) < seq_len + 1:
        ids = ids + [pad_id] * (seq_len + 1 - len(ids))
    return ids


def main() -> None:
    args = parse_args()
    csv_path = Path(args.csv)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    songs, counter = read_songs(csv_path, args.min_song_len)
    token_to_id, id_to_token = build_vocab(counter)

    pad_id = token_to_id["<pad>"]
    end_id = token_to_id["<end>"]
    x = np.zeros((len(songs), args.seq_len), dtype=np.int32)
    y = np.zeros((len(songs), args.seq_len), dtype=np.int32)
    for index, song in enumerate(songs):
        ids = pack(encode_song(song, token_to_id), args.seq_len, pad_id, end_id)
        x[index] = ids[:-1]
        y[index] = ids[1:]

    rng = np.random.default_rng(seed=args.seed)
    perm = rng.permutation(len(x))
    n_train = int(len(x) * 0.9)
    n_val = int(len(x) * 0.05)
    train_idx = perm[:n_train]
    val_idx = perm[n_train : n_train + n_val]
    test_idx = perm[n_train + n_val :]

    outputs = {
        "X": x,
        "Y": y,
        "X_train": x[train_idx],
        "Y_train": y[train_idx],
        "X_val": x[val_idx],
        "Y_val": y[val_idx],
        "X_test": x[test_idx],
        "Y_test": y[test_idx],
    }
    for name, array in outputs.items():
        np.save(output_dir / f"{name}.npy", array)

    with open(output_dir / "songs.json", "w", encoding="utf-8") as file:
        json.dump(songs, file, ensure_ascii=False)
    with open(output_dir / "vocab.json", "w", encoding="utf-8") as file:
        json.dump(token_to_id, file, ensure_ascii=False)
    with open(output_dir / "vocab_decoder.json", "w", encoding="utf-8") as file:
        json.dump(id_to_token, file, ensure_ascii=False)
    with open(output_dir / "token_counts.json", "w", encoding="utf-8") as file:
        json.dump(dict(counter), file, ensure_ascii=False)

    summary = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "csv": str(csv_path),
        "songs": len(songs),
        "tokens": int(sum(counter.values())),
        "vocab_size": len(token_to_id),
        "seq_len": args.seq_len,
        "seed": args.seed,
        "split_shapes": {
            "train": list(outputs["X_train"].shape),
            "val": list(outputs["X_val"].shape),
            "test": list(outputs["X_test"].shape),
        },
        "top_20": counter.most_common(20),
    }
    with open(output_dir / "prepare_summary.json", "w", encoding="utf-8") as file:
        json.dump(summary, file, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
