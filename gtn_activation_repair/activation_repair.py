"""Activation-aware covariance-weighted low-rank .gtn2d self-repair & sealed serialization.

Given a compressed weight matrix W_hat, its BF16 reference W, and measured input
activations X (shape [N_tok, d_in]) from a calibration corpus:

1. Naive Weight-Space SVD (baseline ablation):
     E = W - W_hat  ~  U_r S_r V_r^T
     Minimizes ||E - A_r B_r||_F^2 (ignores activation geometry).

2. Activation-Aware Covariance-Weighted Self-Repair (ours):
     Let Sigma = (1/N) X^T X + lambda * I  (d_in x d_in SPD covariance).
     Let C = Sigma^{1/2} via eigendecomposition (C C^T = Sigma).
     Compute rank-r SVD of the whitened residual:
         E @ C  ~  U_r S_r V_r^T
     Map back to weight space:
         A_r = U_r * sqrt(S_r)
         B_r = sqrt(S_r) * (V_r^T @ C^{-1})
     Then Delta_W = A_r @ B_r provably minimizes the output activation drift
         ||(W - W_hat - Delta_W) X^T||_F^2
     over all rank-r matrices!

3. Sealed Multi-Tensor .gtn2d Patch File:
     Quantizes every (A_r, B_r) factor pair using sharded_gtn_v2's Q16.16 integer
     zlib codec and wraps all repaired layers into a single <= 5 MB cryptographically
     sealed .gtn2d file (with (I*)^8 ARX seal, 5-adic valuation guard, and SHA-256).
"""

from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import torch

_THIS_DIR = Path(__file__).resolve().parent
_IMPROV_DIR = _THIS_DIR.parent
if str(_IMPROV_DIR) not in sys.path:
    sys.path.insert(0, str(_IMPROV_DIR))

from sharded_gtn_v2.codec import (
    CODEC_PROCEDURAL_LOWRANK_Q16,
    DELTA_MAGIC,
    MAX_CHUNK_BYTES,
    decode_chunk,
    encode_chunk,
    encode_lowrank_q16_zlib,
    verify_chunk,
)


def compute_weight_svd_lowrank(
    w_orig: torch.Tensor,
    w_hat: torch.Tensor,
    rank: int,
) -> Tuple[np.ndarray, np.ndarray]:
    """Standard unweighted rank-r SVD of E = W_orig - W_hat -> (A_r [out, r], B_r [r, in])."""
    e = (w_orig - w_hat).float().cpu().numpy().astype(np.float64)
    u, s, vt = np.linalg.svd(e, full_matrices=False)
    r = min(rank, len(s))
    sq = np.sqrt(np.maximum(s[:r], 0.0))
    a_r = (u[:, :r] * sq[None, :]).astype(np.float32)
    b_r = (sq[:, None] * vt[:r, :]).astype(np.float32)
    return a_r, b_r


def compute_activation_aware_lowrank(
    w_orig: torch.Tensor,
    w_hat: torch.Tensor,
    x_act: torch.Tensor,
    rank: int,
    damp_rel: float = 1e-3,
) -> Tuple[np.ndarray, np.ndarray]:
    """Activation-covariance-weighted rank-r repair minimizing ||(E - A_r B_r) X^T||_F^2."""
    e = (w_orig - w_hat).float().cpu().numpy().astype(np.float64)
    x = x_act.float().cpu().numpy().astype(np.float64)
    n_tok = max(1, x.shape[0])
    d_in = x.shape[1]

    cov = (x.T @ x) / float(n_tok)
    tr_mean = float(np.trace(cov)) / float(d_in)
    lam = max(damp_rel * tr_mean, 1e-6)
    cov_reg = cov + lam * np.eye(d_in, dtype=np.float64)

    eigvals, eigvecs = np.linalg.eigh(cov_reg)
    eigvals = np.maximum(eigvals, 1e-12)
    sqrt_ev = np.sqrt(eigvals)
    inv_sqrt_ev = 1.0 / sqrt_ev

    c_mat = (eigvecs * sqrt_ev[None, :]) @ eigvecs.T
    c_inv = (eigvecs * inv_sqrt_ev[None, :]) @ eigvecs.T

    ec = e @ c_mat
    u, s, vt = np.linalg.svd(ec, full_matrices=False)
    r = min(rank, len(s))
    sq = np.sqrt(np.maximum(s[:r], 0.0))
    a_r = (u[:, :r] * sq[None, :]).astype(np.float32)
    b_r = ((sq[:, None] * vt[:r, :]) @ c_inv).astype(np.float32)
    return a_r, b_r


