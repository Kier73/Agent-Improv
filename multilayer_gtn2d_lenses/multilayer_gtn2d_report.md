# Module 16: Intermediate-Layer `.gtn2d` Lenses, Unified Epistemic Cascade & LODO Unanswerable-Query Refusal

Cold-start execution: `python -m multilayer_gtn2d_lenses.run_multilayer_and_ood_campaign` (`EXIT CODE: 0`, `123.959 s`, zero BF16 weights used for authoring or gating; 30/30 `.gtn2c` shards seal-verified, `120.42 MB`, `413` tensors decoded in `10.69 s`).

Receipt: [`multilayer_gtn2d_receipt.json`](multilayer_gtn2d_receipt.json)

---

## 1. Intermediate-Layer Analytical `.gtn2d` Equalization (Layers 18–23 `o_proj` & `down_proj`)

Tests whether analytical rank-1 cone damping applied *inside* transformer blocks (layers 18–23 `o_proj` and `down_proj`, `60.25–65.69 KB`) improves retrieval or triggers downstream RMSNorm gain amplification $g = 1 / \sqrt{1 - \alpha(2 - \alpha)\rho^2}$ (where empirical layer cone concentration is $\bar{\rho} = 0.9463$, $\rho_{\max} = 0.9941$).

| Operator | Size | $\alpha$ | Pred. RMSNorm Gain (Mean / Max) | 5-Bench H-MRR | Pool-120 MRR | Pool-120 Top-1 | Legacy BF16 Cos |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `gtn2c_base_3.55bpp` (ref) | 0 KB | 0.00 | 1.000x / 1.000x | 0.5185 | 0.3727 | 25.0% | 0.9763 |
| `inter_l18_23_a010` | 60.25 KB | 0.10 | 1.104x / 1.110x | 0.5154 | 0.3603 | 23.3% | 0.9747 |
| `inter_l18_23_a025` | 62.38 KB | 0.25 | 1.307x / 1.330x | 0.5070 | 0.3583 | 22.5% | 0.9674 |
| `inter_l18_23_a050` | 64.12 KB | 0.50 | 1.865x / 1.983x | 0.4753 | 0.3749 | 26.7% | 0.9375 |
| `inter_l18_23_a100` | 65.69 KB | 1.00 | **5.870x / 13.027x** | **0.4095** | **0.2365** | **14.2%** | **0.6659** |
| `inter_l18_23_a015_plus_final_abtt1` | 65.19 KB | 0.15 | 1.165x / 1.175x | 0.6327 | 0.5150 | 39.2% | 0.3302 |
| `hand_unlabeled_abtt_k1` (final-only ref) | **4.00 KB** | 1.00 | N/A (post-norm) | **0.6462** | **0.5263** | **39.2%** | 0.3353 |

**Verified negative boundary:** Intermediate-layer cone removal monotonically degrades 5-Bench H-MRR as $\alpha$ increases (`0.5185 -> 0.5154 -> 0.5070 -> 0.4753 -> 0.4095`) and collapses Pool-120 retrieval at $\alpha = 1.0$ (`0.2365`, Top-1 `14.2%`) exactly where predicted RMSNorm gain explodes (`5.87x` mean, `13.03x` max). Even mild intermediate damping (`a=0.15`) paired with final-layer ABTT (`0.6327` H5, `0.5150` Pool-120) underperforms the `4.0 KB` final-layer-only operator (`0.6462` H5, `0.5263` Pool-120). Analytical cone equalization belongs strictly after the final norm on the readout head.

---

## 2. Unified Epistemic Cascade (`z_score` Gate + `CSLS k=10` + `SMART hybrid MaxSim`)

Combines Stage-1 (`4.0 KB` `hand_abtt_k1` + `CSLS k=10` + `SMART hybrid MaxSim`) and Stage-2 (`868.0 KB` `composed_core_plus_abtt_k1` + `CSLS k=10` + `SMART hybrid MaxSim`) gated by Stage-1 `z_score` across 120-way global pooled retrieval.

| Target Esc | Realized Esc | Effective Passes | Pool-120 MRR | Pool-120 Top-1 | Pool-120 Top-3 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.0% | 0.0% | 1.000x | 0.5430 | 41.7% | 60.8% |
| 25.0% | **26.7%** | **1.267x** | **0.5562** | **43.3%** | **62.5%** |
| 35.0% | 35.0% | 1.350x | 0.5556 | 43.3% | 62.5% |
| 50.0% | **50.8%** | **1.508x** | **0.5579** | **43.3%** | **62.5%** |
| 100.0% | 100.0% | 2.000x | 0.5563 | 42.5% | 64.2% |

**Findings:**
- Escalating just **26.7% of queries (`1.267x` effective passes)** matches full `2.000x` Stage-2 MRR (`0.5562` vs `0.5563`) while *exceeding* full Stage-2 Top-1 (`43.3%` vs `42.5%`).
- Escalating **50.8% (`1.508x` passes)** peaks at `Pool-120 MRR 0.5579` (`Top-1 43.3%`), outperforming unconditional Stage-2 because high-confidence Stage-1 matches are preserved without Stage-2 perturbation.
- **Honest trade-off vs. Module 15:** Adding `CSLS k=10` on top of `SMART hybrid MaxSim` improves Stage-1 (`0.5418 -> 0.5430`) and Stage-2 Top-3 (`63.3% -> 64.2%`), but slightly dampens Stage-2 MRR compared to Module 15's pure `stage2 + 0.3 * maxsim_r2` (`0.5672`, `Top-1 44.2%`).

---

## 3. 5-Fold Leave-One-Domain-Out (LODO) Unanswerable-Query Refusal (`480` Answerable vs `120` Unanswerable)

For each of the 5 disjoint domains (`24` queries each), all documents from that domain are removed from the corpus (`96` remaining documents) so its `24` queries become **truly unanswerable**, while the `96` queries from the remaining 4 domains stay **answerable** (pooled across all 5 folds: `480` answerable vs `120` unanswerable evaluations).

| Model / Operator | `top1_cos` | `margin` | `z_score` | `neg_entropy` | **`csls_top1`** | `dual_z_csls` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `gtn2c_base_3.55bpp` | 0.5768 | 0.5417 | 0.5941 | 0.5987 | **0.6493** | 0.6405 |
| `hand_abtt_k1_4KB` | **0.6754** | 0.5658 | 0.6228 | 0.6623 | 0.6724 | 0.6495 |
| `composed_core_plus_abtt_k1_868KB` | 0.6763 | 0.5716 | 0.6083 | 0.6374 | **0.6836** | 0.6514 |

**Metric-regime inversion discovered:**
- In **closed-world selective prediction** (Module 15, where every query has a true match in the index), relative **z-score** was the strongest gate (`AURC = 0.4260`).
- In **open-world unanswerable-query refusal** (LODO, where the true domain is absent from the index), relative gates (`margin` `0.5417–0.5716`, `z_score` `0.5941–0.6228`) degrade sharply because an unanswerable query can still form a sharp local peak near a spurious hub.
- Absolute hubness-corrected similarity **`csls_top1`** is the strongest open-world refusal signal (`0.6493` base -> `0.6724` `4 KB` ABTT -> **`0.6836`** `868 KB` composed), and `4.0 KB` cone removal alone lifts raw `top1_cos` unanswerable AUROC by **`+9.86` points** (`0.5768 -> 0.6754`).
- Consequently, a complete epistemic refusal controller requires **two orthogonal gates**: `csls_top1` (open-world domain/answerability coverage) paired with `z_score` (closed-world disambiguation/escalation).
