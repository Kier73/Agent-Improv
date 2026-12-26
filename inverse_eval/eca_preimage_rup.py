"""Elementary Cellular Automaton (ECA) pre-image CNF compiler and 3-way RUP verifier.

Encodes T-round periodic 1D Elementary Cellular Automaton pre-image search
F^T(x_0) == target_bits as DIMACS CNF and invokes `vl.rup_proof.solve_and_certify_cnf_3way`
(native Rust `vl_core.dll` CDCL + RUP core trimmer, verified independently in
Python, Rust, and 0-import `vl_wasm.wasm`).

Outcomes:
  - PREIMAGE_FOUND: returns a pre-image x_0 independently verified by forward ECA execution.
  - GARDEN_OF_EDEN_CERTIFIED: returns a 3-way RUP UNSAT proof certifying no predecessor exists.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from inverse_eval import ensure_vl_on_path


@dataclass(frozen=True)
class ECAPreimageResult:
    rule: int
    width: int
    rounds: int
    target_bits: tuple[int, ...]
    status: str  # "PREIMAGE_FOUND" | "GARDEN_OF_EDEN_CERTIFIED" | "UNKNOWN"
    preimage_bits: tuple[int, ...] | None
    forward_verified: bool
    n_vars: int
    n_clauses: int
    rup_trimmed_steps: int
    python_rup_verified: bool
    rust_rup_verified: bool
    wasm_rup_verified: bool
    three_way_verified: bool
    certificate_sha256: str


def step_eca_once(bits: Sequence[int], rule: int) -> tuple[int, ...]:
    """Single forward step of a periodic 1D Elementary Cellular Automaton."""
    w = len(bits)
    out: list[int] = []
    for i in range(w):
        left = bits[(i - 1) % w] & 1
        center = bits[i] & 1
        right = bits[(i + 1) % w] & 1
        idx = (left << 2) | (center << 1) | right
        out.append((rule >> idx) & 1)
    return tuple(out)


def run_eca(bits: Sequence[int], rule: int, rounds: int) -> tuple[int, ...]:
    """Execute a periodic 1D ECA forward for `rounds` steps."""
    cur = tuple(b & 1 for b in bits)
    for _ in range(rounds):
        cur = step_eca_once(cur, rule)
    return cur


def compile_eca_preimage_cnf(
    rule: int,
    width: int,
    rounds: int,
    target_bits: Sequence[int],
) -> tuple[int, list[list[int]]]:
    """Compile F^rounds(x_0) == target_bits into DIMACS CNF (1-based variable IDs)."""
    if not (0 <= rule <= 255):
        raise ValueError("rule must be in 0..255")
    if width < 3:
        raise ValueError("width must be >= 3")
    if rounds < 1:
        raise ValueError("rounds must be >= 1")
    if len(target_bits) != width:
        raise ValueError("len(target_bits) must equal width")

    def var(r: int, i: int) -> int:
        return r * width + (i % width) + 1

    n_vars = (rounds + 1) * width
    clauses: list[list[int]] = []

    for r in range(rounds):
        for i in range(width):
            v_l = var(r, i - 1)
            v_c = var(r, i)
            v_r = var(r, i + 1)
            v_out = var(r + 1, i)

            for pattern in range(8):
                l_bit = (pattern >> 2) & 1
                c_bit = (pattern >> 1) & 1
                r_bit = pattern & 1
                out_bit = (rule >> pattern) & 1

                clauses.append([
                    -v_l if l_bit else v_l,
                    -v_c if c_bit else v_c,
                    -v_r if r_bit else v_r,
                    v_out if out_bit else -v_out,
                ])

    for i, bit in enumerate(target_bits):
        v_t = var(rounds, i)
        clauses.append([v_t if (bit & 1) else -v_t])

    return n_vars, clauses


def solve_or_certify_eca_preimage(
    rule: int,
    target_bits: Sequence[int],
    *,
    rounds: int = 1,
    max_conflicts: int = 500000,
    include_wasm: bool = True,
) -> ECAPreimageResult:
    """Find an exact ECA pre-image or produce a 3-way verified RUP UNSAT proof."""
    ensure_vl_on_path()
    from vl.rup_proof import solve_and_certify_cnf_3way

    width = len(target_bits)
    target_t = tuple(int(b) & 1 for b in target_bits)
    n_vars, clauses = compile_eca_preimage_cnf(rule, width, rounds, target_t)

    cert: dict[str, Any] = solve_and_certify_cnf_3way(
        n_vars,
        clauses,
        max_conflicts=max_conflicts,
        include_wasm=include_wasm,
    )

    status_raw = str(cert.get("status", "UNKNOWN")).upper()
    if status_raw == "SAT":
        model = cert.get("model") or cert.get("assignment") or []
        pre_bits = _extract_initial_tape(model, width)
        fwd_ok = (pre_bits is not None) and (run_eca(pre_bits, rule, rounds) == target_t)
        return ECAPreimageResult(
            rule=rule,
            width=width,
            rounds=rounds,
            target_bits=target_t,
            status="PREIMAGE_FOUND",
            preimage_bits=pre_bits,
            forward_verified=fwd_ok,
            n_vars=n_vars,
            n_clauses=len(clauses),
            rup_trimmed_steps=0,
            python_rup_verified=False,
            rust_rup_verified=False,
            wasm_rup_verified=False,
            three_way_verified=bool(cert.get("verified", fwd_ok)),
            certificate_sha256=str(cert.get("formula_sha256", "")),
        )

    if status_raw == "UNSAT":
        passed = set(str(x) for x in cert.get("verifiers_passed", ()))
        py_ok = "python" in passed
        rs_ok = "rust" in passed
        wa_ok = "wasm0" in passed
        three_ok = bool(cert.get("rup_verified_3way", False)) and py_ok and rs_ok and (wa_ok or not include_wasm)
        return ECAPreimageResult(
            rule=rule,
            width=width,
            rounds=rounds,
            target_bits=target_t,
            status="GARDEN_OF_EDEN_CERTIFIED",
            preimage_bits=None,
            forward_verified=True,
            n_vars=n_vars,
            n_clauses=len(clauses),
            rup_trimmed_steps=int(cert.get("trimmed_proof_steps", 0)),
            python_rup_verified=py_ok,
            rust_rup_verified=rs_ok,
            wasm_rup_verified=wa_ok,
            three_way_verified=three_ok,
            certificate_sha256=str(cert.get("trimmed_proof_sha256", "")),
        )

    return ECAPreimageResult(
        rule=rule,
        width=width,
        rounds=rounds,
        target_bits=target_t,
        status="UNKNOWN",
        preimage_bits=None,
        forward_verified=False,
        n_vars=n_vars,
        n_clauses=len(clauses),
        rup_trimmed_steps=0,
        python_rup_verified=False,
        rust_rup_verified=False,
        wasm_rup_verified=False,
        three_way_verified=False,
        certificate_sha256="",
    )


def _extract_initial_tape(model: Any, width: int) -> tuple[int, ...] | None:
    if isinstance(model, dict):
        return tuple(1 if model.get(i + 1, False) else 0 for i in range(width))
    if isinstance(model, (list, tuple)) and len(model) >= width:
        if all(isinstance(x, int) and x != 0 for x in model[:width]) and any(abs(x) > 1 for x in model):
            lit_map = {abs(lit): (1 if lit > 0 else 0) for lit in model}
            return tuple(lit_map.get(i + 1, 0) for i in range(width))
        return tuple(1 if model[i] else 0 for i in range(width))
    return None
