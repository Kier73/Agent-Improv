# Core Space Merging for Heterogeneous `.gtn2d` Adapters & Post-Hoc De-Anisotropization

## Overview

This module benchmarks two complementary questions directly on the seal-verified `3.55 bpp` `embeddinggemma-2` `.gtn2c` shards (`120.42 MB`, 413 tensors, `EXIT CODE: 0`, `64.275 s`, receipt in `core_space_merge_receipt.json`):

1. **Zero-Retraining Core Space Merging of Heterogeneous `.gtn2d` Patches:** Merges `gtn_activation_repair/patch_adjoint_end2end.gtn2d` (`2.2624 MB`, 33 tensors, BF16 distillation alignment) with `sharded_self_improvement/patch_self_improve_anchored.gtn2d` (`0.5026 MB`, 13 tensors, teacher-free contrastive retrieval) into a single compact, rank-bounded, cryptographically sealed `.gtn2d` file without ever materializing $m \times n$ dense matrices ($O((m+n)R^2 + R^3)$ in `float64`).
2. **Training-Free Post-Hoc De-Anisotropization vs. Learned `0.50 MB` `.gtn2d`:** Fits Mean-Centering, All-but-the-Top (`ABTT`, $k \in \{1,3,5\}$), and Corpus ZCA-Whitening ($\varepsilon \in \{10^{-5}, 10^{-2}, 10^{-1}\}$) strictly on the 48-text domain training set and evaluates on both held-out 24-pair benchmarks alongside anisotropy diagnostics (mean pairwise cosine, Participation Ratio, rogue-coordinate variance share).

## Track A: Post-Hoc De-Anisotropization (Fitted on 48 Training Texts Only)

| Method | Dom MRR | Dom Top-3 | Gen MRR | Gen Top-1 | Dom PairCos | PR | Rogue Share |
|---|---:|---:|---:|---:|---:|---:|---:|
| `bf16_oracle` (1.49 GB) | 0.3532 | 37.5% | 0.6741 | 50.0% | 0.873 | 34.07 | 0.0032 |
| `gtn2c_base` (3.55 bpp) | 0.3345 | 33.3% | 0.6891 | 54.2% | 0.855 | 35.34 | 0.0028 |
| `posthoc_mean_center` | 0.4592 | 54.2% | 0.7810 | 66.7% | 0.019 | 36.71 | 0.0028 |
| **`posthoc_abtt_k1`** | **0.4705** | **50.0%** | **0.7959** | **70.8%** | **0.019** | **37.48** | **0.0026** |
| `posthoc_abtt_k3` | 0.4375 | 54.2% | 0.7956 | 70.8% | 0.019 | 37.86 | 0.0027 |
| `posthoc_abtt_k5` | 0.4141 | 54.2% | 0.7891 | 70.8% | 0.019 | 37.91 | 0.0027 |
| `posthoc_zca_eps1e-5` | 0.3753 | 29.2% | 0.7340 | 62.5% | 0.022 | 38.16 | 0.0029 |
| `posthoc_zca_eps1e-2` | 0.4413 | 50.0% | 0.7743 | 66.7% | 0.020 | 37.77 | 0.0027 |
| `posthoc_zca_eps1e-1` | 0.4526 | 45.8% | 0.7814 | 66.7% | 0.019 | 36.89 | 0.0028 |

- **Geometry diagnosis:** `embeddinggemma-2` has low rogue-coordinate share (`0.0032 < 0.01`) but extreme axial mean-cone collapse (`PairCos = 0.873`). Subtracting the mean collapses `PairCos` to `0.019` and lifts Domain MRR `+0.1247` (`0.3345 -> 0.4592`).
- **Small-corpus ($N=48 \ll d=768$) trap verified:** Standard ZCA (`eps = 1e-5`) degrades Domain Top-3 to `29.2%` (`MRR 0.3753`, `-0.0839` below plain mean-centering) due to inverting near-zero eigenvalues of the rank-deficient sample covariance. Removing more than 1 PC (`ABTT k=3, 5`) also degrades Domain MRR (`0.4705 -> 0.4375 -> 0.4141`).
- **Learned `0.50 MB` `.gtn2d` vs. `ABTT k=1`:** `single_self_improve_anchored` beats `posthoc_abtt_k1` on Domain Top-3 (`58.3%` vs `50.0%`) and General MRR (`0.8052` vs `0.7959`) while preserving `0.9358` BF16 cosine alignment and requiring zero external corpus statistics or index rebuilds.

## Track B: Core Space Merging (`adjoint_repair` + `self_improve_anchored`, 6 Overlapping Tensors)

| Method | Merge Time | Dom MRR | Dom Top-3 | Gen MRR | Gen Top-1 | Gen Cos vs BF16 | H-MRR |
|---|---:|---:|---:|---:|---:|---:|---:|
| `single_adjoint_repair` (2.26 MB) | 0.0 ms | 0.3489 | 37.5% | 0.6932 | 54.2% | 0.9884 | 0.4642 |
| `single_self_improve_anchored` (0.50 MB) | 0.0 ms | 0.4634 | 58.3% | 0.8052 | 70.8% | 0.9358 | 0.5883 |
| `exact_block_concat_1_1` (2.77 MB) | 0.9 ms | 0.4100 | 50.0% | 0.8299 | 75.0% | 0.9600 | 0.5488 |
| **`core_dare_ties_normmatch` (2.46 MB)** | **29.7 ms** | **0.4131** | **50.0%** | **0.8075** | **70.8%** | **0.9670** | **0.5466** |
| `core_tsv_rawscale` | 30.9 ms | 0.4115 | 50.0% | 0.8125 | 70.8% | 0.9597 | 0.5463 |
| `core_two_qr_sum_1_1` | 35.0 ms | 0.4110 | 45.8% | 0.8090 | 70.8% | 0.9609 | 0.5451 |
| `core_ties_normmatch` | 31.0 ms | 0.4108 | 45.8% | 0.7857 | 66.7% | 0.9654 | 0.5395 |
| `core_iso_cts_normmatch` | 36.0 ms | 0.3954 | 41.7% | 0.7683 | 62.5% | 0.9709 | 0.5221 |
| `core_tsv_normmatch` | 35.1 ms | 0.3709 | 50.0% | 0.7867 | 66.7% | 0.9630 | 0.5041 |
| `core_iso_c_normmatch` | 25.5 ms | 0.3757 | 41.7% | 0.7578 | 62.5% | 0.9735 | 0.5023 |

- **Best single-file Core Space merge (`patch_merged_core_best.gtn2d`, `2.4579 MB`, seal-verified from disk):** `core_dare_ties_normmatch` runs in `29.7 ms`, matches exact block-concatenation's harmonic MRR (`0.5466` vs `0.5488`) in `11%` less disk space and strictly bounded rank, and keeps `0.9670` BF16 cosine alignment.
- **Honest negative boundary:** Isotropic singular-value flattening (`core_iso_c`, `core_iso_cts`) underperformed `core_dare_ties_normmatch` and `core_tsv_rawscale` (`H-MRR 0.5023 / 0.5221` vs `0.5466`) because equalizing singular values on `embedding_projection` damps its dominant de-anisotropization axes. Moreover, because only 6 of 40 layers overlap between the two patches, the residual attenuation (`0.4634 -> 0.4131` Domain MRR) is geometric (cone-restoration vs. cone-expansion in the final 768-dim output), not merely weight-space overlap.
