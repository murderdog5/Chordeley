"""Evaluate tritone-substitution suggestions at the V slot in ii-V-I."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from chord_model.chord_features import PC_TO_ROOT, safe_parse_chord
from chord_model.recommender import DEFAULT_GAMMA, recommend_chords


DEFAULT_MODELS = [
    "masked_label_pitch_v1",
    "masked_pitch_only_v1",
    "replacement_rerank_v0",
    "context_bigram_baseline",
    "next_chord_gpt2_label",
    "pitch_neighbor_baseline",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    parser.add_argument("--gamma", type=float, default=DEFAULT_GAMMA)
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--output", default="chord_model/artifacts/eval_tritone_substitution_ii_v_i_gamma_0_1_top10.json")
    return parser.parse_args()


def token_root(pc: int) -> str:
    return PC_TO_ROOT[pc % 12].replace("#", "s")


def display_root(pc: int) -> str:
    return PC_TO_ROOT[pc % 12].replace("s", "#")


def make_ii_v_i(tonic_pc: int) -> dict[str, Any]:
    ii_pc = (tonic_pc + 2) % 12
    v_pc = (tonic_pc + 7) % 12
    tritone_pc = (v_pc + 6) % 12
    return {
        "key": display_root(tonic_pc),
        "ii": f"{token_root(ii_pc)}min7",
        "v": f"{token_root(v_pc)}7",
        "i": f"{token_root(tonic_pc)}maj7",
        "v_pc": v_pc,
        "tritone_root": display_root(tritone_pc),
        "tritone_pc": tritone_pc,
    }


def is_tritone_root(token: str, tritone_pc: int) -> bool:
    info = safe_parse_chord(token)
    return info is not None and info.root_pc == tritone_pc


def is_strict_tritone_sub(token: str, tritone_pc: int) -> bool:
    info = safe_parse_chord(token)
    dominant_qualities = {"maj", "aug", "sus2", "sus4", "no3d"}
    return (
        info is not None
        and info.root_pc == tritone_pc
        and info.seventh == "dom7"
        and info.quality in dominant_qualities
    )


def annotate_recommendations(recommendations: list[dict[str, Any]], tritone_pc: int) -> list[dict[str, Any]]:
    annotated = []
    for rank, item in enumerate(recommendations, start=1):
        token = item["chord"]
        annotated.append(
            {
                "rank": rank,
                "chord": token,
                "score": item.get("score"),
                "probability": item.get("probability"),
                "context_score": item.get("context_score"),
                "pitch_score": item.get("pitch_score"),
                "rarity_score": item.get("rarity_score"),
                "is_tritone_root": is_tritone_root(token, tritone_pc),
                "is_strict_tritone_sub": is_strict_tritone_sub(token, tritone_pc),
            }
        )
    return annotated


def summarize_rows(rows: list[dict[str, Any]], top_k: int) -> dict[str, Any]:
    strict_hit_ranks = []
    loose_hit_ranks = []
    strict_count = 0
    loose_count = 0
    for row in rows:
        strict_ranks = [item["rank"] for item in row["recommendations"] if item["is_strict_tritone_sub"]]
        loose_ranks = [item["rank"] for item in row["recommendations"] if item["is_tritone_root"]]
        strict_count += len(strict_ranks)
        loose_count += len(loose_ranks)
        if strict_ranks:
            strict_hit_ranks.append(min(strict_ranks))
        if loose_ranks:
            loose_hit_ranks.append(min(loose_ranks))

    total_slots = len(rows) * top_k
    return {
        "keys": len(rows),
        "strict_hit_at_k": len(strict_hit_ranks) / len(rows) if rows else 0.0,
        "loose_root_hit_at_k": len(loose_hit_ranks) / len(rows) if rows else 0.0,
        "strict_top_k_item_rate": strict_count / total_slots if total_slots else 0.0,
        "loose_root_top_k_item_rate": loose_count / total_slots if total_slots else 0.0,
        "avg_best_strict_rank": sum(strict_hit_ranks) / len(strict_hit_ranks) if strict_hit_ranks else None,
        "avg_best_loose_rank": sum(loose_hit_ranks) / len(loose_hit_ranks) if loose_hit_ranks else None,
    }


def evaluate_model(model_id: str, gamma: float, top_k: int) -> dict[str, Any]:
    rows = []
    for tonic_pc in range(12):
        case = make_ii_v_i(tonic_pc)
        masked_progression = [case["ii"], "", case["i"]]
        original_progression = [case["ii"], case["v"], case["i"]]

        result = recommend_chords(
            chords=masked_progression,
            selected_index=1,
            top_k=top_k,
            model_id=model_id,
            gamma=gamma,
        )
        original_result = recommend_chords(
            chords=original_progression,
            selected_index=1,
            top_k=top_k,
            model_id=model_id,
            gamma=gamma,
        )

        recommendations = annotate_recommendations(result["recommendations"], case["tritone_pc"])
        rows.append(
            {
                **case,
                "input_progression": masked_progression,
                "masked_equals_original_top_k": [
                    item["chord"] for item in result["recommendations"]
                ] == [
                    item["chord"] for item in original_result["recommendations"]
                ],
                "settings": result.get("settings", {}),
                "warnings": result.get("warnings", []),
                "recommendations": recommendations,
            }
        )

    return {
        "model_id": model_id,
        "summary": summarize_rows(rows, top_k),
        "rows": rows,
    }


def main() -> None:
    args = parse_args()
    output = {
        "task": "ii-V-I V-slot tritone-substitution check",
        "gamma": args.gamma,
        "top_k": args.top_k,
        "selected_position": "V slot is masked",
        "definition": {
            "strict_tritone_sub": "candidate root is a tritone away from V and candidate parses as major/sus/aug/no3d dominant-seventh family",
            "loose_tritone_root": "candidate root is a tritone away from V regardless of quality",
        },
        "models": [
            evaluate_model(model_id, args.gamma, args.top_k)
            for model_id in args.models
        ],
    }

    text = json.dumps(output, ensure_ascii=False, indent=2)
    print(text)
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
