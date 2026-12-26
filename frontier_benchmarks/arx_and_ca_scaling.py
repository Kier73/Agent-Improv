"""Real-scale ARX cipher & high-width ECA pre-image / UNSAT scaling benchmarks.

Covers three concrete computational regimes:
  1. Exact 64-bit algebraic inversion of SplitMix64 and MurmurHash3 fmix64.
  2. Bit-blasted DIMACS CNF key recovery & 3-way RUP UNSAT certification for
     reduced-round Speck-32/64 (NSA ARX block cipher: Add-Rotate-XOR).
  3. High-width (32..128-bit) and multi-round (T=1..4) Elementary Cellular
     Automaton (Rule 30, Rule 110) pre-image synthesis and 3-way RUP
     Garden-of-Eden certification via `vl.rup_proof.solve_and_certify_cnf_3way`.
"""

from __future__ import annotations

import random
import time
from typing import Any, Sequence

from frontier_benchmarks import ensure_vl_on_path

MASK64 = (1 << 64) - 1
MASK16 = (1 << 16) - 1


# ---------------------------------------------------------------------------
# 1. Exact 64-bit Algebraic Inversion: SplitMix64 & MurmurHash3 fmix64
# ---------------------------------------------------------------------------

def _inv_xorshift_right(y: int, shift: int, width: int = 64) -> int:
    """Exact inverse of y = x ^ (x >> shift) over `width`-bit unsigned integers."""
    mask = (1 << width) - 1
    x = y & mask
    s = shift
    while s < width:
        x = (x ^ (x >> s)) & mask
        s <<= 1
    return x


def splitmix64_forward(x: int) -> int:
    z = x & MASK64
    z = (z ^ (z >> 30)) & MASK64
    z = (z * 0xBF58476D1CE4E5B9) & MASK64
    z = (z ^ (z >> 27)) & MASK64
    z = (z * 0x94D049BB133111EB) & MASK64
    z = (z ^ (z >> 31)) & MASK64
    return z


_INV_SM1 = pow(0xBF58476D1CE4E5B9, -1, 1 << 64)
_INV_SM2 = pow(0x94D049BB133111EB, -1, 1 << 64)


def splitmix64_inverse(y: int) -> int:
    z = _inv_xorshift_right(y, 31)
    z = (z * _INV_SM2) & MASK64
    z = _inv_xorshift_right(z, 27)
    z = (z * _INV_SM1) & MASK64
    z = _inv_xorshift_right(z, 30)
    return z


def murmur3_fmix64_forward(x: int) -> int:
    z = x & MASK64
    z = (z ^ (z >> 33)) & MASK64
    z = (z * 0xFF51AFD7ED558CCD) & MASK64
    z = (z ^ (z >> 33)) & MASK64
    z = (z * 0xC4CEB9FE1A85EC53) & MASK64
    z = (z ^ (z >> 33)) & MASK64
    return z


_INV_MM1 = pow(0xFF51AFD7ED558CCD, -1, 1 << 64)
_INV_MM2 = pow(0xC4CEB9FE1A85EC53, -1, 1 << 64)


def murmur3_fmix64_inverse(y: int) -> int:
    z = _inv_xorshift_right(y, 33)
    z = (z * _INV_MM2) & MASK64
    z = _inv_xorshift_right(z, 33)
    z = (z * _INV_MM1) & MASK64
    z = _inv_xorshift_right(z, 33)
    return z


def benchmark_64bit_finalizers(n_trials: int = 1000) -> dict[str, Any]:
    rng = random.Random(20261226)
    inputs = [0, 1, MASK64, 1 << 63, 0xDEADBEEFCAFEBABE] + [rng.getrandbits(64) for _ in range(n_trials - 5)]

    sm_outs = [splitmix64_forward(x) for x in inputs]
    t0 = time.perf_counter_ns()
    sm_rec = [splitmix64_inverse(y) for y in sm_outs]
    dt_sm_us = (time.perf_counter_ns() - t0) // 1000
    assert sm_rec == inputs

    mm_outs = [murmur3_fmix64_forward(x) for x in inputs]
    t1 = time.perf_counter_ns()
    mm_rec = [murmur3_fmix64_inverse(y) for y in mm_outs]
    dt_mm_us = (time.perf_counter_ns() - t1) // 1000
    assert mm_rec == inputs

    return {
        "trials": len(inputs),
        "splitmix64_exact_matches": len(inputs),
        "splitmix64_total_us": dt_sm_us,
        "murmur3_fmix64_exact_matches": len(inputs),
        "murmur3_fmix64_total_us": dt_mm_us,
    }


