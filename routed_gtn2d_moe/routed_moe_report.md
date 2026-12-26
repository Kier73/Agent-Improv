# Module 13: Zero-Training Routed `.gtn2d` Mixture-of-Adapters (MoE) vs. Static Core-Space Merging

**Cold-start verification:** `python -m routed_gtn2d_moe.run_routed_moe_campaign` (`EXIT CODE: 0`, `71.277 s`, zero BF16 weights used for routing or adapters).  
**Receipt:** `routed_gtn2d_moe/routed_moe_receipt.json` (`schema_version: routed_gtn2d_moe_v1`).

## 1. Objective & Experimental Setup

Module 12 showed that a single static Core-Space merge (`patch_continual_4domain_merged.gtn2d`, `0.8441 MB`) beats the 1.49 GB BF16 oracle on all 5 disjoint benchmarks (`H-MRR 0.6198` vs `0.5293`), while exhibiting modest specialist dilution on Domains A (`0.4634 -> 0.4217`) and D (`0.6590 -> 0.6244`).

Module 13 tests whether **zero-training dynamic Mixture-of-Adapters (MoE) routing** over the 4 sealed domain `.gtn2d` specialists (`1.9702 MB` total) can recover that specialist gap without losing **cross-domain embedding metric compatibility** in a unified **120-way global pooled retrieval index** (all 5 benchmarks pooled: 120 unseen queries against 120 unseen documents, 240 sentences total).

- **Base model:** 30 cryptographically sealed `language_model` `.gtn2c` shards (`120.42 MB`, `3.55 bpp`, `413` tensors, `30/30` seals verified).
- **Specialists:** 4 sealed teacher-free `.gtn2d` patches (`dom_a` `0.5026 MB`, `dom_b` `0.4857 MB`, `dom_c` `0.4960 MB`, `dom_d` `0.4859 MB`; `1.9702 MB` total; all 4 SHA-256 seals verified).
- **Static baseline:** `patch_continual_4domain_merged.gtn2d` (`0.8441 MB`, 1 forward pass, zero routing).
- **Router:** `14.6 KB` (`14,955 B`) zero-training prototype router fitted in `5.77 s` on the 192 training texts using only the frozen `3.55 bpp` `.gtn2c` base embeddings.

## 2. Router Diagnostics (192 Unseen Domain Texts + 48 OOD General Texts)

| Metric | Value | Breakdown / Note |
| --- | ---: | --- |
| Router artifact size | `14.6 KB` | 4 class centroids + global mean (`14,955 B`) |
| Raw centroid accuracy (192 unseen texts) | `63.02%` | `Dom A 81.25%`, `Dom B 43.75%`, `Dom C 64.58%`, `Dom D 62.50%` |
| Mean-centered prototype accuracy | `62.50%` | `Dom A 81.25%`, `Dom B 41.67%`, `Dom C 64.58%`, `Dom D 62.50%` |
| In-domain confidence (`mean max_p`, `tau=0.08`) | `0.6561` | Across 192 unseen domain texts |
| OOD General confidence (`mean max_p`, `tau=0.08`) | `0.7010` | **Higher than in-domain** — OOD confidence gating fails on anisotropic base embeddings |

**Key diagnostic finding:** On the frozen `3.55 bpp` base embeddings, cosine prototype routing achieves only `63.0%` 4-way accuracy (with Domain B at `43.8%`), and softmax max-probability is **inverted for OOD detection** (`0.7010` on untouched General texts vs `0.6561` on in-domain texts) due to the shared axial mean-cone geometry of base embeddings.

## 3. Head-to-Head Results: 5-Benchmark (24-Way) & 120-Way Global Pooled Retrieval

