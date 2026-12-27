from __future__ import annotations
import json
import unittest
from dataclasses import replace
from affordance_computation import Affordance, AffordanceRegistry, ProgramExecutionError, compose, render_python

class AffordanceComputationTests(unittest.TestCase):
    def setUp(self):
        self.registry = AffordanceRegistry()
        self.registry.register_predicate("is_text", lambda v: isinstance(v, str))
        self.registry.register_predicate("non_empty", lambda v: bool(v))
        self.registry.register_predicate("is_upper", lambda v: isinstance(v, str) and v.isupper())
        self.registry.register_predicate("has_prefix", lambda v: isinstance(v, str) and v.startswith("VL:"))
        self.extract = Affordance("vision.extract", "raw_text", "text",
            ("is_text",), ("non_empty",), provenance=("Structural-vision@abc123",))
        self.normalize = Affordance("text.normalize", "text", "normalized_text",
            ("is_text",), ("is_upper",), provenance=("Agent-Improv@def456",))
        self.annotate = Affordance("vl.annotate", "normalized_text", "annotated_text",
            invariants=("has_prefix",), effects=("adds_virtual_layer_namespace",),
            provenance=("Virtual-Ground-Interpreter@789abc",))
        self.registry.register(self.extract, lambda v: v.strip())
        self.registry.register(self.normalize, lambda v: v.upper())
        self.registry.register(self.annotate, lambda v: "VL:" + v)

    def test_contract_round_trip_and_digest(self):
        restored = Affordance.from_dict(json.loads(json.dumps(self.extract.to_dict())))
        self.assertEqual(restored, self.extract)
        self.assertEqual(restored.contract_digest, self.extract.contract_digest)

    def test_contract_rejects_missing_provenance_and_unknown_fields(self):
        with self.assertRaisesRegex(ValueError, "provenance"):
            Affordance("x", "a", "b")
        payload = self.extract.to_dict()
        payload["unexpected"] = True
        with self.assertRaisesRegex(ValueError, "schema"):
            Affordance.from_dict(payload)

    def test_composition_preserves_order_and_finds_typed_path(self):
        programs = self.registry.find_programs("raw_text", "annotated_text", max_depth=3)
        self.assertEqual(len(programs), 1)
        self.assertEqual([op.operation_id for op in programs[0].operations],
                         ["vision.extract", "text.normalize", "vl.annotate"])
        self.assertEqual(compose(programs[0].operations), programs[0])

    def test_execution_receipt_is_hash_chained(self):
        program = compose((self.extract, self.normalize, self.annotate))
        output, receipt = self.registry.execute(program, "  affordances  ")
        self.assertEqual(output, "VL:AFFORDANCES")
        self.assertTrue(receipt.verify_chain())
        self.assertEqual(len(receipt.steps), 3)
        self.assertEqual(receipt.steps[1].previous_chain_digest, receipt.steps[0].chain_digest)

    def test_receipt_verifier_binds_output_and_step_continuity(self):
        program = compose((self.extract, self.normalize, self.annotate))
        _, receipt = self.registry.execute(program, "  affordances  ")
        self.assertFalse(replace(receipt, output_digest="0" * 64).verify_chain())
        altered_step = replace(receipt.steps[1], input_digest="f" * 64)
        altered_steps = (receipt.steps[0], altered_step, receipt.steps[2])
        self.assertFalse(replace(receipt, steps=altered_steps).verify_chain())

    def test_precondition_failure_is_not_success(self):
        program = compose((self.extract, self.normalize, self.annotate))
        with self.assertRaisesRegex(ProgramExecutionError, "precondition"):
            self.registry.execute(program, 42)

    def test_invariant_failure_stops_execution(self):
        bad = Affordance("bad.transform", "raw_text", "text",
                         invariants=("non_empty",), provenance=("test",))
        registry = AffordanceRegistry()
        registry.register_predicate("non_empty", lambda v: bool(v))
        registry.register(bad, lambda v: "")
        with self.assertRaisesRegex(ProgramExecutionError, "invariant"):
            registry.execute(compose((bad,)), "input")

    def test_generated_python_is_compilable_and_uses_registered_operations(self):
        program = compose((self.extract, self.normalize, self.annotate))
        source = render_python(program)
        exec(compile(source, "<generated-program>", "exec"), namespace := {})
        self.assertEqual(namespace["generated_program"]("  code  ", self.registry), "VL:CODE")
        self.assertNotIn("eval(", source)
        self.assertNotIn("import ", source)

    def test_type_discontinuity_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "type discontinuity"):
            compose((self.extract, self.annotate))

    def test_order_is_part_of_program_identity(self):
        first = Affordance("op.first", "a", "b", provenance=("test",))
        second = Affordance("op.second", "b", "c", provenance=("test",))
        direct = Affordance("op.direct", "a", "c", provenance=("test",))
        self.assertNotEqual(compose((first, second)).program_digest, compose((direct,)).program_digest)

if __name__ == "__main__":
    unittest.main()