# ---------------------------------------------------------------------------
# 2. Reduced-Round Speck-32/64 ARX Block Cipher (CNF Key Recovery & UNSAT)
# ---------------------------------------------------------------------------

def ror16(v: int, r: int) -> int:
    v &= MASK16
    return ((v >> r) | ((v << (16 - r)) & MASK16)) & MASK16


def rol16(v: int, r: int) -> int:
    v &= MASK16
    return (((v << r) & MASK16) | (v >> (16 - r))) & MASK16


def speck32_round(x: int, y: int, k: int) -> tuple[int, int]:
    nx = ((ror16(x, 7) + y) & MASK16) ^ (k & MASK16)
    ny = rol16(y, 2) ^ nx
    return nx, ny


def speck32_encrypt_rounds(x: int, y: int, round_keys: Sequence[int]) -> tuple[int, int]:
    cx, cy = x & MASK16, y & MASK16
    for k in round_keys:
        cx, cy = speck32_round(cx, cy, k)
    return cx, cy


class CNFBuilder:
    """Minimal exact Tseitin bit-blaster for 16-bit ARX operations."""

    def __init__(self) -> None:
        self.next_var = 1
        self.clauses: list[list[int]] = []

    def new_var(self) -> int:
        v = self.next_var
        self.next_var += 1
        return v

    def new_word16(self) -> list[int]:
        return [self.new_var() for _ in range(16)]

    def fix_word16(self, bits: Sequence[int], val: int) -> None:
        for i, v in enumerate(bits):
            self.clauses.append([v if ((val >> i) & 1) else -v])

    def xor2(self, a: int, b: int) -> int:
        out = self.new_var()
        # out == a ^ b
        self.clauses.append([-a, -b, -out])
        self.clauses.append([a, b, -out])
        self.clauses.append([a, -b, out])
        self.clauses.append([-a, b, out])
        return out

    def xor_word16(self, a: Sequence[int], b: Sequence[int]) -> list[int]:
        return [self.xor2(a[i], b[i]) for i in range(16)]

    def add_word16(self, a: Sequence[int], b: Sequence[int]) -> list[int]:
        """Exact 16-bit ripple-carry modular addition (a + b) mod 2^16."""
        out: list[int] = []
        carry: int | None = None
        for i in range(16):
            ai, bi = a[i], b[i]
            if carry is None:
                # Half adder: s = a ^ b, c = a & b
                s = self.xor2(ai, bi)
                c = self.new_var()
                self.clauses.append([-c, ai])
                self.clauses.append([-c, bi])
                self.clauses.append([-ai, -bi, c])
                out.append(s)
                carry = c
            else:
                # Full adder: s = a ^ b ^ c_in, c_out = maj(a, b, c_in)
                t = self.xor2(ai, bi)
                s = self.xor2(t, carry)
                out.append(s)
                if i < 15:
                    c_out = self.new_var()
                    # maj(ai, bi, carry) == c_out
                    self.clauses.append([-ai, -bi, c_out])
                    self.clauses.append([-ai, -carry, c_out])
                    self.clauses.append([-bi, -carry, c_out])
                    self.clauses.append([ai, bi, -c_out])
                    self.clauses.append([ai, carry, -c_out])
                    self.clauses.append([bi, carry, -c_out])
                    carry = c_out
        return out

    @staticmethod
    def ror16_wires(w: Sequence[int], r: int) -> list[int]:
        return [w[(i + r) % 16] for i in range(16)]

    @staticmethod
    def rol16_wires(w: Sequence[int], r: int) -> list[int]:
        return [w[(i - r) % 16] for i in range(16)]


def _extract_word16(model: Any, var_ids: Sequence[int]) -> int:
    if isinstance(model, dict):
        return sum((1 << i) for i, v in enumerate(var_ids) if model.get(v, False))
    return sum((1 << i) for i, v in enumerate(var_ids) if int(model[v - 1]) & 1)


