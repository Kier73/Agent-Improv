"""Core mathematics for selective retrieval, refusal gating, token-level late interaction, and epistemic receipts.

Implements:
  1. Selective prediction metrics: AURC, Oracle AURC, E-AURC, AUGRC, and Selective Precision@Coverage.
  2. Confidence scoring functions: top-1 cosine, top-1/top-2 margin, within-query z-score,
     CSLS hubness-corrected margin (k=10), and negative softmax entropy.
  3. Strict K-fold out-of-fold (OOF) split-conformal / quantile threshold calibration.
  4. Zero-training token-level late interaction (SMART mean-normalized MaxSim) from
     penultimate 24-layer hidden states H [B, T, 512] (with optional R2 cone removal).
  5. TEMP-style hash-chained source-bound epistemic observation receipts & verifier.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import torch
import torch.nn.functional as F

_THIS_DIR = Path(__file__).resolve().parent
_IMPROV_DIR = _THIS_DIR.parent
if str(_IMPROV_DIR) not in sys.path:
    sys.path.insert(0, str(_IMPROV_DIR))

from gtn_activation_repair.gemma2_text_runner import (
    FULL_ATTN_LAYERS,
    HIDDEN_SIZE,
    NUM_LAYERS,
    _apply_rope,
    _rmsnorm,
)


@torch.no_grad()
def forward_with_token_states(
    weights: Dict[str, torch.Tensor],
    input_ids: torch.Tensor,
    attention_mask: torch.Tensor,
    deltas: Optional[Dict[str, Tuple[torch.Tensor, torch.Tensor]]] = None,
) -> Tuple[torch.Tensor, torch.Tensor]:
    """Exact 24-layer embeddinggemma-2 forward pass returning (l2_emb [B, 768], final_norm_tokens [B, T, 512])."""
    bsz, seq_len = input_ids.shape
    mask_bool = attention_mask > 0.5

    def linear(x: torch.Tensor, name: str) -> torch.Tensor:
        y = F.linear(x, weights[name])
        if deltas is not None and name in deltas:
            a_r, b_r = deltas[name]
            y = y + F.linear(F.linear(x, b_r), a_r)
        return y

    emb = F.embedding(input_ids, weights["language_model.embed_tokens.weight"])
    h = emb * math.sqrt(float(HIDDEN_SIZE))

    ple_all = linear(h, "language_model.ple.per_layer_model_projection.weight")
    ple_all = ple_all.view(bsz, seq_len, NUM_LAYERS, HIDDEN_SIZE)
    ple_all = _rmsnorm(ple_all, weights["language_model.ple.per_layer_projection_norm.weight"])
    attn_bias = torch.where(mask_bool[:, None, None, :], 0.0, -1e9)

    for layer_idx in range(NUM_LAYERS):
        pfx = f"language_model.layers.{layer_idx}"
        is_full = layer_idx in FULL_ATTN_LAYERS
        n_heads = 4
        n_kv = 1 if is_full else 2
        head_dim = 512 if is_full else 256
        theta = 1_000_000.0 if is_full else 10_000.0

        normed = _rmsnorm(h, weights[f"{pfx}.input_layernorm.weight"])
        q = linear(normed, f"{pfx}.self_attn.q_proj.weight").view(bsz, seq_len, n_heads, head_dim)
        k = linear(normed, f"{pfx}.self_attn.k_proj.weight").view(bsz, seq_len, n_kv, head_dim)
        v = linear(normed, f"{pfx}.self_attn.v_proj.weight").view(bsz, seq_len, n_kv, head_dim)

        q = _rmsnorm(q, weights[f"{pfx}.self_attn.q_norm.weight"]).transpose(1, 2)
        k = _rmsnorm(k, weights[f"{pfx}.self_attn.k_norm.weight"]).transpose(1, 2)
        v = v.transpose(1, 2)

        q = _apply_rope(q, theta)
        k = _apply_rope(k, theta)
        if n_kv != n_heads:
            rep = n_heads // n_kv
            k = k.repeat_interleave(rep, dim=1)
            v = v.repeat_interleave(rep, dim=1)

        scores = torch.matmul(q, k.transpose(-2, -1)) * (1.0 / math.sqrt(float(head_dim))) + attn_bias
        probs = torch.softmax(scores, dim=-1)
        ctx = torch.matmul(probs, v).transpose(1, 2).contiguous().view(bsz, seq_len, n_heads * head_dim)
        attn_out = _rmsnorm(linear(ctx, f"{pfx}.self_attn.o_proj.weight"), weights[f"{pfx}.post_attention_layernorm.weight"])
        h = h + attn_out

        ff_in = _rmsnorm(h, weights[f"{pfx}.pre_feedforward_layernorm.weight"])
        gate = F.gelu(linear(ff_in, f"{pfx}.mlp.gate_proj.weight"), approximate="tanh")
        up = linear(ff_in, f"{pfx}.mlp.up_proj.weight")
        ff_out = _rmsnorm(linear(gate * up, f"{pfx}.mlp.down_proj.weight"), weights[f"{pfx}.post_feedforward_layernorm.weight"])
        h = h + ff_out

        ple_gate = F.gelu(linear(h, f"{pfx}.ple_block.per_layer_input_gate.weight"), approximate="tanh")
        ple_out = _rmsnorm(
            linear(ple_gate * ple_all[:, :, layer_idx, :], f"{pfx}.ple_block.per_layer_projection.weight"),
            weights[f"{pfx}.ple_block.post_per_layer_input_norm.weight"],
        )
        h = h + ple_out
        h = h * weights[f"{pfx}.layer_scalar"]

    h_norm = _rmsnorm(h, weights["language_model.norm.weight"])  # [B, T, 512]
    m_exp = attention_mask.unsqueeze(-1)
    pooled = (h_norm * m_exp).sum(dim=1) / m_exp.sum(dim=1).clamp(min=1.0)
    proj = linear(pooled, "language_model.embedding_projection.weight")
    out_emb = F.normalize(proj, p=2, dim=-1)
    return out_emb, h_norm


def compute_retrieval_metrics_from_sim(sim: np.ndarray) -> Dict[str, Any]:
    """Compute exact Top-1, Top-3, MRR, and per-query ranks/errors from [N, N] similarity matrix."""
    n = sim.shape[0]
    order = np.argsort(-sim, axis=1)
    ranks = np.empty(n, dtype=np.int64)
    for i in range(n):
        ranks[i] = int(np.where(order[i] == i)[0][0]) + 1
    top1 = float(np.mean(ranks == 1))
    top3 = float(np.mean(ranks <= 3))
    mrr = float(np.mean(1.0 / ranks))
    errors = (ranks != 1).astype(np.float64)
    return {
        "top1_acc": round(top1, 4),
        "top3_acc": round(top3, 4),
        "mrr": round(mrr, 4),
        "ranks": ranks,
        "errors": errors,
        "top1_idx": order[:, 0],
    }


def compute_confidence_scores(sim: np.ndarray, csls_k: int = 10, temp: float = 0.05) -> Dict[str, np.ndarray]:
    """Compute 5 retrieval confidence scoring functions (higher = more confident) from [N, M] sim."""
    n, m = sim.shape
    sorted_s = np.sort(sim, axis=1)[:, ::-1]
    s1 = sorted_s[:, 0]
    s2 = sorted_s[:, 1]
    margin = s1 - s2

    # Within-query z-score of top-1 above query's similarity distribution
    mu_q = sim.mean(axis=1)
    sd_q = np.maximum(sim.std(axis=1), 1e-8)
    z_score = (s1 - mu_q) / sd_q

    # Negative softmax entropy (higher = sharper peak = more confident)
    logits = (sim - s1[:, None]) / max(temp, 1e-6)
    ex = np.exp(np.clip(logits, -60.0, 0.0))
    probs = ex / np.maximum(ex.sum(axis=1, keepdims=True), 1e-12)
    ent = -np.sum(probs * np.log(np.maximum(probs, 1e-12)), axis=1)
    neg_entropy = -ent

    # CSLS (Conneau et al., ICLR 2018): 2*cos(q, d) - r_k(q) - r_k(d)
    k = min(csls_k, m, n)
    rq = np.sort(sim, axis=1)[:, -k:].mean(axis=1, keepdims=True)  # [N, 1]
    rd = np.sort(sim, axis=0)[-k:, :].mean(axis=0, keepdims=True)  # [1, M]
    csls = 2.0 * sim - rq - rd
    csls_sorted = np.sort(csls, axis=1)[:, ::-1]
    csls_margin = csls_sorted[:, 0] - csls_sorted[:, 1]

    return {
        "top1_cos": s1,
        "margin": margin,
        "z_score": z_score,
        "neg_entropy": neg_entropy,
        "csls_margin": csls_margin,
        "csls_matrix": csls,
    }


def evaluate_selective_prediction(conf: np.ndarray, errors: np.ndarray) -> Dict[str, Any]:
    """Compute exact AURC, Oracle AURC, E-AURC, AUGRC, and Selective Precision@Coverage."""
    n = len(errors)
    order = np.argsort(-conf, kind="mergesort")
    err_sorted = errors[order]
    cum_err = np.cumsum(err_sorted)
    t_idx = np.arange(1, n + 1, dtype=np.float64)
    sel_risk = cum_err / t_idx              # conditional risk at coverage t/N
    gen_risk = cum_err / float(n)           # generalized risk phi * r = P(err, accept)

    aurc = float(np.mean(sel_risk))
    augrc = float(np.mean(gen_risk))

    # Exact discrete oracle AURC (all correct ranked ahead of all errors)
    r_full = float(np.mean(errors))
    n_corr = int(np.sum(errors == 0.0))
    oracle_err = np.concatenate([np.zeros(n_corr), np.ones(n - n_corr)])
    oracle_aurc = float(np.mean(np.cumsum(oracle_err) / t_idx))
    e_aurc = aurc - oracle_aurc

    sel_prec = {}
    for cov in (0.50, 0.70, 0.80, 0.90, 1.00):
        m_c = max(1, min(n, int(round(cov * n))))
        sel_prec[f"cov_{int(cov * 100)}"] = round(1.0 - float(cum_err[m_c - 1] / m_c), 4)

    return {
        "aurc": round(aurc, 4),
        "oracle_aurc": round(oracle_aurc, 4),
        "e_aurc": round(e_aurc, 4),
        "augrc": round(augrc, 4),
        "full_coverage_acc": round(1.0 - r_full, 4),
        "sel_prec_at_cov": sel_prec,
    }


def calibrate_oof_conformal_gate(
    conf: np.ndarray,
    errors: np.ndarray,
    target_coverage: float = 0.65,
    n_folds: int = 5,
) -> Dict[str, Any]:
    """Strict K-fold out-of-fold threshold calibration (zero in-sample threshold leakage)."""
    n = len(errors)
    idx = np.arange(n)
    admitted = np.zeros(n, dtype=bool)
    fold_thresholds = []
    for f in range(n_folds):
        val_mask = (idx % n_folds) == f
        tr_conf = conf[~val_mask]
        # Quantile threshold on training fold to target `target_coverage`
        q_level = max(0.0, min(1.0, 1.0 - target_coverage))
        tau = float(np.quantile(tr_conf, q_level))
        fold_thresholds.append(tau)
        admitted[val_mask] = conf[val_mask] >= tau

    realized_cov = float(np.mean(admitted))
    admitted_prec = float(1.0 - np.mean(errors[admitted])) if np.any(admitted) else 0.0
    refused_err = float(np.mean(errors[~admitted])) if np.any(~admitted) else 0.0
    return {
        "target_coverage": target_coverage,
        "realized_oof_coverage": round(realized_cov, 4),
        "admitted_precision": round(admitted_prec, 4),
        "refused_error_rate": round(refused_err, 4),
        "mean_oof_threshold": round(float(np.mean(fold_thresholds)), 5),
        "admitted_mask": admitted,
    }


def compute_smart_maxsim_rerank(
    q_tokens: List[np.ndarray],
    d_tokens: List[np.ndarray],
    base_sim: np.ndarray,
    top_c: int = 15,
    remove_token_cone_u1: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, float]:
    """Zero-training SMART mean-normalized MaxSim over top-C shortlisted candidates per query.

    Returns (s_late_matrix [N, N] with -inf outside top-C, total_flops_est).
    """
    n = base_sim.shape[0]
    s_late = np.full((n, n), -1e9, dtype=np.float64)
    total_flops = 0.0

    def _prep(mat: np.ndarray) -> np.ndarray:
        x = mat.astype(np.float64)
        if remove_token_cone_u1 is not None:
            x = x - (x @ remove_token_cone_u1) @ remove_token_cone_u1.T
        norms = np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)
        return x / norms

    q_normed = [_prep(qt) for qt in q_tokens]
    d_normed = [_prep(dt) for dt in d_tokens]

    for i in range(n):
        cands = np.argsort(-base_sim[i])[:top_c]
        qn = q_normed[i]  # [Tq, d]
        tq, d = qn.shape
        for j in cands:
            dn = d_normed[j]  # [Td, d]
            td = dn.shape[0]
            tok_sim = qn @ dn.T  # [Tq, Td]
            s_late[i, j] = float(np.mean(np.max(tok_sim, axis=1)))
            total_flops += float(2 * tq * td * d + tq * td)

    return s_late, total_flops


def emit_and_verify_epistemic_receipts(
    out_jsonl: Path,
    *,
    base_merkle_root: str,
    coarse_patch_sha256: str,
    coarse_alpha: float,
    coarse_legacy_cos: float,
    stage2_patch_sha256: str,
    bench_labels: Sequence[str],
    raw_sim: np.ndarray,
    coarse_sim: np.ndarray,
    coarse_margin: np.ndarray,
    oof_tau: float,
    escalated_mask: np.ndarray,
    final_sim: np.ndarray,
) -> Dict[str, Any]:
    """Emit TEMP-style hash-chained source-bound epistemic observation receipts and verify chain."""
    n = raw_sim.shape[0]
    prev_hash = "0" * 64
    records: List[Dict[str, Any]] = []

    raw_order = np.argsort(-raw_sim, axis=1)
    coarse_order = np.argsort(-coarse_sim, axis=1)
    final_order = np.argsort(-final_sim, axis=1)

    for i in range(n):
        raw_top1 = int(raw_order[i, 0])
        coarse_top1 = int(coarse_order[i, 0])
        final_top1 = int(final_order[i, 0])
        is_esc = bool(escalated_mask[i])
        verdict = "ADMITTED_STAGE1_COARSE" if not is_esc else "REFUSED_STAGE1_ESCALATED_STAGE2"

        body = {
            "query_index": i,
            "benchmark": bench_labels[i],
            "raw_observation": {
                "base_merkle_root": base_merkle_root,
                "raw_top1_doc_id": raw_top1,
                "raw_top1_cosine": round(float(raw_sim[i, raw_top1]), 6),
            },
            "equalized_lens_projection": {
                "lens_patch_sha256": coarse_patch_sha256,
                "operator": "ortho_cone_damp_rank1",
                "alpha": coarse_alpha,
                "legacy_cos_mean": round(coarse_legacy_cos, 4),
                "coarse_top1_doc_id": coarse_top1,
                "coarse_top1_cosine": round(float(coarse_sim[i, coarse_top1]), 6),
            },
            "refusal_gate": {
                "score_name": "top1_top2_margin",
                "margin_value": round(float(coarse_margin[i]), 6),
                "oof_threshold": round(oof_tau, 6),
                "verdict": verdict,
            },
            "active_escalation": {
                "escalated": is_esc,
                "stage2_patch_sha256": stage2_patch_sha256 if is_esc else None,
                "final_top1_doc_id": final_top1,
                "final_top1_cosine": round(float(final_sim[i, final_top1]), 6),
                "rank_changed_by_escalation": bool(is_esc and (final_top1 != coarse_top1)),
            },
            "prev_receipt_sha256": prev_hash,
        }
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        rcpt_hash = hashlib.sha256(canonical).hexdigest()
        rec = {**body, "receipt_sha256": rcpt_hash}
        records.append(rec)
        prev_hash = rcpt_hash

    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    out_jsonl.write_text("\n".join(json.dumps(r, sort_keys=True) for r in records) + "\n", encoding="utf-8")

    # Independent read-back verification of every hash link
    verified = 0
    expected_prev = "0" * 64
    for line in out_jsonl.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        claimed = rec.pop("receipt_sha256")
        assert rec["prev_receipt_sha256"] == expected_prev
        recomputed = hashlib.sha256(json.dumps(rec, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        assert recomputed == claimed
        expected_prev = claimed
        verified += 1

    return {
        "receipt_file": out_jsonl.name,
        "total_records": n,
        "chain_verified": verified,
        "terminal_sha256": expected_prev,
        "stage1_admitted_count": int(np.sum(~escalated_mask)),
        "stage2_escalated_count": int(np.sum(escalated_mask)),
        "escalation_changed_top1_count": sum(1 for r in records if r["active_escalation"]["rank_changed_by_escalation"]),
    }
