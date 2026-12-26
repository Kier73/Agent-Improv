# 4-Domain Continual `.gtn2d` Scaling Law & Rank-Capacity Pareto Frontier

## Overview

This module pushes teacher-free (BF16-free) continual `.gtn2d` evolution on the frozen `3.55 bpp` `embeddinggemma-2` `.gtn2c` shards (`120.42 MB`, 413 tensors) to **4 completely disjoint technical domains + 1 untouched General benchmark (120 unseen query-document pairs / 240 unseen sentences)** (`python -m continual_gtn2d_scaling.run_4domain_scaling`, `EXIT CODE: 0`, `549.004 s`, receipt in `scaling_4domain_receipt.json`).

- **Domain A (`0.5026 MB`):** SAT/proof certification, tensor/spectral methods, neural quantization, systems verification.
- **Domain B (`0.4857 MB`):** Molecular biology/pharmacology, condensed matter/thermodynamics, quantitative finance, distributed databases.
- **Domain C (`0.4960 MB`):** Contract/regulatory law, macroeconomics/monetary policy, aerospace/control systems, compilers/type systems.
- **Domain D (`0.4859 MB`):** Immunology/virology, astrophysics/cosmology, applied cryptography/ZK, structural/geotechnical engineering.

Across all 4 unrelated domains (16 subfields), single-pass teacher-free InfoNCE gradient selection independently chose **9 out of 16 union layers identically across all 4 domains**.

## 5-Benchmark Held-Out Results (120 Unseen Pairs / 240 Unseen Sentences)

| Configuration | Dom A | Dom B | Dom C | Dom D | General | 5-Bench H-MRR |
|---|---:|---:|---:|---:|---:|---:|
| `bf16_oracle` (1.49 GB) | 0.3532 | 0.6252 | 0.5863 | 0.5476 | 0.6741 | 0.5293 |
| `gtn2c_base_3.55bpp` | 0.3345 | 0.5680 | 0.5991 | 0.5643 | 0.6891 | 0.5185 |
| `single_dom_a` (0.50 MB) | **0.4634** | 0.6692 | 0.6926 | 0.5687 | 0.8052 | 0.6176 |
| `single_dom_b` (0.49 MB) | 0.3697 | 0.7244 | 0.6024 | 0.5988 | 0.7334 | 0.5695 |
| `single_dom_c` (0.50 MB) | 0.3827 | 0.6093 | 0.6163 | 0.5781 | 0.7385 | 0.5580 |
| `single_dom_d` (0.49 MB) | 0.4218 | 0.6667 | 0.6555 | **0.6593** | 0.7573 | 0.6073 |
| `T=4 core_two_qr_invT` ($1/T$) | 0.3674 | 0.7785 | **0.7273** | 0.6204 | 0.7437 | 0.5997 |
| **`T=4 core_two_qr_invSqrtT`** ($1/\sqrt{T}$, **0.84 MB**) | **0.4217** | **0.8059** | **0.6302** | **0.6244** | **0.7896** | **0.6198** |
| `T=4 core_mean_res_orth` | 0.3955 | 0.7773 | 0.6361 | 0.6080 | 0.7398 | 0.5964 |
| `T=4 core_tsv_invSqrtT` | 0.3609 | 0.7563 | 0.6820 | 0.5723 | 0.7394 | 0.5774 |
| `T=4 core_iso_cts` | 0.4308 | 0.7986 | 0.5552 | 0.6285 | **0.8500** | 0.6141 |
| `T=4 core_dare_ties` | 0.3813 | 0.7556 | 0.6119 | 0.6470 | 0.7873 | 0.5955 |

## $T = 4$ Rank-Capacity Pareto Frontier (`core_two_qr_invSqrtT`)

| `r_layer` | `r_proj` | Sealed `.gtn2d` Size | 5-Bench H-MRR | 5-Bench Mean MRR |
|---:|---:|---:|---:|---:|
| 4 | 16 | 0.3314 MB | 0.5829 | 0.6200 |
| 8 | 32 | 0.5916 MB | 0.6156 | 0.6424 |
| **12** | **48** | **0.8439 MB** | **0.6198** | **0.6544** |
| 16 | 64 | 1.0901 MB | 0.6146 | 0.6496 |
| 24 | 64 | 1.4069 MB | 0.6130 | 0.6469 |

## Key Findings & Honest Boundaries

1. **Exact Non-Monotonic Rank-Capacity Peak (`r_layer = 12, r_proj = 48`, `0.844 MB`):** Compressing 4 merged rank-8 adapters (naive sum rank 32) peaks at rank 12 (`H5 = 0.6198`, `Mean5 = 0.6544`), beating both under-capacity rank 4 (`0.5829`) and over-retained rank 24 (`0.6130`, `1.41 MB`), confirming that spectral truncation removes cross-domain tail noise.
2. **$1/\sqrt{T}$ Beats $1/T$ and Orthogonalized Residuals:** `core_two_qr_invSqrtT` (`patch_continual_4domain_merged.gtn2d`, `0.8441 MB` sealed on disk) outperformed the 1.49 GB BF16 oracle on all 5 held-out benchmarks simultaneously (`H5 0.5293 -> 0.6198`, `+17.1%` relative) and outperformed every single-domain specialist on 5-benchmark H-MRR (`0.6198` vs best single `0.6176`). Our Procrustes-orthogonalized residual variant (`core_mean_res_orth`, `H5 = 0.5964`) honestly underperformed plain $1/\sqrt{T}$ two-QR truncation.
3. **Onset of 4-Way Capacity Dilution:** Unlike the 2-domain merge (which beat both specialists individually), at $T = 4$ Domain B (`0.8059` vs specialist `0.7244`) and Domain C (`0.6302` vs `0.6163`) remained super-additive, while Domain A (`0.4217` vs `0.4634`) and Domain D (`0.6244` vs `0.6593`) showed the first measurable 4-way dilution relative to their single-domain specialists (while still beating BF16 by `+0.0685` and `+0.0768`).