def benchmark_speck32_arx(max_conflicts: int = 500000) -> list[dict[str, Any]]:
    """Run live reduced-round Speck-32/64 key-recovery (SAT) and contradiction (UNSAT) tests."""
    ensure_vl_on_path()
    from vl.rup_proof import solve_and_certify_cnf_3way

    rng = random.Random(3264)
    results: list[dict[str, Any]] = []

    # Test 1..4-round Speck-32/64 key recovery using 2 known (P, C) pairs
    # with independent 16-bit round keys k_0..k_{r-1}.
    for n_rounds in (1, 2, 3, 4):
        true_keys = [rng.getrandbits(16) for _ in range(n_rounds)]
        pairs = []
        for _ in range(2):
            px, py = rng.getrandbits(16), rng.getrandbits(16)
            cx, cy = speck32_encrypt_rounds(px, py, true_keys)
            pairs.append(((px, py), (cx, cy)))

        cb = CNFBuilder()
        key_vars = [cb.new_word16() for _ in range(n_rounds)]
        for (px, py), (cx, cy) in pairs:
            wx = cb.new_word16()
            wy = cb.new_word16()
            cb.fix_word16(wx, px)
            cb.fix_word16(wy, py)
            for r in range(n_rounds):
                rx = cb.ror16_wires(wx, 7)
                sx = cb.add_word16(rx, wy)
                nx = cb.xor_word16(sx, key_vars[r])
                ry = cb.rol16_wires(wy, 2)
                ny = cb.xor_word16(ry, nx)
                wx, wy = nx, ny
            cb.fix_word16(wx, cx)
            cb.fix_word16(wy, cy)

        cert = solve_and_certify_cnf_3way(
            cb.next_var - 1,
            cb.clauses,
            max_conflicts=max_conflicts,
            include_wasm=True,
        )
        status = str(cert.get("status", "UNKNOWN")).upper()
        recovered_ok = False
        if status == "SAT":
            rec_keys = [_extract_word16(cert["model"], kv) for kv in key_vars]
            recovered_ok = all(
                speck32_encrypt_rounds(px, py, rec_keys) == (cx, cy)
                for (px, py), (cx, cy) in pairs
            )

        results.append({
            "case": f"speck32_key_recovery_{n_rounds}r_2pairs",
            "rounds": n_rounds,
            "n_vars": cb.next_var - 1,
            "n_clauses": len(cb.clauses),
            "status": status,
            "conflicts": int(cert.get("conflicts", 0)),
            "propagations": int(cert.get("propagations", 0)),
            "solve_ms": cert.get("solve_ms"),
            "forward_verified": recovered_ok,
        })

    # UNSAT test: 1-round Speck-32/64 with inconsistent second ciphertext (flip 1 bit of cy!)
    # Proves NO 16-bit key can simultaneously map both (P1->C1) and (P2->C2^1), certified 3-way!
    true_k0 = [0x1918]
    p1 = (0x6574, 0x694C)
    c1 = speck32_encrypt_rounds(*p1, true_k0)
    p2 = (0xA868, 0x42F2)
    c2x, c2y = speck32_encrypt_rounds(*p2, true_k0)
    c2_bad = (c2x, c2y ^ 1)

    cb = CNFBuilder()
    kv0 = cb.new_word16()
    for (px, py), (cx, cy) in ((p1, c1), (p2, c2_bad)):
        wx, wy = cb.new_word16(), cb.new_word16()
        cb.fix_word16(wx, px)
        cb.fix_word16(wy, py)
        nx = cb.xor_word16(cb.add_word16(cb.ror16_wires(wx, 7), wy), kv0)
        ny = cb.xor_word16(cb.rol16_wires(wy, 2), nx)
        cb.fix_word16(nx, cx)
        cb.fix_word16(ny, cy)

    cert_unsat = solve_and_certify_cnf_3way(
        cb.next_var - 1,
        cb.clauses,
        max_conflicts=max_conflicts,
        include_wasm=True,
    )
    results.append({
        "case": "speck32_inconsistent_1r_unsat",
        "rounds": 1,
        "n_vars": cb.next_var - 1,
        "n_clauses": len(cb.clauses),
        "status": str(cert_unsat.get("status", "UNKNOWN")).upper(),
        "conflicts": int(cert_unsat.get("conflicts", 0)),
        "solve_ms": cert_unsat.get("solve_ms"),
        "trimmed_proof_steps": int(cert_unsat.get("trimmed_proof_steps", 0)),
        "rup_verified_3way": bool(cert_unsat.get("rup_verified_3way", False)),
        "verifiers_passed": list(cert_unsat.get("verifiers_passed", ())),
    })
    return results


# ---------------------------------------------------------------------------
# 3. High-Width (32..128-bit) & Multi-Round ECA Scaling Sweep
# ---------------------------------------------------------------------------

def _step_eca_once(bits: Sequence[int], rule: int) -> tuple[int, ...]:
    w = len(bits)
    return tuple((rule >> (((bits[(i - 1) % w] & 1) << 2) | ((bits[i] & 1) << 1) | (bits[(i + 1) % w] & 1))) & 1 for i in range(w))


