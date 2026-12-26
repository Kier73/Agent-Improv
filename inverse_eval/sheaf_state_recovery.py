"""Modular affine state pullback and exact-Q cellular sheaf fault isolation.

Recovers an unknown multi-channel 64-bit initial state x_0 from partial
observations collected at future step counts (up to T = 10^12), even when
one observer reports a corrupted value:
  1. Inverts each affine channel step x_t -> x_0 in O(log t) mod 2^64.
  2. Anchors pulled-back values in `vl.sheaf.CellularSheaf` to detect
     inconsistency (H^1 != 0) and quarantine the faulty observer stalk.
  3. Cross-checks recovered x_0 forward against every non-quarantined observer
     using native Rust `vl_core.dll` (`vl.accel.BRIDGE.lcg_jump_u64`).
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Mapping, Sequence

from inverse_eval import ensure_vl_on_path

MOD64 = 1 << 64


@dataclass(frozen=True)
class AffineChannel64:
    """Invertible 64-bit modular affine recurrence: x_{t+1} = (a * x_t + c) mod 2^64."""

    channel_id: int
    a: int  # Odd multiplier so gcd(a, 2^64) == 1
    c: int
    modulus: int = MOD64

    def forward_jump_python(self, x0: int, steps: int) -> int:
        a_t, b_t = affine_pow_mod(self.a, self.c, steps, self.modulus)
        return (a_t * (x0 % self.modulus) + b_t) % self.modulus

    def forward_jump_rust(self, x0: int, steps: int) -> int:
        ensure_vl_on_path()
        from vl.accel import BRIDGE

        return int(BRIDGE.lcg_jump_u64(self.a, self.c, self.modulus, x0 % self.modulus, steps))

    def invert_steps(self, x_t: int, steps: int) -> int:
        """Recover x_0 from x_t mod 2^64 in O(log steps)."""
        a_t, b_t = affine_pow_mod(self.a, self.c, steps, self.modulus)
        inv_a = pow(a_t, -1, self.modulus)
        return (inv_a * ((x_t - b_t) % self.modulus)) % self.modulus


@dataclass(frozen=True)
class PartialObservation:
    """Partial state observation of a subset of channels at step count `steps`."""

    observer_id: str
    steps: int
    channel_values: Mapping[int, int]


@dataclass(frozen=True)
class StateRecoveryResult:
    initial_h1_consistent: bool
    quarantined_observers: tuple[str, ...]
    final_h1_consistent: bool
    recovered_x0: tuple[int, ...] | None
    obstruction_witness_nonzero: bool
    inconsistent_edge_count: int
    rust_forward_parity_verified: bool


def affine_pow_mod(a: int, c: int, steps: int, mod: int) -> tuple[int, int]:
    """Compute (A, B) such that F^steps(x) = (A*x + B) mod `mod` in O(log steps)."""
    res_a = 1
    res_b = 0
    cur_a = a % mod
    cur_b = c % mod
    n = steps
    while n > 0:
        if n & 1:
            res_a = (cur_a * res_a) % mod
            res_b = (cur_a * res_b + cur_b) % mod
        cur_b = (cur_a * cur_b + cur_b) % mod
        cur_a = (cur_a * cur_a) % mod
        n >>= 1
    return res_a, res_b


def _build_channel_sheaf(
    observers: Sequence[str],
    pulled_back: Mapping[str, int],
) -> tuple[object, dict[str, int]]:
    """Build an exact-Q CellularSheaf anchoring pulled-back values to `t0_anchor`.

    Because pairwise differences `pulled[v] - pulled[u]` alone form an exact
    coboundary (d^1 o d^0 = 0), anchoring each observer to `t0_anchor` with edge
    value `pulled[obs]` and requiring 0-discrepancy agreement between observers
    produces non-zero triangle holonomy whenever two observers disagree on x_0.
    """
    ensure_vl_on_path()
    from vl.sheaf import CellularSheaf, SheafEdge

    anchor = "t0_anchor"
    stalk_dims = {anchor: 1}
    for obs in observers:
        stalk_dims[obs] = 1

    edges: list[SheafEdge] = []
    discrepancies: dict[str, int] = {}
    one = ((Fraction(1),),)

    for obs in observers:
        eid = f"{anchor}__meas__{obs}"
        edges.append(SheafEdge(eid, anchor, obs, one, one))
        discrepancies[eid] = int(pulled_back[obs])

    for i in range(len(observers)):
        for j in range(i + 1, len(observers)):
            u = observers[i]
            v = observers[j]
            eid = f"{u}__agree__{v}"
            edges.append(SheafEdge(eid, u, v, one, one))
            discrepancies[eid] = 0

    return CellularSheaf(stalk_dims, edges), discrepancies


def recover_initial_state(
    channels: Sequence[AffineChannel64],
    observations: Sequence[PartialObservation],
) -> StateRecoveryResult:
    """Invert partial observations to t=0, isolate faulty observers via exact-Q
    sheaf cohomology, and verify the recovered x_0 forward via native Rust.
    """
    pulled_by_channel: dict[int, dict[str, int]] = {ch.channel_id: {} for ch in channels}
    ch_map = {ch.channel_id: ch for ch in channels}

    for obs in observations:
        for cid, y_val in obs.channel_values.items():
            pulled_by_channel[cid][obs.observer_id] = ch_map[cid].invert_steps(y_val, obs.steps)

    initial_all_consistent = True
    any_witness_nonzero = False
    total_inconsistent_edges = 0
    quarantined_set: set[str] = set()

    for ch in channels:
        cid = ch.channel_id
        obs_list = sorted(pulled_by_channel[cid].keys())
        if len(obs_list) < 2:
            continue
        sheaf, discs = _build_channel_sheaf(obs_list, pulled_by_channel[cid])
        res = sheaf.resolve(discs)
        if not res.consistent:
            initial_all_consistent = False
            total_inconsistent_edges += len(res.inconsistent_edge_ids)
            if any(w != 0 for w in res.obstruction_witness_y):
                any_witness_nonzero = True
            bad = sheaf.quarantine_faulty_stalks(discs)
            quarantined_set.update(s for s in bad if s != "t0_anchor")

    quarantined = tuple(sorted(quarantined_set))

    final_all_consistent = True
    recovered: list[int] = []
    for ch in channels:
        cid = ch.channel_id
        clean_obs = sorted(o for o in pulled_by_channel[cid] if o not in quarantined_set)
        if not clean_obs:
            final_all_consistent = False
            continue
        if len(clean_obs) >= 2:
            sheaf_clean, discs_clean = _build_channel_sheaf(clean_obs, pulled_by_channel[cid])
            res_clean = sheaf_clean.resolve(discs_clean)
            if not res_clean.consistent:
                final_all_consistent = False
                continue
        val = pulled_by_channel[cid][clean_obs[0]]
        if any(pulled_by_channel[cid][o] != val for o in clean_obs):
            final_all_consistent = False
            continue
        recovered.append(val)

    recovered_t = tuple(recovered) if (final_all_consistent and len(recovered) == len(channels)) else None

    rust_ok = False
    if recovered_t is not None:
        rust_ok = True
        for obs in observations:
            if obs.observer_id in quarantined_set:
                continue
            for cid, obs_val in obs.channel_values.items():
                pred_rust = ch_map[cid].forward_jump_rust(recovered_t[cid], obs.steps)
                pred_py = ch_map[cid].forward_jump_python(recovered_t[cid], obs.steps)
                if pred_rust != obs_val or pred_py != obs_val:
                    rust_ok = False
                    break

    return StateRecoveryResult(
        initial_h1_consistent=initial_all_consistent,
        quarantined_observers=quarantined,
        final_h1_consistent=final_all_consistent,
        recovered_x0=recovered_t,
        obstruction_witness_nonzero=any_witness_nonzero,
        inconsistent_edge_count=total_inconsistent_edges,
        rust_forward_parity_verified=rust_ok,
    )
