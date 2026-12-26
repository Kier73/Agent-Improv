"""Zero-training dynamic .gtn2d Mixture-of-Adapters (MoE) routing benchmark over frozen .gtn2c shards.

Tests whether dynamic per-query routing over 4 independent ~0.50 MB sealed `.gtn2d` specialists
breaks the T=4 static Core Space dilution boundary (H5=0.6198) WITHOUT retraining and WITHOUT
losing cross-domain metric compatibility on a 120-way global pooled retrieval benchmark!

Strict zero-leakage protocol:
  - Fits the 15 KB prototype router ONLY on the 4x48 = 192 training texts using frozen `.gtn2c`
    base embeddings (zero BF16 weights used for routing or adaptation).
  - Compares raw-centroid routing vs. mean-centered prototype routing on 192 unseen domain test texts.
  - Evaluates all routing strategies on:
      (1) 5 separate 24-way held-out benchmarks (Dom A, Dom B, Dom C, Dom D, General; 120 pairs)
      (2) 120-way global pooled retrieval (all 120 unseen queries vs. all 120 unseen documents)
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
    forward_embeddinggemma2_text,
    load_lm_weights_bf16,
    load_lm_weights_from_gtn2c,
    load_tokenizer,
    tokenize_batch,
)
from gtn_activation_repair.run_activation_repair_campaign import HELD_OUT_PAIRS
from sharded_self_improvement.delta_algebra import (
    evaluate_retrieval_suite,
    verify_delta_seal,
)
from sharded_self_improvement.domain_corpus import DOMAIN_TEST_PAIRS, DOMAIN_TRAIN_PAIRS

PATCH_PATHS = {
    "dom_a": _IMPROV_DIR / "sharded_self_improvement" / "patch_self_improve_anchored.gtn2d",
    "dom_b": _IMPROV_DIR / "continual_gtn2d_evolution" / "patch_domain_b_anchored.gtn2d",
    "dom_c": _IMPROV_DIR / "continual_gtn2d_scaling" / "patch_domain_c_anchored.gtn2d",
    "dom_d": _IMPROV_DIR / "continual_gtn2d_scaling" / "patch_domain_d_anchored.gtn2d",
    "merged_t4": _IMPROV_DIR / "continual_gtn2d_scaling" / "patch_continual_4domain_merged.gtn2d",
}
DOM_KEYS = ["dom_a", "dom_b", "dom_c", "dom_d"]
BENCH_KEYS = ["dom_a", "dom_b", "dom_c", "dom_d", "general"]


def fit_prototype_router(train_base_embs: Dict[str, torch.Tensor]) -> Dict[str, torch.Tensor]:
    """Fit raw and mean-centered unit prototypes from frozen .gtn2c training embeddings only."""
    raw_means = torch.stack([train_base_embs[k].mean(dim=0) for k in DOM_KEYS], dim=0)  # [4, 768]
    raw_protos = F.normalize(raw_means, p=2, dim=-1)
    global_mean = raw_means.mean(dim=0, keepdim=True)  # [1, 768]
    centered_protos = F.normalize(raw_means - global_mean, p=2, dim=-1)  # [4, 768]
    return {
        "raw_protos": raw_protos,
        "global_mean": global_mean,
        "centered_protos": centered_protos,
    }


def route_logits(base_embs: torch.Tensor, router: Dict[str, torch.Tensor], centered: bool = True) -> torch.Tensor:
    """Compute [N, 4] cosine routing scores from frozen .gtn2c base embeddings."""
    if centered:
        x = F.normalize(base_embs - router["global_mean"], p=2, dim=-1)
        return x @ router["centered_protos"].T
    return F.normalize(base_embs, p=2, dim=-1) @ router["raw_protos"].T


def evaluate_all_benchmarks(
    embs_by_bench: Dict[str, torch.Tensor],
    bf16_by_bench: Dict[str, torch.Tensor],
) -> Dict[str, Any]:
    """Evaluate 5 separate 24-way benchmarks AND 120-way global pooled retrieval."""
    per_b: Dict[str, Any] = {}
    mrrs: List[float] = []
    q_all: List[torch.Tensor] = []
    d_all: List[torch.Tensor] = []
    q_ref_all: List[torch.Tensor] = []
    d_ref_all: List[torch.Tensor] = []

    for bname in BENCH_KEYS:
        e = embs_by_bench[bname]
        r = bf16_by_bench[bname]
        n_p = e.shape[0] // 2
        m = evaluate_retrieval_suite(e, n_p, ref_embs=r)
        per_b[bname] = m
        mrrs.append(m["mrr"])
        q_all.append(e[:n_p])
        d_all.append(e[n_p:])
        q_ref_all.append(r[:n_p])
        d_ref_all.append(r[n_p:])

    h5 = round(5.0 / sum(1.0 / max(x, 1e-9) for x in mrrs), 4)
    mean5 = round(sum(mrrs) / 5.0, 4)

    pooled_e = torch.cat(q_all + d_all, dim=0)       # [240, 768]
    pooled_ref = torch.cat(q_ref_all + d_ref_all, dim=0)
    pooled_120 = evaluate_retrieval_suite(pooled_e, 120, ref_embs=pooled_ref)

    return {
        "harmonic_mrr_5bench": h5,
        "mean_mrr_5bench": mean5,
        "global_120way": pooled_120,
        "benchmarks": per_b,
    }


def main() -> None:
    t_all = time.perf_counter()
    tokenizer = load_tokenizer()

    # Load frozen .gtn2c base shards + verify all 5 sealed .gtn2d patches from disk
    w_gtn, gtn_meta = load_lm_weights_from_gtn2c(verify_seals=True)
    w_bf16, _ = load_lm_weights_bf16()

    seals: Dict[str, Any] = {}
    patches: Dict[str, Dict[str, Tuple[torch.Tensor, torch.Tensor]]] = {}
    for k, p in PATCH_PATHS.items():
        seals[k] = verify_delta_seal(p)
        patches[k] = load_sealed_gtn2d_patch(p)

    # Step 1: Fit 15 KB prototype router ONLY on the 4x48 = 192 training texts (frozen .gtn2c base)
    train_defs = {
        "dom_a": DOMAIN_TRAIN_PAIRS,
        "dom_b": DOMAIN_B_TRAIN_PAIRS,
        "dom_c": DOMAIN_C_TRAIN_PAIRS,
        "dom_d": DOMAIN_D_TRAIN_PAIRS,
    }
    t_fit = time.perf_counter()
    train_base: Dict[str, torch.Tensor] = {}
    for k, pairs in train_defs.items():
        txts = [q for q, _ in pairs] + [d for _, d in pairs]
        ids, mask = tokenize_batch(tokenizer, txts, max_len=48)
        e, _ = forward_embeddinggemma2_text(w_gtn, ids, mask)
        train_base[k] = e
    router = fit_prototype_router(train_base)
    router_fit_ms = round((time.perf_counter() - t_fit) * 1000.0, 2)

    # Save compact router prototypes to disk (4 centered protos + 1 global mean = 5 x 768 float32 = 15,360 B raw)
    router_path = _THIS_DIR / "router_prototypes.npz"
    np.savez_compressed(
        router_path,
        centered_protos=router["centered_protos"].cpu().numpy().astype(np.float32),
        global_mean=router["global_mean"].cpu().numpy().astype(np.float32),
        domain_keys=np.array(DOM_KEYS),
    )
    router_bytes = router_path.stat().st_size

    # Step 2: Precompute held-out embeddings across all 5 benchmarks for BF16, base, 4 specialists, and T=4 merged
    test_defs = {
        "dom_a": (DOMAIN_TEST_PAIRS, 48),
        "dom_b": (DOMAIN_B_TEST_PAIRS, 48),
        "dom_c": (DOMAIN_C_TEST_PAIRS, 48),
        "dom_d": (DOMAIN_D_TEST_PAIRS, 48),
        "general": (HELD_OUT_PAIRS, 64),
    }

    bf16_embs: Dict[str, torch.Tensor] = {}
    base_embs: Dict[str, torch.Tensor] = {}
    merged_embs: Dict[str, torch.Tensor] = {}
    spec_embs: Dict[str, Dict[str, torch.Tensor]] = {k: {} for k in DOM_KEYS}

    for bname, (pairs, mlen) in test_defs.items():
        txts = [q for q, _ in pairs] + [d for _, d in pairs]
        ids, mask = tokenize_batch(tokenizer, txts, max_len=mlen)
        bf16_embs[bname], _ = forward_embeddinggemma2_text(w_bf16, ids, mask)
        base_embs[bname], _ = forward_embeddinggemma2_text(w_gtn, ids, mask)
        merged_embs[bname], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=patches["merged_t4"])
        for dk in DOM_KEYS:
            spec_embs[dk][bname], _ = forward_embeddinggemma2_text(w_gtn, ids, mask, deltas=patches[dk])

    # Step 3: Measure zero-shot routing accuracy on 192 unseen domain test texts (raw vs. mean-centered)
    raw_correct = 0
    cent_correct = 0
    total_dom_texts = 0
    per_domain_acc: Dict[str, Dict[str, float]] = {}
    for idx, dk in enumerate(DOM_KEYS):
        lr = route_logits(base_embs[dk], router, centered=False)
        lc = route_logits(base_embs[dk], router, centered=True)
        n_t = lr.shape[0]
        rc = int((lr.argmax(dim=-1) == idx).sum().item())
        cc = int((lc.argmax(dim=-1) == idx).sum().item())
        raw_correct += rc
        cent_correct += cc
        total_dom_texts += n_t
        per_domain_acc[dk] = {
            "raw_centroid_acc": round(rc / float(n_t), 4),
            "centered_proto_acc": round(cc / float(n_t), 4),
        }

    # Check mean routing entropy on in-domain vs. OOD general texts
    gen_probs = torch.softmax(route_logits(base_embs["general"], router, centered=True) / 0.08, dim=-1)
    in_probs = torch.cat([
        torch.softmax(route_logits(base_embs[dk], router, centered=True) / 0.08, dim=-1) for dk in DOM_KEYS
    ], dim=0)
    router_diag = {
        "router_bytes": router_bytes,
        "router_kb": round(router_bytes / 1024.0, 2),
        "router_fit_ms": router_fit_ms,
        "raw_centroid_accuracy_192": round(raw_correct / float(total_dom_texts), 4),
        "centered_proto_accuracy_192": round(cent_correct / float(total_dom_texts), 4),
        "per_domain_accuracy": per_domain_acc,
        "mean_max_prob_in_domain_tau0.08": round(float(in_probs.max(dim=-1).values.mean().item()), 4),
        "mean_max_prob_ood_general_tau0.08": round(float(gen_probs.max(dim=-1).values.mean().item()), 4),
    }

    # Step 4: Construct and evaluate all routing & static strategies across 5 benchmarks + 120-way global pool
    def build_routed(mode: str, tau: float = 0.08, beta_hybrid: float = 0.5) -> Dict[str, torch.Tensor]:
        out: Dict[str, torch.Tensor] = {}
        for bname in BENCH_KEYS:
            # Stack specialist embeddings [N, 4, 768]
            s_stack = torch.stack([spec_embs[dk][bname] for dk in DOM_KEYS], dim=1)
            m_e = merged_embs[bname]  # [N, 768]
            logits = route_logits(base_embs[bname], router, centered=True)  # [N, 4]
            probs = torch.softmax(logits / tau, dim=-1)  # [N, 4]

            if mode == "hard_top1":
                top_idx = logits.argmax(dim=-1)  # [N]
                chosen = s_stack[torch.arange(s_stack.shape[0]), top_idx]
                out[bname] = F.normalize(chosen, p=2, dim=-1)
            elif mode == "soft_moe":
                blended = (probs.unsqueeze(-1) * s_stack).sum(dim=1)
                out[bname] = F.normalize(blended, p=2, dim=-1)
            elif mode == "top2_moe":
                vals, idxs = torch.topk(logits, k=2, dim=-1)
                w2 = torch.softmax(vals / tau, dim=-1)  # [N, 2]
                e0 = s_stack[torch.arange(s_stack.shape[0]), idxs[:, 0]]
                e1 = s_stack[torch.arange(s_stack.shape[0]), idxs[:, 1]]
                out[bname] = F.normalize(w2[:, 0:1] * e0 + w2[:, 1:2] * e1, p=2, dim=-1)
            elif mode == "hybrid_conf":
                # Confidence-gated blend between unified static T=4 merge and soft MoE
                # conf in [0, 1]: (max_prob - 0.25) / 0.75
                conf = ((probs.max(dim=-1, keepdim=True).values - 0.25) / 0.75).clamp(0.0, 1.0)
                soft_e = F.normalize((probs.unsqueeze(-1) * s_stack).sum(dim=1), p=2, dim=-1)
                w_spec = beta_hybrid * conf
                out[bname] = F.normalize((1.0 - w_spec) * m_e + w_spec * soft_e, p=2, dim=-1)
            elif mode == "oracle_hard_domain":
                # Upper-bound diagnostic: perfect domain ID known for DomA..D, merged_t4 for General
                if bname in spec_embs:
                    out[bname] = spec_embs[bname][bname]
                else:
                    out[bname] = m_e
            else:
                raise ValueError(mode)
        return out

    strategies: List[Tuple[str, Dict[str, torch.Tensor]]] = [
        ("bf16_oracle_1.49GB", bf16_embs),
        ("gtn2c_base_3.55bpp", base_embs),
        ("static_t4_core_0.84MB", merged_embs),
        ("moe_hard_top1", build_routed("hard_top1")),
        ("moe_top2_tau0.08", build_routed("top2_moe", tau=0.08)),
        ("moe_soft_tau0.05", build_routed("soft_moe", tau=0.05)),
        ("moe_soft_tau0.08", build_routed("soft_moe", tau=0.08)),
        ("moe_soft_tau0.15", build_routed("soft_moe", tau=0.15)),
        ("moe_hybrid_conf_b0.6", build_routed("hybrid_conf", tau=0.08, beta_hybrid=0.6)),
        ("oracle_domain_id_upperbound", build_routed("oracle_hard_domain")),
    ]

    results: Dict[str, Any] = {}
    for label, embs_dict in strategies:
        results[label] = evaluate_all_benchmarks(embs_dict, bf16_embs)

    receipt = {
        "schema_version": "routed_gtn2d_moe_v1",
        "total_runtime_s": round(time.perf_counter() - t_all, 3),
        "bf16_used_for_routing_or_patches": False,
        "base_shards_meta": gtn_meta,
        "patch_seals": seals,
        "total_4_specialists_mb": round(sum(seals[k]["size_bytes"] for k in DOM_KEYS) / (1024.0 * 1024.0), 4),
        "router_diagnostics": router_diag,
        "evaluations": results,
    }

    out_path = _THIS_DIR / "routed_moe_receipt.json"
    out_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    print(f"COMPLETED routed_gtn2d_moe in {receipt['total_runtime_s']}s")
    print(
        f"Router ({router_diag['router_kb']} KB): raw centroid acc = {router_diag['raw_centroid_accuracy_192']*100:.1f}% "
        f"-> mean-centered proto acc = {router_diag['centered_proto_accuracy_192']*100:.1f}% on 192 unseen domain texts"
    )
    print(
        f"Confidence separation (tau=0.08): in-domain max_p = {router_diag['mean_max_prob_in_domain_tau0.08']:.3f} "
        f"vs OOD general max_p = {router_diag['mean_max_prob_ood_general_tau0.08']:.3f}"
    )
    print("\n--- 5-BENCHMARK (24-WAY) + 120-WAY GLOBAL POOLED RETRIEVAL ---")
    for label, r in results.items():
        b = r["benchmarks"]
        g120 = r["global_120way"]
        print(
            f"{label:28s} | A={b['dom_a']['mrr']:.3f} B={b['dom_b']['mrr']:.3f} C={b['dom_c']['mrr']:.3f} "
            f"D={b['dom_d']['mrr']:.3f} G={b['general']['mrr']:.3f} | H5={r['harmonic_mrr_5bench']:.4f} | "
            f"Pool120 MRR={g120['mrr']:.4f} T1={g120['top1_acc']*100:4.1f}% T3={g120['top3_acc']*100:4.1f}%"
        )


if __name__ == "__main__":
    main()
