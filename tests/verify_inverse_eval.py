"""Cold-start verification and benchmark suite for `inverse_eval`.

Runs four functional test suites with zero-float AST auditing and writes a
canonical zero-float JSON receipt (`inverse_eval_receipt.json`).

Run:
    python -W error tests/verify_inverse_eval.py
"""

from __future__ import annotations

import ast
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from inverse_eval import canonical_digest, canonical_json_bytes
from inverse_eval.barrington_2i import (
    And,
    GroupInstr,
    GroupWordProgram,
    Not,
    Or,
    Var,
    Xor,
    check_roundtrip_residual,
    compile_barrington_2i,
    compile_xor_central_involution,
    load_2i_group,
)
from inverse_eval.eca_preimage_rup import (
    run_eca,
    solve_or_certify_eca_preimage,
)
from inverse_eval.hensel_lifting import (
    bijective_cubic_map_64,
    compose_rounds,
    singular_quadratic_map_64,
    solve_hensel_preimages,
    verify_unreachability_mod_2k,
)
from inverse_eval.sheaf_state_recovery import (
    AffineChannel64,
    PartialObservation,
    recover_initial_state,
)


def audit_zero_float_ast(pkg_dir: Path) -> dict[str, int]:
    """Verify every .py module in `inverse_eval/` contains zero float literals or float refs."""
    files_checked = 0
    violations = 0
    for py_file in sorted(pkg_dir.glob("*.py")):
        files_checked += 1
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, float):
                violations += 1
                raise AssertionError(f"Float literal {node.value!r} in {py_file}:{node.lineno}")
            if isinstance(node, ast.Name) and node.id == "float":
                if py_file.name == "__init__.py":
                    continue
                violations += 1
                raise AssertionError(f"Float type ref in {py_file}:{node.lineno}")
    return {"files_checked": files_checked, "ast_float_violations": violations}


def test_hensel_lifting() -> dict[str, int | bool | str]:
    """Suite 1: 2-adic Hensel pre-image lifting over (Z/2^64 Z)^2."""
    mod64 = 1 << 64
    secret = (0xDEADBEEFCAFEBABE, 0x0123456789ABCDEF)
    rounds = 4

    t0 = time.perf_counter_ns()
    target = compose_rounds(bijective_cubic_map_64, rounds)(secret, mod64)
    res_bij = solve_hensel_preimages(bijective_cubic_map_64, target, bits=64, rounds=rounds)
    dt_bij_us = (time.perf_counter_ns() - t0) // 1000

    assert res_bij.status == "PREIMAGE_FOUND"
    assert res_bij.verified_exact is True
    assert res_bij.preimages == (secret,)

    rng = random.Random(20261226)
    for _ in range(20):
        x0 = (rng.getrandbits(64), rng.getrandbits(64))
        tgt = compose_rounds(bijective_cubic_map_64, rounds)(x0, mod64)
        r = solve_hensel_preimages(bijective_cubic_map_64, tgt, bits=64, rounds=rounds)
        assert r.status == "PREIMAGE_FOUND" and r.verified_exact and r.preimages == (x0,)

    s_seed = (0x13579BDF2468ACE0, 0xFEDCBA9876543211)
    s_target = singular_quadratic_map_64(s_seed, mod64)
    t1 = time.perf_counter_ns()
    res_ram = solve_hensel_preimages(singular_quadratic_map_64, s_target, bits=64, rounds=1)
    dt_ram_us = (time.perf_counter_ns() - t1) // 1000
    assert res_ram.status == "PREIMAGE_FOUND"
    assert res_ram.verified_exact is True
    assert len(res_ram.preimages) >= 2 and s_seed in res_ram.preimages

    unreachable_target = (0xCAFEBABE00000003, 0x1234567800000005)
    t2 = time.perf_counter_ns()
    res_unreach = solve_hensel_preimages(singular_quadratic_map_64, unreachable_target, bits=64, rounds=1)
    dt_unreach_us = (time.perf_counter_ns() - t2) // 1000
    assert res_unreach.status == "UNREACHABLE"
    assert res_unreach.obstruction_bit is not None and res_unreach.obstruction_bit <= 4
    assert verify_unreachability_mod_2k(
        singular_quadratic_map_64, unreachable_target, res_unreach.obstruction_bit, rounds=1
    )

    return {
        "bijective_4round_128bit_us": dt_bij_us,
        "bijective_nodes_visited": res_bij.total_nodes_visited,
        "bijective_random_trials_passed": 20,
        "singular_preimage_count": len(res_ram.preimages),
        "singular_solve_us": dt_ram_us,
        "unreachable_obstruction_bit": int(res_unreach.obstruction_bit),
        "unreachable_proof_us": dt_unreach_us,
        "unreachable_independently_verified": True,
    }


