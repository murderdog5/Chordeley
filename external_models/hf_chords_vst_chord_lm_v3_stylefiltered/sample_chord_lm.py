#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
from transformers import LlamaForCausalLM

from backend.chord_tokenizer import BAR_TOKEN, EOS_TOKEN, load_chord_tokenizer_from_vocab


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Sample chord continuations from a trained chord LM."
    )
    parser.add_argument("--model-dir", default="artifacts/chords-vst-llama-chord-lm-v1")
    parser.add_argument("--vocab-file", default=None)
    parser.add_argument("--prompt-chords", default="Cmaj7,Am7,Dm7,G7")
    parser.add_argument("--genre", default=None)
    parser.add_argument("--subgenre", default=None)
    parser.add_argument("--time-signature", default="4/4")
    parser.add_argument("--max-new-bars", type=int, default=4)
    parser.add_argument("--temperature", type=float, default=0.9)
    parser.add_argument("--top-p", type=float, default=0.95)
    parser.add_argument("--num-return-sequences", type=int, default=4)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def split_prompt_chords(raw_value: str) -> list[str]:
    return [part.strip() for part in raw_value.split(",") if part.strip()]


def trim_after_generated_bars(tokens: list[str], *, max_new_bars: int) -> list[str]:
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


def main() -> None:
    args = parse_args()
    torch.manual_seed(args.seed)

    model_dir = Path(args.model_dir)
    vocab_file = Path(args.vocab_file) if args.vocab_file else model_dir / "chord_tokenizer_vocab.json"
    tokenizer = load_chord_tokenizer_from_vocab(vocab_file)

    model = LlamaForCausalLM.from_pretrained(model_dir)
    model.eval()
    if torch.cuda.is_available():
        model.to("cuda")

    prompt_chords = split_prompt_chords(args.prompt_chords)
    prompt_tokens = tokenizer.tokenize_progression(
        prompt_chords,
        genre=args.genre,
        subgenre=args.subgenre,
        time_signature=args.time_signature,
        add_bos=True,
        add_eos=False,
    )
    prompt_ids = [tokenizer.encode_token(token) for token in prompt_tokens]

    input_ids = torch.tensor([prompt_ids], dtype=torch.long, device=model.device)
    generated = model.generate(
        input_ids=input_ids,
        max_new_tokens=(args.max_new_bars * 2) + 4,
        do_sample=True,
        temperature=args.temperature,
        top_p=args.top_p,
        num_return_sequences=args.num_return_sequences,
        pad_token_id=tokenizer.pad_token_id,
        bos_token_id=tokenizer.bos_token_id,
        eos_token_id=tokenizer.eos_token_id,
    )

    outputs: list[dict[str, object]] = []
    for sequence in generated:
        token_ids = sequence.tolist()
        tokens = tokenizer.decode_tokens(token_ids)
        generated_tokens = tokens[len(prompt_tokens):]
        generated_tokens = trim_after_generated_bars(generated_tokens, max_new_bars=args.max_new_bars)
        full_tokens = prompt_tokens + generated_tokens
        decoded = tokenizer.decode_progression(
            [tokenizer.encode_token(token, allow_unk=True) for token in full_tokens]
        )
        outputs.append(
            {
                "tokens": full_tokens,
                "controls": decoded.controls,
                "chords": decoded.chords,
            }
        )

    print(json.dumps(outputs, indent=2))


if __name__ == "__main__":
    main()
