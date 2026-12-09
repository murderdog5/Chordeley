"""Pitchclass2vec-style masked chord models.

Each chord is represented as a set of Root x Absolute Pitch pairs.  For
example, G7 is encoded as (G,G), (G,B), (G,D), and (G,F), and the chord vector
is the sum of the learned pair embeddings.

The masked slot receives no root/pitch pair from the original chord.  It uses
only a learned mask-state embedding plus position/context information.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math

try:
    import torch
    from torch import nn
    import torch.nn.functional as F
except Exception:  # pragma: no cover - allows py_compile without ML deps.
    torch = None
    nn = None
    F = None


@dataclass
class Pitchclass2VecConfig:
    vocab_size: int
    pad_id: int
    start_id: int
    end_id: int
    unk_id: int
    mask_id: int
    seq_len: int = 128
    d_model: int = 256
    pair_vocab_size: int = 144
    max_pairs: int = 12
    model_type: str = "transformer"
    n_heads: int = 8
    n_layers: int = 4
    lstm_layers: int = 2
    dropout: float = 0.1

    def to_dict(self) -> dict:
        return asdict(self)


if nn is not None:

    class Pitchclass2VecMaskedModel(nn.Module):
        """Masked chord model using Root x Absolute Pitch pair embeddings."""

        NORMAL_SPECIAL_TYPE = 0
        START_SPECIAL_TYPE = 1
        END_SPECIAL_TYPE = 2
        UNK_SPECIAL_TYPE = 3
        MASK_SPECIAL_TYPE = 4
        PAD_SPECIAL_TYPE = 5

        def __init__(self, config: Pitchclass2VecConfig):
            super().__init__()
            self.config = config
            self.pair_embedding = nn.Embedding(config.pair_vocab_size, config.d_model)
            self.special_embedding = nn.Embedding(6, config.d_model)
            self.position_embedding = nn.Embedding(config.seq_len, config.d_model)
            self.input_norm = nn.LayerNorm(config.d_model)
            self.dropout = nn.Dropout(config.dropout)

            if config.model_type == "transformer":
                encoder_layer = nn.TransformerEncoderLayer(
                    d_model=config.d_model,
                    nhead=config.n_heads,
                    dim_feedforward=config.d_model * 4,
                    dropout=config.dropout,
                    activation="gelu",
                    batch_first=True,
                    norm_first=True,
                )
                self.sequence_model = nn.TransformerEncoder(encoder_layer, num_layers=config.n_layers)
                self.output_norm = nn.LayerNorm(config.d_model)
                self.attention_query = None
                self.attention_key = None
                self.attention_value = None
                self.attention_out = None
            elif config.model_type == "bilstm_attention":
                if config.d_model % 2 != 0:
                    raise ValueError("d_model must be even for bilstm_attention")
                self.sequence_model = nn.LSTM(
                    input_size=config.d_model,
                    hidden_size=config.d_model // 2,
                    num_layers=config.lstm_layers,
                    dropout=config.dropout if config.lstm_layers > 1 else 0.0,
                    bidirectional=True,
                    batch_first=True,
                )
                self.attention_query = nn.Linear(config.d_model, config.d_model, bias=False)
                self.attention_key = nn.Linear(config.d_model, config.d_model, bias=False)
                self.attention_value = nn.Linear(config.d_model, config.d_model, bias=False)
                self.attention_out = nn.Linear(config.d_model * 2, config.d_model)
                self.output_norm = nn.LayerNorm(config.d_model)
            else:
                raise ValueError(f"Unsupported model_type: {config.model_type}")

            self.label_head = nn.Linear(config.d_model, config.vocab_size)

        def _special_types(self, input_ids):
            special_types = torch.zeros_like(input_ids)
            special_types = torch.where(
                input_ids == self.config.start_id,
                torch.full_like(special_types, self.START_SPECIAL_TYPE),
                special_types,
            )
            special_types = torch.where(
                input_ids == self.config.end_id,
                torch.full_like(special_types, self.END_SPECIAL_TYPE),
                special_types,
            )
            special_types = torch.where(
                input_ids == self.config.unk_id,
                torch.full_like(special_types, self.UNK_SPECIAL_TYPE),
                special_types,
            )
            special_types = torch.where(
                input_ids == self.config.mask_id,
                torch.full_like(special_types, self.MASK_SPECIAL_TYPE),
                special_types,
            )
            special_types = torch.where(
                input_ids == self.config.pad_id,
                torch.full_like(special_types, self.PAD_SPECIAL_TYPE),
                special_types,
            )
            return special_types

        def embed_chords(self, input_ids, pair_ids, pair_mask):
            pair_vectors = self.pair_embedding(pair_ids)
            pair_vectors = pair_vectors * pair_mask.to(dtype=pair_vectors.dtype).unsqueeze(-1)
            chord_vectors = pair_vectors.sum(dim=2)

            special_vectors = self.special_embedding(self._special_types(input_ids))
            batch_size, seq_len = input_ids.shape
            positions = torch.arange(seq_len, device=input_ids.device).unsqueeze(0).expand(batch_size, -1)
            hidden = chord_vectors + special_vectors + self.position_embedding(positions)
            return self.dropout(self.input_norm(hidden))

        def _encode_transformer(self, hidden, attention_mask):
            key_padding_mask = attention_mask == 0 if attention_mask is not None else None
            hidden = self.sequence_model(hidden, src_key_padding_mask=key_padding_mask)
            return self.output_norm(hidden), None

        def _encode_bilstm_attention(self, hidden, attention_mask):
            if attention_mask is None:
                lengths = torch.full(
                    (hidden.shape[0],),
                    hidden.shape[1],
                    dtype=torch.long,
                    device=hidden.device,
                )
            else:
                lengths = attention_mask.sum(dim=1).clamp(min=1).to(dtype=torch.long)

            packed = nn.utils.rnn.pack_padded_sequence(
                hidden,
                lengths.cpu(),
                batch_first=True,
                enforce_sorted=False,
            )
            packed_output, _ = self.sequence_model(packed)
            encoded, _ = nn.utils.rnn.pad_packed_sequence(
                packed_output,
                batch_first=True,
                total_length=hidden.shape[1],
            )

            query = self.attention_query(encoded)
            key = self.attention_key(encoded)
            value = self.attention_value(encoded)
            scores = torch.matmul(query, key.transpose(1, 2)) / math.sqrt(self.config.d_model)
            if attention_mask is not None:
                scores = scores.masked_fill(attention_mask[:, None, :] == 0, -1e9)
            attention_weights = torch.softmax(scores, dim=-1)
            context = torch.matmul(attention_weights, value)
            encoded = self.attention_out(torch.cat([encoded, context], dim=-1))
            encoded = self.output_norm(encoded)
            return encoded, attention_weights

        def forward(
            self,
            input_ids,
            pair_ids,
            pair_mask,
            attention_mask=None,
            labels=None,
            return_attention: bool = False,
        ):
            hidden = self.embed_chords(input_ids, pair_ids, pair_mask)

            if self.config.model_type == "transformer":
                hidden, attention_weights = self._encode_transformer(hidden, attention_mask)
            else:
                hidden, attention_weights = self._encode_bilstm_attention(hidden, attention_mask)

            label_logits = self.label_head(hidden)
            loss = None
            if labels is not None:
                loss = F.cross_entropy(
                    label_logits.reshape(-1, self.config.vocab_size),
                    labels.reshape(-1),
                    ignore_index=-100,
                )

            output = {
                "loss": loss,
                "label_loss": loss,
                "label_logits": label_logits,
            }
            if return_attention:
                output["attention_weights"] = attention_weights
            return output

else:

    class Pitchclass2VecMaskedModel:  # type: ignore[no-redef]
        def __init__(self, *_args, **_kwargs):
            raise RuntimeError("PyTorch is required to use Pitchclass2VecMaskedModel")
