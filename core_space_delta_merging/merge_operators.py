"""Core Space Merging (NeurIPS 2025), Iso-CTS (ICML 2025), TSV-M (CVPR 2025), and post-hoc de-anisotropization.

Implements zero-dense-materialization O((m+n)R^2 + R^3) merging of heterogeneous low-rank
.gtn2d adapters (Delta W_t = A_t @ B_t, where A_t in R^{m x r_t}, B_t in R^{r_t x n}):
  1. exact_two_qr_svd: Frobenius-optimal rank-r recompression of sum_t w_t * A_t @ B_t
     without squaring condition number (SpecTraL-style two-QR + core SVD).
  2. core_tsv: Task Singular Vectors (CVPR 2025) in Core Space (Procrustes orthogonalization
     of left/right singular bases).
  3. core_iso_c: Isotropic Merging (ICML 2025) in Core Space (equalizing core singular values).
  4. core_iso_cts: Isotropic Common + Task-Specific Subspace Merging (ICML 2025) in Core Space
     (extracts shared alignment subspace, projects it out of each adapter, Procrustes-whitens
     common + task-specific directions, and equalizes singular values).
  5. core_ties: TIES-Merging (trim + elect sign + disjoint mean) inside aligned Core Space.
  6. core_dare_ties: DARE-TIES inside aligned Core Space.

Also implements training-free post-hoc de-anisotropization baselines:
  - Mean-centering (Liang et al., Dec 2026)
  - All-but-the-Top (ABTT, removing top-k principal components)
  - Corpus ZCA-whitening with ridge epsilon (Mikkelsen, Jul 2026)
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn.functional as F


def _procrustes_whiten(x: torch.Tensor) -> torch.Tensor:
    """Closest column-orthonormal matrix to X in Frobenius norm: X (X^T X)^{-1/2} = P Q^T."""
    p, _s, qh = torch.linalg.svd(x, full_matrices=False)
    return p @ qh


def _ties_merge_cores(cores: List[torch.Tensor], density: float = 0.25) -> torch.Tensor:
    """TIES-Merging (Trim, Elect Sign, Disjoint Mean) applied on aligned core matrices."""
    trimmed = []
    for c in cores:
        n_el = c.numel()
        k = max(1, int(round(density * n_el)))
        thresh = c.abs().flatten().kthvalue(max(1, n_el - k + 1)).values
        trimmed.append(torch.where(c.abs() >= thresh, c, torch.zeros_like(c)))
    stack = torch.stack(trimmed, dim=0)
    elect = torch.sign(stack.sum(dim=0))
    agree = (torch.sign(stack) == elect.unsqueeze(0)) & (stack != 0)
    denom = agree.sum(dim=0).clamp_min(1)
    return (stack * agree).sum(dim=0) / denom


@torch.no_grad()
def merge_layer_core_space(
    factors: List[Tuple[torch.Tensor, torch.Tensor]],
    *,
    method: str = "iso_cts",
    target_rank: int = 16,
    weights: Optional[List[float]] = None,
    merge_alpha: float = 1.0,
    norm_match: bool = True,
    common_frac: float = 0.65,
    ties_density: float = 0.4,
    dare_drop: float = 0.1,
    seed: int = 2026,
) -> Tuple[torch.Tensor, torch.Tensor]:
    """Merge heterogeneous low-rank factors [(A_t, B_t)] (dW_t = A_t @ B_t) in exact Core Space.

    Never materializes dense m x n matrices. Computes QR/SVD in float64 for full numerical
    stability and returns float32 (A_out [m, p], B_out [p, n]) with p <= target_rank.
    """
    t_cnt = len(factors)
    if t_cnt == 1:
        a0, b0 = factors[0]
        return a0.float().clone(), b0.float().clone()

    weights = [1.0] * t_cnt if weights is None else weights
    as_64 = [a.to(torch.float64) for a, _ in factors]
    bs_64 = [b.to(torch.float64) for _, b in factors]

    # Exact orthonormal core bases via thin QR: A_stack [m, R], B_stack^T [n, R]
    ua, _ = torch.linalg.qr(torch.cat(as_64, dim=1), mode="reduced")      # [m, dA]
    vb, _ = torch.linalg.qr(torch.cat(bs_64, dim=0).T, mode="reduced")    # [n, dB]

    # Exact aligned core matrices M_t = (U_A^T A_t) (B_t V_B) in R^{dA x dB}
    cores = [(ua.T @ a) @ (b @ vb) for a, b in zip(as_64, bs_64)]

    if norm_match:
        norms = [c.norm() for c in cores]
        ref_norm = sum(norms) / float(t_cnt)
        cores = [c * (ref_norm / n.clamp_min(1e-12)) for c, n in zip(cores, norms)]

    w_cores = [w * c for w, c in zip(weights, cores)]
    d_core = min(ua.shape[1], vb.shape[1])

    if method == "two_qr_sum":
        m_core = sum(w_cores)
    elif method == "ties":
        m_core = _ties_merge_cores(w_cores, density=ties_density)
    elif method == "dare_ties":
        gen = torch.Generator().manual_seed(seed)
        keep = 1.0 - dare_drop
        masked = [
            c * (torch.rand(c.shape, generator=gen, dtype=c.dtype) < keep).to(c.dtype) / max(keep, 1e-6)
            for c in w_cores
        ]
        m_core = _ties_merge_cores(masked, density=ties_density)
    elif method == "iso_c":
        u, s, vh = torch.linalg.svd(sum(w_cores), full_matrices=False)
        m_core = (u @ vh) * s.mean()
    elif method in ("tsv", "tsv_iso_c"):
        k = max(1, d_core // t_cnt)
        us, ss, vs = [], [], []
        for c in w_cores:
            u, s, vh = torch.linalg.svd(c, full_matrices=False)
            us.append(u[:, :k])
            ss.append(s[:k])
            vs.append(vh[:k, :].T)
        u_perp = _procrustes_whiten(torch.cat(us, dim=1))
        v_perp = _procrustes_whiten(torch.cat(vs, dim=1))
        s_cat = torch.cat(ss, dim=0)
        if method == "tsv_iso_c":
            s_cat = torch.full_like(s_cat, s_cat.mean())
        m_core = (u_perp * s_cat.unsqueeze(0)) @ v_perp.T
    elif method == "iso_cts":
        r_eff = min(target_rank, d_core)
        k_cm = max(1, min(r_eff - 1, int(round(common_frac * r_eff))))
        s_ts = max(1, (r_eff - k_cm) // t_cnt)
        u_ta, s_ta, vh_ta = torch.linalg.svd(sum(w_cores), full_matrices=False)
        u_cm, v_cm, s_cm = u_ta[:, :k_cm], vh_ta[:k_cm, :].T, s_ta[:k_cm]
        u_list, v_list, s_list = [u_cm], [v_cm], [s_cm]
        for c in w_cores:
            c_res = c - u_cm @ (u_cm.T @ c)
            u, s, vh = torch.linalg.svd(c_res, full_matrices=False)
            take = min(s_ts, s.numel())
            u_list.append(u[:, :take])
            v_list.append(vh[:take, :].T)
            s_list.append(s[:take])
        u_star = _procrustes_whiten(torch.cat(u_list, dim=1))
        v_star = _procrustes_whiten(torch.cat(v_list, dim=1))
        s_bar = torch.cat(s_list, dim=0).mean()
        m_core = s_bar * (u_star @ v_star.T)
    else:
        raise ValueError(f"Unknown core-space merge method: {method}")

    m_core = merge_alpha * m_core
    uc, sc, vch = torch.linalg.svd(m_core, full_matrices=False)
    p = min(target_rank, sc.numel())
    s_sqrt = sc[:p].clamp_min(0.0).sqrt()
    a_out = (ua @ uc[:, :p]) * s_sqrt.unsqueeze(0)
    b_out = s_sqrt.unsqueeze(1) * (vch[:p, :] @ vb.T)
    return a_out.to(torch.float32), b_out.to(torch.float32)


def merge_patch_dicts_core_space(
    patch_list: List[Dict[str, Tuple[torch.Tensor, torch.Tensor]]],
    *,
    method: str,
    weights: List[float],
    merge_alpha: float = 1.0,
    norm_match: bool = True,
    common_frac: float = 0.65,
    max_rank_default: int = 16,
    max_rank_proj: int = 48,
) -> Dict[str, Tuple[torch.Tensor, torch.Tensor]]:
    """Merge multiple .gtn2d delta dicts layer-by-layer into one compact rank-bounded dict."""
    all_keys = sorted({k for p in patch_list for k in p.keys()})
    merged: Dict[str, Tuple[torch.Tensor, torch.Tensor]] = {}
    for k in all_keys:
        present = [(p[k], w) for p, w in zip(patch_list, weights) if k in p]
        t_rank = max_rank_proj if "embedding_projection" in k else max_rank_default
        if len(present) == 1:
            (a, b), w = present[0]
            merged[k] = (a.float() * float(w), b.float().clone())
        else:
            facs = [x[0] for x in present]
            ws = [x[1] for x in present]
            merged[k] = merge_layer_core_space(
                facs,
                method=method,
                target_rank=t_rank,
                weights=ws,
                merge_alpha=merge_alpha,
                norm_match=norm_match,
                common_frac=common_frac,
            )
    return merged


@torch.no_grad()
def fit_apply_mean_centering(fit_embs: torch.Tensor, eval_embs: torch.Tensor) -> torch.Tensor:
    """Training-free mean-centering fitted on fit_embs and applied to eval_embs."""
    mu = fit_embs.mean(dim=0, keepdim=True)
    return F.normalize(eval_embs - mu, p=2, dim=-1)


@torch.no_grad()
def fit_apply_abtt(fit_embs: torch.Tensor, eval_embs: torch.Tensor, k_remove: int = 3) -> torch.Tensor:
    """All-but-the-Top (ABTT): subtract mean and project out top-k PCs fitted on fit_embs."""
    mu = fit_embs.mean(dim=0, keepdim=True)
    xc = (fit_embs - mu).to(torch.float64)
    _u, _s, vh = torch.linalg.svd(xc, full_matrices=False)
    top_v = vh[:k_remove, :].to(eval_embs.dtype)  # [k, d]
    y = eval_embs - mu
    y = y - (y @ top_v.T) @ top_v
    return F.normalize(y, p=2, dim=-1)


@torch.no_grad()
def fit_apply_zca(fit_embs: torch.Tensor, eval_embs: torch.Tensor, eps: float = 1e-2) -> torch.Tensor:
    """Corpus ZCA-whitening W = U (Lambda + eps I)^{-1/2} U^T fitted on fit_embs."""
    mu = fit_embs.mean(dim=0, keepdim=True).to(torch.float64)
    xc = fit_embs.to(torch.float64) - mu
    cov = (xc.T @ xc) / float(max(1, xc.shape[0]))
    evals, evecs = torch.linalg.eigh(cov)
    inv_sqrt = torch.rsqrt(evals.clamp_min(0.0) + eps)
    w_zca = (evecs * inv_sqrt.unsqueeze(0)) @ evecs.T
    y = (eval_embs.to(torch.float64) - mu) @ w_zca.T
    return F.normalize(y.to(eval_embs.dtype), p=2, dim=-1)


def compute_anisotropy_metrics(embs: torch.Tensor) -> Dict[str, float]:
    """Compute mean pairwise cosine, Participation Ratio (PR), and rogue-dimension variance share."""
    x = embs.detach().cpu().to(torch.float64)
    n = x.shape[0]
    sim = x @ x.T
    iu = torch.triu_indices(n, n, offset=1)
    mean_pair_cos = float(sim[iu[0], iu[1]].mean().item())

    xc = x - x.mean(dim=0, keepdim=True)
    _u, s, _vh = torch.linalg.svd(xc, full_matrices=False)
    eigs = s.square()
    e_sum = float(eigs.sum().item())
    pr = float((e_sum ** 2) / max(float(eigs.square().sum().item()), 1e-30))
    top1_pc_share = float(eigs[0].item() / max(e_sum, 1e-30))

    coord_var = x.var(dim=0, unbiased=False)
    rogue_share = float(coord_var.max().item() / max(float(coord_var.sum().item()), 1e-30))
    return {
        "mean_pairwise_cos": round(mean_pair_cos, 6),
        "participation_ratio": round(pr, 3),
        "top1_pc_var_share": round(top1_pc_share, 6),
        "rogue_coord_var_share": round(rogue_share, 6),
    }
