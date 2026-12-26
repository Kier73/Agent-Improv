# Ramsey `R(3,6) = 18`: Certified Lower Bound, Base-Lemma 3-Way LRAT Chain & 2-Level Decomposition

## Overview

This module establishes the certified lower bound `R(3,6) > 17`, a pure unsymmetry-broken 3-way LRAT proof of the base lemma `R(3,4) <= 9` (which algebraically yields `R(3,5) <= 14` via Erdős–Szekeres), and an exact 2-level sound vertex-degree reduction of `R(3,6) <= 18` with bounded solver probes on `vl_core.dll` (`python -m certified_ramsey_r36.certify_r36`, receipt in `ramsey_r36_receipt.json`).

## Verified Results

1. **Lower Bound `R(3,6) > 17` (CERTIFIED SAT):**
   - Base $K_{17}$ CNF (`136` edge vars, `13,056` clauses): SAT in `832` conflicts (`105.95 ms`).
   - Independently verified both on CNF and directly on the $17 \times 17$ adjacency matrix: `41` red edges, `95` blue edges, vertex red degrees in `[4, 5]`, `0` red $K_3$, `0` blue $K_6$.
2. **Base Lemma `R(3,4) <= 9` (3-WAY LRAT CERTIFIED):**
   - Pure base $K_9$ CNF (`36` vars, `210` clauses, zero SBPs): UNSAT in `11,470` conflicts, `11,286` LRAT steps (`7,021.48 ms`), unanimously verified across Rust (`vl_core.dll`), 0-import WebAssembly (`vl_wasm.wasm`, `wasm_imports = 0`), and Python.
   - **Algebraic Corollary (`R(3,5) <= 14`):** In any $(3,5)$-coloring of $K_{14}$, vertex 1 has red degree $d' \ge 5$ (forcing blue $K_5$ in $N_R(1)$) or $d' \le 4$ (leaving $|N_B(1)| = 13 - d' \ge 9 = R(3,4)$, contradicting the certified lemma).
3. **Exhaustive 2-Level Sound Decomposition of `R(3,6) <= 18` (`153` vars, `19,380` base clauses):**
   - Vertex 1 red degree $d_1 \ge 6 \implies$ blue $K_6$ in $N_R(1)$; $d_1 \le 3 \implies |N_B(1)| \ge 14 = R(3,5)$. Thus $d_1 \in \{4, 5\}$.
   - Choosing $w = d_1 + 2 \in N_B(1)$ with red degree $d_2 = |N_R(w) \cap N_B(1)|$: $d_2 \ge 5 \implies$ blue $K_5$ in $N_B(1)$; $|N_B(w) \cap N_B(1)| \ge 9 = R(3,4) \implies$ contradiction with `R(3,4) <= 9`.
   - Exactly **3 residual cases** survive across all of $K_{18}$:
     - `case_d4_d2_4`: `112` residual vars, `10,030` clauses (`41` edges fixed) -> `UNKNOWN` at `30,001` conflicts (`574.5 ms`).
     - `case_d5_d2_3`: `112` residual vars, `10,186` clauses (`41` edges fixed) -> `UNKNOWN` at `30,001` conflicts (`825.63 ms`).
     - `case_d5_d2_4`: `109` residual vars, `9,660` clauses (`44` edges fixed) -> `UNKNOWN` at `30,001` conflicts.

## Honest Solver Boundary

While `vl_core.dll` runs fast (`~36k–52k` conflicts/s on these 10k-clause residual CNFs), a lightweight pure-CDCL engine without inprocessing, clause subsumption, or bounded variable elimination does not close the 3 high-arity $K_{18}$ residual subproblems within 30k conflicts (whereas CaDiCaL 3.0 with `--no-factor` solves full $R(3,6)$ in ~17 s per Duggan et al.).