| Configuration | Patch Size | Dom A | Dom B | Dom C | Dom D | General | 5-Bench H-MRR | 5-Bench Mean | Pool-120 MRR | Pool-120 T1 | Pool-120 T3 | BF16 Cos (Pool) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `bf16_oracle_1.49GB` | `1.49 GB` | 0.3532 | 0.6252 | 0.5863 | 0.5476 | 0.6741 | 0.5293 | 0.5573 | 0.4123 | 27.5% | 50.0% | 1.0000 |
| `gtn2c_base_3.55bpp` | `0.00 MB` | 0.3345 | 0.5680 | 0.5991 | 0.5643 | 0.6891 | 0.5185 | 0.5510 | 0.3727 | 25.0% | 40.8% | 0.9763 |
| **`static_t4_core_0.84MB`** | **`0.84 MB`** | 0.4217 | 0.8059 | 0.6302 | 0.6244 | **0.7896** | **0.6198** | 0.6544 | **0.5274** | **40.8%** | 58.3% | 0.8763 |
| `moe_hard_top1` | `1.97 MB` | 0.4076 | 0.6691 | 0.6227 | 0.5858 | 0.7848 | 0.5858 | 0.6140 | 0.4674 | 31.7% | 56.7% | 0.9264 |
| `moe_top2_tau0.08` | `1.97 MB` | 0.4360 | 0.7558 | 0.6297 | 0.6285 | 0.7766 | 0.6185 | 0.6453 | 0.4913 | 35.8% | 56.7% | 0.9362 |
| `moe_soft_tau0.05` | `1.97 MB` | **0.4495** | 0.7559 | 0.6076 | 0.6250 | 0.7558 | 0.6160 | 0.6388 | 0.4850 | 35.0% | 55.0% | 0.9357 |
| `moe_soft_tau0.08` | `1.97 MB` | 0.3984 | 0.7775 | 0.6319 | 0.6528 | 0.7633 | 0.6082 | 0.6448 | 0.4890 | 35.0% | 55.0% | 0.9399 |
| `moe_soft_tau0.15` | `1.97 MB` | 0.3784 | 0.7810 | **0.6467** | **0.6771** | 0.7688 | 0.6063 | 0.6504 | 0.5060 | 37.5% | 55.0% | **0.9453** |
| **`moe_hybrid_conf_b0.6`** | `2.81 MB` | 0.4043 | **0.8296** | 0.6262 | 0.6736 | 0.7642 | 0.6197 | **0.6596** | 0.5245 | 40.0% | 57.5% | 0.9049 |
| `oracle_domain_id_upperbound` | `2.81 MB` | 0.4634 | 0.7244 | 0.6162 | 0.6590 | 0.7896 | 0.6294 | 0.6506 | 0.5230 | 38.3% | **60.0%** | 0.9174 |

## 4. Empirical Conclusions & Honest Boundaries

1. **Static Core-Space Merging (`0.844 MB`, 1 pass) is Pareto-dominant for shared-space retrieval.** In the unified 120-way global retrieval pool, `static_t4_core_0.84MB` achieves the best overall MRR (`0.5274`, `+27.9%` relative over 1.49 GB BF16 `0.4123`) and best Top-1 (`40.8%` vs BF16 `27.5%`), even edging out `oracle_domain_id_upperbound` (`0.5230` MRR, `38.3%` Top-1) because all queries and documents remain in one unified metric space.
2. **Hard top-1 routing degrades global metric compatibility.** Routing queries and documents through different specialist adapters (`moe_hard_top1`) causes a `-0.0600` MRR drop in 120-way pooled retrieval (`0.4674` vs `0.5274`) and `-0.0340` drop in 5-Bench H-MRR (`0.5858` vs `0.6198`).
3. **Hybrid Anchor + Routed Residual (`moe_hybrid_conf_b0.6`) achieves the highest 5-Bench Mean MRR (`0.6596`).** Anchoring 60% on `static_t4_core` and blending 40% soft-routed specialists recovers global metric compatibility (`Pool-120 MRR 0.5245`, `Top-1 40.0%`), raises BF16 cosine fidelity (`0.9049` vs `0.8763`), and beats the per-domain oracle on Domains B (`0.8296` vs `0.7244`) and D (`0.6736` vs `0.6590`) — at the cost of `2.81 MB` storage and multi-pass inference.
4. **Pure soft/top-2 MoE trades pooled MRR for higher BF16 fidelity and Domain A recovery.** `moe_top2_tau0.08` (`H5=0.6185`) and `moe_soft_tau0.05` (`Dom A=0.4495`) preserve `0.936–0.945` BF16 cosine fidelity, but cannot match single-pass `static_t4_core` on 120-way global retrieval without a trained router or shared anchor.
