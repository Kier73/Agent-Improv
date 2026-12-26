"""Sound Clause-Abstraction CEGAR with Full-Formula 3-Way LRAT Certification.

Soundness guarantee:
  - Every active clause subset S_t is strictly a subset of the original formula Phi.
  - If S_t is UNSAT, its trimmed LRAT proof is independently certified 3-way
    (native Rust vl_core.dll + 0-import WebAssembly vl_wasm.wasm + pure Python)
    AND every clause of S_t is verified to belong to Phi. Because S_t subseteq Phi,
    UNSAT(S_t) mathematically implies UNSAT(Phi) with zero trust in the CEGAR loop.
  - If S_t is SAT with model M_t, we scan Phi \\ S_t for violated clauses:
      * If 0 clauses are violated, M_t is independently verified against all of Phi.
      * Otherwise, the highest-priority violated clauses are added to S_{t+1}.
"""

from __future__ import annotations

import os
import sys
import time
from typing import Any, Dict, List, Sequence

import numpy as np

VLE_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in [
    os.path.join(VLE_ROOT, "The Virtual Layer", "python"),
    os.path.join(VLE_ROOT, "algosolve"),
]:
    if p not in sys.path:
        sys.path.insert(0, p)

import vl.rup_proof as rp


def _clause_priority_degree(n_vars: int, clauses: Sequence[Sequence[int]]) -> np.ndarray:
    """Syntactic baseline: average variable degree divided by clause length."""
    deg = np.zeros(n_vars + 1, dtype=np.float64)
    for cl in clauses:
        for lit in cl:
            deg[abs(lit)] += 1.0
    scores = np.zeros(len(clauses), dtype=np.float64)
    for i, cl in enumerate(clauses):
        if cl:
            scores[i] = sum(deg[abs(lit)] for lit in cl) / float(len(cl) * len(cl))
    return scores


def _find_violated_clauses(
    clauses: Sequence[Sequence[int]],
    active_mask: Sequence[bool],
    model: Sequence[int],
) -> List[int]:
    """Return indices of inactive clauses falsified by the 0/1 model assignment."""
    violated: List[int] = []
    for idx, cl in enumerate(clauses):
        if active_mask[idx]:
            continue
        sat = False
        for lit in cl:
            val = model[abs(lit) - 1]
            if (lit > 0 and val == 1) or (lit < 0 and val == 0):
                sat = True
                break
        if not sat:
            violated.append(idx)
    return violated


