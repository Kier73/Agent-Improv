from __future__ import annotations

import hashlib
import unittest

from tempsynth.multimodal import Feature, ModalityPacket, Relation
from agent_improv.packet_bridge import packet_to_observation_context


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


class PacketBridgeTests(unittest.TestCase):
    def make_packet(self, modality="audio", evidence="observed"):
        return ModalityPacket(
            packet_id="audio.case-01",
            modality=modality,
            source_sha256=digest(b"raw-signal"),
            sequence_index=7,
            features=(
                Feature("transition_sample", 129, "sample", evidence),
                Feature("sample_rate_hz", 8000, "Hz", "observed"),
            ),
            relations=(Relation("transition_sample", "occurs_in", "sample_rate_hz", "derived"),),
            evidence_status=evidence,
        )

    def test_packet_context_preserves_identity_and_provenance(self):
        packet = self.make_packet()
        context = packet_to_observation_context(packet)
        self.assertEqual(context.packet_fingerprint, packet.fingerprint)
        self.assertEqual(context.source_sha256, packet.source_sha256)
        self.assertEqual(context.modality, "audio")
        self.assertEqual(context.sequence_index, 7)
        self.assertEqual(context.evidence_status, "observed")
        self.assertEqual(context.query_sha256, digest(packet.to_model_bytes()))
        self.assertIn("MODALITY=AUDIO", context.query_text)
        self.assertNotIn("SOURCE_SHA256", context.query_text)
        self.assertNotIn(packet.packet_id, context.query_text)
        self.assertEqual(context.source_sha256, packet.source_sha256)
        self.assertEqual(
            context.interpretation_status,
            "structured_observation_context_not_ground_truth",
        )

    def test_packet_context_is_deterministic(self):
        packet = self.make_packet(modality="video")
        a = packet_to_observation_context(packet)
        b = packet_to_observation_context(packet)
        self.assertEqual(a.to_dict(), b.to_dict())

    def test_candidate_evidence_is_not_upgraded_by_the_bridge(self):
        packet = self.make_packet(evidence="candidate")
        context = packet_to_observation_context(packet)
        self.assertEqual(context.evidence_status, "candidate")
        self.assertIn("EVIDENCE_STATUS=CANDIDATE", context.query_text)

    def test_non_packet_input_is_rejected(self):
        with self.assertRaises(TypeError):
            packet_to_observation_context({"modality": "audio"})


if __name__ == "__main__":
    unittest.main()
