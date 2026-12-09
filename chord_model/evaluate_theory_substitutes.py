"""Evaluate theory-defined substitutes for masked chord models.

This benchmark is intentionally separate from normal target-token Recall@k.
It asks whether a model gives high scores to theory-defined substitute chords
when the original chord is masked.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, asdict
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

try:
    import torch
except Exception as exc:  # pragma: no cover
    raise SystemExit("PyTorch is required for theory substitute evaluation.") from exc

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from chord_model.chord_features import PC_TO_ROOT, safe_parse_chord
from chord_model.pitchclass2vec import Pitchclass2VecConfig, Pitchclass2VecMaskedModel


ARTIFACTS_DIR = Path("chord_model/artifacts")
DEFAULT_MODELS = [
    "pitchclass2vec_transformer_v1",
    "pitchclass2vec_bilstm_attention_v1",
]
DEFAULT_TOP_KS = [5, 10, 20, 50]
EPS = 1e-12


@dataclass(frozen=True)
class TheoryCase:
    case_id: str
    key: str
    left_context: tuple[str, ...]
    original_chord: str
    right_context: tuple[str, ...]
    acceptable_substitutes: tuple[str, ...]
    substitution_type: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    parser.add_argument("--artifacts-dir", default=str(ARTIFACTS_DIR))
    parser.add_argument("--top-ks", nargs="+", type=int, default=DEFAULT_TOP_KS)
    parser.add_argument("--output", default="chord_model/artifacts/eval_pitchclass2vec_theory_substitutes.json")
    parser.add_argument("--top-preview", type=int, default=20)
    return parser.parse_args()


def token_root(pc: int) -> str:
    return PC_TO_ROOT[pc % 12].replace("#", "s")


def display_root(pc: int) -> str:
    return PC_TO_ROOT[pc % 12].replace("s", "#")


def chord(pc: int, suffix: str) -> str:
    return f"{token_root(pc)}{suffix}"


def make_theory_cases() -> list[TheoryCase]:
    cases: list[TheoryCase] = []
    for tonic_pc in range(12):
        key = display_root(tonic_pc)
        ii_pc = (tonic_pc + 2) % 12
        v_pc = (tonic_pc + 7) % 12
        tritone_pc = (v_pc + 6) % 12
        leading_dim_roots = tuple((v_pc + interval) % 12 for interval in (4, 7, 10, 1))

        cases.append(
            TheoryCase(
                case_id=f"{key}_ii_v_i_tritone",
                key=key,
                left_context=(chord(ii_pc, "min7"),),
                original_chord=chord(v_pc, "7"),
                right_context=(chord(tonic_pc, "maj7"),),
                acceptable_substitutes=(
                    chord(tritone_pc, "7"),
                    chord(tritone_pc, "9"),
                    chord(tritone_pc, "13"),
                    chord(tritone_pc, "7b9"),
                ),
                substitution_type="TritoneDominant",
            )
        )
        cases.append(
            TheoryCase(
                case_id=f"{key}_ii_v_i_diminished",
                key=key,
                left_context=(chord(ii_pc, "min7"),),
                original_chord=chord(v_pc, "7"),
                right_context=(chord(tonic_pc, "maj7"),),
                acceptable_substitutes=tuple(chord(root_pc, "dim7") for root_pc in leading_dim_roots),
                substitution_type="DominantDiminished",
            )
        )

        iv_pc = (tonic_pc + 5) % 12
        flat_vi_pc = (tonic_pc + 8) % 12
        flat_vii_pc = (tonic_pc + 10) % 12
        flat_ii_pc = (tonic_pc + 1) % 12
        cases.append(
            TheoryCase(
                case_id=f"{key}_subdominant_minor",
                key=key,
                left_context=(chord(tonic_pc, "maj7"),),
                original_chord=chord(iv_pc, "maj7"),
                right_context=(chord(v_pc, "7"),),
                acceptable_substitutes=(
                    chord(iv_pc, "min"),
                    chord(iv_pc, "min7"),
                    chord(flat_vi_pc, "maj7"),
                    chord(flat_vii_pc, "7"),
                    chord(flat_ii_pc, "maj7"),
                ),
                substitution_type="SubdominantMinor",
            )
        )

        vi_pc = (tonic_pc + 9) % 12
        iii_pc = (tonic_pc + 4) % 12
        cases.append(
            TheoryCase(
                case_id=f"{key}_relative_function",
                key=key,
                left_context=(chord(iv_pc, "maj7"),),
                original_chord=chord(tonic_pc, "maj7"),
                right_context=(chord(v_pc, "7"),),
                acceptable_substitutes=(chord(vi_pc, "min7"), chord(iii_pc, "min7")),
                substitution_type="RelativeFunction",
            )
        )

    return cases


class Pitchclass2VecScorer:
    def __init__(self, model_dir: Path, device: torch.device):
        self.model_dir = model_dir
        self.device = device
        with open(model_dir / "config.json", encoding="utf-8") as file:
            self.config = Pitchclass2VecConfig(**json.load(file))
        with open(model_dir / "vocab.json", encoding="utf-8") as file:
            self.token_to_id = {str(key): int(value) for key, value in json.load(file).items()}
        with open(model_dir / "vocab_decoder.json", encoding="utf-8") as file:
            self.id_to_token = {int(key): str(value) for key, value in json.load(file).items()}

        self.pair_ids_table = np.load(model_dir / "pair_ids.npy")
        self.pair_mask_table = np.load(model_dir / "pair_mask.npy")
        self.model = Pitchclass2VecMaskedModel(self.config).to(device)
        self.model.load_state_dict(torch.load(model_dir / "best_model.pt", map_location=device))
        self.model.eval()

        special = {"<pad>", "<start>", "<unk>", "<end>", "<mask>"}
        self.candidate_tokens = [
            token
            for token, token_id in sorted(self.token_to_id.items(), key=lambda item: item[1])
            if token not in special and safe_parse_chord(token) is not None
        ]
        self.candidate_ids = np.asarray([self.token_to_id[token] for token in self.candidate_tokens], dtype=np.int64)
        self.candidate_info = {token: safe_parse_chord(token) for token in self.candidate_tokens}
        self.candidate_token_set = set(self.candidate_tokens)

    def _encode_case(self, left_context: tuple[str, ...], right_context: tuple[str, ...]) -> tuple[dict[str, torch.Tensor], int]:
        tokens = [*left_context, "", *right_context]
        selected_index = len(left_context)

        max_tokens = self.config.seq_len - 1
        window_start = max(0, min(selected_index - (max_tokens // 2), max(0, len(tokens) - max_tokens)))
        window_tokens = tokens[window_start : window_start + max_tokens]
        local_selected_index = selected_index - window_start
        mask_position = local_selected_index + 1

        ids = [self.config.start_id] + [
            self.token_to_id.get(token, self.config.unk_id) if token else self.config.unk_id
            for token in window_tokens
        ]
        ids[mask_position] = self.config.mask_id
        attention = [1] * len(ids)
        while len(ids) < self.config.seq_len:
            ids.append(self.config.pad_id)
            attention.append(0)
        ids = ids[: self.config.seq_len]
        attention = attention[: self.config.seq_len]

        ids_np = np.asarray(ids, dtype=np.int64)
        batch = {
            "input_ids": torch.tensor([ids], dtype=torch.long, device=self.device),
            "pair_ids": torch.tensor(self.pair_ids_table[ids_np][None, ...], dtype=torch.long, device=self.device),
            "pair_mask": torch.tensor(self.pair_mask_table[ids_np][None, ...], dtype=torch.bool, device=self.device),
            "attention_mask": torch.tensor([attention], dtype=torch.long, device=self.device),
        }
        return batch, mask_position

    def score_case(self, case: TheoryCase) -> dict[str, Any]:
        batch, mask_position = self._encode_case(case.left_context, case.right_context)
        with torch.inference_mode():
            output = self.model(**batch)
            logits_tensor = output["label_logits"][0, mask_position]
        logits = torch.tensor(logits_tensor.detach().cpu().float().numpy())

        for token in ("<pad>", "<start>", "<unk>", "<end>", "<mask>"):
            token_id = self.token_to_id.get(token)
            if token_id is not None:
                logits[token_id] = -float("inf")

        candidate_logits = logits[torch.tensor(self.candidate_ids, dtype=torch.long)]
        probabilities = torch.softmax(candidate_logits, dim=0)
        ranked_indices = torch.argsort(candidate_logits, descending=True).tolist()

        rank_by_token: dict[str, int] = {}
        raw_by_token: dict[str, float] = {}
        prob_by_token: dict[str, float] = {}
        for rank, candidate_index in enumerate(ranked_indices, start=1):
            token = self.candidate_tokens[candidate_index]
            rank_by_token[token] = rank
            raw_by_token[token] = float(candidate_logits[candidate_index].item())
            prob_by_token[token] = float(probabilities[candidate_index].item())

        return {
            "rank_by_token": rank_by_token,
            "raw_by_token": raw_by_token,
            "prob_by_token": prob_by_token,
            "top_preview": [
                {
                    "rank": rank,
                    "chord": self.candidate_tokens[candidate_index],
                    "raw_score": float(candidate_logits[candidate_index].item()),
                    "probability": float(probabilities[candidate_index].item()),
                }
                for rank, candidate_index in enumerate(ranked_indices, start=1)
            ],
        }

    def resolve_substitute_matches(self, substitute: str) -> list[str]:
        if substitute in self.candidate_token_set:
            return [substitute]

        substitute_info = safe_parse_chord(substitute)
        if substitute_info is None:
            return []

        matches = []
        for token, info in self.candidate_info.items():
            if info is None:
                continue
            if info.root_pc == substitute_info.root_pc and info.pitch_vector == substitute_info.pitch_vector:
                matches.append(token)
        return sorted(matches, key=lambda token: self.token_to_id.get(token, 10**9))


def summarize_case_metrics(rows: list[dict[str, Any]], top_ks: list[int]) -> dict[str, Any]:
    def mean_value(key: str) -> float:
        values = [float(row[key]) for row in rows if row.get(key) is not None]
        return sum(values) / len(values) if values else 0.0

    summary: dict[str, Any] = {
        "cases": len(rows),
        "probability_metrics": {},
        "theory_substitute_mrr": 0.0,
        "original_mrr": 0.0,
        "theory_substitute_recall_at_k": {},
        "original_recall_at_k": {},
    }
    if not rows:
        return summary

    summary["probability_metrics"] = {
        "avg_substitute_probability_mass": mean_value("substitute_probability_mass"),
        "avg_best_substitute_probability": mean_value("best_substitute_probability"),
        "avg_original_probability": mean_value("original_probability"),
        "avg_substitute_to_original_probability_ratio": mean_value("substitute_to_original_probability_ratio"),
        "avg_substitute_probability_share_vs_original": mean_value("substitute_probability_share_vs_original"),
        "avg_log_substitute_probability_mass": mean_value("log_substitute_probability_mass"),
        "avg_log_original_probability": mean_value("log_original_probability"),
    }
    summary["theory_substitute_mrr"] = sum(row["best_substitute_rr"] for row in rows) / len(rows)
    summary["original_mrr"] = sum(row["original_rr"] for row in rows) / len(rows)
    for top_k in top_ks:
        summary["theory_substitute_recall_at_k"][str(top_k)] = (
            sum(1 for row in rows if row["best_substitute_rank"] is not None and row["best_substitute_rank"] <= top_k)
            / len(rows)
        )
        summary["original_recall_at_k"][str(top_k)] = (
            sum(1 for row in rows if row["original_rank"] is not None and row["original_rank"] <= top_k)
            / len(rows)
        )
    return summary


def summarize_by_type(rows: list[dict[str, Any]], top_ks: list[int]) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(row["case"]["substitution_type"], []).append(row)
    return {sub_type: summarize_case_metrics(type_rows, top_ks) for sub_type, type_rows in sorted(grouped.items())}


def evaluate_model(model_name: str, model_dir: Path, device: torch.device, top_ks: list[int], top_preview: int) -> dict[str, Any]:
    scorer = Pitchclass2VecScorer(model_dir, device)
    rows = []
    for case in make_theory_cases():
        scored = scorer.score_case(case)
        rank_by_token = scored["rank_by_token"]
        raw_by_token = scored["raw_by_token"]
        prob_by_token = scored["prob_by_token"]

        original_rank = rank_by_token.get(case.original_chord)
        original_probability = prob_by_token.get(case.original_chord)
        original_raw_score = raw_by_token.get(case.original_chord)
        substitute_rows = []
        best_substitute_rank = None
        best_substitute_token = None
        best_substitute_defined_as = None
        all_substitute_matches: set[str] = set()
        for substitute in case.acceptable_substitutes:
            matches = scorer.resolve_substitute_matches(substitute)
            ranked_matches = [token for token in matches if token in rank_by_token]
            match_ranks = [rank_by_token[token] for token in ranked_matches]
            best_match = None
            if match_ranks:
                best_rank = min(match_ranks)
                best_match = next(token for token in ranked_matches if rank_by_token.get(token) == best_rank)
                if best_substitute_rank is None or best_rank < best_substitute_rank:
                    best_substitute_rank = best_rank
                    best_substitute_token = best_match
                    best_substitute_defined_as = substitute
            else:
                best_rank = None

            for token in ranked_matches:
                all_substitute_matches.add(token)
            probability_mass = sum(prob_by_token.get(token, 0.0) for token in ranked_matches)
            best_probability_match = (
                max(ranked_matches, key=lambda token: prob_by_token.get(token, 0.0))
                if ranked_matches
                else None
            )
            best_raw_match = (
                max(ranked_matches, key=lambda token: raw_by_token.get(token, -float("inf")))
                if ranked_matches
                else None
            )

            substitute_rows.append(
                {
                    "defined_substitute": substitute,
                    "resolved_matches": matches,
                    "best_match": best_match,
                    "rank": best_rank,
                    "raw_score": raw_by_token.get(best_match) if best_match else None,
                    "probability": prob_by_token.get(best_match) if best_match else None,
                    "probability_mass": probability_mass,
                    "best_probability_match": best_probability_match,
                    "best_probability": prob_by_token.get(best_probability_match) if best_probability_match else None,
                    "best_raw_match": best_raw_match,
                    "best_raw_score": raw_by_token.get(best_raw_match) if best_raw_match else None,
                }
            )

        sorted_substitute_matches = sorted(all_substitute_matches, key=lambda token: rank_by_token.get(token, 10**9))
        substitute_probability_mass = sum(prob_by_token.get(token, 0.0) for token in sorted_substitute_matches)
        best_probability_substitute_token = (
            max(sorted_substitute_matches, key=lambda token: prob_by_token.get(token, 0.0))
            if sorted_substitute_matches
            else None
        )
        best_raw_substitute_token = (
            max(sorted_substitute_matches, key=lambda token: raw_by_token.get(token, -float("inf")))
            if sorted_substitute_matches
            else None
        )
        best_substitute_probability = (
            prob_by_token.get(best_probability_substitute_token)
            if best_probability_substitute_token
            else 0.0
        )
        best_substitute_raw_score = (
            raw_by_token.get(best_raw_substitute_token)
            if best_raw_substitute_token
            else None
        )
        substitute_to_original_probability_ratio = (
            substitute_probability_mass / original_probability
            if original_probability is not None and original_probability > 0
            else None
        )
        substitute_probability_share_vs_original = (
            substitute_probability_mass / (substitute_probability_mass + original_probability)
            if original_probability is not None and substitute_probability_mass + original_probability > 0
            else None
        )

        rows.append(
            {
                "case": asdict(case),
                "original_rank": original_rank,
                "original_rr": 1.0 / original_rank if original_rank else 0.0,
                "original_raw_score": original_raw_score,
                "original_probability": original_probability,
                "log_original_probability": math.log(max(original_probability or 0.0, EPS)),
                "best_substitute_rank": best_substitute_rank,
                "best_substitute_rr": 1.0 / best_substitute_rank if best_substitute_rank else 0.0,
                "best_substitute_token": best_substitute_token,
                "best_substitute_defined_as": best_substitute_defined_as,
                "resolved_substitute_match_tokens": sorted_substitute_matches,
                "substitute_probability_mass": substitute_probability_mass,
                "log_substitute_probability_mass": math.log(max(substitute_probability_mass, EPS)),
                "best_probability_substitute_token": best_probability_substitute_token,
                "best_substitute_probability": best_substitute_probability,
                "best_raw_substitute_token": best_raw_substitute_token,
                "best_substitute_raw_score": best_substitute_raw_score,
                "substitute_to_original_probability_ratio": substitute_to_original_probability_ratio,
                "substitute_probability_share_vs_original": substitute_probability_share_vs_original,
                "substitutes": substitute_rows,
                "top_preview": scored["top_preview"][:top_preview],
            }
        )

    return {
        "model_id": model_name,
        "model_dir": str(model_dir),
        "model_type": scorer.config.model_type,
        "summary": summarize_case_metrics(rows, top_ks),
        "by_substitution_type": summarize_by_type(rows, top_ks),
        "rows": rows,
    }


def main() -> None:
    args = parse_args()
    artifacts_dir = Path(args.artifacts_dir)
    top_ks = sorted(set(int(value) for value in args.top_ks))
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    models = []
    for model_arg in args.models:
        model_path = Path(model_arg)
        model_dir = model_path if model_path.exists() else artifacts_dir / model_arg
        if not (model_dir / "best_model.pt").exists():
            models.append(
                {
                    "model_id": model_arg,
                    "model_dir": str(model_dir),
                    "error": "best_model.pt not found; train this model before evaluation",
                }
            )
            continue
        models.append(evaluate_model(model_arg, model_dir, device, top_ks, args.top_preview))

    output = {
        "task": "Pitchclass2vec theory substitute benchmark",
        "definition": {
            "input": "(left_context, original_chord, right_context, acceptable_substitutes, substitution_type)",
            "masked_slot": "original chord is never given to the model; it is used only for evaluation metadata",
            "raw_score": "model label logit at the masked position",
            "probability": "softmax over all parseable candidate vocabulary tokens",
            "substitute_probability_mass": "sum of normalized probabilities assigned to all resolved acceptable-substitute tokens",
            "substitute_to_original_probability_ratio": "substitute_probability_mass divided by original_chord probability",
            "substitute_probability_share_vs_original": "substitute_probability_mass / (substitute_probability_mass + original_chord_probability)",
            "theory_substitute_recall_at_k": "fraction of cases where at least one acceptable substitute rank is <= k",
            "theory_substitute_mrr": "mean reciprocal rank of the highest-ranked acceptable substitute",
        },
        "top_ks": top_ks,
        "device": str(device),
        "cases": [asdict(case) for case in make_theory_cases()],
        "models": models,
    }

    text = json.dumps(output, ensure_ascii=False, indent=2)
    print(text)
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