def run_sound_cegar_lrat(
    n_vars: int,
    clauses: Sequence[Sequence[int]],
    clause_scores: np.ndarray,
    *,
    init_frac: float = 0.12,
    min_init_clauses: int = 32,
    batch_add: int = 48,
    max_rounds: int = 120,
    max_conflicts_per_round: int = 80_000,
    total_conflict_budget: int = 300_000,
    verify_final_3way_lrat: bool = True,
) -> Dict[str, Any]:
    """Run clause-abstraction CEGAR guided by clause_scores and certify UNSAT 3-way."""
    t_start = time.perf_counter()
    m = len(clauses)
    if m == 0:
        return {"status": "SAT", "cegar_rounds": 0, "total_conflicts": 0}

    ranked = np.argsort(-clause_scores, kind="mergesort")
    active_mask = [False] * m
    active_indices: List[int] = []

    for idx, cl in enumerate(clauses):
        if len(cl) <= 1:
            active_mask[idx] = True
            active_indices.append(idx)

    target_init = min(m, max(min_init_clauses, int(round(m * init_frac))))
    for idx in ranked:
        if len(active_indices) >= target_init:
            break
        i_idx = int(idx)
        if not active_mask[i_idx]:
            active_mask[i_idx] = True
            active_indices.append(i_idx)

    total_conflicts = 0
    cegar_rounds = 0
    t_cdcl_ms = 0.0
    t_cert_ms = 0.0

    for _round in range(max_rounds):
        cegar_rounds += 1
        rem_budget = max(1, total_conflict_budget - total_conflicts)
        round_cap = min(max_conflicts_per_round, rem_budget)
        subset_clauses = [list(clauses[i]) for i in active_indices]

        t0 = time.perf_counter()
        res = rp.solve_cnf_rup_rust(n_vars, subset_clauses, max_conflicts=round_cap)
        t_cdcl_ms += (time.perf_counter() - t0) * 1000.0
        total_conflicts += int(res.get("conflicts", 0))
        st = res.get("status", "UNKNOWN")

        if st == "UNSAT":
            full_set = {tuple(cl) for cl in clauses}
            subset_verified = all(tuple(cl) in full_set for cl in subset_clauses)
            lrat_ok = False
            lrat_steps = 0
            lrat_hints = 0
            lrat_sha256 = ""
            wasm_imports = -1
            verifiers_passed: List[str] = []
            core_formula_clauses = 0

            if verify_final_3way_lrat:
                t1 = time.perf_counter()
                cert = rp.cube_and_conquer_certify_3way(
                    n_vars,
                    subset_clauses,
                    [[]],
                    max_conflicts_per_cube=max(round_cap, 200_000),
                    max_workers=1,
                    include_wasm=True,
                    emit_lrat=True,
                )
                t_cert_ms = (time.perf_counter() - t1) * 1000.0
                lrat_info = cert.get("lrat") or {}
                lrat_ok = bool(lrat_info.get("lrat_verified_3way", False))
                lrat_steps = int(lrat_info.get("lrat_steps", 0))
                lrat_hints = int(lrat_info.get("total_hints", 0))
                lrat_sha256 = str(lrat_info.get("lrat_sha256", ""))
                wasm_imports = int(cert.get("wasm_imports", -1))
                verifiers_passed = list(cert.get("verifiers_passed", []))
                core_formula_clauses = int(cert.get("core_formula_clauses", 0))

            return {
                "status": "UNSAT",
                "subset_soundness_verified": bool(subset_verified),
                "lrat_verified_3way": bool(lrat_ok),
                "verifiers_passed": verifiers_passed,
                "wasm_imports": wasm_imports,
                "cegar_rounds": cegar_rounds,
                "active_clauses_final": len(active_indices),
                "total_formula_clauses": m,
                "clause_fraction_used": round(len(active_indices) / float(m), 4),
                "core_formula_clauses": core_formula_clauses,
                "total_conflicts": total_conflicts,
                "lrat_steps": lrat_steps,
                "lrat_total_hints": lrat_hints,
                "lrat_sha256": lrat_sha256,
                "cdcl_search_ms": round(t_cdcl_ms, 2),
                "final_3way_cert_ms": round(t_cert_ms, 2),
                "total_wall_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
            }

        if st == "SAT":
            model = res.get("model") or []
            violated = _find_violated_clauses(clauses, active_mask, model)
            if not violated:
                full_ok = rp.verify_cnf_model_raw(n_vars, [list(c) for c in clauses], model)
                return {
                    "status": "SAT",
                    "model_verified": bool(full_ok),
                    "cegar_rounds": cegar_rounds,
                    "active_clauses_final": len(active_indices),
                    "total_formula_clauses": m,
                    "clause_fraction_used": round(len(active_indices) / float(m), 4),
                    "total_conflicts": total_conflicts,
                    "total_wall_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
                }
            violated.sort(key=lambda idx: -float(clause_scores[idx]))
            for idx in violated[:batch_add]:
                active_mask[idx] = True
                active_indices.append(idx)
            if total_conflicts >= total_conflict_budget:
                break
        else:
            if total_conflicts >= total_conflict_budget:
                break
            added = 0
            for idx in ranked:
                i_idx = int(idx)
                if not active_mask[i_idx]:
                    active_mask[i_idx] = True
                    active_indices.append(i_idx)
                    added += 1
                    if added >= batch_add * 2:
                        break
            if added == 0:
                break

    return {
        "status": "UNKNOWN",
        "cegar_rounds": cegar_rounds,
        "active_clauses_final": len(active_indices),
        "total_formula_clauses": m,
        "clause_fraction_used": round(len(active_indices) / float(m), 4),
        "total_conflicts": total_conflicts,
        "total_wall_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
    }


def run_full_formula_baseline(
    n_vars: int,
    clauses: Sequence[Sequence[int]],
    max_conflicts: int = 300_000,
) -> Dict[str, Any]:
    """Direct full-formula CDCL + 3-way LRAT certification baseline."""
    t0 = time.perf_counter()
    cert = rp.cube_and_conquer_certify_3way(
        n_vars,
        [list(c) for c in clauses],
        [[]],
        max_conflicts_per_cube=max_conflicts,
        max_workers=1,
        include_wasm=True,
        emit_lrat=True,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    lrat_info = cert.get("lrat") or {}
    return {
        "status": str(cert.get("status", "UNKNOWN")),
        "lrat_verified_3way": bool(lrat_info.get("lrat_verified_3way", False)),
        "verifiers_passed": list(cert.get("verifiers_passed", [])),
        "wasm_imports": int(cert.get("wasm_imports", -1)),
        "active_clauses_final": len(clauses),
        "total_formula_clauses": len(clauses),
        "clause_fraction_used": 1.0,
        "core_formula_clauses": int(cert.get("core_formula_clauses", 0)),
        "total_conflicts": int(cert.get("total_conflicts", 0)),
        "lrat_steps": int(lrat_info.get("lrat_steps", 0)),
        "lrat_total_hints": int(lrat_info.get("total_hints", 0)),
        "lrat_sha256": str(lrat_info.get("lrat_sha256", "")),
        "total_wall_ms": round(elapsed_ms, 2),
    }
