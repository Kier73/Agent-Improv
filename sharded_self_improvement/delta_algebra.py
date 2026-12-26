"""Composable .gtn2d low-rank delta algebra and retrieval evaluation utilities."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch

from sharded_gtn_v2.codec import DELTA_MAGIC, verify_chunk


def verify_delta_seal(patch_path: Path) -> Dict[str, Any]:
    """Verify SHA-256, (I*)^8 ARX seal, and 5-adic guard on a .gtn2d file from disk."""
    blob = patch_path.read_bytes()
    v = verify_chunk(blob, expected_magic=DELTA_MAGIC)
    if not v["ok"]:
        raise RuntimeError(f"Delta seal verification failed for {patch_path}: {v}")
    return {
        "filename": patch_path.name,
        "size_bytes": len(blob),
        "size_mb": round(len(blob) / (1024.0 * 1024.0), 4),
        "sha256": v["sha256"],
        "ok": True,
    }


def compose_deltas(
    delta_a: Dict[str, Tuple[torch.Tensor, torch.Tensor]],
    delta_b: Dict[str, Tuple[torch.Tensor, torch.Tensor]],
    scale_a: float = 1.0,
    scale_b: float = 1.0,
) -> Dict[str, Tuple[torch.Tensor, torch.Tensor]]:
    """Exact algebraic composition of two low-rank .gtn2d delta dictionaries.

    For any shared tensor name with (A1, B1) and (A2, B2):
        scale_a * (A1 @ B1) + scale_b * (A2 @ B2)
            = [scale_a * A1, scale_b * A2] @ [B1; B2]
    which is exact (zero rank-truncation error).
    """
    composed: Dict[str, Tuple[torch.Tensor, torch.Tensor]] = {}
    all_keys = sorted(set(delta_a.keys()) | set(delta_b.keys()))
    for k in all_keys:
        in_a = k in delta_a
        in_b = k in delta_b
        if in_a and in_b:
            a1, b1 = delta_a[k]
            a2, b2 = delta_b[k]
            a_cat = torch.cat([a1 * scale_a, a2 * scale_b], dim=1)
            b_cat = torch.cat([b1, b2], dim=0)
            composed[k] = (a_cat, b_cat)
        elif in_a:
            a1, b1 = delta_a[k]
            composed[k] = (a1 * scale_a, b1)
        else:
            a2, b2 = delta_b[k]
            composed[k] = (a2 * scale_b, b2)
    return composed


def evaluate_retrieval_suite(
    embs: torch.Tensor,
    n_pairs: int,
    ref_embs: Optional[torch.Tensor] = None,
) -> Dict[str, Any]:
    """Evaluate 24-way query->document retrieval, hard-negative margin, and optional reference alignment."""
    q_embs = embs[:n_pairs]
    d_embs = embs[n_pairs : 2 * n_pairs]
    sim = (q_embs @ d_embs.T).detach().cpu().numpy()  # [N, N]

    top1 = 0
    top3 = 0
    mrr_sum = 0.0
    pos_sims: List[float] = []
    hard_neg_sims: List[float] = []
    margins: List[float] = []

    for i in range(n_pairs):
        row = sim[i]
        pos = float(row[i])
        neg_row = np.delete(row, i)
        hard_neg = float(np.max(neg_row))
        pos_sims.append(pos)
        hard_neg_sims.append(hard_neg)
        margins.append(pos - hard_neg)

        order = np.argsort(-row)
        rank = int(np.where(order == i)[0][0]) + 1
        if rank == 1:
            top1 += 1
        if rank <= 3:
            top3 += 1
        mrr_sum += 1.0 / float(rank)

    out: Dict[str, Any] = {
        "top1_acc": round(top1 / float(n_pairs), 4),
        "top3_acc": round(top3 / float(n_pairs), 4),
        "mrr": round(mrr_sum / float(n_pairs), 4),
        "mean_pos_cos": round(float(np.mean(pos_sims)), 6),
        "mean_hardest_neg_cos": round(float(np.mean(hard_neg_sims)), 6),
        "mean_margin": round(float(np.mean(margins)), 6),
    }

    if ref_embs is not None:
        cos_vec = (embs * ref_embs).sum(dim=-1).detach().cpu().numpy()
        l2_vec = torch.norm(embs - ref_embs, dim=-1).detach().cpu().numpy()
        s_pred = (embs @ embs.T).detach().cpu().numpy()
        s_ref = (ref_embs @ ref_embs.T).detach().cpu().numpy()
        iu = np.triu_indices(embs.shape[0], k=1)
        sim_r = float(np.corrcoef(s_pred[iu], s_ref[iu])[0, 1])
        out.update({
            "mean_cos_vs_bf16": round(float(np.mean(cos_vec)), 6),
            "min_cos_vs_bf16": round(float(np.min(cos_vec)), 6),
            "mean_l2_vs_bf16": round(float(np.mean(l2_vec)), 6),
            "sim_matrix_pearson_r": round(sim_r, 6),
        })

    return out
