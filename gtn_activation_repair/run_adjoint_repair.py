"""End-to-end adjoint (output-gradient) sensitivity-weighted .gtn2d self-repair for embeddinggemma-2.

Addresses the exact boundary identified in local layerwise repair:
  1. Runs a single backward pass on the 32-sentence calibration set to compute the exact
     first-order output-embedding sensitivity of every linear matrix:
         S_m = | < dL/dW_m,  W_m - W_hat_m > |
     where L = mean(1 - cos(z_hat, z_bf16)) is the final 768-dim embedding cosine loss.
  2. Allocates a single GitHub-safe (<= 5 MB) .gtn2d patch budget to:
       - `language_model.embedding_projection.weight` (rank 64, direct output bottleneck)
       - Top 32 adjoint-sensitive transformer linear matrices (rank 16 each)
  3. Initializes adapters via activation-aware / SVD residuals and refines them end-to-end
     for 25 Adam steps on the 32 calibration sentences ONLY (frozen base .gtn2c weights).
  4. Serializes all learned (A_r, B_r) factors to a single cryptographically sealed <= 5 MB
     `.gtn2d` file (`patch_adjoint_end2end.gtn2d`), decodes it back from disk (verifying
     SHA-256, (I*)^8 ARX seal, and 5-adic guard), and evaluates strictly out-of-sample
     on the disjoint 24-pair (48-sentence) retrieval benchmark.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import torch
import torch.nn.functional as F

from gtn_activation_repair.activation_repair import (
    compute_weight_svd_lowrank,
    load_sealed_gtn2d_patch,
    save_sealed_gtn2d_patch,
)
from gtn_activation_repair.gemma2_text_runner import (
    FULL_ATTN_LAYERS,
    HIDDEN_SIZE,
    MANIFEST_PATH,
    NUM_LAYERS,
    _apply_rope,
    _rmsnorm,
    forward_embeddinggemma2_text,
    load_lm_weights_bf16,
    load_lm_weights_from_gtn2c,
    load_tokenizer,
    tokenize_batch,
)
from gtn_activation_repair.run_activation_repair_campaign import (
    CALIBRATION_TEXTS,
    HELD_OUT_PAIRS,
    evaluate_embeddings,
)

OUT_DIR = Path(__file__).resolve().parent


def forward_differentiable(
    weights: Dict[str, torch.Tensor],
    input_ids: torch.Tensor,
    attention_mask: torch.Tensor,
    adapters: Dict[str, Tuple[torch.Tensor, torch.Tensor]] | None = None,
) -> torch.Tensor:
    """Differentiable 24-layer embeddinggemma-2 text encoder for adjoint sensitivity & LoRA repair."""
    bsz, seq_len = input_ids.shape
    mask_bool = attention_mask > 0.5

    def linear(x: torch.Tensor, name: str) -> torch.Tensor:
        y = F.linear(x, weights[name])
        if adapters is not None and name in adapters:
            a_r, b_r = adapters[name]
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

        scores = torch.matmul(q, k.transpose(-2, -1)) * (1.0 / math.sqrt(float(head_dim)))
        scores = scores + attn_bias
        probs = torch.softmax(scores, dim=-1)
        ctx = torch.matmul(probs, v).transpose(1, 2).contiguous().view(bsz, seq_len, n_heads * head_dim)
        attn_out = linear(ctx, f"{pfx}.self_attn.o_proj.weight")
        attn_out = _rmsnorm(attn_out, weights[f"{pfx}.post_attention_layernorm.weight"])
        h = h + attn_out

        ff_in = _rmsnorm(h, weights[f"{pfx}.pre_feedforward_layernorm.weight"])
        gate = F.gelu(linear(ff_in, f"{pfx}.mlp.gate_proj.weight"), approximate="tanh")
        up = linear(ff_in, f"{pfx}.mlp.up_proj.weight")
        ff_out = linear(gate * up, f"{pfx}.mlp.down_proj.weight")
        ff_out = _rmsnorm(ff_out, weights[f"{pfx}.post_feedforward_layernorm.weight"])
        h = h + ff_out

        ple_gate = F.gelu(linear(h, f"{pfx}.ple_block.per_layer_input_gate.weight"), approximate="tanh")
        ple_out = linear(ple_gate * ple_all[:, :, layer_idx, :], f"{pfx}.ple_block.per_layer_projection.weight")
        ple_out = _rmsnorm(ple_out, weights[f"{pfx}.ple_block.post_per_layer_input_norm.weight"])
        h = h + ple_out

        h = h * weights[f"{pfx}.layer_scalar"]

    h = _rmsnorm(h, weights["language_model.norm.weight"])
    m_exp = attention_mask.unsqueeze(-1)
    pooled = (h * m_exp).sum(dim=1) / m_exp.sum(dim=1).clamp(min=1.0)
    proj = linear(pooled, "language_model.embedding_projection.weight")
    return F.normalize(proj, p=2, dim=-1)


def main() -> None:
    t_all = time.perf_counter()
    torch.manual_seed(2026)

    tokenizer = load_tokenizer()
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    merkle_root = manifest["merkle_root"]

    w_bf16, _ = load_lm_weights_bf16()
    w_gtn, gtn_meta = load_lm_weights_from_gtn2c(verify_seals=True)

    cal_ids, cal_mask = tokenize_batch(tokenizer, CALIBRATION_TEXTS, max_len=48)
    test_texts = [q for q, _ in HELD_OUT_PAIRS] + [d for _, d in HELD_OUT_PAIRS]
    test_ids, test_mask = tokenize_batch(tokenizer, test_texts, max_len=64)

    # Target calibration & held-out embeddings from BF16 ground truth
    cal_bf16, _ = forward_embeddinggemma2_text(w_bf16, cal_ids, cal_mask)
    test_bf16, _ = forward_embeddinggemma2_text(w_bf16, test_ids, test_mask)
    test_base, _ = forward_embeddinggemma2_text(w_gtn, test_ids, test_mask)

    # Step 1: Single adjoint backward pass on calibration set to score every 2D linear matrix
    t0 = time.perf_counter()
    cand_names = [
        k for k, v in w_gtn.items()
        if v.ndim == 2 and k != "language_model.embed_tokens.weight"
    ]
    w_grad_dict: Dict[str, torch.Tensor] = {}
    for k, v in w_gtn.items():
        if k in cand_names:
            w_grad_dict[k] = v.detach().clone().requires_grad_(True)
        else:
            w_grad_dict[k] = v.detach()

    cal_pred = forward_differentiable(w_grad_dict, cal_ids, cal_mask)
    loss0 = (1.0 - (cal_pred * cal_bf16).sum(dim=-1)).mean()
    loss0.backward()

    sensitivities: List[Dict[str, Any]] = []
    for k in cand_names:
        g = w_grad_dict[k].grad
        if g is None:
            continue
        e = (w_bf16[k] - w_gtn[k]).float()
        first_order_gain = abs(float((g * e).sum().item()))
        grad_norm = float(torch.norm(g, p="fro").item())
        sensitivities.append({
            "tensor": k,
            "shape": list(w_gtn[k].shape),
            "adjoint_sensitivity": round(first_order_gain, 6),
            "grad_frob_norm": round(grad_norm, 6),
        })
    sensitivities.sort(key=lambda d: -d["adjoint_sensitivity"])
    adjoint_diag_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    # Select embedding_projection (rank 64) + top 32 other adjoint-sensitive matrices (rank 16)
    selected: List[Tuple[str, int]] = [("language_model.embedding_projection.weight", 64)]
    for d in sensitivities:
        if d["tensor"] == "language_model.embedding_projection.weight":
            continue
        # Skip huge 12288x512 PLE model projection to stay compact under 3.5 MB
        if d["tensor"] == "language_model.ple.per_layer_model_projection.weight":
            continue
        selected.append((d["tensor"], 16))
        if len(selected) >= 33:
            break

    # Step 2: Initialize low-rank adapters (SVD of exact residual) & run 25 end-to-end Adam steps
    t1 = time.perf_counter()
    adapters: Dict[str, Tuple[torch.Tensor, torch.Tensor]] = {}
    params: List[torch.Tensor] = []
    for name, r in selected:
        a_np, b_np = compute_weight_svd_lowrank(w_bf16[name], w_gtn[name], rank=r)
        a_t = torch.from_numpy(a_np).clone().requires_grad_(True)
        b_t = torch.from_numpy(b_np).clone().requires_grad_(True)
        adapters[name] = (a_t, b_t)
        params.extend([a_t, b_t])

    # Freeze base .gtn2c weights
    w_frozen = {k: v.detach() for k, v in w_gtn.items()}
    optimizer = torch.optim.Adam(params, lr=2.5e-3)
    cal_loss_history: List[float] = []

    # Pairwise calibration similarity target so geometry is preserved alongside direct cosine
    cal_sim_bf16 = cal_bf16 @ cal_bf16.T

    n_opt_steps = 25
    for step in range(n_opt_steps):
        optimizer.zero_grad()
        pred = forward_differentiable(w_frozen, cal_ids, cal_mask, adapters=adapters)
        cos_loss = (1.0 - (pred * cal_bf16).sum(dim=-1)).mean()
        sim_pred = pred @ pred.T
        sim_loss = F.mse_loss(sim_pred, cal_sim_bf16)
        loss = cos_loss + 0.5 * sim_loss
        loss.backward()
        torch.nn.utils.clip_grad_norm_(params, max_norm=1.0)
        optimizer.step()
        cal_loss_history.append(round(float(cos_loss.item()), 6))

    opt_ms = round((time.perf_counter() - t1) * 1000.0, 2)

    # Step 3: Serialize learned adapters to sealed <= 5 MB .gtn2d patch & decode back from disk
    final_factors = {
        name: (a_t.detach().cpu().numpy().astype(np.float32), b_t.detach().cpu().numpy().astype(np.float32))
        for name, (a_t, b_t) in adapters.items()
    }
    patch_path = OUT_DIR / "patch_adjoint_end2end.gtn2d"
    patch_meta = save_sealed_gtn2d_patch(patch_path, final_factors, merkle_root, "adjoint_end2end")
    deltas_from_disk = load_sealed_gtn2d_patch(patch_path)

    # Step 4: Strictly held-out evaluation on 48 unseen sentences (24 query-doc pairs)
    test_repaired, _ = forward_embeddinggemma2_text(w_gtn, test_ids, test_mask, deltas=deltas_from_disk)
    n_pairs = len(HELD_OUT_PAIRS)
    res_base = evaluate_embeddings(test_bf16, test_base, n_pairs)
    res_adj = evaluate_embeddings(test_bf16, test_repaired, n_pairs)

    receipt = {
        "schema": "vl.gtn-adjoint-end2end-repair.v1",
        "total_elapsed_seconds": round(time.perf_counter() - t_all, 3),
        "adjoint_diag_ms": adjoint_diag_ms,
        "end2end_opt_steps": n_opt_steps,
        "end2end_opt_ms": opt_ms,
        "cal_cos_loss_start": cal_loss_history[0],
        "cal_cos_loss_end": cal_loss_history[-1],
        "top_10_adjoint_sensitive_layers": sensitivities[:10],
        "patch": patch_meta,
        "held_out_evaluation": {
            "sharded_gtn_v2_base": res_base,
            "sharded_gtn_v2_plus_adjoint_end2end_gtn2d": res_adj,
        },
    }
    (OUT_DIR / "adjoint_repair_receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    assert patch_meta["under_5mb_limit"] is True
    assert res_adj["mean_embedding_cosine_vs_bf16"] > res_base["mean_embedding_cosine_vs_bf16"]
    assert res_adj["pairwise_sim_pearson_r"] > res_base["pairwise_sim_pearson_r"]

    print(f"ADJOINT END-TO-END SELF-REPAIR PASSED in {receipt['total_elapsed_seconds']}s")
    print(f"Patch: {patch_meta['filename']} | {patch_meta['size_bytes']:,} B ({patch_meta['size_mb']} MB, {patch_meta['num_repaired_tensors']} tensors)")
    print(f"Calibration cos loss: {cal_loss_history[0]:.6f} -> {cal_loss_history[-1]:.6f} ({n_opt_steps} steps in {opt_ms}ms)")
    print("\n=== STRICTLY HELD-OUT 24-PAIR (48-SENTENCE) COMPARISON ===")
    for k, v in receipt["held_out_evaluation"].items():
        print(
            f"  {k:44s} | cos={v['mean_embedding_cosine_vs_bf16']:.6f} (min={v['min_embedding_cosine_vs_bf16']:.6f}) "
            f"| L2={v['mean_l2_drift_vs_bf16']:.6f} | sim_r={v['pairwise_sim_pearson_r']:.6f} "
            f"| Top1={v['retrieval_top1_acc']*100:5.1f}% | MRR={v['retrieval_mrr']:.4f}"
        )


if __name__ == "__main__":
    main()
