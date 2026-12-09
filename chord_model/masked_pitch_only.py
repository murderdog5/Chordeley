"""Masked Pitch-only Transformer.

Input tensors:
- pitch_inputs: [batch, seq_len, 12] pitch-class vectors.
- attention_mask: [batch, seq_len], 1 for real/context/masked positions and
  0 for padding.
- masked positions use an all-zero pitch vector and are selected by loss_mask.

Outputs:
- pitch_logits: [batch, seq_len, 12]

Loss:
- BCE-with-logits for pitch labels at whole-chord masked positions.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

try:
    import torch
    from torch import nn
    import torch.nn.functional as F
except Exception:  # pragma: no cover - allows py_compile without ML deps.
    torch = None
    nn = None
    F = None


@dataclass
class MaskedPitchOnlyConfig:
    seq_len: int = 128
    d_model: int = 256
    n_heads: int = 8
    n_layers: int = 6
    dropout: float = 0.1

    def to_dict(self) -> dict:
        return asdict(self)


if nn is not None:

    class PitchOnlyMaskedTransformer(nn.Module):
        def __init__(self, config: MaskedPitchOnlyConfig):
            super().__init__()
            self.config = config
            self.pitch_projection = nn.Linear(12, config.d_model)
            self.position_embedding = nn.Embedding(config.seq_len, config.d_model)
            encoder_layer = nn.TransformerEncoderLayer(
                d_model=config.d_model,
                nhead=config.n_heads,
                dim_feedforward=config.d_model * 4,
                dropout=config.dropout,
                activation="gelu",
                batch_first=True,
                norm_first=True,
            )
            self.encoder = nn.TransformerEncoder(encoder_layer, num_layers=config.n_layers)
            self.norm = nn.LayerNorm(config.d_model)
            self.pitch_head = nn.Linear(config.d_model, 12)

        def forward(
            self,
            pitch_inputs,
            attention_mask=None,
            pitch_labels=None,
            loss_mask=None,
        ):
            _batch_size, seq_len = pitch_inputs.shape[:2]
            positions = torch.arange(seq_len, device=pitch_inputs.device).unsqueeze(0)
            hidden = self.pitch_projection(pitch_inputs.float()) + self.position_embedding(positions)

            key_padding_mask = None
            if attention_mask is not None:
                key_padding_mask = attention_mask == 0

            hidden = self.encoder(hidden, src_key_padding_mask=key_padding_mask)
            hidden = self.norm(hidden)
            pitch_logits = self.pitch_head(hidden)

            loss = None
            pitch_loss = None
            if pitch_labels is not None and loss_mask is not None:
                active = loss_mask.bool()
                if active.any():
                    pitch_loss = F.binary_cross_entropy_with_logits(
                        pitch_logits[active],
                        pitch_labels.float()[active],
                    )
                    loss = pitch_loss

            return {
                "loss": loss,
                "pitch_loss": pitch_loss,
                "pitch_logits": pitch_logits,
            }

else:

    class PitchOnlyMaskedTransformer:  # type: ignore[no-redef]
        def __init__(self, *_args, **_kwargs):
            raise RuntimeError("PyTorch is required to use PitchOnlyMaskedTransformer")
