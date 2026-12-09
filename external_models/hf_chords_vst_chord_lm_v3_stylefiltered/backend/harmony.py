from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Literal

Mode = Literal["major", "minor"]
StylePreset = Literal["pop", "cinematic", "soul"]
Genre = Literal["pop", "cinematic", "soul", "jazz", "neosoul", "rnb"]
ChordQuality = Literal[
    "major",
    "minor",
    "dominant7",
    "major7",
    "minor7",
    "dim",
    "sus2",
    "sus4",
    "add9",
]


@dataclass(frozen=True)
class ParsedChord:
    raw: str
    normalized: str
    root: str
    pitch_class: int
    quality: ChordQuality


@dataclass(frozen=True)
class KeyCandidate:
    tonic: int
    tonic_name: str
    mode: Mode
    degree: int
    score: float


@dataclass(frozen=True)
class BeamState:
    degrees: tuple[int, ...]
    score: float


@dataclass(frozen=True)
class ProgressionResult:
    key: str
    mode: Mode
    confidence: float
    progression: list[str]
    numerals: list[str]


NOTE_TO_PITCH = {
    "C": 0,
    "B#": 0,
    "C#": 1,
    "Db": 1,
    "D": 2,
    "D#": 3,
    "Eb": 3,
    "E": 4,
    "Fb": 4,
    "F": 5,
    "E#": 5,
    "F#": 6,
    "Gb": 6,
    "G": 7,
    "G#": 8,
    "Ab": 8,
    "A": 9,
    "A#": 10,
    "Bb": 10,
    "B": 11,
    "Cb": 11,
}

PITCH_TO_NOTE = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

MAJOR_SCALE = [0, 2, 4, 5, 7, 9, 11]
MINOR_SCALE = [0, 2, 3, 5, 7, 8, 10]

ROMAN_NUMERALS: dict[Mode, list[str]] = {
    "major": ["I", "ii", "iii", "IV", "V", "vi", "vii°"],
    "minor": ["i", "ii°", "III", "iv", "v", "VI", "VII"],
}

QUALITY_MATCHES: dict[Mode, list[list[ChordQuality]]] = {
    "major": [
        ["major", "major7", "add9", "sus2", "sus4"],
        ["minor", "minor7", "sus2"],
        ["minor", "minor7"],
        ["major", "major7", "add9", "sus2", "sus4"],
        ["major", "dominant7", "sus4"],
        ["minor", "minor7"],
        ["dim"],
    ],
    "minor": [
        ["minor", "minor7", "add9", "sus2"],
        ["dim"],
        ["major", "major7", "add9"],
        ["minor", "minor7", "sus4"],
        ["minor", "major", "dominant7", "minor7", "sus4"],
        ["major", "major7", "add9"],
        ["major", "dominant7", "sus4"],
    ],
}