def _run_eca(bits: Sequence[int], rule: int, rounds: int) -> tuple[int, ...]:
    cur = tuple(b & 1 for b in bits)
    for _ in range(rounds):
        cur = _step_eca_once(cur, rule)
    return cur


def _compile_eca_cnf(rule: int, width: int, rounds: int, target_bits: Sequence[int]) -> tuple[int, list[list[int]]]:
    def var(r: int, i: int) -> int:
        return r * width + (i % width) + 1

    n_vars = (rounds + 1) * width
    clauses: list[list[int]] = []
    for r in range(rounds):
        for i in range(width):
            vl, vc, vr, vo = var(r, i - 1), var(r, i), var(r, i + 1), var(r + 1, i)
            for pat in range(8):
                lb, cb, rb = (pat >> 2) & 1, (pat >> 1) & 1, pat & 1
                ob = (rule >> pat) & 1
                clauses.append([
                    -vl if lb else vl,
                    -vc if cb else vc,
                    -vr if rb else vr,
                    vo if ob else -vo,
                ])
    for i, b in enumerate(target_bits):
        vt = var(rounds, i)
        clauses.append([vt if (b & 1) else -vt])
    return n_vars, clauses


def benchmark_eca_scaling(max_conflicts: int = 300000) -> list[dict[str, Any]]:
    """Scale periodic Rule 30 & Rule 110 up to 128-bit width and multi-round depth."""
    ensure_vl_on_path()
    from vl.rup_proof import solve_and_certify_cnf_3way

    rng = random.Random(11030)
    rows: list[dict[str, Any]] = []

    # Part A: 128-bit & 64-bit Garden-of-Eden 3-way RUP UNSAT certifications!
    # Rule 30 all-1s on W=64, 128 (not divisible by 3) -> topological Garden of Eden
    # Rule 110 alternating 0101... on W=64, 128 -> Garden of Eden
    for rule, width, label, pattern in [
        (30, 64, "rule30_64bit_all1_goe", (1,) * 64),
        (30, 128, "rule30_128bit_all1_goe", (1,) * 128),
        (110, 64, "rule110_64bit_alt01_goe", tuple(i % 2 for i in range(64))),
        (110, 128, "rule110_128bit_alt01_goe", tuple(i % 2 for i in range(128))),
    ]:
        nv, cl = _compile_eca_cnf(rule, width, 1, pattern)
        cert = solve_and_certify_cnf_3way(nv, cl, max_conflicts=max_conflicts, include_wasm=True)
        rows.append({
            "case": label,
            "rule": rule,
            "width": width,
            "rounds": 1,
            "n_vars": nv,
            "n_clauses": len(cl),
            "status": str(cert.get("status", "UNKNOWN")).upper(),
            "conflicts": int(cert.get("conflicts", 0)),
            "solve_ms": cert.get("solve_ms"),
            "trimmed_proof_steps": int(cert.get("trimmed_proof_steps", 0)),
            "rup_verified_3way": bool(cert.get("rup_verified_3way", False)),
            "verifiers_passed": list(cert.get("verifiers_passed", ())),
        })

    # Part B: High-width & multi-round Rule 30 SAT pre-image scaling sweep
    for width, rounds in [(64, 2), (128, 2), (128, 3), (32, 4), (32, 6), (32, 8)]:
        seed = tuple(rng.randint(0, 1) for _ in range(width))
        target = _run_eca(seed, 30, rounds)
        nv, cl = _compile_eca_cnf(30, width, rounds, target)
        cert = solve_and_certify_cnf_3way(nv, cl, max_conflicts=max_conflicts, include_wasm=False)
        status = str(cert.get("status", "UNKNOWN")).upper()
        fwd_ok = False
        if status == "SAT":
            model = cert["model"]
            pre = tuple(int(model[i]) & 1 for i in range(width))
            fwd_ok = _run_eca(pre, 30, rounds) == target
        rows.append({
            "case": f"rule30_{width}bit_{rounds}r_preimage",
            "rule": 30,
            "width": width,
            "rounds": rounds,
            "n_vars": nv,
            "n_clauses": len(cl),
            "status": status,
            "conflicts": int(cert.get("conflicts", 0)),
            "propagations": int(cert.get("propagations", 0)),
            "solve_ms": cert.get("solve_ms"),
            "forward_verified": fwd_ok,
        })

    return rows
