import unittest
import numpy as np

from frontier_benchmarks.byte100_visual_bridge import (
    VisualBridgeModel, audio_spectral_raster, evaluate, visual_bridge_features,
)
from frontier_benchmarks.byte100_multimodal import _as_modality_value, _synthetic_signal


class VisualBridgeTests(unittest.TestCase):
    def test_visual_encoders_produce_finite_shared_features(self):
        rng = np.random.default_rng(9)
        signal = _synthetic_signal(0, rng)
        for modality in ("vision", "audio", "language"):
            value = _as_modality_value(modality, signal)
            feature = visual_bridge_features(modality, value)
            self.assertEqual(feature.shape, (8,))
            self.assertTrue(np.all(np.isfinite(feature)))

    def test_audio_requires_full_frame_stack(self):
        with self.assertRaises(ValueError):
            visual_bridge_features("audio", np.zeros(64))

    def test_audio_raster_retains_nyquist_bin(self):
        alternating = np.tile([0.0, 1.0], 64)
        raster = audio_spectral_raster(alternating)
        self.assertEqual(raster.shape, (8, 9))
        self.assertTrue(np.all(raster[:, 8] > 0.0))

    def test_exact_budget_round_trip(self):
        model = VisualBridgeModel.train()
        blob = model.to_bytes()
        self.assertEqual(len(blob), 100)
        restored = VisualBridgeModel.from_bytes(blob)
        self.assertTrue(np.array_equal(model.weights, restored.weights))
        self.assertTrue(np.array_equal(model.prototypes, restored.prototypes))

    def test_evaluation_reports_all_modalities(self):
        report = evaluate(samples_per_class=8)
        self.assertEqual(report["model_bytes"], 100)
        for metric in ("accuracy_on_synthetic_families", "accuracy_under_distribution_shift"):
            for scores in report[metric].values():
                self.assertEqual(set(scores), {"vision", "audio", "language"})


if __name__ == "__main__":
    unittest.main()
