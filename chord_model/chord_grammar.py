"""Shared chord grammar for parsing and recommendation candidates.

This module keeps the rule-based chord representation in one place:

- root x absolute pitch-class candidates
- one chord per candidate, with slash bass ignored for pitch scoring
- max one tension in generated candidates
- dominant seventh represented as ``seventh="min7"``
"""

from __future__ import annotations

from dataclasses import dataclass


PITCH_CLASS_COUNT = 12

ROOT_TO_PC = {
    "C": 0,
    "B#": 0,
    "Bs": 0,
    "C#": 1,
    "Cs": 1,
    "Db": 1,
    "D": 2,
    "D#": 3,
    "Ds": 3,
    "Eb": 3,
    "E": 4,
    "Fb": 4,
    "E#": 5,
    "Es": 5,
    "F": 5,
    "F#": 6,
    "Fs": 6,
    "Gb": 6,
    "G": 7,
    "G#": 8,
    "Gs": 8,
    "Ab": 8,
    "A": 9,
    "A#": 10,
    "As": 10,
    "Bb": 10,
    "B": 11,
    "Cb": 11,
}

PC_TO_ROOT = {
    0: "C",
    1: "Db",
    2: "D",
    3: "Eb",
    4: "E",
    5: "F",
    6: "F#",
    7: "G",
    8: "Ab",
    9: "A",
    10: "Bb",
    11: "B",
}

MODEL_ROOTS = ("C", "Cs", "D", "Eb", "E", "F", "Fs", "G", "Ab", "A", "Bb", "B")

THIRD_INTERVALS = {
    "maj": 4,
    "min": 3,
    "sus2": 2,
    "sus4": 5,
    "no3d": None,
}

FIFTH_INTERVALS = {
    "perfect": 7,
    "dim": 6,
    "aug": 8,
}

SEVENTH_INTERVALS = {
    "none": None,
    "min7": 10,
    "maj7": 11,
}

TENSION_INTERVALS = {
    "none": None,
    "9": 2,
    "11": 5,
    "13": 9,
    "b9": 1,
    "#9": 3,
    "#11": 6,
    "b13": 8,
}

THIRDS = tuple(THIRD_INTERVALS)
FIFTHS = tuple(FIFTH_INTERVALS)
SEVENTHS = tuple(SEVENTH_INTERVALS)
TENSIONS = tuple(TENSION_INTERVALS)

TENSION_ORDER = {
    "b9": 0,
    "9": 1,
    "#9": 2,
    "11": 3,
    "#11": 4,
    "b13": 5,
    "13": 6,
}


@dataclass(frozen=True)
class ChordSlots:
    token: str
    root: str
    root_pc: int
    third: str
    fifth: str
    seventh: str
    tension: str
    extra_tensions: tuple[str, ...] = ()
    bass: str | None = None
    bass_pc: int | None = None

    @property
    def tensions(self) -> tuple[str, ...]:
        values: list[str] = []
        if self.tension != "none":
            values.append(self.tension)
        values.extend(self.extra_tensions)
        return tuple(sorted(dict.fromkeys(values), key=lambda item: TENSION_ORDER.get(item, 99)))

    @property
    def pitch_set(self) -> frozenset[int]:
        intervals: set[int] = {0}
        third_interval = THIRD_INTERVALS[self.third]
        fifth_interval = FIFTH_INTERVALS[self.fifth]
        seventh_interval = SEVENTH_INTERVALS[self.seventh]
        tension_interval = TENSION_INTERVALS[self.tension]

        if third_interval is not None:
            intervals.add(third_interval)
        if fifth_interval is not None:
            intervals.add(fifth_interval)
        if seventh_interval is not None:
            intervals.add(seventh_interval)
        if tension_interval is not None:
            intervals.add(tension_interval)
        for tension in self.extra_tensions:
            interval = TENSION_INTERVALS.get(tension)
            if interval is not None:
                intervals.add(interval)

        return frozenset((self.root_pc + interval) % PITCH_CLASS_COUNT for interval in intervals)

    @property
    def pitch_vector(self) -> tuple[int, ...]:
        pcs = self.pitch_set
        return tuple(1 if pc in pcs else 0 for pc in range(PITCH_CLASS_COUNT))

    @property
    def shape_key(self) -> str:
        tension_part = ",".join(self.tensions) if self.tensions else "none"
        return f"{self.third}|{self.fifth}|{self.seventh}|{tension_part}"

    @property
    def legacy_quality(self) -> str:
        if self.third == "min" and self.fifth == "dim" and self.seventh == "none":
            return "dim"
        if self.third == "maj" and self.fifth == "aug":
            return "aug"
        return self.third

    @property
    def legacy_seventh(self) -> str:
        return self.seventh


