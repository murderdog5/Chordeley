"""Chord parsing and pitch-class utilities for recommendation reranking.

The functions here intentionally avoid ML dependencies so they can be tested in
the lightweight Codex runtime and reused by both API and future training code.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from chord_model.chord_grammar import (
    PC_TO_ROOT,
    PITCH_CLASS_COUNT,
    ROOT_TO_PC,
    parse_chord_label,
)

QUALITY_INTERVALS = {
    "maj": (0, 4, 7),
    "min": (0, 3, 7),
    "dim": (0, 3, 6),
    "aug": (0, 4, 8),
    "sus2": (0, 2, 7),
    "sus4": (0, 5, 7),
    "no3d": (0, 7),
}

SEVENTH_INTERVALS = {
    "none": (),
    "min7": (10,),
    "dom7": (10,),
    "maj7": (11,),
    "dim7": (9,),
}

TENSION_INTERVALS = {
    "9": 2,
    "11": 5,
    "13": 9,
    "b9": 1,
    "#9": 3,
    "s9": 3,
    "b5": 6,
    "#5": 8,
    "s5": 8,
    "#11": 6,
    "s11": 6,
    "b13": 8,
}

ALT_PATTERNS = (
    ("13b", "b13"),
    ("b13", "b13"),
    ("s11", "#11"),
    ("11s", "#11"),
    ("#11", "#11"),
    ("s9", "#9"),
    ("9s", "#9"),
    ("#9", "#9"),
    ("b9", "b9"),
    ("5s", "#5"),
    ("s5", "#5"),
    ("#5", "#5"),
    ("b5", "b5"),
)

EXT_PATTERNS = ("13", "11", "9")


@dataclass(frozen=True)
class ChordInfo:
    token: str
    root: str
    root_pc: int
    quality: str
    seventh: str
    tensions: tuple[str, ...]
    bass: str | None
    bass_pc: int | None
    pitch_vector: tuple[int, ...]
    grammar_shape: str | None = None

    @property
    def shape_key(self) -> str:
        if self.grammar_shape is not None:
            bass_part = "slash" if self.bass is not None else "root"
            return f"{self.grammar_shape}|{bass_part}"
        tension_part = ",".join(self.tensions) if self.tensions else "none"
        bass_part = "slash" if self.bass is not None else "root"
        return f"{self.quality}|{self.seventh}|{tension_part}|{bass_part}"


def normalize_token(token: str) -> str:
    return token.strip().replace("\u266f", "#").replace("\u266d", "b")


def _split_root(body: str) -> tuple[str, str]:
    if not body:
        raise ValueError("empty chord body")

    root = body[0]
    if root not in "ABCDEFG":
        raise ValueError(f"unsupported root: {body}")

    if body[1:].startswith("sus"):
        return root, body[1:]

    if len(body) >= 2 and body[1] in ("s", "#", "b"):
        return body[:2].replace("#", "s"), body[2:]

    return root, body[1:]


def _split_quality(suffix: str) -> tuple[str, str]:
    suffix = suffix.replace("m7", "min7") if suffix.startswith("m7") else suffix
    suffix = suffix.replace("m", "min", 1) if suffix == "m" else suffix

    for quality in ("sus2", "sus4", "min", "dim", "aug", "no3d"):
        if suffix.startswith(quality):
            return quality, suffix[len(quality) :]

    if suffix.startswith("maj7"):
        return "maj", suffix

    if suffix == "maj":
        return "maj", ""

    if suffix.startswith("maj"):
        return "maj", suffix[3:]

    return "maj", suffix


def _split_seventh(quality: str, remainder: str) -> tuple[str, str]:
    if remainder.startswith("maj7"):
        return "maj7", remainder[4:]

    if quality == "dim" and remainder.startswith("7"):
        return "dim7", remainder[1:]

    if remainder.startswith("b7"):
        return "dom7", remainder[2:]

    if remainder.startswith("7"):
        return "dom7", remainder[1:]

    if remainder.startswith("add"):
        return "none", remainder[3:]

    if remainder.startswith(("9", "11", "13", "b9", "s9", "#9")):
        return "dom7", remainder

    return "none", remainder


def _extract_tensions(remainder: str) -> tuple[str, ...]:
    rem = remainder.replace("add", "").replace("#", "s")
    tensions: list[str] = []

    if "13b9" in rem:
        tensions.extend(["13", "b9"])
        rem = rem.replace("13b9", "", 1)

    for pattern, name in ALT_PATTERNS:
        if pattern in rem:
            tensions.append(name)
            rem = rem.replace(pattern, "", 1)

    for pattern in EXT_PATTERNS:
        if pattern in rem:
            tensions.append(pattern)
            rem = rem.replace(pattern, "", 1)

    # Keep a stable musically common order.
    order = {"b9": 0, "9": 1, "#9": 2, "11": 3, "#11": 4, "b5": 5, "#5": 6, "b13": 7, "13": 8}
    return tuple(sorted(dict.fromkeys(tensions), key=lambda item: order.get(item, 99)))


def parse_chord(token: str) -> ChordInfo:
    parsed = parse_chord_label(token)
    return ChordInfo(
        token=parsed.token,
        root=parsed.root,
        root_pc=parsed.root_pc,
        quality=parsed.legacy_quality,
        seventh=parsed.legacy_seventh,
        tensions=parsed.tensions,
        bass=parsed.bass,
        bass_pc=parsed.bass_pc,
        pitch_vector=parsed.pitch_vector,
        grammar_shape=parsed.shape_key,
    )


def safe_parse_chord(token: str) -> ChordInfo | None:
    try:
        return parse_chord(token)
    except (KeyError, ValueError, IndexError):
        return None


def pitch_vector_to_names(vector: Iterable[float], threshold: float = 0.5) -> list[str]:
    return [PC_TO_ROOT[i] for i, value in enumerate(vector) if value >= threshold]


def common_tone_count(a: Iterable[int], b: Iterable[int]) -> int:
    return sum(1 for left, right in zip(a, b) if left and right)
