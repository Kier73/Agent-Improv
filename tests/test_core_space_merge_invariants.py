from __future__ import annotations

import unittest

from core_space_delta_merging.run_algebraic_invariant_audit import run_audit


class CoreSpaceAlgebraicInvariantTests(unittest.TestCase):
    def test_exactness_rank_projection_and_factor_algebra(self) -> None:
        receipt = run_audit()
        self.assertTrue(receipt["all_checks_passed"], receipt["metrics"])
        self.assertTrue(all(receipt["checks"].values()))
        self.assertLess(receipt["metrics"]["full_rank_raw_sum_relative_error"], 2e-6)
        self.assertLess(receipt["metrics"]["rank_k_frobenius_optimality_ratio"], 1.00001)
        self.assertGreater(receipt["metrics"]["norm_match_distance_from_raw_sum"], 1e-3)
        self.assertLess(receipt["metrics"]["factor_composition_associativity_error"], 1e-5)
        self.assertLess(receipt["metrics"]["factor_composition_commutativity_error"], 1e-5)
        self.assertLess(receipt["metrics"]["rank1_one_shot_residual"], 1e-5)
        self.assertGreater(receipt["metrics"]["rank1_sequential_residual"], 0.99)
        self.assertGreater(receipt["metrics"]["rank1_sequential_path_distance_relative"], 0.99)


if __name__ == "__main__":
    unittest.main()