def normalize_token(token: str) -> str:
    return str(token).strip().replace("\u266f", "#").replace("\u266d", "b")


def _normalize_root(root: str) -> str:
    return root.replace("#", "s")


def _split_root(body: str) -> tuple[str, str]:
    if not body:
        raise ValueError("empty chord body")

    root = body[0]
    if root not in "ABCDEFG":
        raise ValueError(f"unsupported root: {body}")

    if body[1:].startswith("sus"):
        return root, body[1:]

    if len(body) >= 2 and body[1] in ("s", "#", "b"):
        return _normalize_root(body[:2]), body[2:]

    return root, body[1:]


def _consume_quality(suffix: str) -> tuple[str, str, str, bool]:
    rest = suffix.replace("#", "s")

    if rest.startswith("7sus2"):
        return "sus2", "perfect", "7" + rest[5:], False
    if rest.startswith("7sus4"):
        return "sus4", "perfect", "7" + rest[5:], False
    if rest.startswith("maj7sus2"):
        return "sus2", "perfect", "maj7" + rest[8:], False
    if rest.startswith("maj7sus4"):
        return "sus4", "perfect", "maj7" + rest[8:], False
    if rest.startswith("sus2"):
        return "sus2", "perfect", rest[4:], False
    if rest.startswith("sus4"):
        return "sus4", "perfect", rest[4:], False
    if rest.startswith(("no3d", "no3rd")):
        return "no3d", "perfect", rest[4:] if rest.startswith("no3d") else rest[5:], False
    if rest.startswith("dim"):
        return "min", "dim", rest[3:], False
    if rest.startswith("aug"):
        return "maj", "aug", rest[3:], False
    if rest.startswith("min"):
        return "min", "perfect", rest[3:], False
    if rest.startswith("m") and not rest.startswith("maj"):
        return "min", "perfect", rest[1:], False
    if rest.startswith("maj"):
        return "maj", "perfect", rest[3:], True
    return "maj", "perfect", rest, False


def _append_tension(tensions: list[str], tension: str) -> None:
    if tension != "none" and tension not in tensions:
        tensions.append(tension)


def _consume_tension_prefix(rest: str) -> tuple[str | None, str]:
    if rest.startswith("13b5"):
        return "13", rest[2:]
    if rest.startswith("13s11"):
        return "13", rest[2:]
    if rest.startswith("9s11"):
        return "9", rest[1:]
    if rest.startswith("9s5"):
        return "9", rest[1:]
    if rest.startswith("11s5"):
        return "11", rest[2:]
    patterns = (
        ("13b9", "13,b9"),
        ("b13", "b13"),
        ("13b", "b13"),
        ("s11", "#11"),
        ("11s", "#11"),
        ("s9", "#9"),
        ("9s", "#9"),
        ("b9", "b9"),
        ("13", "13"),
        ("11", "11"),
        ("9", "9"),
        ("6", "13"),
    )
    for text, name in patterns:
        if rest.startswith(text):
            return name, rest[len(text) :]
    return None, rest


def _consume_remaining(rest: str, fifth: str, tensions: list[str]) -> tuple[str, tuple[str, ...]]:
    safety = 0
    while rest and safety < 16:
        safety += 1
        if rest.startswith("add"):
            rest = rest[3:]
            continue
        if rest.startswith(("b5", "5b")):
            fifth = "dim"
            rest = rest[2:]
            continue
        if rest.startswith(("s5", "5s")):
            fifth = "aug"
            rest = rest[2:]
            continue

        tension, rest_after = _consume_tension_prefix(rest)
        if tension is None or rest_after == rest:
            raise ValueError(f"unsupported chord suffix remainder: {rest}")
        for part in tension.split(","):
            _append_tension(tensions, part)
        rest = rest_after

    if rest:
        raise ValueError(f"unsupported chord suffix remainder: {rest}")
    return fifth, tuple(sorted(dict.fromkeys(tensions), key=lambda item: TENSION_ORDER.get(item, 99)))


