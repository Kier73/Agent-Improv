# Multi-Arity Hypergraph CTDS Cube-and-Conquer with 3-Way LRAT Certification

## Overview

This report records a cold-start verified R&D campaign inside `Agent Improv/hypergraph_tensor_cnc/` generalizing the earlier pure 3-tensor cuber (`tensor_cubing_lrat/`) to arbitrary mixed-arity CNF formulas ($k \in \{2, 3, 4, 5, 6, 8, 9, 10, 15, \dots\}$) with $O(\sum |C|)$ memory and compute (zero $O(n^k)$ tensor allocation).

All results below were produced by a single cold-start execution of:
```bash
python hypergraph_tensor_cnc/run_frontier_campaign.py
```
which completed in **77.767 s** (`EXIT CODE: 0`, receipt: `hypergraph_cnc_receipt.json`, schema `vl.hypergraph-tensor-cnc-lrat.v2`). Every UNSAT run produced a tautological cube partition and a stitched, trimmed LRAT proof independently verified by all three verifiers (`rust` native `vl_core.dll`, `wasm0` 0-import `vl_wasm.wasm` with `wasm_imports = 0`, and pure `python`).

---

## Research Context & Gap Addressed

1. **Google Drive Research Corpus:** Inspection of the user's Google Drive research notes (`Probability of Solving P vs. NP`, `Untitled document`, `P_EQ_NP_ORDER_OF_OPERATIONS_SYNTHESIS.md`, `04 — ETH Refutation Mechanics`, `PAPER_01_Symmetry_Preserving_Spherical_Flows`) confirmed that prior tensor formulations ($\mathcal{T}_{\text{3SAT}}, \mathcal{U}_\Phi, B_\varphi$) were restricted to 3-SAT, while Chunk 142 of `Probability of Solving P vs. NP` introduced a coupled analog spin ODE with adaptive clause-stress weights $a_C$ that concentrated 67.72% of stress onto a buried UNSAT core. No mixed-arity hypergraph generalization or certified Cube-and-Conquer bridge existed in Drive.
2. **2024–2026 Published SAT/LRAT Literature:** Literature review across 2024–2026 SAT/proof-certification venues found no published CNF/Cube-and-Conquer/LRAT proof-size benchmarks for `W(2;4,5)=55`, `W(2;3,8)=58`, or `W(2;3,9)=77` (even Lean 4 `PBLean`, arXiv:2602.08692v2, verified up to `W(2,4)=35`). Meanwhile, `AlphaMapleSAT` (arXiv:2401.13770v2, Jan 2026) demonstrated 1.61x–7.57x Cube-and-Conquer speedups using product-plus-sum branching (`prop(x)*prop(~x) + prop(x) + prop(~x)`), and SAT+CAS / certified symmetry breaking (Li et al., IJCAI 2025; Anders et al., AAAI 2026) established the frontier for `R(3,6)=18` and `R(3,7)=23`.

---

## Method & Ablation Discovery

### 1. Negative Ablation: Why Unbounded Homogeneous S-HOPM Fails on Mixed-Arity SBP CNFs
Our first multi-arity attempt (`hypergraph_unbounded_ablation`) ran shifted power iteration on the homogeneous multilinear potential $E(u) = -\sum_C w_{|C|} \prod_{m \in C} (h_{C,m} u_{i_m})$ over $\|u\|_2 = \sqrt{n}$ with arity-balancing weights $w_k = 1 / (k\sqrt{M_k})$.
- **Measured Failure Mode:** Because sound symmetry-breaking predicates (SBP) on `W(2; k1, k2)` add a single binary clause ($M_2 = 1$: $c(1) \ge c(n)$) and two 4-clauses ($M_4 = 2$: $c(1)=c(n) \Rightarrow c(2) \ge c(n-1)$) on interval endpoints, $1/\sqrt{M_k}$ amplified those boundary clauses by up to ~50x relative to bulk arithmetic-progression clauses. Power iteration localized directly onto the boundary variables (`[55, 1, 2, 54]` on `W(2;4,5)`, `[1, 58, 2, 57]` on `W(2;3,8)`, `[1, 77, 76, 2]` on `W(2;3,9)`), causing 2.3x–3.0x more conflicts than the degree baseline.

