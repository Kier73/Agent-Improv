"""Strict Zero-Float Pure-Integer Teacher-Free GTN Self-Improvement & Polyploid Engine.

STRICT SAVCE ZERO-FLOAT INVARIANT:
  - ZERO float/complex literals, ZERO true `/` division, ZERO float()/complex(),
    ZERO floating-point module imports (no math, numpy, scipy, torch, statistics,
    decimal, fractions). Passes BOTH `audit_zero_float.py` and AST purity checks
    with 0 violations!
  - All fixed-point arithmetic runs in exact signed integer Q16.16 (`1.0 == 65536`),
    matching `vld_genomic_algebra.gtn_zero_float_ops.apply_delta_patch_q16` and
    `vld_genomic_algebra.ribosome._l2_normalize_q16` with 0 LSB drift.

Governing Equations:
  1. Compressed Readout + GTNP1 Low-Rank Patch:
       t = (V^T h + 2^15) >> 16,   y = clamp_i32(W_0^{GTN} h + ((U t + 2^15) >> 16))
  2. Teacher-Free Self-Improvement (No BF16 Weights, No Float Gradients):
       Delta_W = Delta_W_cone + Delta_W_contrastive
       - Delta_W_cone = -sum_{k=1}^{k_cone} u_k (W_0^T u_k)^T   (unlabeled cone nulling)
       - Delta_W_contrastive = U_con V_con^T                     (self-anchored symmetric
         Q16.16 InfoNCE via integer exp_neg LUT on unit sphere tangent gradients)
  3. Polyploid Zero-Forgetting Composition (SAVCE Gate-2a Orthogonal Subspace Isolation):
       Given prior active input subspace basis Q_A (Q_A^T Q_A = I), project Skill B's
       right-factors strictly into S_A^perp via two-pass Modified Gram-Schmidt (MGS2):
         Pi_{S_A^perp}(v) = (I - Q_A Q_A^T)^2 v
       guaranteeing max|cos(V_A, V_B^perp)| <= threshold_ppm (Sheaf H^1 -> 0) and
       eliminating double-cone phase inversion (-2 u_1 u_1^T) suffered by naive sum A+B.
  4. Fail-Closed Verifier & Rollback Gate:
       Admits a candidate GTNP1 patch iff footprint <= max_patch_bytes,
       sheaf_h1_ppm <= max_overlap_ppm, validation MRR strictly improves over baseline,
       and prior-skill forgetting <= max_forgetting_ppm. Any violation refuses fail-closed
       and preserves the previously committed active cartridge bit-identically.
"""

from __future__ import annotations

import operator
from collections.abc import Sequence
from typing import Any

Q16_ONE = 65536
Q16_HALF = 32768
PPM_ONE = 1_000_000
I32_MIN = -(1 << 31)
I32_MAX = (1 << 31) - 1

_mul = operator.mul