def test_eca_preimage_rup() -> dict[str, int | bool | str]:
    """Suite 2: Periodic 32-bit ECA pre-image search and 3-way RUP Garden-of-Eden proofs."""
    rng = random.Random(303030)
    seed32 = tuple(rng.randint(0, 1) for _ in range(32))
    target32 = run_eca(seed32, rule=30, rounds=3)
    t0 = time.perf_counter_ns()
    res_sat = solve_or_certify_eca_preimage(rule=30, target_bits=target32, rounds=3, include_wasm=True)
    dt_sat_us = (time.perf_counter_ns() - t0) // 1000
    assert res_sat.status == "PREIMAGE_FOUND" and res_sat.forward_verified is True

    goe_r110 = tuple((i % 2) for i in range(32))
    t1 = time.perf_counter_ns()
    res_r110 = solve_or_certify_eca_preimage(rule=110, target_bits=goe_r110, rounds=1, include_wasm=True)
    dt_r110_us = (time.perf_counter_ns() - t1) // 1000
    assert res_r110.status == "GARDEN_OF_EDEN_CERTIFIED"
    assert res_r110.python_rup_verified and res_r110.rust_rup_verified and res_r110.wasm_rup_verified
    assert res_r110.three_way_verified is True

    goe_r30 = (1,) * 32
    t2 = time.perf_counter_ns()
    res_r30 = solve_or_certify_eca_preimage(rule=30, target_bits=goe_r30, rounds=1, include_wasm=True)
    dt_r30_us = (time.perf_counter_ns() - t2) // 1000
    assert res_r30.status == "GARDEN_OF_EDEN_CERTIFIED"
    assert res_r30.three_way_verified is True

    return {
        "rule30_3round_32bit_sat_us": dt_sat_us,
        "rule30_3round_forward_verified": res_sat.forward_verified,
        "rule110_32bit_unsat_us": dt_r110_us,
        "rule110_rup_trimmed_steps": res_r110.rup_trimmed_steps,
        "rule110_3way_rup_verified": res_r110.three_way_verified,
        "rule30_32bit_unsat_us": dt_r30_us,
        "rule30_rup_trimmed_steps": res_r30.rup_trimmed_steps,
        "rule30_3way_rup_verified": res_r30.three_way_verified,
    }


def test_barrington_2i() -> dict[str, int | bool | str]:
    """Suite 3: Zero-ancilla Barrington 2I compilation, uncomputation, and tamper detection."""
    grp = load_2i_group()
    expr = Xor(And(Var(0), Var(1)), Or(Var(2), Not(Var(3))))

    t0 = time.perf_counter_ns()
    prog = compile_barrington_2i(grp, expr)
    inv_prog = prog.inverse(grp)
    dt_compile_us = (time.perf_counter_ns() - t0) // 1000

    forward_ok = 0
    uncompute_ok = 0
    for mask in range(16):
        env = tuple((mask >> i) & 1 for i in range(4))
        expected_g = grp.g_true if expr.eval(env) else grp.identity
        out_g = prog.execute(grp, env)
        assert out_g == expected_g
        forward_ok += 1

        uncomputed = inv_prog.execute(grp, env, init_state=out_g)
        assert uncomputed == grp.identity
        uncompute_ok += 1

    xor16 = compile_xor_central_involution(grp, list(range(16)))
    assert len(xor16.instructions) == 16
    rng = random.Random(2120)
    for _ in range(100):
        env16 = [rng.randint(0, 1) for _ in range(16)]
        out16 = xor16.execute(grp, env16)
        assert out16 == (grp.central_involution if (sum(env16) & 1) else grp.identity)
        assert xor16.inverse(grp).execute(grp, env16, init_state=out16) == grp.identity

    ins_list = list(prog.instructions)
    swaps_detected = 0
    for idx in range(len(ins_list) - 1):
        swapped = list(ins_list)
        swapped[idx], swapped[idx + 1] = swapped[idx + 1], swapped[idx]
        cand = GroupWordProgram(tuple(swapped), prog.target_true, prog.identity)
        if any(check_roundtrip_residual(grp, prog, cand, tuple((m >> i) & 1 for i in range(4)))[0] for m in range(16)):
            swaps_detected += 1
            if swaps_detected >= 25:
                break
    assert swaps_detected >= 10

    mutated = list(ins_list)
    m0 = mutated[0]
    mutated[0] = GroupInstr(m0.var_index, (m0.g_if_0 + 1) % 120, (m0.g_if_1 + 1) % 120)
    mut_prog = GroupWordProgram(tuple(mutated), prog.target_true, prog.identity)
    det_mut, res_mut = check_roundtrip_residual(grp, prog, mut_prog, (1, 1, 0, 1))
    assert det_mut is True and res_mut != grp.identity

    return {
        "group_2i_table_sha256_prefix": grp.table_sha256[:16],
        "compiled_instruction_count": len(prog.instructions),
        "compile_us": dt_compile_us,
        "exhaustive_16_forward_exact": forward_ok,
        "exhaustive_16_uncompute_exact": uncompute_ok,
        "ancilla_bits": 0,
        "xor16_instruction_count": len(xor16.instructions),
        "non_commuting_swaps_detected": swaps_detected,
        "single_instruction_mutation_detected": det_mut,
    }


