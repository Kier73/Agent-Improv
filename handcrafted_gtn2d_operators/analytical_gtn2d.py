"""Direct analytical authoring and binary inspection of sealed .gtn2d weight operators.

Constructs cryptographically sealed `.gtn2d` binary delta files directly from closed-form
linear algebra — zero backpropagation, zero optimizer loops, zero BF16 teacher weights:
  1. Zero-data weight-space SVD spectral dampening on `embedding_projection.weight`.
  2. Unlabeled activation-cone nulling (baked-in ABTT) as an exact rank-k `.gtn2d` operator:
         Delta_W = -alpha * U_k @ (U_k^T @ W)
     so (W + Delta_W) x = (I - alpha * U_k U_k^T) (W x) natively inside the model.
  3. Unlabeled power-law spectral equalizer as an exact rank-r `.gtn2d` operator.
  4. Closed-form pair-contrastive ridge operator (exact 512x512 linear solve in ~5 ms).
  5. Exact low-rank algebraic stacking with existing `.gtn2d` patches.
"""

from __future__ import annotations

import json
import struct
import sys
import time
import zlib
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import torch
import torch.nn.functional as F

_THIS_DIR = Path(__file__).resolve().parent
_IMPROV_DIR = _THIS_DIR.parent
if str(_IMPROV_DIR) not in sys.path:
    sys.path.insert(0, str(_IMPROV_DIR))

from gtn_activation_repair.activation_repair import save_sealed_gtn2d_patch
from sharded_gtn_v2.codec import DELTA_MAGIC, verify_chunk

PROJ_TENSOR = "language_model.embedding_projection.weight"


def inspect_gtn2d_binary(patch_path: Path) -> Dict[str, Any]:
    """Parse raw bytes of a .gtn2d file and verify header, alignment, Q16.16 ranks, and seals."""
    blob = patch_path.read_bytes()
    v = verify_chunk(blob, expected_magic=DELTA_MAGIC)
    magic, version, chunk_idx, num_entries, meta_len, body_len, val5, _ = struct.unpack_from(
        "<8sIIIIQQ24s", blob, 0
    )
    entries = v.get("entries", [])
    content = blob[64:-64]
    body_start = v.get("meta_aligned", 0)
    tensor_specs = []
    for ent in entries:
        pay = content[body_start + ent["offset"] : body_start + ent["offset"] + ent["length"]]
        m, r, n = struct.unpack_from("<III", pay, 0)
        raw_q16 = zlib.decompress(pay[12:])
        tensor_specs.append({
            "tensor": ent["tensor"],
            "shape": [int(m), int(n)],
            "rank": int(r),
            "compressed_bytes": len(pay),
            "q16_raw_bytes": len(raw_q16),
        })
    return {
        "filename": patch_path.name,
        "size_bytes": len(blob),
        "size_kb": round(len(blob) / 1024.0, 2),
        "aligned_64b": (len(blob) % 64) == 0,
        "magic": magic.decode("ascii", errors="replace").rstrip("\x00"),
        "version": int(version),
        "num_entries": int(num_entries),
        "val5_guard": int(val5),
        "seal_ok": bool(v["ok"]),
        "sha256": v.get("sha256", ""),
        "tensors": tensor_specs,
    }