BASE_TRANSITIONS: dict[Mode, dict[int, list[dict[str, float]]]] = {
    "major": {
        1: [{"to": 5, "weight": 0.32}, {"to": 4, "weight": 0.26}, {"to": 6, "weight": 0.24}, {"to": 2, "weight": 0.18}],
        2: [{"to": 5, "weight": 0.56}, {"to": 4, "weight": 0.14}, {"to": 6, "weight": 0.10}, {"to": 1, "weight": 0.20}],
        3: [{"to": 6, "weight": 0.40}, {"to": 4, "weight": 0.20}, {"to": 2, "weight": 0.20}, {"to": 1, "weight": 0.20}],
        4: [{"to": 5, "weight": 0.44}, {"to": 1, "weight": 0.24}, {"to": 2, "weight": 0.20}, {"to": 6, "weight": 0.12}],
        5: [{"to": 1, "weight": 0.56}, {"to": 6, "weight": 0.22}, {"to": 4, "weight": 0.12}, {"to": 2, "weight": 0.10}],
        6: [{"to": 4, "weight": 0.36}, {"to": 5, "weight": 0.24}, {"to": 2, "weight": 0.20}, {"to": 1, "weight": 0.20}],
        7: [{"to": 1, "weight": 0.72}, {"to": 3, "weight": 0.14}, {"to": 6, "weight": 0.14}],
    },
    "minor": {
        1: [{"to": 5, "weight": 0.30}, {"to": 6, "weight": 0.24}, {"to": 4, "weight": 0.24}, {"to": 7, "weight": 0.22}],
        2: [{"to": 5, "weight": 0.50}, {"to": 7, "weight": 0.20}, {"to": 1, "weight": 0.30}],
        3: [{"to": 6, "weight": 0.34}, {"to": 7, "weight": 0.24}, {"to": 4, "weight": 0.22}, {"to": 1, "weight": 0.20}],
        4: [{"to": 5, "weight": 0.42}, {"to": 1, "weight": 0.22}, {"to": 7, "weight": 0.20}, {"to": 6, "weight": 0.16}],
        5: [{"to": 1, "weight": 0.56}, {"to": 6, "weight": 0.22}, {"to": 7, "weight": 0.12}, {"to": 4, "weight": 0.10}],
        6: [{"to": 3, "weight": 0.26}, {"to": 7, "weight": 0.24}, {"to": 4, "weight": 0.20}, {"to": 5, "weight": 0.15}, {"to": 1, "weight": 0.15}],
        7: [{"to": 1, "weight": 0.40}, {"to": 3, "weight": 0.20}, {"to": 6, "weight": 0.20}, {"to": 5, "weight": 0.20}],
    },
}

STYLE_OVERRIDES: dict[StylePreset, dict[Mode, dict[int, list[dict[str, float]]]]] = {
    "pop": {
        "major": {
            1: [{"to": 5, "weight": 0.34}, {"to": 6, "weight": 0.30}, {"to": 4, "weight": 0.24}, {"to": 2, "weight": 0.12}],
            5: [{"to": 6, "weight": 0.34}, {"to": 1, "weight": 0.38}, {"to": 4, "weight": 0.18}, {"to": 2, "weight": 0.10}],
            6: [{"to": 4, "weight": 0.42}, {"to": 5, "weight": 0.28}, {"to": 2, "weight": 0.12}, {"to": 1, "weight": 0.18}],
        },
        "minor": {
            1: [{"to": 6, "weight": 0.30}, {"to": 7, "weight": 0.26}, {"to": 4, "weight": 0.24}, {"to": 5, "weight": 0.20}],
            6: [{"to": 3, "weight": 0.32}, {"to": 7, "weight": 0.30}, {"to": 4, "weight": 0.18}, {"to": 5, "weight": 0.10}, {"to": 1, "weight": 0.10}],
        },
    },
    "cinematic": {
        "major": {
            1: [{"to": 6, "weight": 0.34}, {"to": 4, "weight": 0.28}, {"to": 5, "weight": 0.24}, {"to": 2, "weight": 0.14}],
            4: [{"to": 1, "weight": 0.30}, {"to": 5, "weight": 0.30}, {"to": 2, "weight": 0.18}, {"to": 6, "weight": 0.22}],
        },
        "minor": {
            1: [{"to": 6, "weight": 0.30}, {"to": 7, "weight": 0.24}, {"to": 5, "weight": 0.26}, {"to": 4, "weight": 0.20}],
            6: [{"to": 7, "weight": 0.28}, {"to": 3, "weight": 0.28}, {"to": 4, "weight": 0.20}, {"to": 5, "weight": 0.14}, {"to": 1, "weight": 0.10}],
        },
    },
    "soul": {
        "major": {
            1: [{"to": 6, "weight": 0.22}, {"to": 2, "weight": 0.26}, {"to": 4, "weight": 0.20}, {"to": 5, "weight": 0.32}],
            2: [{"to": 5, "weight": 0.62}, {"to": 4, "weight": 0.08}, {"to": 6, "weight": 0.08}, {"to": 1, "weight": 0.22}],
            5: [{"to": 1, "weight": 0.64}, {"to": 6, "weight": 0.20}, {"to": 4, "weight": 0.08}, {"to": 2, "weight": 0.08}],
        },
        "minor": {
            1: [{"to": 4, "weight": 0.24}, {"to": 5, "weight": 0.34}, {"to": 6, "weight": 0.20}, {"to": 7, "weight": 0.22}],
            2: [{"to": 5, "weight": 0.58}, {"to": 7, "weight": 0.16}, {"to": 1, "weight": 0.26}],
            5: [{"to": 1, "weight": 0.68}, {"to": 6, "weight": 0.16}, {"to": 7, "weight": 0.08}, {"to": 4, "weight": 0.08}],
        },
    },
}