def save_sealed_gtn2d_patch(
    patch_path: Path,
    factors: Dict[str, Tuple[np.ndarray, np.ndarray]],
    manifest_merkle_root: str,
    strategy_name: str,
) -> Dict[str, Any]:
    """Serialize all repaired (A_r, B_r) low-rank factors into a single sealed <= 5 MB .gtn2d file."""
    entries: List[Dict[str, Any]] = []
    payloads: List[bytes] = []
    for name in sorted(factors.keys()):
        a_r, b_r = factors[name]
        payload = encode_lowrank_q16_zlib(a_r, b_r)
        entries.append({
            "tensor": name,
            "codec": "PROCEDURAL_LOWRANK_Q16",
            "codec_id": CODEC_PROCEDURAL_LOWRANK_Q16,
            "orig_shape": [int(a_r.shape[0]), int(b_r.shape[1])],
            "row_start": 0,
            "row_end": int(a_r.shape[0]),
            "rank": int(a_r.shape[1]),
            "base_merkle_root": manifest_merkle_root,
            "strategy": strategy_name,
        })
        payloads.append(payload)

    blob, meta = encode_chunk(0, entries, payloads, magic=DELTA_MAGIC)
    if len(blob) > MAX_CHUNK_BYTES:
        raise RuntimeError(f"Patch {patch_path.name} exceeded 5 MB limit: {len(blob)} bytes")

    patch_path.parent.mkdir(parents=True, exist_ok=True)
    patch_path.write_bytes(blob)
    v = verify_chunk(blob, expected_magic=DELTA_MAGIC)
    assert v["ok"], f"Self-verification failed on {patch_path}: {v}"
    return {
        "filename": patch_path.name,
        "size_bytes": len(blob),
        "size_mb": round(len(blob) / (1024.0 * 1024.0), 4),
        "under_5mb_limit": len(blob) <= MAX_CHUNK_BYTES,
        "num_repaired_tensors": len(entries),
        "sha256": v["sha256"],
        "istar8_hex": meta["istar8_hex"],
        "val5_guard": meta["val5_guard"],
    }


def load_sealed_gtn2d_patch(patch_path: Path) -> Dict[str, Tuple[torch.Tensor, torch.Tensor]]:
    """Verify cryptographic seals and decode all (A_r, B_r) delta factor tensors from a .gtn2d file."""
    blob = patch_path.read_bytes()
    entries, payloads = decode_chunk(blob, expected_magic=DELTA_MAGIC)
    deltas: Dict[str, Tuple[torch.Tensor, torch.Tensor]] = {}
    for ent, payload in zip(entries, payloads):
        m, r, n = struct.unpack_from("<III", payload, 0)
        raw = zlib.decompress(payload[12:])
        u_len = m * r * 4
        a_r = (np.frombuffer(raw[:u_len], dtype="<i4").reshape(m, r).astype(np.float64) / 65536.0).astype(np.float32)
        b_r = (np.frombuffer(raw[u_len:], dtype="<i4").reshape(r, n).astype(np.float64) / 65536.0).astype(np.float32)
        deltas[ent["tensor"]] = (torch.from_numpy(a_r), torch.from_numpy(b_r))
    return deltas