def parse_chord_label(token: str) -> ChordSlots:
    raw = normalize_token(token)
    if raw.startswith("<") and raw.endswith(">"):
        raise ValueError(f"special token is not a chord: {token}")

    body, _, bass_raw = raw.partition("/")
    root, suffix = _split_root(body)
    root_pc = ROOT_TO_PC[root]

    bass = None
    bass_pc = None
    if bass_raw:
        bass, bass_suffix = _split_root(bass_raw)
        if bass_suffix:
            raise ValueError(f"unsupported bass suffix: {token}")
        bass_pc = ROOT_TO_PC[bass]

    third, fifth, rest, explicit_major = _consume_quality(suffix)
    seventh = "none"
    tensions: list[str] = []

    if rest.startswith("maj7"):
        seventh = "maj7"
        rest = rest[4:]
    elif explicit_major and rest.startswith("7"):
        seventh = "maj7"
        rest = rest[1:]
    elif rest.startswith("maj"):
        rest = rest[3:]
        tension, rest_after = _consume_tension_prefix(rest)
        if tension is not None and tension in {"9", "11", "13", "#9", "#11", "b9", "b13"}:
            seventh = "maj7"
            for part in tension.split(","):
                _append_tension(tensions, part)
            rest = rest_after
    elif explicit_major:
        tension, rest_after = _consume_tension_prefix(rest)
        if tension is not None and tension in {"9", "11", "13", "#9", "#11", "b9", "b13"}:
            seventh = "maj7"
            for part in tension.split(","):
                _append_tension(tensions, part)
            rest = rest_after
    elif third == "min" and fifth == "dim" and rest.startswith("7"):
        rest = rest[1:]
        _append_tension(tensions, "13")
    elif rest.startswith("7"):
        seventh = "min7"
        rest = rest[1:]
    elif rest.startswith("b7"):
        seventh = "min7"
        rest = rest[2:]
    elif rest.startswith("add"):
        rest = rest[3:]
    else:
        tension, rest_after = _consume_tension_prefix(rest)
        if tension is not None:
            if tension == "13" and rest.startswith("6"):
                seventh = "none"
            else:
                seventh = "min7"
            for part in tension.split(","):
                _append_tension(tensions, part)
            rest = rest_after

    fifth, parsed_tensions = _consume_remaining(rest, fifth, tensions)
    primary_tension = parsed_tensions[0] if parsed_tensions else "none"
    extra_tensions = parsed_tensions[1:] if parsed_tensions else ()

    return ChordSlots(
        token=raw,
        root=root,
        root_pc=root_pc,
        third=third,
        fifth=fifth,
        seventh=seventh,
        tension=primary_tension,
        extra_tensions=extra_tensions,
        bass=bass,
        bass_pc=bass_pc,
    )


def tension_to_label(tension: str) -> str:
    return {"#9": "#9", "#11": "#11"}.get(tension, tension)


def normalize_parts(
    root: str,
    third: str,
    fifth: str,
    seventh: str,
    tensions: list[str] | tuple[str, ...] | None = None,
) -> tuple[str, str, str, str, tuple[str, ...]]:
    model_root = _normalize_root(normalize_token(root))
    if model_root not in ROOT_TO_PC:
        raise ValueError(f"unsupported root: {root}")

    normalized_third = third or "maj"
    normalized_fifth = fifth or "perfect"
    normalized_seventh = seventh or "none"
    normalized_tensions = [
        str(tension).replace("s", "#") if str(tension).startswith("s") else str(tension)
        for tension in (tensions or [])
        if str(tension or "").strip()
    ]

    if "b5" in normalized_tensions:
        normalized_fifth = "dim"
        normalized_tensions = [tension for tension in normalized_tensions if tension != "b5"]
    if "#5" in normalized_tensions:
        normalized_fifth = "aug"
        normalized_tensions = [tension for tension in normalized_tensions if tension != "#5"]

    if normalized_third not in THIRD_INTERVALS:
        raise ValueError(f"unsupported third: {third}")
    if normalized_fifth not in FIFTH_INTERVALS:
        raise ValueError(f"unsupported fifth: {fifth}")
    if normalized_seventh in {"7", "dom7"}:
        normalized_seventh = "min7"
    if normalized_seventh not in SEVENTH_INTERVALS:
        raise ValueError(f"unsupported seventh: {seventh}")
    for tension in normalized_tensions:
        if tension not in TENSION_INTERVALS or tension == "none":
            raise ValueError(f"unsupported tension: {tension}")

    ordered_tensions = tuple(
        sorted(dict.fromkeys(normalized_tensions), key=lambda item: TENSION_ORDER.get(item, 99))
    )
    return model_root, normalized_third, normalized_fifth, normalized_seventh, ordered_tensions