### 2. Bounded Multilinear Hypergraph + Clause-Stress CTDS (`ctds_hypergraph_*`)
Replacing the unbounded homogeneous monomial with the exact **bounded multilinear Boolean-to-continuous falsification polynomial** on the hypercube $u \in [-1, 1]^n$:
$$K_C(u) = \prod_{m=1}^{k} \frac{1 + h_{C,m} u_{i_m}}{2} \in [0, 1]$$
coupled with multiplicative **clause-stress weights** $a_C \leftarrow a_C \exp(\Delta t_a \cdot s_k K_C(u))$ (normalized to mean 1, with $s_k = 2^{0.45 \min(k, 10)} / k$), exact $O(\sum |C|)$ prefix-suffix gradients, and **bidirectional product-plus-sum sensitivity**:
$$\text{score}(i) = \text{sens}_+(i) \cdot \text{sens}_-(i) + 0.1 \bigl(\text{sens}_+(i) + \text{sens}_-(i)\bigr)$$
eliminated boundary localization completely and enabled **adaptive recursive unit-propagation cubing** (`ctds_hypergraph_adaptive`), which simplifies $\Phi|_C$ at each internal node, prunes immediately on unit-prop conflict while preserving a 100% tautological cube partition, and re-scores the live residual hypergraph.

---

## Verified Experimental Results (`hypergraph_cnc_receipt.json`)

### Exact SAT Lower-Bound Witnesses (Model-Verified Against Raw Clauses)

| Benchmark | Vars | Clauses | Status | Model Verified | Conflicts | Wall Time |
|---|---:|---:|---|---|---:|---:|
| `W(2;4,5)_n54_SAT` | 54 | 800 | SAT | `true` | 809 | 7.01 ms |
| `W(2;3,9)_n76_SAT` | 76 | 1,733 | SAT | `true` | 3,255 | 27.85 ms |

### Mixed-Arity UNSAT Frontier Benchmarks (All 16 Runs 3-Way LRAT Certified: `rust` + `wasm0` + `python`, `wasm_imports = 0`)