CHORD_INTERVALS: dict[ChordQuality, list[int]] = {
    "major": [0, 4, 7],
    "minor": [0, 3, 7],
    "dominant7": [0, 4, 7, 10],
    "major7": [0, 4, 7, 11],
    "minor7": [0, 3, 7, 10],
    "dim": [0, 3, 6],
    "sus2": [0, 2, 7],
    "sus4": [0, 5, 7],
    "add9": [0, 4, 7, 14],
}

CHORD_SUFFIX: dict[ChordQuality, str] = {
    "major": "",
    "minor": "m",
    "dominant7": "7",
    "major7": "maj7",
    "minor7": "m7",
    "dim": "dim",
    "sus2": "sus2",
    "sus4": "sus4",
    "add9": "add9",
}

GENRE_STYLE_MAP: dict[Genre, StylePreset] = {
    "pop": "pop",
    "cinematic": "cinematic",
    "soul": "soul",
    "jazz": "soul",
    "neosoul": "soul",
    "rnb": "soul",
}


def parse_chord(input_chord: str) -> ParsedChord:
    # Ignore slash basses to focus on the core triad/tetrad
    cleaned = input_chord.strip().split("/")[0]
    if not cleaned:
        raise ValueError("Enter a starting chord like C, Am, F#7, or Bbmaj7.")

    match = re.match(r"^([A-Ga-g])([#b]|s(?![uU]))?(.*)$", cleaned)
    if not match:
        raise ValueError("Chord format not recognized. Try forms like C, Dm, F#7, or Bbmaj7.")

    accidental = match.group(2) or ""
    if accidental == "s":
        accidental = "#"

    raw_root = f"{match.group(1).upper()}{accidental}"
    pitch_class = NOTE_TO_PITCH.get(raw_root)
    if pitch_class is None:
        raise ValueError(f"Unsupported root note: {raw_root}")

    # Normalize root to our canonical token representation (e.g. Db -> C#)
    root = PITCH_TO_NOTE[pitch_class]

    suffix = (match.group(3) or "").strip().lower()
    quality = parse_quality(suffix)
    return ParsedChord(
        raw=input_chord.strip(),
        normalized=f"{root}{normalize_suffix_for_display(suffix, quality)}",
        root=root,
        pitch_class=pitch_class,
        quality=quality,
    )


def parse_quality(suffix: str) -> ChordQuality:
    if suffix == "":
        return "major"
    if suffix in {"m", "min"}:
        return "minor"
    if suffix in {"m7", "min7", "-7"}:
        return "minor7"
    if suffix in {"maj7", "ma7"}:
        return "major7"
    if suffix == "7":
        return "dominant7"
    if suffix in {"dim", "o"}:
        return "dim"
    if suffix == "sus2":
        return "sus2"
    if suffix in {"sus", "sus4"}:
        return "sus4"
    if suffix == "add9":
        return "add9"
    if suffix == "maj":
        return "major"
    if suffix in {"no3d", "no3", "5"}:
        return "major"
    raise ValueError(f"Unsupported chord quality: {suffix}")


