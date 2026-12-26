"""Matrix-free O(sum |C|) multi-arity hypergraph tensor & clause-stress CTDS cubers.

Provides two matrix-free O(sum |C|) hypergraph formulations for arbitrary mixed-arity
CNF formulas (k in {2, 3, 4, 5, 6, 8, 9, 10, 15, ...}) with ZERO O(n^k) allocation:

1. `multi_arity_tensor_leverage` (unbounded S-HOPM ablation):
   Shifted power iteration on E(u) = -sum_C w_{|C|} prod_{m in C} (h_{C,m} u_{i_m}) on
   ||u||_2 = sqrt(n) with w_k = 1/(k * sqrt(M_k)). Kept as an empirical ablation because
   homogeneous high-degree monomials + 1/sqrt(M_k) amplification localize onto rare
   low-arity symmetry-breaking boundary clauses.

2. `ctds_hypergraph_leverage` (bounded multilinear hypergraph + clause-stress CTDS):
   Uses the exact bounded multilinear Boolean-to-continuous falsification polynomial
       K_C(u) = prod_{m=1}^{k} (1 + h_{C,m} * u_{i_m}) / 2   in [0, 1]
   for u in [-1, 1]^n, coupled with adaptive clause-stress weights a_C (inspired by
   continuous-time dynamical SAT systems, da_C/dt = a_C * K_C(u)) and prefix-suffix
   exact gradients in O(sum |C|). Scores each variable by its bidirectional stressed
   sensitivity L_i = sum_{C ni i} a_C * |dK_C / du_i|, weighted symmetrically across
   positive and negative literal polarities (min/product balance).

3. `build_adaptive_ctds_cubes`:
   Adaptive recursive Cube-and-Conquer tree builder that simplifies Phi|_C via unit
   propagation at every internal node, prunes immediately on unit-prop conflict while
   preserving a 100% tautological cube partition, and re-evaluates `ctds_hypergraph_leverage`
   on the live residual subformula.
"""

from __future__ import annotations

import itertools
import math
from typing import Dict, List, Sequence, Tuple

import numpy as np


def simplify_cnf_unit_prop(
    n_vars: int,
    clauses: Sequence[Sequence[int]],
    assumptions: Sequence[int],
) -> Tuple[List[List[int]], Dict[int, bool], bool]:
    """Simplify CNF under partial assignment via unit propagation.

    Returns (residual_clauses, assignment_map, hit_conflict).
    """
    assign: Dict[int, bool] = {}
    for lit in assumptions:
        v = abs(lit)
        val = lit > 0
        if v in assign:
            if assign[v] != val:
                return [], assign, True
        else:
            assign[v] = val

    active = [list(cl) for cl in clauses]
    while True:
        next_active: List[List[int]] = []
        new_units: List[int] = []
        for cl in active:
            sat = False
            rem: List[int] = []
            for lit in cl:
                v = abs(lit)
                if v in assign:
                    if assign[v] == (lit > 0):
                        sat = True
                        break
                else:
                    rem.append(lit)
            if sat:
                continue
            if not rem:
                return [], assign, True
            if len(rem) == 1:
                new_units.append(rem[0])
            else:
                next_active.append(rem)
        if not new_units:
            return next_active, assign, False
        for u in new_units:
            v = abs(u)
            val = u > 0
            if v in assign:
                if assign[v] != val:
                    return [], assign, True
            else:
                assign[v] = val
        active = next_active


def _pack_clauses_by_arity(
    clauses: Sequence[Sequence[int]],
) -> List[Tuple[int, np.ndarray, np.ndarray]]:
    """Group non-tautological clauses of arity >= 2 into contiguous numpy arrays."""
    by_k: Dict[int, Tuple[List[List[int]], List[List[float]]]] = {}
    for cl in clauses:
        k = len(cl)
        if k < 2:
            continue
        idxs = [abs(lit) - 1 for lit in cl]
        if len(set(idxs)) != k:
            continue
        # Forbidden corner sets each literal to False: -1 if lit > 0 else +1
        h = [-1.0 if lit > 0 else 1.0 for lit in cl]
        if k not in by_k:
            by_k[k] = ([], [])
        by_k[k][0].append(idxs)
        by_k[k][1].append(h)

    packed: List[Tuple[int, np.ndarray, np.ndarray]] = []
    for k in sorted(by_k.keys()):
        idx_list, h_list = by_k[k]
        packed.append((
            k,
            np.asarray(idx_list, dtype=np.int32),
            np.asarray(h_list, dtype=np.float64),
        ))
    return packed


