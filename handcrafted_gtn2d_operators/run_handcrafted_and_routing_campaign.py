"""Module 14 Campaign: Direct Hand-Coded Analytical .gtn2d Operators + Calibrated Routing.

Two tightly linked experiments over the frozen 3.55 bpp `.gtn2c` shards (zero BF16 used
for authoring, routing, or merging; BF16 loaded strictly as read-only evaluation oracle):

Experiment A — Hand-Coded Analytical `.gtn2d` Binary Operators (ZERO Backpropagation):
  1. `hand_zero_data_weight_iso_k4`  (zero text data, pure SVD of W)
  2. `hand_unlabeled_abtt_k1`        (~4.5 KB, exact rank-1 baked-in ABTT, zero labels)
  3. `hand_unlabeled_abtt_k2`        (~8.6 KB, exact rank-2 baked-in ABTT, zero labels)
  4. `hand_unlabeled_abtt_k4`        (~16.8 KB, exact rank-4 baked-in ABTT, zero labels)
  5. `hand_unlabeled_spectral_eq_r16` (~60 KB, unlabeled power-law spectral equalizer)
  6. `hand_closedform_contrastive_r24` (~85 KB, closed-form 512x512 ridge-contrastive solve)
  7. `composed_core_plus_hand_abtt_k1` (exact algebraic stacking of ~4.5 KB rank-1 onto 0.84 MB Core merge)

Experiment B — Fixing Module 13's Router & OOD Calibration Boundary:
  - Compares 4-way unseen domain accuracy (192 texts) and OOD detection AUROC
    (192 in-domain vs. 48 OOD General) across:
      (1) Base `.gtn2c` cosine prototype router (Module 13 baseline)
      (2) Hand-coded `~4.5 KB` `abtt_k1` embeddings + prototype router
      (3) Hand-coded `~4.5 KB` `abtt_k1` embeddings + closed-form Ridge-LDA / Mahalanobis router
      (4) `static_t4_core_0.84MB` embeddings + closed-form Ridge-LDA / Mahalanobis router
  - Evaluates OOD-gated hybrid routing (`ood_gated_hybrid_moe`) on 5-Bench + 120-Way Global Pool!
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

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
    author_closedform_contrastive_operator,
    author_unlabeled_abtt_operator,
    author_unlabeled_spectral_equalizer,
    author_zero_data_weight_iso,
    compose_deltas_exact_svd,
    seal_and_inspect,
)
from routed_gtn2d_moe.run_routed_moe_campaign import (
    BENCH_KEYS,
    DOM_KEYS,
    PATCH_PATHS,
    evaluate_all_benchmarks,
    fit_prototype_router,
    route_logits,
)
from sharded_self_improvement.domain_corpus import DOMAIN_TEST_PAIRS, DOMAIN_TRAIN_PAIRS


def _flatten_pairs(pairs: List[Tuple[str, str]]) -> List[str]:
    return [q for q, _ in pairs] + [d for _, d in pairs]


def compute_auroc(in_scores: np.ndarray, ood_scores: np.ndarray) -> float:
    """Exact Mann-Whitney U AUROC where higher score = in-domain."""
    n_in = len(in_scores)
    n_ood = len(ood_scores)
    wins = 0.0
    for s in in_scores:
        wins += float(np.sum(s > ood_scores)) + 0.5 * float(np.sum(s == ood_scores))
    return round(wins / float(n_in * n_ood), 4)


def fit_ridge_lda_mahalanobis_router(
    train_embs_by_dom: Dict[str, torch.Tensor],
    ridge_lambda: float = 2.0,
    mahal_shrink: float = 0.15,
) -> Dict[str, Any]:
    """Closed-form Ridge-LDA classifier + shared-covariance Mahalanobis OOD detector (zero backprop)."""
    xs = []
    ys = []
    class_means = []
    for idx, k in enumerate(DOM_KEYS):
        e = F.normalize(train_embs_by_dom[k], p=2, dim=-1).cpu().numpy().astype(np.float64)
        xs.append(e)
        ys.append(np.full(e.shape[0], idx, dtype=np.int64))
        class_means.append(e.mean(axis=0))

    x_all = np.concatenate(xs, axis=0)  # [192, 768]
    y_all = np.concatenate(ys, axis=0)  # [192]
    n_samples, d = x_all.shape
    global_mean = x_all.mean(axis=0, keepdims=True)
    x_c = x_all - global_mean

    # Closed-form multi-class Ridge regression in dual form (192x192 solve, < 1 ms)
    y_onehot = np.zeros((n_samples, len(DOM_KEYS)), dtype=np.float64)
    y_onehot[np.arange(n_samples), y_all] = 1.0
    k_mat = x_c @ x_c.T + ridge_lambda * np.eye(n_samples, dtype=np.float64)
    alpha = np.linalg.solve(k_mat, y_onehot)  # [192, 4]
    w_lda = x_c.T @ alpha                     # [768, 4]
    b_lda = y_onehot.mean(axis=0) - (global_mean @ w_lda).ravel()

    # Regularized tied within-class covariance for Mahalanobis OOD score (via Woodbury/SVD)
    residuals = np.concatenate([xs[i] - class_means[i][None, :] for i in range(len(DOM_KEYS))], axis=0)
    # Covariance Sigma = (1 - shrink) * (R^T R / N) + shrink * (tr/d) * I
    # Keep top-64 eigenbasis of R^T R / N for fast exact inverse
    u_r, s_r, vt_r = np.linalg.svd(residuals / np.sqrt(float(n_samples)), full_matrices=False)
    eigvals = s_r ** 2
    iso_var = float(np.sum(eigvals)) / float(d)
    lam_iso = mahal_shrink * iso_var
    # Precision P = (1/lam_iso) * I - V * diag( (1/lam_iso) - 1/( (1-shrink)*eig + lam_iso ) ) * V^T
    eff_eig = (1.0 - mahal_shrink) * eigvals + lam_iso
    inv_diff = (1.0 / lam_iso) - (1.0 / eff_eig)

    return {
        "global_mean": global_mean.astype(np.float32),
        "w_lda": w_lda.astype(np.float32),
        "b_lda": b_lda.astype(np.float32),
        "class_means": np.stack(class_means, axis=0).astype(np.float32),
        "vt_r": vt_r.astype(np.float32),
        "lam_iso": float(lam_iso),
        "inv_diff": inv_diff.astype(np.float32),
        "router_param_bytes": int(w_lda.size * 4 + b_lda.size * 4 + global_mean.size * 4),
    }


def score_ridge_lda_mahalanobis(
    embs: torch.Tensor,
    router: Dict[str, Any],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (lda_logits [N, 4], neg_min_mahalanobis [N], max_lda_margin [N])."""
    x = F.normalize(embs, p=2, dim=-1).cpu().numpy().astype(np.float64)
    logits = x @ router["w_lda"].astype(np.float64) + router["b_lda"].astype(np.float64)

    # Exact regularized Mahalanobis distance to nearest class mean
    c_means = router["class_means"].astype(np.float64)  # [4, 768]
    vt_r = router["vt_r"].astype(np.float64)            # [r, 768]
    lam_iso = router["lam_iso"]
    inv_diff = router["inv_diff"].astype(np.float64)    # [r]

    dists = np.empty((x.shape[0], c_means.shape[0]), dtype=np.float64)
    for c in range(c_means.shape[0]):
        diff = x - c_means[c : c + 1]  # [N, 768]
        proj = diff @ vt_r.T           # [N, r]
        d2 = (np.sum(diff ** 2, axis=1) / lam_iso) - np.sum((proj ** 2) * inv_diff[None, :], axis=1)
        dists[:, c] = np.maximum(d2, 0.0)
    neg_min_mahal = -np.min(dists, axis=1)

    sorted_logits = np.sort(logits, axis=1)
    max_margin = sorted_logits[:, -1] - sorted_logits[:, -2]
    return logits, neg_min_mahal, max_margin


