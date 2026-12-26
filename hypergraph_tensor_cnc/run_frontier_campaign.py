"""Stage 31+ mixed-arity frontier Cube-and-Conquer + 3-way LRAT certification campaign.

Benchmarks 4 cubing strategies across mixed-arity combinatorial UNSAT benchmarks:
  - degree_static:                static top-d variable occurrence degree baseline
  - hypergraph_unbounded_ablation: unbounded S-HOPM ablation on ||u||_2=sqrt(n)
  - ctds_hypergraph_static:       bounded multilinear hypergraph + clause-stress CTDS
  - ctds_hypergraph_adaptive:     adaptive recursive unit-prop tree with live CTDS leverage

Every UNSAT run produces a complete tautological cube partition and a stitched
trimmed LRAT proof independently certified by all 3 verifiers:
  1. Native Rust vl_core.dll (rust)
  2. Pure Python LRAT verifier (python)
  3. 0-import WebAssembly vl_wasm.wasm (wasm0, wasm_imports == 0)
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter
from typing import Any, Dict, List, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VLE_ROOT = os.path.dirname(ROOT)
for p in [
    ROOT,
    os.path.join(VLE_ROOT, "algosolve"),
    os.path.join(VLE_ROOT, "The Virtual Layer", "python"),
]:
    if p not in sys.path:
        sys.path.insert(0, p)

import vl.rup_proof as rp
from algosolve.combinatorial_symbreak import encode_ramsey_cnf, encode_vdw_cnf, solve_vdw

from hypergraph_tensor_cnc.multi_arity_cuber import (
    build_adaptive_ctds_cubes,
    build_static_cubes,
    select_split_vars_ctds_static,
    select_split_vars_degree,
    select_split_vars_hypergraph_static,
)


def _clause_arity_hist(clauses: Sequence[Sequence[int]]) -> Dict[str, int]:
    c = Counter(len(cl) for cl in clauses)
    return {str(k): int(c[k]) for k in sorted(c.keys())}


def _verify_vdw_sat_witness(name: str, n: int, k1: int, k2: int) -> Dict[str, Any]:
    t0 = time.perf_counter()
    n_vars, clauses, _ = encode_vdw_cnf(n, k1, k2, sym_break=True)
    cert = rp.solve_and_certify_cnf_3way(n_vars, clauses, include_wasm=False)
    ok_model = rp.verify_cnf_model_raw(n_vars, clauses, cert["model"]) if cert["status"] == "SAT" else False
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "benchmark": name,
        "n_vars": int(n_vars),
        "n_clauses": int(len(clauses)),
        "status": str(cert["status"]),
        "model_verified": bool(ok_model),
        "conflicts": int(cert.get("conflicts", 0)),
        "elapsed_ms": round(elapsed_ms, 2),
    }


def _run_certified_cnc(
    n_vars: int,
    clauses: List[List[int]],
    cubes: List[List[int]],
    max_conflicts_per_cube: int = 500_000,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    res = rp.cube_and_conquer_certify_3way(
        n_vars,
        clauses,
        cubes,
        max_conflicts_per_cube=max_conflicts_per_cube,
        max_workers=4,
        include_wasm=True,
        emit_lrat=True,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    lrat_info = res.get("lrat") or {}
    return {
        "solve_and_certify_ms": round(elapsed_ms, 2),
        "status": res["status"],
        "certified": bool(res["certified"]),
        "tautological_partition_certified": bool(res["tautological_partition_certified"]),
        "cubes_refuted": int(res["cubes_refuted"]),
        "cubes_total": int(res["cubes_total"]),
        "rup_verified_3way": bool(res["rup_verified_3way"]),
        "verifiers_passed": list(res["verifiers_passed"]),
        "wasm_imports": int(res["wasm_imports"]),
        "total_conflicts": int(res["total_conflicts"]),
        "total_propagations": int(res["total_propagations"]),
        "core_formula_clauses": int(res["core_formula_clauses"]),
        "trimmed_proof_steps": int(res["trimmed_proof_steps"]),
        "lrat_verified_3way": bool(lrat_info.get("lrat_verified_3way", False)),
        "lrat_steps": int(lrat_info.get("lrat_steps", 0)),
        "lrat_total_hints": int(lrat_info.get("total_hints", 0)),
        "lrat_sha256": str(lrat_info.get("lrat_sha256", "")),
        "lrat_verify_ms": {
            "rust": lrat_info.get("rust_verify_ms"),
            "wasm0": lrat_info.get("wasm_verify_ms"),
            "python": lrat_info.get("python_verify_ms"),
        },
    }


def main() -> None:
    t_all = time.perf_counter()

    # 1. Exact SAT lower-bound witnesses
    sat_witnesses: List[Dict[str, Any]] = [
        _verify_vdw_sat_witness("W(2;4,5)_n54_SAT", 54, 4, 5),
        _verify_vdw_sat_witness("W(2;3,9)_n76_SAT", 76, 3, 9),
    ]

    # 2. Mixed-arity UNSAT frontier benchmarks
    n_r35, cl_r35, _ = encode_ramsey_cnf(14, 3, 5)
    n_w45, cl_w45, _ = encode_vdw_cnf(55, 4, 5)
    n_w38, cl_w38, _ = encode_vdw_cnf(58, 3, 8)
    n_w39, cl_w39, _ = encode_vdw_cnf(77, 3, 9)

    benchmarks = [
        ("R(3,5)_K14_UNSAT", n_r35, cl_r35, 3),
        ("W(2;4,5)_n55_UNSAT", n_w45, cl_w45, 4),
        ("W(2;3,8)_n58_UNSAT", n_w38, cl_w38, 4),
        ("W(2;3,9)_n77_UNSAT", n_w39, cl_w39, 4),
    ]

    unsat_results: List[Dict[str, Any]] = []
    for name, n_vars, clauses, depth in benchmarks:
        entry: Dict[str, Any] = {
            "benchmark": name,
            "n_vars": n_vars,
            "n_clauses": len(clauses),
            "clause_arities": _clause_arity_hist(clauses),
            "max_depth": depth,
            "strategies": {},
        }

        # Strategy A: static degree baseline
        t0 = time.perf_counter()
        deg_vars = select_split_vars_degree(n_vars, clauses, depth)
        deg_cubes = build_static_cubes(deg_vars)
        deg_ms = (time.perf_counter() - t0) * 1000.0
        deg_res = _run_certified_cnc(n_vars, clauses, deg_cubes)
        deg_res["cubing_ms"] = round(deg_ms, 2)
        deg_res["split_vars"] = deg_vars
        entry["strategies"]["degree_static"] = deg_res

        # Strategy B: unbounded S-HOPM ablation
        t0 = time.perf_counter()
        unb_vars = select_split_vars_hypergraph_static(n_vars, clauses, depth)
        unb_cubes = build_static_cubes(unb_vars)
        unb_ms = (time.perf_counter() - t0) * 1000.0
        unb_res = _run_certified_cnc(n_vars, clauses, unb_cubes)
        unb_res["cubing_ms"] = round(unb_ms, 2)
        unb_res["split_vars"] = unb_vars
        entry["strategies"]["hypergraph_unbounded_ablation"] = unb_res

        # Strategy C: bounded multilinear hypergraph + clause-stress CTDS (static)
        t0 = time.perf_counter()
        ctds_vars = select_split_vars_ctds_static(n_vars, clauses, depth)
        ctds_cubes = build_static_cubes(ctds_vars)
        ctds_ms = (time.perf_counter() - t0) * 1000.0
        ctds_res = _run_certified_cnc(n_vars, clauses, ctds_cubes)
        ctds_res["cubing_ms"] = round(ctds_ms, 2)
        ctds_res["split_vars"] = ctds_vars
        entry["strategies"]["ctds_hypergraph_static"] = ctds_res

        # Strategy D: bounded multilinear CTDS (adaptive recursive unit-prop tree)
        t0 = time.perf_counter()
        ad_cubes, ad_stats = build_adaptive_ctds_cubes(n_vars, clauses, depth)
        ad_ms = (time.perf_counter() - t0) * 1000.0
        ad_res = _run_certified_cnc(n_vars, clauses, ad_cubes)
        ad_res["cubing_ms"] = round(ad_ms, 2)
        ad_res["tree_stats"] = ad_stats
        entry["strategies"]["ctds_hypergraph_adaptive"] = ad_res

        unsat_results.append(entry)

    receipt = {
        "schema": "vl.hypergraph-tensor-cnc-lrat.v2",
        "total_elapsed_seconds": round(time.perf_counter() - t_all, 3),
        "sat_lower_bound_witnesses": sat_witnesses,
        "unsat_mixed_arity_frontier": unsat_results,
    }

    out_path = os.path.join(ROOT, "hypergraph_tensor_cnc", "hypergraph_cnc_receipt.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2)

    # Strict assertions: every SAT witness verified, every UNSAT proof 3-way LRAT verified with 0 WASM imports
    for sw in sat_witnesses:
        assert sw["model_verified"] is True, f"SAT verification failed: {sw['benchmark']}"
    for ur in unsat_results:
        for sname, sres in ur["strategies"].items():
            assert sres["certified"] is True, f"Not certified: {ur['benchmark']} / {sname}"
            assert sres["tautological_partition_certified"] is True
            assert sres["lrat_verified_3way"] is True
            assert sres["wasm_imports"] == 0
            assert set(sres["verifiers_passed"]) == {"rust", "python", "wasm0"}

    print(f"ALL FRONTIER ASSERTIONS PASSED in {receipt['total_elapsed_seconds']}s")
    for ur in unsat_results:
        print(f"\n=== {ur['benchmark']} (vars={ur['n_vars']}, clauses={ur['n_clauses']}, arities={ur['clause_arities']}) ===")
        for sname, sres in ur["strategies"].items():
            extra = f"vars={sres['split_vars']}" if "split_vars" in sres else f"tree={sres['tree_stats']}"
            print(
                f"  {sname:30s} | confl={sres['total_conflicts']:6d} | lrat_steps={sres['lrat_steps']:6d} | "
                f"solve={sres['solve_and_certify_ms']:8.2f}ms | cube={sres['cubing_ms']:6.2f}ms | {extra}"
            )


if __name__ == "__main__":
    main()
