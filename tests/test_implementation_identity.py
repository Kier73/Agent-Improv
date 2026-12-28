from __future__ import annotations

import hashlib
import unittest
from dataclasses import replace

from affordance_computation.core import Affordance, compose
from affordance_computation.implementation_identity import (
    ImplementationDescriptor, ImplementationRegistry,
)
from affordance_computation.ordered_pipeline import OrderContract


class ImplementationIdentityTests(unittest.TestCase):
    def setUp(self):
        self.artifact = b"def normalize(value): return value.strip().upper()\n"
        self.descriptor = ImplementationDescriptor(
            repository="Kier73/Agent-Improv",
            commit="32c476f5c75b16de2e541c1f82a21fc12414042f",
            path="affordance_computation/normalize.py",
            artifact_sha256=hashlib.sha256(self.artifact).hexdigest(),
            runtime="CPython 3.12",
            dependencies=("numpy==2.2.0",),
        )
        self.registry = ImplementationRegistry()
        self.registry.register_predicate("is_text", lambda x: isinstance(x, str))
        self.op = Affordance(
            "text.normalize", "raw_text", "normalized_text",
            preconditions=("is_text",), invariants=("is_text",),
            provenance=("test-source",),
        )
        self.registry.register(
            self.op, lambda value: value.strip().upper(),
            self.descriptor, self.artifact,
        )

    def test_artifact_bytes_must_match_descriptor(self):
        bad = replace(self.descriptor, artifact_sha256="0" * 64)
        registry = ImplementationRegistry()
        registry.register_predicate("is_text", lambda x: isinstance(x, str))
        with self.assertRaisesRegex(ValueError, "do not match"):
            registry.register(self.op, lambda value: value.upper(), bad, self.artifact)

    def test_receipt_binds_implementation_and_contract(self):
        output, receipt = self.registry.execute(compose((self.op,)), "  layer ")
        self.assertEqual(output, "LAYER")
        self.assertTrue(receipt.verify())
        self.assertEqual(receipt.bindings[0].implementation_digest, self.descriptor.digest)

    def test_receipt_detects_implementation_substitution(self):
        _, receipt = self.registry.execute(compose((self.op,)), "layer")
        altered = replace(receipt.bindings[0], implementation_digest="f" * 64)
        self.assertFalse(replace(receipt, bindings=(altered,)).verify())

    def test_runtime_callable_code_is_rechecked(self):
        _, receipt = self.registry.execute(compose((self.op,)), "layer")
        self.assertEqual(len(receipt.bindings[0].callable_sha256), 64)

        def substitute(value):
            return value.lower()

        self.registry._transforms[self.op.operation_id].__code__ = substitute.__code__
        with self.assertRaisesRegex(ValueError, "callable changed"):
            self.registry.execute(compose((self.op,)), "layer")

    def test_order_contract_digest_is_bound(self):
        order = OrderContract.from_sequence(
            "text.pipeline", ("text.normalize", "text.finish"),
            rationale="test order", provenance="test",
        )
        # A program with only one operation cannot satisfy the two-operation contract.
        with self.assertRaises(Exception):
            self.registry.execute(compose((self.op,)), "layer", order_contract=order)

    def test_unbound_operation_is_refused(self):
        other = Affordance("text.other", "normalized_text", "done", provenance=("test",))
        with self.assertRaisesRegex(ValueError, "lack verified"):
            self.registry.execute(compose((self.op, other)), "layer")


if __name__ == "__main__":
    unittest.main()
