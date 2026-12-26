"""Module 17 Campaign: OAS-Shrunk Spectral Readout .gtn2d + Zero-Training Open-World Refusal +
End-to-End 3-Way Epistemic Controller (REFUSE / ADMIT Stage-1 / ESCALATE Stage-2).

Cold-start verifiable over frozen 3.55 bpp `.gtn2c` shards (zero BF16 used for authoring,
gating, or reranking; BF16 loaded strictly as read-only evaluation oracle):

Exp 1 — Analytical OAS-Shrunk Power-Law Spectral Readout `.gtn2d` Operators (N=192, d=768):
  - Exact Chen et al. (2010) OAS shrinkage via O(N^2 d) Gram matrix (zero 768x768 inversion).
  - Scale-normalized shrunk power-law whitening maps identically to soft multi-rank ABTT:
      alpha_i = 1 - (1 + ((1 - rho) * lambda_i) / (rho * tau))^(-gamma) in (0, 1)
      Delta_W = (-U_r D_r)(U_r^T W)
  - Tests uncentered OAS power-law and cone-orthogonalized (u1 + OAS-damped residual PCs) across
    ranks r in {4, 8, 16} and gamma in {0.10, 0.20, 0.35}, plus Core-Space algebraic stacking.

Exp 2 — Zero-Training Open-World Unanswerable Refusal Benchmark (5-Fold LODO, 480 Ans vs 120 Unans):
  - Evaluates 12 zero-training refusal signals head-to-head:
    dense: top1_cos, z_score, csls_top1, icdm_top1, gicdm_discrepancy, energy_lse, oas_mahal
    late-interaction/lexical: idf_maxsim_top1, q25_maxsim_top1, bimax_top1, lex_idf_cov
    OOF-standardized fusion: fused_dense_token (zero test leakage).

Exp 3 — End-to-End 3-Way Epistemic Controller + Hash-Chained Ledger (600 LODO Mixed Queries):
  - Factored two-threshold cascade:
      if g_O < tau_R: REFUSE (open-world abstention)
      elif g_C < tau_E: ESCALATE Stage-2 (868 KB composed + pure SMART hybrid MaxSim, no CSLS)
      else: ADMIT Stage-1 (4 KB hand_abtt_k1 + pure SMART hybrid MaxSim)
  - Strict out-of-fold LODO threshold calibration reporting macro + worst-fold drift and a
    600-entry SHA-256 hash-chained `epistemic_controller_ledger.jsonl`.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn.functional as F

_THIS_DIR = Path(__file__).resolve().parent
_IMPROV_DIR = _THIS_DIR.parent
if str(_IMPROV_DIR) not in sys.path:
    sys.path.insert(0, str(_IMPROV_DIR))

from continual_gtn2d_evolution.domain_b_corpus import DOMAIN_B_TEST_PAIRS, DOMAIN_B_TRAIN_PAIRS
from continual_gtn2d_scaling.domains_cd_corpus import (
    DOMAIN_C_TEST_PAIRS,
    DOMAIN_C_TRAIN_PAIRS,
    DOMAIN_D_TEST_PAIRS,
    DOMAIN_D_TRAIN_PAIRS,
)
from epistemic_gtn2d_retrieval.epistemic_core import (
    compute_confidence_scores,
    compute_retrieval_metrics_from_sim,
    compute_smart_maxsim_rerank,
    forward_with_token_states,
)
from gtn_activation_repair.activation_repair import load_sealed_gtn2d_patch
from gtn_activation_repair.gemma2_text_runner import (
    MANIFEST_PATH,
    forward_embeddinggemma2_text,
    load_lm_weights_bf16,
    load_lm_weights_from_gtn2c,
    load_tokenizer,
    tokenize_batch,
)
from gtn_activation_repair.run_activation_repair_campaign import HELD_OUT_PAIRS
from handcrafted_gtn2d_operators.analytical_gtn2d import (
    PROJ_TENSOR,
    _balance_factors,
    author_unlabeled_abtt_operator,
    compose_deltas_exact_svd,
    seal_and_inspect,
)
from handcrafted_gtn2d_operators.run_handcrafted_and_routing_campaign import compute_auroc
from routed_gtn2d_moe.run_routed_moe_campaign import (
    BENCH_KEYS,
    DOM_KEYS,
    evaluate_all_benchmarks,
)
from sharded_self_improvement.domain_corpus import DOMAIN_TEST_PAIRS, DOMAIN_TRAIN_PAIRS


def _flatten_pairs(pairs: List[Tuple[str, str]]) -> List[str]:
    return [q for q, _ in pairs] + [d for _, d in pairs]


def _pool_120_sim(embs_by_bench: Dict[str, torch.Tensor]) -> np.ndarray:
    qs = torch.cat([embs_by_bench[b][: embs_by_bench[b].shape[0] // 2] for b in BENCH_KEYS], dim=0)
    ds = torch.cat([embs_by_bench[b][embs_by_bench[b].shape[0] // 2 :] for b in BENCH_KEYS], dim=0)
    return (qs @ ds.T).detach().cpu().numpy().astype(np.float64)


# ---------------------------------------------------------------------------
# EXP 1: Closed-form OAS-Shrunk Power-Law Spectral Readout `.gtn2d` Operators
# ---------------------------------------------------------------------------

def compute_oas_gram(x: np.ndarray, centered: bool = True) -> Tuple[np.ndarray, np.ndarray, float, float]:
    """Exact Chen et al. (2010) OAS shrinkage via O(N^2 d) Gram matrix (no d x d inversion).

    x: [N, d] float64.
    Returns (U_m [d, m], eigvals_m [m], rho_oas, tau) sorted descending.
    """
    n, d = x.shape
    xc = x - x.mean(axis=0, keepdims=True) if centered else x.copy()
    denom = float(max(n - 1 if centered else n, 1))
    # Gram matrix G = (1/denom) * xc @ xc.T  [N, N]
    gram = (xc @ xc.T) / denom
    eigvals, eigvecs_g = np.linalg.eigh(gram)
    order = np.argsort(eigvals)[::-1]
    eigvals = np.maximum(eigvals[order], 0.0)
    eigvecs_g = eigvecs_g[:, order]

    tr_s = float(np.sum(eigvals))
    tr_s2 = float(np.sum(eigvals ** 2))
    tau = tr_s / float(d)
    num = (1.0 - 2.0 / d) * tr_s2 + (tr_s ** 2)
    den = (n + 1.0 - 2.0 / d) * max(tr_s2 - (tr_s ** 2) / d, 1e-12)
    rho_oas = float(min(max(num / den, 0.0), 1.0))

    keep = eigvals > 1e-10
    eigvals_k = eigvals[keep]
    vg = eigvecs_g[:, keep]
    # Recover right eigenvectors U = xc.T @ vg / sqrt(denom * eigvals)
    u_m = (xc.T @ vg) / np.sqrt(denom * eigvals_k[None, :])
    return u_m, eigvals_k, rho_oas, tau


def author_oas_spectral_operator(
    w_proj: torch.Tensor,
    h_unlabeled: torch.Tensor,
    rank: int,
    gamma: float,
    mode: str = "cone_orth_oas",
    rho_floor: float = 0.05,
) -> Tuple[Dict[str, Tuple[np.ndarray, np.ndarray]], Dict[str, Any]]:
    """Author a sealed rank-r OAS-shrunk power-law spectral operator on W_proj [768, 512].

    Modes:
      - 'uncentered_oas': OAS on uncentered Y = H @ W^T, top-r damped by alpha_i(gamma).
      - 'cone_orth_oas': exact rank-1 uncentered cone removal (alpha_1 = 1.0) plus
                         orthogonalized centered residual PCs 2..r damped by OAS alpha_i(gamma).
    """
    w_np = w_proj.detach().cpu().numpy().astype(np.float64)  # [768, 512]
    h_np = h_unlabeled.detach().cpu().numpy().astype(np.float64)  # [N, 512]
    y = h_np @ w_np.T  # [N, 768]

    if mode == "uncentered_oas":
        u_m, lams, rho_oas, tau = compute_oas_gram(y, centered=False)
        rho = max(rho_oas, rho_floor)
        r = min(rank, u_m.shape[1])
        u_r = u_m[:, :r]
        lam_r = lams[:r]
        alphas = 1.0 - np.power(1.0 + ((1.0 - rho) * lam_r) / max(rho * tau, 1e-12), -gamma)
    elif mode == "cone_orth_oas":
        # Top-1 uncentered cone direction
        _, _, vt_u = np.linalg.svd(y, full_matrices=False)
        u1 = vt_u[0:1, :].T  # [768, 1]
        y_orth = y - (y @ u1) @ u1.T
        u_m, lams, rho_oas, tau = compute_oas_gram(y_orth, centered=True)
        rho = max(rho_oas, rho_floor)
        r_res = min(max(rank - 1, 0), u_m.shape[1])
        if r_res > 0:
            u_res = u_m[:, :r_res]
            # Re-orthogonalize numerically against u1
            u_res = u_res - u1 @ (u1.T @ u_res)
            u_res, _ = np.linalg.qr(u_res)
            lam_res = lams[:r_res]
            alpha_res = 1.0 - np.power(1.0 + ((1.0 - rho) * lam_res) / max(rho * tau, 1e-12), -gamma)
            u_r = np.concatenate([u1, u_res], axis=1)
            alphas = np.concatenate([[1.0], alpha_res])
        else:
            u_r = u1
            alphas = np.array([1.0], dtype=np.float64)
    else:
        raise ValueError(f"Unknown mode: {mode}")

    a_r = -(u_r * alphas[None, :])  # [768, r]
    b_r = u_r.T @ w_np              # [r, 512]
    a_bal, b_bal = _balance_factors(a_r, b_r)
    meta = {
        "mode": mode,
        "rank": int(u_r.shape[1]),
        "gamma": float(gamma),
        "rho_oas": round(float(rho_oas), 4),
        "rho_used": round(float(rho), 4),
        "alphas": [round(float(a), 4) for a in alphas[:6]],
    }
    return {PROJ_TENSOR: (a_bal, b_bal)}, meta


# ---------------------------------------------------------------------------
# EXP 2: Zero-Training Open-World Unanswerable Refusal Signals (5-Fold LODO)
# ---------------------------------------------------------------------------

def compute_icdm_and_gicdm_scores(
    q_embs: np.ndarray,
    d_embs: np.ndarray,
    k_scale: int = 5,
    n_iter: int = 10,
) -> Tuple[np.ndarray, np.ndarray]:
    """Iterative Contextual Dissimilarity Measure (ICDM) + GICDM out-of-sample query discrepancy.

    All embeddings are L2-normalized. Returns (icdm_top1_sim, neg_gicdm_discrepancy),
    both oriented so HIGHER = MORE LIKELY ANSWERABLE.
    """
    n_d = d_embs.shape[0]
    k = min(k_scale, max(1, n_d - 2))
    # Pairwise cosine distance in corpus [N_d, N_d]
    cos_dd = np.clip(d_embs @ d_embs.T, -1.0, 1.0)
    dist_dd = np.maximum(1.0 - cos_dd, 1e-6)
    np.fill_diagonal(dist_dd, np.inf)

    # Track cumulative per-doc scaling delta_i
    delta = np.ones(n_d, dtype=np.float64)
    d_cur = dist_dd.copy()
    for _ in range(n_iter):
        nn_k = np.partition(d_cur, k - 1, axis=1)[:, :k]
        mu = np.maximum(nn_k.mean(axis=1), 1e-8)
        mu_bar = float(np.mean(mu))
        step_scale = np.sqrt(mu_bar / mu)
        delta *= step_scale
        d_cur = d_cur * (step_scale[:, None] * step_scale[None, :])

    # Equilibrium mean k-NN distance
    nn_eq = np.partition(d_cur, k - 1, axis=1)[:, :k]
    mu_eq_bar = float(np.mean(nn_eq))

    # Query-to-corpus distances [N_q, N_d]
    cos_qd = np.clip(q_embs @ d_embs.T, -1.0, 1.0)
    dist_qd = np.maximum(1.0 - cos_qd, 1e-6)

    # Out-of-sample query scaling delta_q (GICDM Eq. 1) using two scales k1=k, k2=min(20, n_d-1)
    scaled_qd_partial = dist_qd * delta[None, :]  # [N_q, N_d]
    nn_q1 = np.partition(scaled_qd_partial, k - 1, axis=1)[:, :k]
    delta_q1 = mu_eq_bar / np.maximum(nn_q1.mean(axis=1), 1e-8)

    k2 = min(20, max(k + 1, n_d - 1))
    nn_q2 = np.partition(scaled_qd_partial, k2 - 1, axis=1)[:, :k2]
    # Equilibrium mean at k2
    nn_eq2 = np.partition(d_cur, k2 - 1, axis=1)[:, :k2]
    mu_eq2_bar = float(np.mean(nn_eq2))
    delta_q2 = mu_eq2_bar / np.maximum(nn_q2.mean(axis=1), 1e-8)

    # Multi-scale consistency discrepancy: lower discrepancy -> more consistent with corpus manifold
    discrepancy = np.abs(delta_q1 - delta_q2) / np.maximum(delta_q1, 1e-8)

    # Full ICDM-scaled query-doc distance -> convert to similarity (negated distance)
    icdm_dist = dist_qd * (delta_q1[:, None] * delta[None, :])
    icdm_top1_sim = -np.min(icdm_dist, axis=1)
    return icdm_top1_sim, -discrepancy


def compute_oas_mahalanobis_pp(q_embs: np.ndarray, d_embs: np.ndarray) -> np.ndarray:
    """Negative OAS-shrunk Mahalanobis++ distance on L2-normalized corpus embeddings (N << d).

    Uses exact Gram eigendecomposition so zero 768x768 matrix is inverted.
    Higher = closer to corpus distribution (more answerable).
    """
    mu = d_embs.mean(axis=0, keepdims=True)
    u_m, lams, rho_oas, tau = compute_oas_gram(d_embs, centered=True)
    rho = max(rho_oas, 0.05)
    mu0 = max(rho * tau, 1e-10)
    mu_i = (1.0 - rho) * lams + mu0  # [m]

    # (q - mu)^T Sigma_rho^{-1} (q - mu)
    # = (1/mu0) ||z||^2 + sum_i (1/mu_i - 1/mu0) (u_i^T z)^2
    z = q_embs - mu  # [N_q, d]
    proj = z @ u_m   # [N_q, m]
    d2 = np.sum(z ** 2, axis=1) / mu0 + np.sum((proj ** 2) * ((1.0 / mu_i) - (1.0 / mu0))[None, :], axis=1)
    return -np.sqrt(np.maximum(d2, 0.0))


def compute_token_refusal_signals(
    q_tokens: List[np.ndarray],
    d_tokens: List[np.ndarray],
    q_ids_list: List[np.ndarray],
    d_ids_list: List[np.ndarray],
    base_sim: np.ndarray,
    u1_tok: np.ndarray,
    top_c: int = 15,
    special_ids: Tuple[int, ...] = (0, 1, 2),
) -> Dict[str, np.ndarray]:
    """Compute zero-training token-level late-interaction refusal signals over top-C candidates.

    Returns dict of [N_q] arrays (higher = more likely answerable):
      - idf_maxsim_top1: smoothed IDF-weighted mean MaxSim (OOV tokens get max IDF weight!)
      - q25_maxsim_top1: 25th-percentile per-token MaxSim on best doc (targets missing concepts)
      - bimax_top1: Bidirectional MaxSim (top-T_q doc tokens to avoid length-asymmetry collapse)
      - lex_idf_cov: smoothed-IDF weighted lexical vocabulary overlap with corpus (zero-model)
    """
    n_q, n_d = base_sim.shape
    # Corpus document frequency per token ID (excluding special IDs)
    df: Dict[int, int] = {}
    for dids in d_ids_list:
        for tid in set(int(t) for t in dids if int(t) not in special_ids):
            df[tid] = df.get(tid, 0) + 1

    def _idf(tid: int) -> float:
        return math.log((n_d + 1.0) / (df.get(tid, 0) + 1.0)) + 1.0

    def _prep(mat: np.ndarray) -> np.ndarray:
        x = mat.astype(np.float64)
        x = x - (x @ u1_tok) @ u1_tok.T
        norms = np.linalg.norm(x, axis=1, keepdims=True)
        return x / np.maximum(norms, 1e-8)

    q_p = [_prep(m) for m in q_tokens]
    d_p = [_prep(m) for m in d_tokens]

    idf_ms_top1 = np.full(n_q, -1e9, dtype=np.float64)
    q25_ms_top1 = np.full(n_q, -1e9, dtype=np.float64)
    bimax_top1 = np.full(n_q, -1e9, dtype=np.float64)
    lex_cov = np.zeros(n_q, dtype=np.float64)

    for i in range(n_q):
        qids = q_ids_list[i]
        keep_q = np.array([int(t) not in special_ids for t in qids], dtype=bool)
        if not np.any(keep_q):
            keep_q = np.ones(len(qids), dtype=bool)
        qi = q_p[i][keep_q]
        qids_c = qids[keep_q]
        weights_q = np.array([_idf(int(t)) for t in qids_c], dtype=np.float64)
        w_sum = max(float(np.sum(weights_q)), 1e-8)
        in_vocab = np.array([1.0 if df.get(int(t), 0) > 0 else 0.0 for t in qids_c], dtype=np.float64)
        lex_cov[i] = float(np.sum(weights_q * in_vocab) / w_sum)

        cands = np.argsort(-base_sim[i])[: min(top_c, n_d)]
        best_idf = -1e9
        best_q25 = -1e9
        best_bi = -1e9
        t_q = qi.shape[0]
        for j in cands:
            dids = d_ids_list[j]
            keep_d = np.array([int(t) not in special_ids for t in dids], dtype=bool)
            if not np.any(keep_d):
                keep_d = np.ones(len(dids), dtype=bool)
            dj = d_p[j][keep_d]
            sim_tok = qi @ dj.T  # [T_q, T_d]
            m_q = sim_tok.max(axis=1)  # [T_q]
            idf_val = float(np.sum(weights_q * m_q) / w_sum)
            q25_val = float(np.quantile(m_q, 0.25))
            # Reverse MaxSim over top-T_q doc tokens to avoid length-asymmetry penalty
            m_d = sim_tok.max(axis=0)  # [T_d]
            k_rev = min(t_q, m_d.shape[0])
            rev_val = float(np.mean(np.sort(m_d)[-k_rev:]))
            bi_val = 0.5 * (float(np.mean(m_q)) + rev_val)
            if idf_val > best_idf:
                best_idf = idf_val
            if q25_val > best_q25:
                best_q25 = q25_val
            if bi_val > best_bi:
                best_bi = bi_val
        idf_ms_top1[i] = best_idf
        q25_ms_top1[i] = best_q25
        bimax_top1[i] = best_bi

    return {
        "idf_maxsim_top1": idf_ms_top1,
        "q25_maxsim_top1": q25_ms_top1,
        "bimax_top1": bimax_top1,
        "lex_idf_cov": lex_cov,
    }


def evaluate_lodo_open_world_signals(
    embs_by_bench: Dict[str, torch.Tensor],
    q_tokens_all: List[np.ndarray],
    d_tokens_all: List[np.ndarray],
    q_ids_all: List[np.ndarray],
    d_ids_all: List[np.ndarray],
    u1_tok: np.ndarray,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Run 5-fold LODO evaluation across all 12 zero-training open-world refusal signals.

    Returns (summary_dict, per_fold_records) where per_fold_records can feed Exp 3 cleanly.
    """
    qs_all = torch.cat([embs_by_bench[b][: embs_by_bench[b].shape[0] // 2] for b in BENCH_KEYS], dim=0).numpy().astype(np.float64)
    ds_all = torch.cat([embs_by_bench[b][embs_by_bench[b].shape[0] // 2 :] for b in BENCH_KEYS], dim=0).numpy().astype(np.float64)
    bench_ids = np.array([idx for idx, b in enumerate(BENCH_KEYS) for _ in range(embs_by_bench[b].shape[0] // 2)])

    signal_names = [
        "top1_cos",
        "z_score",
        "csls_top1",
        "icdm_top1",
        "gicdm_discrepancy",
        "energy_lse",
        "oas_mahal",
        "idf_maxsim_top1",
        "q25_maxsim_top1",
        "bimax_top1",
        "lex_idf_cov",
    ]
    ans_pool: Dict[str, List[np.ndarray]] = {k: [] for k in signal_names}
    unans_pool: Dict[str, List[np.ndarray]] = {k: [] for k in signal_names}
    fold_records: List[Dict[str, Any]] = []

    for fold_idx, bname in enumerate(BENCH_KEYS):
        doc_keep = bench_ids != fold_idx
        doc_idx = np.where(doc_keep)[0]
        q_unans = bench_ids == fold_idx
        q_ans = ~q_unans

        d_sub = ds_all[doc_keep]
        sim = (qs_all @ d_sub.T).astype(np.float64)  # [120, 96]
        csfs = compute_confidence_scores(sim, csls_k=10, temp=0.05)
        csls_top1 = np.max(csfs["csls_matrix"], axis=1)

        icdm_top1, gicdm_neg_disc = compute_icdm_and_gicdm_scores(qs_all, d_sub, k_scale=5, n_iter=10)
        # Corpus Free Energy: T * log sum_j exp(sim_ij / T)
        temp_e = 0.08
        s_max = np.max(sim, axis=1, keepdims=True)
        energy_lse = (s_max[:, 0] + temp_e * np.log(np.sum(np.exp((sim - s_max) / temp_e), axis=1)))
        oas_mahal = compute_oas_mahalanobis_pp(qs_all, d_sub)

        d_tok_sub = [d_tokens_all[i] for i in doc_idx]
        d_ids_sub = [d_ids_all[i] for i in doc_idx]
        tok_sigs = compute_token_refusal_signals(
            q_tokens_all, d_tok_sub, q_ids_all, d_ids_sub, sim, u1_tok, top_c=15
        )

        sigs = {
            "top1_cos": csfs["top1_cos"],
            "z_score": csfs["z_score"],
            "csls_top1": csls_top1,
            "icdm_top1": icdm_top1,
            "gicdm_discrepancy": gicdm_neg_disc,
            "energy_lse": energy_lse,
            "oas_mahal": oas_mahal,
            "idf_maxsim_top1": tok_sigs["idf_maxsim_top1"],
            "q25_maxsim_top1": tok_sigs["q25_maxsim_top1"],
            "bimax_top1": tok_sigs["bimax_top1"],
            "lex_idf_cov": tok_sigs["lex_idf_cov"],
        }
        for k in signal_names:
            ans_pool[k].append(sigs[k][q_ans])
            unans_pool[k].append(sigs[k][q_unans])

        fold_records.append({
            "fold_idx": fold_idx,
            "held_out_bench": bname,
            "doc_idx": doc_idx,
            "q_ans_mask": q_ans,
            "q_unans_mask": q_unans,
            "sim": sim,
            "signals": sigs,
        })

    # Strictly OOF-standardized fusion: csls_top1 + idf_maxsim_top1 + energy_lse (stats from other 4 folds!)
    fused_ans_list: List[np.ndarray] = []
    fused_unans_list: List[np.ndarray] = []
    fusion_keys = ("csls_top1", "idf_maxsim_top1", "energy_lse")
    for f in range(len(BENCH_KEYS)):
        tr_stats = {}
        for k in fusion_keys:
            tr_vals = np.concatenate([fold_records[j]["signals"][k] for j in range(len(BENCH_KEYS)) if j != f])
            tr_stats[k] = (float(tr_vals.mean()), max(float(tr_vals.std()), 1e-8))
        s_fold = fold_records[f]["signals"]
        fused_f = sum((s_fold[k] - tr_stats[k][0]) / tr_stats[k][1] for k in fusion_keys) / float(len(fusion_keys))
        fold_records[f]["signals"]["fused_csls_idf_energy"] = fused_f
        fused_ans_list.append(fused_f[fold_records[f]["q_ans_mask"]])
        fused_unans_list.append(fused_f[fold_records[f]["q_unans_mask"]])

    auroc_out: Dict[str, float] = {}
    for k in signal_names:
        auroc_out[k] = compute_auroc(np.concatenate(ans_pool[k]), np.concatenate(unans_pool[k]))
    auroc_out["fused_csls_idf_energy"] = compute_auroc(np.concatenate(fused_ans_list), np.concatenate(fused_unans_list))

    # Per-fold AUROC for the best signal to inspect worst-fold shift
    best_sig = max(auroc_out.items(), key=lambda kv: kv[1])[0]
    per_fold_best = {}
    for rec in fold_records:
        arr = rec["signals"][best_sig]
        per_fold_best[rec["held_out_bench"]] = compute_auroc(arr[rec["q_ans_mask"]], arr[rec["q_unans_mask"]])

    return {
        "total_answerable_evals": 480,
        "total_unanswerable_evals": 120,
        "auroc": auroc_out,
        "best_signal": best_sig,
        "best_signal_per_fold_auroc": per_fold_best,
    }, fold_records


# ---------------------------------------------------------------------------
# EXP 3: End-to-End 3-Way Epistemic Controller + Hash-Chained Ledger
# ---------------------------------------------------------------------------

def run_three_way_epistemic_controller(
    fold_records_s1: List[Dict[str, Any]],
    embs_s2: Dict[str, torch.Tensor],
    q_tokens_s1: List[np.ndarray],
    d_tokens_s1: List[np.ndarray],
    q_tokens_s2: List[np.ndarray],
    d_tokens_s2: List[np.ndarray],
    u1_tok: np.ndarray,
    open_gate_key: str,
    merkle_root: str,
    s1_sha: str,
    s2_sha: str,
    ledger_path: Path,
) -> Dict[str, Any]:
    """Run 3-way controller (REFUSE / ADMIT_S1 / ESCALATE_S2) across all 600 LODO mixed queries.

    Uses pure SMART hybrid MaxSim (`s_single + 0.3 * s_late_r2`) WITHOUT CSLS on reranking
    so Stage-2 preserves its Module-15 0.5672 ceiling!
    """
    qs_s2 = torch.cat([embs_s2[b][: embs_s2[b].shape[0] // 2] for b in BENCH_KEYS], dim=0).numpy().astype(np.float64)
    ds_s2 = torch.cat([embs_s2[b][embs_s2[b].shape[0] // 2 :] for b in BENCH_KEYS], dim=0).numpy().astype(np.float64)

    def _smart_maxsim_rect(
        q_toks: List[np.ndarray],
        d_toks: List[np.ndarray],
        sim_mat: np.ndarray,
        top_c: int = 15,
    ) -> np.ndarray:
        n_q, n_d = sim_mat.shape
        out = np.full((n_q, n_d), -1e9, dtype=np.float64)

        def _prep(m: np.ndarray) -> np.ndarray:
            x = m.astype(np.float64)
            x = x - (x @ u1_tok) @ u1_tok.T
            return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-8)

        qp = [_prep(m) for m in q_toks]
        dp = [_prep(m) for m in d_toks]
        k = min(top_c, n_d)
        for i in range(n_q):
            cands = np.argsort(-sim_mat[i])[:k]
            qi = qp[i]
            for j in cands:
                out[i, j] = float(np.mean((qi @ dp[j].T).max(axis=1)))
        return out

    # Precompute Stage-1 and Stage-2 pure SMART hybrid MaxSim ranks on each LODO fold
    fold_eval_cache: List[Dict[str, Any]] = []
    for rec in fold_records_s1:
        doc_idx = rec["doc_idx"]
        sim_s1 = rec["sim"]  # [120, 96]
        d_tok_s1_sub = [d_tokens_s1[i] for i in doc_idx]
        s1_late = _smart_maxsim_rect(q_tokens_s1, d_tok_s1_sub, sim_s1, top_c=15)
        s1_hyb = np.where(s1_late > -1e8, sim_s1 + 0.3 * s1_late, sim_s1 - 10.0)

        sim_s2 = (qs_s2 @ ds_s2[doc_idx].T).astype(np.float64)
        d_tok_s2_sub = [d_tokens_s2[i] for i in doc_idx]
        s2_late = _smart_maxsim_rect(q_tokens_s2, d_tok_s2_sub, sim_s2, top_c=15)
        s2_hyb = np.where(s2_late > -1e8, sim_s2 + 0.3 * s2_late, sim_s2 - 10.0)

        # Map each answerable query i to its true doc column in doc_idx
        doc_pos_map = {int(orig_d): col for col, orig_d in enumerate(doc_idx)}
        ranks_s1 = np.full(120, -1, dtype=np.int64)
        ranks_s2 = np.full(120, -1, dtype=np.int64)
        top1_s1 = np.argmax(s1_hyb, axis=1)
        top1_s2 = np.argmax(s2_hyb, axis=1)
        for q_i in range(120):
            if rec["q_ans_mask"][q_i]:
                true_col = doc_pos_map[q_i]
                o1 = np.argsort(-s1_hyb[q_i])
                o2 = np.argsort(-s2_hyb[q_i])
                ranks_s1[q_i] = int(np.where(o1 == true_col)[0][0]) + 1
                ranks_s2[q_i] = int(np.where(o2 == true_col)[0][0]) + 1

        fold_eval_cache.append({
            "fold_idx": rec["fold_idx"],
            "held_out_bench": rec["held_out_bench"],
            "q_ans_mask": rec["q_ans_mask"],
            "q_unans_mask": rec["q_unans_mask"],
            "g_open": rec["signals"][open_gate_key],
            "g_closed": rec["signals"]["z_score"],
            "ranks_s1": ranks_s1,
            "ranks_s2": ranks_s2,
            "top1_s1": top1_s1,
            "top1_s2": top1_s2,
        })

    # Baseline references on the 480 answerable LODO queries (no refusal)
    all_r1 = np.concatenate([fc["ranks_s1"][fc["q_ans_mask"]] for fc in fold_eval_cache])
    all_r2 = np.concatenate([fc["ranks_s2"][fc["q_ans_mask"]] for fc in fold_eval_cache])
    baselines = {
        "always_s1_480_ans": {
            "mrr": round(float(np.mean(1.0 / all_r1)), 4),
            "top1": round(float(np.mean(all_r1 == 1)), 4),
            "top3": round(float(np.mean(all_r1 <= 3)), 4),
            "effective_passes": 1.0,
        },
        "always_s2_480_ans": {
            "mrr": round(float(np.mean(1.0 / all_r2)), 4),
            "top1": round(float(np.mean(all_r2 == 1)), 4),
            "top3": round(float(np.mean(all_r2 <= 3)), 4),
            "effective_passes": 2.0,
        },
    }

    # Sweep operating points: (target_refusal_quantile_on_all, target_esc_quantile_on_nonrefused)
    configs = [
        (0.00, 0.35),  # Refusal off, 35% escalation
        (0.15, 0.35),  # Conservative refusal (~15%), 35% escalation
        (0.20, 0.35),  # Balanced refusal (~20%, matches true 20% unanswerable prior), 35% esc
        (0.25, 0.35),  # Stricter refusal (~25%), 35% escalation
        (0.20, 0.50),  # Balanced refusal (~20%), 50% escalation
    ]
    sweep_results: List[Dict[str, Any]] = []
    ledger_rows_chosen: List[Dict[str, Any]] = []

    for ref_q, esc_q in configs:
        tp_ref = 0  # unanswerable correctly refused
        fp_ref = 0  # answerable falsely refused
        fn_ref = 0  # unanswerable falsely admitted/escalated
        tn_ref = 0  # answerable correctly not refused

        admitted_ans_ranks: List[int] = []
        n_refused = 0
        n_admit_s1 = 0
        n_esc_s2 = 0
        fold_unans_recalls: List[float] = []
        fold_false_ref_rates: List[float] = []
        rows_this_cfg: List[Dict[str, Any]] = []

        for f in range(len(BENCH_KEYS)):
            fc = fold_eval_cache[f]
            # Strict out-of-fold calibration from the OTHER 4 folds
            tr_open = np.concatenate([fold_eval_cache[j]["g_open"] for j in range(len(BENCH_KEYS)) if j != f])
            tau_r = float(np.quantile(tr_open, ref_q)) if ref_q > 0.0 else -1e9
            tr_nonref_closed = np.concatenate([
                fold_eval_cache[j]["g_closed"][fold_eval_cache[j]["g_open"] >= tau_r]
                for j in range(len(BENCH_KEYS)) if j != f
            ])
            tau_e = float(np.quantile(tr_nonref_closed, esc_q)) if (esc_q > 0.0 and len(tr_nonref_closed) > 0) else -1e9

            f_tp = 0
            f_fp = 0
            for q_i in range(120):
                go = float(fc["g_open"][q_i])
                gc = float(fc["g_closed"][q_i])
                is_ans = bool(fc["q_ans_mask"][q_i])
                if go < tau_r:
                    action = "REFUSE"
                    n_refused += 1
                    if not is_ans:
                        tp_ref += 1
                        f_tp += 1
                    else:
                        fp_ref += 1
                        f_fp += 1
                    chosen_doc = -1
                elif gc < tau_e:
                    action = "ESCALATE_S2"
                    n_esc_s2 += 1
                    if is_ans:
                        tn_ref += 1
                        admitted_ans_ranks.append(int(fc["ranks_s2"][q_i]))
                    else:
                        fn_ref += 1
                    chosen_doc = int(fc["top1_s2"][q_i])
                else:
                    action = "ADMIT_S1"
                    n_admit_s1 += 1
                    if is_ans:
                        tn_ref += 1
                        admitted_ans_ranks.append(int(fc["ranks_s1"][q_i]))
                    else:
                        fn_ref += 1
                    chosen_doc = int(fc["top1_s1"][q_i])

                rows_this_cfg.append({
                    "fold": fc["held_out_bench"],
                    "query_idx": q_i,
                    "is_answerable": is_ans,
                    "action": action,
                    "g_open": round(go, 5),
                    "g_closed": round(gc, 5),
                    "tau_r_oof": round(tau_r, 5),
                    "tau_e_oof": round(tau_e, 5),
                    "selected_doc_col": chosen_doc,
                })

            fold_unans_recalls.append(f_tp / 24.0)
            fold_false_ref_rates.append(f_fp / 96.0)

        unans_recall = tp_ref / 120.0
        false_ref_rate = fp_ref / 480.0
        ref_prec = tp_ref / max(tp_ref + fp_ref, 1)
        ref_f1 = (2.0 * ref_prec * unans_recall / max(ref_prec + unans_recall, 1e-12)) if (tp_ref > 0) else 0.0
        r_arr = np.array(admitted_ans_ranks, dtype=np.float64)
        # Stage-1 runs on all 600 queries; Stage-2 runs only on n_esc_s2
        eff_passes = (600.0 + float(n_esc_s2)) / 600.0

        res = {
            "target_ref_q": ref_q,
            "target_esc_q": esc_q,
            "counts": {"refuse": n_refused, "admit_s1": n_admit_s1, "escalate_s2": n_esc_s2},
            "unans_recall": round(unans_recall, 4),
            "ans_false_refusal": round(false_ref_rate, 4),
            "refusal_precision": round(ref_prec, 4),
            "refusal_f1": round(ref_f1, 4),
            "worst_fold_unans_recall": round(float(min(fold_unans_recalls)), 4),
            "worst_fold_false_refusal": round(float(max(fold_false_ref_rates)), 4),
            "admitted_ans_mrr": round(float(np.mean(1.0 / r_arr)), 4) if len(r_arr) else 0.0,
            "admitted_ans_top1": round(float(np.mean(r_arr == 1.0)), 4) if len(r_arr) else 0.0,
            "admitted_ans_top3": round(float(np.mean(r_arr <= 3.0)), 4) if len(r_arr) else 0.0,
            "effective_passes": round(eff_passes, 3),
        }
        sweep_results.append(res)
        if abs(ref_q - 0.20) < 1e-6 and abs(esc_q - 0.35) < 1e-6:
            ledger_rows_chosen = rows_this_cfg

    # Write & verify TEMP-style SHA-256 hash-chained ledger for the balanced (0.20, 0.35) controller
    prev_hash = hashlib.sha256(f"GENESIS|{merkle_root}|{s1_sha}|{s2_sha}|{open_gate_key}".encode("utf-8")).hexdigest()
    with open(ledger_path, "w", encoding="utf-8") as f_out:
        for step_id, row in enumerate(ledger_rows_chosen):
            rec_out = {"step_id": step_id, "prev_hash": prev_hash, **row}
            payload = json.dumps(rec_out, sort_keys=True, separators=(",", ":")).encode("utf-8")
            rec_hash = hashlib.sha256(payload).hexdigest()
            rec_out["record_hash"] = rec_hash
            f_out.write(json.dumps(rec_out, sort_keys=True) + "\n")
            prev_hash = rec_hash

    # Cold-verify chain from disk
    verified = 0
    check_prev = hashlib.sha256(f"GENESIS|{merkle_root}|{s1_sha}|{s2_sha}|{open_gate_key}".encode("utf-8")).hexdigest()
    with open(ledger_path, "r", encoding="utf-8") as f_in:
        for line in f_in:
            obj = json.loads(line)
            claimed = obj.pop("record_hash")
            assert obj["prev_hash"] == check_prev
            recomputed = hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
            assert recomputed == claimed
            check_prev = claimed
            verified += 1

    return {
        "open_world_gate": open_gate_key,
        "closed_world_gate": "z_score",
        "reranker": "pure_smart_hybrid_maxsim_no_csls",
        "baselines": baselines,
        "operating_points": sweep_results,
        "ledger": {
            "path": ledger_path.name,
            "entries_verified": verified,
            "total_entries": len(ledger_rows_chosen),
            "terminal_sha256": check_prev,
        },
    }


def main() -> None:
    t0 = time.perf_counter()
    print("=== Module 17: OAS-Shrunk Spectral .gtn2d + Open-World Refusal + 3-Way Epistemic Controller ===")

    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    merkle_root = manifest["merkle_root"]

    tokenizer = load_tokenizer()
    w_gtn, gtn_meta = load_lm_weights_from_gtn2c(verify_seals=True)
    w_bf16, _ = load_lm_weights_bf16()
    w_proj = w_gtn[PROJ_TENSOR]

    train_pairs = {
        "dom_a": DOMAIN_TRAIN_PAIRS,
        "dom_b": DOMAIN_B_TRAIN_PAIRS,
        "dom_c": DOMAIN_C_TRAIN_PAIRS,
        "dom_d": DOMAIN_D_TRAIN_PAIRS,
    }
    test_pairs = {
        "dom_a": DOMAIN_TEST_PAIRS,
        "dom_b": DOMAIN_B_TEST_PAIRS,
        "dom_c": DOMAIN_C_TEST_PAIRS,
        "dom_d": DOMAIN_D_TEST_PAIRS,
        "general": HELD_OUT_PAIRS,
    }

    train_toks = {k: tokenize_batch(tokenizer, _flatten_pairs(v)) for k, v in train_pairs.items()}
    test_toks = {k: tokenize_batch(tokenizer, _flatten_pairs(v)) for k, v in test_pairs.items()}

    # Read-only BF16 reference
    bf16_test: Dict[str, torch.Tensor] = {}
    for b in BENCH_KEYS:
        ids, mask = test_toks[b]
        bf16_test[b], _ = forward_embeddinggemma2_text(w_bf16, ids, mask)

    # Unlabeled training activations (192 texts) + token states for R2 MaxSim
    h_unlabeled_list: List[torch.Tensor] = []
    train_tok_vecs: List[np.ndarray] = []
    for k in DOM_KEYS:
        ids, mask = train_toks[k]
        _, acts = forward_embeddinggemma2_text(w_gtn, ids, mask, capture_activations=True)
        h_unlabeled_list.append(acts[PROJ_TENSOR])
        _, h_norm = forward_with_token_states(w_gtn, ids, mask)
        m_np = mask.numpy() > 0.5
        h_np = h_norm.numpy()
        for r in range(h_np.shape[0]):
            train_tok_vecs.append(h_np[r][m_np[r]])

    h_unlabeled_192 = torch.cat(h_unlabeled_list, dim=0)
    all_tr_toks = np.concatenate(train_tok_vecs, axis=0).astype(np.float64)
    _, _, vt_tok = np.linalg.svd(all_tr_toks, full_matrices=False)
    u1_tok = vt_tok[0:1, :].T

    # -----------------------------------------------------------------------
    # EXP 1: Analytical OAS-Shrunk Power-Law Spectral Readout `.gtn2d` Sweep
    # -----------------------------------------------------------------------
    patch_dir = _THIS_DIR / "patches"
    patch_dir.mkdir(parents=True, exist_ok=True)
    static_core_path = _IMPROV_DIR / "continual_gtn2d_scaling" / "patch_continual_4domain_merged.gtn2d"

    oas_specs = [
        ("oas_uncent_r4_g015", "uncentered_oas", 4, 0.15),
        ("oas_uncent_r8_g015", "uncentered_oas", 8, 0.15),
        ("oas_uncent_r8_g025", "uncentered_oas", 8, 0.25),
        ("oas_cone_orth_r4_g010", "cone_orth_oas", 4, 0.10),
        ("oas_cone_orth_r8_g010", "cone_orth_oas", 8, 0.10),
        ("oas_cone_orth_r8_g020", "cone_orth_oas", 8, 0.20),
        ("oas_cone_orth_r16_g010", "cone_orth_oas", 16, 0.10),
        ("oas_cone_orth_r16_g025", "cone_orth_oas", 16, 0.25),
    ]
    exp1_results: List[Dict[str, Any]] = []
    best_oas_name = ""
    best_oas_pool = -1.0
    best_oas_factors: Optional[Dict[str, Tuple[np.ndarray, np.ndarray]]] = None
    best_oas_embs: Optional[Dict[str, torch.Tensor]] = None

    for name, mode, rank, gamma in oas_specs:
        ta = time.perf_counter()
        factors, oas_meta = author_oas_spectral_operator(w_proj, h_unlabeled_192, rank=rank, gamma=gamma, mode=mode)
        out_path = patch_dir / f"{name}.gtn2d"
        seal_info = seal_and_inspect(out_path, factors, merkle_root, name)
        author_ms = round((time.perf_counter() - ta) * 1000.0, 1)

        deltas = load_sealed_gtn2d_patch(out_path)
        embs: Dict[str, torch.Tensor] = {}
        for b in BENCH_KEYS:
            ids, mask = test_toks[b]
            embs[b], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=deltas)
        metrics = evaluate_all_benchmarks(embs, bf16_test)
        p120 = compute_retrieval_metrics_from_sim(_pool_120_sim(embs))
        row = {
            "name": name,
            "mode": mode,
            "rank": rank,
            "gamma": gamma,
            "rho_oas": oas_meta["rho_oas"],
            "alphas_top6": oas_meta["alphas"],
            "size_kb": round(out_path.stat().st_size / 1024.0, 2),
            "author_ms": author_ms,
            "h5_mrr": metrics["harmonic_mrr_5bench"],
            "mean5_mrr": metrics["mean_mrr_5bench"],
            "pool120_mrr": p120["mrr"],
            "pool120_top1": p120["top1_acc"],
            "pool120_top3": p120["top3_acc"],
            "legacy_bf16_cos": round(metrics["global_120way"]["mean_cos_vs_bf16"], 4),
        }
        exp1_results.append(row)
        if p120["mrr"] > best_oas_pool:
            best_oas_pool = p120["mrr"]
            best_oas_name = name
            best_oas_factors = factors
            best_oas_embs = embs

    # Stack best OAS spectral operator onto static_t4_core_0.84MB
    assert best_oas_factors is not None
    ta = time.perf_counter()
    static_core_deltas = load_sealed_gtn2d_patch(static_core_path)
    stacked_factors = compose_deltas_exact_svd(static_core_deltas, best_oas_factors)
    stacked_path = patch_dir / f"composed_core_plus_{best_oas_name}.gtn2d"
    stacked_seal = seal_and_inspect(stacked_path, stacked_factors, merkle_root, f"composed_core_plus_{best_oas_name}")
    stack_ms = round((time.perf_counter() - ta) * 1000.0, 1)
    deltas_stacked = load_sealed_gtn2d_patch(stacked_path)
    embs_stacked: Dict[str, torch.Tensor] = {}
    for b in BENCH_KEYS:
        ids, mask = test_toks[b]
        embs_stacked[b], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=deltas_stacked)
    m_st = evaluate_all_benchmarks(embs_stacked, bf16_test)
    p120_st = compute_retrieval_metrics_from_sim(_pool_120_sim(embs_stacked))
    exp1_results.append({
        "name": f"composed_core_plus_{best_oas_name}",
        "mode": "stacked_core_plus_oas",
        "rank": -1,
        "gamma": -1.0,
        "rho_oas": -1.0,
        "alphas_top6": [],
        "size_kb": round(stacked_path.stat().st_size / 1024.0, 2),
        "author_ms": stack_ms,
        "h5_mrr": m_st["harmonic_mrr_5bench"],
        "mean5_mrr": m_st["mean_mrr_5bench"],
        "pool120_mrr": p120_st["mrr"],
        "pool120_top1": p120_st["top1_acc"],
        "pool120_top3": p120_st["top3_acc"],
        "legacy_bf16_cos": round(m_st["global_120way"]["mean_cos_vs_bf16"], 4),
    })

    # -----------------------------------------------------------------------
    # Prepare Stage-1 (4 KB hand_abtt_k1) & Stage-2 (868 KB composed_core+abtt1)
    # plus base embeddings and token states for Exp 2 & Exp 3
    # -----------------------------------------------------------------------
    s1_path = _IMPROV_DIR / "handcrafted_gtn2d_operators" / "patches" / "hand_unlabeled_abtt_k1.gtn2d"
    s2_path = _IMPROV_DIR / "handcrafted_gtn2d_operators" / "patches" / "composed_core_plus_hand_abtt_k1.gtn2d"
    deltas_s1 = load_sealed_gtn2d_patch(s1_path)
    deltas_s2 = load_sealed_gtn2d_patch(s2_path)
    s1_sha = hashlib.sha256(s1_path.read_bytes()).hexdigest()[:16]
    s2_sha = hashlib.sha256(s2_path.read_bytes()).hexdigest()[:16]

    embs_base: Dict[str, torch.Tensor] = {}
    embs_s1: Dict[str, torch.Tensor] = {}
    embs_s2: Dict[str, torch.Tensor] = {}
    q_toks_s1: List[np.ndarray] = []
    d_toks_s1: List[np.ndarray] = []
    q_toks_s2: List[np.ndarray] = []
    d_toks_s2: List[np.ndarray] = []
    q_ids_all: List[np.ndarray] = []
    d_ids_all: List[np.ndarray] = []

    for b in BENCH_KEYS:
        ids, mask = test_toks[b]
        n_q = ids.shape[0] // 2
        m_np = mask.numpy() > 0.5
        ids_np = ids.numpy()

        eb, _ = forward_embeddinggemma2_text(w_gtn, ids, mask)
        embs_base[b] = eb

        e1, h1 = forward_with_token_states(w_gtn, ids, mask, deltas=deltas_s1)
        e2, h2 = forward_with_token_states(w_gtn, ids, mask, deltas=deltas_s2)
        embs_s1[b] = e1
        embs_s2[b] = e2

        h1_np = h1.numpy()
        h2_np = h2.numpy()
        for r in range(n_q):
            q_toks_s1.append(h1_np[r][m_np[r]])
            q_toks_s2.append(h2_np[r][m_np[r]])
            q_ids_all.append(ids_np[r][m_np[r]])
        for r in range(n_q, 2 * n_q):
            d_toks_s1.append(h1_np[r][m_np[r]])
            d_toks_s2.append(h2_np[r][m_np[r]])
            d_ids_all.append(ids_np[r][m_np[r]])

    # -----------------------------------------------------------------------
    # EXP 2: 5-Fold LODO Open-World Unanswerable Refusal Benchmark (12 Signals)
    # -----------------------------------------------------------------------
    assert best_oas_embs is not None
    exp2_base, _ = evaluate_lodo_open_world_signals(embs_base, q_toks_s1, d_toks_s1, q_ids_all, d_ids_all, u1_tok)
    exp2_s1, fold_recs_s1 = evaluate_lodo_open_world_signals(embs_s1, q_toks_s1, d_toks_s1, q_ids_all, d_ids_all, u1_tok)
    exp2_oas, _ = evaluate_lodo_open_world_signals(best_oas_embs, q_toks_s1, d_toks_s1, q_ids_all, d_ids_all, u1_tok)
    exp2_s2, _ = evaluate_lodo_open_world_signals(embs_s2, q_toks_s2, d_toks_s2, q_ids_all, d_ids_all, u1_tok)

    exp2_results = {
        "gtn2c_base_3.55bpp": exp2_base,
        "hand_abtt_k1_4KB": exp2_s1,
        f"best_oas_{best_oas_name}": exp2_oas,
        "composed_core_plus_abtt_k1_868KB": exp2_s2,
    }

    # -----------------------------------------------------------------------
    # EXP 3: End-to-End 3-Way Epistemic Controller + Hash-Chained Ledger
    # -----------------------------------------------------------------------
    best_s1_open_gate = exp2_s1["best_signal"]
    ledger_path = _THIS_DIR / "epistemic_controller_ledger.jsonl"
    exp3_results = run_three_way_epistemic_controller(
        fold_records_s1=fold_recs_s1,
        embs_s2=embs_s2,
        q_tokens_s1=q_toks_s1,
        d_tokens_s1=d_toks_s1,
        q_tokens_s2=q_toks_s2,
        d_tokens_s2=d_toks_s2,
        u1_tok=u1_tok,
        open_gate_key=best_s1_open_gate,
        merkle_root=merkle_root,
        s1_sha=s1_sha,
        s2_sha=s2_sha,
        ledger_path=ledger_path,
    )

    total_s = round(time.perf_counter() - t0, 3)
    receipt = {
        "schema_version": "epistemic_spectral_controller_v1",
        "total_runtime_s": total_s,
        "bf16_used_for_authoring_or_gating": False,
        "base_shards_meta": gtn_meta,
        "exp1_oas_spectral_readout": exp1_results,
        "exp1_best_oas_operator": best_oas_name,
        "exp2_lodo_open_world_refusal": exp2_results,
        "exp3_three_way_epistemic_controller": exp3_results,
    }
    receipt_path = _THIS_DIR / "epistemic_spectral_receipt.json"
    with open(receipt_path, "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2)

    print(f"\nCOMPLETED epistemic_spectral_controller in {total_s:.3f}s")
    print("\n--- EXP 1: OAS-SHRUNK POWER-LAW SPECTRAL READOUT .gtn2d ---")
    for r in exp1_results:
        print(
            f"{r['name']:36s} | {r['size_kb']:6.2f} KB | H5={r['h5_mrr']:.4f} | "
            f"Pool120={r['pool120_mrr']:.4f} T1={r['pool120_top1']*100:4.1f}% T3={r['pool120_top3']*100:4.1f}% | "
            f"BF16_Cos={r['legacy_bf16_cos']:.4f}"
        )

    print("\n--- EXP 2: 5-FOLD LODO OPEN-WORLD UNANSWERABLE REFUSAL (12 SIGNALS, AUROC) ---")
    for mname, res in exp2_results.items():
        a = res["auroc"]
        print(
            f"{mname:34s} | best={res['best_signal']} ({a[res['best_signal']]:.4f}) | "
            f"csls={a['csls_top1']:.4f} icdm={a['icdm_top1']:.4f} energy={a['energy_lse']:.4f} "
            f"mahal={a['oas_mahal']:.4f} idf_ms={a['idf_maxsim_top1']:.4f} bimax={a['bimax_top1']:.4f} "
            f"lex={a['lex_idf_cov']:.4f} fused={a['fused_csls_idf_energy']:.4f}"
        )

    print(f"\n--- EXP 3: 3-WAY EPISTEMIC CONTROLLER (open={best_s1_open_gate}, closed=z_score, pure SMART MaxSim) ---")
    b = exp3_results["baselines"]
    print(f"Baseline S1 (480 ans): MRR={b['always_s1_480_ans']['mrr']:.4f} T1={b['always_s1_480_ans']['top1']*100:.1f}% (1.00x)")
    print(f"Baseline S2 (480 ans): MRR={b['always_s2_480_ans']['mrr']:.4f} T1={b['always_s2_480_ans']['top1']*100:.1f}% (2.00x)")
    for op in exp3_results["operating_points"]:
        print(
            f"ref_q={op['target_ref_q']:.2f} esc_q={op['target_esc_q']:.2f} | "
            f"UnansRec={op['unans_recall']*100:4.1f}% (worst={op['worst_fold_unans_recall']*100:4.1f}%) "
            f"FalseRef={op['ans_false_refusal']*100:4.1f}% RefF1={op['refusal_f1']:.4f} | "
            f"AdmMRR={op['admitted_ans_mrr']:.4f} T1={op['admitted_ans_top1']*100:4.1f}% | "
            f"Passes={op['effective_passes']:.3f}x"
        )
    led = exp3_results["ledger"]
    print(f"Ledger verified: {led['entries_verified']}/{led['total_entries']} sha256={led['terminal_sha256'][:24]}...")


if __name__ == "__main__":
    main()
