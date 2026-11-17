"""Compare explicit theory-pattern chord probabilities across models.

This benchmark intentionally avoids probability ratios, Recall@k, MRR, and
rerank scores.  Each row is one explicitly defined chord pattern such as the
original dominant, the tritone dominant, or a diminished substitute.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import asdict
import json
import math
import sys
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from chord_model import recommender
from chord_model.chord_features import safe_parse_chord
from chord_model.evaluate_theory_substitutes import TheoryCase, make_theory_cases


DEFAULT_MODELS = [
    "pitchclass2vec_transformer_v1",
    "pitchclass2vec_bilstm_attention_v1",
    "masked_label_pitch_v1",
    "masked_pitch_only_v1",
    "context_bigram_baseline",
    "replacement_rerank_v0",
    "next_chord_gpt2_label",
    "pitch_neighbor_baseline",
]

PATTERN_LABELS = {
    "TritoneDominant": (
        "tritone_dom7",
        "tritone_dom9",
        "tritone_dom13",
        "tritone_dom7b9",
    ),
    "DominantDiminished": (
        "dominant_dim_root_plus_4",
        "dominant_dim_root_plus_7",
        "dominant_dim_root_plus_10",
        "dominant_dim_root_plus_1",
    ),
    "SubdominantMinor": (
        "iv_minor",
        "iv_minor7",
        "flat_vi_maj7",
        "flat_vii_dom7",
        "flat_ii_maj7",
    ),
    "RelativeFunction": (
        "vi_minor7",
        "iii_minor7",
    ),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    parser.add_argument(
        "--output",
        default="chord_model/artifacts/eval_theory_pattern_probabilities_all_models_v1.json",
    )
    parser.add_argument(
        "--csv-output",
        default="chord_model/artifacts/eval_theory_pattern_probabilities_all_models_v1.csv",
    )
    parser.add_argument("--indent", type=int, default=2)
    return parser.parse_args()


def _case_tokens(case: TheoryCase) -> tuple[list[str], int, list[str], list[str]]:
    tokens = [*case.left_context, "", *case.right_context]
    selected_index = len(case.left_context)
    left = [token for token in tokens[:selected_index] if token]
    right = [token for token in tokens[selected_index + 1 :] if token]
    return tokens, selected_index, left, right


def _pitch_likelihood_probabilities(desired_pitch: list[float]) -> dict[str, float]:
    raw = {
        candidate.token: recommender._pitch_log_likelihood(desired_pitch, candidate)
        for candidate in recommender.CANDIDATES
    }
    return recommender._softmax_normalize(raw)


def _probabilities_for_model(
    model_id: str,
    tokens: list[str],
    selected_index: int,
    left: list[str],
    right: list[str],
) -> tuple[dict[str, float], str, list[str]]:
    warnings: list[str] = []
    if model_id == "pitchclass2vec_transformer_v1" or model_id == "pitchclass2vec_bilstm_attention_v1":
        if model_id in recommender.pitchclass2vec_models:
            return (
                recommender._pitchclass2vec_prediction(tokens, selected_index, model_id),
                f"{model_id}_masked_label_softmax",
                warnings,
            )
        warnings.append(f"{model_id}_not_loaded_context_bigram_fallback")
        return recommender._context_probabilities(left, right), "context_bigram_fallback", warnings

    if model_id == "masked_label_pitch_v1":
        if recommender.masked_model is not None:
            probabilities, _ = recommender._masked_label_pitch_prediction(tokens, selected_index)
            return probabilities, "masked_label_pitch_v1_label_softmax", warnings
        warnings.append("masked_label_pitch_v1_not_loaded_context_bigram_fallback")
        return recommender._context_probabilities(left, right), "context_bigram_fallback", warnings

    if model_id == "masked_pitch_only_v1":
        if recommender.pitch_only_model is not None:
            desired_pitch = recommender._masked_pitch_only_prediction(tokens, selected_index)
            if desired_pitch is not None:
                return (
                    _pitch_likelihood_probabilities(desired_pitch),
                    "softmax_over_masked_pitch_only_pitch_likelihood",
                    warnings,
                )
            warnings.append("masked_pitch_only_prediction_failed_pitch_neighbor_fallback")
        else:
            warnings.append("masked_pitch_only_v1_not_loaded_pitch_neighbor_fallback")
        desired_pitch = recommender._desired_pitch(
            recommender._rank_prior_probabilities(),
            left,
            right,
            "pitch_neighbor_baseline",
        )
        return (
            _pitch_likelihood_probabilities(desired_pitch),
            "softmax_over_pitch_neighbor_likelihood_fallback",
            warnings,
        )

    if model_id == "context_bigram_baseline":
        return recommender._context_probabilities(left, right), "context_bigram_probability", warnings

    if model_id == "replacement_rerank_v0":
        if recommender.model is None and recommender.context_baseline is not None:
            warnings.append("replacement_rerank_v0_final_scores_not_used")
            return (
                recommender._context_probabilities(left, right),
                "replacement_rerank_v0_context_bigram_label_probability",
                warnings,
            )
        if recommender.model is None:
            warnings.append("replacement_rerank_v0_gpt2_missing_left_context_count_fallback")
            return (
                recommender._context_probabilities(left, []),
                "replacement_rerank_v0_left_context_count_probability",
                warnings,
            )
        warnings.append("replacement_rerank_v0_final_scores_not_used")
        return (
            recommender._model_next_probabilities(left),
            "replacement_rerank_v0_gpt2_label_probability",
            warnings,
        )

    if model_id == "next_chord_gpt2_label":
        if recommender.model is None:
            warnings.append("next_chord_gpt2_label_not_loaded_left_context_count_fallback")
            return (
                recommender._context_probabilities(left, []),
                "left_context_count_fallback",
                warnings,
            )
        return recommender._model_next_probabilities(left), "next_chord_gpt2_label_probability", warnings

    if model_id == "pitch_neighbor_baseline":
        desired_pitch = recommender._desired_pitch(
            recommender._rank_prior_probabilities(),
            left,
            right,
            "pitch_neighbor_baseline",
        )
        return (
            _pitch_likelihood_probabilities(desired_pitch),
            "softmax_over_pitch_neighbor_likelihood",
            warnings,
        )

    warnings.append(f"unknown_model_id:{model_id}; context_bigram_fallback")
    return recommender._context_probabilities(left, right), "context_bigram_fallback", warnings


def _matching_tokens(chord: str, probabilities: dict[str, float]) -> list[str]:
    if chord in probabilities:
        return [chord]

    info = safe_parse_chord(chord)
    if info is None:
        return []

    matches: list[str] = []
    for token in probabilities:
        token_info = recommender.CANDIDATE_BY_TOKEN.get(token)
        if token_info is None:
            continue
        if token_info.info.root_pc == info.root_pc and token_info.info.pitch_vector == info.pitch_vector:
            matches.append(token)
    return sorted(matches, key=lambda token: recommender.CANDIDATE_BY_TOKEN[token].rank)


def _probability_for_chord(chord: str, probabilities: dict[str, float]) -> tuple[float, list[str]]:
    matches = _matching_tokens(chord, probabilities)
    return sum(float(probabilities.get(token, 0.0)) for token in matches), matches


def _patterns_for_case(case: TheoryCase) -> list[dict[str, Any]]:
    patterns = [
        {
            "pattern_role": "Original",
            "pattern_label": "original_chord",
            "defined_chord": case.original_chord,
            "substitute_index": None,
        }
    ]
    labels = PATTERN_LABELS.get(case.substitution_type, ())
    for index, chord in enumerate(case.acceptable_substitutes):
        patterns.append(
            {
                "pattern_role": case.substitution_type,
                "pattern_label": labels[index] if index < len(labels) else f"substitute_{index + 1}",
                "defined_chord": chord,
                "substitute_index": index,
            }
        )
    return patterns


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def evaluate(models: list[str]) -> dict[str, Any]:
    cases = make_theory_cases()
    model_sources: dict[str, dict[str, str]] = {model_id: {} for model_id in models}
    model_warnings: dict[str, list[str]] = {model_id: [] for model_id in models}
    probability_rows: list[dict[str, Any]] = []

    for case in cases:
        tokens, selected_index, left, right = _case_tokens(case)
        per_model_probabilities: dict[str, dict[str, float]] = {}

        for model_id in models:
            probabilities, source, warnings = _probabilities_for_model(model_id, tokens, selected_index, left, right)
            per_model_probabilities[model_id] = probabilities
            model_sources[model_id][case.case_id] = source
            model_warnings[model_id].extend(warnings)

        for pattern in _patterns_for_case(case):
            row: dict[str, Any] = {
                "case_id": case.case_id,
                "key": case.key,
                "left_context": list(case.left_context),
                "masked_slot": "[MASK]",
                "original_chord": case.original_chord,
                "right_context": list(case.right_context),
                "substitution_type": case.substitution_type,
                **pattern,
                "model_probabilities": {},
            }
            for model_id in models:
                probability, matches = _probability_for_chord(
                    str(pattern["defined_chord"]),
                    per_model_probabilities[model_id],
                )
                row["model_probabilities"][model_id] = {
                    "probability": probability,
                    "probability_source": model_sources[model_id][case.case_id],
                    "resolved_tokens": matches,
                }
            probability_rows.append(row)

    summary_by_pattern: dict[str, dict[str, dict[str, float]]] = {}
    for model_id in models:
        model_summary: dict[str, dict[str, list[float]]] = {}
        for row in probability_rows:
            role = str(row["pattern_role"])
            label = str(row["pattern_label"])
            value = float(row["model_probabilities"][model_id]["probability"])
            model_summary.setdefault(role, {}).setdefault(label, []).append(value)
        summary_by_pattern[model_id] = {
            role: {label: _mean(values) for label, values in sorted(labels.items())}
            for role, labels in sorted(model_summary.items())
        }

    warnings_unique = {
        model_id: sorted(set(warnings))
        for model_id, warnings in model_warnings.items()
        if warnings
    }
    return {
        "task": "Explicit theory-pattern probability comparison",
        "definition": {
            "masked_slot": "The original chord is evaluation metadata only; the masked input contains no original chord token.",
            "comparison_value": "probability assigned to each explicitly defined chord pattern.",
            "no_ratio_metrics": True,
            "rank_metrics_included": False,
            "recall_metrics_included": False,
            "pitch_only_probability_note": (
                "masked_pitch_only_v1 and pitch_neighbor_baseline do not have a chord-label probability head; "
                "their reported values are comparison probabilities made by applying softmax over candidate "
                "pitch-set log-likelihoods."
            ),
            "replacement_rerank_note": (
                "replacement_rerank_v0 final UI rerank scores, rarity, and gamma are not used; only its "
                "underlying label probability source is compared."
            ),
        },
        "runtime": recommender.runtime_status(),
        "models": models,
        "cases": [asdict(case) for case in cases],
        "summary_by_pattern": summary_by_pattern,
        "rows": probability_rows,
        "warnings": warnings_unique,
    }


def write_csv(path: Path, output: dict[str, Any]) -> None:
    models = list(output["models"])
    fieldnames = [
        "case_id",
        "key",
        "left_context",
        "original_chord",
        "right_context",
        "substitution_type",
        "pattern_role",
        "pattern_label",
        "defined_chord",
    ]
    for model_id in models:
        fieldnames.append(f"{model_id}__probability")
        fieldnames.append(f"{model_id}__source")
        fieldnames.append(f"{model_id}__resolved_tokens")

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for row in output["rows"]:
            csv_row = {
                "case_id": row["case_id"],
                "key": row["key"],
                "left_context": " | ".join(row["left_context"]),
                "original_chord": row["original_chord"],
                "right_context": " | ".join(row["right_context"]),
                "substitution_type": row["substitution_type"],
                "pattern_role": row["pattern_role"],
                "pattern_label": row["pattern_label"],
                "defined_chord": row["defined_chord"],
            }
            for model_id in models:
                model_row = row["model_probabilities"][model_id]
                csv_row[f"{model_id}__probability"] = f"{float(model_row['probability']):.12g}"
                csv_row[f"{model_id}__source"] = model_row["probability_source"]
                csv_row[f"{model_id}__resolved_tokens"] = " ".join(model_row["resolved_tokens"])
            writer.writerow(csv_row)


def main() -> None:
    args = parse_args()
    output = evaluate(list(args.models))
    text = json.dumps(output, ensure_ascii=False, indent=args.indent)
    print(text)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(text + "\n", encoding="utf-8")
    if args.csv_output:
        write_csv(Path(args.csv_output), output)


if __name__ == "__main__":
    main()
