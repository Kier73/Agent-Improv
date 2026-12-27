"""Composable .gtn2d low-rank delta algebra and retrieval evaluation utilities."""

from __future__ import annotations

from pathlib import Path
import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch

from sharded_gtn_v2.codec import DELTA_MAGIC, decode_chunk, verify_chunk
from gtn_activation_repair.activation_repair import load_sealed_gtn2d_patch, save_sealed_gtn2d_patch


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



def inspect_delta_lineage(patch_path: Path) -> Dict[str, Any]:
    """Verify a sealed patch and require one valid immutable base-model Merkle root.

    A .gtn2d seal proves byte integrity, not compatibility with a particular
    base model. Every tensor entry must therefore bind the same 64-hex root
    before a patch may participate in algebraic composition.
    """
    seal = verify_delta_seal(patch_path)
    entries, _payloads = decode_chunk(
        patch_path.read_bytes(), expected_magic=DELTA_MAGIC,
    )
    if not entries:
        raise ValueError(f"Delta patch has no tensor entries: {patch_path}")
    roots = {
        str(entry.get("base_merkle_root", "")).lower()
        for entry in entries
    }
    if len(roots) != 1:
        raise ValueError(f"Delta patch contains mixed base Merkle roots: {patch_path}")
    root = next(iter(roots))
    if len(root) != 64 or any(ch not in "0123456789abcdef" for ch in root):
        raise ValueError(f"Delta patch has no valid base-model Merkle root: {patch_path}")
    names = [entry.get("tensor") for entry in entries]
    if any(not isinstance(name, str) or not name for name in names):
        raise ValueError(f"Delta patch contains an invalid tensor name: {patch_path}")
    if len(names) != len(set(names)):
        raise ValueError(f"Delta patch contains duplicate tensor entries: {patch_path}")
    return {
        **seal,
        "base_merkle_root": root,
        "tensor_names": sorted(names),
        "tensor_count": len(names),
        "strategies": sorted({
            str(entry.get("strategy", "unspecified")) for entry in entries
        }),
    }


def compose_sealed_patches(
    patch_a: Path,
    patch_b: Path,
    output_path: Path,
    *,
    scale_a: float = 1.0,
    scale_b: float = 1.0,
) -> Dict[str, Any]:
    """Compose two sealed .gtn2d patches only when they share the same base model.

    The factor concatenation is exact before Q16.16 serialization:
    [A1, A2] @ [B1; B2] = A1@B1 + A2@B2. The resulting patch is sealed
    against the common base-model Merkle root and re-verified from disk.
    """
    if not math.isfinite(scale_a) or not math.isfinite(scale_b):
        raise ValueError("Delta composition scales must be finite")
    lineage_a = inspect_delta_lineage(patch_a)
    lineage_b = inspect_delta_lineage(patch_b)
    root_a = lineage_a["base_merkle_root"]
    root_b = lineage_b["base_merkle_root"]
    if root_a != root_b:
        raise ValueError(
            "Cannot compose delta patches with different base Merkle roots: "
            f"{root_a} != {root_b}"
        )
    if output_path.resolve() in {patch_a.resolve(), patch_b.resolve()}:
        raise ValueError("Composed delta output must not overwrite an input patch")

    delta_a = load_sealed_gtn2d_patch(patch_a)
    delta_b = load_sealed_gtn2d_patch(patch_b)
    composed = compose_deltas(
        delta_a, delta_b, scale_a=scale_a, scale_b=scale_b,
    )
    factors = {
        name: (a.detach().cpu().numpy(), b.detach().cpu().numpy())
        for name, (a, b) in composed.items()
    }
    saved = save_sealed_gtn2d_patch(
        output_path,
        factors,
        manifest_merkle_root=root_a,
        strategy_name="lineage_checked_exact_block_concat",
    )
    output_lineage = inspect_delta_lineage(output_path)
    if output_lineage["base_merkle_root"] != root_a:
        raise RuntimeError("Composed patch lost its base-model lineage")
    return {
        "operation": "lineage_checked_exact_block_concat",
        "base_merkle_root": root_a,
        "inputs": [
            {"filename": lineage_a["filename"], "sha256": lineage_a["sha256"]},
            {"filename": lineage_b["filename"], "sha256": lineage_b["sha256"]},
        ],
        "output": {
            "filename": output_lineage["filename"],
            "sha256": output_lineage["sha256"],
            "size_bytes": saved["size_bytes"],
            "size_mb": saved["size_mb"],
        },
        "tensor_count": output_lineage["tensor_count"],
        "tensor_names": output_lineage["tensor_names"],
        "scales": {"a": float(scale_a), "b": float(scale_b)},
        "exact_before_q16_16_serialization": True,
        "output_seal_verified": True,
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
