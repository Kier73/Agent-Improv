# Teacher-Free Contrastive Self-Improvement and Composable `.gtn2d` Delta Algebra

## Overview

This module tests whether the `3.55 bpp` sharded `embeddinggemma-2` text encoder (`30` seal-verified `.gtn2c` chunks, `120.42 MB`, `413` tensors) can autonomously improve its downstream retrieval performance **without ever accessing the 1.49 GB BF16 weights during training**, while storing all learned updates as compact (`< 1 MB`), cryptographically sealed `.gtn2d` delta files that compose algebraically with existing repair patches.

All numbers below come from a single cold-start execution (`python -m sharded_self_improvement.run_self_improvement_campaign`, exit code `0`, total runtime `231.038 s`) recorded in `self_improvement_receipt.json`. Ground-truth BF16 weights (`model.safetensors`) were loaded only in Step 5 strictly as an external evaluation oracle (`bf16_used_during_training: false`).

## Experimental Protocol

1. **Zero-Leakage Disjoint Splits:**
   - **Domain Training Set:** 24 technical query-document pairs (48 texts across SAT/proof certification, tensor/spectral methods, neural compression, and systems verification).
   - **Held-Out Domain Test Set:** 24 strictly disjoint technical pairs (48 unseen texts) with close same-cluster distractors.
   - **Held-Out General Test Set:** 24 untouched general-domain pairs (`HELD_OUT_PAIRS` from `gtn_activation_repair`) used to measure cross-domain drift vs. preservation.
2. **Teacher-Free Layer Selection:** One forward+backward pass of symmetric InfoNCE ($\tau = 0.05$) on the frozen `.gtn2c` shards ranks all 2D linear matrices by $\|\nabla_W \mathcal{L}_{\text{InfoNCE}}\|_F$ (`5.49 s`). Budget: `language_model.embedding_projection.weight` (rank 32) plus the top 12 contrastive-sensitive transformer matrices (rank 8 each).
   - The highest-gradient matrix overall was `language_model.layers.23.ple_block.per_layer_input_gate.weight` (`5.4476`), followed by `layers.23.mlp.down_proj.weight` (`2.5752`) and `layers.23.self_attn.o_proj.weight` (`2.4676`); 4 of the top 6 matrices were `ple_block.per_layer_input_gate.weight` (layers 23, 1, 16, 6).
3. **Two Teacher-Free Training Variants (24 Adam steps, zero-init LoRA):**
   - **Unregularized (`patch_self_improve_unreg.gtn2d`, `522,368 B` / `0.4982 MB`):** Pure symmetric InfoNCE (`anchor_weight = 0.0`).
   - **Self-Anchored (`patch_self_improve_anchored.gtn2d`, `526,976 B` / `0.5026 MB`):** Symmetric InfoNCE plus cosine anchor regularization toward the frozen `.gtn2c` base embeddings (`anchor_weight = 2.5`, zero BF16 needed).
4. **Exact Algebraic Delta Composition (Zero Retraining):**
   - Stacks `gtn_activation_repair/patch_adjoint_end2end.gtn2d` (`2.2624 MB`) and `patch_self_improve_anchored.gtn2d` (`0.5026 MB`) directly from disk via exact block concatenation $[A_1, A_2][B_1; B_2]$ (`2.7650 MB` combined).

## Results

### Benchmark 1: Held-Out Domain Retrieval (24 Unseen Hard-Negative Pairs)

