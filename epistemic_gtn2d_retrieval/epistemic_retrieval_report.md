# Module 15: Epistemic `.gtn2d` Retrieval — Partial Cone-Damping Pareto, Refusal Gating, Coarse-to-Fine Active Attention & TEMP Receipts

**Cold-start verification:** `python -m epistemic_gtn2d_retrieval.run_epistemic_retrieval_campaign` (`EXIT CODE: 0`, `112.913 s`, zero BF16 weights used for authoring, gating, or reranking).  
**Receipts:** `epistemic_gtn2d_retrieval/epistemic_retrieval_receipt.json` & `epistemic_gtn2d_retrieval/epistemic_observations.jsonl` (`120/120` hash-chain verified).

## 1. Synthesis Across E-CPU, R-CPU, FileVisor, Structural Vision & TEMP

Module 15 operationalizes four architectural primitives across the `embeddinggemma-2` `.gtn2c` shards (120 unseen pairs / 240 sentences, 5 disjoint benchmarks + 120-way global pooled index):

1. **Partial Cone-Damping Lenses ($\alpha \in [0, 1]$):** `4.0 KB` rank-1 hand-coded `.gtn2d` operators ($\Delta W(\alpha) = -\alpha u_1 (u_1^\top W)$) mapping the exact trade-off between retrieval discrimination and legacy BF16-index compatibility.
2. **R-CPU-Style Refusal Gating:** Selective prediction metrics (`AURC`, `E-AURC`, `AUGRC`, `SelPrec@Cov`) and strict 5-fold out-of-fold (OOF) quantile threshold calibration across 5 confidence scorers (`top1_cos`, `margin`, `z_score`, `neg_entropy`, `csls_margin`).
3. **Structural-Vision Coarse-to-Fine Active Attention Loop:** Run the `4.0 KB` rank-1 coarse lens on all 120 queries; escalate only OOF-refused ambiguous queries to the `868 KB` `composed_core_plus_hand_abtt_k1` lens; plus zero-training token-level SMART MaxSim reranking over the top-15 shortlist from already-computed penultimate token states `H [B, T, 512]`.
4. **TEMP-Style Source-Bound Epistemic Receipts:** Hash-chained JSONL audit log separating `raw_observation`, `equalized_lens_projection`, `refusal_gate`, and `active_escalation`.

## 2. Experiment 1: Partial Cone-Damping Pareto Curve (`4.0 KB` Rank-1 `.gtn2d`)

| $\alpha$ | 5-Bench H-MRR | Pool-120 MRR | Pool-120 Top-1 | Legacy BF16 Cos | Mean Off-Diag Cos (Anisotropy) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| `0.00` (base) | 0.5185 | 0.3727 | 25.0% | 0.9763 | 0.8495 |
| `0.25` | 0.5253 | 0.3860 | 26.7% | 0.9650 | 0.7613 |
| `0.50` | 0.5585 | 0.4325 | 30.8% | 0.9193 | 0.5888 |
| **`0.65` (legacy sweet spot)** | **0.5764** | **0.4690** | **34.2%** | **0.8470** | **0.4153** |
| `0.75` | 0.6062 | 0.4919 | 35.8% | 0.7602 | 0.2688 |
| `0.85` | 0.6459 | 0.5167 | 38.3% | 0.6274 | 0.1207 |
| **`0.92` (H5 peak)** | **0.6476** | 0.5238 | 39.2% | 0.5032 | 0.0419 |
| `1.00` (full R2) | 0.6462 | **0.5263** | **39.2%** | 0.3353 | 0.0063 |

**Finding:** Because legacy cosine degrades quadratically ($O(\alpha^2)$) while anisotropy drops steeply, **`alpha = 0.65`** cuts pairwise anisotropy in half (`0.8495 -> 0.4153`) and beats 1.49 GB BF16 (`0.4123`) by `+13.8%` relative on Pool-120 MRR (`0.4690`) while holding legacy BF16 cosine at **`0.8470`**.

## 3. Experiment 2: R-CPU Refusal Gate Selective Prediction (120-Way Pool)