def normalize_suffix_for_display(suffix: str, quality: ChordQuality) -> str:
    if not suffix:
        return ""
    return CHORD_SUFFIX[quality]


def detect_key_candidates(chord: ParsedChord) -> list[KeyCandidate]:
    results: list[KeyCandidate] = []
    for mode in ("major", "minor"):
        scale = MAJOR_SCALE if mode == "major" else MINOR_SCALE
        for tonic in range(12):
            for index, interval in enumerate(scale):
                if (tonic + interval) % 12 != chord.pitch_class:
                    continue

                matches = QUALITY_MATCHES[mode][index]
                if chord.quality not in matches:
                    continue

                score = 0.5
                if index == 0:
                    score += 0.3
                if index == 4:
                    score += 0.12
                if index == 5 and mode == "major":
                    score += 0.08
                if index == 2 and mode == "minor":
                    score += 0.06
                if chord.quality in {"major7", "minor7", "dominant7"}:
                    score += 0.04
                if mode == "minor" and index == 4 and chord.quality == "dominant7":
                    score += 0.08

                results.append(
                    KeyCandidate(
                        tonic=tonic,
                        tonic_name=note_name_from_pitch(tonic),
                        mode=mode,
                        degree=index + 1,
                        score=score,
                    )
                )
    return sorted(results, key=lambda item: item.score, reverse=True)


def predict_progressions(chord: str, style: StylePreset, length: int) -> list[ProgressionResult]:
    parsed = parse_chord(chord)
    clamped_length = clamp_length(length)
    candidates = detect_key_candidates(parsed)[:4]

    results: list[ProgressionResult] = []
    for candidate in candidates:
        results.extend(generate_for_candidate(parsed, candidate, style, clamped_length))

    deduped: dict[str, ProgressionResult] = {}
    for result in results:
        key = f"{result.key}:{result.mode}:{'-'.join(result.progression)}"
        existing = deduped.get(key)
        if existing is None or existing.confidence < result.confidence:
            deduped[key] = result

    return sorted(deduped.values(), key=lambda item: item.confidence, reverse=True)[:6]


def predict_surrounding_progression(
    chord: str,
    style: StylePreset,
    left_length: int,
    right_length: int,
) -> list[str]:
    parsed = parse_chord(chord)
    candidates = detect_key_candidates(parsed)
    if not candidates:
        return [parsed.normalized]

    candidate = candidates[0]
    left_length = max(0, left_length)
    right_length = max(0, right_length)
    left_degrees = generate_left_context(candidate, style, left_length)
    right_results = generate_for_candidate(
        parsed,
        candidate,
        style,
        clamp_length(max(1, right_length + 1)),
    )
    right_progression = right_results[0].progression[1 : right_length + 1] if right_results else []
    left_progression = [
        render_chord(candidate.tonic, candidate.mode, degree, style) for degree in left_degrees
    ]
    return [*left_progression, parsed.normalized, *right_progression]


def generate_for_candidate(
    input_chord: ParsedChord,
    candidate: KeyCandidate,
    style: StylePreset,
    length: int,
) -> list[ProgressionResult]:
    beam = [BeamState(degrees=(candidate.degree,), score=candidate.score)]
    for _ in range(1, length):
        next_beam: list[BeamState] = []
        for state in beam:
            last_degree = state.degrees[-1]
            for transition in get_transitions(candidate.mode, style, last_degree):
                next_degrees = (*state.degrees, int(transition["to"]))
                score = (
                    state.score
                    + math.log(float(transition["weight"]))
                    + cadence_bonus(state.degrees, int(transition["to"]))
                    - repetition_penalty(state.degrees, int(transition["to"]))
                )
                next_beam.append(BeamState(degrees=next_degrees, score=score))
        beam = sorted(next_beam, key=lambda item: item.score, reverse=True)[:6]

    return [to_progression_result(input_chord, candidate, style, state) for state in beam]


