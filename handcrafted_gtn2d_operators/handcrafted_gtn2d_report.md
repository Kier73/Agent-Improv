# Module 14: Direct Hand-Coded Analytical `.gtn2d` Operators (Zero Backprop) & Calibrated OOD Routing

**Cold-start verification:** `python -m handcrafted_gtn2d_operators.run_handcrafted_and_routing_campaign` (`EXIT CODE: 0`, `157.635 s`, zero BF16 weights used for authoring, merging, or routing).  
**Receipt:** `handcrafted_gtn2d_operators/handcrafted_gtn2d_receipt.json` (`schema_version: handcrafted_gtn2d_operators_v1`).

## 1. Objective

1. **Direct Analytical `.gtn2d` Authoring (Zero Backpropagation):** Construct cryptographically sealed `.gtn2d` binary delta files (`magic = GTN2D`, 64-byte aligned, Q16.16 zlib low-rank factors, 5-adic guard, `(I*)^8` ARX seal, SHA-256 footer) directly from closed-form linear algebra on `language_model.embedding_projection.weight` (`[768, 512]`) — with zero gradient descent, zero autograd, and zero optimizer loops.
2. **Router & OOD Calibration Fix (Module 13 Follow-Up):** Measure whether de-anisotropized embeddings and closed-form Ridge-LDA / Mahalanobis routing fix Module 13's `62.5%` 4-way accuracy and inverted OOD detection (`AUROC = 0.4289`).

## 2. Experiment A: Hand-Coded Analytical `.gtn2d` Operators vs. Gradient-Trained `.gtn2d` & 1.49 GB BF16

Every authored `.gtn2d` file was independently inspected at the raw-byte level (`aligned_64b = true`, `seal_ok = true`), reloaded strictly from disk, and executed through the full 24-layer `embeddinggemma-2` `.gtn2c` runtime across all 5 disjoint benchmarks (24-way each) and the unified 120-way global pooled retrieval index (240 unseen sentences).

| Configuration | File Size | Author Time | Dom A | Dom B | Dom C | Dom D | General | 5-Bench H-MRR | Pool-120 MRR | Pool-120 T1 / T3 | BF16 Cos |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `bf16_oracle_1.49GB` | `1.49 GB` | — | 0.3532 | 0.6252 | 0.5863 | 0.5476 | 0.6741 | 0.5293 | 0.4123 | 27.5% / 50.0% | 1.0000 |
| `gtn2c_base_3.55bpp` | `0.00 KB` | — | 0.3345 | 0.5680 | 0.5991 | 0.5643 | 0.6891 | 0.5185 | 0.3727 | 25.0% / 40.8% | 0.9763 |
| `static_t4_core_0.84MB` (backprop) | `864.3 KB` | ~9 min | 0.4217 | **0.8059** | 0.6302 | 0.6244 | 0.7896 | 0.6198 | 0.5274 | 40.8% / 58.3% | **0.8763** |
| `hand_zero_data_weight_iso_k4` | `14.0 KB` | `121.9 ms` | 0.3097 | 0.5988 | 0.6398 | 0.5998 | 0.6991 | 0.5230 | 0.4022 | 28.3% / 43.3% | 0.9063 |
| **`hand_unlabeled_abtt_k1`** | **`4.0 KB`** | **`71.8 ms`** | 0.4556 | 0.6699 | 0.6763 | **0.7549** | 0.8019 | 0.6462 | 0.5263 | 39.2% / 60.0% | 0.3353 |
| **`hand_unlabeled_abtt_k2`** | **`7.4 KB`** | **`61.1 ms`** | 0.4759 | 0.7128 | 0.6810 | 0.7340 | 0.8024 | **0.6595** | 0.5085 | 35.8% / **61.7%** | 0.3315 |
| `hand_unlabeled_abtt_k4` | `14.2 KB` | `47.9 ms` | **0.4911** | 0.6514 | **0.6936** | 0.6866 | 0.7954 | 0.6471 | 0.4920 | 35.8% / 56.7% | 0.3239 |
| `hand_unlabeled_spectral_eq_r16` | `48.6 KB` | `65.6 ms` | 0.4628 | 0.6883 | 0.6760 | 0.7306 | 0.8020 | 0.6486 | 0.5223 | 39.2% / 59.2% | 0.3347 |
| `hand_closedform_contrastive_r16` | `56.2 KB` | `243.1 ms` | 0.2831 | 0.4795 | 0.4918 | 0.4898 | 0.6231 | 0.4426 | 0.3192 | 23.3% / 34.2% | 0.9332 |
| `hand_closedform_contrastive_r32` | `111.3 KB` | `417.6 ms` | 0.3539 | 0.4974 | 0.4787 | 0.5700 | 0.7056 | 0.4952 | 0.3534 | 25.0% / 36.7% | 0.9041 |
| **`composed_core_plus_hand_abtt_k1`** | `868.0 KB` | **`8.9 ms`** | 0.4694 | 0.7442 | 0.6542 | 0.6398 | **0.8136** | 0.6414 | **0.5484** | **42.5%** / 60.8% | 0.2715 |