| Configuration | Patch Size | Top-1 | Top-3 | MRR | Pos Cos | Hardest Neg Cos | Margin | Cos vs BF16 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `bf16_oracle` (1.49 GB) | 0.00 MB | 20.8% | 37.5% | 0.3532 | 0.8872 | 0.9073 | -0.0202 | 1.0000 |
| `gtn2c_base_3.55bpp` | 0.00 MB | 20.8% | 33.3% | 0.3345 | 0.8672 | 0.8913 | -0.0241 | 0.9748 |
| `+ adjoint_repair` | 2.26 MB | 20.8% | 37.5% | 0.3489 | 0.8966 | 0.9116 | -0.0150 | 0.9881 |
| `+ self_improve_unreg` | 0.50 MB | 25.0% | 58.3% | 0.4557 | 0.2518 | 0.3183 | -0.0665 | 0.2838 |
| **`+ self_improve_anchored`** | **0.50 MB** | **25.0%** | **58.3%** | **0.4634** | **0.7399** | **0.7611** | **-0.0212** | **0.9257** |
| `+ composed (adjoint + anchored)` | 2.77 MB | 20.8% | 50.0% | 0.4100 | 0.7977 | 0.8177 | -0.0200 | 0.9541 |

### Benchmark 2: Held-Out General Retrieval (24 Untouched Unseen Pairs)

| Configuration | Patch Size | Top-1 | Top-3 | MRR | Pos Cos | Hardest Neg Cos | Margin | Cos vs BF16 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `bf16_oracle` (1.49 GB) | 0.00 MB | 50.0% | 79.2% | 0.6741 | 0.8901 | 0.8867 | +0.0034 | 1.0000 |
| `gtn2c_base_3.55bpp` | 0.00 MB | 54.2% | 83.3% | 0.6891 | 0.8769 | 0.8759 | +0.0009 | 0.9779 |
| `+ adjoint_repair` | 2.26 MB | 54.2% | 79.2% | 0.6932 | 0.9046 | 0.8993 | +0.0052 | 0.9884 |
| `+ self_improve_unreg` | 0.50 MB | 54.2% | 83.3% | 0.7109 | 0.3517 | 0.3177 | +0.0340 | 0.4261 |
| `+ self_improve_anchored` | 0.50 MB | 70.8% | 87.5% | 0.8052 | 0.7717 | 0.7500 | +0.0217 | 0.9358 |
| **`+ composed (adjoint + anchored)`** | **2.77 MB** | **75.0%** | **87.5%** | **0.8299** | **0.8251** | **0.8058** | **+0.0193** | **0.9600** |

## Findings and Honest Boundaries

1. **Teacher-Free `.gtn2d` Beats Full BF16 via De-Anisotropization:** Base BF16 embeddings sit in a narrow anisotropy cone (`mean_pos_cos ~ 0.89`, `mean_hardest_neg_cos ~ 0.89–0.91`). A `0.50 MB` self-anchored `.gtn2d` delta trained purely from frozen `.gtn2c` shards expanded the angular separation (`hardest_neg_cos` dropped from `0.9073 -> 0.7611` domain and `0.8867 -> 0.7500` general), surpassing the 1.49 GB BF16 oracle on held-out domain retrieval (`MRR 0.3532 -> 0.4634`, `Top-3 37.5% -> 58.3%`) and unexpectedly boosting untouched general retrieval (`Top-1 50.0% -> 70.8%`, `MRR 0.6741 -> 0.8052`).
2. **Failure Mode of Unregularized InfoNCE:** Removing the self-anchor term (`anchor_weight = 0.0`) caused severe representational rotation away from BF16 (`Cos vs BF16` collapsed to `0.2838` domain and `0.4261` general; similarity-matrix Pearson $r$ dropped to `0.3386` / `0.2805`) and underperformed the self-anchored variant on both benchmarks.
3. **Composition Trade-Off:** Exact algebraic stacking of `patch_adjoint_end2end.gtn2d` + `patch_self_improve_anchored.gtn2d` (`2.77 MB` total, zero retraining) yielded the strongest general-domain retrieval overall (`Top-1 75.0%`, `MRR 0.8299`, `Cos vs BF16 0.9600`), while partially attenuating the domain-specific MRR gain (`0.4634 -> 0.4100`) because the adjoint repair patch pulls vectors back toward BF16's tighter cone. Both patches still outperformed BF16 on both benchmarks.