def generate_left_context(
    candidate: KeyCandidate,
    style: StylePreset,
    length: int,
) -> list[int]:
    if length <= 0:
        return []

    beam = [BeamState(degrees=(candidate.degree,), score=candidate.score)]
    for _ in range(length):
        next_beam: list[BeamState] = []
        for state in beam:
            first_degree = state.degrees[0]
            for transition in get_reverse_transitions(candidate.mode, style, first_degree):
                previous_degree = int(transition["to"])
                next_degrees = (previous_degree, *state.degrees)
                score = (
                    state.score
                    + math.log(float(transition["weight"]))
                    + reverse_cadence_bonus(state.degrees, previous_degree)
                    - reverse_repetition_penalty(state.degrees, previous_degree)
                )
                next_beam.append(BeamState(degrees=next_degrees, score=score))
        if not next_beam:
            break
        beam = sorted(next_beam, key=lambda item: item.score, reverse=True)[:6]

    best = beam[0] if beam else BeamState(degrees=(candidate.degree,), score=candidate.score)
    return list(best.degrees[:-1])


def get_transitions(mode: Mode, style: StylePreset, degree: int) -> list[dict[str, float]]:
    return STYLE_OVERRIDES.get(style, {}).get(mode, {}).get(degree) or BASE_TRANSITIONS[mode].get(degree, [])


def get_reverse_transitions(mode: Mode, style: StylePreset, degree: int) -> list[dict[str, float]]:
    reverse: list[dict[str, float]] = []
    for previous_degree in range(1, 8):
        for transition in get_transitions(mode, style, previous_degree):
            if int(transition["to"]) == degree:
                reverse.append({"to": previous_degree, "weight": float(transition["weight"])})

    if not reverse:
        return []

    total = sum(float(item["weight"]) for item in reverse) or 1.0
    return [
        {"to": int(item["to"]), "weight": float(item["weight"]) / total}
        for item in reverse
    ]


def cadence_bonus(previous_degrees: tuple[int, ...], next_degree: int) -> float:
    last_degree = previous_degrees[-1]
    second_last = previous_degrees[-2] if len(previous_degrees) >= 2 else None
    bonus = 0.0
    if last_degree == 5 and next_degree == 1:
        bonus += 0.28
    if last_degree == 5 and next_degree == 6:
        bonus += 0.16
    if second_last == 2 and last_degree == 5 and next_degree == 1:
        bonus += 0.20
    if last_degree == 4 and next_degree == 1:
        bonus += 0.08
    return bonus


def reverse_cadence_bonus(next_degrees: tuple[int, ...], previous_degree: int) -> float:
    next_degree = next_degrees[0]
    second_next = next_degrees[1] if len(next_degrees) >= 2 else None
    bonus = 0.0
    if previous_degree == 5 and next_degree == 1:
        bonus += 0.28
    if previous_degree == 5 and next_degree == 6:
        bonus += 0.16
    if previous_degree == 2 and next_degree == 5 and second_next == 1:
        bonus += 0.20
    if previous_degree == 4 and next_degree == 1:
        bonus += 0.08
    return bonus


def repetition_penalty(previous_degrees: tuple[int, ...], next_degree: int) -> float:
    last_degree = previous_degrees[-1]
    if last_degree == next_degree:
        return 0.4
    if len(previous_degrees) >= 2 and previous_degrees[-2] == next_degree:
        return 0.05
    return 0.0


def reverse_repetition_penalty(next_degrees: tuple[int, ...], previous_degree: int) -> float:
    next_degree = next_degrees[0]
    if next_degree == previous_degree:
        return 0.4
    if len(next_degrees) >= 2 and next_degrees[1] == previous_degree:
        return 0.05
    return 0.0


