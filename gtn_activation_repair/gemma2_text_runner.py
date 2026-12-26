"""24-layer embeddinggemma-2 bidirectional text encoder over BF16 or .gtn2c shards.

Loads all 413 language_model.* tensors either from:
  1. Ground-truth BF16 `model.safetensors`, OR
  2. Cryptographically verified <= 5 MB `.gtn2c` chunks in `sharded_gtn_v2/chunks/`
     (checking SHA-256, (I*)^8 ARX involution seal, and 5-adic guard on every chunk),
     with optional low-rank `.gtn2d` additive repair deltas applied in-memory.

Supports exact input activation capture X_m for every 2D linear projection matrix
across all 24 layers + embedding_projection to drive closed-loop activation-aware
self-repair.
"""

from __future__ import annotations

import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import torch
import torch.nn.functional as F
from safetensors import safe_open
from tokenizers import Tokenizer

_THIS_DIR = Path(__file__).resolve().parent
_IMPROV_DIR = _THIS_DIR.parent
if str(_IMPROV_DIR) not in sys.path:
    sys.path.insert(0, str(_IMPROV_DIR))

from sharded_gtn_v2.codec import (
    CODEC_EXACT_Q16_ZLIB,
    CODEC_FWHT_Q4G128_ZLIB,
    decode_chunk,
    decode_exact_q16_zlib,
    decode_fwht_q4g128_zlib,
    verify_chunk,
)

MODEL_DIR = Path(os.environ.get(
    "AGENT_IMPROV_MODEL_DIR",
    str(_IMPROV_DIR / "assets" / "embeddinggemma-2"),
))
SAFETENSORS_PATH = Path(os.environ.get(
    "AGENT_IMPROV_SAFETENSORS_PATH",
    str(MODEL_DIR / "model.safetensors"),
))
TOKENIZER_PATH = Path(os.environ.get(
    "AGENT_IMPROV_TOKENIZER_PATH",
    str(MODEL_DIR / "tokenizer.json"),
))
SHARDED_DIR = _IMPROV_DIR / "sharded_gtn_v2"
CHUNKS_DIR = SHARDED_DIR / "chunks"
MANIFEST_PATH = SHARDED_DIR / "manifest.json"

FULL_ATTN_LAYERS = {5, 11, 17, 23}
HIDDEN_SIZE = 512
NUM_LAYERS = 24
RMS_EPS = 1e-6


def load_tokenizer() -> Tokenizer:
    """Load the exact tokenizer asset supplied with the model release."""
    if not TOKENIZER_PATH.is_file():
        raise FileNotFoundError(
            f"Gemma tokenizer not found at {TOKENIZER_PATH}. "
            "Set AGENT_IMPROV_TOKENIZER_PATH or AGENT_IMPROV_MODEL_DIR to the "
            "directory containing the matching tokenizer.json."
        )
    return Tokenizer.from_file(str(TOKENIZER_PATH))


def tokenize_batch(tokenizer: Tokenizer, texts: Sequence[str], max_len: int = 64) -> Tuple[torch.Tensor, torch.Tensor]:
    """Tokenize a list of strings into padded (input_ids, attention_mask) tensors."""
    seqs = [tokenizer.encode(t).ids[:max_len] for t in texts]
    max_t = max(len(s) for s in seqs)
    ids = torch.zeros((len(seqs), max_t), dtype=torch.long)
    mask = torch.zeros((len(seqs), max_t), dtype=torch.float32)
    for i, s in enumerate(seqs):
        ids[i, : len(s)] = torch.tensor(s, dtype=torch.long)
        mask[i, : len(s)] = 1.0
    return ids, mask


def load_lm_weights_bf16() -> Tuple[Dict[str, torch.Tensor], float]:
    """Load all 413 language_model.* tensors as float32 from BF16 safetensors."""
    t0 = time.perf_counter()
    if not SAFETENSORS_PATH.is_file():
        raise FileNotFoundError(
            f"BF16 source weights not found at {SAFETENSORS_PATH}. "
            "Set AGENT_IMPROV_SAFETENSORS_PATH if this optional reference is available."
        )
    weights: Dict[str, torch.Tensor] = {}
    with safe_open(str(SAFETENSORS_PATH), framework="pt") as f:
        for k in f.keys():
            if k.startswith("language_model."):
                weights[k] = f.get_tensor(k).float()
    return weights, (time.perf_counter() - t0) * 1000.0


