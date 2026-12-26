"""Track 2: Tensor-Leverage vs Lookahead Cube-and-Conquer + 3-Way LRAT Certification.

Compares three Cube-and-Conquer variable-selection cubers:
  1. degree_cuber: syntactic clause-occurrence degree
  2. lookahead_cuber: MARCH-style unit-propagation lookahead product score
  3. tensor_leverage_cuber: 3-tensor S-HOPM injective-norm gradient leverage
     |d/du_i T_Phi(u*, u*, u*)| over the formula's 3-clauses

Certifies UNSAT instances via native Rust + 0-import WASM + Python 3-way LRAT
(`vl.rup_proof.cube_and_conquer_certify_3way`) and verifies SAT models directly,
targeting Stage 31 frontier benchmarks including W(2; 3, 7) = 46 and W(2; 3, 8) = 58.
"""

from __future__ import annotations

import itertools
import sys
import time
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

sys.path.insert(0, r"C:\Users\kross\Downloads\VL-E\The Virtual Layer\python")
sys.path.insert(0, r"C:\Users\kross\Downloads\VL-E\algosolve")

import vl.rup_proof as rp
from algosolve.combinatorial_symbreak import encode_ramsey_cnf, encode_vdw_cnf

from tensor_cubing_lrat.tensor_geometry_sat import (
    build_symmetric_3tensor_from_3clauses,
    shopm_injective_norm,
)


def _unit_propagate_count(
    n_vars: int,
    clauses: Sequence[Sequence[int]],
    assumptions: Sequence[int],
) -> Tuple[int, bool]:
    """Fast pure-Python unit propagation counting forced assignments; returns (forced_count, conflict)."""
    assign: Dict[int, bool] = {}
    forced = 0
    for lit in assumptions:
        v = abs(lit)
        val = lit > 0
        if v in assign:
            if assign[v] != val:
                return forced, True
        else:
            assign[v] = val

    changed = True
    while changed:
        changed = False
        for cl in clauses:
            sat = False
            unassigned = []
            for lit in cl:
                v = abs(lit)
                if v in assign:
                    if assign[v] == (lit > 0):
                        sat = True
                        break
                else:
                    unassigned.append(lit)
            if sat:
                continue
            if not unassigned:
                return forced, True
            if len(unassigned) == 1:
                u = unassigned[0]
                uv = abs(u)
                uval = u > 0
                if uv not in assign:
                    assign[uv] = uval
                    forced += 1
                    changed = True
    return forced, False


def select_split_vars_degree(n_vars: int, clauses: Sequence[Sequence[int]], depth: int) -> List[int]:
    """Select top-depth variables by clause occurrence degree."""
    deg = [0] * (n_vars + 1)
    for cl in clauses:
        for lit in cl:
            deg[abs(lit)] += 1
    ranked = sorted(range(1, n_vars + 1), key=lambda v: (-deg[v], v))
    return ranked[:depth]


def select_split_vars_lookahead(n_vars: int, clauses: Sequence[Sequence[int]], depth: int) -> List[int]:
    """MARCH-style unit-propagation lookahead product score: (1 + p(+v)) * (1 + p(-v))."""
    scores = []
    for v in range(1, n_vars + 1):
        p_pos, c_pos = _unit_propagate_count(n_vars, clauses, [v])
        p_neg, c_neg = _unit_propagate_count(n_vars, clauses, [-v])
        if c_pos or c_neg:
            score = 10_000_000 + p_pos + p_neg
        else:
            score = (1 + p_pos) * (1 + p_neg) + 0.1 * (p_pos + p_neg)
        scores.append((score, v))
    scores.sort(key=lambda x: (-x[0], x[1]))
    return [v for _, v in scores[:depth]]


def select_split_vars_tensor_leverage(
    n_vars: int,
    clauses: Sequence[Sequence[int]],
    depth: int,
) -> List[int]:
    """Select top-depth variables by 3-tensor S-HOPM gradient leverage |d/du_i T(u*, u*, u*)|."""
    three_clauses = [cl for cl in clauses if len(cl) == 3]
    if not three_clauses:
        return select_split_vars_degree(n_vars, clauses, depth)
    t_sym = build_symmetric_3tensor_from_3clauses(n_vars, three_clauses)
    _, u_star, _ = shopm_injective_norm(t_sym, n_starts=12, n_iters=50, seed=2026)
    grad = np.abs(np.einsum("ijk,j,k->i", t_sym, u_star, u_star))
    ranked = sorted(range(1, n_vars + 1), key=lambda v: (-float(grad[v - 1]), v))
    return ranked[:depth]


def build_complete_cubes(split_vars: Sequence[int]) -> List[List[int]]:
    """Build all 2^d complete, mutually disjoint cubes over split_vars."""
    cubes: List[List[int]] = []
    for signs in itertools.product((1, -1), repeat=len(split_vars)):
        cubes.append([int(v * s) for v, s in zip(split_vars, signs)])
    return cubes


