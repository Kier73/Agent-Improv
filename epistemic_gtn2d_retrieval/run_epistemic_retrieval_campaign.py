"""Module 15 Campaign: Epistemic .gtn2d Retrieval — Partial Cone-Damping Pareto,
R-CPU Refusal Gating, Structural-Vision Coarse-to-Fine Active Attention, and TEMP Receipts.

Zero BF16 weights used for authoring, gating, or reranking (BF16 is read-only evaluation oracle).
Cold-start reproducible over the 30 sealed `.gtn2c` shards + 120 unseen pairs (240 sentences).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import torch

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
    emit_and_verify_epistemic_receipts,
    evaluate_selective_prediction,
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
    author_unlabeled_abtt_operator,
    seal_and_inspect,
)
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


def _mean_offdiag_cos(embs_by_bench: Dict[str, torch.Tensor]) -> float:
    all_e = torch.cat([embs_by_bench[b] for b in BENCH_KEYS], dim=0)
    g = (all_e @ all_e.T).detach().cpu().numpy()
    n = g.shape[0]
    return round(float((np.sum(g) - np.trace(g)) / float(n * (n - 1))), 4)


def main() -> None:
    t0 = time.perf_counter()
    print("=== Module 15: Epistemic .gtn2d Retrieval (Pareto + Refusal + Active Attention + Receipts) ===")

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
    bench_labels = [b for b in BENCH_KEYS for _ in range(len(test_pairs[b]))]

    # Read-only BF16 evaluation reference
    bf16_test: Dict[str, torch.Tensor] = {}
    for b in BENCH_KEYS:
        ids, mask = test_toks[b]
        bf16_test[b], _ = forward_embeddinggemma2_text(w_bf16, ids, mask)

    # Capture unlabeled training pre-projection activations H [192, 512] AND token-level states
    train_h_list: List[torch.Tensor] = []
    train_tok_vecs: List[np.ndarray] = []
    for k in DOM_KEYS:
        ids, mask = train_toks[k]
        _, acts = forward_embeddinggemma2_text(w_gtn, ids, mask, capture_activations=True)
        train_h_list.append(acts[PROJ_TENSOR])
        _, h_norm = forward_with_token_states(w_gtn, ids, mask)
        m_np = mask.numpy() > 0.5
        h_np = h_norm.numpy()
        for r in range(h_np.shape[0]):
            train_tok_vecs.append(h_np[r][m_np[r]])

    h_unlabeled_192 = torch.cat(train_h_list, dim=0)
    # Token-level dominant cone u1_tok [512, 1] strictly from unlabeled training tokens (zero leakage)
    all_tr_toks = np.concatenate(train_tok_vecs, axis=0).astype(np.float64)
    _, _, vt_tok = np.linalg.svd(all_tr_toks, full_matrices=False)
    u1_tok = vt_tok[0:1, :].T  # [512, 1]

    # Single forward pass on frozen .gtn2c test sets to capture BOTH base embeddings AND token states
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
    # EXPERIMENT 1: Partial Cone-Damping Pareto Curve (alpha in [0, 1])
    # =========================================================================
    patch_dir = _THIS_DIR / "patches"
    patch_dir.mkdir(parents=True, exist_ok=True)
    alphas = [0.0, 0.25, 0.50, 0.65, 0.75, 0.85, 0.92, 1.00]
    pareto_rows: List[Dict[str, Any]] = []
    abtt1_embs: Dict[str, torch.Tensor] = {}
    abtt1_sha256 = ""
    abtt1_legacy_cos = 0.0

    for alpha in alphas:
        if alpha == 0.0:
            ev = evaluate_all_benchmarks(base_test, bf16_test)
            pareto_rows.append({
                "alpha": 0.0,
                "size_kb": 0.0,
                "h5_mrr": ev["harmonic_mrr_5bench"],
                "pool120_mrr": ev["global_120way"]["mrr"],
                "pool120_top1": ev["global_120way"]["top1_acc"],
                "pool120_top3": ev["global_120way"]["top3_acc"],
                "legacy_bf16_cos": round(ev["global_120way"]["mean_cos_vs_bf16"], 4),
                "mean_offdiag_cos": _mean_offdiag_cos(base_test),
                "patch_sha256": None,
            })
            continue

        factors, auth_ms = author_unlabeled_abtt_operator(w_proj, h_unlabeled_192, k=1, alpha=alpha)
        tag = f"abtt_k1_a{int(round(alpha * 100)):03d}"
        p_path = patch_dir / f"{tag}.gtn2d"
        s_meta = seal_and_inspect(p_path, factors, merkle_root, tag)
        deltas = load_sealed_gtn2d_patch(p_path)

        embs_a: Dict[str, torch.Tensor] = {}
        for b in BENCH_KEYS:
            ids, mask = test_toks[b]
            embs_a[b], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=deltas)
        ev = evaluate_all_benchmarks(embs_a, bf16_test)
        row = {
            "alpha": alpha,
            "size_kb": s_meta["binary_inspection"]["size_kb"],
            "authoring_ms": auth_ms,
            "h5_mrr": ev["harmonic_mrr_5bench"],
            "pool120_mrr": ev["global_120way"]["mrr"],
            "pool120_top1": ev["global_120way"]["top1_acc"],
            "pool120_top3": ev["global_120way"]["top3_acc"],
            "legacy_bf16_cos": round(ev["global_120way"]["mean_cos_vs_bf16"], 4),
            "mean_offdiag_cos": _mean_offdiag_cos(embs_a),
            "patch_sha256": s_meta["sha256"],
        }
        pareto_rows.append(row)
        if alpha == 1.00:
            abtt1_embs = embs_a
            abtt1_sha256 = s_meta["sha256"]
            abtt1_legacy_cos = row["legacy_bf16_cos"]

    # Load Stage-2 composed Core + hand ABTT-k1 patch from Module 14 (868 KB)
    stage2_path = _IMPROV_DIR / "handcrafted_gtn2d_operators" / "patches" / "composed_core_plus_hand_abtt_k1.gtn2d"
    stage2_deltas = load_sealed_gtn2d_patch(stage2_path)
    stage2_sha256 = json.loads(
        (_IMPROV_DIR / "handcrafted_gtn2d_operators" / "handcrafted_gtn2d_receipt.json").read_text(encoding="utf-8")
    )["authored_gtn2d_patches"]["composed_core_plus_hand_abtt_k1"]["sha256"]

    stage2_embs: Dict[str, torch.Tensor] = {}
    for b in BENCH_KEYS:
        ids, mask = test_toks[b]
        stage2_embs[b], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=stage2_deltas)

    # =========================================================================
    # EXPERIMENT 2: R-CPU Refusal Gating (AURC, E-AURC, AUGRC, OOF Conformal)
    # =========================================================================
    sim_base = _pool_120_sim(base_test)
    sim_abtt1 = _pool_120_sim(abtt1_embs)
    sim_stage2 = _pool_120_sim(stage2_embs)

    refusal_results: Dict[str, Any] = {}
    for lens_name, sim_mat in [
        ("hand_abtt_k1_4KB", sim_abtt1),
        ("composed_core_plus_abtt_k1_868KB", sim_stage2),
    ]:
        ret = compute_retrieval_metrics_from_sim(sim_mat)
        csfs = compute_confidence_scores(sim_mat, csls_k=10, temp=0.05)
        csls_ret = compute_retrieval_metrics_from_sim(csfs["csls_matrix"])

        lens_out: Dict[str, Any] = {
            "base_pool120_mrr": ret["mrr"],
            "base_pool120_top1": ret["top1_acc"],
            "csls_reranked_pool120_mrr": csls_ret["mrr"],
            "csls_reranked_pool120_top1": csls_ret["top1_acc"],
            "csfs": {},
        }
        for csf_name in ("top1_cos", "margin", "z_score", "neg_entropy", "csls_margin"):
            errs = csls_ret["errors"] if csf_name == "csls_margin" else ret["errors"]
            sel = evaluate_selective_prediction(csfs[csf_name], errs)
            oof = calibrate_oof_conformal_gate(csfs[csf_name], errs, target_coverage=0.65, n_folds=5)
            sel["oof_cov65_realized"] = oof["realized_oof_coverage"]
            sel["oof_cov65_admitted_prec"] = oof["admitted_precision"]
            sel["oof_cov65_refused_err"] = oof["refused_error_rate"]
            lens_out["csfs"][csf_name] = sel
        refusal_results[lens_name] = lens_out

    # =========================================================================
    # EXPERIMENT 3: Structural-Vision Coarse-to-Fine Active Attention Loop
    # =========================================================================
    coarse_csfs = compute_confidence_scores(sim_abtt1, csls_k=10, temp=0.05)
    coarse_margin = coarse_csfs["margin"]
    coarse_ret = compute_retrieval_metrics_from_sim(sim_abtt1)

    cascade_rows: List[Dict[str, Any]] = []
    receipt_escalated_mask = np.zeros(120, dtype=bool)
    receipt_oof_tau = 0.0
    receipt_final_sim = sim_abtt1.copy()

    for esc_rate in (0.0, 0.20, 0.35, 0.50, 1.00):
        if esc_rate == 0.0:
            esc_mask = np.zeros(120, dtype=bool)
            tau_used = -1.0
        elif esc_rate == 1.0:
            esc_mask = np.ones(120, dtype=bool)
            tau_used = 1.0
        else:
            oof = calibrate_oof_conformal_gate(
                coarse_margin, coarse_ret["errors"], target_coverage=1.0 - esc_rate, n_folds=5
            )
            esc_mask = ~oof["admitted_mask"]
            tau_used = oof["mean_oof_threshold"]

        # Hybrid similarity matrix: Stage 1 (4 KB) for admitted, Stage 2 (868 KB) for escalated
        comb_sim = sim_abtt1.copy()
        comb_sim[esc_mask] = sim_stage2[esc_mask]
        c_ret = compute_retrieval_metrics_from_sim(comb_sim)
        # Relative forward-pass compute cost: Stage 1 (1.0x) + esc_rate * Stage 2 (1.0x)
        eff_passes = round(1.0 + float(np.mean(esc_mask)), 3)
        cascade_rows.append({
            "target_escalation_rate": esc_rate,
            "realized_escalation_rate": round(float(np.mean(esc_mask)), 4),
            "escalated_queries": int(np.sum(esc_mask)),
            "effective_forward_passes": eff_passes,
            "pool120_mrr": c_ret["mrr"],
            "pool120_top1": c_ret["top1_acc"],
            "pool120_top3": c_ret["top3_acc"],
        })
        if esc_rate == 0.35:
            receipt_escalated_mask = esc_mask.copy()
            receipt_oof_tau = tau_used
            receipt_final_sim = comb_sim.copy()

    # Stage 2B: Zero-Training Token-Level Late Interaction (SMART MaxSim) on top-C=15 candidates
    s_late_raw, flops_raw = compute_smart_maxsim_rerank(q_tokens_120, d_tokens_120, sim_abtt1, top_c=15, remove_token_cone_u1=None)
    s_late_r2, flops_r2 = compute_smart_maxsim_rerank(q_tokens_120, d_tokens_120, sim_abtt1, top_c=15, remove_token_cone_u1=u1_tok)

    maxsim_results: Dict[str, Any] = {
        "shortlist_top_c": 15,
        "maxsim_total_mflops_120q": round(flops_raw / 1e6, 2),
        "pure_maxsim_raw_tokens": {
            k: v for k, v in compute_retrieval_metrics_from_sim(s_late_raw).items() if k in ("mrr", "top1_acc", "top3_acc")
        },
        "pure_maxsim_r2_tokens": {
            k: v for k, v in compute_retrieval_metrics_from_sim(s_late_r2).items() if k in ("mrr", "top1_acc", "top3_acc")
        },
        "hybrid_abtt1_plus_maxsim_r2_lam0.3": {
            k: v
            for k, v in compute_retrieval_metrics_from_sim(
                np.where(s_late_r2 > -1e8, sim_abtt1 + 0.3 * s_late_r2, -1e9)
            ).items()
            if k in ("mrr", "top1_acc", "top3_acc")
        },
        "hybrid_stage2_plus_maxsim_r2_lam0.3": {
            k: v
            for k, v in compute_retrieval_metrics_from_sim(
                np.where(s_late_r2 > -1e8, sim_stage2 + 0.3 * s_late_r2, -1e9)
            ).items()
            if k in ("mrr", "top1_acc", "top3_acc")
        },
    }

    # =========================================================================
    # EXPERIMENT 4: TEMP-Style Hash-Chained Epistemic Observation Receipts
    # =========================================================================
    receipt_chain_summary = emit_and_verify_epistemic_receipts(
        _THIS_DIR / "epistemic_observations.jsonl",
        base_merkle_root=merkle_root,
        coarse_patch_sha256=abtt1_sha256,
        coarse_alpha=1.0,
        coarse_legacy_cos=abtt1_legacy_cos,
        stage2_patch_sha256=stage2_sha256,
        bench_labels=bench_labels,
        raw_sim=sim_base,
        coarse_sim=sim_abtt1,
        coarse_margin=coarse_margin,
        oof_tau=receipt_oof_tau,
        escalated_mask=receipt_escalated_mask,
        final_sim=receipt_final_sim,
    )

    total_s = round(time.perf_counter() - t0, 3)
    receipt = {
        "schema_version": "epistemic_gtn2d_retrieval_v1",
        "total_runtime_s": total_s,
        "bf16_used_for_authoring_or_gating": False,
        "base_shards_meta": gtn_meta,
        "exp1_partial_cone_pareto": pareto_rows,
        "exp2_refusal_gating": refusal_results,
        "exp3_active_attention_cascade": cascade_rows,
        "exp3b_zero_training_maxsim": maxsim_results,
        "exp4_epistemic_receipt_chain": receipt_chain_summary,
    }
    (_THIS_DIR / "epistemic_retrieval_receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    print(f"\nCOMPLETED epistemic_gtn2d_retrieval in {total_s:.3f}s")
    print("\n--- EXP 1: PARTIAL CONE-DAMPING PARETO (4.0 KB RANK-1 .gtn2d) ---")
    for r in pareto_rows:
        print(
            f"alpha={r['alpha']:4.2f} | H5={r['h5_mrr']:.4f} | Pool120={r['pool120_mrr']:.4f} "
            f"T1={r['pool120_top1']*100:4.1f}% | BF16_Cos={r['legacy_bf16_cos']:.4f} | OffDiagCos={r['mean_offdiag_cos']:.4f}"
        )

    print("\n--- EXP 2: REFUSAL GATE SELECTIVE PREDICTION (120-WAY POOL) ---")
    for lname, linfo in refusal_results.items():
        print(f"Lens: {lname} (raw MRR={linfo['base_pool120_mrr']:.4f}, CSLS MRR={linfo['csls_reranked_pool120_mrr']:.4f})")
        for cname, cinfo in linfo["csfs"].items():
            sp = cinfo["sel_prec_at_cov"]
            print(
                f"  {cname:12s} | AURC={cinfo['aurc']:.4f} E-AURC={cinfo['e_aurc']:.4f} AUGRC={cinfo['augrc']:.4f} | "
                f"Prec@50/70/80={sp['cov_50']*100:4.1f}/{sp['cov_70']*100:4.1f}/{sp['cov_80']*100:4.1f}% | "
                f"OOF65 Prec={cinfo['oof_cov65_admitted_prec']*100:4.1f}% (RefErr={cinfo['oof_cov65_refused_err']*100:4.1f}%)"
            )

    print("\n--- EXP 3: COARSE-TO-FINE ACTIVE ATTENTION CASCADE (4KB -> 868KB) ---")
    for row in cascade_rows:
        print(
            f"esc={row['realized_escalation_rate']*100:5.1f}% ({row['escalated_queries']:3d}/120, {row['effective_forward_passes']:.2f}x pass) "
            f"| Pool120 MRR={row['pool120_mrr']:.4f} T1={row['pool120_top1']*100:4.1f}% T3={row['pool120_top3']*100:4.1f}%"
        )

    print("\n--- EXP 3B: ZERO-TRAINING TOKEN-LEVEL MAXSIM (TOP-15 SHORTLIST) ---")
    for k, v in maxsim_results.items():
        if isinstance(v, dict):
            print(f"  {k:38s} | MRR={v['mrr']:.4f} T1={v['top1_acc']*100:4.1f}% T3={v['top3_acc']*100:4.1f}%")

    print("\n--- EXP 4: EPISTEMIC RECEIPT CHAIN ---")
    print(json.dumps(receipt_chain_summary))


if __name__ == "__main__":
    main()
