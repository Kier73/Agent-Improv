"""Module 16 Campaign: Intermediate-Layer Analytical .gtn2d Equalization +
Unified Epistemic Cascade (z-score + CSLS + SMART MaxSim) + Unanswerable OOD Refusal Challenge.

Three cold-start verifiable experiments over frozen 3.55 bpp `.gtn2c` shards (zero BF16 used
for authoring, gating, or reranking; BF16 loaded strictly as read-only evaluation oracle):

Exp 1 — Intermediate-Layer Analytical `.gtn2d` Equalization (`layers 18..23` `o_proj` & `down_proj`):
  - Captures unlabeled training output activations of `o_proj` & `down_proj` across layers 18..23.
  - Authors sealed rank-1 orthogonal cone-damping `.gtn2d` files directly on intermediate layers
    for alpha in {0.10, 0.25, 0.50, 1.00}, plus a combined intermediate(a=0.15) + final_abtt(a=1.0).
  - Measures exact RMSNorm gain amplification ratio g_rms, 5-Bench H-MRR, and Pool-120 MRR.

Exp 2 — Unified Epistemic Cascade (z-score gate + CSLS k=10 + SMART hybrid MaxSim):
  - Tests z-score-triggered Stage 1 (4 KB) -> Stage 2 (868 KB) escalation combined with
    CSLS hubness rescoring and zero-training SMART hybrid MaxSim (`s_single + 0.3 * s_late_r2`).

Exp 3 — TEMP-Style Unanswerable / Leave-One-Domain-Out Refusal Challenge:
  - Removes all 24 documents of each held-out benchmark in turn (5-fold LODO: 96 answerable
    queries vs. 24 truly unanswerable queries per fold = 480 answerable + 120 unanswerable
    evaluations total).
  - Measures Unanswerable-Query Detection AUROC for `top1_cos`, `margin`, `z_score`,
    `csls_top1`, `neg_entropy`, and dual relative+absolute gate (`z_score + csls_top1`).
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
from epistemic_gtn2d_retrieval.epistemic_core import (
    calibrate_oof_conformal_gate,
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
    seal_and_inspect,
)
from handcrafted_gtn2d_operators.run_handcrafted_and_routing_campaign import compute_auroc
from routed_gtn2d_moe.run_routed_moe_campaign import (
    BENCH_KEYS,
    DOM_KEYS,
    evaluate_all_benchmarks,
)
from sharded_self_improvement.domain_corpus import DOMAIN_TEST_PAIRS, DOMAIN_TRAIN_PAIRS

INTERMEDIATE_LAYERS = [18, 19, 20, 21, 22, 23]
INTERMEDIATE_TENSORS = [
    f"language_model.layers.{l}.{sub}.weight"
    for l in INTERMEDIATE_LAYERS
    for sub in ("self_attn.o_proj", "mlp.down_proj")
]


def _flatten_pairs(pairs: List[Tuple[str, str]]) -> List[str]:
    return [q for q, _ in pairs] + [d for _, d in pairs]


def _pool_120_sim(embs_by_bench: Dict[str, torch.Tensor]) -> np.ndarray:
    qs = torch.cat([embs_by_bench[b][: embs_by_bench[b].shape[0] // 2] for b in BENCH_KEYS], dim=0)
    ds = torch.cat([embs_by_bench[b][embs_by_bench[b].shape[0] // 2 :] for b in BENCH_KEYS], dim=0)
    return (qs @ ds.T).detach().cpu().numpy().astype(np.float64)


def author_intermediate_cone_damping(
    weights: Dict[str, torch.Tensor],
    captured_inputs: Dict[str, torch.Tensor],
    tensor_names: List[str],
    alpha: float,
) -> Tuple[Dict[str, Tuple[np.ndarray, np.ndarray]], Dict[str, float]]:
    """Author rank-1 analytical cone-damping operators on intermediate o_proj / down_proj weights.

    For each layer weight W [out, in] and captured unlabeled inputs X [N_tok, in]:
      Y = X W^T  -> top-1 right singular vector u1 [out, 1]
      rho = ||Y u1||_F^2 / ||Y||_F^2  (energy fraction in top-1 cone)
      Delta_W = -alpha * u1 @ (u1^T @ W)
      Expected RMSNorm gain ratio g_pred = 1 / sqrt(1 - alpha*(2 - alpha)*rho)
    """
    factors: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    rhos: List[float] = []
    g_preds: List[float] = []

    for name in tensor_names:
        w = weights[name].detach().cpu().numpy().astype(np.float64)
        x = captured_inputs[name].detach().cpu().numpy().astype(np.float64)
        # Subsample up to 1500 tokens deterministically for fast SVD
        if x.shape[0] > 1500:
            step = max(1, x.shape[0] // 1500)
            x = x[::step]
        y = x @ w.T  # [N_tok, out]
        _, s, vt = np.linalg.svd(y, full_matrices=False)
        u1 = vt[0:1, :].T  # [out, 1]
        rho = float((s[0] ** 2) / max(float(np.sum(s ** 2)), 1e-12))
        g_pred = 1.0 / max(np.sqrt(max(1.0 - alpha * (2.0 - alpha) * rho, 1e-8)), 1e-4)
        rhos.append(rho)
        g_preds.append(g_pred)

        a_r = -alpha * u1
        b_r = u1.T @ w
        factors[name] = _balance_factors(a_r, b_r)

    stats = {
        "mean_layer_cone_rho": round(float(np.mean(rhos)), 4),
        "max_layer_cone_rho": round(float(np.max(rhos)), 4),
        "mean_pred_rmsnorm_gain": round(float(np.mean(g_preds)), 4),
        "max_pred_rmsnorm_gain": round(float(np.max(g_preds)), 4),
    }
    return factors, stats


def evaluate_lodo_unanswerable_challenge(
    embs_by_bench: Dict[str, torch.Tensor],
) -> Dict[str, Any]:
    """5-fold Leave-One-Domain-Out unanswerable-query refusal challenge.

    In each fold b in BENCH_KEYS (24 queries), all 24 documents of benchmark b are REMOVED
    from the index (96 remaining documents). The 96 queries from the other 4 benchmarks are
    answerable; the 24 queries from b are truly unanswerable.
    """
    qs_all = torch.cat([embs_by_bench[b][: embs_by_bench[b].shape[0] // 2] for b in BENCH_KEYS], dim=0).numpy()
    ds_all = torch.cat([embs_by_bench[b][embs_by_bench[b].shape[0] // 2 :] for b in BENCH_KEYS], dim=0).numpy()
    bench_ids = np.array([idx for idx, b in enumerate(BENCH_KEYS) for _ in range(embs_by_bench[b].shape[0] // 2)])

    ans_scores: Dict[str, List[np.ndarray]] = {k: [] for k in ("top1_cos", "margin", "z_score", "neg_entropy", "csls_top1", "dual_z_csls")}
    unans_scores: Dict[str, List[np.ndarray]] = {k: [] for k in ans_scores}

    for fold_idx in range(len(BENCH_KEYS)):
        doc_keep = bench_ids != fold_idx  # 96 kept docs
        q_unans = bench_ids == fold_idx   # 24 unanswerable queries
        q_ans = ~q_unans                  # 96 answerable queries

        sim = (qs_all @ ds_all[doc_keep].T).astype(np.float64)  # [120, 96]
        csfs = compute_confidence_scores(sim, csls_k=10, temp=0.05)
        csls_top1 = np.max(csfs["csls_matrix"], axis=1)

        # Standardize z_score and csls_top1 jointly across the query batch for dual gate
        z_std = (csfs["z_score"] - csfs["z_score"].mean()) / max(csfs["z_score"].std(), 1e-8)
        c_std = (csls_top1 - csls_top1.mean()) / max(csls_top1.std(), 1e-8)
        dual = 0.5 * z_std + 0.5 * c_std

        score_map = {
            "top1_cos": csfs["top1_cos"],
            "margin": csfs["margin"],
            "z_score": csfs["z_score"],
            "neg_entropy": csfs["neg_entropy"],
            "csls_top1": csls_top1,
            "dual_z_csls": dual,
        }
        for name, arr in score_map.items():
            ans_scores[name].append(arr[q_ans])
            unans_scores[name].append(arr[q_unans])

    out: Dict[str, Any] = {"total_answerable_evals": 480, "total_unanswerable_evals": 120, "auroc": {}}
    for name in ans_scores:
        a_arr = np.concatenate(ans_scores[name])
        u_arr = np.concatenate(unans_scores[name])
        out["auroc"][name] = compute_auroc(a_arr, u_arr)
    return out


def main() -> None:
    t0 = time.perf_counter()
    print("=== Module 16: Intermediate-Layer .gtn2d + Unified Cascade + Unanswerable OOD Refusal ===")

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

    # Capture unlabeled training activations across all layers (including layers 18..23 and final proj)
    all_tr_acts: Dict[str, List[torch.Tensor]] = {}
    train_tok_vecs: List[np.ndarray] = []
    for k in DOM_KEYS:
        ids, mask = train_toks[k]
        _, acts = forward_embeddinggemma2_text(w_gtn, ids, mask, capture_activations=True)
        for aname, aval in acts.items():
            if aname == PROJ_TENSOR or aname in INTERMEDIATE_TENSORS:
                all_tr_acts.setdefault(aname, []).append(aval)
        _, h_norm = forward_with_token_states(w_gtn, ids, mask)
        m_np = mask.numpy() > 0.5
        h_np = h_norm.numpy()
        for r in range(h_np.shape[0]):
            train_tok_vecs.append(h_np[r][m_np[r]])

    tr_acts_cat = {k: torch.cat(v, dim=0) for k, v in all_tr_acts.items()}
    h_unlabeled_192 = tr_acts_cat[PROJ_TENSOR]
    all_tr_toks = np.concatenate(train_tok_vecs, axis=0).astype(np.float64)
    _, _, vt_tok = np.linalg.svd(all_tr_toks, full_matrices=False)
    u1_tok = vt_tok[0:1, :].T

    # Base test embeddings + penultimate token states
    base_test: Dict[str, torch.Tensor] = {}
    q_tokens_120: List[np.ndarray] = []
    d_tokens_120: List[np.ndarray] = []
    for b in BENCH_KEYS:
        ids, mask = test_toks[b]
        emb_b, h_norm_b = forward_with_token_states(w_gtn, ids, mask)
        base_test[b] = emb_b
        m_np = mask.numpy() > 0.5
        h_np = h_norm_b.numpy()
        n_p = h_np.shape[0] // 2
        for r in range(n_p):
            q_tokens_120.append(h_np[r][m_np[r]])
            d_tokens_120.append(h_np[n_p + r][m_np[n_p + r]])

    # =========================================================================
    # EXP 1: Intermediate-Layer Analytical .gtn2d Equalization (Layers 18..23)
    # =========================================================================
    patch_dir = _THIS_DIR / "patches"
    patch_dir.mkdir(parents=True, exist_ok=True)
    f_final_abtt1, _ = author_unlabeled_abtt_operator(w_proj, h_unlabeled_192, k=1, alpha=1.0)

    inter_results: List[Dict[str, Any]] = []
    for alpha in (0.10, 0.25, 0.50, 1.00):
        factors, stats = author_intermediate_cone_damping(w_gtn, tr_acts_cat, INTERMEDIATE_TENSORS, alpha=alpha)
        tag = f"inter_l18_23_a{int(round(alpha * 100)):03d}"
        p_path = patch_dir / f"{tag}.gtn2d"
        s_meta = seal_and_inspect(p_path, factors, merkle_root, tag)
        deltas = load_sealed_gtn2d_patch(p_path)

        embs_i: Dict[str, torch.Tensor] = {}
        for b in BENCH_KEYS:
            ids, mask = test_toks[b]
            embs_i[b], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=deltas)
        ev = evaluate_all_benchmarks(embs_i, bf16_test)
        inter_results.append({
            "name": tag,
            "alpha": alpha,
            "size_kb": s_meta["binary_inspection"]["size_kb"],
            "h5_mrr": ev["harmonic_mrr_5bench"],
            "pool120_mrr": ev["global_120way"]["mrr"],
            "pool120_top1": ev["global_120way"]["top1_acc"],
            "legacy_bf16_cos": round(ev["global_120way"]["mean_cos_vs_bf16"], 4),
            **stats,
        })

    # Combined: mild intermediate (alpha=0.15) + final projection rank-1 ABTT (alpha=1.0)
    f_inter15, stats15 = author_intermediate_cone_damping(w_gtn, tr_acts_cat, INTERMEDIATE_TENSORS, alpha=0.15)
    f_both = {**f_inter15, **f_final_abtt1}
    p_both = patch_dir / "inter_l18_23_a015_plus_final_abtt1.gtn2d"
    s_both = seal_and_inspect(p_both, f_both, merkle_root, "inter_a015_plus_final_abtt1")
    d_both = load_sealed_gtn2d_patch(p_both)
    embs_both: Dict[str, torch.Tensor] = {}
    for b in BENCH_KEYS:
        ids, mask = test_toks[b]
        embs_both[b], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=d_both)
    ev_both = evaluate_all_benchmarks(embs_both, bf16_test)
    inter_results.append({
        "name": "inter_l18_23_a015_plus_final_abtt1",
        "alpha": 0.15,
        "size_kb": s_both["binary_inspection"]["size_kb"],
        "h5_mrr": ev_both["harmonic_mrr_5bench"],
        "pool120_mrr": ev_both["global_120way"]["mrr"],
        "pool120_top1": ev_both["global_120way"]["top1_acc"],
        "legacy_bf16_cos": round(ev_both["global_120way"]["mean_cos_vs_bf16"], 4),
        **stats15,
    })

    # =========================================================================
    # EXP 2: Unified Epistemic Cascade (z_score + CSLS + SMART Hybrid MaxSim)
    # =========================================================================
    p_abtt1 = _IMPROV_DIR / "handcrafted_gtn2d_operators" / "patches" / "hand_unlabeled_abtt_k1.gtn2d"
    p_stage2 = _IMPROV_DIR / "handcrafted_gtn2d_operators" / "patches" / "composed_core_plus_hand_abtt_k1.gtn2d"
    d_abtt1 = load_sealed_gtn2d_patch(p_abtt1)
    d_stage2 = load_sealed_gtn2d_patch(p_stage2)

    abtt1_test: Dict[str, torch.Tensor] = {}
    stage2_test: Dict[str, torch.Tensor] = {}
    for b in BENCH_KEYS:
        ids, mask = test_toks[b]
        abtt1_test[b], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=d_abtt1)
        stage2_test[b], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=d_stage2)

    sim_abtt1 = _pool_120_sim(abtt1_test)
    sim_stage2 = _pool_120_sim(stage2_test)
    csfs_abtt1 = compute_confidence_scores(sim_abtt1, csls_k=10, temp=0.05)
    csfs_stage2 = compute_confidence_scores(sim_stage2, csls_k=10, temp=0.05)
    ret_abtt1 = compute_retrieval_metrics_from_sim(sim_abtt1)

    s_late_r2, _ = compute_smart_maxsim_rerank(q_tokens_120, d_tokens_120, sim_abtt1, top_c=15, remove_token_cone_u1=u1_tok)
    s_late_r2_s2, _ = compute_smart_maxsim_rerank(q_tokens_120, d_tokens_120, sim_stage2, top_c=15, remove_token_cone_u1=u1_tok)

    # Full unified score on Stage 2: CSLS(stage2) + 0.3 * s_late_r2
    csls_s2 = csfs_stage2["csls_matrix"]
    unified_s2 = np.where(s_late_r2_s2 > -1e8, csls_s2 + 0.3 * s_late_r2_s2, -1e9)
    unified_s1 = np.where(s_late_r2 > -1e8, csfs_abtt1["csls_matrix"] + 0.3 * s_late_r2, -1e9)

    unified_cascade: List[Dict[str, Any]] = []
    for esc_rate in (0.0, 0.25, 0.35, 0.50, 1.00):
        if esc_rate == 0.0:
            esc_mask = np.zeros(120, dtype=bool)
        elif esc_rate == 1.0:
            esc_mask = np.ones(120, dtype=bool)
        else:
            oof = calibrate_oof_conformal_gate(
                csfs_abtt1["z_score"], ret_abtt1["errors"], target_coverage=1.0 - esc_rate, n_folds=5
            )
            esc_mask = ~oof["admitted_mask"]

        comb = unified_s1.copy()
        comb[esc_mask] = unified_s2[esc_mask]
        m = compute_retrieval_metrics_from_sim(comb)
        unified_cascade.append({
            "target_esc": esc_rate,
            "realized_esc": round(float(np.mean(esc_mask)), 4),
            "effective_passes": round(1.0 + float(np.mean(esc_mask)), 3),
            "pool120_mrr": m["mrr"],
            "pool120_top1": m["top1_acc"],
            "pool120_top3": m["top3_acc"],
        })

    # =========================================================================
    # EXP 3: 5-Fold Leave-One-Domain-Out Unanswerable Query Refusal Challenge
    # =========================================================================
    lodo_results = {
        "gtn2c_base_3.55bpp": evaluate_lodo_unanswerable_challenge(base_test),
        "hand_abtt_k1_4KB": evaluate_lodo_unanswerable_challenge(abtt1_test),
        "composed_core_plus_abtt_k1_868KB": evaluate_lodo_unanswerable_challenge(stage2_test),
    }

    total_s = round(time.perf_counter() - t0, 3)
    receipt = {
        "schema_version": "multilayer_gtn2d_lenses_v1",
        "total_runtime_s": total_s,
        "bf16_used_for_authoring_or_gating": False,
        "base_shards_meta": gtn_meta,
        "exp1_intermediate_layer_equalization": inter_results,
        "exp2_unified_zscore_csls_maxsim_cascade": unified_cascade,
        "exp3_lodo_unanswerable_ood_refusal": lodo_results,
    }
    (_THIS_DIR / "multilayer_gtn2d_receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    print(f"\nCOMPLETED multilayer_gtn2d_lenses in {total_s:.3f}s")
    print("\n--- EXP 1: INTERMEDIATE-LAYER ANALYTICAL .gtn2d (LAYERS 18..23 o_proj & down_proj) ---")
    for r in inter_results:
        print(
            f"{r['name']:36s} | {r['size_kb']:5.1f} KB | H5={r['h5_mrr']:.4f} | "
            f"Pool120={r['pool120_mrr']:.4f} T1={r['pool120_top1']*100:4.1f}% | "
            f"BF16_Cos={r['legacy_bf16_cos']:.4f} | rho={r['mean_layer_cone_rho']:.3f} g_pred={r['mean_pred_rmsnorm_gain']:.2f}x"
        )

    print("\n--- EXP 2: UNIFIED CASCADE (z_score gate + CSLS + SMART MaxSim) ---")
    for r in unified_cascade:
        print(
            f"esc={r['realized_esc']*100:5.1f}% ({r['effective_passes']:.2f}x pass) | "
            f"Pool120 MRR={r['pool120_mrr']:.4f} T1={r['pool120_top1']*100:4.1f}% T3={r['pool120_top3']*100:4.1f}%"
        )

    print("\n--- EXP 3: 5-FOLD LODO UNANSWERABLE QUERY REFUSAL (480 ANS vs 120 UNANS AUROC) ---")
    for lname, linfo in lodo_results.items():
        a = linfo["auroc"]
        print(
            f"{lname:34s} | top1={a['top1_cos']:.4f} margin={a['margin']:.4f} z={a['z_score']:.4f} "
            f"ent={a['neg_entropy']:.4f} csls1={a['csls_top1']:.4f} dual={a['dual_z_csls']:.4f}"
        )


if __name__ == "__main__":
    main()
