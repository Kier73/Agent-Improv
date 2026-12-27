from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import torch

from core_space_delta_merging.merge_operators import merge_layer_core_space
from sharded_self_improvement.delta_algebra import compose_deltas


def _dense(patch: dict[str, tuple[torch.Tensor, torch.Tensor]], name: str) -> torch.Tensor:
    a, b = patch[name]
    return a @ b


def run_audit(seed: int = 20261227) -> dict[str, Any]:
    """Measure exact additive composition, Core Space projection and norm-matching semantics."""
    generator = torch.Generator(device="cpu").manual_seed(seed)
    factors = [
        (torch.randn((9, 2), generator=generator, dtype=torch.float64),
         torch.randn((2, 7), generator=generator, dtype=torch.float64)),
        (torch.randn((9, 1), generator=generator, dtype=torch.float64),
         torch.randn((1, 7), generator=generator, dtype=torch.float64)),
        (torch.randn((9, 2), generator=generator, dtype=torch.float64),
         torch.randn((2, 7), generator=generator, dtype=torch.float64)),
    ]
    weights = [0.75, 1.25, -0.5]
    updates = [a @ b for a, b in factors]
    reference = sum(w * update for w, update in zip(weights, updates))
    reference_norm = torch.linalg.norm(reference).clamp_min(1e-12)

    full_a, full_b = merge_layer_core_space(
        factors, method="two_qr_sum", target_rank=5,
        weights=weights, norm_match=False,
    )
    full_reconstruction = full_a @ full_b
    exact_error = torch.linalg.norm(full_reconstruction - reference) / reference_norm

    update_norms = [torch.linalg.norm(update) for update in updates]
    mean_update_norm = sum(update_norms) / float(len(update_norms))
    normalized_reference = sum(
        w * update * (mean_update_norm / norm.clamp_min(1e-12))
        for w, update, norm in zip(weights, updates, update_norms)
    )
    balanced_a, balanced_b = merge_layer_core_space(
        factors, method="two_qr_sum", target_rank=5,
        weights=weights, norm_match=True,
    )
    balanced_reconstruction = balanced_a @ balanced_b
    norm_match_semantics_error = (
        torch.linalg.norm(balanced_reconstruction - normalized_reference)
        / torch.linalg.norm(normalized_reference).clamp_min(1e-12)
    )
    norm_match_raw_sum_distance = (
        torch.linalg.norm(balanced_reconstruction - reference) / reference_norm
    )

    rank = 2
    low_a, low_b = merge_layer_core_space(
        factors, method="two_qr_sum", target_rank=rank,
        weights=weights, norm_match=False,
    )
    low_reconstruction = low_a @ low_b
    u, singular_values, vh = torch.linalg.svd(reference, full_matrices=False)
    optimal = (u[:, :rank] * singular_values[:rank]) @ vh[:rank, :]
    actual_residual = torch.linalg.norm(reference - low_reconstruction)
    optimal_residual = torch.linalg.norm(reference - optimal).clamp_min(1e-12)
    rank_k_optimality_ratio = actual_residual / optimal_residual

    name = "language_model.synthetic.weight"
    patches = [
        {name: (factors[0][0].float(), factors[0][1].float())},
        {name: (factors[1][0].float(), factors[1][1].float())},
        {name: (factors[2][0].float(), factors[2][1].float())},
    ]
    left_associated = compose_deltas(compose_deltas(patches[0], patches[1]), patches[2])
    right_associated = compose_deltas(patches[0], compose_deltas(patches[1], patches[2]))
    reversed_pair = compose_deltas(patches[1], patches[0])
    associativity_error = torch.linalg.norm(
        _dense(left_associated, name) - _dense(right_associated, name)
    )
    commutativity_error = torch.linalg.norm(
        _dense(reversed_pair, name) - _dense(compose_deltas(patches[0], patches[1]), name)
    )

    # Construct a counterexample showing that truncating after each update
    # is not equivalent to composing exactly and truncating once at commit time.
    scale = 1.1 ** 0.5
    crafted = [
        (
            torch.tensor([[scale], [0.0]], dtype=torch.float64),
            torch.tensor([[scale, 0.0]], dtype=torch.float64),
        ),
        (
            torch.tensor([[0.0], [1.0]], dtype=torch.float64),
            torch.tensor([[0.0, 1.0]], dtype=torch.float64),
        ),
        (
            torch.tensor([[scale], [0.0]], dtype=torch.float64),
            torch.tensor([[-scale, 0.0]], dtype=torch.float64),
        ),
    ]
    crafted_reference = sum(a @ b for a, b in crafted)
    one_shot = merge_layer_core_space(
        crafted, method="two_qr_sum", target_rank=1,
        weights=[1.0, 1.0, 1.0], norm_match=False,
    )
    first_truncation = merge_layer_core_space(
        crafted[:2], method="two_qr_sum", target_rank=1,
        weights=[1.0, 1.0], norm_match=False,
    )
    sequential = merge_layer_core_space(
        [first_truncation, crafted[2]], method="two_qr_sum",
        target_rank=1, weights=[1.0, 1.0], norm_match=False,
    )
    one_shot_matrix = one_shot[0].double() @ one_shot[1].double()
    sequential_matrix = sequential[0].double() @ sequential[1].double()
    one_shot_residual = torch.linalg.norm(crafted_reference - one_shot_matrix)
    sequential_residual = torch.linalg.norm(crafted_reference - sequential_matrix)
    sequential_path_distance = (
        torch.linalg.norm(one_shot_matrix - sequential_matrix)
        / torch.linalg.norm(crafted_reference).clamp_min(1e-12)
    )

    metrics = {
        "full_rank_raw_sum_relative_error": float(exact_error.item()),
        "norm_match_normalized_sum_relative_error": float(norm_match_semantics_error.item()),
        "norm_match_distance_from_raw_sum": float(norm_match_raw_sum_distance.item()),
        "rank_k": rank,
        "rank_k_frobenius_optimality_ratio": float(rank_k_optimality_ratio.item()),
        "factor_composition_associativity_error": float(associativity_error.item()),
        "factor_composition_commutativity_error": float(commutativity_error.item()),
        "rank1_one_shot_residual": float(one_shot_residual.item()),
        "rank1_sequential_residual": float(sequential_residual.item()),
        "rank1_sequential_path_distance_relative": float(sequential_path_distance.item()),
    }
    checks = {
        "full_rank_raw_sum_is_exact_within_tolerance": metrics["full_rank_raw_sum_relative_error"] < 2e-6,
        "norm_match_matches_balanced_sum": metrics["norm_match_normalized_sum_relative_error"] < 2e-6,
        "norm_match_is_not_raw_addition": metrics["norm_match_distance_from_raw_sum"] > 1e-3,
        "rank_k_matches_optimal_svd": metrics["rank_k_frobenius_optimality_ratio"] < 1.00001,
        "factor_composition_is_associative": metrics["factor_composition_associativity_error"] < 1e-5,
        "factor_composition_is_commutative_in_weight_space": metrics["factor_composition_commutativity_error"] < 1e-5,
        "rank_bounded_compression_is_path_dependent": metrics["rank1_one_shot_residual"] < 1e-5 and metrics["rank1_sequential_residual"] > 0.99 and metrics["rank1_sequential_path_distance_relative"] > 0.99,
    }
    return {
        "schema": "agent-improv.core-space-algebraic-invariants.v1",
        "seed": seed,
        "factor_ranks": [int(a.shape[1]) for a, _b in factors],
        "weights": weights,
        "metrics": metrics,
        "checks": checks,
        "all_checks_passed": all(checks.values()),
        "interpretation": [
            "Exact block concatenation preserves the additive low-rank update before serialization.",
            "Full-rank Two-QR reconstructs the weighted sum when norm_match is disabled.",
            "norm_match is an intentional reweighting operator, not raw additive composition.",
            "Rank-bounded Two-QR is compared against the optimal truncated SVD of the same sum.",
            "Associativity and commutativity are evaluated after reconstructing factor products.",
            "Rank-bounded projection is path-dependent: compressing each intermediate update can discard a direction needed by later updates.",
            "Preserve exact deltas through the learning trajectory and compress once at an explicit consolidation boundary when possible.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    receipt = run_audit()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(receipt, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(receipt, sort_keys=True, indent=2))
    if not receipt["all_checks_passed"]:
        raise SystemExit("Core Space algebraic invariant audit failed")


if __name__ == "__main__":
    main()
