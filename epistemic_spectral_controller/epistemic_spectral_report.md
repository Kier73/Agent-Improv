# Module 17: OAS-Shrunk Spectral Readout `.gtn2d`, Zero-Training Open-World Refusal & 3-Way Epistemic Controller

Cold-start execution: `python -m epistemic_spectral_controller.run_epistemic_spectral_campaign` (`EXIT CODE: 0`, `155.781 s`, zero BF16 weights used for authoring, gating, or reranking; `30/30` `.gtn2c` shards seal-verified, `120.42 MB`, `413` tensors decoded in `11.31 s`).

- Receipt: [`epistemic_spectral_receipt.json`](epistemic_spectral_receipt.json)
- Hash-chained 3-way decision ledger: [`epistemic_controller_ledger.jsonl`](epistemic_controller_ledger.jsonl) (`600/600` verified, terminal SHA-256 `b8b1dece08ebe23e1feed7a5c334364b37ca3a192b3505e9052630d7885af7c8`)

---

## 1. Analytical OAS-Shrunk Power-Law Spectral Readout `.gtn2d` ($N = 192, d = 768$)

Scale-normalized Oracle Approximating Shrinkage (Chen et al., 2010) power-law whitening $\mu_0^{\gamma}\Sigma_{\hat{\rho}}^{-\gamma} = I - \sum_{i=1}^r \alpha_i u_i u_i^\top$ maps directly to a rank-$r$ `.gtn2d` delta $\Delta W = (-U_r D_r)(U_r^\top W)$ computed via the $O(N^2 d)$ Gram matrix with zero $768 \times 768$ singular inversion and zero nullspace blowup.

| Operator (`Mode`) | Size | $\hat{\rho}_{\text{OAS}}$ | 5-Bench H-MRR | Pool-120 MRR / Top-1 | Legacy BF16 Cos |
| --- | ---: | ---: | ---: | ---: | ---: |
| `hand_unlabeled_abtt_k1` (ref, `r=1`) | **4.00 KB** | N/A | **0.6462** | **0.5263 / 39.2%** | 0.3353 |
| `oas_uncent_r4_g015` (uncentered) | 13.94 KB | 0.0123 | 0.6167 | 0.5002 / 37.5% | **0.7557** |
| `oas_uncent_r8_g025` (uncentered) | 27.50 KB | 0.0123 | 0.6361 | 0.5058 / 40.0% | 0.5313 |
| `oas_cone_orth_r4_g010` (cone-orth) | 13.88 KB | 0.4779 | 0.6434 | 0.5200 / 39.2% | 0.3341 |
| `oas_cone_orth_r16_g010` (cone-orth) | 52.69 KB | 0.4779 | 0.6375 | 0.5223 / **40.0%** | 0.3329 |
| `oas_cone_orth_r16_g025` (cone-orth) | 53.75 KB | 0.4779 | 0.6264 | 0.4962 / 37.5% | 0.3268 |
| `composed_core_plus_oas_r16_g010` | 893.62 KB | N/A | 0.6321 | 0.5402 / 40.8% | 0.2693 |

**Verified trade-off:** On pure retrieval MRR, `4.0 KB` rank-1 ABTT (`0.6462` H5, `0.5263` Pool-120) remains Pareto-dominant, and stronger whitening (`gamma = 0.25, r = 16`) degrades Pool-120 (`0.4962`). However, mild OAS spectral damping (`oas_cone_orth_r16_g010`, `52.69 KB`) lifts Pool-120 Top-1 to `40.0%` and yields a major gain in **open-world OOD refusal calibration** (Section 2).

---

## 2. 5-Fold LODO Open-World Unanswerable Refusal (`480` Answerable vs `120` Unanswerable, AUROC)

Evaluates 12 zero-training dense, corpus-geometry, and late-interaction refusal signals across 5 Leave-One-Domain-Out folds (`96` docs kept per fold):

| Model / Operator | `csls_top1` | `energy_lse` | `oas_mahal` | `idf_maxsim` | `fused_csls_idf_energy` |
| --- | ---: | ---: | ---: | ---: | ---: |
| `gtn2c_base_3.55bpp` | **0.6493** | 0.5206 | 0.5617 | 0.6172 | 0.6354 |
| `hand_abtt_k1_4KB` | 0.6724 | **0.7008** | 0.6763 | 0.6118 | 0.6883 |
| `oas_cone_orth_r16_g010` (`52.69 KB`) | 0.6749 | **0.7103** | **0.6877** | 0.6144 | 0.6935 |
| `composed_core_plus_abtt_k1` (`868 KB`) | 0.6836 | 0.6870 | 0.6720 | **0.6665** | **0.7131** |

