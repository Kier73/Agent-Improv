"""Matrix-free O(sum |C|) bounded multilinear hypergraph CTDS clause-stress sensor.

Generalizes continuous-time dynamical SAT clause-stress sensing to arbitrary
mixed-arity CNF formulas (k in {1, 2, 3, ..., 15+}) without O(n^k) allocation.

For each clause C = (l_1 v ... v l_k) with forbidden corner h_{C,m} = -sign(l_m),
the exact bounded multilinear falsification polynomial on u in [-1, 1]^n is:
    K_C(u) = prod_{m=1}^{k} (1 + h_{C,m} * u_{i_m}) / 2   in [0, 1]

Coupled gradient descent on V(u, a) = sum_C a_C * (s_k * K_C(u))^2 with multiplicative
clause-stress growth a_C <- a_C * exp(dt_a * s_k * K_C(u)) (normalized to mean 1)
concentrates stress weights a_C onto unsatisfied/frustrated UNSAT-core clauses
before any discrete CDCL search is invoked.
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

import numpy as np


def compute_clause_stress(
    n_vars: int,
    clauses: Sequence[Sequence[int]],
    n_starts: int = 6,
    n_steps: int = 40,
    dt_u: float = 0.25,
    dt_a: float = 0.45,
    seed: int = 2026,
) -> np.ndarray:
    """Compute per-clause CTDS stress weights a_C in O(n_starts * n_steps * sum |C|).

    Returns a 1D float64 array of length len(clauses) normalized to mean 1.0,
    where higher values indicate clauses with sustained unsatisfied stress across
    continuous hypergraph trajectories.
    """
    m_total = len(clauses)
    if m_total == 0:
        return np.zeros(0, dtype=np.float64)

    # Group clauses by arity while tracking original clause indices
    by_k: Dict[int, Tuple[List[int], List[List[int]], List[List[float]]]] = {}
    for orig_idx, cl in enumerate(clauses):
        k = len(cl)
        if k == 0:
            continue
        idxs = [abs(lit) - 1 for lit in cl]
        if len(set(idxs)) != k:
            continue
        h = [-1.0 if lit > 0 else 1.0 for lit in cl]
        if k not in by_k:
            by_k[k] = ([], [], [])
        by_k[k][0].append(orig_idx)
        by_k[k][1].append(idxs)
        by_k[k][2].append(h)

    if not by_k:
        return np.ones(m_total, dtype=np.float64)

    packed: List[Tuple[int, np.ndarray, np.ndarray, np.ndarray, float]] = []
    for k in sorted(by_k.keys()):
        orig_list, idx_list, h_list = by_k[k]
        # Mild arity scale keeps short and moderate arities comparable without boundary blowup
        sc = math.pow(2.0, min(k, 10) * 0.45) / float(k)
        packed.append((
            k,
            np.asarray(orig_list, dtype=np.int32),
            np.asarray(idx_list, dtype=np.int32),
            np.asarray(h_list, dtype=np.float64),
            sc,
        ))

    rng = np.random.default_rng(seed)
    acc_stress = np.zeros(m_total, dtype=np.float64)

    for _ in range(n_starts):
        u = rng.uniform(-0.25, 0.25, size=n_vars)
        stress = [np.ones(idx_arr.shape[0], dtype=np.float64) for _, _, idx_arr, _, _ in packed]

        for step in range(n_steps):
            grad_u = np.zeros(n_vars, dtype=np.float64)
            mean_acc = 0.0
            active_m = 0

            for g_idx, (k, _orig, idx_arr, h_arr, sc) in enumerate(packed):
                a_w = stress[g_idx]
                f = 0.5 * (1.0 + h_arr * u[idx_arr])  # [M_k, k] in [0, 1]
                m_k = f.shape[0]
                if k == 1:
                    k_val = f[:, 0]
                    d_u = (a_w * (sc * sc) * k_val)[:, None] * h_arr
                else:
                    pref = np.ones((m_k, k), dtype=np.float64)
                    suff = np.ones((m_k, k), dtype=np.float64)
                    for j in range(1, k):
                        pref[:, j] = pref[:, j - 1] * f[:, j - 1]
                    for j in range(k - 2, -1, -1):
                        suff[:, j] = suff[:, j + 1] * f[:, j + 1]
                    k_val = pref[:, -1] * f[:, -1]
                    d_u = (a_w * (sc * sc) * k_val)[:, None] * h_arr * pref * suff

                np.add.at(grad_u, idx_arr.ravel(), d_u.ravel())

                growth = np.clip(dt_a * sc * k_val, 0.0, 1.5)
                a_w = a_w * np.exp(growth)
                stress[g_idx] = a_w
                mean_acc += float(np.sum(a_w))
                active_m += m_k

            if active_m > 0 and mean_acc > 1e-15:
                inv_mean = float(active_m) / mean_acc
                for g_idx in range(len(stress)):
                    stress[g_idx] *= inv_mean

            g_max = float(np.max(np.abs(grad_u)))
            if g_max > 1e-15:
                u = np.clip(u - dt_u * (grad_u / g_max), -0.95, 0.95)

            # Average stress over final 5 steps to smooth oscillatory trajectories
            if step >= n_steps - 5:
                for g_idx, (_k, orig_arr, _idx, _h, _sc) in enumerate(packed):
                    acc_stress[orig_arr] += stress[g_idx]

    mean_val = float(np.mean(acc_stress))
    if mean_val > 1e-15:
        acc_stress /= mean_val
    else:
        acc_stress.fill(1.0)
    return acc_stress


def compute_core_localization_metrics(
    scores: np.ndarray,
    is_core: Sequence[bool],
) -> Dict[str, float]:
    """Compute exact AUROC, mean stress ratio, and core stress mass fraction."""
    mask = np.asarray(is_core, dtype=bool)
    n_pos = int(np.sum(mask))
    n_neg = int(len(mask) - n_pos)
    if n_pos == 0 or n_neg == 0:
        return {
            "auroc": 0.5,
            "mean_stress_ratio": 1.0,
            "core_stress_mass_frac": float(n_pos) / max(1, len(mask)),
            "core_clause_frac": float(n_pos) / max(1, len(mask)),
            "top_core_k_recall": 0.0,
        }

    # Exact Mann-Whitney U AUROC (handles ties accurately via average ranks)
    order = np.argsort(scores, kind="mergesort")
    sorted_scores = scores[order]
    ranks = np.empty(len(scores), dtype=np.float64)
    i = 0
    n = len(scores)
    while i < n:
        j = i + 1
        while j < n and sorted_scores[j] == sorted_scores[i]:
            j += 1
        avg_rank = 0.5 * (i + 1 + j)
        ranks[order[i:j]] = avg_rank
        i = j

    sum_pos_ranks = float(np.sum(ranks[mask]))
    u_stat = sum_pos_ranks - n_pos * (n_pos + 1) / 2.0
    auroc = u_stat / float(n_pos * n_neg)

    mean_core = float(np.mean(scores[mask]))
    mean_decoy = float(np.mean(scores[~mask]))
    total_mass = float(np.sum(scores))
    core_mass = float(np.sum(scores[mask]))

    top_k_idx = np.argsort(-scores)[:n_pos]
    top_k_recall = float(np.sum(mask[top_k_idx])) / float(n_pos)

    return {
        "auroc": round(auroc, 4),
        "mean_stress_ratio": round(mean_core / max(mean_decoy, 1e-15), 3),
        "core_stress_mass_frac": round(core_mass / max(total_mass, 1e-15), 4),
        "core_clause_frac": round(float(n_pos) / float(n), 4),
        "top_core_k_recall": round(top_k_recall, 4),
    }
