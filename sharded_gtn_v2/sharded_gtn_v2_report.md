# Sharded Genomic Algebra v2 (`sharded_gtn_v2`) — Empirical Report

**Target Checkpoint:** `C:\Users\kross\Downloads\VL-E\embeddinggemma-2\model.safetensors` (`1,488,915,288` bytes, `1,376` tensors, `744,371,992` parameters)  
**Receipts:** `sharded_compile_receipt.json`, `procedural_and_evolution_receipt.json`  
**Manifests:** `manifest.json` (v1 base), `manifest_v2.json` (v2 with appended `.gtn2d` delta)

## 1. Full-Model Translation into <= 5 MB Chunks

| Metric | `VLD Genomic-Algebra v1.0` (`eg2_full_hybrid_v1.gtn`) | `sharded_gtn_v2` (`FWHT_Q4G128_ZLIB` + `EXACT_Q16_ZLIB`) |
| :--- | ---: | ---: |
| File layout | 1 monolithic file | **82 sealed `.gtn2c` chunks** |
| Max file size | `358.25 MB` (exceeds GitHub 100 MB limit) | **`4,992,896` B (`4.762 MiB`)** (`<= 5 MB` verified) |
| Total size | `358.25 MB` | **`329,958,912` B (`329.96 MB` / `314.67 MiB`)** |
| Effective bpp | `3.850 bpp` | **`3.5462 bpp`** |
| Compression vs BF16 | `4.156x` | **`4.5119x`** |
| Weight precision | Ternary on FFN/PLE (`0.5396` E2E cos) | **4-bit FWHT-256 (`0.9932` slice cos, `0.999307` global cos)** |
| Compile + verify time | — | **`68.403 s`** (cold-start, all 1,376 tensors) |

### Tower Breakdown (All 1,376 Tensors / 744,371,992 Parameters)

| Tower | Tensors | Shards | Chunks | Params | Source BF16 | Compressed Payload | Effective bpp | Aggregate Cosine |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `language_model` | 413 | 430 | 30 | 271,002,648 | 542.01 MB | 120.32 MB | 3.5519 | 0.995986 |
| `vision_tower` | 210 | 212 | 18 | 167,364,608 | 334.73 MB | 74.43 MB | 3.5576 | 0.999758 |
| `audio_tower` | 751 | 751 | 32 | 304,825,088 | 609.65 MB | 134.37 MB | 3.5266 | 0.999792 |
| `embed_vision` | 1 | 1 | 1 | 393,216 | 0.79 MB | 0.18 MB | 3.5947 | 0.993232 |
| `embed_audio` | 1 | 1 | 1 | 786,432 | 1.57 MB | 0.35 MB | 3.5871 | 0.993230 |

## 2. Procedural Generation & Spectral Decomposition

Tested on `language_model.layers.5.mlp.gate_proj.weight` (`[2048, 512]`, `2,097,152` B BF16, empirical singular decay `0.218621`):
- **SVD low-rank Q16.16 + zlib curve:**
  - `rank=16`: `98,641` B (`0.7526 bpp`, `21.26x`), cosine `0.364569`
  - `rank=32`: `195,584` B (`1.4922 bpp`, `10.72x`), cosine `0.450363`
  - `rank=64`: `387,743` B (`2.9582 bpp`, `5.41x`), cosine `0.565816`
  - `rank=128`: `770,636` B (`5.8795 bpp`, `2.72x`), cosine `0.711366`
- **Takeaway:** Dense pre-trained transformer weights have slow singular-value decay, so pure low-rank compression cannot match `FWHT_Q4G128_ZLIB` (`0.9932` cosine at `3.55 bpp`).
- **Procedural layer synthesis:** A `241`-byte spectral recipe (`vl.procedural-layer-recipe.v1`) deterministically expands (`8,701.9x`) into a bit-exact reproducible `[2048, 512]` weight matrix (`synth_std = 0.039987` vs `ref_std = 0.043567`), suitable for spawning new adapter/expert layers in Git without storing random initialization weights.

## 3. Closed-Loop Self-Improvement (`.gtn2d` Append-Only Delta Chunks)

- **Target:** `language_model.layers.5.mlp.gate_proj.weight` inside `chunk_0026_language_model.gtn2c` (`4,961,856` B, untouched).
- **Delta chunk:** `deltas/delta_0001_lm_l5_gate_proj_r16.gtn2d` (`87,680` B, rank-16 Q16.16 + zlib, bound to base chunk SHA-256).
- **Monotonic evaluation gate:** Cosine `0.993190 -> 0.993658` (`+0.000467`), RMSE `0.005112 -> 0.004931` (`-3.52%`).
- **Sheaf H^1 gate:** Valid patch admitted (`sheaf_h1_ppm = 0`); contradictory patch refused (`SHEAF_H1_OBSTRUCTION_REFUSED`, `sheaf_h1_ppm = 1,000,000`).
- **Tamper check:** 1-bit flip refused (`SHA256_MISMATCH`).
- **Merkle root progression:** `bbedbc23df769d0690c7aec86704183134e21cc24207d65adcc24a1c9e4c9616` (v1) -> `03b26d09afad542b370c23329b3c0af378361f87e314993efc4022319c59f283` (v2).
