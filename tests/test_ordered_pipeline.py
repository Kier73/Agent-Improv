import unittest

from affordance_computation.ordered_pipeline import (
    OrderContract, OrderConstraint, OrderViolation,
)


class OrderedPipelineTests(unittest.TestCase):
    def setUp(self):
        self.pipeline = OrderContract.from_sequence(
            "affordance.canonical.O-pipeline",
            ("restrict", "project", "lie_close", "evaluate", "differentiate", "optimize"),
            rationale="The source framework declares this operator order non-commutative.",
            provenance="Agent-Improv/Affordance.md@6278221ab745aab688398abefab3d79fc2e1417b",
        )

    def test_canonical_order_is_valid_and_digest_stable(self):
        order = ("restrict", "project", "lie_close", "evaluate", "differentiate", "optimize")
        self.assertTrue(self.pipeline.validate(order))
        self.assertEqual(self.pipeline.digest, self.pipeline.digest)

    def test_reordered_noncommuting_stages_are_rejected(self):
        order = ("project", "restrict", "lie_close", "evaluate", "differentiate", "optimize")
        with self.assertRaises(OrderViolation):
            self.pipeline.validate(order)

    def test_missing_and_duplicate_stages_are_rejected(self):
        with self.assertRaises(OrderViolation):
            self.pipeline.validate(("restrict", "project"))
        with self.assertRaises(OrderViolation):
            self.pipeline.validate(("restrict", "project", "lie_close",
                                    "evaluate", "differentiate", "optimize", "optimize"))

    def test_constraint_requires_provenance(self):
        with self.assertRaises(ValueError):
            OrderConstraint("a", "b", " ", "source")


if __name__ == "__main__":
    unittest.main()
