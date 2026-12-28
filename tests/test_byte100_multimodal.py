import unittest
import numpy as np

from frontier_benchmarks.byte100_multimodal import (
    MODEL_BYTES, TinyModel, evaluate, modality_input, structural_features,
)


class Byte100MultimodalTests(unittest.TestCase):
    def test_exact_byte_budget_and_round_trip(self):
        model = TinyModel.train()
        blob = model.to_bytes()
        self.assertEqual(len(blob), 100)
        restored = TinyModel.from_bytes(blob)
        self.assertTrue(np.array_equal(model.weights, restored.weights))

    def test_three_modality_inputs_share_eight_feature_schema(self):
        signal = np.linspace(0, 1, 128)
        vision = signal.reshape(8, 16)
        audio = signal
        language = "".join(chr(32 + int(x * 90)) for x in signal)
        for modality, value in (("vision", vision), ("audio", audio), ("language", language)):
            feature = modality_input(modality, value)
            self.assertEqual(feature.shape, (8,))
            self.assertTrue(np.all(np.isfinite(feature)))
            self.assertTrue(np.all(np.abs(feature) <= 1.0))

    def test_vision_raster_and_audio_vector_share_exact_encoder(self):
        signal = np.linspace(0.0, 1.0, 128)
        vision_features = modality_input("vision", signal.reshape(8, 16))
        audio_features = modality_input("audio", signal)
        self.assertTrue(np.array_equal(vision_features, audio_features))
        model = TinyModel.train()
        self.assertTrue(np.array_equal(model.weights[0], model.weights[1]))

    def test_rejects_bad_inputs_and_budget(self):
        with self.assertRaises(ValueError):
            modality_input("vision", np.arange(32))
        with self.assertRaises(ValueError):
            TinyModel.from_bytes(b"too short")
        with self.assertRaises(ValueError):
            structural_features([1.0, float("nan")] + [0.0] * 8)

    def test_evaluation_reports_scope_and_exact_budget(self):
        report = evaluate(samples_per_class=8)
        self.assertEqual(report["model_bytes"], MODEL_BYTES)
        self.assertEqual(MODEL_BYTES, 100)
        self.assertEqual(set(report["accuracy_on_synthetic_families"]), {"vision", "audio", "language"})
        self.assertEqual(len(report["cross_modal_same_signal_agreement"]), 4)


if __name__ == "__main__":
    unittest.main()
