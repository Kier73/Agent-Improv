import unittest

from frontier_benchmarks.model_information import (
    ModelInformationEnvelope, SCHEMA_VERSION,
)


REVISION = "a" * 40
DIGEST = "b" * 64


def envelope(**overrides):
    values = dict(
        provider="huggingface",
        source_id="org/model",
        source_uri="https://huggingface.co/org/model",
        revision=REVISION,
        artifact_kind="tensor_range",
        logical_name="model.embed_tokens.weight",
        encoding="BF16",
        scope="verified_range",
        locator={"shard": "model-00001-of-00002.safetensors",
                 "start": 128, "end": 143, "tensor": "model.embed_tokens.weight"},
        byte_length=16,
        content_sha256=DIGEST,
        interpretation={"shape": [1, 8], "dtype": "BF16", "axes": ["row", "feature"]},
        evidence={"http_status": 206, "range": "bytes 128-143/1024",
                  "revision_verified": True},
        cost={"metadata_bytes": 144, "payload_bytes": 16, "requests": 1},
    )
    values.update(overrides)
    return ModelInformationEnvelope(**values)


class ModelInformationEnvelopeTests(unittest.TestCase):
    def test_canonical_envelope_is_deterministic(self):
        first = envelope()
        second = envelope(locator=dict(reversed(list(first.locator.items()))))
        self.assertEqual(first.canonical_bytes(), second.canonical_bytes())
        self.assertEqual(first.envelope_sha256(), second.envelope_sha256())
        self.assertEqual(first.to_dict()["schema_version"], SCHEMA_VERSION)

    def test_verified_range_requires_206_and_revision_pin(self):
        with self.assertRaises(ValueError):
            envelope(evidence={"http_status": 200, "range": "bytes 128-143/1024",
                               "revision_verified": True})
        with self.assertRaises(ValueError):
            envelope(evidence={"http_status": 206, "range": "bytes 128-143/1024",
                               "revision_verified": False})

    def test_mutable_refs_are_not_accepted_as_revisions(self):
        for revision in ("main", "latest", "v1"):
            with self.subTest(revision=revision), self.assertRaises(ValueError):
                envelope(revision=revision)

    def test_rejects_bad_digest_and_negative_cost(self):
        with self.assertRaises(ValueError):
            envelope(content_sha256="not-a-digest")
        with self.assertRaises(ValueError):
            envelope(cost={"payload_bytes": -1})

    def test_rejects_unknown_artifact_and_schema(self):
        with self.assertRaises(ValueError):
            envelope(artifact_kind="executable_script")
        with self.assertRaises(ValueError):
            envelope(schema_version="gtn.model-information/99")


if __name__ == "__main__":
    unittest.main()
