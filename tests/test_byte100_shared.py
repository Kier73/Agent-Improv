import unittest
import numpy as np

from frontier_benchmarks.byte100_shared import SharedByteModel, evaluate


class SharedByteModelTests(unittest.TestCase):
    def test_exact_100_byte_round_trip(self):
        model = SharedByteModel.train()
        blob = model.to_bytes()
        self.assertEqual(len(blob), 100)
        restored = SharedByteModel.from_bytes(blob)
        self.assertTrue(np.array_equal(model.weights, restored.weights))
        self.assertTrue(np.array_equal(model.prototypes, restored.prototypes))

    def test_shared_classifier_reports_all_modalities(self):
        report = evaluate(samples_per_class=8)
        self.assertEqual(report["model_bytes"], 100)
        self.assertEqual(report["layout"], {
            "header": 4, "linear_head": 32, "prototype_memory": 64
        })
        for method in ("linear", "prototype", "hybrid"):
            self.assertEqual(set(report["accuracy_on_synthetic_families"][method]),
                             {"vision", "audio", "language"})
            self.assertEqual(set(report["accuracy_under_distribution_shift"][method]),
                             {"vision", "audio", "language"})
            for score in report["accuracy_under_distribution_shift"][method].values():
                self.assertGreaterEqual(score, 0.0)
                self.assertLessEqual(score, 1.0)

    def test_invalid_blob_rejected(self):
        with self.assertRaises(ValueError):
            SharedByteModel.from_bytes(b"bad")


if __name__ == "__main__":
    unittest.main()
