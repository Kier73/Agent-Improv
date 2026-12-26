"""Cold-start benchmark: Core Space Merging of heterogeneous .gtn2d patches vs. post-hoc whitening.

Directly tests two open research questions on real sharded embeddinggemma-2 (.gtn2c, 3.55 bpp):
  1. Heterogeneous .gtn2d Merging (zero retraining, zero dense m x n materialization):
     Merges `gtn_activation_repair/patch_adjoint_end2end.gtn2d` (2.26 MB, BF16 distillation repair)
     with `sharded_self_improvement/patch_self_improve_anchored.gtn2d` (0.50 MB, teacher-free
     contrastive retrieval) into a SINGLE compact, cryptographically sealed <= 5 MB `.gtn2d` file,
     comparing:
       - Exact block-concat sum (baseline from sharded_self_improvement)
       - Core Space Two-QR SVD recompression (SpecTraL-style, unweighted & weighted)
       - Core Space TSV-M (CVPR 2025)
       - Core Space Iso-C (ICML 2025)
       - Core Space Iso-CTS (ICML 2025, common + task-specific orthogonal projection)
       - Core Space TIES-Merging
       - Core Space DARE-TIES
  2. Training-Free Post-Hoc De-Anisotropization vs. Learned 0.50 MB .gtn2d:
     Fits Mean-Centering, ABTT (k=1, 3, 5), and ZCA-Whitening (eps=1e-5, 1e-2, 1e-1) strictly
     on the 48-text domain training split (zero test leakage!) and evaluates on BOTH the 24-pair
     held-out domain benchmark and the 24-pair untouched general benchmark, alongside anisotropy
     diagnostics (mean pairwise cosine, Participation Ratio, rogue-coordinate variance share).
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

from core_space_delta_merging.merge_operators import (
    compute_anisotropy_metrics,
    fit_apply_abtt,
    fit_apply_mean_centering,
    fit_apply_zca,
    merge_patch_dicts_core_space,
)
from gtn_activation_repair.activation_repair import (
    load_sealed_gtn2d_patch,
    save_sealed_gtn2d_patch,
)
from gtn_activation_repair.gemma2_text_runner import (
    MANIFEST_PATH,
    forward_embeddinggemma2_text,
    load_lm_weights_bf16,
    load_lm_weights_from_gtn2c,
    load_tokenizer,
    tokenize_batch,
)
from gtn_activation_repair.run_activation_repair_campaign import HELD_OUT_PAIRS
from sharded_self_improvement.delta_algebra import (
    compose_deltas,
    evaluate_retrieval_suite,
    verify_delta_seal,
)
from sharded_self_improvement.domain_corpus import DOMAIN_TEST_PAIRS, DOMAIN_TRAIN_PAIRS

ADJOINT_PATH = _IMPROV_DIR / "gtn_activation_repair" / "patch_adjoint_end2end.gtn2d"
ANCHORED_PATH = _IMPROV_DIR / "sharded_self_improvement" / "patch_self_improve_anchored.gtn2d"


def main() -> None:
    t_all = time.perf_counter()
    tokenizer = load_tokenizer()
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    merkle_root = manifest["merkle_root"]

    # Load sharded .gtn2c base + BF16 oracle (evaluation only)
    w_gtn, gtn_meta = load_lm_weights_from_gtn2c(verify_seals=True)
    w_bf16, _ = load_lm_weights_bf16()

    # Verify and load the two heterogeneous .gtn2d patches from disk
    seal_adj = verify_delta_seal(ADJOINT_PATH)
    seal_anc = verify_delta_seal(ANCHORED_PATH)
    d_adj = load_sealed_gtn2d_patch(ADJOINT_PATH)
    d_anc = load_sealed_gtn2d_patch(ANCHORED_PATH)

    overlap_keys = sorted(set(d_adj.keys()) & set(d_anc.keys()))

    # Tokenize disjoint splits
    train_texts = [q for q, _ in DOMAIN_TRAIN_PAIRS] + [d for _, d in DOMAIN_TRAIN_PAIRS]
    dom_texts = [q for q, _ in DOMAIN_TEST_PAIRS] + [d for _, d in DOMAIN_TEST_PAIRS]
    gen_texts = [q for q, _ in HELD_OUT_PAIRS] + [d for _, d in HELD_OUT_PAIRS]
    n_dom = len(DOMAIN_TEST_PAIRS)
    n_gen = len(HELD_OUT_PAIRS)

    train_ids, train_mask = tokenize_batch(tokenizer, train_texts, max_len=48)
    dom_ids, dom_mask = tokenize_batch(tokenizer, dom_texts, max_len=48)
    gen_ids, gen_mask = tokenize_batch(tokenizer, gen_texts, max_len=64)

    # Oracle & Base embeddings
    dom_bf16, _ = forward_embeddinggemma2_text(w_bf16, dom_ids, dom_mask)
    gen_bf16, _ = forward_embeddinggemma2_text(w_bf16, gen_ids, gen_mask)
    train_base, _ = forward_embeddinggemma2_text(w_gtn, train_ids, train_mask)
    dom_base, _ = forward_embeddinggemma2_text(w_gtn, dom_ids, dom_mask)
    gen_base, _ = forward_embeddinggemma2_text(w_gtn, gen_ids, gen_mask)

    # --- Track A: Post-Hoc Training-Free De-Anisotropization (fitted ONLY on 48 train texts) ---
    posthoc_results: Dict[str, Any] = {
        "bf16_oracle": {
            "domain": evaluate_retrieval_suite(dom_bf16, n_dom, ref_embs=dom_bf16),
            "general": evaluate_retrieval_suite(gen_bf16, n_gen, ref_embs=gen_bf16),
            "anisotropy_domain": compute_anisotropy_metrics(dom_bf16),
            "anisotropy_general": compute_anisotropy_metrics(gen_bf16),
        },
        "gtn2c_base": {
            "domain": evaluate_retrieval_suite(dom_base, n_dom, ref_embs=dom_bf16),
            "general": evaluate_retrieval_suite(gen_base, n_gen, ref_embs=gen_bf16),
            "anisotropy_domain": compute_anisotropy_metrics(dom_base),
            "anisotropy_general": compute_anisotropy_metrics(gen_base),
        },
    }

    posthoc_specs = [
        ("posthoc_mean_center", lambda d, g: (fit_apply_mean_centering(train_base, d), fit_apply_mean_centering(train_base, g))),
        ("posthoc_abtt_k1", lambda d, g: (fit_apply_abtt(train_base, d, 1), fit_apply_abtt(train_base, g, 1))),
        ("posthoc_abtt_k3", lambda d, g: (fit_apply_abtt(train_base, d, 3), fit_apply_abtt(train_base, g, 3))),
        ("posthoc_abtt_k5", lambda d, g: (fit_apply_abtt(train_base, d, 5), fit_apply_abtt(train_base, g, 5))),
        ("posthoc_zca_eps1e-5", lambda d, g: (fit_apply_zca(train_base, d, 1e-5), fit_apply_zca(train_base, g, 1e-5))),
        ("posthoc_zca_eps1e-2", lambda d, g: (fit_apply_zca(train_base, d, 1e-2), fit_apply_zca(train_base, g, 1e-2))),
        ("posthoc_zca_eps1e-1", lambda d, g: (fit_apply_zca(train_base, d, 1e-1), fit_apply_zca(train_base, g, 1e-1))),
    ]
    for name, fn in posthoc_specs:
        d_e, g_e = fn(dom_base, gen_base)
        posthoc_results[name] = {
            "domain": evaluate_retrieval_suite(d_e, n_dom, ref_embs=dom_bf16),
            "general": evaluate_retrieval_suite(g_e, n_gen, ref_embs=gen_bf16),
            "anisotropy_domain": compute_anisotropy_metrics(d_e),
            "anisotropy_general": compute_anisotropy_metrics(g_e),
        }

    # --- Track B: Core Space Merging of Heterogeneous .gtn2d Patches ---
    merge_specs: List[Tuple[str, Dict[str, Any]]] = [
        ("single_adjoint_repair", {"mode": "single", "delta": d_adj}),
        ("single_self_improve_anchored", {"mode": "single", "delta": d_anc}),
        ("exact_block_concat_1_1", {"mode": "concat", "s1": 1.0, "s2": 1.0}),
        ("core_two_qr_sum_1_1", {"mode": "core", "method": "two_qr_sum", "weights": [1.0, 1.0], "norm_match": False, "alpha": 1.0}),
        ("core_two_qr_weighted_0.5_1.0", {"mode": "core", "method": "two_qr_sum", "weights": [0.5, 1.0], "norm_match": False, "alpha": 1.0}),
        ("core_tsv_normmatch", {"mode": "core", "method": "tsv", "weights": [1.0, 1.0], "norm_match": True, "alpha": 1.0}),
        ("core_tsv_rawscale", {"mode": "core", "method": "tsv", "weights": [1.0, 1.0], "norm_match": False, "alpha": 1.0}),
        ("core_iso_c_normmatch", {"mode": "core", "method": "iso_c", "weights": [1.0, 1.0], "norm_match": True, "alpha": 1.0}),
        ("core_iso_cts_normmatch", {"mode": "core", "method": "iso_cts", "weights": [1.0, 1.0], "norm_match": True, "alpha": 1.0, "common_frac": 0.65}),
        ("core_iso_cts_weighted_0.5_1.0", {"mode": "core", "method": "iso_cts", "weights": [0.5, 1.0], "norm_match": False, "alpha": 1.0, "common_frac": 0.5}),
        ("core_ties_normmatch", {"mode": "core", "method": "ties", "weights": [1.0, 1.0], "norm_match": True, "alpha": 1.0}),
        ("core_dare_ties_normmatch", {"mode": "core", "method": "dare_ties", "weights": [1.0, 1.0], "norm_match": True, "alpha": 1.0}),
    ]

    merge_results: Dict[str, Any] = {}
    best_name = ""
    best_score = -1.0
    best_delta: Dict[str, Tuple[torch.Tensor, torch.Tensor]] = {}

    for label, spec in merge_specs:
        t0 = time.perf_counter()
        if spec["mode"] == "single":
            delta = spec["delta"]
        elif spec["mode"] == "concat":
            delta = compose_deltas(d_adj, d_anc, scale_a=spec["s1"], scale_b=spec["s2"])
        else:
            delta = merge_patch_dicts_core_space(
                [d_adj, d_anc],
                method=spec["method"],
                weights=spec["weights"],
                merge_alpha=spec["alpha"],
                norm_match=spec["norm_match"],
                common_frac=spec.get("common_frac", 0.65),
            )
        merge_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        d_e, _ = forward_embeddinggemma2_text(w_gtn, dom_ids, dom_mask, deltas=delta)
        g_e, _ = forward_embeddinggemma2_text(w_gtn, gen_ids, gen_mask, deltas=delta)
        dom_m = evaluate_retrieval_suite(d_e, n_dom, ref_embs=dom_bf16)
        gen_m = evaluate_retrieval_suite(g_e, n_gen, ref_embs=gen_bf16)
        harm_mrr = round(2.0 * dom_m["mrr"] * gen_m["mrr"] / max(dom_m["mrr"] + gen_m["mrr"], 1e-9), 4)

        merge_results[label] = {
            "merge_ms": merge_ms,
            "num_tensors": len(delta),
            "harmonic_mrr": harm_mrr,
            "domain": dom_m,
            "general": gen_m,
            "anisotropy_domain": compute_anisotropy_metrics(d_e),
            "anisotropy_general": compute_anisotropy_metrics(g_e),
        }

        if spec["mode"] == "core" and harm_mrr > best_score:
            best_score = harm_mrr
            best_name = label
            best_delta = delta

    # Serialize the winning single-file Core Space merged patch to a sealed <= 5 MB .gtn2d & verify round-trip!
    out_patch_path = _THIS_DIR / "patch_merged_core_best.gtn2d"
    factors_np = {
        k: (a.detach().cpu().numpy().astype(np.float32), b.detach().cpu().numpy().astype(np.float32))
        for k, (a, b) in best_delta.items()
    }
    patch_meta = save_sealed_gtn2d_patch(out_patch_path, factors_np, merkle_root, best_name)
    d_disk = load_sealed_gtn2d_patch(out_patch_path)
    d_e_disk, _ = forward_embeddinggemma2_text(w_gtn, dom_ids, dom_mask, deltas=d_disk)
    g_e_disk, _ = forward_embeddinggemma2_text(w_gtn, gen_ids, gen_mask, deltas=d_disk)
    disk_verify = {
        "winning_method": best_name,
        "patch_meta": patch_meta,
        "domain_from_disk": evaluate_retrieval_suite(d_e_disk, n_dom, ref_embs=dom_bf16),
        "general_from_disk": evaluate_retrieval_suite(g_e_disk, n_gen, ref_embs=gen_bf16),
    }

    receipt = {
        "schema_version": "core_space_delta_merging_v1",
        "total_runtime_s": round(time.perf_counter() - t_all, 3),
        "base_shards_meta": gtn_meta,
        "input_patches": {
            "adjoint_repair": seal_adj,
            "self_improve_anchored": seal_anc,
            "overlapping_tensors_count": len(overlap_keys),
            "overlapping_tensors": overlap_keys,
        },
        "posthoc_baselines": posthoc_results,
        "core_space_merges": merge_results,
        "sealed_best_merged_patch": disk_verify,
    }

    receipt_path = _THIS_DIR / "core_space_merge_receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    print(f"COMPLETED core_space_delta_merging in {receipt['total_runtime_s']}s")
    print(f"Overlapping tensors between adjoint & anchored: {len(overlap_keys)}")
    print(f"Best single-file Core Space merge: {best_name} ({patch_meta['size_mb']} MB, H-MRR={best_score})")
    print("\n--- POST-HOC DE-ANISOTROPIZATION (fitted on 48 train texts) ---")
    for k, v in posthoc_results.items():
        d, g, ad = v["domain"], v["general"], v["anisotropy_domain"]
        print(
            f"{k:24s} | Dom MRR={d['mrr']:.4f} Top3={d['top3_acc']*100:4.1f}% | "
            f"Gen MRR={g['mrr']:.4f} Top1={g['top1_acc']*100:4.1f}% | "
            f"PairCos={ad['mean_pairwise_cos']:.3f} PR={ad['participation_ratio']:5.2f} Rogue={ad['rogue_coord_var_share']:.4f}"
        )
    print("\n--- CORE SPACE MERGING (heterogeneous adjoint + anchored .gtn2d) ---")
    for k, v in merge_results.items():
        d, g = v["domain"], v["general"]
        print(
            f"{k:32s} | {v['merge_ms']:6.1f}ms | Dom MRR={d['mrr']:.4f} Top3={d['top3_acc']*100:4.1f}% | "
            f"Gen MRR={g['mrr']:.4f} Top1={g['top1_acc']*100:4.1f}% CosBF16={g['mean_cos_vs_bf16']:.4f} | H-MRR={v['harmonic_mrr']:.4f}"
        )


if __name__ == "__main__":
    main()
