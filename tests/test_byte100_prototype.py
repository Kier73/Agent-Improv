import unittest
import numpy as np

from frontier_benchmarks.byte100_prototype import PrototypeByteModel, evaluate


class PrototypeByteModelTests(unittest.TestCase):
    def test_exact_budget_round_trip(self):
        model = PrototypeByteModel.train()
        blob = model.to_bytes()
        self.assertEqual(len(blob), 100)
        restored = PrototypeByteModel.from_bytes(blob)
        self.assertTrue(np.array_equal(model.prototypes, restored.prototypes))

    def test_fixed_and_shifted_reports_cover_all_modalities(self):
        report = evaluate(samples_per_class=8)
        self.assertEqual(report["model_bytes"], 100)
        self.assertEqual(set(report["accuracy_on_synthetic_families"]),
                         {"vision", "audio", "language"})
        self.assertEqual(set(report["accuracy_under_distribution_shift"]),
                         {"vision", "audio", "language"})


if __name__ == "__main__":
    unittest.main()