## 3. Experiment B: Router Accuracy (192 Unseen Domain Texts) & OOD AUROC (192 ID vs. 48 OOD General)

| Router Configuration | 4-Way Acc (192) | Dom A / B / C / D | OOD AUROC | Notes |
| --- | ---: | --- | ---: | --- |
| `proto_on_gtn2c_base` (Module 13 baseline) | `62.5%` | `81.3 / 41.7 / 64.6 / 62.5%` | `0.4289` (max_p) | Inverted (`ID 0.656 < OOD 0.701`) |
| `proto_on_hand_abtt_k1` | `62.0%` | `79.2 / 41.7 / 64.6 / 62.5%` | `0.4188` (max_p) | Still inverted (`ID 0.652 < OOD 0.704`) |
| `proto_on_static_t4_core` | `63.5%` | `91.7 / 33.3 / 64.6 / 64.6%` | `0.5372` (max_p) | Ordering fixed (`ID 0.785 > OOD 0.757`) |
| `lda_mahal_on_hand_abtt_k1` (`15.0 KB`) | `63.5%` | `66.7 / 47.9 / 66.7 / 72.9%` | `0.4936` (mahal) | Near-chance OOD |
| **`lda_mahal_on_static_t4_core` (`15.0 KB`)** | **`68.8%`** | `93.8 / 41.7 / 64.6 / 75.0%` | **`0.5813`** (mahal) | `+6.3 pts` acc, `+0.152` OOD AUROC |

## 4. Key Scientific Findings & Honest Boundaries

1. **A `4.0 KB` (`4,096 B`) hand-coded rank-1 `.gtn2d` operator beats both 1.49 GB BF16 and 9-minute backprop training on 5-Bench H-MRR.** By baking the exact orthogonal cone projection $\Delta W = -u_1 (u_1^\top W)$ directly into `embedding_projection.weight` in `71.8 ms` with zero pair labels and zero backpropagation, `hand_unlabeled_abtt_k1.gtn2d` reaches `H5 = 0.6462` and `Pool-120 MRR = 0.5263` (`+27.7%` relative over 1.49 GB BF16 `0.4123`). Extending to rank 2 (`hand_unlabeled_abtt_k2.gtn2d`, `7.38 KB`, `61.1 ms`) sets a new all-time 5-Bench H-MRR high of **`0.6595`** (`Mean = 0.6812`).
2. **Algebraic stacking of `4.0 KB` hand-coded rank-1 onto `0.84 MB` Core-Space merge sets a new 120-Way Global Pool record.** `composed_core_plus_hand_abtt_k1.gtn2d` (`868.0 KB`, `8.9 ms` two-QR composition) reaches **`Pool-120 MRR = 0.5484`** (`Top-1 = 42.5%`, `Top-3 = 60.8%`, `+33.0%` relative MRR over 1.49 GB BF16) and `H5 = 0.6414`.
3. **Honest Trade-Off — BF16 Index Compatibility (`0.335` vs `0.876` cosine).** Nulling $u_1$ (`alpha = 1.0`) makes embeddings orthogonal to the BF16 axial cone (`BF16 Cos = 0.3353` / `0.2715`), so it is optimal for fresh/re-indexed retrieval, whereas `static_t4_core_0.84MB` (`BF16 Cos = 0.8763`) remains necessary when querying against a legacy pre-indexed BF16 vector store.
4. **Honest Negative Boundaries:**
   - **Zero-data weight-only SVD (`hand_zero_data_weight_iso_k4`):** `H5 = 0.5230`, confirming the anisotropy cone originates in upstream 24-layer activations `H`, not in `W`'s singular spectrum alone.
   - **Closed-form unconstrained ridge-contrastive (`hand_closedform_contrastive_r16/r32`):** Overfits `N=192` samples in `768 x 512` space (`H5 = 0.4426 / 0.4952`), showing why low-DoF geometric operators (`1–2` directions) generalize far better than high-DoF closed-form linear regression on small corpora.
   - **Train-vs-test Mahalanobis shift:** Calibrating the Mahalanobis OOD gate on in-sample training distances caused test gates to saturate to `0.0` (`moe_lda_mahal_gated_hybrid` fell back identically to `static_t4_core_0.84MB`); production OOD thresholds require held-out validation or leave-one-out calibration.
