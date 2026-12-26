# Module 18: OAS Stage-1, Corpus-Self-Calibrated LOO Normalization & Two-Pass Borderline Refusal Verification

Cold-start execution: `python -m two_pass_refusal_controller.run_two_pass_controller_campaign` (`EXIT CODE: 0`, `42.640 s`, zero BF16 weights loaded or used; `30/30` `.gtn2c` shards seal-verified, `120.42 MB`, `413` tensors decoded in `9.17 s`).

- Receipt: [`two_pass_controller_receipt.json`](two_pass_controller_receipt.json)
- Hash-chained two-pass ledger: [`two_pass_controller_ledger.jsonl`](two_pass_controller_ledger.jsonl) (`600/600` SHA-256 verified for `2pass_fast10_bord40_s2ref25_esc35`, terminal SHA-256 `264aa7efb4990ce9156dda6716b7c88b21f1d99c5c891c4345a794d61ca9227b`)

---

## 1. OAS Stage-1 Upgrade & Corpus-Self-Calibrated LOO Normalization (Zero OOD Labels, OOF `ref_q = 0.20`)

For each 96-doc LODO corpus $D$, leave-one-doc-out statistics $E_{\text{LOO}}(d_i; D \setminus \{d_i\})$ and $\text{CSLS}_{\text{LOO}}(d_i)$ calibrate $(\mu(D), \sigma(D))$ without any labeled queries.

| Stage-1 Operator / Signal | Pooled AUROC | Mean Unans Recall | Worst-Fold Recall (Std) | Mean False Refusal (Std) |
| --- | ---: | ---: | ---: | ---: |
| `abtt_k1` (`4 KB`) — `energy_lse` | 0.7008 | 39.2% | 4.2% (27.0%) | 15.4% (3.2%) |
| `abtt_k1` (`4 KB`) — `z_energy_loo` | 0.6917 | 35.8% | 4.2% (20.8%) | 15.8% (7.6%) |
| `abtt_k1` (`4 KB`) — `csls_top1` | 0.6724 | 39.2% | 16.7% (16.2%) | 16.2% (5.5%) |
| `abtt_k1` (`4 KB`) — `z_csls_loo` | 0.6729 | 38.3% | **20.8%** (14.3%) | 15.2% (7.3%) |
| `oas_r16_g010` (`52.69 KB`) — `energy_lse` | **0.7103** | **39.2%** | **12.5%** (19.1%) | 15.8% (3.2%) |
| `oas_r16_g010` (`52.69 KB`) — `z_energy_loo` | 0.7005 | 34.2% | 8.3% (18.9%) | 18.1% (11.2%) |
| `oas_r16_g010` (`52.69 KB`) — `csls_top1` | 0.6749 | 34.2% | 8.3% (15.2%) | 16.5% (3.0%) |
| `oas_r16_g010` (`52.69 KB`) — `z_csls_loo` | 0.6722 | 33.3% | **20.8%** (**10.2%**) | 16.9% (5.9%) |

**Key findings:**
- Upgrading Stage-1 from `4 KB` ABTT to `52.69 KB` `oas_cone_orth_r16_g010` **triples worst-fold `energy_lse` unanswerable recall (`4.2% -> 12.5%`)**, cuts recall std (`27.0% -> 19.1%`), and lifts AUROC (`0.7008 -> 0.7103`).
- **Signal-specific LOO boundary:** Corpus-LOO normalization dramatically stabilizes **`csls_top1`** (`z_csls_loo` lifts OAS worst-fold recall `8.3% -> 20.8%` and cuts fold std `15.2% -> 10.2%`), whereas on **`energy_lse`** it hurts (`0.7103 -> 0.7005`, false-refusal std `3.2% -> 11.2%`) because doc-to-doc LOO energy varies sharply across removed domain clusters.

---

## 2. Two-Pass Borderline-Refusal Verification Controller (`600` LODO Mixed Queries)

Stage-1 (`52.69 KB` `oas_cone_orth_r16_g010` + `energy_lse` + `z_score`) fast-refuses obvious unanswerables (`< q_low`), sends borderline queries (`[q_low, q_high)`) to Stage-2 (`868 KB` `composed_core_plus_abtt_k1` + `fused_csls_idf_energy` + pure `SMART hybrid MaxSim`) for verification, and escalates ambiguous answerables (`z_score < q_esc`).

| Configuration | Unans Recall (Worst Fold) | Ans False Refusal | Refusal F1 | Admitted Ans MRR / Top-1 | Eff. Passes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Module 17 ref (`1pass 4KB ABTT`) | 39.2% (4.2%) | 15.4% | 0.3900 | 0.5950 / 46.8% | 1.275x |
| `1pass_oas_ref20_esc35` | 39.2% (12.5%) | 15.8% | 0.3868 | 0.5943 / 47.5% | 1.280x |
| `2pass_fast10_bord35_s2ref20_esc35` | 40.8% (0.0%) | 13.8% | 0.4170 | 0.5964 / 46.9% | 1.470x |
| `2pass_fast05_bord40_s2ref20_esc35` | 39.2% (4.2%) | **11.7%** | 0.4215 | 0.5993 / 47.2% | 1.557x |
| **`2pass_fast10_bord40_s2ref25_esc35`** | **46.7% (16.7%)** | **15.4%** | **0.4480** | **0.5978 / 46.8%** | **1.508x** |
| `2pass_fast00_bord45_s2ref22_esc35` | 36.7% (4.2%) | **11.7%** | 0.4000 | **0.6028 / 47.9%** | 1.647x |

**Highlights for best F1 configuration (`2pass_fast10_bord40_s2ref25_esc35`, `1.508x` passes):**
- **Refusal F1 jumps `0.3900 -> 0.4480` (`+5.8 pts`, new all-time record)** at the exact same `15.4%` false-refusal rate as Module 17.
- **Unanswerable Recall jumps `39.2% -> 46.7%` (`+7.5 pp`)** and **worst-fold recall quadruples `4.2% -> 16.7%`** (`dom_a = 62.5%`, `dom_b = 16.7%`, `dom_c = 62.5%`, `dom_d = 20.8%`, `general = 70.8%`).
- Action breakdown across `600` queries: `62` `REFUSE_FAST`, `68` `REFUSE_S2`, `109` `ADMIT_S2_VERIFY`, `128` `ESCALATE_S2`, `233` `ADMIT_S1` — Stage-2 borderline verification **rescued `87` answerable queries** from false refusal and **caught `30` additional unanswerable queries**.
- **Low-false-refusal alternative:** `2pass_fast05_bord40_s2ref20_esc35` (`1.557x` passes) cuts answerable false refusals to `11.7%` (`-3.7 pp`) while rescuing `105` answerable queries (`Refusal F1 = 0.4215`, `AdmMRR = 0.5993`).