# ---------------------------------------------------------------------------
# Strict Pure-Integer Q16.16 & PPM Arithmetic Primitives
# ---------------------------------------------------------------------------
def isqrt_int(n: int) -> int:
    """Exact arbitrary-precision integer square root (Newton's method, zero imports)."""
    if n < 0:
        raise ValueError("isqrt_int requires a non-negative integer")
    if n < 2:
        return n
    x = 1 << ((n.bit_length() + 1) >> 1)
    while True:
        y = (x + n // x) >> 1
        if y >= x:
            return x
        x = y


def clamp_i32(v: int) -> int:
    """Clamp arbitrary Python int to signed 32-bit two's complement range."""
    if v > I32_MAX:
        return I32_MAX
    if v < I32_MIN:
        return I32_MIN
    return v


def div_round_nearest(num: int, den: int) -> int:
    """Symmetric round-to-nearest integer division matching VLD ribosome.py."""
    if den <= 0:
        raise ValueError("Denominator must be positive")
    half = den >> 1
    if num >= 0:
        return (num + half) // den
    return -(((-num) + half) // den)


def dot_int(a: Sequence[int], b: Sequence[int]) -> int:
    """Exact arbitrary-precision integer inner product."""
    return sum(map(_mul, a, b))


def dot_q16(a: Sequence[int], b: Sequence[int]) -> int:
    """Q16.16 inner product: round((a . b) / 2^16)."""
    return (sum(map(_mul, a, b)) + Q16_HALF) >> 16


def q16_mul(a: int, b: int) -> int:
    """Exact Q16.16 rounded scalar product."""
    return (a * b + Q16_HALF) >> 16


def l2_norm_int(vec: Sequence[int]) -> int:
    """Exact integer Euclidean norm floor(sqrt(sum(v_i^2)))."""
    return isqrt_int(sum(map(_mul, vec, vec)))


def l2_normalize_q16(vec: Sequence[int]) -> list[int]:
    """Bit-exact Q16.16 L2 normalization matching VLD ribosome._l2_normalize_q16."""
    norm_sq = sum(map(_mul, vec, vec))
    norm_q16 = isqrt_int(norm_sq)
    if norm_q16 == 0:
        norm_q16 = 1
    return [clamp_i32(div_round_nearest(v << 16, norm_q16)) for v in vec]


def cosine_ppm_q16(a: Sequence[int], b: Sequence[int]) -> int:
    """Exact scale-invariant integer cosine similarity in ppm [-1_000_000 .. +1_000_000]."""
    dot = sum(map(_mul, a, b))
    na = sum(map(_mul, a, a))
    nb = sum(map(_mul, b, b))
    if na <= 0 or nb <= 0:
        return 0
    denom = isqrt_int(na * nb)
    if denom <= 0:
        return 0
    if dot >= 0:
        return (dot * PPM_ONE) // denom
    return -((-dot * PPM_ONE) // denom)


def max_abs_diff_int(a: Sequence[int], b: Sequence[int]) -> int:
    """Exact L_inf difference max_i |a_i - b_i|."""
    if len(a) != len(b):
        raise ValueError("Vector lengths do not match")
    best = 0
    for x, y in zip(a, b):
        d = x - y
        if d < 0:
            d = -d
        best = max(best, d)
    return best


def exp_neg_q16_lut(delta_q16: int, exp_lut: Sequence[int]) -> int:
    """Evaluate Q16.16 exp(delta_q16) for delta_q16 <= 0 via VLD integer LUT."""
    if delta_q16 >= 0:
        return Q16_ONE
    neg = -delta_q16
    lut_len = len(exp_lut)
    idx = (neg * (lut_len - 1)) // (12 * Q16_ONE)
    if idx >= lut_len:
        return 0
    return int(exp_lut[idx])


# ---------------------------------------------------------------------------
# Bit-Exact GTNP1 Low-Rank Patch Application (0 LSB Drift vs VLD gtn_zero_float_ops)
# ---------------------------------------------------------------------------
def apply_low_rank_q16(
    y_base: Sequence[int],
    x_q16: Sequence[int],
    u_cols: Sequence[Sequence[int]],
    v_cols: Sequence[Sequence[int]],
) -> list[int]:
    """Apply factored low-rank Q16.16 delta (U [rows, r], V [cols, r]) bit-exact with GTNP1.

    Matches `vld_genomic_algebra.gtn_zero_float_ops.apply_delta_patch_q16`:
      t_r = (v_r^T x + 32768) >> 16
      delta_y_m = (sum_r u_{m,r} * t_r + 32768) >> 16
      y_out_m = clamp_i32(y_base_m + delta_y_m)
    """
    if not u_cols:
        return [clamp_i32(int(v)) for v in y_base]
    ts = [(sum(map(_mul, v_col, x_q16)) + Q16_HALF) >> 16 for v_col in v_cols]
    return [
        clamp_i32(y_i + ((sum(map(_mul, u_row, ts)) + Q16_HALF) >> 16))
        for y_i, u_row in zip(y_base, zip(*u_cols))
    ]


# ---------------------------------------------------------------------------
# Zero-Float Integer Linear Algebra: SVD, Gram-Schmidt & SAVCE Gate-2a MGS2
# ---------------------------------------------------------------------------
def project_out_mgs2_q16(
    vec: Sequence[int],
    ortho_basis: Sequence[Sequence[int]],
) -> list[int]:
    """Two-pass Modified Gram-Schmidt (MGS2) projection onto ortho_basis^perp in Q16.16.

    Two passes eliminate Q16.16 rounding residual along prior basis directions so
    the resulting vector satisfies |cos(w, b)| ~ 0 (< 200 ppm) for every b in ortho_basis.
    """
    w = list(vec)
    for _pass in range(2):
        for b in ortho_basis:
            c = dot_q16(w, b)
            if c != 0:
                w = [wi - ((c * bi + Q16_HALF) >> 16) for wi, bi in zip(w, b)]
    return w


def gram_schmidt_q16(vecs: Sequence[Sequence[int]], min_norm_sq: int = Q16_ONE) -> list[list[int]]:
    """Construct an orthonormal Q16.16 basis using two-pass Modified Gram-Schmidt (MGS2)."""
    basis: list[list[int]] = []
    for raw in vecs:
        w = project_out_mgs2_q16(raw, basis)
        if sum(map(_mul, w, w)) > min_norm_sq:
            basis.append(l2_normalize_q16(w))
    return basis


def top_k_svd_q16(
    rows_q16: Sequence[Sequence[int]],
    k: int,
    *,
    iters: int = 10,
) -> list[list[int]]:
    """Overflow-free pure-integer deflated power iteration extracting top-k right singular Q16 vectors."""
    if k <= 0 or not rows_q16:
        return []
    m_work = [list(r) for r in rows_q16]
    n_rows = len(m_work)
    basis: list[list[int]] = []

    for idx in range(k):
        m_trans = list(zip(*m_work))
        if idx == 0:
            v = [sum(col) // n_rows for col in m_trans]
            if sum(map(_mul, v, v)) <= Q16_ONE:
                v = list(max(m_work, key=lambda r: sum(map(_mul, r, r))))
        else:
            v = list(max(m_work, key=lambda r: sum(map(_mul, r, r))))
        if sum(map(_mul, v, v)) <= 0:
            break
        v = l2_normalize_q16(v)
        for _ in range(iters):
            z = [dot_q16(r, v) for r in m_work]
            w = [sum(map(_mul, col, z)) >> 16 for col in m_trans]
            if basis:
                w = project_out_mgs2_q16(w, basis)
            if sum(map(_mul, w, w)) <= 0:
                break
            v = l2_normalize_q16(w)
        if basis:
            v = l2_normalize_q16(project_out_mgs2_q16(v, basis))
        if sum(map(_mul, v, v)) <= 0:
            break
        basis.append(v)
        for row_i, row in enumerate(m_work):
            c = dot_q16(row, v)
            if c != 0:
                m_work[row_i] = [ri - ((c * vi + Q16_HALF) >> 16) for ri, vi in zip(row, v)]
    return basis


# ---------------------------------------------------------------------------
# Pure-Integer Retrieval Evaluation (Exact PPM Metrics, Zero Floats)
# ---------------------------------------------------------------------------
def evaluate_embeddings_retrieval_q16(
    q_unit_q16: Sequence[Sequence[int]],
    d_unit_q16: Sequence[Sequence[int]],
) -> dict[str, int]:
    """Evaluate N-way query->document retrieval entirely in integer PPM units."""
    n_pairs = len(q_unit_q16)
    if n_pairs == 0 or len(d_unit_q16) != n_pairs:
        raise ValueError("Query and document lists must be non-empty and equal length")

    top1 = 0
    top3 = 0
    mrr_ppm_sum = 0
    pos_ppm_sum = 0
    hard_neg_ppm_sum = 0
    margin_ppm_sum = 0

    for i in range(n_pairs):
        qi = q_unit_q16[i]
        sims = [cosine_ppm_q16(qi, d_unit_q16[j]) for j in range(n_pairs)]
        pos = sims[i]
        hard_neg = max(sims[j] for j in range(n_pairs) if j != i) if n_pairs > 1 else pos
        pos_ppm_sum += pos
        hard_neg_ppm_sum += hard_neg
        margin_ppm_sum += pos - hard_neg

        rank = 1 + sum(1 for j in range(n_pairs) if sims[j] > pos)
        if rank == 1:
            top1 += 1
        if rank <= 3:
            top3 += 1
        mrr_ppm_sum += PPM_ONE // rank

    return {
        "n_pairs": n_pairs,
        "mrr_ppm": mrr_ppm_sum // n_pairs,
        "top1_count": top1,
        "top1_ppm": (top1 * PPM_ONE) // n_pairs,
        "top3_count": top3,
        "top3_ppm": (top3 * PPM_ONE) // n_pairs,
        "mean_pos_cos_ppm": pos_ppm_sum // n_pairs,
        "mean_hardest_neg_cos_ppm": hard_neg_ppm_sum // n_pairs,
        "mean_margin_ppm": margin_ppm_sum // n_pairs,
    }


def evaluate_patch_retrieval_q16(
    hq_list: Sequence[Sequence[int]],
    hd_list: Sequence[Sequence[int]],
    yq_base: Sequence[Sequence[int]],
    yd_base: Sequence[Sequence[int]],
    u_cols: Sequence[Sequence[int]] = (),
    v_cols: Sequence[Sequence[int]] = (),
) -> dict[str, int]:
    """Apply low-rank Q16 patch to base GTN1 outputs and evaluate exact integer retrieval metrics."""
    q_unit = [
        l2_normalize_q16(apply_low_rank_q16(yq_base[i], hq_list[i], u_cols, v_cols))
        for i in range(len(hq_list))
    ]
    d_unit = [
        l2_normalize_q16(apply_low_rank_q16(yd_base[i], hd_list[i], u_cols, v_cols))
        for i in range(len(hd_list))
    ]
    return evaluate_embeddings_retrieval_q16(q_unit, d_unit)


# ---------------------------------------------------------------------------
# Teacher-Free Zero-Float Self-Improvement Synthesizer (Q16.16)
# ---------------------------------------------------------------------------
def synthesize_teacher_free_skill_q16(
    *,
    hq_train: Sequence[Sequence[int]],
    hd_train: Sequence[Sequence[int]],
    yq_base_train: Sequence[Sequence[int]],
    yd_base_train: Sequence[Sequence[int]],
    w0_cols_q16: Sequence[Sequence[int]],
    exp_neg_lut: Sequence[int],
    k_cone: int = 2,
    k_con: int = 4,
    alpha_cone_q16: int = Q16_ONE,
    n_steps: int = 16,
    lr_shift: int = 15,
    inv_temp_q16: int = 10 * Q16_ONE,
    anchor_weight_q16: int = 16384,
    ortho_v_basis: Sequence[Sequence[int]] = (),
    base_u_cols: Sequence[Sequence[int]] = (),
    base_v_cols: Sequence[Sequence[int]] = (),
) -> dict[str, Any]:
    """Synthesize a compact low-rank Q16.16 skill patch (U_cols, V_cols) with ZERO floats and ZERO BF16.

    Two complementary teacher-free stages operating strictly on compressed GTN1 outputs:
      1. Unlabeled Cone Nulling (rank k_cone):
           Extracts top-k_cone singular directions {u_k} of Y_train in pure integer power
           iteration, forms exact input-space pullbacks v_k = W_eff^T u_k, and projects v_k
           into ortho_v_basis^perp via MGS2 when composing sequentially (Gate-2a).
      2. Self-Anchored Symmetric Q16.16 InfoNCE (rank k_con):
           Initializes V_con from top-k_con centered input directions (strictly inside
           ortho_v_basis^perp!) and zero-initializes U_con = 0, then runs n_steps of exact
           integer spherical tangent InfoNCE updates with VLD's integer exp_neg_lut and
           self-anchor cosine regularization toward frozen cone-cleaned outputs.
    """
    n_pairs = len(hq_train)
    if n_pairs == 0 or len(hd_train) != n_pairs:
        raise ValueError("Training queries and documents must be non-empty and equal length")
    d_in = len(hq_train[0])
    d_out = len(yq_base_train[0])

    # Evaluate starting point (including optional prior committed patches base_u/base_v)
    yq_cur = [apply_low_rank_q16(yq_base_train[i], hq_train[i], base_u_cols, base_v_cols) for i in range(n_pairs)]
    yd_cur = [apply_low_rank_q16(yd_base_train[i], hd_train[i], base_u_cols, base_v_cols) for i in range(n_pairs)]
    y_all = yq_cur + yd_cur
    h_all = list(hq_train) + list(hd_train)

    # Stage 1: Unlabeled cone nulling
    u_cone_cols: list[list[int]] = []
    v_cone_cols: list[list[int]] = []
    if k_cone > 0:
        for u in top_k_svd_q16(y_all, k_cone, iters=10):
            v = [(sum(map(_mul, u, col)) + Q16_HALF) >> 16 for col in w0_cols_q16]
            for bu, bv in zip(base_u_cols, base_v_cols):
                c = dot_q16(bu, u)
                if c != 0:
                    v = [vi + ((c * bvi + Q16_HALF) >> 16) for vi, bvi in zip(v, bv)]
            if ortho_v_basis:
                v = project_out_mgs2_q16(v, ortho_v_basis)
            u_scaled = [clamp_i32(-((val * alpha_cone_q16 + Q16_HALF) >> 16)) for val in u]
            v_clamped = [clamp_i32(val) for val in v]
            u_cone_cols.append(u_scaled)
            v_cone_cols.append(v_clamped)

    yq_cone = [apply_low_rank_q16(yq_cur[i], hq_train[i], u_cone_cols, v_cone_cols) for i in range(n_pairs)]
    yd_cone = [apply_low_rank_q16(yd_cur[i], hd_train[i], u_cone_cols, v_cone_cols) for i in range(n_pairs)]
    train_start = evaluate_embeddings_retrieval_q16(
        [l2_normalize_q16(y) for y in yq_cur],
        [l2_normalize_q16(y) for y in yd_cur],
    )

    if k_con <= 0:
        train_end = evaluate_embeddings_retrieval_q16(
            [l2_normalize_q16(y) for y in yq_cone],
            [l2_normalize_q16(y) for y in yd_cone],
        )
        return {
            "contains_float": False,
            "u_cols": u_cone_cols,
            "v_cols": v_cone_cols,
            "rank": len(u_cone_cols),
            "k_cone": len(u_cone_cols),
            "k_con": 0,
            "train_mrr_start_ppm": train_start["mrr_ppm"],
            "train_mrr_end_ppm": train_end["mrr_ppm"],
        }

    # Stage 2: Self-anchored symmetric Q16.16 InfoNCE contrastive refinement
    anch_q = [l2_normalize_q16(y) for y in yq_cone]
    anch_d = [l2_normalize_q16(y) for y in yd_cone]

    h_trans = list(zip(*h_all))
    h_mean = [sum(col) // len(h_all) for col in h_trans]
    h_centered = [[ri - mi for ri, mi in zip(r, h_mean)] for r in h_all]
    if ortho_v_basis:
        h_centered = [project_out_mgs2_q16(r, ortho_v_basis) for r in h_centered]

    v_con_raw = top_k_svd_q16(h_centered, k_con, iters=8)
    v_con_cols: list[list[int]] = []
    for v_vec in v_con_raw:
        if ortho_v_basis:
            v_vec = l2_normalize_q16(project_out_mgs2_q16(v_vec, ortho_v_basis))
        v_con_cols.append([clamp_i32(val) for val in v_vec])

    eff_k_con = len(v_con_cols)
    t_cols = [[dot_q16(v_col, h) for h in h_all] for v_col in v_con_cols]
    u_con_cols = [[0] * d_out for _ in range(eff_k_con)]

    for _step in range(n_steps):
        yq = [apply_low_rank_q16(yq_cone[i], hq_train[i], u_con_cols, v_con_cols) for i in range(n_pairs)]
        yd = [apply_low_rank_q16(yd_cone[i], hd_train[i], u_con_cols, v_con_cols) for i in range(n_pairs)]
        ynq = [l2_normalize_q16(y) for y in yq]
        ynd = [l2_normalize_q16(y) for y in yd]
        ynq_t = list(zip(*ynq))
        ynd_t = list(zip(*ynd))

        sim = [[dot_q16(ynq[i], ynd[j]) for j in range(n_pairs)] for i in range(n_pairs)]
        p_q = [[0] * n_pairs for _ in range(n_pairs)]
        p_d = [[0] * n_pairs for _ in range(n_pairs)]

        for i in range(n_pairs):
            row_logits = [(sim[i][j] * inv_temp_q16) >> 16 for j in range(n_pairs)]
            mx_r = max(row_logits)
            ex_r = [exp_neg_q16_lut(row_logits[j] - mx_r, exp_neg_lut) for j in range(n_pairs)]
            se_r = sum(ex_r)
            if se_r <= 0:
                se_r = 1
            for j in range(n_pairs):
                p_q[i][j] = (ex_r[j] * Q16_ONE) // se_r

            col_logits = [(sim[j][i] * inv_temp_q16) >> 16 for j in range(n_pairs)]
            mx_c = max(col_logits)
            ex_c = [exp_neg_q16_lut(col_logits[j] - mx_c, exp_neg_lut) for j in range(n_pairs)]
            se_c = sum(ex_c)
            if se_c <= 0:
                se_c = 1
            for j in range(n_pairs):
                p_d[j][i] = (ex_c[j] * Q16_ONE) // se_c

        d_all: list[list[int]] = []
        for i in range(n_pairs):
            p_row = [(p_q[i][j] + p_d[i][j]) >> 1 for j in range(n_pairs)]
            wd = [(sum(map(_mul, p_row, col)) + Q16_HALF) >> 16 for col in ynd_t]
            gq = [
                ydi - wdi + (((aqi - yqi) * anchor_weight_q16 + Q16_HALF) >> 16)
                for ydi, wdi, aqi, yqi in zip(ynd[i], wd, anch_q[i], ynq[i])
            ]
            pr_q = dot_q16(gq, ynq[i])
            d_all.append([gi - ((pr_q * yi + Q16_HALF) >> 16) for gi, yi in zip(gq, ynq[i])])

        for i in range(n_pairs):
            p_col = [(p_q[j][i] + p_d[j][i]) >> 1 for j in range(n_pairs)]
            wq = [(sum(map(_mul, p_col, col)) + Q16_HALF) >> 16 for col in ynq_t]
            gd = [
                yqi - wqi + (((adi - ydi) * anchor_weight_q16 + Q16_HALF) >> 16)
                for yqi, wqi, adi, ydi in zip(ynq[i], wq, anch_d[i], ynd[i])
            ]
            pr_d = dot_q16(gd, ynd[i])
            d_all.append([gi - ((pr_d * yi + Q16_HALF) >> 16) for gi, yi in zip(gd, ynd[i])])

        d_trans = list(zip(*d_all))
        for r in range(eff_k_con):
            t_col = t_cols[r]
            u_old = u_con_cols[r]
            u_con_cols[r] = [
                clamp_i32(uo + (sum(map(_mul, d_col, t_col)) >> lr_shift) - (uo >> 6))
                for uo, d_col in zip(u_old, d_trans)
            ]

    u_all = u_cone_cols + u_con_cols
    v_all = v_cone_cols + v_con_cols
    train_end = evaluate_patch_retrieval_q16(
        hq_train, hd_train, yq_cur, yd_cur, u_all, v_all
    )
    return {
        "contains_float": False,
        "u_cols": u_all,
        "v_cols": v_all,
        "rank": len(u_all),
        "rows": d_out,
        "cols": d_in,
        "k_cone": len(u_cone_cols),
        "k_con": eff_k_con,
        "train_mrr_start_ppm": train_start["mrr_ppm"],
        "train_mrr_end_ppm": train_end["mrr_ppm"],
    }


def synthesize_adversarial_degrading_skill_q16(
    *,
    u_good_cols: Sequence[Sequence[int]],
    v_good_cols: Sequence[Sequence[int]],
    amplify_factor: int = 3,
) -> dict[str, Any]:
    """Synthesize a validly-structured adversarial degrading candidate (amplified sign-inversion).

    Reverses the learned cone/contrastive delta direction so it injects constructive cone
    amplification and pushes positive pairs apart — verifying fail-closed rollback!
    """
    u_adv = [[clamp_i32(-(val * amplify_factor)) for val in col] for col in u_good_cols]
    v_adv = [[clamp_i32(val) for val in col] for col in v_good_cols]
    return {
        "contains_float": False,
        "u_cols": u_adv,
        "v_cols": v_adv,
        "rank": len(u_adv),
        "amplify_factor": amplify_factor,
    }


# ---------------------------------------------------------------------------
# SAVCE Gate-2a Orthogonality Audit & Autonomous Q16.16 Gated Polyploid Router
# ---------------------------------------------------------------------------
def compute_gate2a_orthogonality_ppm(
    v_a_cols: Sequence[Sequence[int]],
    v_b_cols: Sequence[Sequence[int]],
    *,
    u_b_cols: Sequence[Sequence[int]] = (),
    h_a_samples: Sequence[Sequence[int]] = (),
    y_a_samples: Sequence[Sequence[int]] = (),
) -> dict[str, int]:
    """Measure SAVCE Gate-2a / Sheaf H^1 coboundary overlap between two low-rank skill patches.

    Computes:
      - `max_factor_cos_ppm`: max_{i,j} |cos(v_{A,i}, v_{B,j})| in ppm (0 == exact orthogonality)
      - `mean_factor_cos_ppm`: mean_{i,j} |cos(v_{A,i}, v_{B,j})| in ppm
      - `subspace_leakage_ppm`: ||Delta_W_B H_A||_F / ||Y_A||_F in ppm (when samples supplied)
    """
    max_cos = 0
    cos_sum = 0
    pair_cnt = 0
    for va in v_a_cols:
        for vb in v_b_cols:
            c = cosine_ppm_q16(va, vb)
            ac = -c if c < 0 else c
            max_cos = max(max_cos, ac)
            cos_sum += ac
            pair_cnt += 1

    leakage_ppm = 0
    if u_b_cols and v_b_cols and h_a_samples and y_a_samples:
        zero_y = [0] * len(y_a_samples[0])
        leak_sq = 0
        base_sq = 0
        for h_vec, y_vec in zip(h_a_samples, y_a_samples):
            dy = apply_low_rank_q16(zero_y, h_vec, u_b_cols, v_b_cols)
            leak_sq += sum(map(_mul, dy, dy))
            base_sq += sum(map(_mul, y_vec, y_vec))
        if base_sq > 0:
            leakage_ppm = (isqrt_int(leak_sq) * PPM_ONE) // max(isqrt_int(base_sq), 1)

    return {
        "max_factor_cos_ppm": max_cos,
        "mean_factor_cos_ppm": (cos_sum // pair_cnt) if pair_cnt > 0 else 0,
        "pair_count": pair_cnt,
        "subspace_leakage_ppm": leakage_ppm,
    }


def train_q16_margin_router(
    h_domain_a: Sequence[Sequence[int]],
    h_domain_b: Sequence[Sequence[int]],
    *,
    n_steps: int = 40,
    lr_shift: int = 5,
) -> dict[str, Any]:
    """Train a 100% pure-integer Q16.16 hinge-margin domain router (zero test-time labels)."""
    h_all = list(h_domain_a) + list(h_domain_b)
    d_in = len(h_all[0])
    h_mean = [sum(col) // len(h_all) for col in zip(*h_all)]
    x_norm = [l2_normalize_q16([hi - mi for hi, mi in zip(h, h_mean)]) for h in h_all]
    labels = [1] * len(h_domain_a) + [-1] * len(h_domain_b)

    w = [0] * d_in
    bias = 0
    for _ in range(n_steps):
        for x, lbl in zip(x_norm, labels):
            margin = lbl * (dot_q16(w, x) + bias)
            if margin < Q16_HALF:
                w = [wi + ((lbl * xi) >> lr_shift) for wi, xi in zip(w, x)]
                bias += (lbl * Q16_ONE) >> lr_shift
        w = [wi - (wi >> 7) for wi in w]

    w_unit = l2_normalize_q16(w)
    scores_a = [dot_q16(w_unit, x) for x in x_norm[: len(h_domain_a)]]
    scores_b = [dot_q16(w_unit, x) for x in x_norm[len(h_domain_a) :]]
    mean_a = sum(scores_a) // max(len(scores_a), 1)
    mean_b = sum(scores_b) // max(len(scores_b), 1)
    bias_opt = -((mean_a + mean_b) >> 1)

    train_ok = sum(1 for s in scores_a if s + bias_opt >= 0) + sum(
        1 for s in scores_b if s + bias_opt < 0
    )
    return {
        "contains_float": False,
        "h_mean_q16": h_mean,
        "w_q16": w_unit,
        "bias_q16": bias_opt,
        "router_bytes": (len(h_mean) + len(w_unit) + 1) * 4,
        "train_accuracy_ppm": (train_ok * PPM_ONE) // len(h_all),
    }


def evaluate_gated_polyploid_q16(
    hq_list: Sequence[Sequence[int]],
    hd_list: Sequence[Sequence[int]],
    yq_base: Sequence[Sequence[int]],
    yd_base: Sequence[Sequence[int]],
    *,
    u_a_cols: Sequence[Sequence[int]],
    v_a_cols: Sequence[Sequence[int]],
    u_b_cols: Sequence[Sequence[int]],
    v_b_cols: Sequence[Sequence[int]],
    router: dict[str, Any],
    expected_is_a: bool | None = None,
) -> dict[str, int]:
    """Route each query/document autonomously in pure Q16.16 without test-time domain labels."""
    h_mean = router["h_mean_q16"]
    w_rt = router["w_q16"]
    b_rt = int(router["bias_q16"])
    n_pairs = len(hq_list)

    q_unit: list[list[int]] = []
    d_unit: list[list[int]] = []
    routed_to_a = 0
    correct = 0

    for i in range(n_pairs):
        xq = l2_normalize_q16([hi - mi for hi, mi in zip(hq_list[i], h_mean)])
        xd = l2_normalize_q16([hi - mi for hi, mi in zip(hd_list[i], h_mean)])
        sq = dot_q16(w_rt, xq) + b_rt
        sd = dot_q16(w_rt, xd) + b_rt
        q_is_a = sq >= 0
        d_is_a = sd >= 0
        if q_is_a:
            routed_to_a += 1
        if d_is_a:
            routed_to_a += 1
        if expected_is_a is not None:
            if q_is_a == expected_is_a:
                correct += 1
            if d_is_a == expected_is_a:
                correct += 1
        q_unit.append(
            l2_normalize_q16(
                apply_low_rank_q16(
                    yq_base[i], hq_list[i], u_a_cols if q_is_a else u_b_cols, v_a_cols if q_is_a else v_b_cols
                )
            )
        )
        d_unit.append(
            l2_normalize_q16(
                apply_low_rank_q16(
                    yd_base[i], hd_list[i], u_a_cols if d_is_a else u_b_cols, v_a_cols if d_is_a else v_b_cols
                )
            )
        )

    metrics = evaluate_embeddings_retrieval_q16(q_unit, d_unit)
    metrics["routed_to_a_count"] = routed_to_a
    metrics["total_routed_items"] = 2 * n_pairs
    if expected_is_a is not None:
        metrics["route_correct_count"] = correct
        metrics["route_accuracy_ppm"] = (correct * PPM_ONE) // (2 * n_pairs)
    return metrics


# ---------------------------------------------------------------------------
# Fail-Closed Verifier & Rollback Gate
# ---------------------------------------------------------------------------
def verify_and_admit_patch_gate(
    *,
    seal_ok: bool,
    seal_status: str,
    patch_bytes: int,
    max_patch_bytes: int,
    sheaf_h1_ppm: int,
    max_overlap_ppm: int,
    baseline_mrr_ppm: int,
    candidate_mrr_ppm: int,
    prior_skill_before_mrr_ppm: int | None = None,
    prior_skill_after_mrr_ppm: int | None = None,
    max_forgetting_ppm: int = 0,
    min_improvement_ppm: int = 1,
) -> dict[str, Any]:
    """Fail-closed admission & rollback gate for self-improvement / polyploid candidate patches.

    Returns `admitted=False` with a typed refusal status on ANY violation:
      1. Cryptographic seal / target binding failure (`seal_status`)
      2. Patch byte footprint exceeding `max_patch_bytes`
      3. SAVCE Gate-2a / Sheaf H^1 overlap exceeding `max_overlap_ppm`
      4. Candidate MRR regression or insufficient gain over baseline
      5. Catastrophic/excessive forgetting on prior committed skill beyond `max_forgetting_ppm`
    """
    improvement_ppm = candidate_mrr_ppm - baseline_mrr_ppm
    forgetting_ppm = 0
    if prior_skill_before_mrr_ppm is not None and prior_skill_after_mrr_ppm is not None:
        drop = prior_skill_before_mrr_ppm - prior_skill_after_mrr_ppm
        forgetting_ppm = max(0, drop)

    def _refuse(status: str) -> dict[str, Any]:
        return {
            "contains_float": False,
            "admitted": False,
            "rollback_triggered": True,
            "status": status,
            "patch_bytes": patch_bytes,
            "max_patch_bytes": max_patch_bytes,
            "sheaf_h1_ppm": sheaf_h1_ppm,
            "max_overlap_ppm": max_overlap_ppm,
            "baseline_mrr_ppm": baseline_mrr_ppm,
            "candidate_mrr_ppm": candidate_mrr_ppm,
            "improvement_ppm": improvement_ppm,
            "forgetting_ppm": forgetting_ppm,
            "max_forgetting_ppm": max_forgetting_ppm,
        }

    if not seal_ok:
        return _refuse(seal_status)
    if patch_bytes > max_patch_bytes:
        return _refuse("PATCH_FOOTPRINT_EXCEEDED_REFUSED")
    if sheaf_h1_ppm > max_overlap_ppm:
        return _refuse("SHEAF_H1_OBSTRUCTION_REFUSED")
    if improvement_ppm < min_improvement_ppm:
        return _refuse("CANDIDATE_REGRESSION_REFUSED")
    if forgetting_ppm > max_forgetting_ppm:
        return _refuse("FORGETTING_BOUND_EXCEEDED_REFUSED")

    return {
        "contains_float": False,
        "admitted": True,
        "rollback_triggered": False,
        "status": "PATCH_VERIFIED_ADMITTED",
        "patch_bytes": patch_bytes,
        "max_patch_bytes": max_patch_bytes,
        "sheaf_h1_ppm": sheaf_h1_ppm,
        "max_overlap_ppm": max_overlap_ppm,
        "baseline_mrr_ppm": baseline_mrr_ppm,
        "candidate_mrr_ppm": candidate_mrr_ppm,
        "improvement_ppm": improvement_ppm,
        "forgetting_ppm": forgetting_ppm,
        "max_forgetting_ppm": max_forgetting_ppm,
    }
