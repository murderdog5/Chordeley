from __future__ import annotations

import re
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from backend.harmony import CHORD_SUFFIX, ChordQuality, PITCH_TO_NOTE, parse_chord

PAD_TOKEN = "<pad>"
BOS_TOKEN = "<bos>"
EOS_TOKEN = "<eos>"
BAR_TOKEN = "<bar>"
UNK_TOKEN = "<unk>"
NO_CHORD_TOKEN = "<no-chord>"

SPECIAL_TOKENS = (
    PAD_TOKEN,
    BOS_TOKEN,
    EOS_TOKEN,
    BAR_TOKEN,
    UNK_TOKEN,
    NO_CHORD_TOKEN,
)

DEFAULT_GENRES = ("pop", "soul", "rnb", "neosoul", "jazz", "cinematic")
DEFAULT_TIME_SIGNATURES = ("4/4", "3/4")
DEFAULT_STYLES: tuple[str, ...] = ()
DEFAULT_SUBGENRES: tuple[str, ...] = ()
DEFAULT_REGIONS: tuple[str, ...] = ()

ROOT_TOKENS = tuple(PITCH_TO_NOTE)

QUALITY_TO_TOKEN_SUFFIX: dict[ChordQuality, str] = {
    "major": "maj",
    "minor": "min",
    "dominant7": "7",
    "major7": "maj7",
    "minor7": "min7",
    "dim": "dim",
    "sus2": "sus2",
    "sus4": "sus4",
    "add9": "add9",
}

TOKEN_SUFFIX_TO_QUALITY = {suffix: quality for quality, suffix in QUALITY_TO_TOKEN_SUFFIX.items()}

CONTROL_KIND_ORDER = ("genre", "subgenre", "region", "style", "ts")

CHORD_TOKEN_RE = re.compile(r"^([A-G](?:#|b)?):([a-z0-9#]+)$")
TIME_SIGNATURE_RE = re.compile(r"^\d+/\d+$")


