"""Pitch12 BiLSTM+Attention inference module.

This mirrors the encoder used by ``tools/train_bilstm_attn_pair_head_small.py``
for the full-data pitch12 run.  The mask position receives only the learned
mask pair id, so the original chord root/pitches are not visible there.
"""

from __future__ import annotations

import math

import torch
from torch import nn
from torch.nn.utils.rnn import pack_padded_sequence, pad_packed_sequence

from chord_model.chord_features import ChordInfo


PITCH_CLASS_COUNT = 12
PAIR_DIM = PITCH_CLASS_COUNT * PITCH_CLASS_COUNT
MASK_PAIR_ID = PAIR_DIM
PAD_PAIR_ID = PAIR_DIM + 1


class Pitch12PairBiLSTMAttention(nn.Module):
    def __init__(
        self,
        d_model: int = 256,
        layers: int = 2,
        dropout: float = 0.1,
        output_dim: int = 12,
    ):
        super().__init__()
        if d_model % 2:
            raise ValueError("d_model must be even for a bidirectional LSTM.")
        self.output_dim = output_dim
        self.pair_embedding = nn.Embedding(PAIR_DIM + 2, d_model, padding_idx=PAD_PAIR_ID)
        self.lstm = nn.LSTM(
            input_size=d_model,
            hidden_size=d_model // 2,
            num_layers=layers,
            batch_first=True,
            bidirectional=True,
            dropout=dropout if layers > 1 else 0.0,
        )
        self.attn_norm = math.sqrt(d_model)
        self.dropout = nn.Dropout(dropout)
        self.combine = nn.Linear(d_model * 2, d_model)
        self.output = nn.Linear(d_model, output_dim)

    def encode_inputs(self, pair_ids: torch.Tensor, pair_mask: torch.Tensor) -> torch.Tensor:
        embedded = self.pair_embedding(pair_ids)
        masked = embedded * pair_mask.unsqueeze(-1).to(embedded.dtype)
        return masked.sum(dim=2)

    def encode(
        self,
        pair_ids: torch.Tensor,
        pair_mask: torch.Tensor,
        lengths: torch.Tensor,
        attention_mask: torch.Tensor,
    ) -> torch.Tensor:
        inputs = self.encode_inputs(pair_ids, pair_mask)
        packed = pack_padded_sequence(
            inputs,
            lengths.detach().cpu(),
            batch_first=True,
            enforce_sorted=False,
        )
        packed_output, _ = self.lstm(packed)
        encoded, _ = pad_packed_sequence(packed_output, batch_first=True, total_length=inputs.shape[1])

        scores = torch.matmul(encoded, encoded.transpose(1, 2)) / self.attn_norm
        scores = scores.masked_fill(~attention_mask.unsqueeze(1), torch.finfo(scores.dtype).min)
        weights = torch.softmax(scores, dim=-1)
        context = torch.matmul(weights, encoded)
        return torch.tanh(self.combine(torch.cat([encoded, context], dim=-1)))

    def forward_with_hidden(
        self,
        pair_ids: torch.Tensor,
        pair_mask: torch.Tensor,
        lengths: torch.Tensor,
        attention_mask: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        combined = self.encode(pair_ids, pair_mask, lengths, attention_mask)
        return self.output(self.dropout(combined)), combined

    def forward(
        self,
        pair_ids: torch.Tensor,
        pair_mask: torch.Tensor,
        lengths: torch.Tensor,
        attention_mask: torch.Tensor,
    ) -> torch.Tensor:
        logits, _ = self.forward_with_hidden(pair_ids, pair_mask, lengths, attention_mask)
        return logits


def pair_ids_for_info(info: ChordInfo) -> list[int]:
    return [
        info.root_pc * PITCH_CLASS_COUNT + pitch_class
        for pitch_class, has_pitch in enumerate(info.pitch_vector)
        if int(has_pitch)
    ]