def multi_arity_tensor_leverage(
    n_vars: int,
    clauses: Sequence[Sequence[int]],
    n_starts: int = 8,
    n_iters: int = 30,
    seed: int = 2026,
    alpha_shift: float = 0.35,
) -> np.ndarray:
    """Unbounded S-HOPM ablation on ||u||_2 = sqrt(n) with w_k = 1/(k*sqrt(M_k))."""
    packed = _pack_clauses_by_arity(clauses)
    if not packed:
        return np.zeros(n_vars, dtype=np.float64)

    packed_groups = [
        (k, idx_arr, h_arr, 1.0 / (float(k) * math.sqrt(float(idx_arr.shape[0]))))
        for k, idx_arr, h_arr in packed
    ]

    def eval_potential_and_grad(u: np.ndarray) -> Tuple[float, np.ndarray]:
        grad = np.zeros(n_vars, dtype=np.float64)
        pot = 0.0
        for k, idx_arr, h_arr, w_k in packed_groups:
            a = h_arr * u[idx_arr]
            m_k = a.shape[0]
            pref = np.ones((m_k, k), dtype=np.float64)
            suff = np.ones((m_k, k), dtype=np.float64)
            for j in range(1, k):
                pref[:, j] = pref[:, j - 1] * a[:, j - 1]
            for j in range(k - 2, -1, -1):
                suff[:, j] = suff[:, j + 1] * a[:, j + 1]
            pot -= w_k * float(np.sum(pref[:, -1] * a[:, -1]))
            contrib = (-w_k) * h_arr * pref * suff
            np.add.at(grad, idx_arr.ravel(), contrib.ravel())
        return pot, grad

    rng = np.random.default_rng(seed)
    scale = math.sqrt(float(n_vars))
    best_pot = -1e300
    best_grad = np.zeros(n_vars, dtype=np.float64)

    for _ in range(n_starts):
        u = rng.standard_normal(n_vars)
        u = u * (scale / (np.linalg.norm(u) + 1e-15))
        for _ in range(n_iters):
            _, g = eval_potential_and_grad(u)
            g_norm = np.linalg.norm(g)
            if g_norm < 1e-15:
                break
            g_scaled = g * (scale / g_norm)
            u_new = (1.0 - alpha_shift) * g_scaled + alpha_shift * u
            u_norm = np.linalg.norm(u_new)
            if u_norm < 1e-15:
                break
            u_new = u_new * (scale / u_norm)
            if np.linalg.norm(u_new - u) < 1e-6 * scale:
                u = u_new
                break
            u = u_new
        pot, g = eval_potential_and_grad(u)
        if abs(pot) > best_pot:
            best_pot = abs(pot)
            best_grad = np.abs(g)

    return best_grad


