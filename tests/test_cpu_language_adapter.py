from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

from tempsynth.byte_ngram import ByteNGramModel
from tempsynth.multimodal import Feature, ModalityPacket
from agent_improv.cpu_language_adapter import CPUByteLanguageAdapter
from agent_improv.packet_bridge import packet_to_observation_context


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


class CPUByteLanguageAdapterTests(unittest.TestCase):
    def make_packet(self):
        return ModalityPacket(
            packet_id="audio.case-01",
            modality="audio",
            source_sha256=digest(b"raw-signal"),
            sequence_index=0,
            features=(
                Feature("transition_sample", 129, "sample", "observed"),
                Feature("sample_rate_hz", 8000, "Hz", "observed"),
            ),
        )

    def test_adapter_loads_only_a_registry_matching_model(self):
        model = ByteNGramModel.train(
            [b"MODALITY=AUDIO transition sample", b"MODALITY=VIDEO frame transition"],
            order=2,
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            path.write_bytes(model.to_json_bytes())
            file_digest = digest(path.read_bytes())
            adapter = CPUByteLanguageAdapter.from_file(
                path,
                expected_file_sha256=file_digest,
                expected_model_fingerprint=model.fingerprint,
            )
            self.assertEqual(adapter.model.fingerprint, model.fingerprint)
            with self.assertRaises(ValueError):
                CPUByteLanguageAdapter.from_file(
                    path,
                    expected_file_sha256="0" * 64,
                    expected_model_fingerprint=model.fingerprint,
                )
            with self.assertRaises(ValueError):
                CPUByteLanguageAdapter.from_file(
                    path,
                    expected_file_sha256=file_digest,
                    expected_model_fingerprint="f" * 64,
                )

    def test_packet_conditioned_continuation_is_deterministic_and_unverified(self):
        model = ByteNGramModel.train(
            [
                b"PACKET_SCHEMA=tempsynth.multimodal-observation.v1\nMODALITY=AUDIO\n",
                b"PACKET_SCHEMA=tempsynth.multimodal-observation.v1\nMODALITY=VIDEO\n",
            ],
            order=3,
        )
        adapter = CPUByteLanguageAdapter(model, digest(model.to_json_bytes()))
        context = packet_to_observation_context(self.make_packet())
        first = adapter.generate(context, max_new_tokens=24)
        second = adapter.generate(context, max_new_tokens=24)
        self.assertEqual(first.to_dict(), second.to_dict())
        self.assertEqual(first.packet_fingerprint, context.packet_fingerprint)
        self.assertEqual(first.source_sha256, context.source_sha256)
        self.assertEqual(first.model_fingerprint, model.fingerprint)
        self.assertEqual(first.output_sha256, digest(bytes.fromhex(first.output_hex)))
        self.assertEqual(first.interpretation_status, "unverified_language_continuation_candidate")

    @unittest.skipUnless(
        os.environ.get("AGENT_IMPROV_CPU_MODEL_PATH") and os.environ.get("AGENT_IMPROV_MODEL_REGISTRY_PATH"),
        "published model assets are supplied by the CI integration job",
    )
    def test_published_exchange_model_generates_a_provenance_bound_candidate(self):
        model_path = Path(os.environ["AGENT_IMPROV_CPU_MODEL_PATH"])
        registry = json.loads(Path(os.environ["AGENT_IMPROV_MODEL_REGISTRY_PATH"]).read_text(encoding="utf-8"))
        entry = registry["models"]["exchange"]
        adapter = CPUByteLanguageAdapter.from_file(
            model_path,
            expected_file_sha256=entry["file_sha256"],
            expected_model_fingerprint=entry["promoted_fingerprint"],
        )
        context = packet_to_observation_context(self.make_packet())
        candidate = adapter.generate(context, max_new_tokens=32)
        self.assertEqual(candidate.model_fingerprint, entry["promoted_fingerprint"])
        self.assertEqual(candidate.packet_fingerprint, context.packet_fingerprint)
        self.assertEqual(candidate.source_sha256, context.source_sha256)
        self.assertLessEqual(len(bytes.fromhex(candidate.output_hex)), 32)


if __name__ == "__main__":
    unittest.main()
