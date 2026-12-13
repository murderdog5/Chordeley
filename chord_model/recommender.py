"""Recommendation engine used by the Chordeley API.

Current model modes:

- next_chord_gpt2_label: existing label-only GPT-2 next-chord baseline.
- replacement_rerank_v0: provisional replacement reranker that combines label
  context, pitch-set fit, and rootless rarity.
- pitch_neighbor_baseline: deterministic pitch-only baseline for ablation.

Important: replacement_rerank_v0 is not the final masked Label+Pitch model. It
keeps the app usable while the masked model and pitch head are trained.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chord_model.chord_features import ChordInfo, parse_chord, safe_parse_chord
from chord_model.chord_grammar import ROOT_TO_PC, generate_chord_candidates, parts_to_label
from chord_model.masked_label_pitch import (
    LabelPitchMaskedTransformer,
    MaskedLabelPitchConfig,
)
from chord_model.masked_pitch_only import (
    MaskedPitchOnlyConfig,
    PitchOnlyMaskedTransformer,
)
from chord_model.pitchclass2vec import (
    Pitchclass2VecConfig,
    Pitchclass2VecMaskedModel,
)
from chord_model.pitch12_pair_bilstm import (
    MASK_PAIR_ID,
    PAD_PAIR_ID,
    Pitch12PairBiLSTMAttention,
    pair_ids_for_info,
)

# 読み込めなかった部品とその理由（まとめたアプリ Chordeley.exe で部品が欠けたときに調べる用。
# GET /recommend/models の runtime.import_errors に出る。例：{"torch": "OSError: [WinError 126] ..."}）
import_errors: dict[str, str] = {}

try:
    import numpy as np
except Exception as exc:  # pragma: no cover
    np = None
    import_errors["numpy"] = f"{type(exc).__name__}: {exc}"

try:  # Optional in lightweight runtimes.
    import torch
except Exception as exc:  # pragma: no cover - exercised only when dependencies miss.
    torch = None
    import_errors["torch"] = f"{type(exc).__name__}: {exc}"

try:  # Optional; only the legacy GPT-2 baseline needs Transformers.
    from transformers import GPT2LMHeadModel
except Exception as exc:  # pragma: no cover - exercised only when dependencies miss.
    GPT2LMHeadModel = None
    import_errors["transformers"] = f"{type(exc).__name__}: {exc}"


CHORD_MODEL_DIR = Path(__file__).resolve().parent
ARTIFACTS_DIR = CHORD_MODEL_DIR / "artifacts"
MODEL_DIR = ARTIFACTS_DIR / "best_model"
VOCAB_PATH = ARTIFACTS_DIR / "vocab.json"
VOCAB_DECODER_PATH = ARTIFACTS_DIR / "vocab_decoder.json"
TOKEN_COUNTS_PATH = ARTIFACTS_DIR / "token_counts.json"
CONTEXT_BASELINE_PATH = ARTIFACTS_DIR / "context_baseline.npz"
MASKED_MODEL_DIR = Path(os.environ.get("CHORDELEY_MASKED_MODEL_DIR", ARTIFACTS_DIR / "masked_label_pitch_v1"))
PITCH_ONLY_MODEL_DIR = Path(os.environ.get("CHORDELEY_PITCH_ONLY_MODEL_DIR", ARTIFACTS_DIR / "masked_pitch_only_v1"))
PITCH12_FULL_MODEL_ID = "pitch12_full_v1_epoch2"
PITCH12_FULL_MODEL_DIR = Path(
    os.environ.get(
        "CHORDELEY_PITCH12_FULL_MODEL_DIR",
        ARTIFACTS_DIR / PITCH12_FULL_MODEL_ID,
    )
)
PITCHCLASS2VEC_MODEL_DIRS = {
    "pitchclass2vec_transformer_v1": Path(
        os.environ.get(
            "CHORDELEY_PITCHCLASS2VEC_TRANSFORMER_DIR",
            ARTIFACTS_DIR / "pitchclass2vec_transformer_converged_v1",
        )
    ),
    "pitchclass2vec_bilstm_attention_v1": Path(
        os.environ.get(
            "CHORDELEY_PITCHCLASS2VEC_BILSTM_ATTENTION_DIR",
            ARTIFACTS_DIR / "pitchclass2vec_bilstm_attention_converged_v1",
        )
    ),
}

SEQ_LEN = 128
DEFAULT_GAMMA = 0.1
DEFAULT_MIN_FREQUENCY = 0
DEFAULT_CANDIDATE_POOL_SIZE = 240
PITCH12_FULL_SEQ_LEN = 256
PITCH12_SHAPE_PRIOR_SMOOTHING = 330.0
PITCH12_DIVERSITY_DELTA = 0.5


with open(VOCAB_PATH, encoding="utf-8") as file:
    token_to_id: dict[str, int] = json.load(file)

with open(VOCAB_DECODER_PATH, encoding="utf-8") as file:
    raw_decoder = json.load(file)
    id_to_token: dict[str, str] = {str(key): value for key, value in raw_decoder.items()}

token_counts: dict[str, int] = {}
if TOKEN_COUNTS_PATH.exists():
    with open(TOKEN_COUNTS_PATH, encoding="utf-8") as file:
        token_counts = {str(key): int(value) for key, value in json.load(file).items()}

context_baseline: dict[str, Any] | None = None
context_baseline_error: str | None = None
if np is not None and CONTEXT_BASELINE_PATH.exists():
    try:
        loaded_context = np.load(CONTEXT_BASELINE_PATH)
        context_baseline = {
            "forward": loaded_context["forward"].astype("float64"),
            "backward": loaded_context["backward"].astype("float64"),
            "unigram": loaded_context["unigram"].astype("float64"),
            "blocked": loaded_context["blocked"].astype(bool),
            "alpha": float(loaded_context["alpha"][0]) if "alpha" in loaded_context else 0.1,
        }
    except Exception as exc:
        context_baseline_error = str(exc)
elif np is None:
    context_baseline_error = "numpy is not available"

PAD_ID = token_to_id["<pad>"]
START_ID = token_to_id["<start>"]
UNK_ID = token_to_id["<unk>"]
END_ID = token_to_id["<end>"]
SPECIAL_IDS = {PAD_ID, START_ID, UNK_ID, END_ID}


@dataclass(frozen=True)
class Candidate:
    token: str
    token_id: int
    info: ChordInfo
    rank: int
    count: int | None
    shape_count: int | None
    shape_rank: int


def _build_candidates() -> list[Candidate]:
    parsed: list[tuple[str, int, ChordInfo]] = []
    for token, token_id in token_to_id.items():
        if token_id in SPECIAL_IDS:
            continue
        info = safe_parse_chord(token)
        if info is None:
            continue
        parsed.append((token, token_id, info))

    shape_counts: dict[str, int] = {}
    shape_rank: dict[str, int] = {}
    if token_counts:
        for token, _, info in parsed:
            shape_counts[info.shape_key] = shape_counts.get(info.shape_key, 0) + token_counts.get(token, 0)

    for _, token_id, info in parsed:
        shape_rank[info.shape_key] = min(shape_rank.get(info.shape_key, token_id), token_id)

    return [
        Candidate(
            token=token,
            token_id=token_id,
            info=info,
            rank=token_id,
            count=token_counts.get(token) if token_counts else None,
            shape_count=shape_counts.get(info.shape_key) if token_counts else None,
            shape_rank=shape_rank[info.shape_key],
        )
        for token, token_id, info in parsed
    ]


CANDIDATES = _build_candidates()
CANDIDATE_BY_TOKEN = {candidate.token: candidate for candidate in CANDIDATES}
MAX_CANDIDATE_RANK = max((candidate.rank for candidate in CANDIDATES), default=1)
MAX_SHAPE_RANK = max((candidate.shape_rank for candidate in CANDIDATES), default=1)
SHAPE_COUNTS: dict[str, int] = {}
SHAPE_RANKS: dict[str, int] = {}
for candidate in CANDIDATES:
    if token_counts and candidate.count is not None:
        SHAPE_COUNTS[candidate.info.shape_key] = (
            SHAPE_COUNTS.get(candidate.info.shape_key, 0) + candidate.count
        )
    SHAPE_RANKS[candidate.info.shape_key] = min(
        SHAPE_RANKS.get(candidate.info.shape_key, candidate.rank),
        candidate.rank,
    )


def _is_ui_supported(candidate: Candidate) -> bool:
    info = candidate.info
    if info.bass is not None:
        return False
    if info.quality not in {"maj", "min", "dim", "aug", "sus2", "sus4", "no3d"}:
        return False
    if info.seventh not in {"none", "min7", "maj7", "dom7", "dim7"}:
        return False
    supported_tensions = {"9", "11", "13", "b9", "#9", "#11", "b13"}
    return all(tension in supported_tensions for tension in info.tensions)


def _build_pitch_only_candidates() -> list[Candidate]:
    """Full slot-product candidate vocabulary for pitch-only output.

    The pitch-only model returns 12 pitch probabilities, so these labels are
    display candidates only. They are generated from parsed chord parts rather
    than from the training chord-label vocabulary.
    """
    candidates: list[Candidate] = []
    generated_count = 0

    for slots in generate_chord_candidates():
        token = slots.token
        info = safe_parse_chord(token)
        if info is None:
            continue
        existing = CANDIDATE_BY_TOKEN.get(token)
        if existing is not None:
            candidate = Candidate(
                token=token,
                token_id=existing.token_id,
                info=info,
                rank=existing.rank,
                count=existing.count,
                shape_count=SHAPE_COUNTS.get(info.shape_key) if token_counts else None,
                shape_rank=SHAPE_RANKS.get(info.shape_key, existing.rank),
            )
            if _is_ui_supported(candidate):
                candidates.append(candidate)
            continue

        generated_count += 1
        rank = MAX_CANDIDATE_RANK + generated_count
        candidate = Candidate(
            token=token,
            token_id=-rank,
            info=info,
            rank=rank,
            count=None,
            shape_count=SHAPE_COUNTS.get(info.shape_key) if token_counts else None,
            shape_rank=SHAPE_RANKS.get(info.shape_key, rank),
        )
        if _is_ui_supported(candidate):
            candidates.append(candidate)

    return candidates


PITCH_ONLY_CANDIDATES = _build_pitch_only_candidates()
PITCH_ONLY_GENERATED_CANDIDATES = [
    candidate for candidate in PITCH_ONLY_CANDIDATES if candidate.token_id < 0
]


def _pitch12_shape_key(info: ChordInfo) -> str:
    if info.grammar_shape is not None:
        return info.grammar_shape
    tension_part = ",".join(info.tensions) if info.tensions else "none"
    return f"{info.quality}|perfect|{info.seventh}|{tension_part}"


def _load_pitch12_shape_counts(path: Path) -> tuple[dict[str, int], int]:
    if not path.exists():
        return {}, 0
    with open(path, encoding="utf-8") as file:
        raw_counts = json.load(file)

    shape_counts: dict[str, int] = {}
    total = 0
    for token, count_raw in raw_counts.items():
        info = safe_parse_chord(str(token))
        if info is None:
            continue
        count = int(count_raw)
        shape_key = _pitch12_shape_key(info)
        shape_counts[shape_key] = shape_counts.get(shape_key, 0) + count
        total += count
    return shape_counts, total


device = None
model = None
model_load_error: str | None = None
masked_model = None
masked_token_to_id: dict[str, int] | None = None
masked_pitch_table = None
masked_model_load_error: str | None = None
pitch_only_model = None
pitch_only_model_load_error: str | None = None
pitchclass2vec_models: dict[str, Pitchclass2VecMaskedModel] = {}
pitchclass2vec_token_to_id: dict[str, dict[str, int]] = {}
pitchclass2vec_pair_ids: dict[str, Any] = {}
pitchclass2vec_pair_mask: dict[str, Any] = {}
pitchclass2vec_load_errors: dict[str, str | None] = {}
pitch12_full_model = None
pitch12_full_model_load_error: str | None = None
pitch12_shape_counts: dict[str, int] = {}
pitch12_shape_total = 0
pitch12_shape_counts_source: str | None = None

if torch is not None and GPT2LMHeadModel is not None:
    try:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        model = GPT2LMHeadModel.from_pretrained(str(MODEL_DIR), local_files_only=True)
        model.to(device)
        model.eval()
    except Exception as exc:  # pragma: no cover - depends on local ML runtime.
        model = None
        model_load_error = str(exc)
elif torch is None:
    model_load_error = "torch is not available"
else:
    model_load_error = "transformers are not available"

if torch is not None and np is not None:
    masked_config_path = MASKED_MODEL_DIR / "config.json"
    masked_vocab_path = MASKED_MODEL_DIR / "vocab.json"
    masked_weights_path = MASKED_MODEL_DIR / "best_model.pt"
    if masked_config_path.exists() and masked_vocab_path.exists() and masked_weights_path.exists():
        try:
            if device is None:
                device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            with open(masked_config_path, encoding="utf-8") as file:
                masked_config = MaskedLabelPitchConfig(**json.load(file))
            with open(masked_vocab_path, encoding="utf-8") as file:
                masked_token_to_id = {str(key): int(value) for key, value in json.load(file).items()}
            masked_pitch_table = np.zeros((len(masked_token_to_id), 12), dtype=np.float32)
            for token, token_id in masked_token_to_id.items():
                info = safe_parse_chord(token)
                if info is not None:
                    masked_pitch_table[token_id] = np.asarray(info.pitch_vector, dtype=np.float32)

            masked_model = LabelPitchMaskedTransformer(masked_config).to(device)
            masked_model.load_state_dict(torch.load(masked_weights_path, map_location=device))
            masked_model.eval()
        except Exception as exc:  # pragma: no cover - depends on trained artifact.
            masked_model = None
            masked_model_load_error = str(exc)
    else:
        masked_model_load_error = f"masked Label+Pitch artifact not found at {MASKED_MODEL_DIR}"
elif torch is None:
    masked_model_load_error = "torch is not available"
elif np is None:
    masked_model_load_error = "numpy is not available"

if torch is not None and np is not None:
    pitch_only_config_path = PITCH_ONLY_MODEL_DIR / "config.json"
    pitch_only_weights_path = PITCH_ONLY_MODEL_DIR / "best_model.pt"
    if pitch_only_config_path.exists() and pitch_only_weights_path.exists():
        try:
            if device is None:
                device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            with open(pitch_only_config_path, encoding="utf-8") as file:
                pitch_only_config = MaskedPitchOnlyConfig(**json.load(file))
            pitch_only_model = PitchOnlyMaskedTransformer(pitch_only_config).to(device)
            pitch_only_model.load_state_dict(torch.load(pitch_only_weights_path, map_location=device))
            pitch_only_model.eval()
        except Exception as exc:  # pragma: no cover - depends on trained artifact.
            pitch_only_model = None
            pitch_only_model_load_error = str(exc)
    else:
        pitch_only_model_load_error = f"masked Pitch-only artifact not found at {PITCH_ONLY_MODEL_DIR}"
elif torch is None:
    pitch_only_model_load_error = "torch is not available"
elif np is None:
    pitch_only_model_load_error = "numpy is not available"

if torch is not None:
    pitch12_config_path = PITCH12_FULL_MODEL_DIR / "config.json"
    pitch12_weights_path = PITCH12_FULL_MODEL_DIR / "best_model.pt"
    pitch12_counts_path = PITCH12_FULL_MODEL_DIR / "token_counts_train.json"
    if pitch12_config_path.exists() and pitch12_weights_path.exists():
        try:
            if device is None:
                device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            with open(pitch12_config_path, encoding="utf-8") as file:
                pitch12_config_raw = json.load(file)
            pitch12_model_config = pitch12_config_raw.get("model", {})
            pitch12_full_model = Pitch12PairBiLSTMAttention(
                d_model=int(pitch12_model_config.get("d_model", 256)),
                layers=int(pitch12_model_config.get("layers", 2)),
                dropout=float(pitch12_model_config.get("dropout", 0.1)),
                output_dim=int(pitch12_model_config.get("output_dim", 12)),
            ).to(device)
            state = torch.load(pitch12_weights_path, map_location=device)
            if isinstance(state, dict) and "model_state" in state:
                state = state["model_state"]
            pitch12_full_model.load_state_dict(state)
            pitch12_full_model.eval()
            pitch12_shape_counts, pitch12_shape_total = _load_pitch12_shape_counts(pitch12_counts_path)
            pitch12_shape_counts_source = str(pitch12_counts_path) if pitch12_counts_path.exists() else None
        except Exception as exc:  # pragma: no cover - depends on trained artifact.
            pitch12_full_model = None
            pitch12_full_model_load_error = str(exc)
    else:
        pitch12_full_model_load_error = f"pitch12 full artifact not found at {PITCH12_FULL_MODEL_DIR}"
else:
    pitch12_full_model_load_error = "torch is not available"

if torch is not None and np is not None:
    for model_id, model_dir in PITCHCLASS2VEC_MODEL_DIRS.items():
        config_path = model_dir / "config.json"
        vocab_path = model_dir / "vocab.json"
        weights_path = model_dir / "best_model.pt"
        pair_ids_path = model_dir / "pair_ids.npy"
        pair_mask_path = model_dir / "pair_mask.npy"
        if not (
            config_path.exists()
            and vocab_path.exists()
            and weights_path.exists()
            and pair_ids_path.exists()
            and pair_mask_path.exists()
        ):
            pitchclass2vec_load_errors[model_id] = f"Pitchclass2vec artifact not found at {model_dir}"
            continue
        try:
            if device is None:
                device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            with open(config_path, encoding="utf-8") as file:
                pc2v_config = Pitchclass2VecConfig(**json.load(file))
            with open(vocab_path, encoding="utf-8") as file:
                pc2v_token_to_id = {str(key): int(value) for key, value in json.load(file).items()}
            pc2v_model = Pitchclass2VecMaskedModel(pc2v_config).to(device)
            pc2v_model.load_state_dict(torch.load(weights_path, map_location=device))
            pc2v_model.eval()
            pitchclass2vec_models[model_id] = pc2v_model
            pitchclass2vec_token_to_id[model_id] = pc2v_token_to_id
            pitchclass2vec_pair_ids[model_id] = np.load(pair_ids_path)
            pitchclass2vec_pair_mask[model_id] = np.load(pair_mask_path)
            pitchclass2vec_load_errors[model_id] = None
        except Exception as exc:  # pragma: no cover - depends on trained artifact.
            pitchclass2vec_load_errors[model_id] = str(exc)
elif torch is None:
    pitchclass2vec_load_errors = {model_id: "torch is not available" for model_id in PITCHCLASS2VEC_MODEL_DIRS}
elif np is None:
    pitchclass2vec_load_errors = {model_id: "numpy is not available" for model_id in PITCHCLASS2VEC_MODEL_DIRS}


def available_models() -> list[dict[str, Any]]:
    return [
        {
            "id": "replacement_rerank_v0",
            "name": "Replacement rerank v0",
            "description": "Uses label context, provisional pitch-set fit, and rootless rarity.",
            "uses_existing_checkpoint": model is not None,
            "is_final_masked_label_pitch": False,
        },
        {
            "id": "masked_label_pitch_v1",
            "name": "Masked Label+Pitch v1",
            "description": "Whole-chord masked model with label and pitch heads; uses pitch-head rescoring.",
            "uses_existing_checkpoint": masked_model is not None,
            "is_final_masked_label_pitch": True,
        },
        {
            "id": "masked_pitch_only_v1",
            "name": "Masked Pitch-only v1",
            "description": "Whole-chord masked model that consumes pitch-class vectors only and names candidates by pitch-set matching.",
            "uses_existing_checkpoint": pitch_only_model is not None,
            "is_final_masked_label_pitch": False,
        },
        {
            "id": PITCH12_FULL_MODEL_ID,
            "name": "Pitch12 full v1 epoch2",
            "description": "Full-data BiLSTM+Attention with Root x Absolute Pitch input and 12 absolute pitch outputs.",
            "uses_existing_checkpoint": pitch12_full_model is not None,
            "is_final_masked_label_pitch": False,
        },
        {
            "id": "pitchclass2vec_transformer_v1",
            "name": "Pitchclass2vec Transformer v1",
            "description": "Whole-chord masked Transformer using learned Root x Absolute Pitch pair embeddings.",
            "uses_existing_checkpoint": "pitchclass2vec_transformer_v1" in pitchclass2vec_models,
            "is_final_masked_label_pitch": False,
        },
        {
            "id": "pitchclass2vec_bilstm_attention_v1",
            "name": "Pitchclass2vec BiLSTM+Attention v1",
            "description": "Whole-chord masked BiLSTM with attention using learned Root x Absolute Pitch pair embeddings.",
            "uses_existing_checkpoint": "pitchclass2vec_bilstm_attention_v1" in pitchclass2vec_models,
            "is_final_masked_label_pitch": False,
        },
        {
            "id": "next_chord_gpt2_label",
            "name": "Next-chord GPT-2 label-only",
            "description": "Existing left-context next-chord baseline.",
            "uses_existing_checkpoint": model is not None,
            "is_final_masked_label_pitch": False,
        },
        {
            "id": "context_bigram_baseline",
            "name": "Bidirectional context count",
            "description": "Full-train bidirectional bigram baseline for masked replacement.",
            "uses_existing_checkpoint": context_baseline is not None,
            "is_final_masked_label_pitch": False,
        },
        {
            "id": "pitch_neighbor_baseline",
            "name": "Pitch-neighbor baseline",
            "description": "Deterministic baseline from neighboring pitch sets only.",
            "uses_existing_checkpoint": False,
            "is_final_masked_label_pitch": False,
        },
    ]


def runtime_status() -> dict[str, Any]:
    return {
        "import_errors": import_errors,
        "model_loaded": model is not None,
        "model_load_error": model_load_error,
        "candidate_count": len(CANDIDATES),
        "grammar_candidate_count": len(PITCH_ONLY_CANDIDATES),
        "grammar_generated_candidate_count": len(PITCH_ONLY_GENERATED_CANDIDATES),
        "vocab_size": len(token_to_id),
        "token_counts_available": bool(token_counts),
        "context_baseline_loaded": context_baseline is not None,
        "context_baseline_error": context_baseline_error,
        "masked_label_pitch_loaded": masked_model is not None,
        "masked_label_pitch_dir": str(MASKED_MODEL_DIR),
        "masked_label_pitch_error": masked_model_load_error,
        "masked_pitch_only_loaded": pitch_only_model is not None,
        "masked_pitch_only_dir": str(PITCH_ONLY_MODEL_DIR),
        "masked_pitch_only_error": pitch_only_model_load_error,
        "masked_pitch_only_generated_candidate_count": len(PITCH_ONLY_GENERATED_CANDIDATES),
        "pitch12_full_loaded": pitch12_full_model is not None,
        "pitch12_full_model_id": PITCH12_FULL_MODEL_ID,
        "pitch12_full_dir": str(PITCH12_FULL_MODEL_DIR),
        "pitch12_full_error": pitch12_full_model_load_error,
        "pitch12_shape_counts_available": bool(pitch12_shape_counts),
        "pitch12_shape_counts_source": pitch12_shape_counts_source,
        "pitch12_shape_count_total": pitch12_shape_total,
        "pitchclass2vec_loaded": {
            model_id: model_id in pitchclass2vec_models
            for model_id in PITCHCLASS2VEC_MODEL_DIRS
        },
        "pitchclass2vec_dirs": {
            model_id: str(model_dir)
            for model_id, model_dir in PITCHCLASS2VEC_MODEL_DIRS.items()
        },
        "pitchclass2vec_errors": pitchclass2vec_load_errors,
    }


def _normalize_chord_tokens(chords: list[Any]) -> list[str]:
    tokens: list[str] = []
    for chord in chords:
        if isinstance(chord, str):
            tokens.append(chord.strip())
            continue

        if isinstance(chord, dict):
            root = str(chord.get("root", "")).strip()
            tensions = chord.get("tensions") or []
            if not root:
                tokens.append("")
                continue
            if {"third", "fifth", "seventh"}.issubset(chord.keys()):
                try:
                    tokens.append(
                        parts_to_label(
                            root=root,
                            third=str(chord.get("third") or "maj"),
                            fifth=str(chord.get("fifth") or "perfect"),
                            seventh=str(chord.get("seventh") or "none"),
                            tensions=[str(tension) for tension in tensions],
                        )
                    )
                except ValueError:
                    tokens.append("")
                continue

            quality = str(chord.get("quality", "")).strip()
            if not quality:
                tokens.append("")
                continue
            tokens.append(_ui_chord_to_model_token(root, quality, tensions))
            continue

        tokens.append("")
    return tokens


def _ui_chord_to_model_token(root: str, quality: str, tensions: list[str]) -> str:
    model_root = root.replace("#", "s")
    tension_set = {str(tension) for tension in tensions}
    extension_tensions = tension_set - {"b5", "#5"}
    fifth_suffix = "b5" if "b5" in tension_set else "#5" if "#5" in tension_set else ""

    def dominant_extension() -> str:
        if "13" in extension_tensions and "b9" in extension_tensions:
            return "13b9" + fifth_suffix
        if "b13" in extension_tensions:
            return "13b" + fifth_suffix
        if "13" in extension_tensions:
            return "13" + fifth_suffix
        if "#11" in extension_tensions:
            return "11s" + fifth_suffix
        if "11" in extension_tensions:
            return "11" + fifth_suffix
        if "#9" in extension_tensions:
            return "7s9" + fifth_suffix
        if "b9" in extension_tensions:
            return "7b9" + fifth_suffix
        if "9" in extension_tensions:
            return "9" + fifth_suffix
        return "7" + fifth_suffix

    def plain_extension(prefix: str) -> str:
        if "11" in extension_tensions and "b13" in extension_tensions:
            return f"{prefix}1113b{fifth_suffix}"
        if "13" in extension_tensions and "#11" in extension_tensions:
            return f"{prefix}1311s{fifth_suffix}"
        if "9" in extension_tensions and "#11" in extension_tensions:
            return f"{prefix}911s{fifth_suffix}"
        if "b13" in extension_tensions:
            return f"{prefix}13b{fifth_suffix}"
        if "13" in extension_tensions:
            return f"{prefix}13{fifth_suffix}"
        if "11" in extension_tensions or "#11" in extension_tensions:
            return f"{prefix}11{fifth_suffix}" if "11" in extension_tensions else f"{prefix}11s{fifth_suffix}"
        if "9" in extension_tensions:
            return f"{prefix}9{fifth_suffix}"
        if "#9" in extension_tensions:
            return f"{prefix}#9{fifth_suffix}"
        if "b9" in extension_tensions:
            return f"{prefix}b9{fifth_suffix}"
        return prefix + fifth_suffix

    candidates: list[str]
    if quality == "dim" and extension_tensions == {"13"} and not fifth_suffix:
        candidates = [model_root + "dim7"]
    elif quality == "maj" and extension_tensions == {"13"} and not fifth_suffix:
        candidates = [model_root + "6", model_root + "add13"]
    elif quality == "min" and extension_tensions == {"13"} and not fifth_suffix:
        candidates = [model_root + "min6", model_root + "minadd13"]
    elif quality == "maj":
        candidates = [model_root] if not tension_set else [
            model_root + "add" + plain_extension(""),
            model_root + plain_extension(""),
        ]
    elif quality == "7":
        candidates = [model_root + dominant_extension()]
    elif quality == "maj7":
        candidates = [model_root + "maj7"] if not tension_set else [model_root + plain_extension("maj")]
    elif quality == "min":
        candidates = [model_root + "min"] if not tension_set else [
            model_root + "minadd" + plain_extension(""),
            model_root + plain_extension("min"),
        ]
    elif quality == "min7":
        candidates = [model_root + "min7"] if not tension_set else [model_root + plain_extension("min")]
    elif quality == "7sus2":
        candidates = [model_root + "7sus2"] if not tension_set else [model_root + "7sus2" + plain_extension("add")]
    elif quality == "7sus4":
        candidates = [model_root + "7sus4"] if not tension_set else [model_root + "7sus4" + plain_extension("add")]
    elif quality == "sus2":
        candidates = [model_root + "sus2"] if not tension_set else [model_root + "sus2add" + plain_extension("")]
    elif quality == "sus4":
        candidates = [model_root + "sus4"] if not tension_set else [model_root + "sus4add" + plain_extension("")]
    elif quality == "no3d":
        candidates = [model_root + "no3d"] if not tension_set else [model_root + "no3dadd" + plain_extension("")]
    else:
        candidates = [model_root + quality]

    for candidate in candidates:
        if candidate in token_to_id:
            return candidate
    return candidates[0]


def _encode_context(chords: list[str]) -> list[int]:
    ids = [START_ID]
    for chord in chords:
        if chord:
            ids.append(token_to_id.get(chord, UNK_ID))

    if len(ids) > SEQ_LEN:
        ids = [START_ID] + ids[-(SEQ_LEN - 1) :]
    return ids


def _model_next_probabilities(chords: list[str]) -> dict[str, float]:
    if model is None or torch is None or device is None:
        return _context_probabilities(chords, [])

    ids = _encode_context(chords)
    input_ids = torch.tensor([ids], dtype=torch.long, device=device)
    attention_mask = torch.ones_like(input_ids)

    with torch.inference_mode():
        output = model(input_ids=input_ids, attention_mask=attention_mask)

    logits = output.logits[0, -1].clone()
    for blocked_id in SPECIAL_IDS:
        logits[blocked_id] = -float("inf")

    probabilities = torch.softmax(logits, dim=-1)
    return {
        candidate.token: float(probabilities[candidate.token_id].item())
        for candidate in CANDIDATES
    }


def _masked_label_pitch_prediction(
    tokens: list[str],
    selected_index: int,
) -> tuple[dict[str, float], list[float] | None]:
    if (
        masked_model is None
        or masked_token_to_id is None
        or masked_pitch_table is None
        or torch is None
        or device is None
    ):
        return _context_probabilities(tokens[:selected_index], tokens[selected_index + 1 :]), None

    if selected_index >= len(tokens):
        return _context_probabilities(tokens, []), None

    max_tokens = SEQ_LEN - 1
    window_start = max(0, min(selected_index - (max_tokens // 2), max(0, len(tokens) - max_tokens)))
    window_tokens = tokens[window_start : window_start + max_tokens]
    local_selected_index = selected_index - window_start
    mask_position = local_selected_index + 1

    pad_id = masked_token_to_id["<pad>"]
    start_id = masked_token_to_id["<start>"]
    unk_id = masked_token_to_id["<unk>"]
    mask_id = masked_token_to_id["<mask>"]
    end_id = masked_token_to_id.get("<end>")

    ids = [start_id] + [masked_token_to_id.get(token, unk_id) for token in window_tokens]
    ids[mask_position] = mask_id
    attention = [1] * len(ids)
    while len(ids) < SEQ_LEN:
        ids.append(pad_id)
        attention.append(0)
    ids = ids[:SEQ_LEN]
    attention = attention[:SEQ_LEN]

    input_ids = torch.tensor([ids], dtype=torch.long, device=device)
    attention_mask = torch.tensor([attention], dtype=torch.long, device=device)
    pitch_inputs_np = masked_pitch_table[np.asarray(ids, dtype=np.int64)].copy()
    pitch_inputs_np[mask_position] = 0.0
    pitch_inputs = torch.from_numpy(pitch_inputs_np[None, ...]).to(device=device, dtype=torch.float32)

    with torch.inference_mode():
        output = masked_model(
            input_ids=input_ids,
            pitch_inputs=pitch_inputs,
            attention_mask=attention_mask,
        )

    logits = output["label_logits"][0, mask_position].clone()
    blocked_tokens = ["<pad>", "<start>", "<unk>", "<mask>"]
    if end_id is not None:
        blocked_tokens.append("<end>")
    for token in blocked_tokens:
        token_id = masked_token_to_id.get(token)
        if token_id is not None:
            logits[token_id] = -float("inf")

    probabilities_tensor = torch.softmax(logits, dim=-1)
    pitch_probs = torch.sigmoid(output["pitch_logits"][0, mask_position]).detach().cpu().tolist()
    probabilities = {
        candidate.token: float(probabilities_tensor[masked_token_to_id[candidate.token]].item())
        for candidate in CANDIDATES
        if candidate.token in masked_token_to_id
    }
    return probabilities, [float(value) for value in pitch_probs]


def _pitchclass2vec_prediction(tokens: list[str], selected_index: int, model_id: str) -> dict[str, float]:
    if (
        model_id not in pitchclass2vec_models
        or model_id not in pitchclass2vec_token_to_id
        or model_id not in pitchclass2vec_pair_ids
        or model_id not in pitchclass2vec_pair_mask
        or torch is None
        or np is None
        or device is None
    ):
        return _context_probabilities(tokens[:selected_index], tokens[selected_index + 1 :])

    if selected_index >= len(tokens):
        tokens = [*tokens, ""]
        selected_index = len(tokens) - 1

    pc2v_model = pitchclass2vec_models[model_id]
    pc2v_token_to_id = pitchclass2vec_token_to_id[model_id]
    pc2v_pair_ids = pitchclass2vec_pair_ids[model_id]
    pc2v_pair_mask = pitchclass2vec_pair_mask[model_id]
    config = pc2v_model.config

    max_tokens = config.seq_len - 1
    window_start = max(0, min(selected_index - (max_tokens // 2), max(0, len(tokens) - max_tokens)))
    window_tokens = tokens[window_start : window_start + max_tokens]
    local_selected_index = selected_index - window_start
    mask_position = local_selected_index + 1

    ids = [config.start_id] + [
        pc2v_token_to_id.get(token, config.unk_id) if token else config.unk_id
        for token in window_tokens
    ]
    ids[mask_position] = config.mask_id
    attention = [1] * len(ids)
    while len(ids) < config.seq_len:
        ids.append(config.pad_id)
        attention.append(0)
    ids = ids[: config.seq_len]
    attention = attention[: config.seq_len]

    ids_np = np.asarray(ids, dtype=np.int64)
    input_ids = torch.tensor([ids], dtype=torch.long, device=device)
    pair_ids = torch.tensor(pc2v_pair_ids[ids_np][None, ...], dtype=torch.long, device=device)
    pair_mask = torch.tensor(pc2v_pair_mask[ids_np][None, ...], dtype=torch.bool, device=device)
    attention_mask = torch.tensor([attention], dtype=torch.long, device=device)

    with torch.inference_mode():
        output = pc2v_model(
            input_ids=input_ids,
            pair_ids=pair_ids,
            pair_mask=pair_mask,
            attention_mask=attention_mask,
        )
        logits = output["label_logits"][0, mask_position].clone()
        for token in ("<pad>", "<start>", "<unk>", "<end>", "<mask>"):
            token_id = pc2v_token_to_id.get(token)
            if token_id is not None:
                logits[token_id] = -float("inf")
        probabilities_tensor = torch.softmax(logits, dim=-1)

    return {
        candidate.token: float(probabilities_tensor[pc2v_token_to_id[candidate.token]].item())
        for candidate in CANDIDATES
        if candidate.token in pc2v_token_to_id
    }


def _masked_pitch_only_prediction(tokens: list[str], selected_index: int) -> list[float] | None:
    if pitch_only_model is None or torch is None or device is None or np is None:
        return None

    if selected_index >= len(tokens):
        tokens = [*tokens, ""]
        selected_index = len(tokens) - 1

    max_tokens = SEQ_LEN - 1
    window_start = max(0, min(selected_index - (max_tokens // 2), max(0, len(tokens) - max_tokens)))
    window_tokens = tokens[window_start : window_start + max_tokens]
    local_selected_index = selected_index - window_start
    mask_position = local_selected_index + 1

    zero_pitch = [0.0] * 12
    pitch_rows = [zero_pitch]
    attention = [1]
    for index, token in enumerate(window_tokens):
        if index == local_selected_index:
            pitch_rows.append(zero_pitch)
            attention.append(1)
            continue
        info = safe_parse_chord(token)
        if info is None:
            pitch_rows.append(zero_pitch)
            attention.append(0)
            continue
        pitch_rows.append([float(value) for value in info.pitch_vector])
        attention.append(1)

    while len(pitch_rows) < SEQ_LEN:
        pitch_rows.append(zero_pitch)
        attention.append(0)
    pitch_rows = pitch_rows[:SEQ_LEN]
    attention = attention[:SEQ_LEN]

    pitch_inputs = torch.tensor([pitch_rows], dtype=torch.float32, device=device)
    attention_mask = torch.tensor([attention], dtype=torch.long, device=device)

    with torch.inference_mode():
        output = pitch_only_model(
            pitch_inputs=pitch_inputs,
            attention_mask=attention_mask,
        )

    pitch_probs = torch.sigmoid(output["pitch_logits"][0, mask_position]).detach().cpu().tolist()
    return [float(value) for value in pitch_probs]


def _context_probabilities(left: list[str], right: list[str]) -> dict[str, float]:
    if context_baseline is None or np is None:
        return _rank_prior_probabilities()

    vocab_size = len(token_to_id)
    alpha = context_baseline["alpha"]
    unigram = context_baseline["unigram"]
    score = np.log((unigram + alpha) / (unigram.sum() + alpha * vocab_size))

    if left:
        prev_id = token_to_id.get(left[-1], UNK_ID)
        row = context_baseline["forward"][prev_id]
        score += np.log((row + alpha) / (row.sum() + alpha * vocab_size))

    if right:
        next_id = token_to_id.get(right[0], UNK_ID)
        row = context_baseline["backward"][next_id]
        score += np.log((row + alpha) / (row.sum() + alpha * vocab_size))

    blocked = context_baseline["blocked"]
    score = score.copy()
    score[blocked] = -np.inf
    finite = np.isfinite(score)
    max_score = np.max(score[finite]) if finite.any() else 0.0
    probs = np.exp(score - max_score)
    probs[~finite] = 0.0
    total = probs.sum()
    if total <= 0:
        return _rank_prior_probabilities()
    probs /= total
    return {candidate.token: float(probs[candidate.token_id]) for candidate in CANDIDATES}


def _rank_prior_probabilities() -> dict[str, float]:
    # Frequency counts are not available in the checked-in artifacts yet. Vocab
    # order is therefore used as a weak popularity proxy.
    weights = {candidate.token: 1.0 / max(candidate.rank, 1) for candidate in CANDIDATES}
    total = sum(weights.values()) or 1.0
    return {token: weight / total for token, weight in weights.items()}


def _expected_pitch(probabilities: dict[str, float], top_n: int = 160) -> list[float]:
    expected = [0.0] * 12
    total = 0.0
    ranked = sorted(probabilities.items(), key=lambda item: item[1], reverse=True)[:top_n]
    for token, probability in ranked:
        candidate = CANDIDATE_BY_TOKEN.get(token)
        if candidate is None:
            continue
        total += probability
        for index, value in enumerate(candidate.info.pitch_vector):
            expected[index] += probability * value

    if total <= 0:
        return [0.0] * 12
    return [value / total for value in expected]


def _blend_pitch_vectors(vectors: list[tuple[list[float], float]]) -> list[float]:
    out = [0.0] * 12
    total_weight = 0.0
    for vector, weight in vectors:
        if weight <= 0:
            continue
        total_weight += weight
        for index, value in enumerate(vector):
            out[index] += float(value) * weight

    if total_weight <= 0:
        return [0.0] * 12
    return [min(max(value / total_weight, 0.001), 0.999) for value in out]


def _pitch_for_token(token: str | None) -> list[float] | None:
    if not token:
        return None
    info = safe_parse_chord(token)
    if info is None:
        return None
    return [float(value) for value in info.pitch_vector]


def _desired_pitch(
    probabilities: dict[str, float],
    left: list[str],
    right: list[str],
    mode: str,
) -> list[float]:
    if mode == "pitch_neighbor_baseline":
        model_pitch = None
    else:
        model_pitch = _expected_pitch(probabilities)

    vectors: list[tuple[list[float], float]] = []
    if model_pitch is not None:
        vectors.append((model_pitch, 0.7))

    prev_pitch = _pitch_for_token(left[-1] if left else None)
    if prev_pitch is not None:
        vectors.append((prev_pitch, 0.12))

    next_pitch = _pitch_for_token(right[0] if right else None)
    if next_pitch is not None:
        vectors.append((next_pitch, 0.13))

    return _blend_pitch_vectors(vectors)


def _pitch_log_likelihood(desired_pitch: list[float], candidate: Candidate) -> float:
    eps = 1e-4
    total = 0.0
    for desirability, has_pitch in zip(desired_pitch, candidate.info.pitch_vector):
        q = min(max(float(desirability), eps), 1.0 - eps)
        if has_pitch:
            total += math.log(q)
        else:
            total += math.log(1.0 - q)
    return total / 12.0


def _rank_normalize(values: dict[str, float], higher_is_better: bool = True) -> dict[str, float]:
    if not values:
        return {}
    ranked = sorted(values.items(), key=lambda item: item[1], reverse=higher_is_better)
    if len(ranked) == 1:
        return {ranked[0][0]: 1.0}
    denom = len(ranked) - 1
    return {token: 1.0 - (rank / denom) for rank, (token, _) in enumerate(ranked)}


def _softmax_normalize(values: dict[str, float]) -> dict[str, float]:
    if not values:
        return {}
    finite_values = [value for value in values.values() if math.isfinite(value)]
    if not finite_values:
        return {token: 0.0 for token in values}
    max_value = max(finite_values)
    weights = {
        token: math.exp(value - max_value) if math.isfinite(value) else 0.0
        for token, value in values.items()
    }
    total = sum(weights.values())
    if total <= 0:
        return {token: 0.0 for token in values}
    return {token: weight / total for token, weight in weights.items()}


def _candidate_rarity(candidate: Candidate) -> float:
    if candidate.shape_count is not None:
        # Count-based rarity will be wired once token_counts.json is produced.
        return 1.0 / math.sqrt(max(candidate.shape_count, 1))
    return candidate.shape_rank / max(MAX_SHAPE_RANK, 1)


def _filter_candidates(min_frequency: int, include_generated: bool = False) -> list[Candidate]:
    source = PITCH_ONLY_CANDIDATES if include_generated else CANDIDATES
    base = [candidate for candidate in source if _is_ui_supported(candidate)]
    if include_generated and token_counts:
        base = [candidate for candidate in base if (candidate.shape_count or 0) > 0]
    if min_frequency <= 0 or not token_counts:
        return base
    return [
        candidate
        for candidate in base
        if (candidate.shape_count or 0) >= min_frequency
    ]


def _root_filter_pc(root_filter: str | None) -> int | None:
    if root_filter is None:
        return None
    root = str(root_filter).strip()
    if not root:
        return None
    return ROOT_TO_PC.get(root.replace("#", "s"), ROOT_TO_PC.get(root))


def _candidate_identity(candidate: Candidate) -> tuple[int, str, int | None]:
    return (
        candidate.info.root_pc,
        _pitch12_shape_key(candidate.info),
        candidate.info.bass_pc,
    )


def _token_identity(token: str | None) -> tuple[int, str, int | None] | None:
    if not token:
        return None
    info = safe_parse_chord(token)
    if info is None:
        return None
    return (
        info.root_pc,
        _pitch12_shape_key(info),
        info.bass_pc,
    )


def _excluded_recommendation_identities(tokens: list[str], selected_index: int) -> set[tuple[int, str, int | None]]:
    exclude_tokens: list[str | None] = []
    if selected_index - 1 >= 0:
        exclude_tokens.append(tokens[selected_index - 1])
    if selected_index < len(tokens):
        exclude_tokens.append(tokens[selected_index])
    if selected_index + 1 < len(tokens):
        exclude_tokens.append(tokens[selected_index + 1])
    return {
        identity
        for identity in (_token_identity(token) for token in exclude_tokens)
        if identity is not None
    }


def _candidate_allowed(
    candidate: Candidate,
    root_filter_pc: int | None,
    excluded_identities: set[tuple[int, str, int | None]],
) -> bool:
    if root_filter_pc is not None and candidate.info.root_pc != root_filter_pc:
        return False
    return _candidate_identity(candidate) not in excluded_identities


def _candidate_pitch_signature(candidate: Candidate) -> tuple[int, ...]:
    return tuple(int(value) for value in candidate.info.pitch_vector)


def _hard_pitch_signature(
    pitch_probabilities: list[float],
    threshold: float = 0.5,
    min_notes: int = 3,
    max_notes: int = 6,
) -> tuple[int, ...]:
    selected = {index for index, value in enumerate(pitch_probabilities) if value >= threshold}
    ranked = sorted(range(12), key=lambda index: pitch_probabilities[index], reverse=True)

    if len(selected) < min_notes:
        selected.update(ranked[:min_notes])
    if len(selected) > max_notes:
        selected = set(ranked[:max_notes])

    return tuple(1 if index in selected else 0 for index in range(12))


def _label_complexity(candidate: Candidate) -> tuple[int, int, int]:
    info = candidate.info
    seventh_cost = 0 if info.seventh == "none" else 1
    return (len(info.tensions), seventh_cost, len(candidate.token))


def _select_pitch_only_label(candidates: list[Candidate]) -> Candidate:
    """Resolve one display label for a pitch set.

    This is only a naming rule for pitch-only output. It is intentionally not a
    model input, and generated labels are used only when the vocab has no match.
    """
    return sorted(
        candidates,
        key=lambda candidate: (
            candidate.token_id < 0,
            -(candidate.shape_count or 0),
            -(candidate.count or 0),
            _label_complexity(candidate),
            candidate.rank,
            candidate.token,
        ),
    )[0]


def _pitch12_shape_count(candidate: Candidate) -> int:
    if not pitch12_shape_counts:
        return 0
    return int(pitch12_shape_counts.get(_pitch12_shape_key(candidate.info), 0))


def _filter_pitch12_candidates(min_frequency: int) -> list[Candidate]:
    base = [candidate for candidate in PITCH_ONLY_CANDIDATES if _is_ui_supported(candidate)]
    if min_frequency <= 0:
        return base
    return [
        candidate
        for candidate in base
        if _pitch12_shape_count(candidate) >= min_frequency
    ]


def _select_pitch12_label(candidates: list[Candidate]) -> Candidate:
    return sorted(
        candidates,
        key=lambda candidate: (
            -_pitch12_shape_count(candidate),
            candidate.token_id < 0,
            _label_complexity(candidate),
            candidate.rank,
            candidate.token,
        ),
    )[0]


def _pitch_classes(vector: tuple[int, ...] | list[float]) -> list[int]:
    return [index for index, value in enumerate(vector) if int(value)]


def _nearest_pitch_distance(pitch_class: int, vector: tuple[int, ...]) -> int | None:
    active = _pitch_classes(vector)
    if not active:
        return None
    return min(
        min((pitch_class - other) % 12, (other - pitch_class) % 12)
        for other in active
    )


def _voice_leading_neighbor_count(
    candidate: Candidate,
    left_info: ChordInfo | None,
    right_info: ChordInfo | None,
) -> int:
    count = 0
    for pitch_class in _pitch_classes(candidate.info.pitch_vector):
        has_neighbor = False
        for neighbor in (left_info, right_info):
            if neighbor is None:
                continue
            distance = _nearest_pitch_distance(pitch_class, neighbor.pitch_vector)
            if distance == 1:
                has_neighbor = True
        if has_neighbor:
            count += 1
    return count


def _pitch12_candidate_score(
    pitch_probabilities: list[float],
    candidate: Candidate,
    left_info: ChordInfo | None,
    right_info: ChordInfo | None,
) -> dict[str, float]:
    pitch_term = sum(
        float(pitch_probabilities[index]) ** 2
        for index, has_pitch in enumerate(candidate.info.pitch_vector)
        if has_pitch
    )
    note_count = float(sum(candidate.info.pitch_vector))
    voice_leading_count = float(_voice_leading_neighbor_count(candidate, left_info, right_info))
    shape_count = float(_pitch12_shape_count(candidate))
    shape_denominator = float(pitch12_shape_total) + PITCH12_SHAPE_PRIOR_SMOOTHING
    shape_probability = (shape_count + 1.0) / max(shape_denominator, 1.0)
    shape_log_probability = math.log(shape_probability)
    score = pitch_term - 0.3 * note_count + 0.4 * voice_leading_count + 0.1 * shape_log_probability
    return {
        "score": score,
        "pitch_term": pitch_term,
        "note_count": note_count,
        "voice_leading_count": voice_leading_count,
        "shape_count": shape_count,
        "shape_log_probability": shape_log_probability,
    }


def _pitch12_group_key(candidate: Candidate) -> tuple[str, str]:
    shape_key = _pitch12_shape_key(candidate.info)
    third = shape_key.split("|", 1)[0] if shape_key else candidate.info.quality
    if third == "no3d":
        third = "no3rd"
    return candidate.info.root, third


def _diversity_select(
    rows: list[dict[str, Any]],
    top_k: int,
    delta: float = PITCH12_DIVERSITY_DELTA,
) -> list[dict[str, Any]]:
    pool = [dict(row) for row in rows]
    selected: list[dict[str, Any]] = []
    group_counts: dict[tuple[str, str], int] = {}
    for _ in range(min(top_k, len(pool))):
        best_index = max(
            range(len(pool)),
            key=lambda index: (
                float(pool[index]["score"])
                - delta * group_counts.get(tuple(pool[index]["diversity_group"]), 0),
                float(pool[index]["score"]),
                -int(pool[index].get("original_rank", 0)),
            ),
        )
        chosen = pool.pop(best_index)
        group_key = tuple(chosen["diversity_group"])
        chosen["selection_penalty_count"] = group_counts.get(group_key, 0)
        chosen["selection_score"] = float(chosen["score"]) - delta * chosen["selection_penalty_count"]
        group_counts[group_key] = group_counts.get(group_key, 0) + 1
        selected.append(chosen)
    return selected


def _pitch12_full_prediction(tokens: list[str], selected_index: int) -> list[float] | None:
    if pitch12_full_model is None or torch is None or device is None:
        return None

    if selected_index >= len(tokens):
        tokens = [*tokens, ""]
        selected_index = len(tokens) - 1

    max_tokens = PITCH12_FULL_SEQ_LEN
    window_start = max(0, min(selected_index - (max_tokens // 2), max(0, len(tokens) - max_tokens)))
    window_tokens = tokens[window_start : window_start + max_tokens]
    local_selected_index = selected_index - window_start
    max_pairs = 1
    encoded_pairs: list[list[int]] = []
    encoded_mask: list[list[bool]] = []
    attention: list[bool] = []

    for index, token in enumerate(window_tokens):
        if index == local_selected_index:
            pairs = [MASK_PAIR_ID]
            mask = [True]
            is_visible = True
        else:
            info = safe_parse_chord(token)
            pairs = pair_ids_for_info(info) if info is not None else []
            mask = [True] * len(pairs)
            is_visible = bool(pairs)
        max_pairs = max(max_pairs, len(pairs), 1)
        encoded_pairs.append(pairs)
        encoded_mask.append(mask)
        attention.append(is_visible)

    pair_rows: list[list[int]] = []
    pair_mask_rows: list[list[bool]] = []
    for pairs, mask in zip(encoded_pairs, encoded_mask):
        row = [*pairs, *([PAD_PAIR_ID] * (max_pairs - len(pairs)))]
        mask_row = [*mask, *([False] * (max_pairs - len(mask)))]
        pair_rows.append(row)
        pair_mask_rows.append(mask_row)

    pair_ids = torch.tensor([pair_rows], dtype=torch.long, device=device)
    pair_mask = torch.tensor([pair_mask_rows], dtype=torch.bool, device=device)
    lengths = torch.tensor([len(window_tokens)], dtype=torch.long, device=device)
    attention_mask = torch.tensor([attention], dtype=torch.bool, device=device)

    with torch.inference_mode():
        logits = pitch12_full_model(pair_ids, pair_mask, lengths, attention_mask)
    pitch_probabilities = torch.sigmoid(logits[0, local_selected_index]).detach().cpu().tolist()
    return [float(value) for value in pitch_probabilities]


def _recommend_pitch12_full(
    tokens: list[str],
    selected_index: int,
    top_k: int,
    min_frequency: int,
    requested_model_id: str,
    warnings: list[str],
    root_filter: str | None,
) -> dict[str, Any]:
    left = [token for token in tokens[:selected_index] if token]
    selected_token = tokens[selected_index] if selected_index < len(tokens) else None
    right = [token for token in tokens[selected_index + 1 :] if token]
    pitch_probabilities = _pitch12_full_prediction(tokens, selected_index)

    if pitch_probabilities is None:
        warnings.append("pitch12_full_v1_not_loaded_using_pitch_neighbor_fallback")
        fallback = recommend_chords(
            chords=tokens,
            top_k=top_k,
            selected_index=selected_index,
            model_id="pitch_neighbor_baseline",
            gamma=0.0,
            min_frequency=min_frequency,
            root_filter=root_filter,
        )
        fallback["model"] = PITCH12_FULL_MODEL_ID
        fallback["warnings"] = [*warnings, *fallback.get("warnings", [])]
        return fallback

    root_filter_pc = _root_filter_pc(root_filter)
    if root_filter and root_filter_pc is None:
        warnings.append(f"invalid_root_filter_ignored:{root_filter}")
    excluded_identities = _excluded_recommendation_identities(tokens, selected_index)
    candidates = [
        candidate
        for candidate in _filter_pitch12_candidates(min_frequency)
        if _candidate_allowed(candidate, root_filter_pc, excluded_identities)
    ]
    if min_frequency > 0 and not pitch12_shape_counts:
        warnings.append("minimum_frequency_not_applied_pitch12_shape_counts_missing")
    pitch_groups: dict[tuple[int, ...], list[Candidate]] = {}
    for candidate in candidates:
        pitch_groups.setdefault(_candidate_pitch_signature(candidate), []).append(candidate)
    pool = [_select_pitch12_label(group) for group in pitch_groups.values()]

    left_info = safe_parse_chord(left[-1]) if left else None
    right_info = safe_parse_chord(right[0]) if right else None
    rows: list[dict[str, Any]] = []
    for candidate in pool:
        score_parts = _pitch12_candidate_score(pitch_probabilities, candidate, left_info, right_info)
        rows.append(
            {
                "chord": candidate.token,
                "probability": 0.0,
                "score": score_parts["score"],
                "context_score": None,
                "match_score": score_parts["score"],
                "pitch_score": score_parts["pitch_term"],
                "pitch_term": score_parts["pitch_term"],
                "note_count": score_parts["note_count"],
                "voice_leading_count": score_parts["voice_leading_count"],
                "shape_count": score_parts["shape_count"],
                "shape_log_probability": score_parts["shape_log_probability"],
                "rarity_score": None,
                "shape": _pitch12_shape_key(candidate.info),
                "label_source": "generated" if candidate.token_id < 0 else "vocab",
                "diversity_group": list(_pitch12_group_key(candidate)),
                "original_rank": 0,
            }
        )

    rows.sort(key=lambda item: item["score"], reverse=True)
    for rank, row in enumerate(rows, start=1):
        row["original_rank"] = rank

    probabilities = _softmax_normalize({row["chord"]: float(row["score"]) for row in rows})
    for row in rows:
        row["probability"] = probabilities.get(row["chord"], 0.0)

    selected_rows = _diversity_select(rows, top_k, PITCH12_DIVERSITY_DELTA)
    return {
        "model": PITCH12_FULL_MODEL_ID,
        "recommendations": selected_rows,
        "runtime": runtime_status(),
        "settings": {
            "gamma": None,
            "gamma_usage": "display_range_only_in_ui",
            "min_frequency": int(min_frequency),
            "candidate_pool_size": len(pool),
            "root_filter": root_filter if root_filter_pc is not None else None,
            "excluded_same_as_left_selected_right": True,
            "excluded_identity_count": len(excluded_identities),
            "selected_index": selected_index,
            "uses_right_neighbor_pitch": bool(right),
            "uses_right_context": bool(right),
            "selected_token": selected_token,
            "selected_token_used_for_scoring": False,
            "requested_model_id": requested_model_id,
            "probability_source": "softmax_over_fixed_pitch12_candidate_scores",
            "pitch12_score_function": "sum(p_i^2 for candidate notes) - 0.3*note_count + 0.4*corrected_neighbor_semitone_count + 0.1*logP(shape)",
            "pitch12_shape_prior_source": pitch12_shape_counts_source,
            "pitch12_pitch_probability_sum": sum(pitch_probabilities),
            "pitch12_pitch_probabilities": pitch_probabilities,
            "root_third_diversity_delta": PITCH12_DIVERSITY_DELTA,
            "root_third_diversity_procedure": "greedy_select_score_minus_delta_times_already_selected_group_count",
            "score_mutated_by_diversity": False,
            "pitchclass2vec_representation": "root_x_absolute_pitch_pair_sum",
            "pitchclass2vec_mask_visibility": "no_original_root_or_pitch_at_mask",
        },
        "warnings": warnings,
    }


def recommend_chords(
    chords: list[Any],
    top_k: int = 5,
    selected_index: int | None = None,
    model_id: str = "replacement_rerank_v0",
    gamma: float = DEFAULT_GAMMA,
    min_frequency: int = DEFAULT_MIN_FREQUENCY,
    candidate_pool_size: int = DEFAULT_CANDIDATE_POOL_SIZE,
    root_filter: str | None = None,
) -> dict[str, Any]:
    tokens = _normalize_chord_tokens(chords)
    gamma = min(max(float(gamma), 0.0), 1.0)
    top_k = max(1, min(int(top_k), 100))
    candidate_pool_size = max(top_k, min(int(candidate_pool_size), len(CANDIDATES)))

    if selected_index is None:
        selected_index = len(tokens)

    selected_index = max(0, min(int(selected_index), len(tokens)))
    left = [token for token in tokens[:selected_index] if token]
    selected_token = tokens[selected_index] if selected_index < len(tokens) else None
    right = [token for token in tokens[selected_index + 1 :] if token]

    warnings: list[str] = []
    root_filter_pc = _root_filter_pc(root_filter)
    if root_filter and root_filter_pc is None:
        warnings.append(f"invalid_root_filter_ignored:{root_filter}")
    excluded_identities = _excluded_recommendation_identities(tokens, selected_index)
    known_model_ids = {model["id"] for model in available_models()}
    requested_model_id = model_id
    if model_id not in known_model_ids:
        warnings.append(f"unknown_model_id:{model_id}; fallback=replacement_rerank_v0")
        model_id = "replacement_rerank_v0"

    if model_id == PITCH12_FULL_MODEL_ID:
        return _recommend_pitch12_full(
            tokens=tokens,
            selected_index=selected_index,
            top_k=top_k,
            min_frequency=int(min_frequency),
            requested_model_id=requested_model_id,
            warnings=warnings,
            root_filter=root_filter,
        )

    probability_source = "gpt2_label"
    masked_desired_pitch = None
    pitch_only_desired_pitch = None
    if model_id == "masked_label_pitch_v1" and masked_model is not None:
        probabilities, masked_desired_pitch = _masked_label_pitch_prediction(tokens, selected_index)
        probability_source = "masked_label_pitch_v1"
    elif model_id == "masked_label_pitch_v1":
        probabilities = _context_probabilities(left, right)
        probability_source = "context_bigram_fallback"
        warnings.append("masked_label_pitch_v1_not_loaded_using_context_bigram_fallback")
    elif model_id == "masked_pitch_only_v1" and pitch_only_model is not None:
        pitch_only_desired_pitch = _masked_pitch_only_prediction(tokens, selected_index)
        probabilities = _rank_prior_probabilities()
        probability_source = "masked_pitch_only_v1"
        if pitch_only_desired_pitch is None:
            pitch_only_desired_pitch = _desired_pitch(probabilities, left, right, "pitch_neighbor_baseline")
            probability_source = "pitch_neighbor_fallback"
            warnings.append("masked_pitch_only_v1_prediction_failed_using_pitch_neighbor_fallback")
    elif model_id == "masked_pitch_only_v1":
        probabilities = _rank_prior_probabilities()
        pitch_only_desired_pitch = _desired_pitch(probabilities, left, right, "pitch_neighbor_baseline")
        probability_source = "pitch_neighbor_fallback"
        warnings.append("masked_pitch_only_v1_not_loaded_using_pitch_neighbor_fallback")
    elif model_id in PITCHCLASS2VEC_MODEL_DIRS and model_id in pitchclass2vec_models:
        probabilities = _pitchclass2vec_prediction(tokens, selected_index, model_id)
        probability_source = model_id
    elif model_id in PITCHCLASS2VEC_MODEL_DIRS:
        probabilities = _context_probabilities(left, right)
        probability_source = "context_bigram_fallback"
        warnings.append(f"{model_id}_not_loaded_using_context_bigram_fallback")
    elif model_id == "context_bigram_baseline":
        probabilities = _context_probabilities(left, right)
        probability_source = "context_bigram_baseline"
    elif model_id == "replacement_rerank_v0" and model is None and context_baseline is not None:
        probabilities = _context_probabilities(left, right)
        probability_source = "context_bigram_fallback"
        warnings.append("replacement_rerank_v0_using_context_bigram_fallback")
    elif model_id == "pitch_neighbor_baseline":
        probabilities = _rank_prior_probabilities()
        probability_source = "rank_prior_display_only"
    elif model is None:
        probabilities = _context_probabilities(left, [])
        probability_source = "left_context_count_fallback"
        warnings.append("gpt2_checkpoint_not_loaded_using_left_context_fallback")
    else:
        probabilities = _model_next_probabilities(left)
    candidates = [
        candidate
        for candidate in _filter_candidates(int(min_frequency), include_generated=model_id == "masked_pitch_only_v1")
        if _candidate_allowed(candidate, root_filter_pc, excluded_identities)
    ]

    if not token_counts and min_frequency > 0:
        warnings.append("minimum_frequency_not_applied_token_counts_missing")

    label_scores = {candidate.token: math.log(max(probabilities.get(candidate.token, 0.0), 1e-12)) for candidate in candidates}
    rarity_scores = {candidate.token: _candidate_rarity(candidate) for candidate in candidates}

    if model_id == "next_chord_gpt2_label":
        normalized_label = _rank_normalize(label_scores)
        scored = []
        for candidate in candidates:
            base_score = normalized_label.get(candidate.token, 0.0)
            scored.append(
                {
                    "chord": candidate.token,
                    "probability": probabilities.get(candidate.token, 0.0),
                    "score": base_score,
                    "context_score": base_score,
                    "match_score": base_score,
                    "pitch_score": None,
                    "rarity_score": rarity_scores.get(candidate.token, 0.0),
                    "shape": candidate.info.shape_key,
                }
            )
    else:
        desired = (
            pitch_only_desired_pitch
            if pitch_only_desired_pitch is not None
            else masked_desired_pitch
            if masked_desired_pitch is not None
            else _desired_pitch(probabilities, left, right, model_id)
        )
        if model_id == "masked_pitch_only_v1":
            pitch_groups: dict[tuple[int, ...], list[Candidate]] = {}
            for candidate in candidates:
                pitch_groups.setdefault(_candidate_pitch_signature(candidate), []).append(candidate)
            pool = [_select_pitch_only_label(group) for group in pitch_groups.values()]
        else:
            label_pool = sorted(candidates, key=lambda candidate: probabilities.get(candidate.token, 0.0), reverse=True)
            if model_id == "pitch_neighbor_baseline":
                pool = candidates
            elif root_filter_pc is not None:
                pool = label_pool
            else:
                pool = label_pool[:candidate_pool_size]

        pitch_raw = {candidate.token: _pitch_log_likelihood(desired, candidate) for candidate in pool}
        label_raw = {candidate.token: label_scores[candidate.token] for candidate in pool}
        rarity_raw = {candidate.token: rarity_scores[candidate.token] for candidate in pool}
        pitch_probabilities = _softmax_normalize(pitch_raw) if model_id == "masked_pitch_only_v1" else {}
        hard_pitch_signature = _hard_pitch_signature(desired) if model_id == "masked_pitch_only_v1" else None

        normalized_label = _rank_normalize(label_raw)
        normalized_pitch = _rank_normalize(pitch_raw)
        normalized_rarity = _rank_normalize(rarity_raw)

        scored = []
        for candidate in pool:
            context_score = normalized_label.get(candidate.token, 0.0)
            pitch_score = normalized_pitch.get(candidate.token, 0.0)
            match_score = 0.55 * context_score + 0.45 * pitch_score
            if model_id in {"pitch_neighbor_baseline", "masked_pitch_only_v1"}:
                context_score = None if model_id == "masked_pitch_only_v1" else context_score
                match_score = pitch_score

            rarity_score = normalized_rarity.get(candidate.token, 0.0)
            final_score = (1.0 - gamma) * match_score + gamma * rarity_score
            pitch_set_match = (
                _candidate_pitch_signature(candidate) == hard_pitch_signature
                if hard_pitch_signature is not None
                else None
            )
            if pitch_set_match:
                final_score = max(final_score, 1.0)
            scored.append(
                {
                    "chord": candidate.token,
                    "probability": pitch_probabilities.get(candidate.token, probabilities.get(candidate.token, 0.0)),
                    "score": final_score,
                    "context_score": context_score,
                    "match_score": match_score,
                    "pitch_score": pitch_score,
                    "pitch_log_likelihood": pitch_raw.get(candidate.token),
                    "rarity_score": rarity_score,
                    "shape": candidate.info.shape_key,
                    "label_source": "generated" if candidate.token_id < 0 else "vocab",
                    "pitch_set_match": pitch_set_match,
                }
            )
    if model_id == "masked_pitch_only_v1":
        scored.sort(key=lambda item: (bool(item.get("pitch_set_match")), item["score"]), reverse=True)
    else:
        scored.sort(key=lambda item: item["score"], reverse=True)
    return {
        "model": model_id,
        "recommendations": scored[:top_k],
        "runtime": runtime_status(),
        "settings": {
            "gamma": gamma,
            "min_frequency": int(min_frequency),
            "candidate_pool_size": candidate_pool_size,
            "root_filter": root_filter if root_filter_pc is not None else None,
            "excluded_same_as_left_selected_right": True,
            "excluded_identity_count": len(excluded_identities),
            "selected_index": selected_index,
            "uses_right_neighbor_pitch": bool(right),
            "uses_right_context": bool(right),
            "selected_token": selected_token,
            "selected_token_used_for_scoring": False,
            "requested_model_id": requested_model_id,
            "probability_source": probability_source,
            "pitch_only_generated_candidate_count": len(PITCH_ONLY_GENERATED_CANDIDATES)
            if model_id == "masked_pitch_only_v1"
            else 0,
            "pitch_only_label_resolver": "group_by_pitch_set_then_vocab_count_complexity_rank_generated_fallback"
            if model_id == "masked_pitch_only_v1"
            else None,
            "pitch_only_hard_pitch_decode": {
                "threshold": 0.5,
                "min_notes": 3,
                "max_notes": 6,
            }
            if model_id == "masked_pitch_only_v1"
            else None,
            "pitchclass2vec_representation": "root_x_absolute_pitch_pair_sum"
            if model_id in PITCHCLASS2VEC_MODEL_DIRS
            else None,
            "pitchclass2vec_mask_visibility": "no_original_root_or_pitch_at_mask"
            if model_id in PITCHCLASS2VEC_MODEL_DIRS
            else None,
        },
        "warnings": warnings,
    }


def recommend_next_chords(chords: list[Any], top_k: int = 5) -> list[dict[str, Any]]:
    """Backward-compatible wrapper used by older API code."""
    result = recommend_chords(
        chords=chords,
        top_k=top_k,
        selected_index=None,
        model_id="next_chord_gpt2_label",
        gamma=0.0,
    )
    return result["recommendations"]


if __name__ == "__main__":
    examples = [
        (["C", "F", "G", "C"], 2, "replacement_rerank_v0"),
        (["C", "F", "G", "C"], 2, "pitch_neighbor_baseline"),
        (["C", "G", "Amin"], None, "next_chord_gpt2_label"),
    ]
    for chords, selected_index, model_id in examples:
        print(model_id, recommend_chords(chords, top_k=5, selected_index=selected_index, model_id=model_id)["recommendations"])
