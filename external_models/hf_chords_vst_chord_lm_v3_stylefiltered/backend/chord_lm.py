from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable

import torch

from backend.chord_tokenizer import BAR_TOKEN, EOS_TOKEN, ChordTokenizer, load_chord_tokenizer_from_vocab
from backend.harmony import chord_to_midi

DEFAULT_CHORD_LM_DEVICE = "cuda" if torch.cuda.is_available() else "cpu"


@dataclass(frozen=True)
class ChordLmSettings:
    model_dir: str
    device: str = DEFAULT_CHORD_LM_DEVICE
    temperature: float = 0.9
    top_p: float = 0.95
    repetition_penalty: float = 1.2
    num_return_sequences: int = 4
    max_context_bars: int = 128


@dataclass(frozen=True)
class ChordLmSuggestion:
    bars: list[tuple[int, str]]
    diagnostics: dict[str, str | int | float | bool | None]


class LocalChordLmPredictor:
    def __init__(self, settings: ChordLmSettings) -> None:
        self.settings = settings
        self.model_dir = Path(settings.model_dir)
        self.tokenizer = self._load_tokenizer(self.model_dir)
        self.model = self._load_model(self.model_dir, settings.device)

    @staticmethod
    def _load_tokenizer(model_dir: Path) -> ChordTokenizer:
        vocab_path = model_dir / "chord_tokenizer_vocab.json"
        if not vocab_path.exists():
            raise FileNotFoundError(f"Chord LM vocab file not found: {vocab_path}")
        return load_chord_tokenizer_from_vocab(vocab_path)

    @staticmethod
    def _load_model(model_dir: Path, device: str):
        try:
            from transformers import LlamaForCausalLM
        except ImportError as exc:
            raise RuntimeError("transformers is required to load the chord LM.") from exc
        model = LlamaForCausalLM.from_pretrained(model_dir)
        model.to(device)
        model.eval()
        return model

    def suggest(
        self,
        *,
        observed_progression: list[tuple[int, str]],
        fallback_anchor_chord: str,
        genre: str,
        target_bar_start: int,
        predict_bars: int,
        time_signature: str = "4/4",
        seed: int | None = None,
        temperature: float | None = None,
        top_p: float | None = None,
        repetition_penalty: float | None = None,
        num_return_sequences: int | None = None,
        max_context_bars: int | None = None,
    ) -> ChordLmSuggestion:
        context_bars_limit = max_context_bars if max_context_bars is not None else self.settings.max_context_bars
        prompt_bars = [chord for _bar, chord in observed_progression[-context_bars_limit :]]
        if not prompt_bars:
            prompt_bars = [fallback_anchor_chord]

        prompt_tokens = self.tokenizer.tokenize_progression(
            prompt_bars,
            genre=genre,
            time_signature=time_signature,
            add_bos=True,
            add_eos=False,
        )

        max_pos = getattr(self.model.config, "max_position_embeddings", 256)
        max_new_tokens = (predict_bars * 2) + 6
        while len(prompt_tokens) + max_new_tokens > max_pos and len(prompt_bars) > 1:
            prompt_bars.pop(0)
            prompt_tokens = self.tokenizer.tokenize_progression(
                prompt_bars,
                genre=genre,
                time_signature=time_signature,
                add_bos=True,
                add_eos=False,
            )

        prompt_ids = [self.tokenizer.encode_token(token) for token in prompt_tokens]
        generated = self._generate(
            prompt_ids,
            predict_bars=predict_bars,
            seed=seed,
            temperature=temperature,
            top_p=top_p,
            repetition_penalty=repetition_penalty,
            num_return_sequences=num_return_sequences,
        )

        ranked_candidates: dict[tuple[str | None, ...], tuple[list[str | None], float]] = {}
        for sequence in generated:
            generated_tokens = self._generated_tokens(
                sequence.tolist(),
                prompt_tokens=prompt_tokens,
                max_new_bars=predict_bars,
            )
            full_tokens = prompt_tokens + generated_tokens
            decoded = self.tokenizer.decode_progression(
                [self.tokenizer.encode_token(token, allow_unk=True) for token in full_tokens]
            )
            generated_chords = decoded.chords[len(prompt_bars) : len(prompt_bars) + predict_bars]
            if not generated_chords:
                continue
            score = self._score_candidate(prompt_bars, generated_chords)
            key = tuple(generated_chords)
            previous = ranked_candidates.get(key)
            if previous is None or score > previous[1]:
                ranked_candidates[key] = (generated_chords, score)

        if not ranked_candidates:
            raise RuntimeError("Chord LM generated no chord candidates.")

        candidates = sorted(ranked_candidates.values(), key=lambda item: item[1], reverse=True)
        best_chords, best_score = candidates[0]
        bars = [
            (target_bar_start + index, chord)
            for index, chord in enumerate(best_chords)
            if chord is not None
        ]
        return ChordLmSuggestion(
            bars=bars,
            diagnostics={
                "source": "chord-lm",
                "model_dir": str(self.model_dir),
                "candidate_count": len(candidates),
                "unique_candidate_count": len(ranked_candidates),
                "prompt_bars": len(prompt_bars),
                "score": round(best_score, 6),
                "temperature": temperature if temperature is not None else self.settings.temperature,
                "top_p": top_p if top_p is not None else self.settings.top_p,
                "seed": seed,
                "best_continuation": " | ".join(chord or "<no-chord>" for chord in best_chords),
            },
        )

    def _generate(
        self,
        prompt_ids: list[int],
        *,
        predict_bars: int,
        seed: int | None = None,
        temperature: float | None = None,
        top_p: float | None = None,
        repetition_penalty: float | None = None,
        num_return_sequences: int | None = None,
    ) -> torch.Tensor:
        input_ids = torch.tensor([prompt_ids], dtype=torch.long, device=self.model.device)
        max_new_tokens = (predict_bars * 2) + 6
        generation_kwargs = {
            "input_ids": input_ids,
            "max_new_tokens": max_new_tokens,
            "do_sample": True,
            "temperature": temperature if temperature is not None else self.settings.temperature,
            "top_p": top_p if top_p is not None else self.settings.top_p,
            "repetition_penalty": (
                repetition_penalty if repetition_penalty is not None else self.settings.repetition_penalty
            ),
            "num_return_sequences": max(
                1,
                num_return_sequences if num_return_sequences is not None else self.settings.num_return_sequences,
            ),
            "pad_token_id": self.tokenizer.pad_token_id,
            "bos_token_id": self.tokenizer.bos_token_id,
            "eos_token_id": self.tokenizer.eos_token_id,
        }
        if seed is not None:
            generator = torch.Generator(device=self.model.device.type)
            generator.manual_seed(int(seed))
            generation_kwargs["generator"] = generator
        with torch.no_grad():
            try:
                return self.model.generate(**generation_kwargs)
            except ValueError as exc:
                # Older transformers builds used in Kaggle may reject the `generator`
                # kwarg even though seeded sampling is otherwise supported.
                if "model_kwargs" not in str(exc) or "generator" not in str(exc):
                    raise
                generation_kwargs.pop("generator", None)
                if seed is not None:
                    torch.manual_seed(int(seed))
                    if torch.cuda.is_available():
                        torch.cuda.manual_seed_all(int(seed))
                return self.model.generate(**generation_kwargs)

    @staticmethod
    def _score_candidate(prompt_bars: list[str], chords: list[str | None]) -> float:
        compact = [chord for chord in chords if chord is not None]
        if not compact:
            return float("-inf")
        unique_ratio = len(set(compact)) / len(compact)
        movement_ratio = sum(1 for left, right in zip(compact, compact[1:]) if left != right) / max(1, len(compact) - 1)
        immediate_repeats = sum(1 for left, right in zip(compact, compact[1:]) if left == right)
        prompt_repeat_penalty = 1.0 if compact == prompt_bars[: len(compact)] else 0.0
        short_loop_penalty = 0.0
        if len(compact) >= 4 and compact[0] == compact[2] and compact[1] == compact[3]:
            short_loop_penalty += 1.25
        if len(set(compact)) == 1:
            short_loop_penalty += 1.5
        cadence_bonus = 0.25 if compact[-1] != compact[0] else 0.0
        return (unique_ratio * 2.0) + (movement_ratio * 1.5) + cadence_bonus - (immediate_repeats * 0.75) - prompt_repeat_penalty - short_loop_penalty

    @staticmethod
    def _trim_after_generated_bars(tokens: list[str], *, max_new_bars: int) -> list[str]:
        new_bar_count = 0
        trimmed: list[str] = []
        for token in tokens:
            if token == EOS_TOKEN:
                trimmed.append(token)
                break
            if token == BAR_TOKEN:
                if new_bar_count >= max_new_bars:
                    break
                new_bar_count += 1
            trimmed.append(token)
        return trimmed

    def _generated_tokens(self, token_ids: list[int], *, prompt_tokens: list[str], max_new_bars: int) -> list[str]:
        tokens = self.tokenizer.decode_tokens(token_ids)
        generated_tokens = tokens[len(prompt_tokens) :]
        return self._trim_after_generated_bars(generated_tokens, max_new_bars=max_new_bars)


