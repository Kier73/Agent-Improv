import unittest
import numpy as np
from affordance_computation.vision_motion import (
    AdaptiveSE2Controller, MOTION_WEIGHTS, VISION_WEIGHTS,
    classify_topology, motion_features, nested_k3_response,
    structural_vision_features,
)

class VisionMotionTests(unittest.TestCase):
    def test_lifted_weight_lengths(self):
        self.assertEqual(len(MOTION_WEIGHTS), 54)
        self.assertEqual(len(VISION_WEIGHTS), 57)

    def test_nested_k3_and_feature_dimensions(self):
        x = np.arange(28 * 28, dtype=float).reshape(28, 28) / 784
        self.assertEqual(nested_k3_response(x).shape, (3, 2, 28, 28))
        expected = np.fft.irfftn(nested_k3_response(x)).transpose()[:3, :3].reshape(-1)
        np.testing.assert_array_equal(motion_features(x), expected)
        self.assertEqual(motion_features(x).shape, (54,))
        self.assertEqual(structural_vision_features(x).shape, (57,))
        self.assertIn(classify_topology(x), range(6))

    def test_controller_state_and_finite_outputs(self):
        x = np.random.default_rng(4).normal(size=(28, 28))
        controller = AdaptiveSE2Controller()
        omega, speed = controller.step(x)
        self.assertTrue(np.isfinite([omega, speed]).all())
        self.assertGreaterEqual(speed, 0)
        old = controller.chirality
        controller.step(x, reward=-1)
        self.assertEqual(controller.chirality, old ^ 1)

    def test_controller_rejects_wrong_shape(self):
        with self.assertRaises(ValueError):
            motion_features(np.zeros((8, 8)))

if __name__ == "__main__":
    unittest.main()
