"""Cold-start campaign: CTDS Core Localization + Sound CEGAR 3-Way LRAT Certification.

Track 1 — Buried Combinatorial UNSAT Cores in Large Planted-SAT 3-SAT Noise:
  Scales continuous-time clause-stress UNSAT core sensing from n=12 to n=100..200
  (545..2,329 clauses) and benchmarks full-formula CDCL vs random/degree/CTDS CEGAR.

Track 2 — Pure Combinatorial Mixed-Arity Frontier (No Decoys):
  Tests whether CTDS-seeded clause-abstraction CEGAR extracts minimal UNSAT clause
  subsets and accelerates 3-way LRAT certification on R(3,5)=14, W(2;4,5)=55,
  W(2;3,8)=58, W(2;3,9)=77, plus an honest stretch probe on R(3,6)=18 (19,482 clauses).
"""

from __future__ import annotations

import json
import os
import sys
import time
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VLE_ROOT = os.path.dirname(ROOT)
for p in [
    ROOT,
    os.path.join(VLE_ROOT, "algosolve"),
    os.path.join(VLE_ROOT, "The Virtual Layer", "python"),
]:
    if p not in sys.path:
        sys.path.insert(0, p)

from algosolve.combinatorial_symbreak import encode_ramsey_cnf, encode_vdw_cnf

from ctds_cegar_lrat.ctds_stress_sensor import (
    compute_clause_stress,
    compute_core_localization_metrics,
)
from ctds_cegar_lrat.sound_cegar_lrat import (
    _clause_priority_degree,
    run_full_formula_baseline,
    run_sound_cegar_lrat,
)


def encode_php_cnf(n_pigeons: int, n_holes: int) -> Tuple[int, List[List[int]]]:
    """Standard Pigeonhole Principle PHP(n_pigeons, n_holes) CNF (UNSAT when pigeons > holes)."""
    def var(p: int, h: int) -> int:
        return p * n_holes + h + 1

    clauses: List[List[int]] = []
    # Every pigeon gets at least one hole
    for p in range(n_pigeons):
        clauses.append([var(p, h) for h in range(n_holes)])
    # No two pigeons share a hole
    for h in range(n_holes):
        for p1 in range(n_pigeons):
            for p2 in range(p1 + 1, n_pigeons):
                clauses.append([-var(p1, h), -var(p2, h)])
    return n_pigeons * n_holes, clauses


def build_buried_core_instance(
    core_n_vars: int,
    core_clauses: Sequence[Sequence[int]],
    total_vars: int,
    n_decoy_clauses: int,
    seed: int = 2026,
) -> Tuple[int, List[List[int]], List[bool]]:
    """Bury a combinatorial UNSAT core inside planted-satisfiable random 3-SAT noise.

    Variables 1..total_vars are randomly permuted so the core has NO syntactic ID bias.
    Decoy 3-clauses are generated over all variables with a fixed planted assignment
    on the non-core variables (and at least one satisfied decoy literal), guaranteeing
    the decoy background is 100% satisfiable and the buried core is the sole UNSAT cause.
    """
    rng = np.random.default_rng(seed)
    perm = rng.permutation(total_vars) + 1  # 1-indexed random permutation
    core_var_map = {v: int(perm[v - 1]) for v in range(1, core_n_vars + 1)}
    decoy_vars = [int(perm[i]) for i in range(core_n_vars, total_vars)]
    planted = {v: bool(rng.integers(0, 2)) for v in decoy_vars}

    clauses: List[List[int]] = []
    is_core: List[bool] = []

    for cl in core_clauses:
        mapped = [core_var_map[abs(lit)] * (1 if lit > 0 else -1) for lit in cl]
        clauses.append(mapped)
        is_core.append(True)

    all_vars = list(range(1, total_vars + 1))
    for _ in range(n_decoy_clauses):
        # Guarantee satisfiability on decoy_vars: pick >= 1 decoy var with planted-true literal,
        # and 2 other distinct vars (can mix with core vars to camouflage degree!)
        v_anchor = int(decoy_vars[int(rng.integers(0, len(decoy_vars)))])
        lit_anchor = v_anchor if planted[v_anchor] else -v_anchor
        others = rng.choice(all_vars, size=2, replace=False)
        while v_anchor in others:
            others = rng.choice(all_vars, size=2, replace=False)
        lits = [lit_anchor]
        for ov in others:
            sgn = 1 if int(rng.integers(0, 2)) == 1 else -1
            lits.append(int(ov) * sgn)
        rng.shuffle(lits)
        clauses.append(lits)
        is_core.append(False)

    # Shuffle clause order so core clauses are scattered uniformly across the CNF
    order = rng.permutation(len(clauses))
    shuf_clauses = [clauses[int(i)] for i in order]
    shuf_is_core = [is_core[int(i)] for i in order]
    return total_vars, shuf_clauses, shuf_is_core