| Lens | Confidence Scorer | AURC $\downarrow$ | E-AURC $\downarrow$ | AUGRC $\downarrow$ | SelPrec @50 / 70 / 80% | OOF-65 Admitted Prec (Refused Err) |
| --- | --- | ---: | ---: | ---: | :---: | :---: |
| `hand_abtt_k1` (`4 KB`) | `top1_cos` | 0.4597 | 0.2160 | 0.2567 | 55.0 / 50.0 / 43.8% | 51.3% (83.3%) |
| `hand_abtt_k1` (`4 KB`) | `margin` | 0.4764 | 0.2327 | 0.2621 | 51.7 / 46.4 / 41.7% | 46.8% (75.6%) |
| `hand_abtt_k1` (`4 KB`) | **`z_score`** | **0.4392** | **0.1954** | **0.2481** | **55.0 / 50.0 / 47.9%** | 50.0% (81.0%) |
| `hand_abtt_k1` (`4 KB`) | `csls_margin` | 0.4661 | 0.2224 | 0.2554 | 55.0 / 47.6 / 45.8% | 49.4% (79.1%) |
| `composed_core+abtt` (`868 KB`) | **`z_score`** | **0.4260** | **0.2123** | **0.2416** | **55.0 / 51.2 / 49.0%** | 52.0% (73.3%) |
| `composed_core+abtt` (`868 KB`) | `csls_margin` | 0.4269 | 0.2132 | 0.2482 | 55.0 / 50.0 / 46.9% | 51.3% (73.8%) |

- Zero-training **CSLS (`k=10`) hubness rescoring** lifts `composed_core_plus_abtt_k1` Pool-120 MRR from `0.5484 -> 0.5551` with zero extra forward passes.
- Within-query **`z_score`** achieves the lowest `AURC` and `AUGRC` on both lenses, lifting Top-1 precision from `39.2%` (full coverage) to `55.0%` at 50% coverage while isolating an `81.0%` error rate in the OOF-refused slice.

## 4. Experiment 3: Coarse-to-Fine Active Attention Cascade & Zero-Training Token-Level MaxSim

### Stage 1 (`4 KB`) $\to$ Stage 2 (`868 KB`) OOF Margin Escalation

| Escalation Rate | Queries Escalated | Effective Passes | Pool-120 MRR | Pool-120 Top-1 | Pool-120 Top-3 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| `0.0%` (Stage 1 only) | `0 / 120` | `1.00x` | 0.5263 | 39.2% | 60.0% |
| `20.0%` | `24 / 120` | `1.20x` | 0.5339 | 41.7% | 59.2% |
| **`34.2%` (sweet spot)** | **`41 / 120`** | **`1.34x`** | **0.5395** | **42.5%** | **60.0%** |
| `48.3%` | `58 / 120` | `1.48x` | 0.5383 | 42.5% | 59.2% |
| `100.0%` (Stage 2 all) | `120 / 120` | `2.00x` | 0.5484 | 42.5% | 60.8% |

Escalating only `34.2%` of queries (`41/120`) recovers **100% of Stage 2's Top-1 accuracy (`42.5%`)** while saving **65.8% of Stage-2 forward passes**.

### Zero-Training Token-Level Late Interaction (SMART MaxSim, Top-15 Shortlist, Zero Extra Encoder Passes)

| Scoring Method | Pool-120 MRR | Pool-120 Top-1 | Pool-120 Top-3 |
| --- | ---: | ---: | ---: |
| `pure_maxsim_raw_tokens` (negative control) | 0.5079 | 34.2% | 60.8% |
| `pure_maxsim_r2_tokens` (negative control) | 0.5039 | 35.0% | 60.8% |
| `hybrid_abtt1_4KB + 0.3 * maxsim_r2` (zero backprop!) | **0.5418** | **41.7%** | **61.7%** |
| **`hybrid_stage2_868KB + 0.3 * maxsim_r2`** | **0.5672** | **44.2%** | **63.3%** |

- **Honest negative confirmation:** Pure zero-training MaxSim alone (`0.5039–0.5079`) degrades retrieval compared to mean-pooled cosine (`0.5263`).
- **Additive hybrid breakthrough:** Combining `s_single + 0.3 * s_late_r2` (reusing already-computed penultimate token states `H [B, T, 512]` at `801.18 MFLOPs` total across 120 queries, i.e., `6.68 MFLOPs/query`) lifts the `4.0 KB` zero-backprop operator to `0.5418` MRR (`41.7%` Top-1) and pushes `composed_core_plus_abtt_k1` to a **new all-time 120-way global record: `MRR = 0.5672`, `Top-1 = 44.2%`, `Top-3 = 63.3%`** (`+37.6%` relative MRR and `+16.7` pts Top-1 over 1.49 GB BF16 `0.4123` / `27.5%`).

## 5. Experiment 4: TEMP-Style Hash-Chained Epistemic Receipts

`epistemic_observations.jsonl` records all `120` unseen queries with independent read-back hash-chain verification (`120/120` verified, terminal SHA-256 `38cf7e0cd16836c7c6b093ca67017e713b8cb69e13ac26cbed7f59a7d741f138`): `79` queries admitted at Stage 1 (`4 KB`), `41` refused at Stage 1 and escalated to Stage 2 (`868 KB`), with `26/41` (`63.4%`) changing Top-1 on escalation.
