"""Summarize recommendation evaluation files and compute a Pareto frontier."""

from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path
from typing import Any


AXES = {
    "contextual_fit": "recall_at_k",
    "pitch_substitution_fit": "avg_common_tones_to_target",
    "rarity": "avg_rarity_score",
    "diversity": "avg_unique_shapes_at_k",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", nargs="+", required=True)
    parser.add_argument("--output", default=None)
    return parser.parse_args()


def load_metrics(patterns: list[str]) -> list[dict[str, Any]]:
    paths: list[Path] = []
    for pattern in patterns:
        paths.extend(Path(path) for path in glob.glob(pattern))

    rows = []
    for path in sorted(set(paths)):
        with open(path, encoding="utf-8") as file:
            row = json.load(file)
        row["source_file"] = str(path)
        rows.append(row)
    return rows


def dominates(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_values = [float(left.get(metric, 0.0)) for metric in AXES.values()]
    right_values = [float(right.get(metric, 0.0)) for metric in AXES.values()]
    return all(a >= b for a, b in zip(left_values, right_values)) and any(
        a > b for a, b in zip(left_values, right_values)
    )


def run_frontier(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    frontier = []
    for row in rows:
        if not any(dominates(other, row) for other in rows if other is not row):
            frontier.append(row)
    return frontier


def compact(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "model_id": row.get("model_id"),
        "split": row.get("split"),
        "top_k": row.get("top_k"),
        "gamma": row.get("gamma"),
        "min_frequency": row.get("min_frequency"),
        "candidate_pool_size": row.get("candidate_pool_size"),
        "examples": row.get("examples"),
        "target_token_visible": row.get("target_token_visible"),
        "probability_sources": row.get("probability_sources"),
        "warnings_seen": row.get("warnings_seen"),
        **{name: row.get(metric) for name, metric in AXES.items()},
        "source_file": row.get("source_file"),
    }


def main() -> None:
    args = parse_args()
    rows = load_metrics(args.inputs)
    summary = {
        "axis_mapping": AXES,
        "inferred_settings": {
            "pareto_direction": "maximize all four reported axes",
            "diversity_metric": "avg_unique_shapes_at_k",
        },
        "runs": [compact(row) for row in rows],
        "pareto_frontier": [compact(row) for row in run_frontier(rows)],
    }
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    print(text)

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