def ctds_hypergraph_leverage(
    n_vars: int,
    clauses: Sequence[Sequence[int]],
    n_starts: int = 6,
    n_steps: int = 35,
    dt_u: float = 0.25,
    dt_a: float = 0.35,
    seed: int = 2026,
) -> np.ndarray:
    """Matrix-free O(sum |C|) bounded multilinear hypergraph + clause-stress CTDS leverage.

    For each clause C of arity k, its exact multilinear falsification polynomial on
    the hypercube u in [-1, 1]^n is:
        K_C(u) = prod_{m=1}^{k} (1 + h_{C,m} * u_{i_m}) / 2   in [0, 1]
    We evolve continuous spins u in [-1, 1]^n by gradient descent on the stressed
    energy V(u, a) = sum_C a_C * (2^(k/2) * K_C(u))^2 while evolving clause stress
    weights a_C via multiplicative stress growth:
        a_C <- a_C * exp(dt_a * 2^(k/2) * K_C(u)),  normalized to mean(a) = 1.

    The factor 2^(k/2) keeps moderate arities (k=3,4,5,8,10) numerically comparable
    near u=0 without letting a single k=2 symmetry-breaking clause dominate.
    After integration across multi-start trajectories, each variable's score is the
    balanced bidirectional stressed sensitivity:
        score(i) = pos_sens(i) * neg_sens(i) + 0.1 * (pos_sens(i) + neg_sens(i))
    so variables that tightly couple BOTH polarities inside the stressed UNSAT core
    rank highest (mirroring AlphaMapleSAT's product-plus-sum branching heuristic,
    driven by continuous hypergraph stress instead of discrete lookahead).
    """
    packed = _pack_clauses_by_arity(clauses)
    if not packed:
        return np.zeros(n_vars, dtype=np.float64)

    # Mild arity rescaling: sqrt(2^k) / k keeps k=3..10 informative without boundary blowup
    # Cap exponent at 10 so k=15 stays well-conditioned.
    arity_scales = [
        math.pow(2.0, min(k, 10) * 0.45) / float(k)
        for k, _, _ in packed
    ]

    rng = np.random.default_rng(seed)
    total_pos = np.zeros(n_vars, dtype=np.float64)
    total_neg = np.zeros(n_vars, dtype=np.float64)

    for _ in range(n_starts):
        # Start near center of hypercube with mild random perturbation
        u = rng.uniform(-0.25, 0.25, size=n_vars)
        # Per-group clause stress weights initialized uniformly to 1.0
        stress = [np.ones(idx_arr.shape[0], dtype=np.float64) for _, idx_arr, _ in packed]

        for step in range(n_steps):
            grad_u = np.zeros(n_vars, dtype=np.float64)
            mean_stress_acc = 0.0
            total_m = 0

            for g_idx, (k, idx_arr, h_arr) in enumerate(packed):
                sc = arity_scales[g_idx]
                a_w = stress[g_idx]
                # Factors f[m, j] = (1 + h[m, j] * u[idx[m, j]]) * 0.5  in [0, 1]
                f = 0.5 * (1.0 + h_arr * u[idx_arr])
                m_k = f.shape[0]
                pref = np.ones((m_k, k), dtype=np.float64)
                suff = np.ones((m_k, k), dtype=np.float64)
                for j in range(1, k):
                    pref[:, j] = pref[:, j - 1] * f[:, j - 1]
                for j in range(k - 2, -1, -1):
                    suff[:, j] = suff[:, j + 1] * f[:, j + 1]
                k_val = pref[:, -1] * f[:, -1]  # [M_k] in [0, 1]

                # d/du_i [ a_w * (sc * K_C)^2 ] = 2 * a_w * sc^2 * K_C * (0.5 * h * pref * suff)
                # = a_w * sc^2 * K_C * h * pref * suff
                coeff = (a_w * (sc * sc) * k_val)[:, None]
                d_u = coeff * h_arr * pref * suff
                np.add.at(grad_u, idx_arr.ravel(), d_u.ravel())

                # Multiplicative clause stress growth (bounded exponent to prevent overflow)
                growth = np.clip(dt_a * sc * k_val, 0.0, 1.5)
                a_w = a_w * np.exp(growth)
                stress[g_idx] = a_w
                mean_stress_acc += float(np.sum(a_w))
                total_m += m_k

                # Accumulate bidirectional stressed sensitivity on the final 5 steps
                if step >= n_steps - 5:
                    sens = (a_w * sc)[:, None] * (0.5 * pref * suff)
                    # h == -1 means positive literal in clause; h == +1 means negative literal
                    pos_mask = h_arr < 0.0
                    neg_mask = ~pos_mask
                    if np.any(pos_mask):
                        np.add.at(total_pos, idx_arr[pos_mask], sens[pos_mask])
                    if np.any(neg_mask):
                        np.add.at(total_neg, idx_arr[neg_mask], sens[neg_mask])

            # Normalize global clause stress to mean 1.0
            if total_m > 0 and mean_stress_acc > 1e-15:
                inv_mean = float(total_m) / mean_stress_acc
                for g_idx in range(len(stress)):
                    stress[g_idx] *= inv_mean

            # Normalized gradient descent step clipped to hypercube [-0.95, 0.95]^n
            g_max = float(np.max(np.abs(grad_u)))
            if g_max > 1e-15:
                u = np.clip(u - dt_u * (grad_u / g_max), -0.95, 0.95)

    # Bidirectional product + sum balance (rewards variables stressed in BOTH polarities)
    pos_norm = total_pos / (float(np.max(total_pos)) + 1e-15)
    neg_norm = total_neg / (float(np.max(total_neg)) + 1e-15)
    return pos_norm * neg_norm + 0.1 * (pos_norm + neg_norm)