def to_progression_result(
    input_chord: ParsedChord,
    candidate: KeyCandidate,
    style: StylePreset,
    state: BeamState,
) -> ProgressionResult:
    numerals = [
        numeral_for_degree(candidate.mode, degree, style, input_chord.quality if index == 0 else None)
        for index, degree in enumerate(state.degrees)
    ]
    progression = [
        input_chord.normalized if index == 0 else render_chord(candidate.tonic, candidate.mode, degree, style)
        for index, degree in enumerate(state.degrees)
    ]
    return ProgressionResult(
        key=candidate.tonic_name,
        mode=candidate.mode,
        confidence=round_score(sigmoid(state.score / 2.8)),
        progression=progression,
        numerals=numerals,
    )


def numeral_for_degree(mode: Mode, degree: int, style: StylePreset, input_quality: ChordQuality | None) -> str:
    if mode == "minor" and degree == 5 and input_quality == "dominant7":
        return "V7"
    if mode == "minor" and degree == 5 and style == "soul":
        return "V"
    return ROMAN_NUMERALS[mode][degree - 1]


def render_chord(tonic: int, mode: Mode, degree: int, style: StylePreset) -> str:
    scale = MAJOR_SCALE if mode == "major" else MINOR_SCALE
    root_pitch = (tonic + scale[degree - 1]) % 12
    return f"{note_name_from_pitch(root_pitch)}{display_suffix(mode, degree, style)}"


def display_suffix(mode: Mode, degree: int, style: StylePreset) -> str:
    if style == "soul":
        if mode == "major":
            return ["maj7", "m7", "m7", "maj7", "7", "m7", "dim"][degree - 1]
        return ["m7", "dim", "maj7", "m7", "7", "maj7", "7"][degree - 1]
    if style == "cinematic":
        if (mode == "major" and degree in {1, 4}) or (mode == "minor" and degree == 6):
            return "add9"
    if mode == "major":
        return ["", "m", "m", "", "", "m", "dim"][degree - 1]
    if degree == 5:
        return "7" if style == "cinematic" else "m"
    return ["m", "dim", "", "m", "m", "", ""][degree - 1]


def detect_chord_from_notes(midi_notes: list[int]) -> str | None:
    if len(midi_notes) < 2:
        return None
    pcs = list({((note % 12) + 12) % 12 for note in midi_notes})
    best: tuple[int, ChordQuality, float] | None = None
    for root in range(12):
        for quality, intervals in CHORD_INTERVALS.items():
            chord_pcs = [(root + interval) % 12 for interval in intervals]
            hits = len([pitch for pitch in chord_pcs if pitch in pcs])
            extras = len([pitch for pitch in pcs if pitch not in chord_pcs])
            score = hits / len(chord_pcs) - extras * 0.25
            if best is None or score > best[2]:
                best = (root, quality, score)
    if best is None or best[2] < 0.45:
        return None
    return f"{PITCH_TO_NOTE[best[0]]}{CHORD_SUFFIX[best[1]]}"


def chord_to_midi(chord_name: str) -> list[int]:
    try:
        parsed = parse_chord(chord_name)
    except ValueError:
        return []
    intervals = CHORD_INTERVALS.get(parsed.quality, [])
    base = 60 + parsed.pitch_class
    root = base - 12 if base > 71 else base
    return [root + interval for interval in intervals]


def genre_to_style(genre: str) -> StylePreset:
    return GENRE_STYLE_MAP.get(genre, "pop")  # type: ignore[arg-type]


def note_name_from_pitch(pitch: int) -> str:
    return PITCH_TO_NOTE[(pitch + 12) % 12]


def sigmoid(value: float) -> float:
    return 1 / (1 + math.exp(-value))


def round_score(value: float) -> float:
    return round(value, 2)


def clamp_length(length: int | float) -> int:
    if not isinstance(length, (int, float)) or not math.isfinite(length):
        return 4
    return max(3, min(6, round(length)))
