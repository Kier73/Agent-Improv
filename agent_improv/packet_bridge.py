"""Adapter from TEMP's canonical multimodal packet to Agent Improv retrieval context.

This bridge preserves packet identity and evidence labels. The rendered text is
an observation context for retrieval/planning, not a claim that raw media has
been semantically understood or that candidate features are verified.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib

from tempsynth.multimodal import ModalityPacket


@dataclass(frozen=True)
class AgentObservationContext:
    schema: str
    packet_fingerprint: str
    source_sha256: str
    modality: str
    sequence_index: int
    evidence_status: str
    query_sha256: str
    query_text: str
    interpretation_status: str = "structured_observation_context_not_ground_truth"

    def to_dict(self) -> dict[str, str | int]:
        return {
            "schema": self.schema,
            "packet_fingerprint": self.packet_fingerprint,
            "source_sha256": self.source_sha256,
            "modality": self.modality,
            "sequence_index": self.sequence_index,
            "evidence_status": self.evidence_status,
            "query_sha256": self.query_sha256,
            "query_text": self.query_text,
            "interpretation_status": self.interpretation_status,
        }


def packet_to_observation_context(packet: ModalityPacket) -> AgentObservationContext:
    """Render one validated TEMP packet into a deterministic retrieval context."""
    if not isinstance(packet, ModalityPacket):
        raise TypeError("packet must be a validated TEMP ModalityPacket")
    query_bytes = packet.to_token_bytes()
    query_text = query_bytes.decode("utf-8")
    return AgentObservationContext(
        schema="agent-improv.observation-context.v1",
        packet_fingerprint=packet.fingerprint,
        source_sha256=packet.source_sha256,
        modality=packet.modality,
        sequence_index=packet.sequence_index,
        evidence_status=packet.evidence_status,
        query_sha256=hashlib.sha256(query_bytes).hexdigest(),
        query_text=query_text,
    )
