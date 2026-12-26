"""Cold-start end-to-end campaign: Activation-Aware .gtn2d Self-Repair for Sharded embeddinggemma-2.

Evaluates 4 real 24-layer embeddinggemma-2 configurations on a strictly held-out
24-pair (48-sentence) multi-domain semantic retrieval benchmark:
  1. bf16_ground_truth:        full 1.49 GB BF16 safetensors
  2. sharded_gtn_v2_base:      <= 5 MB .gtn2c shards (3.55 bpp, 0 repair)
  3. weight_svd_patch_gtn2d:   equal-budget <= 2 MB naive weight-space SVD .gtn2d patch
  4. activation_repair_gtn2d:  equal-budget <= 2 MB activation-aware covariance-weighted .gtn2d patch

Calibration (32 sentences) and held-out test (48 sentences = 24 query-document pairs)
are 100% disjoint. Both .gtn2d patches are serialized to disk, cryptographically seal-verified,
and decoded back from disk before evaluation.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import torch

from gtn_activation_repair.activation_repair import (
    compute_activation_aware_lowrank,
    compute_weight_svd_lowrank,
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

OUT_DIR = Path(__file__).resolve().parent

# 32 calibration sentences (strictly disjoint from the held-out retrieval benchmark)
CALIBRATION_TEXTS: List[str] = [
    "Matrix multiplication on modern GPUs relies on tiled shared memory access patterns.",
    "Photosynthesis converts solar photons into chemical energy stored in glucose molecules.",
    "Central banks adjust short-term interest rates to stabilize inflation expectations.",
    "Graph coloring algorithms assign labels to vertices so adjacent nodes never match.",
    "Plate tectonics explains continental drift, volcanic arcs, and deep ocean trenches.",
    "Compilers translate high-level source code into optimized machine instructions.",
    "Mitochondria generate adenosine triphosphate through oxidative phosphorylation.",
    "Bayesian inference updates prior probability distributions using observed evidence.",
    "Superconductors expel magnetic flux below their critical transition temperature.",
    "Distributed consensus protocols tolerate node crashes and network partitions.",
    "Enzymes accelerate biochemical reactions by lowering the activation energy barrier.",
    "Fourier transforms decompose time-domain waveforms into orthogonal frequency components.",
    "Supply chain disruptions increase lead times and raise inventory holding costs.",
    "Cryptographic hash functions map arbitrary byte streams to fixed-length digests.",
    "Ocean currents redistribute thermal energy from equatorial regions toward the poles.",
    "Linear programming maximizes objective functions subject to inequality constraints.",
    "CRISPR-Cas9 enables targeted editing of genomic DNA sequences in living cells.",
    "Error-correcting codes add structured redundancy to recover corrupted transmissions.",
    "Stellar nucleosynthesis forges heavy elements inside massive collapsing stars.",
    "Dynamic programming solves overlapping subproblems by caching intermediate states.",
    "Antibiotic resistance evolves rapidly when bacterial populations face selective pressure.",
    "Spectral clustering partitions graphs using eigenvectors of the normalized Laplacian.",
    "Monetary policy transmission operates through credit channels and asset valuations.",
    "Garbage collectors reclaim unreachable heap memory automatically at runtime.",
    "Atmospheric greenhouse gases trap outgoing infrared radiation near the surface.",
    "Singular value decomposition factorizes any real matrix into orthogonal bases.",
    "Neural attention mechanisms compute weighted sums over contextual value vectors.",
    "Vaccines train adaptive immune cells to recognize specific pathogen antigens.",
    "Convex optimization guarantees that every local minimum is also globally optimal.",
    "Satellite navigation calculates receiver position from synchronized atomic clock signals.",
    "Operating system kernels isolate process address spaces using virtual memory tables.",
    "Catalytic converters reduce nitrogen oxides and carbon monoxide in vehicle exhaust.",
]

# 24 strictly held-out (query, matching_document) pairs across 6 distinct domains
HELD_OUT_PAIRS: List[Tuple[str, str]] = [
    # Domain 1: SAT & Combinatorics
    ("How does Cube-and-Conquer prove unsatisfiability in parallel?",
     "Cube-and-Conquer partitions a Boolean formula into disjoint assumption cubes and refutes each subproblem with CDCL solvers."),
    ("What is an LRAT proof certificate for a SAT solver?",
     "LRAT logs clause additions with explicit antecedent clause identifiers so lightweight checkers verify unsatisfiability in linear time."),
    ("How do symmetry breaking predicates reduce Ramsey search?",
     "Orbit-leader constraints eliminate isomorphic graph colorings while preserving equisatisfiability of the original Ramsey encoding."),
    ("Why do Van der Waerden numbers grow rapidly?",
     "Preventing monochromatic arithmetic progressions of length k forces dense combinatorial constraints across integer intervals."),
    # Domain 2: Physics & Astronomy
    ("What causes gravitational lensing around galaxy clusters?",
     "Massive clusters curve spacetime according to general relativity, bending light from background galaxies into distorted arcs."),
    ("How does nuclear fusion power main-sequence stars?",
     "Extreme core pressure fuses hydrogen nuclei into helium, releasing binding energy that balances inward gravitational collapse."),
    ("Why does quantum tunneling allow alpha decay?",
     "An alpha particle has a nonzero wavefunction amplitude across the Coulomb barrier, enabling escape without classical energy."),
    ("What distinguishes a Bose-Einstein condensate from ordinary gas?",
     "Near absolute zero, bosonic atoms collapse into the lowest quantum state and behave as a single coherent matter wave."),
    # Domain 3: Molecular Biology & Medicine
    ("How does mRNA translation synthesize proteins at ribosomes?",
     "Transfer RNA anticodons pair sequentially with messenger RNA codons, linking amino acids into a growing polypeptide chain."),
    ("What role does the myelin sheath play in neurons?",
     "Insulating myelin layers around axons accelerate action potential conduction via saltatory jumping between nodes of Ranvier."),
    ("How do monoclonal antibodies target specific tumor markers?",
     "Engineered identical immunoglobulins bind a single epitope on cancer cell surfaces, flagging them for immune destruction."),
    ("Why do telomeres shorten during somatic cell division?",
     "Standard DNA polymerases cannot fully replicate linear chromosome ends without telomerase, gradually eroding protective caps."),
    # Domain 4: Systems & Low-Level Engineering
    ("How does a branch predictor reduce CPU pipeline stalls?",
     "Hardware history tables speculate on conditional jump outcomes so instruction fetch continues without waiting for resolution."),
    ("What advantage does WebAssembly with zero host imports provide?",
     "A zero-import WASM module executes pure deterministic computation inside a sandbox with no filesystem or network side effects."),
    ("Why do B-trees outperform hash tables for database range queries?",
     "B-trees maintain keys in sorted disk-aligned pages, allowing sequential scans across contiguous key intervals."),
    ("How does write-ahead logging ensure crash recovery?",
     "Modifications are appended sequentially to durable log records before data pages flush, enabling exact redo and undo replay."),
    # Domain 5: Economics & Finance
    ("What is the difference between fiscal and monetary stimulus?",
     "Fiscal stimulus alters government spending and taxation, whereas monetary stimulus adjusts interest rates and reserve liquidity."),
    ("Why do bond prices fall when market interest rates rise?",
     "Existing fixed-coupon bonds become less attractive than newly issued higher-yielding debt, discounting their secondary price."),
    ("How does comparative advantage justify international trade?",
     "Countries increase total output by specializing in goods with lower opportunity cost and trading for other products."),
    ("What causes moral hazard in insurance markets?",
     "Once protected against financial loss, insured parties may take greater risks than they would if bearing full exposure."),
    # Domain 6: History & Law
    ("How did the printing press reshape early modern Europe?",
     "Movable metal type lowered book costs dramatically, accelerating scientific publishing, literacy, and religious reform."),
    ("What legal principle did Magna Carta establish in 1215?",
     "The charter bound the English monarch to follow established law and laid early foundations for due process and habeas corpus."),
    ("Why was the Silk Road vital for Eurasian civilizations?",
     "Overland caravan networks linked East Asia and the Mediterranean, exchanging silk, spices, papermaking, and astronomy."),
    ("How did maritime chronometers solve the longitude problem?",
     "Accurate sea-going clocks compared local solar noon against a reference meridian, letting navigators compute east-west position."),
]


def evaluate_embeddings(
    emb_ref: torch.Tensor,
    emb_hat: torch.Tensor,
    n_pairs: int,
) -> Dict[str, Any]:
    """Compute held-out cosine fidelity, L2 drift, similarity-matrix correlation, and retrieval metrics."""
    # emb_ref, emb_hat: [2 * n_pairs, 768], first n_pairs are queries, next n_pairs are docs
    cos_per_text = (emb_ref * emb_hat).sum(dim=-1)
    l2_per_text = torch.norm(emb_ref - emb_hat, p=2, dim=-1)

    # Full 48x48 pairwise similarity matrix Pearson correlation vs BF16
    sim_ref = (emb_ref @ emb_ref.T).cpu().numpy().ravel()
    sim_hat = (emb_hat @ emb_hat.T).cpu().numpy().ravel()
    sim_corr = float(np.corrcoef(sim_ref, sim_hat)[0, 1])
    sim_mae = float(np.mean(np.abs(sim_ref - sim_hat)))

    # 24-query x 24-doc retrieval Top-1 accuracy and MRR@24
    q_hat = emb_hat[:n_pairs]
    d_hat = emb_hat[n_pairs:]
    qd = (q_hat @ d_hat.T).cpu().numpy()  # [24, 24]
    top1 = 0
    mrr = 0.0
    diag_margin_sum = 0.0
    for i in range(n_pairs):
        row = qd[i]
        order = np.argsort(-row)
        rank = int(np.where(order == i)[0][0]) + 1
        if rank == 1:
            top1 += 1
        mrr += 1.0 / float(rank)
        pos_sim = float(row[i])
        neg_max = float(np.max(np.delete(row, i)))
        diag_margin_sum += (pos_sim - neg_max)

    return {
        "mean_embedding_cosine_vs_bf16": round(float(cos_per_text.mean().item()), 6),
        "min_embedding_cosine_vs_bf16": round(float(cos_per_text.min().item()), 6),
        "mean_l2_drift_vs_bf16": round(float(l2_per_text.mean().item()), 6),
        "pairwise_sim_pearson_r": round(sim_corr, 6),
        "pairwise_sim_mae": round(sim_mae, 6),
        "retrieval_top1_acc": round(top1 / float(n_pairs), 4),
        "retrieval_mrr": round(mrr / float(n_pairs), 4),
        "mean_pos_neg_margin": round(diag_margin_sum / float(n_pairs), 5),
    }


def main() -> None:
    t_all = time.perf_counter()
    tokenizer = load_tokenizer()
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    merkle_root = manifest["merkle_root"]

    # 1. Load BF16 ground truth and <= 5 MB .gtn2c sharded weights
    w_bf16, bf16_load_ms = load_lm_weights_bf16()
    w_gtn, gtn_meta = load_lm_weights_from_gtn2c(verify_seals=True)

    # Tokenize disjoint calibration & held-out test sets
    cal_ids, cal_mask = tokenize_batch(tokenizer, CALIBRATION_TEXTS, max_len=48)
    test_texts = [q for q, _ in HELD_OUT_PAIRS] + [d for _, d in HELD_OUT_PAIRS]
    test_ids, test_mask = tokenize_batch(tokenizer, test_texts, max_len=64)

    # 2. Forward passes on calibration set to capture input activations for every 2D linear layer
    t0 = time.perf_counter()
    _cal_bf16, _ = forward_embeddinggemma2_text(w_bf16, cal_ids, cal_mask, capture_activations=False)
    cal_emb_gtn, cal_acts = forward_embeddinggemma2_text(w_gtn, cal_ids, cal_mask, capture_activations=True)
    cal_capture_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    # 3. Diagnose every captured 2D linear matrix: both weight RMSE and output activation drift
    diagnostics: List[Dict[str, Any]] = []
    for name, x_act in cal_acts.items():
        if name not in w_bf16 or w_bf16[name].ndim != 2:
            continue
        e_mat = (w_bf16[name] - w_gtn[name]).float()
        w_frob = float(torch.norm(e_mat, p="fro").item())
        w_rel = w_frob / max(float(torch.norm(w_bf16[name], p="fro").item()), 1e-12)
        # Actual output activation error || E X^T ||_F / || W X^T ||_F
        y_err = torch.matmul(x_act, e_mat.T)
        y_ref = torch.matmul(x_act, w_bf16[name].T)
        act_err_frob = float(torch.norm(y_err, p="fro").item())
        act_rel = act_err_frob / max(float(torch.norm(y_ref, p="fro").item()), 1e-12)
        diagnostics.append({
            "tensor": name,
            "shape": list(w_bf16[name].shape),
            "weight_frob_err": round(w_frob, 5),
            "weight_rel_err": round(w_rel, 5),
            "act_frob_err": round(act_err_frob, 5),
            "act_rel_err": round(act_rel, 5),
        })

    # Fixed equal patch budget: repair top K=16 linear matrices at rank r=16 (~1.2–1.6 MB total .gtn2d!)
    TOP_K = 16
    REPAIR_RANK = 16

    # Strategy A: Naive Weight-Space SVD on top-K highest weight-error matrices
    by_weight = sorted(diagnostics, key=lambda d: -d["weight_frob_err"])[:TOP_K]
    t0 = time.perf_counter()
    weight_svd_factors: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    for d in by_weight:
        tname = d["tensor"]
        weight_svd_factors[tname] = compute_weight_svd_lowrank(w_bf16[tname], w_gtn[tname], rank=REPAIR_RANK)
    weight_svd_compute_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    weight_patch_path = OUT_DIR / "patch_weight_svd_r16.gtn2d"
    weight_patch_meta = save_sealed_gtn2d_patch(weight_patch_path, weight_svd_factors, merkle_root, "weight_svd")

    # Strategy B: Activation-Aware Covariance-Weighted Self-Repair on top-K highest activation-drift matrices
    by_act = sorted(diagnostics, key=lambda d: -d["act_frob_err"])[:TOP_K]
    t0 = time.perf_counter()
    act_repair_factors: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    for d in by_act:
        tname = d["tensor"]
        act_repair_factors[tname] = compute_activation_aware_lowrank(
            w_bf16[tname], w_gtn[tname], cal_acts[tname], rank=REPAIR_RANK, damp_rel=1e-3,
        )
    act_repair_compute_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    act_patch_path = OUT_DIR / "patch_activation_repair_r16.gtn2d"
    act_patch_meta = save_sealed_gtn2d_patch(act_patch_path, act_repair_factors, merkle_root, "activation_repair")

    # Decode BOTH patches back from disk (verifying cryptographic seals + Q16.16 round-trip)
    deltas_weight_disk = load_sealed_gtn2d_patch(weight_patch_path)
    deltas_act_disk = load_sealed_gtn2d_patch(act_patch_path)

    # 4. Evaluate all 4 models on the strictly held-out 48-sentence (24-pair) retrieval benchmark
    emb_bf16, _ = forward_embeddinggemma2_text(w_bf16, test_ids, test_mask)
    emb_base, _ = forward_embeddinggemma2_text(w_gtn, test_ids, test_mask)
    emb_wsvd, _ = forward_embeddinggemma2_text(w_gtn, test_ids, test_mask, deltas=deltas_weight_disk)
    emb_actr, _ = forward_embeddinggemma2_text(w_gtn, test_ids, test_mask, deltas=deltas_act_disk)

    n_pairs = len(HELD_OUT_PAIRS)
    res_bf16 = evaluate_embeddings(emb_bf16, emb_bf16, n_pairs)
    res_base = evaluate_embeddings(emb_bf16, emb_base, n_pairs)
    res_wsvd = evaluate_embeddings(emb_bf16, emb_wsvd, n_pairs)
    res_actr = evaluate_embeddings(emb_bf16, emb_actr, n_pairs)

    receipt = {
        "schema": "vl.gtn-activation-repair.v1",
        "total_elapsed_seconds": round(time.perf_counter() - t_all, 3),
        "model_architecture": "embeddinggemma-2 (24-layer bidirectional text encoder, d=512, out=768)",
        "bf16_load_ms": round(bf16_load_ms, 2),
        "gtn2c_shard_load": gtn_meta,
        "calibration_sentences": len(CALIBRATION_TEXTS),
        "held_out_query_doc_pairs": n_pairs,
        "held_out_sentences": len(test_texts),
        "calibration_capture_ms": cal_capture_ms,
        "repair_config": {"top_k_matrices": TOP_K, "rank": REPAIR_RANK},
        "top_10_activation_drift_layers": by_act[:10],
        "top_10_weight_error_layers": by_weight[:10],
        "patches": {
            "weight_svd_gtn2d": {**weight_patch_meta, "compute_ms": weight_svd_compute_ms},
            "activation_repair_gtn2d": {**act_patch_meta, "compute_ms": act_repair_compute_ms},
        },
        "held_out_evaluation": {
            "bf16_ground_truth": res_bf16,
            "sharded_gtn_v2_base": res_base,
            "sharded_gtn_v2_plus_weight_svd_gtn2d": res_wsvd,
            "sharded_gtn_v2_plus_activation_repair_gtn2d": res_actr,
        },
    }

    receipt_path = OUT_DIR / "activation_repair_receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    # Strict reproducibility & safety assertions
    assert gtn_meta["lm_chunks_loaded"] == gtn_meta["lm_chunks_seal_verified"]
    assert weight_patch_meta["under_5mb_limit"] is True
    assert act_patch_meta["under_5mb_limit"] is True

    print(f"ALL ACTIVATION-REPAIR ASSERTIONS PASSED in {receipt['total_elapsed_seconds']}s\n")
    print(f"Decoded {gtn_meta['lm_tensors_decoded']} LM tensors from {gtn_meta['lm_chunks_loaded']} seal-verified .gtn2c shards ({gtn_meta['lm_total_chunk_bytes']/1e6:.2f} MB) in {gtn_meta['decode_ms']}ms")
    print(f"Weight-SVD patch:        {weight_patch_meta['size_bytes']:,} B ({weight_patch_meta['size_mb']} MB, {weight_patch_meta['num_repaired_tensors']} tensors)")
    print(f"Activation-Repair patch: {act_patch_meta['size_bytes']:,} B ({act_patch_meta['size_mb']} MB, {act_patch_meta['num_repaired_tensors']} tensors)\n")

    print("=== HELD-OUT 24-PAIR (48-SENTENCE) EVALUATION ===")
    for k, v in receipt["held_out_evaluation"].items():
        print(
            f"  {k:44s} | cos={v['mean_embedding_cosine_vs_bf16']:.6f} (min={v['min_embedding_cosine_vs_bf16']:.6f}) "
            f"| L2={v['mean_l2_drift_vs_bf16']:.6f} | sim_r={v['pairwise_sim_pearson_r']:.6f} "
            f"| Top1={v['retrieval_top1_acc']*100:5.1f}% | MRR={v['retrieval_mrr']:.4f}"
        )


if __name__ == "__main__":
    main()