def slots_to_label(root: str, third: str, fifth: str, seventh: str, tension: str) -> str:
    if third == "min" and fifth == "dim" and seventh == "none" and tension == "none":
        return root + "dim"
    if third == "min" and fifth == "dim" and seventh == "none" and tension == "13":
        return root + "dim7"
    if third == "maj" and fifth == "aug" and seventh == "none" and tension == "none":
        return root + "aug"

    quality = "" if third == "maj" else third
    fifth_suffix = ""
    if fifth == "dim":
        fifth_suffix = "b5"
    elif fifth == "aug":
        fifth_suffix = "#5"

    if third in {"sus2", "sus4"}:
        sus = third
        if tension == "none":
            if seventh == "none":
                return root + sus + fifth_suffix
            if seventh == "min7":
                return root + "7" + sus + fifth_suffix
            if seventh == "maj7":
                return root + sus + "maj7" + fifth_suffix
        tension_label = tension_to_label(tension)
        if seventh == "none":
            if tension == "13":
                return root + sus + "6" + fifth_suffix
            return root + sus + "add" + tension_label + fifth_suffix
        if seventh == "min7":
            return root + "7" + sus + tension_label + fifth_suffix
        if seventh == "maj7":
            return root + sus + "maj7" + tension_label + fifth_suffix

    if tension == "none":
        seventh_suffix = {"none": "", "min7": "7", "maj7": "maj7"}[seventh]
        if not quality and not seventh_suffix and fifth_suffix:
            return root + "add" + fifth_suffix
        return root + quality + seventh_suffix + fifth_suffix

    tension_label = tension_to_label(tension)
    if seventh == "none":
        if tension == "13":
            return root + quality + "6" + fifth_suffix
        return root + quality + "add" + tension_label + fifth_suffix
    if seventh == "min7":
        if tension in {"9", "11", "13"}:
            return root + quality + tension_label + fifth_suffix
        return root + quality + "7" + tension_label + fifth_suffix
    if seventh == "maj7":
        if tension in {"9", "11", "13"}:
            return root + quality + "maj" + tension_label + fifth_suffix
        return root + quality + "maj7" + tension_label + fifth_suffix

    raise ValueError(f"unsupported seventh: {seventh}")


def parts_to_label(
    root: str,
    third: str,
    fifth: str,
    seventh: str,
    tensions: list[str] | tuple[str, ...] | None = None,
) -> str:
    model_root, third, fifth, seventh, ordered_tensions = normalize_parts(
        root,
        third,
        fifth,
        seventh,
        tensions,
    )
    if len(ordered_tensions) <= 1:
        tension = ordered_tensions[0] if ordered_tensions else "none"
        return slots_to_label(model_root, third, fifth, seventh, tension)

    natural_extensions = [tension for tension in ordered_tensions if tension in {"9", "11", "13"}]
    if seventh in {"min7", "maj7"} and third not in {"sus2", "sus4"} and natural_extensions:
        primary = max(natural_extensions, key=lambda tension: {"9": 0, "11": 1, "13": 2}[tension])
        rest = tuple(tension for tension in ordered_tensions if tension != primary)
        return slots_to_label(model_root, third, fifth, seventh, primary) + "".join(
            tension_to_label(tension) for tension in rest
        )

    base = slots_to_label(model_root, third, fifth, seventh, "none")
    suffix = "".join(tension_to_label(tension) for tension in ordered_tensions)
    if seventh == "none":
        return base + "add" + suffix
    if third in {"sus2", "sus4"}:
        return base + "add" + suffix
    return base + suffix


def generate_chord_candidates() -> list[ChordSlots]:
    candidates: list[ChordSlots] = []
    for root in MODEL_ROOTS:
        root_pc = ROOT_TO_PC[root]
        for third in THIRDS:
            for fifth in FIFTHS:
                fifth_interval = FIFTH_INTERVALS[fifth]
                for seventh in SEVENTHS:
                    for tension in TENSIONS:
                        tension_interval = TENSION_INTERVALS[tension]
                        if tension_interval is not None and tension_interval == fifth_interval:
                            continue
                        token = slots_to_label(root, third, fifth, seventh, tension)
                        candidates.append(
                            ChordSlots(
                                token=token,
                                root=root,
                                root_pc=root_pc,
                                third=third,
                                fifth=fifth,
                                seventh=seventh,
                                tension=tension,
                            )
                        )
    return candidates
