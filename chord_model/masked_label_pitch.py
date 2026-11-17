"""Masked Label+Pitch Transformer.

Input tensors:
- input_ids: [batch, seq_len] chord-label ids. Masked positions use mask_id.
- pitch_inputs: [batch, seq_len, 12] pitch vectors. Masked positions must be 0.
- attention_mask: [batch, seq_len], 1 for real tokens and 0 for padding.

Outputs:
- label_logits: [batch, seq_len, vocab_size]
- pitch_logits: [batch, seq_len, 12]

Loss:
- Cross entropy for chord labels at whole-chord masked positions.
- BCE-with-logits for pitch labels at the same masked positions.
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
class MaskedLabelPitchConfig:
    vocab_size: int
    pad_id: int
    mask_id: int
    seq_len: int = 128
    d_model: int = 256
    n_heads: int = 8
    n_layers: int = 6
    dropout: float = 0.1
    pitch_loss_weight: float = 0.3

    def to_dict(self) -> dict:
        return asdict(self)


if nn is not None:

    class LabelPitchMaskedTransformer(nn.Module):
        def __init__(self, config: MaskedLabelPitchConfig):
            super().__init__()
            self.config = config
            self.label_embedding = nn.Embedding(
                config.vocab_size,
                config.d_model,
                padding_idx=config.pad_id,
            )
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
            self.label_head = nn.Linear(config.d_model, config.vocab_size)
            self.pitch_head = nn.Linear(config.d_model, 12)

        def forward(
            self,
            input_ids,
            pitch_inputs,
            attention_mask=None,
            labels=None,
            pitch_labels=None,
            loss_mask=None,
        ):
            batch_size, seq_len = input_ids.shape
            positions = torch.arange(seq_len, device=input_ids.device).unsqueeze(0)
            hidden = (
                self.label_embedding(input_ids)
                + self.pitch_projection(pitch_inputs.float())
                + self.position_embedding(positions)
            )

            key_padding_mask = None
            if attention_mask is not None:
                key_padding_mask = attention_mask == 0

            hidden = self.encoder(hidden, src_key_padding_mask=key_padding_mask)
            hidden = self.norm(hidden)

            label_logits = self.label_head(hidden)
            pitch_logits = self.pitch_head(hidden)

            loss = None
            label_loss = None
            pitch_loss = None
            if labels is not None:
                label_loss = F.cross_entropy(
                    label_logits.reshape(-1, self.config.vocab_size),
                    labels.reshape(-1),
                    ignore_index=-100,
                )
                loss = label_loss

            if pitch_labels is not None and loss_mask is not None:
                active = loss_mask.bool()
                if active.any():
                    pitch_loss = F.binary_cross_entropy_with_logits(
                        pitch_logits[active],
                        pitch_labels.float()[active],
                    )
                    loss = (
                        pitch_loss * self.config.pitch_loss_weight
                        if loss is None
                        else loss + self.config.pitch_loss_weight * pitch_loss
                    )

            return {
                "loss": loss,
                "label_loss": label_loss,
                "pitch_loss": pitch_loss,
                "label_logits": label_logits,
                "pitch_logits": pitch_logits,
            }

else:

    class LabelPitchMaskedTransformer:  # type: ignore[no-redef]
        def __init__(self, *_args, **_kwargs):
            raise RuntimeError("PyTorch is required to use LabelPitchMaskedTransformer")
