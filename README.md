# Agent Improv

Experimental R&D builds with reproducible, cold-start verified benchmarks and plain functional naming.

## Modules

1. **`inverse_eval/`** — Algebraic forward/inverse evaluation and tamper-detection verification suite (`tests/verify_inverse_eval.py`).
2. **`frontier_benchmarks/`** — Quantitative scaling benchmarks and reproducible JSON receipts (`frontier_benchmarks_data.json`, `frontier_benchmarks_report.md`).
3. **`sharded_gtn_v2/`** — Full translation of `embeddinggemma-2` (1,376 tensors / 744.4M params, 1.49 GB BF16) into **82 cryptographically sealed `<= 5 MB` `.gtn2c` chunks** (`329.96 MB`, `4.5119x` vs BF16, `3.5462 bpp`, `0.999307` global weight cosine) with append-only `.gtn2d` delta patches (`manifest.json`, `manifest_v2.json`).
4. **`gtn_activation_repair/`** — End-to-end 24-layer `embeddinggemma-2` text encoder running directly from the 30 `language_model` `.gtn2c` shards, plus covariance-weighted activation repair (`patch_activation_repair_r16.gtn2d`, `0.63 MB`) and **end-to-end adjoint self-repair** (`patch_adjoint_end2end.gtn2d`, `2.26 MB`), cutting held-out 24-layer cosine error by **47.4%** (`0.977942 -> 0.988392`) and L2 drift by **27.8%** (`0.2093 -> 0.1512`).
5. **`tensor_cubing_lrat/`** — 3-tensor S-HOPM injective-norm gradient leverage Cube-and-Conquer with 3-way LRAT certification (`rust` + 0-import `wasm0` + `python`) proving both sides of `W(2;3,7)=46` and `W(2;3,8)=58`.
6. **`hypergraph_tensor_cnc/`** — Matrix-free $O(\sum |C|)$ bounded multilinear hypergraph + clause-stress CTDS adaptive Cube-and-Conquer certifying `R(3,5)=14` (`-48.0%` conflicts, `-56.9%` LRAT steps, `2.32x` smaller 3-way LRAT proof), `W(2;4,5)=55`, `W(2;3,8)=58`, and `W(2;3,9)=77`.
7. **`ctds_cegar_lrat/`** — Matrix-free CTDS clause-stress UNSAT core localization (`0.8346–0.9774` AUROC on buried combinatorial cores across `n=100..200`, `645..2,330` clauses) coupled with sound clause-abstraction CEGAR + 3-way LRAT certification (`R(3,5)=14` certified using `36.2%` of clauses).
8. **`sharded_self_improvement/`** — Teacher-free (BF16-free) contrastive self-improvement and exact algebraic `.gtn2d` delta composition directly over the frozen `3.55 bpp` `.gtn2c` shards: a `0.50 MB` self-anchored `.gtn2d` patch (`patch_self_improve_anchored.gtn2d`) outperforms the 1.49 GB BF16 oracle on held-out hard-negative domain retrieval (`MRR 0.3532 -> 0.4634`, `Top-3 37.5% -> 58.3%`) and untouched general retrieval (`Top-1 50.0% -> 70.8%`, `MRR 0.6741 -> 0.8052`), and stacks algebraically with `patch_adjoint_end2end.gtn2d` (`2.77 MB` combined, zero retraining) to reach `75.0%` general Top-1 (`MRR 0.8299`, `0.9600` BF16 cosine).