def benchmark_instance(
    name: str,
    n_vars: int,
    clauses: List[List[int]],
    *,
    is_core: Sequence[bool] | None = None,
    init_frac: float = 0.12,
    batch_add: int = 48,
    max_conflicts: int = 250_000,
    seed: int = 2026,
) -> Dict[str, Any]:
    """Run full baseline + random/degree/CTDS-stress CEGAR on one benchmark."""
    entry: Dict[str, Any] = {
        "benchmark": name,
        "n_vars": n_vars,
        "n_clauses": len(clauses),
    }

    # 1. Measure CTDS stress sensing
    t0 = time.perf_counter()
    ctds_scores = compute_clause_stress(n_vars, clauses, n_starts=6, n_steps=40, seed=seed)
    ctds_sense_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    entry["ctds_sense_ms"] = ctds_sense_ms

    if is_core is not None:
        entry["core_localization"] = compute_core_localization_metrics(ctds_scores, is_core)
        deg_scores_tmp = _clause_priority_degree(n_vars, clauses)
        entry["degree_localization"] = compute_core_localization_metrics(deg_scores_tmp, is_core)

    # 2. Full-formula CDCL + 3-way LRAT baseline
    entry["full_formula_cdcl"] = run_full_formula_baseline(n_vars, clauses, max_conflicts=max_conflicts)

    # 3. Random-seeded CEGAR ablation
    rng = np.random.default_rng(seed + 17)
    rand_scores = rng.random(len(clauses))
    entry["cegar_random"] = run_sound_cegar_lrat(
        n_vars, clauses, rand_scores,
        init_frac=init_frac, batch_add=batch_add, total_conflict_budget=max_conflicts,
    )

    # 4. Degree-seeded CEGAR ablation
    deg_scores = _clause_priority_degree(n_vars, clauses)
    entry["cegar_degree"] = run_sound_cegar_lrat(
        n_vars, clauses, deg_scores,
        init_frac=init_frac, batch_add=batch_add, total_conflict_budget=max_conflicts,
    )

    # 5. CTDS-stress-seeded CEGAR
    ctds_cegar = run_sound_cegar_lrat(
        n_vars, clauses, ctds_scores,
        init_frac=init_frac, batch_add=batch_add, total_conflict_budget=max_conflicts,
    )
    ctds_cegar["total_wall_with_sense_ms"] = round(ctds_cegar["total_wall_ms"] + ctds_sense_ms, 2)
    entry["cegar_ctds_stress"] = ctds_cegar
    return entry