def _balance_factors(a_mat: np.ndarray, b_mat: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Balance column/row norms of (A, B) so Q16.16 fixed-point quantization has minimal drift."""
    a64 = a_mat.astype(np.float64)
    b64 = b_mat.astype(np.float64)
    na = np.linalg.norm(a64, axis=0)
    nb = np.linalg.norm(b64, axis=1)
    scale = np.sqrt(np.maximum(nb, 1e-12) / np.maximum(na, 1e-12))
    a_bal = (a64 * scale[None, :]).astype(np.float32)
    b_bal = (b64 / scale[:, None]).astype(np.float32)
    return a_bal, b_bal


def author_zero_data_weight_iso(
    w_proj: torch.Tensor,
    k: int,
    alpha: float,
) -> Tuple[Dict[str, Tuple[np.ndarray, np.ndarray]], float]:
    """Zero-data analytical operator: damp top-k singular values of W itself."""
    t0 = time.perf_counter()
    w = w_proj.detach().cpu().numpy().astype(np.float64)  # [768, 512]
    u, s, vt = np.linalg.svd(w, full_matrices=False)
    a_r = -alpha * (u[:, :k] * s[:k][None, :])
    b_r = vt[:k, :]
    a_bal, b_bal = _balance_factors(a_r, b_r)
    return {PROJ_TENSOR: (a_bal, b_bal)}, round((time.perf_counter() - t0) * 1000.0, 2)


def author_unlabeled_abtt_operator(
    w_proj: torch.Tensor,
    h_unlabeled: torch.Tensor,
    k: int,
    alpha: float = 1.0,
) -> Tuple[Dict[str, Tuple[np.ndarray, np.ndarray]], float]:
    """Unlabeled analytical ABTT baked directly into `embedding_projection.weight`.

    Given unlabeled pre-projection activations H [N, 512] and W [768, 512], computes
    pre-norm outputs Y = H W^T [N, 768] and its top-k right singular directions U_k [768, k]
    (uncentered so u_1 captures the dominant axial mean cone!).
    Exact rank-k weight delta:
        Delta_W = -alpha * U_k @ (U_k^T @ W)
    so (W + Delta_W) h = (I - alpha * U_k U_k^T) (W h) natively inside the model.
    """
    t0 = time.perf_counter()
    w = w_proj.detach().cpu().numpy().astype(np.float64)       # [768, 512]
    h = h_unlabeled.detach().cpu().numpy().astype(np.float64)  # [N, 512]
    y = h @ w.T                                                 # [N, 768]
    # Uncentered SVD so the dominant axial mean-cone direction is top singular vector u_1
    _, _, vt = np.linalg.svd(y, full_matrices=False)
    u_k = vt[:k, :].T                                           # [768, k]
    a_r = -alpha * u_k                                          # [768, k]
    b_r = u_k.T @ w                                             # [k, 512]
    a_bal, b_bal = _balance_factors(a_r, b_r)
    return {PROJ_TENSOR: (a_bal, b_bal)}, round((time.perf_counter() - t0) * 1000.0, 2)


def author_unlabeled_spectral_equalizer(
    w_proj: torch.Tensor,
    h_unlabeled: torch.Tensor,
    rank: int = 16,
    gamma: float = 0.35,
    drop_top1: bool = True,
) -> Tuple[Dict[str, Tuple[np.ndarray, np.ndarray]], float]:
    """Unlabeled power-law spectral equalizer baked into `embedding_projection.weight`.

    On top-r singular directions (U_r, s_r) of Y = H W^T:
      - Optionally nulls u_1 (axial mean cone) if drop_top1=True
      - Maps remaining top singular values s_i -> c * s_i^gamma to flatten anisotropy
    Exact rank-r delta: Delta_W = U_r @ diag(gain_i - 1) @ (U_r^T @ W).
    """
    t0 = time.perf_counter()
    w = w_proj.detach().cpu().numpy().astype(np.float64)
    h = h_unlabeled.detach().cpu().numpy().astype(np.float64)
    y = h @ w.T
    _, s, vt = np.linalg.svd(y, full_matrices=False)
    r = min(rank, len(s))
    u_r = vt[:r, :].T  # [768, r]
    s_r = np.maximum(s[:r], 1e-8)

    # Anchor scale to the median of the top-r singular values so overall norm stays balanced
    ref_s = float(np.median(s_r[1:] if (drop_top1 and r > 1) else s_r))
    gains = (s_r / ref_s) ** (gamma - 1.0)
    if drop_top1:
        gains[0] = 0.0
    delta_gains = gains - 1.0

    a_r = u_r * delta_gains[None, :]  # [768, r]
    b_r = u_r.T @ w                   # [r, 512]
    a_bal, b_bal = _balance_factors(a_r, b_r)
    return {PROJ_TENSOR: (a_bal, b_bal)}, round((time.perf_counter() - t0) * 1000.0, 2)


def author_closedform_contrastive_operator(
    w_proj: torch.Tensor,
    h_queries: torch.Tensor,
    h_docs: torch.Tensor,
    rank: int = 24,
    pos_pull: float = 0.55,
    neg_push: float = 0.20,
    ridge_lambda: float = 15.0,
) -> Tuple[Dict[str, Tuple[np.ndarray, np.ndarray]], float]:
    """Closed-form analytical pair-contrastive operator (ZERO backpropagation, ~5 ms).

    Steps:
      1. Compute base pre-norm outputs Y = H W^T for queries & docs, remove axial mean cone u_1.
      2. Construct analytical de-anisotropized targets T:
           t_q = norm(y_q_clean + pos_pull * (y_d_clean - y_q_clean) - neg_push * (y_hardneg - y_q_clean))
           t_d = norm(y_d_clean + pos_pull * (y_q_clean - y_d_clean) - neg_push * (y_hardneg_q - y_d_clean))
         rescaled to match original mean output norm.
      3. Solve exact ridge regression for Delta_W in closed form:
           Delta_W* = (T - H W^T)^T H (H^T H + lambda * I)^{-1}
      4. Truncate Delta_W* via exact rank-r SVD -> (A_r, B_r).
    """
    t0 = time.perf_counter()
    w = w_proj.detach().cpu().numpy().astype(np.float64)     # [768, 512]
    hq = h_queries.detach().cpu().numpy().astype(np.float64) # [N, 512]
    hd = h_docs.detach().cpu().numpy().astype(np.float64)    # [N, 512]
    n_pairs = hq.shape[0]

    h_all = np.concatenate([hq, hd], axis=0)  # [2N, 512]
    y_all = h_all @ w.T                       # [2N, 768]
    mean_norm = float(np.mean(np.linalg.norm(y_all, axis=1)))

    # Remove dominant axial mean cone u_1
    _, _, vt = np.linalg.svd(y_all, full_matrices=False)
    u1 = vt[0:1, :].T  # [768, 1]
    y_clean = y_all - (y_all @ u1) @ u1.T
    y_unit = y_clean / np.maximum(np.linalg.norm(y_clean, axis=1, keepdims=True), 1e-12)

    yq = y_unit[:n_pairs]
    yd = y_unit[n_pairs:]

    # Hardest in-batch negative for each query and each doc (strictly within training pairs)
    sim = yq @ yd.T  # [N, N]
    sim_masked = sim.copy()
    np.fill_diagonal(sim_masked, -1e9)
    hard_d_idx = np.argmax(sim_masked, axis=1)
    hard_q_idx = np.argmax(sim_masked, axis=0)

    tq = yq + pos_pull * (yd - yq) - neg_push * (yd[hard_d_idx] - yq)
    td = yd + pos_pull * (yq - yd) - neg_push * (yq[hard_q_idx] - yd)
    tq = tq / np.maximum(np.linalg.norm(tq, axis=1, keepdims=True), 1e-12) * mean_norm
    td = td / np.maximum(np.linalg.norm(td, axis=1, keepdims=True), 1e-12) * mean_norm
    t_all = np.concatenate([tq, td], axis=0)  # [2N, 768]

    # Exact 512x512 ridge solve: Delta_W* = (T - Y)^T H (H^T H + lambda I)^{-1}
    residual = t_all - y_all  # [2N, 768]
    d_in = h_all.shape[1]
    gram = h_all.T @ h_all + ridge_lambda * np.eye(d_in, dtype=np.float64)
    rhs = h_all.T @ residual  # [512, 768]
    delta_w = np.linalg.solve(gram, rhs).T  # [768, 512]

    u, s, vt_dw = np.linalg.svd(delta_w, full_matrices=False)
    r = min(rank, len(s))
    sq = np.sqrt(np.maximum(s[:r], 0.0))
    a_r = (u[:, :r] * sq[None, :]).astype(np.float32)
    b_r = (sq[:, None] * vt_dw[:r, :]).astype(np.float32)
    return {PROJ_TENSOR: (a_r, b_r)}, round((time.perf_counter() - t0) * 1000.0, 2)


def compose_deltas_exact_svd(
    base_deltas: Dict[str, Tuple[torch.Tensor, torch.Tensor]],
    add_factors: Dict[str, Tuple[np.ndarray, np.ndarray]],
    max_proj_rank: int = 56,
) -> Dict[str, Tuple[np.ndarray, np.ndarray]]:
    """Algebraically stack a hand-coded .gtn2d operator onto an existing .gtn2d patch."""
    out: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    all_keys = sorted(set(base_deltas.keys()) | set(add_factors.keys()))
    for k in all_keys:
        if k in base_deltas and k in add_factors:
            a1 = base_deltas[k][0].detach().cpu().numpy().astype(np.float64)
            b1 = base_deltas[k][1].detach().cpu().numpy().astype(np.float64)
            a2 = add_factors[k][0].astype(np.float64)
            b2 = add_factors[k][1].astype(np.float64)
            a_cat = np.concatenate([a1, a2], axis=1)
            b_cat = np.concatenate([b1, b2], axis=0)
            # Re-orthogonalize cleanly via two-QR SVD (zero dense materialization)
            qa, ra = np.linalg.qr(a_cat, mode="reduced")
            qb, rb = np.linalg.qr(b_cat.T, mode="reduced")
            core = ra @ rb.T
            u, s, vt = np.linalg.svd(core, full_matrices=False)
            r = min(max_proj_rank, len(s))
            sq = np.sqrt(np.maximum(s[:r], 0.0))
            out[k] = (
                ((qa @ u[:, :r]) * sq[None, :]).astype(np.float32),
                (sq[:, None] * (vt[:r, :] @ qb.T)).astype(np.float32),
            )
        elif k in base_deltas:
            out[k] = (
                base_deltas[k][0].detach().cpu().numpy().astype(np.float32),
                base_deltas[k][1].detach().cpu().numpy().astype(np.float32),
            )
        else:
            out[k] = (add_factors[k][0].astype(np.float32), add_factors[k][1].astype(np.float32))
    return out


def seal_and_inspect(
    out_path: Path,
    factors: Dict[str, Tuple[np.ndarray, np.ndarray]],
    merkle_root: str,
    strategy_name: str,
) -> Dict[str, Any]:
    """Write sealed .gtn2d file and run independent raw-byte binary inspection."""
    meta = save_sealed_gtn2d_patch(out_path, factors, merkle_root, strategy_name)
    insp = inspect_gtn2d_binary(out_path)
    assert insp["seal_ok"] and insp["aligned_64b"]
    return {**meta, "binary_inspection": insp}