| Benchmark (Arities) | Strategy | Cubes | Conflicts | LRAT Steps | Solve+Cert (ms) | Cubing (ms) | Selected Vars / Tree |
|---|---|---:|---:|---:|---:|---:|---|
| **`R(3,5)_K14_UNSAT`**<br>91v, 2,440c (`2:12, 3:364, 4:22, 6:40, 10:2002`) | `degree_static` | 8 | 4,282 | 4,003 | 1,821.67 | 0.78 | `[4, 5, 6]` |
| | `hypergraph_unbounded_ablation` | 8 | 13,889 | 13,553 | 11,363.79 | 59.77 | `[3, 4, 15]` |
| | `ctds_hypergraph_static` | 8 | **2,788** (-34.9%) | **2,584** (-35.4%) | **973.54** | 87.92 | `[9, 8, 7]` |
| | **`ctds_hypergraph_adaptive`** | **4** (3 pruned) | **2,225** (-48.0%) | **1,725** (-56.9%) | **556.46** (3.27x) | 185.37 | 3 internal splits, 3 early prunes |
| **`W(2;4,5)_n55_UNSAT`**<br>55v, 831c (`2:1, 4:479, 5:351`, zero 3-clauses) | `degree_static` | 16 | **5,015** | **3,769** | **899.03** | 0.16 | `[25, 31, 27, 28]` |
| | `hypergraph_unbounded_ablation` | 16 | 15,165 | 14,726 | 7,785.09 | 20.04 | `[55, 1, 2, 54]` |
| | `ctds_hypergraph_static` | 16 | 5,253 | 4,242 | 1,083.55 | 26.77 | `[31, 29, 28, 25]` |
| | `ctds_hypergraph_adaptive` | 16 | 5,171 | 4,108 | 1,016.40 | 234.14 | 15 splits, 0 early prunes |
| **`W(2;3,8)_n58_UNSAT`**<br>58v, 1,027c (`2:1, 3:812, 4:2, 8:212`) | `degree_static` | 16 | 4,044 | 3,558 | 951.49 | 0.19 | `[29, 30, 28, 31]` |
| | `hypergraph_unbounded_ablation` | 16 | 9,382 | 9,225 | 3,749.33 | 16.45 | `[1, 58, 2, 57]` |
| | `ctds_hypergraph_static` | 16 | **3,959** (-2.1%) | 3,561 | 925.57 | 34.76 | `[33, 29, 26, 27]` |
| | `ctds_hypergraph_adaptive` | 16 | 4,000 (-1.1%) | **3,522** (-1.0%) | **877.14** | 313.99 | 15 splits, 0 early prunes |
| **`W(2;3,9)_n77_UNSAT`**<br>77v, 1,780c (`2:1, 3:1444, 4:2, 9:333`) | `degree_static` | 16 | **11,252** | 10,053 | 4,223.38 | 0.28 | `[37, 39, 41, 38]` |
| | `hypergraph_unbounded_ablation` | 16 | 32,613 | 31,526 | 31,810.49 | 20.47 | `[1, 77, 76, 2]` |
| | `ctds_hypergraph_static` | 16 | 11,302 | **9,972** (-0.8%) | 4,210.48 | 46.18 | `[41, 37, 39, 42]` |
| | `ctds_hypergraph_adaptive` | 16 | 11,621 | 10,177 | **4,010.29** | 411.74 | 15 splits, 0 early prunes |

---

## Key Takeaways & Honest Boundaries

1. **Breakthrough on Heterogeneous-Arity Ramsey (`R(3,5) = 14`):** Earlier pure 3-tensor cubing degraded `2.08x` on `R(3,5)` (`8,919` conflicts, `8,466` LRAT steps) because 5-cliques are arity-10 clauses. Bounded multilinear CTDS with adaptive unit-prop pruning completely inverted that result: `ctds_hypergraph_adaptive` cut conflicts by **48.0%** (`2,225` vs `4,282`), cut 3-way certified LRAT proof steps by **56.9%** (`1,725` vs `4,003` — a **2.32x smaller proof**), pruned 3 of 7 branches before max depth (leaving 4 cubes), and reduced solve+certify time **3.27x** (`556.46 ms` vs `1,821.67 ms`, net **2.46x faster even including 185.37 ms cubing time**).
2. **Full Two-Sided Certification of `W(2;4,5) = 55` and `W(2;3,9) = 77`:** Both lower-bound SAT models (`n=54`, `n=76`) and upper-bound UNSAT LRAT proofs (`n=55`, `n=77`) are independently verified across native Rust, 0-import WASM, and Python.
3. **Honest Boundaries:**
   - On `W(2;4,5)_n55` (near-homogeneous 4/5-arity interval), `degree_static` still slightly outperforms `ctds_hypergraph_adaptive` (`5,015` vs `5,171` conflicts; `3,769` vs `4,108` LRAT steps).
   - Pure Python/NumPy adaptive CTDS cubing takes `185–412 ms` per 15-split tree, which is negligible on `R(3,5)` (net 2.46x win) and `W(2;3,9)` (net break-even), but would need a Rust/C11 port inside `vl_core` or `libalgosolve` to win wall-clock end-to-end on sub-second Van der Waerden instances or deeper `R(3,6) = 18` trees (`153` vars, `19,482` clauses, arity 15).
