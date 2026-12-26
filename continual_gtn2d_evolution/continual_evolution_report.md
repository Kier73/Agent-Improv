# Continual Multi-Domain Teacher-Free `.gtn2d` Evolution & Core Space Merging

## Overview

This module tests **autonomous continual self-improvement** on the frozen `3.55 bpp` `embeddinggemma-2` `.gtn2c` shards (`120.42 MB`, 413 tensors) with **zero BF16 weights used during training** (`python -m continual_gtn2d_evolution.run_continual_evolution`, `EXIT CODE: 0`, `166.673 s`, receipt in `continual_evolution_receipt.json`).

Two completely disjoint specialized domains are adapted independently from the same frozen `.gtn2c` shards:
- **Domain A (`patch_self_improve_anchored.gtn2d`, `0.5026 MB`):** SAT/proof certification, tensor/spectral methods, neural quantization, systems verification.
- **Domain B (`patch_domain_b_anchored.gtn2d`, `0.4857 MB`):** Molecular biology/pharmacology, condensed matter/thermodynamics, quantitative finance, distributed databases.

Both deltas are then merged with **zero retraining** in `float64` Core Space into a single sealed `0.7291 MB` `.gtn2d` patch (`patch_continual_ab_merged.gtn2d`) and evaluated across **72 strictly held-out query-document pairs (144 unseen sentences)** spanning Domain A (24), Domain B (24), and untouched General Retrieval (24).

## Architectural Discovery: Domain-Invariant Bottleneck Selection

Single-pass teacher-free InfoNCE gradient selection (`embedding_projection` rank 32 + top 12 layers rank 8) independently selected **12 out of 14 identical transformer matrices** across two completely unrelated technical domains (SAT/systems vs. biology/physics/finance/databases).

## 3-Benchmark Held-Out Results (72 Unseen Pairs / 144 Unseen Sentences)

| Configuration | Patch Size | Dom A MRR (T3) | Dom B MRR (T3) | Gen MRR (T1) | 3-Bench H-MRR |
|---|---:|---:|---:|---:|---:|
| `bf16_oracle` (1.49 GB) | 0.00 MB | 0.3532 (37.5%) | 0.6252 (66.7%) | 0.6741 (50.0%) | 0.5073 |
| `gtn2c_base_3.55bpp` | 0.00 MB | 0.3345 (33.3%) | 0.5680 (62.5%) | 0.6891 (54.2%) | 0.4838 |
| `single_domain_a_anchored` | 0.50 MB | 0.4634 (58.3%) | 0.6692 (79.2%) | **0.8052 (70.8%)** | 0.6130 |
| `single_domain_b_anchored` | 0.49 MB | 0.3697 (45.8%) | 0.7244 (75.0%) | 0.7334 (62.5%) | 0.5506 |
| `exact_block_concat_AB` | 0.99 MB | 0.4627 (58.3%) | 0.7556 (91.7%) | 0.7390 (58.3%) | 0.6201 |
| `exact_block_concat_avg_0.7_0.7` | 0.99 MB | 0.4784 (62.5%) | 0.7675 (91.7%) | 0.7577 (62.5%) | 0.6365 |
| **`core_two_qr_avg_0.7_0.7`** | **0.73 MB** | **0.4947 (62.5%)** | **0.7667 (91.7%)** | **0.7577 (62.5%)** | **0.6458** |
| `core_tsv_rawscale_AB` | ~0.73 MB | 0.4846 (54.2%) | **0.7737 (91.7%)** | 0.7387 (58.3%) | 0.6370 |
| `core_iso_cts_AB` | ~0.73 MB | 0.4650 (45.8%) | 0.7656 (91.7%) | 0.7584 (62.5%) | 0.6282 |
| `core_dare_ties_AB` | ~0.73 MB | 0.4318 (58.3%) | 0.7301 (91.7%) | 0.7812 (66.7%) | 0.6042 |

## Findings & Honest Boundaries

1. **Super-Additive Positive Transfer (Zero Retraining, Zero BF16):** Unlike merging opposing objectives (`adjoint_repair` vs. `self_improve_anchored` in `core_space_delta_merging`), merging two compatible self-anchored contrastive deltas via `core_two_qr_avg_0.7_0.7` (`patch_continual_ab_merged.gtn2d`, **`0.7291 MB`** sealed on disk) **outperformed both individual domain specialists on their own held-out test sets**:
   - Domain A MRR rose `0.4634 -> 0.4947` (`+0.1415` / `+25.0 pp` Top-3 over the 1.49 GB BF16 oracle).
   - Domain B MRR rose `0.7244 -> 0.7667` (`+0.1415` / `+25.0 pp` Top-3 over BF16; `91.7%` Top-3).
   - 3-Benchmark Harmonic MRR reached **`0.6458`** (`+27.3%` relative over BF16 `0.5073`).
2. **Rank Truncation Acted as Denoising:** `core_two_qr_avg_0.7_0.7` (`r_proj=48, r_layer=12`, `0.73 MB`) beat exact full-rank block concatenation `exact_block_concat_avg_0.7_0.7` (`H3-MRR 0.6458` vs `0.6365`, Domain A `0.4947` vs `0.4784`) while shrinking patch size by `26%`.
3. **Honest Trade-Off on General Retrieval:** On the untouched General benchmark, the merged `0.73 MB` patch (`MRR 0.7577`, `Top-1 62.5%`) still strongly beat BF16 (`0.6741`, `50.0%`) and base `.gtn2c` (`0.6891`, `54.2%`), though it sat below `single_domain_a_anchored` alone (`0.8052`, `70.8%`) because Domain B's standalone general score was lower (`0.7334`).
