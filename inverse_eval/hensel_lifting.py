"""Exact 2-adic Hensel lifting pre-image solver over (Z/2^k Z)^m.

Finds pre-images of polynomial maps F: (Z/2^k Z)^m -> (Z/2^k Z)^m (and T-round
compositions F^T) by lifting solutions bit-by-bit from mod 2^1 to mod 2^k.

Properties:
  - Handles singular Jacobians (det J == 0 mod 2) by branching over all valid
    lifts at each bit level up to `max_fiber_width`.
  - If the lifting set becomes empty at bit level k*, returns an unreachability
    result with `obstruction_bit = k*`, proving no pre-image exists in (Z/2^k Z)^m.
  - Uses arbitrary-precision integer arithmetic only (no floating-point ops).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence

VectorMap = Callable[[tuple[int, ...], int], tuple[int, ...]]


@dataclass(frozen=True)
class HenselPreimageResult:
    status: str  # "PREIMAGE_FOUND" | "UNREACHABLE" | "FIBER_CAP_REACHED"
    bits: int
    dim: int
    rounds: int
    target: tuple[int, ...]
    preimages: tuple[tuple[int, ...], ...]
    obstruction_bit: int | None
    peak_fiber_width: int
    total_nodes_visited: int
    verified_exact: bool


def compose_rounds(step_fn: VectorMap, rounds: int) -> VectorMap:
    """Return F^rounds(x) mod 2^b for any ring-compatible modular vector map."""
    if rounds < 1:
        raise ValueError("rounds must be >= 1")

    def _composed(x: tuple[int, ...], mod: int) -> tuple[int, ...]:
        cur = tuple(v % mod for v in x)
        for _ in range(rounds):
            cur = step_fn(cur, mod)
        return cur

    return _composed


def solve_hensel_preimages(
    step_fn: VectorMap,
    target: Sequence[int],
    *,
    bits: int = 64,
    rounds: int = 1,
    max_solutions: int = 64,
    max_fiber_width: int = 4096,
) -> HenselPreimageResult:
    """Solve F^rounds(x) == target (mod 2^bits) by bit-by-bit 2-adic lifting."""
    if bits < 1:
        raise ValueError("bits must be >= 1")
    dim = len(target)
    if dim < 1:
        raise ValueError("target must be non-empty")

    full_mod = 1 << bits
    target_t = tuple(int(v) % full_mod for v in target)
    fn = compose_rounds(step_fn, rounds) if rounds > 1 else step_fn

    target_b1 = tuple(v & 1 for v in target_t)
    deltas = _binary_tuples(dim)
    fiber: list[tuple[int, ...]] = []
    nodes_visited = 0

    for cand in deltas:
        nodes_visited += 1
        if fn(cand, 2) == target_b1:
            fiber.append(cand)

    peak_width = len(fiber)
    if not fiber:
        return HenselPreimageResult(
            status="UNREACHABLE",
            bits=bits,
            dim=dim,
            rounds=rounds,
            target=target_t,
            preimages=(),
            obstruction_bit=1,
            peak_fiber_width=0,
            total_nodes_visited=nodes_visited,
            verified_exact=True,
        )

    for b in range(2, bits + 1):
        mod_b = 1 << b
        shift = 1 << (b - 1)
        target_b = tuple(v & (mod_b - 1) for v in target_t)
        next_fiber: list[tuple[int, ...]] = []

        for base in fiber:
            for d in deltas:
                nodes_visited += 1
                cand = tuple(base[i] + (shift if d[i] else 0) for i in range(dim))
                if fn(cand, mod_b) == target_b:
                    next_fiber.append(cand)
                    if len(next_fiber) > max_fiber_width:
                        return HenselPreimageResult(
                            status="FIBER_CAP_REACHED",
                            bits=bits,
                            dim=dim,
                            rounds=rounds,
                            target=target_t,
                            preimages=(),
                            obstruction_bit=None,
                            peak_fiber_width=max(peak_width, len(next_fiber)),
                            total_nodes_visited=nodes_visited,
                            verified_exact=False,
                        )

        fiber = next_fiber
        if len(fiber) > peak_width:
            peak_width = len(fiber)

        if not fiber:
            return HenselPreimageResult(
                status="UNREACHABLE",
                bits=bits,
                dim=dim,
                rounds=rounds,
                target=target_t,
                preimages=(),
                obstruction_bit=b,
                peak_fiber_width=peak_width,
                total_nodes_visited=nodes_visited,
                verified_exact=True,
            )

    selected = tuple(fiber[:max_solutions])
    all_ok = all(fn(pre, full_mod) == target_t for pre in selected)
    return HenselPreimageResult(
        status="PREIMAGE_FOUND",
        bits=bits,
        dim=dim,
        rounds=rounds,
        target=target_t,
        preimages=selected,
        obstruction_bit=None,
        peak_fiber_width=peak_width,
        total_nodes_visited=nodes_visited,
        verified_exact=all_ok,
    )


def verify_unreachability_mod_2k(
    step_fn: VectorMap,
    target: Sequence[int],
    obstruction_bit: int,
    *,
    rounds: int = 1,
) -> bool:
    """Independently verify that F^rounds(x) == target has no solution mod 2^obstruction_bit."""
    dim = len(target)
    mod = 1 << obstruction_bit
    fn = compose_rounds(step_fn, rounds) if rounds > 1 else step_fn
    target_k = tuple(int(v) % mod for v in target)

    if (mod ** dim) <= 65536:
        for state in _grid_tuples(dim, mod):
            if fn(state, mod) == target_k:
                return False
        return True

    res = solve_hensel_preimages(step_fn, target_k, bits=obstruction_bit, rounds=rounds)
    return res.status == "UNREACHABLE" and res.obstruction_bit == obstruction_bit


def _binary_tuples(dim: int) -> tuple[tuple[int, ...], ...]:
    return tuple(tuple((mask >> i) & 1 for i in range(dim)) for mask in range(1 << dim))


def _grid_tuples(dim: int, mod: int) -> list[tuple[int, ...]]:
    if dim == 1:
        return [(i,) for i in range(mod)]
    sub = _grid_tuples(dim - 1, mod)
    return [(i,) + s for i in range(mod) for s in sub]


# ---------------------------------------------------------------------------
# Reference Polynomial Maps over (Z/2^64 Z)^2
# ---------------------------------------------------------------------------

def bijective_cubic_map_64(state: tuple[int, ...], mod: int) -> tuple[int, ...]:
    """2-channel 64-bit coupled cubic bijection satisfying Rivest's permutation condition.

    Diagonal derivatives are identically odd mod 2 (6x^2 + 4x + 5 == 1 mod 2;
    12y^2 + 4y + 3 == 1 mod 2) and off-diagonal couplings are even, so
    det(J) == 1 (mod 2) everywhere.
    """
    x, y = state
    nx = (2 * x * x * x + 2 * x * x + 5 * x + 2 * y * y + 4 * y + 0x9E3779B97F4A7C15) % mod
    ny = (2 * x * x * y + 4 * y * y * y + 2 * y * y + 3 * y + 2 * x + 0xBF58476D1CE4E5B9) % mod
    return (nx, ny)


def singular_quadratic_map_64(state: tuple[int, ...], mod: int) -> tuple[int, ...]:
    """2-channel 64-bit non-invertible quadratic map with singular Jacobian mod 2.

    Reachable outputs have multiple pre-images; unreachable outputs (e.g.
    nx == 3 mod 4) have zero pre-images across all 2^128 inputs.
    """
    x, y = state
    nx = (x * x + 2 * x * y + 4 * y + 1) % mod
    ny = (2 * x + y * y + 4 * x * y + 5) % mod
    return (nx, ny)