def load_lm_weights_from_gtn2c(verify_seals: bool = True) -> Tuple[Dict[str, torch.Tensor], Dict[str, Any]]:
    """Decode all language_model.* tensors directly from <= 5 MB .gtn2c shards on disk."""
    t0 = time.perf_counter()
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    lm_chunks = [c for c in manifest["chunks"] if c["tower"] == "language_model"]
    # Pre-allocate buffers by tensor name using manifest shapes
    buffers: Dict[str, np.ndarray] = {}
    verified_chunks = 0
    total_chunk_bytes = 0

    for ch_meta in lm_chunks:
        cpath = CHUNKS_DIR / ch_meta["filename"]
        blob = cpath.read_bytes()
        total_chunk_bytes += len(blob)
        if verify_seals:
            v = verify_chunk(blob)
            if not v["ok"]:
                raise RuntimeError(f"Chunk integrity failed for {ch_meta['filename']}: {v}")
            if v["sha256"] != ch_meta["sha256"]:
                raise RuntimeError(f"SHA-256 mismatch for {ch_meta['filename']}")
            verified_chunks += 1

        entries, payloads = decode_chunk(blob)
        for ent, payload in zip(entries, payloads):
            tname = ent["tensor"]
            orig_shape = tuple(ent["orig_shape"])
            codec_name = ent.get("codec", "")
            codec_id = int(ent.get("codec_id", CODEC_FWHT_Q4G128_ZLIB if codec_name == "FWHT_Q4G128_ZLIB" else CODEC_EXACT_Q16_ZLIB))
            r0 = int(ent["row_start"])
            r1 = int(ent["row_end"])

            if codec_id == CODEC_FWHT_Q4G128_ZLIB:
                arr = decode_fwht_q4g128_zlib(payload)
            elif codec_id == CODEC_EXACT_Q16_ZLIB:
                slice_shape = (r1 - r0, orig_shape[1]) if (len(orig_shape) == 2 and (r0 != 0 or r1 != orig_shape[0])) else orig_shape
                arr = decode_exact_q16_zlib(payload, slice_shape)
            else:
                raise ValueError(f"Unsupported codec_id={codec_id} for {tname}")

            if len(orig_shape) == 2 and (r0 != 0 or r1 != orig_shape[0]):
                if tname not in buffers:
                    buffers[tname] = np.empty(orig_shape, dtype=np.float32)
                buffers[tname][r0:r1, :] = arr.reshape(r1 - r0, orig_shape[1])
            else:
                buffers[tname] = arr.reshape(orig_shape)

    weights = {k: torch.from_numpy(v) for k, v in buffers.items()}
    meta = {
        "lm_chunks_loaded": len(lm_chunks),
        "lm_chunks_seal_verified": verified_chunks,
        "lm_total_chunk_bytes": total_chunk_bytes,
        "lm_tensors_decoded": len(weights),
        "decode_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
    return weights, meta


def _rmsnorm(x: torch.Tensor, weight: torch.Tensor, eps: float = RMS_EPS) -> torch.Tensor:
    inv_rms = torch.rsqrt(x.pow(2).mean(dim=-1, keepdim=True) + eps)
    return x * inv_rms * weight


def _apply_rope(x: torch.Tensor, theta: float) -> torch.Tensor:
    """Apply rotary position embeddings to x of shape [B, H, T, D]."""
    _b, _h, t_len, d = x.shape
    half = d // 2
    freqs = 1.0 / (theta ** (torch.arange(0, half, dtype=torch.float32) / float(half)))
    pos = torch.arange(t_len, dtype=torch.float32)
    angles = torch.outer(pos, freqs)  # [T, half]
    cos = torch.cos(angles)[None, None, :, :]
    sin = torch.sin(angles)[None, None, :, :]
    x1 = x[..., :half]
    x2 = x[..., half:]
    return torch.cat([x1 * cos - x2 * sin, x2 * cos + x1 * sin], dim=-1)


@torch.no_grad()
def forward_embeddinggemma2_text(
    weights: Dict[str, torch.Tensor],
    input_ids: torch.Tensor,
    attention_mask: torch.Tensor,
    *,
    capture_activations: bool = False,
    deltas: Optional[Dict[str, Tuple[torch.Tensor, torch.Tensor]]] = None,
) -> Tuple[torch.Tensor, Dict[str, torch.Tensor]]:
    """Run exact 24-layer embeddinggemma-2 text encoder forward pass.

    If `deltas` is provided, maps tensor_name -> (A_r, B_r) where effective weight is
    W_eff = W + A_r @ B_r (applied matrix-free via x @ W^T + (x @ B_r^T) @ A_r^T).

    Returns (l2_normalized_embeddings [B, 768], captured_input_activations dict).
    """
    captured: Dict[str, List[torch.Tensor]] = {}
    bsz, seq_len = input_ids.shape
    mask_bool = attention_mask > 0.5  # [B, T]

    def linear(x: torch.Tensor, name: str) -> torch.Tensor:
        if capture_activations:
            if x.ndim == 3:
                flat = x[mask_bool]  # [N_valid_tok, d_in]
            else:
                flat = x  # [B, d_in]
            captured.setdefault(name, []).append(flat.detach().clone())
        w = weights[name]
        y = F.linear(x, w)
        if deltas is not None and name in deltas:
            a_r, b_r = deltas[name]
            # (x @ B_r^T) @ A_r^T
            y = y + F.linear(F.linear(x, b_r), a_r)
        return y

    # 1. Token embeddings scaled by sqrt(hidden_size)
    emb = F.embedding(input_ids, weights["language_model.embed_tokens.weight"])
    h = emb * math.sqrt(float(HIDDEN_SIZE))

    # 2. Per-layer embeddings (PLE) projection: [B, T, 512] -> [B, T, 24, 512]
    ple_all = linear(h, "language_model.ple.per_layer_model_projection.weight")
    ple_all = ple_all.view(bsz, seq_len, NUM_LAYERS, HIDDEN_SIZE)
    ple_all = _rmsnorm(ple_all, weights["language_model.ple.per_layer_projection_norm.weight"])

    # Bidirectional padding attention bias [B, 1, 1, T]
    attn_bias = torch.where(mask_bool[:, None, None, :], 0.0, -1e9)

    # 3. 24 Transformer layers
    for layer_idx in range(NUM_LAYERS):
        pfx = f"language_model.layers.{layer_idx}"
        is_full = layer_idx in FULL_ATTN_LAYERS
        n_heads = 4
        n_kv = 1 if is_full else 2
        head_dim = 512 if is_full else 256
        theta = 1_000_000.0 if is_full else 10_000.0

        # Self-attention block
        normed = _rmsnorm(h, weights[f"{pfx}.input_layernorm.weight"])
        q = linear(normed, f"{pfx}.self_attn.q_proj.weight").view(bsz, seq_len, n_heads, head_dim)
        k = linear(normed, f"{pfx}.self_attn.k_proj.weight").view(bsz, seq_len, n_kv, head_dim)
        v = linear(normed, f"{pfx}.self_attn.v_proj.weight").view(bsz, seq_len, n_kv, head_dim)

        q = _rmsnorm(q, weights[f"{pfx}.self_attn.q_norm.weight"]).transpose(1, 2)  # [B, H, T, D]
        k = _rmsnorm(k, weights[f"{pfx}.self_attn.k_norm.weight"]).transpose(1, 2)
        v = v.transpose(1, 2)

        q = _apply_rope(q, theta)
        k = _apply_rope(k, theta)

        if n_kv != n_heads:
            rep = n_heads // n_kv
            k = k.repeat_interleave(rep, dim=1)
            v = v.repeat_interleave(rep, dim=1)

        scores = torch.matmul(q, k.transpose(-2, -1)) * (1.0 / math.sqrt(float(head_dim)))
        scores = scores + attn_bias
        probs = torch.softmax(scores, dim=-1)
        ctx = torch.matmul(probs, v).transpose(1, 2).contiguous().view(bsz, seq_len, n_heads * head_dim)
        attn_out = linear(ctx, f"{pfx}.self_attn.o_proj.weight")
        attn_out = _rmsnorm(attn_out, weights[f"{pfx}.post_attention_layernorm.weight"])
        h = h + attn_out

        # GeGLU MLP block
        ff_in = _rmsnorm(h, weights[f"{pfx}.pre_feedforward_layernorm.weight"])
        gate = F.gelu(linear(ff_in, f"{pfx}.mlp.gate_proj.weight"), approximate="tanh")
        up = linear(ff_in, f"{pfx}.mlp.up_proj.weight")
        ff_out = linear(gate * up, f"{pfx}.mlp.down_proj.weight")
        ff_out = _rmsnorm(ff_out, weights[f"{pfx}.post_feedforward_layernorm.weight"])
        h = h + ff_out

        # Per-Layer Embedding (PLE) residual gating block
        ple_gate = F.gelu(linear(h, f"{pfx}.ple_block.per_layer_input_gate.weight"), approximate="tanh")
        ple_out = linear(ple_gate * ple_all[:, :, layer_idx, :], f"{pfx}.ple_block.per_layer_projection.weight")
        ple_out = _rmsnorm(ple_out, weights[f"{pfx}.ple_block.post_per_layer_input_norm.weight"])
        h = h + ple_out

        # Layer scalar
        h = h * weights[f"{pfx}.layer_scalar"]

    # 4. Final norm -> mean pooling over valid tokens -> 768-dim embedding projection -> L2 norm
    h = _rmsnorm(h, weights["language_model.norm.weight"])
    m_exp = attention_mask.unsqueeze(-1)
    pooled = (h * m_exp).sum(dim=1) / m_exp.sum(dim=1).clamp(min=1.0)
    proj = linear(pooled, "language_model.embedding_projection.weight")
    out_emb = F.normalize(proj, p=2, dim=-1)

    act_map = {k: torch.cat(vs, dim=0) for k, vs in captured.items()}
    return out_emb, act_map
