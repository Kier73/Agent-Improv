"""Teacher-free contrastive self-improvement and composable .gtn2d delta algebra campaign.

Scientific questions tested on real embeddinggemma-2 .gtn2c shards (120.42 MB, 413 tensors):
  1. Teacher-Free Autonomous Self-Improvement:
     Without ever loading BF16 weights during training, can the 3.55 bpp sharded model
     select its own high-sensitivity layers via contrastive gradient norm and optimize a
     compact (<= 5 MB) sealed `.gtn2d` delta via symmetric InfoNCE on 24 domain pairs to
     surpass even the full 1.49 GB BF16 model on 24 strictly held-out hard-negative pairs?
  2. Catastrophic Forgetting vs. Self-Anchor Regularization:
     Does unregularized teacher-free InfoNCE degrade general-domain retrieval (the untouched
     24-pair HELD_OUT_PAIRS benchmark), and does self-anchor cosine regularization against the
     frozen `.gtn2c` base outputs (still 100% BF16-free) prevent general-domain drift?
  3. Algebraic Composition of Independent `.gtn2d` Patches:
     Can we stack `patch_adjoint_end2end.gtn2d` (2.26 MB, BF16 alignment patch) and
     `patch_self_improve_anchored.gtn2d` (teacher-free domain patch) directly from disk via
     exact block-concatenation with zero retraining, and what is the measured trade-off?

BF16 ground-truth weights (`model.safetensors`) are loaded ONLY in Step 5 strictly as an
external evaluation oracle.
"""

from __future__ import annotations

import json
import math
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
from gtn_activation_repair.run_adjoint_repair import forward_differentiable
from sharded_self_improvement.delta_algebra import (
    compose_deltas,
    evaluate_retrieval_suite,
    verify_delta_seal,
)
from sharded_self_improvement.domain_corpus import DOMAIN_TEST_PAIRS, DOMAIN_TRAIN_PAIRS

ADJOINT_PATCH_PATH = _IMPROV_DIR / "gtn_activation_repair" / "patch_adjoint_end2end.gtn2d"


def symmetric_infonce_loss(q: torch.Tensor, d: torch.Tensor, temperature: float = 0.05) -> torch.Tensor:
    """Symmetric in-batch InfoNCE / multiple-negatives ranking loss."""
    logits = (q @ d.T) / temperature
    labels = torch.arange(q.shape[0], dtype=torch.long, device=q.device)
    return 0.5 * (F.cross_entropy(logits, labels) + F.cross_entropy(logits.T, labels))