def slugify_control_value(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    if not cleaned:
        raise ValueError("Control token values must contain letters or numbers.")
    return cleaned


def normalize_control_value(kind: str, value: str) -> str:
    normalized_kind = kind.strip().lower()
    if normalized_kind == "ts":
        cleaned = value.strip().replace(" ", "")
        if not TIME_SIGNATURE_RE.match(cleaned):
            raise ValueError(f"Unsupported time signature control value: {value}")
        return cleaned
    return slugify_control_value(value)


def make_control_token(kind: str, value: str) -> str:
    normalized_kind = kind.strip().lower()
    if normalized_kind not in CONTROL_KIND_ORDER:
        raise ValueError(f"Unsupported control token kind: {kind}")
    return f"<{normalized_kind}={normalize_control_value(normalized_kind, value)}>"


def build_chord_token(root: str, quality: ChordQuality) -> str:
    if root not in ROOT_TOKENS:
        raise ValueError(f"Unsupported root note for tokenizer: {root}")
    return f"{root}:{QUALITY_TO_TOKEN_SUFFIX[quality]}"


def chord_to_token(chord_name: str | None) -> str:
    if chord_name is None:
        return NO_CHORD_TOKEN
    cleaned = chord_name.strip()
    if not cleaned or cleaned.upper() == "N.C.":
        return NO_CHORD_TOKEN
    parsed = parse_chord(cleaned)
    return build_chord_token(parsed.root, parsed.quality)


def token_to_display_chord(token: str) -> str | None:
    if token == NO_CHORD_TOKEN:
        return None
    match = CHORD_TOKEN_RE.match(token)
    if not match:
        raise ValueError(f"Token is not a chord token: {token}")
    quality = TOKEN_SUFFIX_TO_QUALITY.get(match.group(2))
    if quality is None:
        raise ValueError(f"Unsupported chord token quality: {token}")
    return f"{match.group(1)}{CHORD_SUFFIX[quality]}"


def build_chord_vocabulary() -> list[str]:
    vocabulary: list[str] = []
    for root in ROOT_TOKENS:
        for quality in QUALITY_TO_TOKEN_SUFFIX:
            vocabulary.append(build_chord_token(root, quality))
    return vocabulary


@dataclass(frozen=True)
class DecodedChordSequence:
    controls: dict[str, list[str]]
    chords: list[str | None]


class ChordTokenizer:
    """Closed-vocabulary tokenizer for bar-level chord sequences."""

    def __init__(
        self,
        *,
        genres: Iterable[str] = DEFAULT_GENRES,
        subgenres: Iterable[str] = DEFAULT_SUBGENRES,
        regions: Iterable[str] = DEFAULT_REGIONS,
        styles: Iterable[str] = DEFAULT_STYLES,
        time_signatures: Iterable[str] = DEFAULT_TIME_SIGNATURES,
    ) -> None:
        control_values = {
            "genre": tuple(dict.fromkeys(normalize_control_value("genre", value) for value in genres)),
            "subgenre": tuple(dict.fromkeys(normalize_control_value("subgenre", value) for value in subgenres)),
            "region": tuple(dict.fromkeys(normalize_control_value("region", value) for value in regions)),
            "style": tuple(dict.fromkeys(normalize_control_value("style", value) for value in styles)),
            "ts": tuple(dict.fromkeys(normalize_control_value("ts", value) for value in time_signatures)),
        }
        tokens = list(SPECIAL_TOKENS)
        for kind in CONTROL_KIND_ORDER:
            tokens.extend(make_control_token(kind, value) for value in control_values[kind])
        tokens.extend(build_chord_vocabulary())
        self.control_values = control_values
        self.vocabulary = tuple(tokens)
        self.token_to_id = {token: index for index, token in enumerate(self.vocabulary)}
        self.id_to_token = {index: token for token, index in self.token_to_id.items()}

    @property
    def vocab_size(self) -> int:
        return len(self.vocabulary)

    @property
    def pad_token_id(self) -> int:
        return self.token_to_id[PAD_TOKEN]

    @property
    def bos_token_id(self) -> int:
        return self.token_to_id[BOS_TOKEN]

    @property
    def eos_token_id(self) -> int:
        return self.token_to_id[EOS_TOKEN]

    @property
    def unk_token_id(self) -> int:
        return self.token_to_id[UNK_TOKEN]

    def encode_token(self, token: str, *, allow_unk: bool = False) -> int:
        token_id = self.token_to_id.get(token)
        if token_id is not None:
            return token_id
        if allow_unk:
            return self.token_to_id[UNK_TOKEN]
        raise KeyError(f"Unknown tokenizer token: {token}")

    def decode_id(self, token_id: int) -> str:
        try:
            return self.id_to_token[token_id]
        except KeyError as exc:
            raise KeyError(f"Unknown token id: {token_id}") from exc

    def chord_token(self, chord_name: str | None) -> str:
        return chord_to_token(chord_name)

    def encode_chord(self, chord_name: str | None, *, allow_unk: bool = False) -> int:
        return self.encode_token(self.chord_token(chord_name), allow_unk=allow_unk)

    def control_token(self, kind: str, value: str) -> str:
        token = make_control_token(kind, value)
        if token not in self.token_to_id:
            raise KeyError(f"Tokenizer was not initialized with control token: {token}")
        return token

    @staticmethod
    def _dedupe_preserve_order(values: Iterable[str]) -> list[str]:
        seen: set[str] = set()
        ordered: list[str] = []
        for value in values:
            normalized = value.strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            ordered.append(normalized)
        return ordered

    def _append_control_tokens(
        self,
        tokens: list[str],
        *,
        kind: str,
        values: Iterable[str],
    ) -> None:
        for value in self._dedupe_preserve_order(values):
            tokens.append(self.control_token(kind, value))

    def tokenize_progression(
        self,
        chords: Iterable[str | None],
        *,
        genre: str | None = None,
        genres: Iterable[str] = (),
        subgenre: str | None = None,
        region: str | None = None,
        styles: Iterable[str] = (),
        time_signature: str | None = "4/4",
        add_bos: bool = True,
        add_eos: bool = True,
    ) -> list[str]:
        tokens: list[str] = []
        if add_bos:
            tokens.append(BOS_TOKEN)
        genre_values = []
        if genre is not None:
            genre_values.append(genre)
        genre_values.extend(genres)
        self._append_control_tokens(tokens, kind="genre", values=genre_values)
        if subgenre is not None:
            tokens.append(self.control_token("subgenre", subgenre))
        if region is not None:
            tokens.append(self.control_token("region", region))
        self._append_control_tokens(tokens, kind="style", values=styles)
        if time_signature is not None:
            tokens.append(self.control_token("ts", time_signature))
        for chord_name in chords:
            tokens.append(BAR_TOKEN)
            tokens.append(self.chord_token(chord_name))
        if add_eos:
            tokens.append(EOS_TOKEN)
        return tokens

    def encode_progression(
        self,
        chords: Iterable[str | None],
        *,
        genre: str | None = None,
        genres: Iterable[str] = (),
        subgenre: str | None = None,
        region: str | None = None,
        styles: Iterable[str] = (),
        time_signature: str | None = "4/4",
        add_bos: bool = True,
        add_eos: bool = True,
        allow_unk: bool = False,
    ) -> list[int]:
        tokens = self.tokenize_progression(
            chords,
            genre=genre,
            genres=genres,
            subgenre=subgenre,
            region=region,
            styles=styles,
            time_signature=time_signature,
            add_bos=add_bos,
            add_eos=add_eos,
        )
        return [self.encode_token(token, allow_unk=allow_unk) for token in tokens]

    def decode_tokens(self, token_ids: Iterable[int]) -> list[str]:
        return [self.decode_id(token_id) for token_id in token_ids]

    def decode_progression(self, token_ids: Iterable[int]) -> DecodedChordSequence:
        controls = {kind: [] for kind in CONTROL_KIND_ORDER}
        chords: list[str | None] = []
        pending_bar = False
        for token in self.decode_tokens(token_ids):
            if token in {PAD_TOKEN, BOS_TOKEN, EOS_TOKEN, UNK_TOKEN}:
                continue
            if token == BAR_TOKEN:
                pending_bar = True
                continue
            if token.startswith("<") and token.endswith(">"):
                inner = token[1:-1]
                if "=" not in inner:
                    continue
                kind, value = inner.split("=", 1)
                if kind in controls:
                    controls[kind].append(value)
                continue
            if pending_bar:
                chords.append(token_to_display_chord(token))
                pending_bar = False
        return DecodedChordSequence(
            controls={kind: values for kind, values in controls.items() if values},
            chords=chords,
        )

    def vocab_metadata(self) -> dict[str, object]:
        return {
            "vocab_size": self.vocab_size,
            "control_values": {
                kind: list(values) for kind, values in self.control_values.items()
            },
            "vocabulary": list(self.vocabulary),
        }

    @classmethod
    def from_vocab_metadata(cls, metadata: dict[str, object]) -> "ChordTokenizer":
        control_values = metadata.get("control_values")
        if not isinstance(control_values, dict):
            raise ValueError("Tokenizer vocab metadata is missing control_values.")
        tokenizer = cls(
            genres=tuple(control_values.get("genre", ())),
            subgenres=tuple(control_values.get("subgenre", ())),
            regions=tuple(control_values.get("region", ())),
            styles=tuple(control_values.get("style", ())),
            time_signatures=tuple(control_values.get("ts", ())),
        )
        expected_vocabulary = metadata.get("vocabulary")
        if isinstance(expected_vocabulary, list) and tuple(expected_vocabulary) != tokenizer.vocabulary:
            raise ValueError("Tokenizer vocabulary reconstructed from metadata does not match the saved vocabulary.")
        return tokenizer


def build_default_chord_tokenizer() -> ChordTokenizer:
    return ChordTokenizer()


def load_chord_tokenizer_from_vocab(path: str | Path) -> ChordTokenizer:
    metadata = json.loads(Path(path).read_text())
    return ChordTokenizer.from_vocab_metadata(metadata)