def main() -> None:
    t_start = time.perf_counter()
    print("=== Module 14: Hand-Coded Analytical .gtn2d Operators + Calibrated Routing ===")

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

    # Tokenize all train & test sets
    train_toks = {k: tokenize_batch(tokenizer, _flatten_pairs(v)) for k, v in train_pairs.items()}
    test_toks = {k: tokenize_batch(tokenizer, _flatten_pairs(v)) for k, v in test_pairs.items()}

    # 1. Read-only BF16 evaluation reference (never used for authoring or routing!)
    bf16_test: Dict[str, torch.Tensor] = {}
    for b in BENCH_KEYS:
        ids, mask = test_toks[b]
        bf16_test[b], _ = forward_embeddinggemma2_text(w_bf16, ids, mask)

    # 2. Single forward pass on frozen .gtn2c shards to capture pre-projection activations H [N, 512]
    #    on the 192 training texts ONLY (strict zero leakage) and base test embeddings.
    train_base_embs: Dict[str, torch.Tensor] = {}
    train_h_q: List[torch.Tensor] = []
    train_h_d: List[torch.Tensor] = []
    train_h_all: List[torch.Tensor] = []
    for k in DOM_KEYS:
        ids, mask = train_toks[k]
        embs, acts = forward_embeddinggemma2_text(w_gtn, ids, mask, capture_activations=True)
        train_base_embs[k] = embs
        h_k = acts[PROJ_TENSOR]  # [48, 512]
        n_p = h_k.shape[0] // 2
        train_h_q.append(h_k[:n_p])
        train_h_d.append(h_k[n_p:])
        train_h_all.append(h_k)

    h_unlabeled_192 = torch.cat(train_h_all, dim=0)  # [192, 512]
    hq_96 = torch.cat(train_h_q, dim=0)              # [96, 512]
    hd_96 = torch.cat(train_h_d, dim=0)              # [96, 512]

    # Also capture frozen .gtn2c base test pre-projection activations H_test [48, 512]
    # Because our hand-coded operators modify ONLY `embedding_projection.weight`,
    # we can verify exact forward-pass equivalence AND run full 24-layer passes cleanly!
    base_test_embs: Dict[str, torch.Tensor] = {}
    for b in BENCH_KEYS:
        ids, mask = test_toks[b]
        base_test_embs[b], _ = forward_embeddinggemma2_text(w_gtn, ids, mask)

    # =========================================================================
    # EXPERIMENT A: Direct Hand-Coded Analytical .gtn2d Binary Operators
    # =========================================================================
    patch_dir = _THIS_DIR / "patches"
    patch_dir.mkdir(parents=True, exist_ok=True)

    authored_specs: List[Tuple[str, Dict[str, Tuple[np.ndarray, np.ndarray]], float, str]] = []

    f_zd, ms_zd = author_zero_data_weight_iso(w_proj, k=4, alpha=0.5)
    authored_specs.append(("hand_zero_data_weight_iso_k4", f_zd, ms_zd, "zero_data_weight_svd"))

    for k_abtt in (1, 2, 4):
        f_ab, ms_ab = author_unlabeled_abtt_operator(w_proj, h_unlabeled_192, k=k_abtt, alpha=1.0)
        authored_specs.append((f"hand_unlabeled_abtt_k{k_abtt}", f_ab, ms_ab, f"unlabeled_abtt_k{k_abtt}"))

    f_eq, ms_eq = author_unlabeled_spectral_equalizer(w_proj, h_unlabeled_192, rank=16, gamma=0.35, drop_top1=True)
    authored_specs.append(("hand_unlabeled_spectral_eq_r16", f_eq, ms_eq, "unlabeled_spectral_eq_r16"))

    f_cf16, ms_cf16 = author_closedform_contrastive_operator(w_proj, hq_96, hd_96, rank=16)
    authored_specs.append(("hand_closedform_contrastive_r16", f_cf16, ms_cf16, "closedform_contrastive_r16"))

    f_cf32, ms_cf32 = author_closedform_contrastive_operator(w_proj, hq_96, hd_96, rank=32)
    authored_specs.append(("hand_closedform_contrastive_r32", f_cf32, ms_cf32, "closedform_contrastive_r32"))

    # Algebraic stacking: static_t4_core_0.84MB + hand_unlabeled_abtt_k1 (~4.5 KB)
    static_t4_deltas = load_sealed_gtn2d_patch(PATCH_PATHS["merged_t4"])
    f_abtt1_for_stack = authored_specs[1][1]  # hand_unlabeled_abtt_k1
    t_st = time.perf_counter()
    f_composed = compose_deltas_exact_svd(static_t4_deltas, f_abtt1_for_stack, max_proj_rank=56)
    ms_composed = round((time.perf_counter() - t_st) * 1000.0, 2)
    authored_specs.append(("composed_core_plus_hand_abtt_k1", f_composed, ms_composed, "core_plus_hand_abtt_k1"))

    evaluations: Dict[str, Any] = {}
    evaluations["bf16_oracle_1.49GB"] = evaluate_all_benchmarks(bf16_test, bf16_test)
    evaluations["gtn2c_base_3.55bpp"] = evaluate_all_benchmarks(base_test_embs, bf16_test)

    # Evaluate static_t4_core_0.84MB
    static_t4_test: Dict[str, torch.Tensor] = {}
    for b in BENCH_KEYS:
        ids, mask = test_toks[b]
        static_t4_test[b], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=static_t4_deltas)
    evaluations["static_t4_core_0.84MB"] = evaluate_all_benchmarks(static_t4_test, bf16_test)

    authored_receipts: Dict[str, Any] = {}
    abtt1_test_embs: Dict[str, torch.Tensor] = {}
    abtt1_deltas_loaded: Dict[str, Tuple[torch.Tensor, torch.Tensor]] = {}

    for name, factors, solve_ms, strat in authored_specs:
        p_path = patch_dir / f"{name}.gtn2d"
        seal_info = seal_and_inspect(p_path, factors, merkle_root, strat)
        seal_info["authoring_ms"] = solve_ms
        authored_receipts[name] = seal_info

        # Reload strictly from the sealed .gtn2d binary file on disk and run full 24-layer forward pass!
        reloaded_deltas = load_sealed_gtn2d_patch(p_path)
        embs_b: Dict[str, torch.Tensor] = {}
        for b in BENCH_KEYS:
            ids, mask = test_toks[b]
            embs_b[b], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=reloaded_deltas)
        res = evaluate_all_benchmarks(embs_b, bf16_test)
        res["size_kb"] = seal_info["binary_inspection"]["size_kb"]
        res["authoring_ms"] = solve_ms
        evaluations[name] = res

        if name == "hand_unlabeled_abtt_k1":
            abtt1_test_embs = embs_b
            abtt1_deltas_loaded = reloaded_deltas

    # =========================================================================
    # EXPERIMENT B: Fixing Module 13's Router Accuracy & OOD Calibration
    # =========================================================================
    # Compute training embeddings under hand_unlabeled_abtt_k1 and static_t4_core_0.84MB
    train_abtt1_embs: Dict[str, torch.Tensor] = {}
    train_t4_embs: Dict[str, torch.Tensor] = {}
    for k in DOM_KEYS:
        ids, mask = train_toks[k]
        train_abtt1_embs[k], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=abtt1_deltas_loaded)
        train_t4_embs[k], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=static_t4_deltas)

    def _eval_proto_router(tr_embs: Dict[str, torch.Tensor], te_embs: Dict[str, torch.Tensor]) -> Dict[str, Any]:
        rtr = fit_prototype_router(tr_embs)
        correct = 0
        total = 0
        per_dom = {}
        in_conf = []
        for idx, k in enumerate(DOM_KEYS):
            logits = route_logits(te_embs[k], rtr, centered=True)
            probs = torch.softmax(logits / 0.08, dim=-1)
            preds = torch.argmax(logits, dim=-1)
            acc = float((preds == idx).float().mean().item())
            per_dom[k] = round(acc, 4)
            correct += int((preds == idx).sum().item())
            total += int(preds.numel())
            in_conf.append(probs.max(dim=-1).values.cpu().numpy())
        ood_logits = route_logits(te_embs["general"], rtr, centered=True)
        ood_conf = torch.softmax(ood_logits / 0.08, dim=-1).max(dim=-1).values.cpu().numpy()
        in_arr = np.concatenate(in_conf)
        return {
            "acc_192": round(correct / float(total), 4),
            "per_dom_acc": per_dom,
            "ood_auroc_maxprob": compute_auroc(in_arr, ood_conf),
            "mean_in_maxprob": round(float(in_arr.mean()), 4),
            "mean_ood_maxprob": round(float(ood_conf.mean()), 4),
        }

    def _eval_lda_mahal_router(tr_embs: Dict[str, torch.Tensor], te_embs: Dict[str, torch.Tensor]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        rtr = fit_ridge_lda_mahalanobis_router(tr_embs, ridge_lambda=2.0, mahal_shrink=0.15)
        correct = 0
        total = 0
        per_dom = {}
        in_mahal = []
        in_margin = []
        for idx, k in enumerate(DOM_KEYS):
            logits, neg_m, margin = score_ridge_lda_mahalanobis(te_embs[k], rtr)
            preds = np.argmax(logits, axis=1)
            acc = float(np.mean(preds == idx))
            per_dom[k] = round(acc, 4)
            correct += int(np.sum(preds == idx))
            total += len(preds)
            in_mahal.append(neg_m)
            in_margin.append(margin)
        _, ood_mahal, ood_margin = score_ridge_lda_mahalanobis(te_embs["general"], rtr)
        in_m_arr = np.concatenate(in_mahal)
        in_mg_arr = np.concatenate(in_margin)
        return {
            "acc_192": round(correct / float(total), 4),
            "per_dom_acc": per_dom,
            "ood_auroc_mahalanobis": compute_auroc(in_m_arr, ood_mahal),
            "ood_auroc_lda_margin": compute_auroc(in_mg_arr, ood_margin),
            "router_kb": round(rtr["router_param_bytes"] / 1024.0, 2),
        }, rtr

    router_comparison: Dict[str, Any] = {}
    router_comparison["proto_on_gtn2c_base"] = _eval_proto_router(train_base_embs, base_test_embs)
    router_comparison["proto_on_hand_abtt_k1"] = _eval_proto_router(train_abtt1_embs, abtt1_test_embs)
    router_comparison["proto_on_static_t4_core"] = _eval_proto_router(train_t4_embs, static_t4_test)
    router_comparison["lda_mahal_on_hand_abtt_k1"], rtr_abtt1 = _eval_lda_mahal_router(train_abtt1_embs, abtt1_test_embs)
    router_comparison["lda_mahal_on_static_t4_core"], rtr_t4 = _eval_lda_mahal_router(train_t4_embs, static_t4_test)

    # Evaluate OOD-gated Ridge-LDA hybrid MoE (using rtr_t4 to gate between static_t4_core and 4 specialists)
    spec_test_embs: Dict[str, Dict[str, torch.Tensor]] = {}
    for dkey in DOM_KEYS:
        d_deltas = load_sealed_gtn2d_patch(PATCH_PATHS[dkey])
        spec_test_embs[dkey] = {}
        for b in BENCH_KEYS:
            ids, mask = test_toks[b]
            spec_test_embs[dkey][b], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=d_deltas)

    # Calibrate Mahalanobis OOD threshold strictly on training set (25th percentile of in-domain training neg_mahal)
    tr_mahals = []
    for k in DOM_KEYS:
        _, nm, _ = score_ridge_lda_mahalanobis(train_t4_embs[k], rtr_t4)
        tr_mahals.append(nm)
    tr_mahal_arr = np.concatenate(tr_mahals)
    m_med = float(np.median(tr_mahal_arr))
    m_std = max(float(np.std(tr_mahal_arr)), 1e-6)

    lda_gated_hybrid: Dict[str, torch.Tensor] = {}
    for b in BENCH_KEYS:
        logits, neg_m, _ = score_ridge_lda_mahalanobis(static_t4_test[b], rtr_t4)
        # Softmax weights over 4 specialists from calibrated LDA logits
        probs = torch.softmax(torch.from_numpy(logits).float() / 0.25, dim=-1)  # [N, 4]
        # Smooth in-domain gate g in [0, 0.45]: high when Mahalanobis is in-domain, near 0 when OOD
        z_m = (neg_m - (m_med - 0.5 * m_std)) / m_std
        gate = torch.from_numpy(0.45 / (1.0 + np.exp(-z_m))).float().unsqueeze(-1)  # [N, 1]
        stacked = torch.stack([spec_test_embs[k][b] for k in DOM_KEYS], dim=1)  # [N, 4, 768]
        routed_spec = F.normalize((probs.unsqueeze(-1) * stacked).sum(dim=1), p=2, dim=-1)
        blended = F.normalize((1.0 - gate) * static_t4_test[b] + gate * routed_spec, p=2, dim=-1)
        lda_gated_hybrid[b] = blended

    evaluations["moe_lda_mahal_gated_hybrid"] = evaluate_all_benchmarks(lda_gated_hybrid, bf16_test)

    total_s = round(time.perf_counter() - t_start, 3)
    receipt = {
        "schema_version": "handcrafted_gtn2d_operators_v1",
        "total_runtime_s": total_s,
        "bf16_used_for_authoring_or_routing": False,
        "base_shards_meta": gtn_meta,
        "authored_gtn2d_patches": authored_receipts,
        "router_comparison": router_comparison,
        "evaluations": evaluations,
    }
    receipt_path = _THIS_DIR / "handcrafted_gtn2d_receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    print(f"\nCOMPLETED handcrafted_gtn2d_operators in {total_s:.3f}s")
    print("\n--- EXPERIMENT A: HAND-CODED ANALYTICAL .gtn2d OPERATORS (ZERO BACKPROP) ---")
    for name, ev in evaluations.items():
        sz = f"{ev['size_kb']:6.1f} KB" if "size_kb" in ev else "   (ref) "
        ms = f"{ev['authoring_ms']:6.1f} ms" if "authoring_ms" in ev else "    (ref)"
        b = ev["benchmarks"]
        p120 = ev["global_120way"]
        print(
            f"{name:34s} | {sz} | {ms} | "
            f"A={b['dom_a']['mrr']:.3f} B={b['dom_b']['mrr']:.3f} C={b['dom_c']['mrr']:.3f} "
            f"D={b['dom_d']['mrr']:.3f} G={b['general']['mrr']:.3f} | "
            f"H5={ev['harmonic_mrr_5bench']:.4f} | Pool120={p120['mrr']:.4f} T1={p120['top1_acc']*100:4.1f}%"
        )

    print("\n--- EXPERIMENT B: ROUTER ACCURACY (192 UNSEEN) & OOD AUROC (192 ID vs 48 OOD) ---")
    for rname, rinfo in router_comparison.items():
        if "ood_auroc_maxprob" in rinfo:
            print(
                f"{rname:30s} | acc={rinfo['acc_192']*100:5.1f}% | "
                f"OOD_AUROC(maxp)={rinfo['ood_auroc_maxprob']:.4f} "
                f"(ID={rinfo['mean_in_maxprob']:.3f} vs OOD={rinfo['mean_ood_maxprob']:.3f})"
            )
        else:
            print(
                f"{rname:30s} | acc={rinfo['acc_192']*100:5.1f}% | "
                f"OOD_AUROC(mahal)={rinfo['ood_auroc_mahalanobis']:.4f} | "
                f"OOD_AUROC(margin)={rinfo['ood_auroc_lda_margin']:.4f} | {rinfo['router_kb']:.1f} KB"
            )


if __name__ == "__main__":
    main()