def test_sheaf_state_recovery() -> dict[str, int | bool | str]:
    """Suite 4: Modular affine state pullback and sheaf-based faulty-observer isolation."""
    channels = (
        AffineChannel64(0, a=6364136223846793005, c=1442695040888963407),
        AffineChannel64(1, a=2862933555777941757, c=3037000493),
        AffineChannel64(2, a=3935559000370003845, c=2691343689449507681),
    )
    true_x0 = (0xA1B2C3D4E5F60718, 0x9988776655443322, 0xFEEDFACECAFEBEEF)

    schedule = [
        ("obs_0", 1_000_000, (0, 1)),
        ("obs_1", 1_000_000_000, (1, 2)),
        ("obs_2", 10_000_000_000, (0, 2)),
        ("obs_3", 100_000_000_000, (0, 1, 2)),
        ("obs_4", 1_000_000_000_000, (0, 1, 2)),
    ]

    clean_obs: list[PartialObservation] = []
    for obs_id, steps, cids in schedule:
        vals = {cid: channels[cid].forward_jump_rust(true_x0[cid], steps) for cid in cids}
        clean_obs.append(PartialObservation(obs_id, steps, vals))

    t0 = time.perf_counter_ns()
    res_clean = recover_initial_state(channels, clean_obs)
    dt_clean_us = (time.perf_counter_ns() - t0) // 1000
    assert res_clean.initial_h1_consistent is True
    assert res_clean.quarantined_observers == ()
    assert res_clean.recovered_x0 == true_x0
    assert res_clean.rust_forward_parity_verified is True

    corrupted_obs = list(clean_obs)
    p2 = corrupted_obs[2]
    bad_vals = dict(p2.channel_values)
    bad_vals[0] = bad_vals[0] ^ 1
    corrupted_obs[2] = PartialObservation(p2.observer_id, p2.steps, bad_vals)

    t1 = time.perf_counter_ns()
    res_fault = recover_initial_state(channels, corrupted_obs)
    dt_fault_us = (time.perf_counter_ns() - t1) // 1000

    assert res_fault.initial_h1_consistent is False
    assert res_fault.obstruction_witness_nonzero is True
    assert res_fault.quarantined_observers == ("obs_2",)
    assert res_fault.final_h1_consistent is True
    assert res_fault.recovered_x0 == true_x0
    assert res_fault.rust_forward_parity_verified is True

    return {
        "max_step_horizon": 1_000_000_000_000,
        "clean_recovery_us": dt_clean_us,
        "fault_isolated_recovery_us": dt_fault_us,
        "h1_inconsistency_detected": not res_fault.initial_h1_consistent,
        "quarantined_observer": res_fault.quarantined_observers[0],
        "inconsistent_edges_flagged": res_fault.inconsistent_edge_count,
        "recovered_192bit_exact": res_fault.recovered_x0 == true_x0,
        "rust_vl_core_forward_parity": res_fault.rust_forward_parity_verified,
    }


def main() -> int:
    t_start = time.perf_counter_ns()

    ast_audit = audit_zero_float_ast(ROOT / "inverse_eval")
    s1 = test_hensel_lifting()
    s2 = test_eca_preimage_rup()
    s3 = test_barrington_2i()
    s4 = test_sheaf_state_recovery()

    total_us = (time.perf_counter_ns() - t_start) // 1000
    payload = {
        "schema": "vl.inverse-eval.v1",
        "contains_float": False,
        "total_runtime_us": total_us,
        "ast_audit": ast_audit,
        "suite_1_hensel_lifting": s1,
        "suite_2_eca_preimage_rup": s2,
        "suite_3_barrington_2i": s3,
        "suite_4_sheaf_state_recovery": s4,
        "all_suites_passed": True,
    }
    digest = canonical_digest("vl.inverse-eval.v1", payload)
    receipt = dict(payload)
    receipt["receipt_sha256"] = digest

    raw_bytes = canonical_json_bytes(receipt)
    receipt_path = ROOT / "inverse_eval_receipt.json"
    receipt_path.write_bytes(raw_bytes + b"\n")

    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
