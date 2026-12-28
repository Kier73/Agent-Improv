import unittest
import numpy as np

from affordance_computation.vision_motion import (
    AdaptiveSE2Controller, MOTION_WEIGHTS, _integer_codebook,
)
from frontier_benchmarks.vision_motion_reproducibility import run


class VisionMotionReproducibilityTests(unittest.TestCase):
    def test_codebook_uses_explicit_int64_wraparound(self):
        actual = _integer_codebook(MOTION_WEIGHTS)
        raw = list(MOTION_WEIGHTS)
        expected = np.array([
            [((int(v) ** p + (1 << 63)) % (1 << 64)) - (1 << 63) for v in raw]
            for p in range(11, 15)
        ], dtype=np.int64)
        np.testing.assert_array_equal(actual, expected)

    def test_obstacle_sequence_cannot_bypass_winding_reset(self):
        controller = AdaptiveSE2Controller()
        image = np.zeros((28, 28))
        for _ in range(80):
            controller.step(image, bumped=True)
            self.assertLessEqual(abs(controller.winding), 2 * np.pi)

    def test_controller_rejects_invalid_initial_state(self):
        with self.assertRaises(ValueError):
            AdaptiveSE2Controller(temperature=0.0)
        with self.assertRaises(ValueError):
            AdaptiveSE2Controller(chirality=2)
        with self.assertRaises(ValueError):
            AdaptiveSE2Controller(winding=float("nan"))

    def test_controller_outputs_obey_equation_derived_bounds(self):
        rng = np.random.default_rng(20261227)
        controller = AdaptiveSE2Controller()
        for index in range(128):
            image = rng.normal(size=(28, 28))
            bumped = index % 7 == 0
            omega, speed = controller.step(image, bumped=bumped, reward=1.0)
            if bumped:
                self.assertIn(omega, (-0.35, 0.35))
                self.assertEqual(speed, 0.0)
            else:
                self.assertGreaterEqual(omega, -0.24 - 1e-12)
                self.assertLessEqual(omega, 0.432 + 1e-12)
                self.assertGreaterEqual(speed, 0.145 - 1e-12)
                self.assertLessEqual(speed, 1.45 + 1e-12)
            self.assertLessEqual(abs(controller.winding), 2.0 * np.pi)

    def test_benchmark_is_reproducible_and_scope_marked(self):
        first, second = run(), run()
        self.assertEqual(first["seed"], second["seed"])
        self.assertEqual(first["vision"]["classifier_index_counts"],
                         second["vision"]["classifier_index_counts"])
        self.assertTrue(first["controller"]["deterministic_replay"])
        self.assertTrue(first["controller"]["winding_within_limit"])
        self.assertIsNone(first["vision"]["semantic_accuracy"])


if __name__ == "__main__":
    unittest.main()