def select_split_vars_degree(n_vars: int, clauses: Sequence[Sequence[int]], depth: int) -> List[int]:
    """Static top-depth variables by clause occurrence degree."""
    deg = [0] * (n_vars + 1)
    for cl in clauses:
        for lit in cl:
            deg[abs(lit)] += 1
    ranked = sorted(range(1, n_vars + 1), key=lambda v: (-deg[v], v))
    return ranked[:depth]


def select_split_vars_hypergraph_static(
    n_vars: int,
    clauses: Sequence[Sequence[int]],
    depth: int,
) -> List[int]:
    """Static top-depth variables by unbounded S-HOPM ablation."""
    lev = multi_arity_tensor_leverage(n_vars, clauses, n_starts=8, n_iters=30, seed=2026)
    ranked = sorted(range(1, n_vars + 1), key=lambda v: (-float(lev[v - 1]), v))
    return ranked[:depth]


def select_split_vars_ctds_static(
    n_vars: int,
    clauses: Sequence[Sequence[int]],
    depth: int,
) -> List[int]:
    """Static top-depth variables by bounded multilinear hypergraph CTDS leverage."""
    lev = ctds_hypergraph_leverage(n_vars, clauses, n_starts=6, n_steps=35, seed=2026)
    ranked = sorted(range(1, n_vars + 1), key=lambda v: (-float(lev[v - 1]), v))
    return ranked[:depth]


def build_static_cubes(split_vars: Sequence[int]) -> List[List[int]]:
    """Build all 2^d complete disjoint cubes over split_vars."""
    return [[int(v * s) for v, s in zip(split_vars, signs)]
            for signs in itertools.product((1, -1), repeat=len(split_vars))]


def build_adaptive_ctds_cubes(
    n_vars: int,
    clauses: Sequence[Sequence[int]],
    max_depth: int,
) -> Tuple[List[List[int]], Dict[str, int]]:
    """Adaptive recursive Cube-and-Conquer tree using live residual CTDS hypergraph leverage."""
    leaves: List[List[int]] = []
    stats = {"pruned_early_nodes": 0, "max_depth_leaves": 0, "total_internal_splits": 0}

    def recurse(cube: List[int], res_clauses: List[List[int]], assigned: Dict[int, bool], depth: int) -> None:
        if depth >= max_depth or not res_clauses:
            leaves.append(cube)
            stats["max_depth_leaves"] += 1
            return

        lev = ctds_hypergraph_leverage(
            n_vars,
            res_clauses,
            n_starts=4,
            n_steps=25,
            seed=2026 + depth * 97 + len(leaves),
        )
        best_v = None
        best_score = -1.0
        for v in range(1, n_vars + 1):
            if v in assigned:
                continue
            sc = float(lev[v - 1])
            if sc > best_score:
                best_score = sc
                best_v = v
        if best_v is None:
            leaves.append(cube)
            stats["max_depth_leaves"] += 1
            return

        stats["total_internal_splits"] += 1
        for sign in (1, -1):
            lit = best_v * sign
            child_cube = cube + [lit]
            c_res, c_asgn, hit_conf = simplify_cnf_unit_prop(n_vars, res_clauses, [lit])
            if hit_conf:
                leaves.append(child_cube)
                stats["pruned_early_nodes"] += 1
            else:
                merged_asgn = dict(assigned)
                merged_asgn.update(c_asgn)
                recurse(child_cube, c_res, merged_asgn, depth + 1)

    init_res, init_asgn, init_conf = simplify_cnf_unit_prop(n_vars, clauses, [])
    if init_conf:
        return [[]], stats
    recurse([], init_res, init_asgn, 0)
    return leaves, stats