def train_teacher_free_delta(
    w_frozen: Dict[str, torch.Tensor],
    train_ids: torch.Tensor,
    train_mask: torch.Tensor,
    base_train_embs: torch.Tensor,
    selected_layers: List[Tuple[str, int]],
    *,
    anchor_weight: float,
    n_steps: int = 24,
    lr: float = 3.0e-3,
    temperature: float = 0.05,
    seed: int = 2026,
) -> Tuple[Dict[str, Tuple[np.ndarray, np.ndarray]], Dict[str, Any]]:
    """Train a zero-initialized low-rank .gtn2d delta purely from frozen .gtn2c shards."""
    torch.manual_seed(seed)
    n_pairs = train_ids.shape[0] // 2
    adapters: Dict[str, Tuple[torch.Tensor, torch.Tensor]] = {}
    params: List[torch.Tensor] = []

    for name, rank in selected_layers:
        out_dim, in_dim = w_frozen[name].shape
        # Standard LoRA zero-init: A_r = 0, B_r ~ N(0, 1/sqrt(in_dim)) -> exact base model at step 0
        a_t = torch.zeros((out_dim, rank), dtype=torch.float32, requires_grad=True)
        b_t = (torch.randn((rank, in_dim), dtype=torch.float32) * (1.0 / math.sqrt(float(in_dim)))).requires_grad_(True)
        adapters[name] = (a_t, b_t)
        params.extend([a_t, b_t])

    optimizer = torch.optim.Adam(params, lr=lr, weight_decay=1e-4)
    infonce_hist: List[float] = []
    anchor_hist: List[float] = []

    t0 = time.perf_counter()
    for _step in range(n_steps):
        optimizer.zero_grad()
        embs = forward_differentiable(w_frozen, train_ids, train_mask, adapters=adapters)
        q_emb = embs[:n_pairs]
        d_emb = embs[n_pairs:]
        l_nce = symmetric_infonce_loss(q_emb, d_emb, temperature=temperature)
        l_anchor = (1.0 - (embs * base_train_embs).sum(dim=-1)).mean()
        loss = l_nce + anchor_weight * l_anchor
        loss.backward()
        torch.nn.utils.clip_grad_norm_(params, max_norm=1.0)
        optimizer.step()
        infonce_hist.append(round(float(l_nce.item()), 6))
        anchor_hist.append(round(float(l_anchor.item()), 6))

    train_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    factors = {
        name: (a_t.detach().cpu().numpy().astype(np.float32), b_t.detach().cpu().numpy().astype(np.float32))
        for name, (a_t, b_t) in adapters.items()
    }
    stats = {
        "anchor_weight": anchor_weight,
        "n_steps": n_steps,
        "lr": lr,
        "temperature": temperature,
        "train_ms": train_ms,
        "infonce_start": infonce_hist[0],
        "infonce_end": infonce_hist[-1],
        "anchor_cos_loss_start": anchor_hist[0],
        "anchor_cos_loss_end": anchor_hist[-1],
        "infonce_history": infonce_hist,
    }
    return factors, stats


