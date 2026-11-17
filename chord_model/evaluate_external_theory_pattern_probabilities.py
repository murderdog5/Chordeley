"""Evaluate external public chord LMs on Chordeley's theory-pattern cases.

The bundled Hugging Face chord LM is causal and emits alternating <bar> and
chord tokens.  It cannot use the right context of a middle mask.  The reported
main probability is therefore a left-context external baseline:

    P(candidate chord | controls, left_context, forced <bar>)

The main value is softmax-normalized over the model's supported chord tokens.
Raw full-vocabulary next-token probabilities are saved as an audit field.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import asdict
import json
from pathlib import Path
import sys
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from chord_model.evaluate_theory_substitutes import TheoryCase, make_theory_cases


DEFAULT_MODEL_DIR = Path("external_models/hf_chords_vst_chord_lm_v3_stylefiltered")
DEFAULT_OUTPUT = Path("chord_model/artifacts/eval_external_theory_pattern_probabilities_v1.json")
DEFAULT_CSV_OUTPUT = Path("chord_model/artifacts/eval_external_theory_pattern_probabilities_v1.csv")
MODEL_ID = "hf_chords_vst_chord_lm_v3_stylefiltered_jazz_4_4"

PATTERN_LABELS = {
    "TritoneDominant": ("tritone_dom7", "tritone_dom9", "tritone_dom13", "tritone_dom7b9"),
    "DominantDiminished": (
        "dominant_dim_root_plus_4",
        "dominant_dim_root_plus_7",
        "dominant_dim_root_plus_10",
        "dominant_dim_root_plus_1",
    ),
    "SubdominantMinor": ("iv_minor", "iv_minor7", "flat_vi_maj7", "flat_vii_dom7", "flat_ii_maj7"),
    "RelativeFunction": ("vi_minor7", "iii_minor7"),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", default=str(DEFAULT_MODEL_DIR))
    parser.add_argument("--genre", default="jazz")
    parser.add_argument("--time-signature", default="4/4")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--csv-output", default=str(DEFAULT_CSV_OUTPUT))
    parser.add_argument("--indent", type=int, default=2)
    return parser.parse_args()


def patterns_for_case(case: TheoryCase) -> list[dict[str, Any]]:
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


class HuggingFaceChordLmScorer:
    def __init__(self, model_dir: Path, genre: str, time_signature: str, device: str) -> None:
        sys.path.insert(0, str(model_dir.resolve()))

        import torch
        from backend.chord_tokenizer import BAR_TOKEN, CHORD_TOKEN_RE, load_chord_tokenizer_from_vocab
        from transformers import LlamaForCausalLM

        self.torch = torch
        self.genre = genre
        self.time_signature = time_signature
        self.bar_token = BAR_TOKEN
        self.tokenizer = load_chord_tokenizer_from_vocab(model_dir / "chord_tokenizer_vocab.json")
        self.model = LlamaForCausalLM.from_pretrained(model_dir, local_files_only=True).to(device)
        self.model.eval()

        chord_ids = [
            token_id
            for token_id, token in sorted(self.tokenizer.id_to_token.items())
            if CHORD_TOKEN_RE.match(token)
        ]
        self.chord_token_ids = torch.tensor(chord_ids, dtype=torch.long, device=self.model.device)
        self.chord_index_by_id = {int(token_id): index for index, token_id in enumerate(chord_ids)}

    def distribution(self, left_context: tuple[str, ...]) -> tuple[Any, Any]:
        tokens = self.tokenizer.tokenize_progression(
            left_context,
            genre=self.genre,
            time_signature=self.time_signature,
            add_bos=True,
            add_eos=False,
        )
        tokens.append(self.bar_token)
        input_ids = self.torch.tensor(
            [[self.tokenizer.encode_token(token) for token in tokens]],
            dtype=self.torch.long,
            device=self.model.device,
        )
        with self.torch.inference_mode():
            logits = self.model(input_ids).logits[0, -1]
        return self.torch.softmax(logits, dim=-1), self.torch.softmax(logits[self.chord_token_ids], dim=-1)

    def score_chord(self, chord: str, raw_probs: Any, chord_probs: Any) -> dict[str, Any]:
        try:
            token = self.tokenizer.chord_token(chord)
            token_id = int(self.tokenizer.encode_token(token))
            chord_index = self.chord_index_by_id[token_id]
        except Exception as exc:
            return {
                "probability": 0.0,
                "raw_next_token_probability": 0.0,
                "resolved_token": None,
                "status": "unsupported_by_external_vocab",
                "warning": f"{type(exc).__name__}: {exc}",
            }
        return {
            "probability": float(chord_probs[chord_index].detach().cpu()),
            "raw_next_token_probability": float(raw_probs[token_id].detach().cpu()),
            "resolved_token": token,
            "status": "ok",
            "warning": None,
        }


def evaluate(model_dir: Path, genre: str, time_signature: str, device: str) -> dict[str, Any]:
    cases = make_theory_cases()
    scorer = HuggingFaceChordLmScorer(model_dir, genre, time_signature, device)
    rows: list[dict[str, Any]] = []
    unsupported: dict[str, int] = {}

    for case in cases:
        raw_probs, chord_probs = scorer.distribution(case.left_context)
        for pattern in patterns_for_case(case):
            chord = str(pattern["defined_chord"])
            score = scorer.score_chord(chord, raw_probs, chord_probs)
            if score["status"] != "ok":
                unsupported[chord] = unsupported.get(chord, 0) + 1
            rows.append(
                {
                    "case_id": case.case_id,
                    "key": case.key,
                    "left_context": list(case.left_context),
                    "original_chord": case.original_chord,
                    "right_context": list(case.right_context),
                    "substitution_type": case.substitution_type,
                    **pattern,
                    "model_probabilities": {
                        MODEL_ID: {
                            **score,
                            "probability_source": (
                                "external_causal_lm_chord_vocab_softmax_after_forced_bar; "
                                "right_context_ignored"
                            ),
                        }
                    },
                }
            )

    original = [
        float(row["model_probabilities"][MODEL_ID]["probability"])
        for row in rows
        if row["pattern_role"] == "Original"
    ]
    substitutes = [
        float(row["model_probabilities"][MODEL_ID]["probability"])
        for row in rows
        if row["pattern_role"] != "Original"
    ]
    by_pattern: dict[str, dict[str, float]] = {}
    for row in rows:
        key = f"{row['pattern_role']}:{row['pattern_label']}"
        by_pattern.setdefault(key, {"count": 0.0, "mean_probability": 0.0})
        by_pattern[key]["count"] += 1.0
        by_pattern[key]["mean_probability"] += float(row["model_probabilities"][MODEL_ID]["probability"])
    for values in by_pattern.values():
        values["mean_probability"] /= max(values["count"], 1.0)

    return {
        "task": "External public-model explicit theory-pattern probability comparison",
        "model_id": MODEL_ID,
        "model_dir": str(model_dir),
        "cases": [asdict(case) for case in cases],
        "rows": rows,
        "summary": {
            "case_count": len(cases),
            "row_count": len(rows),
            "mean_original_probability": sum(original) / len(original),
            "mean_substitute_probability": sum(substitutes) / len(substitutes),
            "unsupported_chord_occurrences": unsupported,
            "summary_by_pattern": by_pattern,
        },
        "evaluation_definition": {
            "inferred_settings_logged": True,
            "genre_control": genre,
            "time_signature_control": time_signature,
            "right_context": "Ignored because this external model is a causal continuation LM.",
            "masked_position_proxy": (
                "A <bar> token is forced after the left context and the candidate "
                "chord-token probability is read at the next position."
            ),
            "main_probability": "Softmax over supported chord tokens at the forced-bar next position.",
            "raw_probability": "Full-vocabulary next-token probability saved as raw_next_token_probability.",
            "unsupported_candidates": (
                "Unsupported explicit benchmark chords are assigned probability 0 "
                "and are not approximated."
            ),
        },
    }


def write_csv(output: dict[str, Any], path: Path) -> None:
    fields = [
        "case_id",
        "key",
        "left_context",
        "original_chord",
        "right_context",
        "substitution_type",
        "pattern_role",
        "pattern_label",
        "defined_chord",
        f"{MODEL_ID}__probability",
        f"{MODEL_ID}__raw_next_token_probability",
        f"{MODEL_ID}__source",
        f"{MODEL_ID}__resolved_token",
        f"{MODEL_ID}__status",
        f"{MODEL_ID}__warning",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for row in output["rows"]:
            values = row["model_probabilities"][MODEL_ID]
            writer.writerow(
                {
                    "case_id": row["case_id"],
                    "key": row["key"],
                    "left_context": " ".join(row["left_context"]),
                    "original_chord": row["original_chord"],
                    "right_context": " ".join(row["right_context"]),
                    "substitution_type": row["substitution_type"],
                    "pattern_role": row["pattern_role"],
                    "pattern_label": row["pattern_label"],
                    "defined_chord": row["defined_chord"],
                    f"{MODEL_ID}__probability": f"{float(values['probability']):.12g}",
                    f"{MODEL_ID}__raw_next_token_probability": (
                        f"{float(values['raw_next_token_probability']):.12g}"
                    ),
                    f"{MODEL_ID}__source": values["probability_source"],
                    f"{MODEL_ID}__resolved_token": values["resolved_token"] or "",
                    f"{MODEL_ID}__status": values["status"],
                    f"{MODEL_ID}__warning": values["warning"] or "",
                }
            )


def main() -> None:
    args = parse_args()
    output = evaluate(Path(args.model_dir), args.genre, args.time_signature, args.device)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, indent=args.indent, ensure_ascii=False), encoding="utf-8")
    write_csv(output, Path(args.csv_output))
    print(json.dumps(output["summary"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