Additional signals across the 4 models (`base` / `abtt_k1` / `oas_r16` / `composed_868KB`): `top1_cos` (`0.5768 / 0.6754 / 0.6807 / 0.6763`), `z_score` (`0.5941 / 0.6228 / 0.6446 / 0.6083`), `bimax_top1` (`0.6407 / 0.6131 / 0.6105 / 0.6394`), `icdm_top1` (`0.6015 / 0.6032 / 0.6213 / 0.6160`), `q25_maxsim_top1` (`0.5715 / 0.5806 / 0.5764 / 0.6058`), `lex_idf_cov` (`0.6015`), and `gicdm_discrepancy` (`0.4864 / 0.4870 / 0.4757 / 0.5209`).

**Findings:**
- **Corpus Free Energy (`energy_lse`, $T = 0.08$)** is unlocked by cone removal: it jumps **`+18.02` AUROC points** from base (`0.5206`) to `4 KB` ABTT (`0.7008`) and **`0.7103`** on `52.69 KB` `oas_cone_orth_r16_g010`, confirming that higher-rank OAS spectral equalization improves OOD density separation even when retrieval MRR peaks at rank 1–2.
- **New all-time LODO refusal record (`0.7131` AUROC):** Strictly out-of-fold standardized `fused_csls_idf_energy` on `composed_core_plus_abtt_k1` (`+2.95 pts` over Module 16's `0.6836`, `+13.63 pts` over base `top1_cos`; per-fold: `dom_a = 0.8342`, `general = 0.7461`, `dom_c = 0.7292`, `dom_d = 0.6220`, `dom_b = 0.6120`).
- **Honest negative boundaries:** At small corpus size (`N = 96`), `gicdm_discrepancy` is near-random (`0.4757–0.5209`) and 10-iteration `icdm_top1` (`0.6015–0.6213`) underperforms single-step `csls_top1` (`0.6493–0.6836`).

---

## 3. End-to-End 3-Way Epistemic Controller (`REFUSE` / `ADMIT_S1` / `ESCALATE_S2`)

Factored two-threshold cascade calibrated strictly out-of-fold across the 5 LODO folds (`600` total queries: `480` answerable + `120` unanswerable), using Stage-1 `energy_lse` for open-world refusal, Stage-1 `z_score` for closed-world escalation, and pure `SMART hybrid MaxSim` (without CSLS on reranking):

- **Always Stage-1 (`480` ans, `1.000x` passes):** `MRR = 0.5624`, `Top-1 = 43.1%`, `Top-3 = 65.0%`
- **Always Stage-2 (`480` ans, `2.000x` passes):** `MRR = 0.5637`, `Top-1 = 43.5%`, `Top-3 = 63.5%`

| Operating Point (`ref_q`, `esc_q`) | Unans Recall (Worst Fold) | Ans False Refusal | Refusal F1 | Admitted Ans MRR / Top-1 | Eff. Passes |
| --- | ---: | ---: | ---: | ---: | ---: |
| `(0.00, 0.35)` — Cascade only | 0.0% (0.0%) | 0.0% | 0.0000 | **0.5737 / 45.4%** | **1.348x** |
| `(0.15, 0.35)` — Conservative | 33.3% (0.0%) | 10.8% | 0.3774 | 0.5744 / 44.9% | 1.300x |
| `(0.20, 0.35)` — Balanced (Ledger) | **39.2%** (4.2%) | 15.4% | **0.3900** | **0.5950 / 46.8%** | **1.275x** |
| `(0.25, 0.35)` — Strict | 42.5% (8.3%) | 21.5% | 0.3723 | **0.6189 / 49.3%** | 1.262x |
| `(0.20, 0.50)` — Balanced + High Esc | 39.2% (4.2%) | 15.4% | 0.3900 | **0.6148 / 49.5%** | 1.398x |

**Key findings & honest LODO caveat:**
- Dropping CSLS from Stage-2 reranking allows the `z_score` cascade (`ref_q = 0.00, esc_q = 0.35`, `1.348x` passes) to **strictly beat both Always-S1 (`0.5624`) and Always-S2 (`0.5637`)**, reaching `MRR = 0.5737` and `Top-1 = 45.4%`.
- Adding open-world `energy_lse` refusal (`ref_q = 0.20, esc_q = 0.35`, `1.275x` passes) rejects `39.2%` of unanswerable queries (`121` refused, `314` Admit-S1, `165` Escalate-S2) while lifting admitted answerable accuracy to `MRR = 0.5950` / `Top-1 = 46.8%` (`Top-3 = 68.7%`).
- **LODO non-exchangeability boundary:** Worst-fold unanswerable recall drops to `4.2%` (`dom_b`, where `energy_lse` AUROC is `0.5378`) under a single global OOF threshold, demonstrating that non-exchangeable domain shifts require per-domain or corpus-normalized refusal thresholds rather than a single global quantile.
