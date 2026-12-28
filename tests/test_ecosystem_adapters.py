import hashlib
import unittest

from frontier_benchmarks.filevisor_bridge import adapt_to_structural_vision, adapt_to_vl64


class EcosystemAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from filevisor.contracts import RangeObservation, SourceDescriptor
            import structural_vision.contracts
            from experiments.byte_fabric.ground import ground_for_capture
        except ImportError as exc:
            raise unittest.SkipTest(f"optional ecosystem source trees unavailable: {exc}")
        cls.SourceDescriptor = SourceDescriptor
        cls.RangeObservation = RangeObservation
        cls.ground_for_capture = ground_for_capture

    def fixture(self):
        descriptor = self.SourceDescriptor(
            source_id="a" * 64, locator="https://example.org/archive.bin",
            size=8, media_type="application/octet-stream", etag='"fixture-v1"',
            last_modified=None, range_advertised=True, revision_id="b" * 64,
            revision_strength="strong",
        )
        observation = self.RangeObservation(
            source_id=descriptor.source_id, revision_id=descriptor.revision_id,
            start=2, end=4, total_length=8, data=b"abc", bytes_transferred=3,
        )
        return descriptor, observation

    def test_structural_vision_receipt_is_canonical_and_verifiable(self):
        descriptor, observation = self.fixture()
        bundle = adapt_to_structural_vision(descriptor=descriptor, observation=observation)
        self.assertEqual(bundle.source.scope.value, "verified-range")
        self.assertEqual(bundle.source.locator["byte_start"], 2)
        self.assertEqual(bundle.source.locator["byte_end"], 4)
        self.assertEqual(bundle.intention.subject.digest, bundle.source.digest)
        self.assertTrue(bundle.receipt.verify())

    def test_vl64_ground_preserves_partial_capture_scope(self):
        descriptor, observation = self.fixture()
        ground = adapt_to_vl64(observation, descriptor)
        self.assertEqual(ground["observation"]["capture_status"], "PREFIX")
        self.assertEqual(ground["observation"]["digest_scope"], "captured-prefix-only")
        self.assertEqual(ground["observation"]["captured_bytes"], 3)
        self.assertEqual(ground["observation"]["declared_total_bytes"], 8)
        self.assertEqual(ground["view"]["sha256"], hashlib.sha256(b"abc").hexdigest())


if __name__ == "__main__":
    unittest.main()