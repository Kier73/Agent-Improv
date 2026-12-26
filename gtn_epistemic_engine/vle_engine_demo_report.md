# Module 19: Zero-BF16 Epistemic Retrieval Engine & CLI (`gtn_epistemic_engine/`)

Cold-start execution:
- `python -m gtn_epistemic_engine.run_live_vle_engine_demo` (`EXIT CODE: 0`, `51.566 s`, zero BF16 weights loaded; `30/30` `.gtn2c` shards seal-verified in `12.71 s`)
- `python -m gtn_epistemic_engine.cli verify-ledger --ledger gtn_epistemic_engine/vle_live_query_ledger.jsonl` (`EXIT CODE: 0`, `24/24` verified, terminal SHA-256 `70bb1b537c979e37fd93cf01ec80f4596ca639ede01054e14ed4d2eb8ce0c2c7`)

Files:
- Runtime engine: [`engine.py`](engine.py)
- CLI: [`cli.py`](cli.py) (`index`, `query`, `verify-ledger`)
- Live VL-E demo: [`run_live_vle_engine_demo.py`](run_live_vle_engine_demo.py)
- Receipt & Ledger: [`vle_engine_demo_receipt.json`](vle_engine_demo_receipt.json), [`vle_live_query_ledger.jsonl`](vle_live_query_ledger.jsonl)

---

## 1. Packaged Runtime Architecture (Zero BF16, Zero Labeled OOD Training Data)

- **Base shards:** `30/30` sealed `3.55 bpp` `.gtn2c` `language_model` chunks (`120.42 MB`, Merkle root `bbedbc23df769d0690c7aec86704183134e21cc24207d65adcc24a1c9e4c9616`).
- **Stage 1 (`52.69 KB`):** Sealed `oas_cone_orth_r16_g010.gtn2d` + pure `SMART hybrid MaxSim` (`s_single + 0.3 * s_late_r2`).
- **Stage 2 (`868.0 KB`):** Sealed `composed_core_plus_hand_abtt_k1.gtn2d` + pure `SMART hybrid MaxSim` + smoothed `idf_maxsim_top1`.
- **Length-matched zero-label self-calibration:** Rather than calibrating query thresholds from long doc-to-doc pairs (which suffer severe length/register mismatch), `index_files()` extracts up to `48` short 14-word lead clauses from the indexed chunks and scores them leave-own-chunk-out against the corpus to calibrate `z_open_short = mean(z_top1, z_energy_lse, z_idf_maxsim)`.
- **Cryptographic provenance:** Persists `index_merkle_root`, `shard_merkle_root`, operator SHA-256 digests, and appends every live query decision to a SHA-256 hash-chained JSONL ledger.

---

## 2. Live Verification on Real `VL-E` Documentation (`6` Files -> `188` Chunks)

Read-only indexing of `E-CPU-main/README.md`, `R-CPU-main/README.md`, `FileVisor-main/README.md`, `Structural-Vision-main/README.md`, `temp-main/README.md`, and `Agent Improv/README.md` (`188` chunks indexed and self-calibrated in `33.108 s`, index Merkle root `b91d0a449bd370f8bae110350a4872c7eb285ec6fda9322ef4a5b5e80697500c`), followed by a `24`-query mixed workload (`16` in-corpus technical queries + `8` unrelated out-of-corpus queries):

| Calibration Mode | In-Corpus Hit@1 (Admitted) | In-Corpus Hit@3 (Admitted) | Answerable False Refusal | Out-of-Corpus Refusal Recall |
| --- | ---: | ---: | ---: | ---: |
| Long doc-to-doc LOO (`v1`, register mismatch) | 12.5% (66.7%) | 18.8% (100.0%) | 81.2% | 100.0% |
| **Length-matched short-query LOO (`v2`)** | **50.0% (66.7%)** | **68.8% (91.7%)** | **25.0%** | **100.0%** |

- **Runtime efficiency (`v2`):** `1.583x` average forward passes, **`171.8 ms/query` on CPU** (`11` `ADMIT_S2_VERIFY`, `1` `ADMIT_S1`, `9` `REFUSE_FAST`, `3` `REFUSE_S2`).
- **Ledger verification:** `24/24` SHA-256 hash-chained records verified cold-start via `cli.py verify-ledger`.
- **Honest boundary:** `4/16` (`25.0%`) in-corpus queries with dense acronym/numeric phrasing (e.g., `.gtn2c`, `24 layers`, `SMART hybrid MaxSim`) were still refused under zero-label lead-clause self-calibration; lowering `s2_open_refuse` or indexing code/doc glossaries reduces false refusals at the standard precision-recall trade-off.