@lru_cache(maxsize=1)
def get_local_chord_lm_predictor() -> LocalChordLmPredictor:
    model_dir = os.getenv("CHORD_MODEL_DIR", "").strip()
    if not model_dir:
        raise RuntimeError("CHORD_MODEL_DIR is not set.")
    settings = ChordLmSettings(
        model_dir=model_dir,
        device=os.getenv("CHORD_MODEL_DEVICE", DEFAULT_CHORD_LM_DEVICE),
        temperature=float(os.getenv("CHORD_MODEL_TEMPERATURE", "1.05")),
        top_p=float(os.getenv("CHORD_MODEL_TOP_P", "0.98")),
        repetition_penalty=float(os.getenv("CHORD_MODEL_REPETITION_PENALTY", "1.2")),
        num_return_sequences=int(os.getenv("CHORD_MODEL_NUM_RETURN_SEQUENCES", "16")),
        max_context_bars=int(os.getenv("CHORD_MODEL_MAX_CONTEXT_BARS", "128")),
    )
    return LocalChordLmPredictor(settings)


def voice_chord_midis(chord_name: str, min_midi: int | None = None, max_midi: int | None = None) -> list[int]:
    notes = chord_to_midi(chord_name)
    if not notes or (min_midi is None and max_midi is None):
        return notes
    lo = min_midi if min_midi is not None else 0
    hi = max_midi if max_midi is not None else 127
    if lo > hi:
        lo, hi = hi, lo
    mid = (lo + hi) / 2
    voiced: list[int] = []
    for note in notes:
        pitch_class = note % 12
        octave = round(mid / 12) * 12
        candidate = octave + pitch_class
        while candidate < lo:
            candidate += 12
        while candidate > hi:
            candidate -= 12
        if candidate < lo:
            candidate = lo
        if candidate > hi:
            candidate = hi
        voiced.append(candidate)
    return sorted(set(voiced))


def observed_progression_from_bars(chord_bars: Iterable[tuple[int, str]]) -> list[tuple[int, str]]:
    return sorted(((int(bar), chord) for bar, chord in chord_bars), key=lambda item: item[0])