def main() -> None:
    t_all = time.perf_counter()

    # =========================================================================
    # TRACK 1: Buried Combinatorial UNSAT Cores in Planted-SAT 3-SAT Noise
    # =========================================================================
    track1: List[Dict[str, Any]] = []

    php5_nv, php5_cl = encode_php_cnf(5, 4)  # 20 vars, 45 clauses
    nv1, cl1, core1 = build_buried_core_instance(php5_nv, php5_cl, total_vars=100, n_decoy_clauses=600, seed=101)
    track1.append(benchmark_instance("Buried_PHP(5,4)_in_600_3SAT", nv1, cl1, is_core=core1, init_frac=0.10, batch_add=32, seed=101))

    r34_nv, r34_cl, _ = encode_ramsey_cnf(9, 3, 4)  # 36 vars, 210 clauses
    nv2, cl2, core2 = build_buried_core_instance(r34_nv, r34_cl, total_vars=120, n_decoy_clauses=1000, seed=102)
    track1.append(benchmark_instance("Buried_R(3,4)_in_1000_3SAT", nv2, cl2, is_core=core2, init_frac=0.12, batch_add=40, seed=102))

    w35_nv, w35_cl, _ = encode_vdw_cnf(22, 3, 5)  # 22 vars, W(2;3,5)=22 is UNSAT
    nv3, cl3, core3 = build_buried_core_instance(w35_nv, w35_cl, total_vars=150, n_decoy_clauses=1500, seed=103)
    track1.append(benchmark_instance("Buried_W(2;3,5)_in_1500_3SAT", nv3, cl3, is_core=core3, init_frac=0.08, batch_add=32, seed=103))

    w36_nv, w36_cl, _ = encode_vdw_cnf(32, 3, 6)  # 32 vars, 329 clauses
    nv4, cl4, core4 = build_buried_core_instance(w36_nv, w36_cl, total_vars=200, n_decoy_clauses=2000, seed=104)
    track1.append(benchmark_instance("Buried_W(2;3,6)_in_2000_3SAT", nv4, cl4, is_core=core4, init_frac=0.10, batch_add=48, seed=104))

    # =========================================================================
    # TRACK 2: Pure Combinatorial Mixed-Arity Frontier (No Decoys)
    # =========================================================================
    track2: List[Dict[str, Any]] = []
    for label, (nv, cl, _), init_f, b_add in [
        ("R(3,5)_K14_UNSAT", encode_ramsey_cnf(14, 3, 5), 0.15, 64),
        ("W(2;4,5)_n55_UNSAT", encode_vdw_cnf(55, 4, 5), 0.20, 48),
        ("W(2;3,8)_n58_UNSAT", encode_vdw_cnf(58, 3, 8), 0.20, 48),
        ("W(2;3,9)_n77_UNSAT", encode_vdw_cnf(77, 3, 9), 0.20, 64),
    ]:
        track2.append(benchmark_instance(label, nv, cl, init_frac=init_f, batch_add=b_add, seed=2026))

    # Stretch frontier probe on R(3,6)_K18 (153 vars, 19,482 clauses, 18,564 arity-15 clauses)
    r36_nv, r36_cl, _ = encode_ramsey_cnf(18, 3, 6)
    t0 = time.perf_counter()
    r36_ctds = compute_clause_stress(r36_nv, r36_cl, n_starts=3, n_steps=20, seed=2026)
    r36_sense_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    r36_probe = {
        "benchmark": "R(3,6)_K18_UNSAT_STRETCH",
        "n_vars": r36_nv,
        "n_clauses": len(r36_cl),
        "ctds_sense_ms": r36_sense_ms,
        "full_formula_cdcl_100k_cap": run_full_formula_baseline(r36_nv, r36_cl, max_conflicts=100_000),
        "cegar_ctds_stress_100k_cap": run_sound_cegar_lrat(
            r36_nv, r36_cl, r36_ctds,
            init_frac=0.06, batch_add=128, max_rounds=80,
            max_conflicts_per_round=50_000, total_conflict_budget=100_000,
        ),
    }

    receipt = {
        "schema": "vl.ctds-cegar-lrat.v1",
        "total_elapsed_seconds": round(time.perf_counter() - t_all, 3),
        "track1_buried_cores": track1,
        "track2_combinatorial_frontier": track2,
        "track2_stretch_r36_probe": r36_probe,
    }

    out_path = os.path.join(ROOT, "ctds_cegar_lrat", "ctds_cegar_receipt.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2)

    # Strict verification assertions for all Track 1 and Track 2 UNSAT proofs
    for group in (track1, track2):
        for item in group:
            assert item["full_formula_cdcl"]["status"] == "UNSAT"
            assert item["full_formula_cdcl"]["lrat_verified_3way"] is True
            assert item["full_formula_cdcl"]["wasm_imports"] == 0
            for key in ("cegar_random", "cegar_degree", "cegar_ctds_stress"):
                r = item[key]
                assert r["status"] == "UNSAT", f"{item['benchmark']} / {key} status={r['status']}"
                assert r["subset_soundness_verified"] is True
                assert r["lrat_verified_3way"] is True
                assert r["wasm_imports"] == 0
                assert set(r["verifiers_passed"]) == {"rust", "python", "wasm0"}

    print(f"ALL CTDS-CEGAR-LRAT ASSERTIONS PASSED in {receipt['total_elapsed_seconds']}s\n")
    print("=== TRACK 1: BURIED UNSAT CORES ===")
    for it in track1:
        cloc = it["core_localization"]
        dloc = it["degree_localization"]
        fb = it["full_formula_cdcl"]
        cr = it["cegar_random"]
        cd = it["cegar_degree"]
        cc = it["cegar_ctds_stress"]
        print(
            f"{it['benchmark']:28s} | CTDS AUROC={cloc['auroc']:.4f} (deg={dloc['auroc']:.4f}, stress_ratio={cloc['mean_stress_ratio']}x)\n"
            f"  full_cdcl : confl={fb['total_conflicts']:6d} | clauses={fb['active_clauses_final']:4d} (100%) | lrat={fb['lrat_steps']:5d} | {fb['total_wall_ms']:7.1f}ms\n"
            f"  cegar_rand: confl={cr['total_conflicts']:6d} | clauses={cr['active_clauses_final']:4d} ({cr['clause_fraction_used']*100:4.1f}%) | lrat={cr['lrat_steps']:5d} | {cr['total_wall_ms']:7.1f}ms | rds={cr['cegar_rounds']}\n"
            f"  cegar_deg : confl={cd['total_conflicts']:6d} | clauses={cd['active_clauses_final']:4d} ({cd['clause_fraction_used']*100:4.1f}%) | lrat={cd['lrat_steps']:5d} | {cd['total_wall_ms']:7.1f}ms | rds={cd['cegar_rounds']}\n"
            f"  cegar_ctds: confl={cc['total_conflicts']:6d} | clauses={cc['active_clauses_final']:4d} ({cc['clause_fraction_used']*100:4.1f}%) | lrat={cc['lrat_steps']:5d} | {cc['total_wall_ms']:7.1f}ms (+{it['ctds_sense_ms']:.1f}ms sense) | rds={cc['cegar_rounds']}"
        )

    print("\n=== TRACK 2: PURE COMBINATORIAL FRONTIER ===")
    for it in track2:
        fb = it["full_formula_cdcl"]
        cr = it["cegar_random"]
        cd = it["cegar_degree"]
        cc = it["cegar_ctds_stress"]
        print(
            f"{it['benchmark']:22s}\n"
            f"  full_cdcl : confl={fb['total_conflicts']:6d} | clauses={fb['active_clauses_final']:4d} (100%) | lrat={fb['lrat_steps']:5d} | {fb['total_wall_ms']:7.1f}ms\n"
            f"  cegar_rand: confl={cr['total_conflicts']:6d} | clauses={cr['active_clauses_final']:4d} ({cr['clause_fraction_used']*100:4.1f}%) | lrat={cr['lrat_steps']:5d} | {cr['total_wall_ms']:7.1f}ms | rds={cr['cegar_rounds']}\n"
            f"  cegar_deg : confl={cd['total_conflicts']:6d} | clauses={cd['active_clauses_final']:4d} ({cd['clause_fraction_used']*100:4.1f}%) | lrat={cd['lrat_steps']:5d} | {cd['total_wall_ms']:7.1f}ms | rds={cd['cegar_rounds']}\n"
            f"  cegar_ctds: confl={cc['total_conflicts']:6d} | clauses={cc['active_clauses_final']:4d} ({cc['clause_fraction_used']*100:4.1f}%) | lrat={cc['lrat_steps']:5d} | {cc['total_wall_ms']:7.1f}ms (+{it['ctds_sense_ms']:.1f}ms sense) | rds={cc['cegar_rounds']}"
        )

    print("\n=== STRETCH PROBE: R(3,6) K=18 (19,482 clauses) ===")
    print(json.dumps(r36_probe, indent=2))


if __name__ == "__main__":
    main()
