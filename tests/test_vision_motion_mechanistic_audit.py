import unittest

from frontier_benchmarks.vision_motion_mechanistic_audit import run


class VisionMotionMechanisticAuditTests(unittest.TestCase):
    def test_audit_is_deterministic_and_matches_source(self):
        first, second = run(), run()
        self.assertEqual(first["seed"], second["seed"])
        self.assertEqual(first["ablation_separability"], second["ablation_separability"])
        self.assertTrue(first["audit_matches_source_function"])
        self.assertIn("gated_nested_gradient_spectrum", first["ablation_separability"])
        self.assertIn("horizontal_reflection", first["transformation_feature_cosines"])


if __name__ == "__main__":
    unittest.main()
