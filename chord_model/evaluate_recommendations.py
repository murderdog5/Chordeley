"""Evaluate recommendation modes on held-out chord sequences.

This is a lightweight automatic evaluator. It reports separate axes instead of
collapsing everything into one accuracy number:

- contextual fit: Recall@k, MRR
- pitch/substitution fit: common tones with the held-out chord
- rarity: average rootless rarity score
- diversity: unique chord and shape counts in Top-k
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from chord_model.chord_features import common_tone_count, safe_parse_chord
from chord_model.recommender import CANDIDATE_BY_TOKEN, recommend_chords


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--artifacts-dir", default="chord_model/artifacts")
    parser.add_argument("--split", default="test", choices=["train", "val", "test"])
    parser.add_argument("--model-id", default="replacement_rerank_v0")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--gamma", type=float, default=0.1)
    parser.add_argument("--min-frequency", type=int, default=0)
    parser.add_argument("--candidate-pool-size", type=int, default=240)
    parser.add_argument("--max-examples", type=int, default=1000)
    parser.add_argument("--include-target-token", action="store_true")
    parser.add_argument("--output", default=None)
    return parser.parse_args()


def load_decoder(path: Path) -> dict[int, str]:
    with open(path, encoding="utf-8") as file:
        raw = json.load(file)
    return {int(key): value for key, value in raw.items()}


def iter_examples(x: np.ndarray, id_to_token: dict[int, str], max_examples: int):
    yielded = 0
    for row in x:
        tokens = [id_to_token.get(int(token_id), "") for token_id in row]
        tokens = [token for token in tokens if token and not token.startswith("<")]
        if len(tokens) < 3:
            continue
        for index in range(1, len(tokens) - 1):
            yield tokens, index, tokens[index]
            yielded += 1
            if yielded >= max_examples:
                return


def main() -> None:
    args = parse_args()
    data_dir = Path(args.data_dir)
    artifacts_dir = Path(args.artifacts_dir)
    id_to_token = load_decoder(artifacts_dir / "vocab_decoder.json")
    x = np.load(data_dir / f"X_{args.split}.npy")

    hits = 0
    reciprocal_rank = 0.0
    examples = 0
    common_tones = []
    rarity_scores = []
    unique_counts = []
    shape_counts = []
    warnings_seen: set[str] = set()
    probability_sources: dict[str, int] = {}

    for tokens, selected_index, target in iter_examples(x, id_to_token, args.max_examples):
        input_tokens = list(tokens)
        if not args.include_target_token:
            input_tokens[selected_index] = ""

        result = recommend_chords(
            chords=input_tokens,
            selected_index=selected_index,
            top_k=args.top_k,
            model_id=args.model_id,
            gamma=args.gamma,
            min_frequency=args.min_frequency,
            candidate_pool_size=args.candidate_pool_size,
        )
        for warning in result.get("warnings", []):
            warnings_seen.add(str(warning))
        source = str(result.get("settings", {}).get("probability_source", "unknown"))
        probability_sources[source] = probability_sources.get(source, 0) + 1

        recommendations = result["recommendations"]
        rec_tokens = [item["chord"] for item in recommendations]
        examples += 1

        if target in rec_tokens:
            rank = rec_tokens.index(target) + 1
            hits += 1
            reciprocal_rank += 1.0 / rank

        target_info = safe_parse_chord(target)
        if target_info is not None:
            for item in recommendations:
                rec_info = safe_parse_chord(item["chord"])
                if rec_info is not None:
                    common_tones.append(common_tone_count(target_info.pitch_vector, rec_info.pitch_vector))

        rarity_scores.extend(
            item["rarity_score"]
            for item in recommendations
            if item.get("rarity_score") is not None
        )
        unique_counts.append(len(set(rec_tokens)))
        shape_counts.append(len(set(item.get("shape") for item in recommendations)))

    metrics = {
        "model_id": args.model_id,
        "split": args.split,
        "top_k": args.top_k,
        "gamma": args.gamma,
        "min_frequency": args.min_frequency,
        "candidate_pool_size": args.candidate_pool_size,
        "examples": examples,
        "target_token_visible": args.include_target_token,
        "warnings_seen": sorted(warnings_seen),
        "probability_sources": probability_sources,
        "recall_at_k": hits / examples if examples else 0.0,
        "mrr": reciprocal_rank / examples if examples else 0.0,
        "avg_common_tones_to_target": float(np.mean(common_tones)) if common_tones else 0.0,
        "avg_rarity_score": float(np.mean(rarity_scores)) if rarity_scores else 0.0,
        "avg_unique_at_k": float(np.mean(unique_counts)) if unique_counts else 0.0,
        "avg_unique_shapes_at_k": float(np.mean(shape_counts)) if shape_counts else 0.0,
    }

    text = json.dumps(metrics, ensure_ascii=False, indent=2)
    print(text)
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