def benchmark_combinatorial_cnc() -> Dict[str, Any]:
    """Run head-to-head cubing & 3-way LRAT certification across Stage 31+ targets."""
    sat_witnesses = []
    for label, builder in [
        ("W(2;3,6)_n31_SAT", lambda: encode_vdw_cnf(31, 3, 6)[:2]),
        ("W(2;4,4)_n34_SAT", lambda: encode_vdw_cnf(34, 4, 4)[:2]),
        ("W(2;3,7)_n45_SAT", lambda: encode_vdw_cnf(45, 3, 7)[:2]),
        ("W(2;3,8)_n57_SAT", lambda: encode_vdw_cnf(57, 3, 8)[:2]),
        ("R(3,5)_K13_SAT", lambda: encode_ramsey_cnf(13, 3, 5)[:2]),
    ]:
        t0 = time.perf_counter()
        n_vars, clauses = builder()
        cert = rp.solve_and_certify_cnf_3way(n_vars, clauses, include_wasm=False)
        ok_model = rp.verify_cnf_model_raw(n_vars, clauses, cert["model"]) if cert["status"] == "SAT" else False
        sat_witnesses.append({
            "benchmark": label,
            "n_vars": n_vars,
            "n_clauses": len(clauses),
            "status": cert["status"],
            "model_verified": bool(ok_model),
            "conflicts": cert.get("conflicts", 0),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        })

    unsat_targets = [
        ("W(2;3,6)_n32_UNSAT", encode_vdw_cnf(32, 3, 6)[:2], 3),
        ("W(2;4,4)_n35_UNSAT", encode_vdw_cnf(35, 4, 4)[:2], 3),
        ("R(3,5)_K14_UNSAT", encode_ramsey_cnf(14, 3, 5)[:2], 3),
        ("W(2;3,7)_n46_UNSAT", encode_vdw_cnf(46, 3, 7)[:2], 4),
        ("W(2;3,8)_n58_UNSAT", encode_vdw_cnf(58, 3, 8)[:2], 4),
    ]

    cubers = {
        "degree": select_split_vars_degree,
        "lookahead": select_split_vars_lookahead,
        "tensor_leverage": select_split_vars_tensor_leverage,
    }

    cnc_results = []
    for label, (n_vars, clauses), depth in unsat_targets:
        entry: Dict[str, Any] = {
            "benchmark": label,
            "n_vars": n_vars,
            "n_clauses": len(clauses),
            "cube_depth": depth,
            "num_cubes": 1 << depth,
            "strategies": {},
        }
        for cname, cfunc in cubers.items():
            t0 = time.perf_counter()
            split_vars = cfunc(n_vars, clauses, depth)
            t_cube_ms = (time.perf_counter() - t0) * 1000.0
            cubes = build_complete_cubes(split_vars)

            t1 = time.perf_counter()
            res = rp.cube_and_conquer_certify_3way(
                n_vars,
                clauses,
                cubes,
                max_conflicts_per_cube=500_000,
                max_workers=4,
                include_wasm=True,
                emit_lrat=True,
            )
            t_solve_ms = (time.perf_counter() - t1) * 1000.0
            lrat_info = res.get("lrat") or {}

            entry["strategies"][cname] = {
                "split_vars": split_vars,
                "cubing_ms": round(t_cube_ms, 2),
                "solve_and_certify_ms": round(t_solve_ms, 2),
                "status": res.get("status"),
                "certified": bool(res.get("certified", False)),
                "tautological_partition_certified": bool(res.get("tautological_partition_certified", False)),
                "cubes_refuted": int(res.get("cubes_refuted", 0)),
                "cubes_total": int(res.get("cubes_total", len(cubes))),
                "rup_verified_3way": bool(res.get("rup_verified_3way", False)),
                "verifiers_passed": list(res.get("verifiers_passed", [])),
                "wasm_imports": int(res.get("wasm_imports", -1)),
                "total_conflicts": int(res.get("total_conflicts", 0)),
                "total_propagations": int(res.get("total_propagations", 0)),
                "core_formula_clauses": int(res.get("core_formula_clauses", 0)),
                "trimmed_proof_steps": int(res.get("trimmed_proof_steps", 0)),
                "lrat_verified_3way": bool(lrat_info.get("lrat_verified_3way", False)),
                "lrat_steps": int(lrat_info.get("lrat_steps", 0)),
                "lrat_total_hints": int(lrat_info.get("total_hints", 0)),
                "lrat_sha256": lrat_info.get("lrat_sha256"),
                "lrat_verify_ms": {
                    "rust": lrat_info.get("rust_verify_ms"),
                    "wasm0": lrat_info.get("wasm_verify_ms"),
                    "python": lrat_info.get("python_verify_ms"),
                },
            }
        cnc_results.append(entry)

    return {
        "sat_lower_bound_witnesses": sat_witnesses,
        "unsat_cube_and_conquer_3way_lrat": cnc_results,
    }


def run_track2() -> Dict[str, Any]:
    t0 = time.perf_counter()
    res = benchmark_combinatorial_cnc()
    res["elapsed_seconds"] = round(time.perf_counter() - t0, 3)
    return res


if __name__ == "__main__":
    import json
    print(json.dumps(run_track2(), indent=2))
