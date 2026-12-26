# Activation-Aware & End-to-End Adjoint `.gtn2d` Self-Repair on 24-Layer Sharded `embeddinggemma-2`

## Overview

This report records two cold-start verified experiments inside `Agent Improv/gtn_activation_repair/` running the full **24-layer `embeddinggemma-2` bidirectional text encoder** directly from **30 cryptographically seal-verified `<= 5 MB` `.gtn2c` shards** (`120.42 MB` total, 413 `language_model.*` tensors, verified with SHA-256, `(I*)^8` ARX involution seal, and 5-adic valuation guard):

1. **Local Layerwise Repair (`run_activation_repair_campaign.py`, `32.4 s`, `EXIT CODE: 0`):** Compares naive weight-space SVD (`1.6044 MB`) vs. activation-covariance-weighted repair (`0.6287 MB`) on 16 matrices at rank 16.
2. **End-to-End Adjoint Self-Repair (`run_adjoint_repair.py`, `68.084 s`, `EXIT CODE: 0`):** Uses a single backward pass on the 32-sentence calibration set to rank all 242 linear matrices by exact first-order output-embedding sensitivity $|\langle \partial \mathcal{L} / \partial W_m, W_m - \hat{W}_m \rangle|$, allocates `rank = 64` to `embedding_projection.weight` + `rank = 16` to the top 32 adjoint-sensitive layers, refines them for 25 Adam steps on the 32 calibration sentences ONLY, and seals the result into `patch_adjoint_end2end.gtn2d` (`2.2624 MB`).

Calibration (32 sentences) and held-out evaluation (24 query-document pairs = 48 unseen sentences across 6 domains) are 100% disjoint. Every `.gtn2d` patch is written to disk, cryptographically seal-verified, and decoded back from disk prior to evaluation.

---

## Held-Out 24-Pair (48-Sentence) Comparison

| Configuration | Patch Size (`.gtn2d`) | Mean Cos vs BF16 | Min Cos vs BF16 | Mean L2 Drift | 48x48 Sim Pearson $r$ | Top-1 Acc | MRR@24 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `bf16_ground_truth` (`1.49 GB`) | — | 1.000000 | 1.000000 | 0.000000 | 1.000000 | 50.0% | 0.6741 |
| `sharded_gtn_v2_base` (`3.55 bpp`, 30 `.gtn2c`) | 0 B | 0.977942 | 0.969380 | 0.209328 | 0.941344 | 54.2% | 0.6891 |
| `+ weight_svd_gtn2d` (16 tensors, r=16) | 1.6044 MB | 0.978932 | 0.970339 | 0.204533 | 0.941115 | 54.2% | 0.6845 |
| `+ activation_repair_gtn2d` (16 tensors, r=16) | 0.6287 MB | 0.978690 | 0.970961 | 0.205748 | **0.945231** | 50.0% | 0.6619 |
| **`+ adjoint_end2end_gtn2d` (33 tensors, r=64/16)** | **2.2624 MB** | **0.988392** | **0.980770** | **0.151154** | 0.943731 | **54.2%** | **0.6932** |

---

## Key Findings & Honest Boundaries

1. **47.4% Cosine-Error Reduction Out-of-Sample from a Single `2.26 MB` `.gtn2d` Chunk:** End-to-end adjoint self-repair reduced held-out cosine error (`1 - cos`) from `0.022058` to `0.011608` (**-47.4%**), raised worst-case min cosine from `0.969380` to `0.980770`, cut mean L2 drift by **27.8%** (`0.209328 -> 0.151154`), improved 48x48 pairwise similarity correlation (`0.941344 -> 0.943731`), and raised held-out MRR@24 (`0.6891 -> 0.6932`).
2. **Architectural Inversion (PLE Projections Dominate Local Drift):** On calibration activations, 8 of the top 10 highest-drift local matrices were `512 x 512` `ple_block.per_layer_projection.weight` layers (`act_frob_err = 534–782`) rather than `2048 x 512` MLPs (`act_frob_err = 35–74`), explaining why local activation-aware repair beat naive weight-SVD in similarity-matrix correlation (`0.9452` vs `0.9411`) at **2.55x smaller byte size** (`0.63 MB` vs `1.60 MB`).
3. **Honest Boundaries:**
   - Calibration cosine loss dropped `19.9x` (`0.017760 -> 0.000894`) while held-out cosine error dropped `1.9x` (`0.022058 -> 0.011608`), showing expected finite-sample calibration gap from using only 32 calibration sentences. Expanding calibration to 256–512 diverse sentences would narrow that gap further without increasing `.gtn2d` patch size.
   - `embed_tokens.weight` (`262,144 x 512`) remains frozen in `.gtn2c` chunks, accounting for part of the remaining `0.0116` held-out cosine floor.