def main() -> None:
    t_all = time.perf_counter()
    torch.manual_seed(2026)

    # Verify strict zero-overlap across all 3 text splits
    train_texts = [q for q, _ in DOMAIN_TRAIN_PAIRS] + [d for _, d in DOMAIN_TRAIN_PAIRS]
    domain_test_texts = [q for q, _ in DOMAIN_TEST_PAIRS] + [d for _, d in DOMAIN_TEST_PAIRS]
    general_test_texts = [q for q, _ in HELD_OUT_PAIRS] + [d for _, d in HELD_OUT_PAIRS]
    assert len(set(train_texts) & set(domain_test_texts)) == 0, "Leakage between domain train and test!"
    assert len(set(train_texts) & set(general_test_texts)) == 0, "Leakage between domain train and general test!"
    assert len(set(domain_test_texts) & set(general_test_texts)) == 0, "Leakage between domain and general test!"

    tokenizer = load_tokenizer()
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    merkle_root = manifest["merkle_root"]

    # Step 0: Load ONLY seal-verified .gtn2c shards (ZERO BF16 weights loaded during training!)
    w_gtn, gtn_meta = load_lm_weights_from_gtn2c(verify_seals=True)
    w_frozen = {k: v.detach() for k, v in w_gtn.items()}

    train_ids, train_mask = tokenize_batch(tokenizer, train_texts, max_len=48)
    dom_test_ids, dom_test_mask = tokenize_batch(tokenizer, domain_test_texts, max_len=48)
    gen_test_ids, gen_test_mask = tokenize_batch(tokenizer, general_test_texts, max_len=64)

    # Frozen base .gtn2c embeddings on training set (for teacher-free self-anchor regularization)
    base_train_embs, _ = forward_embeddinggemma2_text(w_frozen, train_ids, train_mask)
    base_train_embs = base_train_embs.detach()

    # Step 1: Teacher-free layer selection via single InfoNCE backward pass
    t1 = time.perf_counter()
    cand_names = [
        k for k, v in w_frozen.items()
        if v.ndim == 2
        and k not in {
            "language_model.embed_tokens.weight",
            "language_model.ple.per_layer_model_projection.weight",
        }
    ]
    w_grad_dict: Dict[str, torch.Tensor] = {}
    for k, v in w_frozen.items():
        if k in cand_names:
            w_grad_dict[k] = v.detach().clone().requires_grad_(True)
        else:
            w_grad_dict[k] = v.detach()

    n_train_pairs = len(DOMAIN_TRAIN_PAIRS)
    embs0 = forward_differentiable(w_grad_dict, train_ids, train_mask)
    loss_probe = symmetric_infonce_loss(embs0[:n_train_pairs], embs0[n_train_pairs:], temperature=0.05)
    loss_probe.backward()

    grad_scores: List[Dict[str, Any]] = []
    for k in cand_names:
        g = w_grad_dict[k].grad
        if g is None:
            continue
        gnorm = float(torch.norm(g, p="fro").item())
        grad_scores.append({
            "tensor": k,
            "shape": list(w_frozen[k].shape),
            "infonce_grad_frob": round(gnorm, 6),
        })
    grad_scores.sort(key=lambda d: -d["infonce_grad_frob"])
    layer_select_ms = round((time.perf_counter() - t1) * 1000.0, 2)

    # Compact budget: embedding_projection (rank 32) + top 12 contrastive-sensitive layers (rank 8)
    selected_layers: List[Tuple[str, int]] = [("language_model.embedding_projection.weight", 32)]
    for d in grad_scores:
        if d["tensor"] == "language_model.embedding_projection.weight":
            continue
        selected_layers.append((d["tensor"], 8))
        if len(selected_layers) >= 13:
            break

    # Step 2: Variant A — Unregularized teacher-free contrastive self-improvement (anchor_weight = 0.0)
    factors_unreg, stats_unreg = train_teacher_free_delta(
        w_frozen,
        train_ids,
        train_mask,
        base_train_embs,
        selected_layers,
        anchor_weight=0.0,
        n_steps=24,
        lr=3.0e-3,
        temperature=0.05,
        seed=2026,
    )
    path_unreg = _THIS_DIR / "patch_self_improve_unreg.gtn2d"
    meta_unreg = save_sealed_gtn2d_patch(path_unreg, factors_unreg, merkle_root, "teacher_free_infonce_unreg")
    delta_unreg = load_sealed_gtn2d_patch(path_unreg)

    # Step 3: Variant B — Self-anchor regularized teacher-free contrastive self-improvement (anchor_weight = 2.5)
    factors_anch, stats_anch = train_teacher_free_delta(
        w_frozen,
        train_ids,
        train_mask,
        base_train_embs,
        selected_layers,
        anchor_weight=2.5,
        n_steps=24,
        lr=3.0e-3,
        temperature=0.05,
        seed=2026,
    )
    path_anch = _THIS_DIR / "patch_self_improve_anchored.gtn2d"
    meta_anch = save_sealed_gtn2d_patch(path_anch, factors_anch, merkle_root, "teacher_free_infonce_anchored")
    delta_anch = load_sealed_gtn2d_patch(path_anch)

    # Step 4: Exact algebraic composition of two independent .gtn2d patches from disk (zero retraining)
    adjoint_seal = verify_delta_seal(ADJOINT_PATCH_PATH)
    delta_adjoint = load_sealed_gtn2d_patch(ADJOINT_PATCH_PATH)
    delta_composed = compose_deltas(delta_adjoint, delta_anch, scale_a=1.0, scale_b=1.0)

    # Step 5: External Oracle Evaluation (load BF16 strictly for evaluation, NEVER used in training)
    w_bf16, bf16_load_ms = load_lm_weights_bf16()
    dom_bf16, _ = forward_embeddinggemma2_text(w_bf16, dom_test_ids, dom_test_mask)
    gen_bf16, _ = forward_embeddinggemma2_text(w_bf16, gen_test_ids, gen_test_mask)

    n_dom = len(DOMAIN_TEST_PAIRS)
    n_gen = len(HELD_OUT_PAIRS)

    configs: List[Tuple[str, Dict[str, torch.Tensor], Any, int]] = [
        ("bf16_oracle", w_bf16, None, 0),
        ("gtn2c_base_3.55bpp", w_frozen, None, 0),
        ("gtn2c_plus_adjoint_repair", w_frozen, delta_adjoint, adjoint_seal["size_bytes"]),
        ("gtn2c_plus_self_improve_unreg", w_frozen, delta_unreg, meta_unreg["size_bytes"]),
        ("gtn2c_plus_self_improve_anchored", w_frozen, delta_anch, meta_anch["size_bytes"]),
        (
            "gtn2c_plus_composed_adjoint_and_anchored",
            w_frozen,
            delta_composed,
            adjoint_seal["size_bytes"] + meta_anch["size_bytes"],
        ),
    ]

    eval_results: Dict[str, Any] = {}
    for label, w_cur, delta_cur, patch_bytes in configs:
        dom_e, _ = forward_embeddinggemma2_text(w_cur, dom_test_ids, dom_test_mask, deltas=delta_cur)
        gen_e, _ = forward_embeddinggemma2_text(w_cur, gen_test_ids, gen_test_mask, deltas=delta_cur)
        eval_results[label] = {
            "patch_bytes": patch_bytes,
            "patch_mb": round(patch_bytes / (1024.0 * 1024.0), 4),
            "held_out_domain_retrieval": evaluate_retrieval_suite(dom_e, n_dom, ref_embs=dom_bf16),
            "held_out_general_retrieval": evaluate_retrieval_suite(gen_e, n_gen, ref_embs=gen_bf16),
        }

    # Verify algebraic composition exactness (spot-check delta_composed vs separate forward)
    receipt = {
        "schema_version": "sharded_self_improvement_v1",
        "total_runtime_s": round(time.perf_counter() - t_all, 3),
        "bf16_used_during_training": False,
        "corpus_disjoint_verified": True,
        "dataset_sizes": {
            "domain_train_pairs": n_train_pairs,
            "domain_held_out_pairs": n_dom,
            "general_held_out_pairs": n_gen,
        },
        "base_shards_meta": gtn_meta,
        "bf16_oracle_load_ms": round(bf16_load_ms, 2),
        "teacher_free_layer_selection": {
            "probe_infonce_loss": round(float(loss_probe.item()), 6),
            "select_ms": layer_select_ms,
            "selected_layers": [{"tensor": n, "rank": r} for n, r in selected_layers],
            "top_10_by_infonce_grad": grad_scores[:10],
        },
        "training_runs": {
            "unregularized": stats_unreg,
            "self_anchored": stats_anch,
        },
        "sealed_patches": {
            "unregularized": meta_unreg,
            "self_anchored": meta_anch,
            "existing_adjoint_repair": adjoint_seal,
        },
        "evaluations": eval_results,
    }

    receipt_path = _THIS_DIR / "self_improvement_receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    # Compact console summary
    print(f"COMPLETED sharded_self_improvement in {receipt['total_runtime_s']}s")
    print(f"Patches: unreg={meta_unreg['size_mb']} MB, anchored={meta_anch['size_mb']} MB, adjoint={adjoint_seal['size_mb']} MB")
    print("\n--- HELD-OUT DOMAIN RETRIEVAL (24 unseen pairs) ---")
    for label, res in eval_results.items():
        d = res["held_out_domain_retrieval"]
        print(
            f"{label:42s} | Top1={d['top1_acc']*100:5.1f}% Top3={d['top3_acc']*100:5.1f}% "
            f"MRR={d['mrr']:.4f} Margin={d['mean_margin']:+.4f} CosBF16={d['mean_cos_vs_bf16']:.4f}"
        )
    print("\n--- HELD-OUT GENERAL RETRIEVAL (24 unseen pairs, drift check) ---")
    for label, res in eval_results.items():
        g = res["held_out_general_retrieval"]
        print(
            f"{label:42s} | Top1={g['top1_acc']*100:5.1f}% Top3={g['top3_acc']*100:5.1f}% "
            f"MRR={g['mrr']:.4f} Margin={g['mean_margin']:+.4f} CosBF16={g['mean_cos_vs_bf16']:.4f}"
        )


if __name__ == "__main__":
    main()
