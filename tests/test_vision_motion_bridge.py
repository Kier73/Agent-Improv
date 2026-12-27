import unittest
import numpy as np
from affordance_computation import AffordanceRegistry, ProgramExecutionError
from affordance_computation.vision_motion_bridge import (
    motion_observation_program, register_vision_motion_affordances,
    vision_classification_program,
)

class VisionMotionAffordanceTests(unittest.TestCase):
    def setUp(self):
        self.registry = AffordanceRegistry()
        register_vision_motion_affordances(self.registry)
        self.image = np.random.default_rng(9).normal(size=(28, 28)).tolist()

    def test_ordered_vision_program_emits_verifiable_receipt(self):
        program = vision_classification_program(self.registry)
        result, receipt = self.registry.execute(program, self.image)
        self.assertIn(result, range(6))
        discovered = self.registry.find_programs('raw_image', 'class_index', max_depth=5)
        self.assertEqual(len(discovered), 1)
        self.assertTrue(receipt.verify_chain())
        self.assertEqual(len(receipt.steps), 4)

    def test_motion_program_keeps_distinct_gauge(self):
        program = motion_observation_program(self.registry)
        logits, receipt = self.registry.execute(program, self.image)
        self.assertEqual(len(logits), 4)
        self.assertTrue(np.isfinite(logits).all())
        self.assertTrue(receipt.verify_chain())
        self.assertEqual(
            [op.operation_id for op in program.operations],
            ["vision.validate_frame", "vision.k3_response",
             "motion.inverse_features", "motion.policy_logits"],
        )

    def test_invalid_frame_refused_before_transform(self):
        with self.assertRaises(ProgramExecutionError):
            self.registry.execute(vision_classification_program(self.registry), [[float("nan")]])

if __name__ == "__main__":
    unittest.main()
