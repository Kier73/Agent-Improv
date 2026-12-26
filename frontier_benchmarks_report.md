# `frontier_benchmarks` — Real-Scale Empirical Results

All measurements below are verbatim from cold-start execution of `python frontier_benchmarks/run_frontier_benchmarks.py` (`total_runtime_ms = 573.1 ms`, raw telemetry in `frontier_benchmarks_data.json`). No synthetic pass-throughs; every SAT result is independently forward-verified and every UNSAT result is 3-way RUP-verified across native Rust (`vl_core.dll`), Python, and zero-import WebAssembly (`vl_wasm.wasm`).

---

## 1. 64-Bit Bijective Finalizer Inversion (`SplitMix64` & `MurmurHash3 fmix64`)

Exact algebraic inversion combining 2-adic modular inversion (`pow(C, -1, 2^64)`) with xorshift right-shift series unrolling across `1,000` test vectors (boundary values + seeded 64-bit random inputs):

| Function | Trials | Exact 0-Bit Matches | Total Time (`us`) | Mean Latency (`us` / call) |
|---|---:|---:|---:|---:|
| `SplitMix64` | `1,000` | `1,000 / 1,000` | `1,646` | `1.65` |
| `MurmurHash3 fmix64` | `1,000` | `1,000 / 1,000` | `1,008` | `1.01` |

---

## 2. Reduced-Round Speck-32/64 (ARX Block Cipher) CNF Key Recovery & 3-Way RUP UNSAT

Bit-blasted 16-bit ripple-carry modular addition + wire rotation (`ROR 7`, `ROL 2`) + XOR compiled to DIMACS CNF and solved via `vl.rup_proof.solve_and_certify_cnf_3way` (2 known plaintext/ciphertext pairs, independent 16-bit round keys):

| Case | Vars | Clauses | Status | Conflicts | Propagations | Solve (`ms`) | Verification |
|---|---:|---:|---|---:|---:|---:|---|
| `speck32_key_recovery_1r_2pairs` | `236` | `806` | `SAT` | `0` | `236` | `3.722` | `forward_verified = True` |
| `speck32_key_recovery_2r_2pairs` | `408` | `1,484` | `SAT` | `0` | `408` | `3.312` | `forward_verified = True` |
| `speck32_key_recovery_3r_2pairs` | `580` | `2,162` | `SAT` | `11` | `1,087` | `2.492` | `forward_verified = True` |
| `speck32_key_recovery_4r_2pairs` | `752` | `2,840` | `SAT` | `2,289` | `131,211` | `21.234` | `forward_verified = True` |
| `speck32_inconsistent_1r_unsat` | `236` | `806` | `UNSAT` | `1` | — | `1.799` | 3-way RUP (`rust`, `python`, `wasm0`), `1` trimmed step |

**Observed scaling knee:** Conflicts jump by **208×** (`11 -> 2,289`) between 3 and 4 rounds of Speck-32/64 as carry-chain nonlinearity couples across rotations.

---

## 3. High-Width (64–128 Bit) & Multi-Round ECA Scaling (`Rule 30` & `Rule 110`)

### 3.1 64-Bit & 128-Bit Garden-of-Eden 3-Way RUP Certifications ($2^{64}$ to $2^{128}$ State Spaces)

| Case | Rule | Width | Vars | Clauses | Conflicts | Solve (`ms`) | Trimmed RUP Steps | 3-Way Verified |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `rule30_64bit_all1_goe` | `30` | `64` | `128` | `576` | `4` | `1.653` | `4` | `True` (`rust`, `python`, `wasm0`) |
| `rule30_128bit_all1_goe` | `30` | `128` | `256` | `1,152` | `4` | `1.945` | `4` | `True` (`rust`, `python`, `wasm0`) |
| `rule110_64bit_alt01_goe` | `110` | `64` | `128` | `576` | `4` | `1.616` | `4` | `True` (`rust`, `python`, `wasm0`) |
| `rule110_128bit_alt01_goe` | `110` | `128` | `256` | `1,152` | `4` | `1.995` | `4` | `True` (`rust`, `python`, `wasm0`) |

### 3.2 Multi-Round Rule 30 Pre-Image Synthesis (SAT)

| Case | Width | Rounds | Vars | Clauses | Conflicts | Propagations | Solve (`ms`) | Forward Verified |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `rule30_64bit_2r_preimage` | `64` | `2` | `192` | `1,088` | `2` | `207` | `1.970` | `True` |
| `rule30_128bit_2r_preimage` | `128` | `2` | `384` | `2,176` | `4` | `766` | `2.566` | `True` |
| `rule30_128bit_3r_preimage` | `128` | `3` | `512` | `3,200` | `9` | `1,432` | `3.187` | `True` |
| `rule30_32bit_4r_preimage` | `32` | `4` | `160` | `1,056` | `19` | `824` | `1.998` | `True` |
| `rule30_32bit_6r_preimage` | `32` | `6` | `224` | `1,568` | `71` | `2,164` | `2.463` | `True` |
| `rule30_32bit_8r_preimage` | `32` | `8` | `288` | `2,080` | `60` | `3,218` | `2.911` | `True` |

---

## 4. Bounded-RAM Byte-Range FWHT-256 Probe on Real 1.49 GB `embeddinggemma-2/model.safetensors`

Direct `seek`/`read` over `embeddinggemma-2/model.safetensors` (`1,488,915,288` bytes, `1,376` BF16 tensors) sampling `15` real 2D projection weight slices (`256 x 256` each) across sliding and full-attention layers (`0, 5, 11, 17, 23`: `q_proj`, `gate_proj`, `down_proj`), transformed via native Rust `vl_core.dll` (`BRIDGE.fwht_f32`):

| Metric | Measured Value |
|---|---|
| Checkpoint total size | `1,488,915,288 B` (`1.49 GB`) |
| Total bytes read from disk (header + 15 slices) | `8,035,624 B` (**`0.5397%`** of file) |
| Mean outlier crest factor ($\max\|w\|/\operatorname{RMS}(w)$) before FWHT-256 | **`9.6450`** |
| Mean outlier crest factor after Rademacher FWHT-256 | **`4.6543`** |
| Mean outlier peak reduction factor | **`2.0723x`** |
| Max involution round-trip error $\|\operatorname{FWHT}(\operatorname{FWHT}(W)) - W\|_\infty$ | **`3.35e-08`** |
| Native Rust `vl_core.dll` vs. Python FWHT-256 speedup | **`2.541x`** |

---

## 5. Files Created (`Agent Improv/frontier_benchmarks/`)

- `Agent Improv/frontier_benchmarks/__init__.py`
- `Agent Improv/frontier_benchmarks/arx_and_ca_scaling.py`
- `Agent Improv/frontier_benchmarks/safetensors_fwht_probe.py`
- `Agent Improv/frontier_benchmarks/run_frontier_benchmarks.py`
- `Agent Improv/frontier_benchmarks_data.json`
- `Agent Improv/frontier_benchmarks_report.md`
