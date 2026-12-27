"""CPU byte-language adapter for packet-conditioned continuation candidates.

The adapter is deliberately a baseline interface: its output is an unverified
continuation proposal, not a semantic interpretation or factual answer.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re

from tempsynth.byte_ngram import ByteNGramModel

from .packet_bridge import AgentObservationContext

_TASK_NAME = re.compile(r"^[A-Za-z0-9_.:/-]{1,96}$")


@dataclass(frozen=True)
class ContinuationCandidate:
    model_fingerprint: str
    model_file_sha256: str
    task: str
    packet_fingerprint: str
    source_sha256: str
    modality: str
    query_sha256: str
    output_sha256: str
    output_hex: str
    output_text: str
    max_new_tokens: int
    interpretation_status: str = "unverified_language_continuation_candidate"

    def to_dict(self) -> dict[str, str | int]:
        return {
            "model_fingerprint": self.model_fingerprint,
            "model_file_sha256": self.model_file_sha256,
            "task": self.task,
            "packet_fingerprint": self.packet_fingerprint,
            "source_sha256": self.source_sha256,
            "modality": self.modality,
            "query_sha256": self.query_sha256,
            "output_sha256": self.output_sha256,
            "output_hex": self.output_hex,
            "output_text": self.output_text,
            "max_new_tokens": self.max_new_tokens,
            "interpretation_status": self.interpretation_status,
        }


class CPUByteLanguageAdapter:
    """Load a content-addressed TEMP byte model and generate bounded continuations."""

    def __init__(self, model: ByteNGramModel, model_file_sha256: str) -> None:
        self.model = model
        self.model_file_sha256 = model_file_sha256

    @classmethod
    def from_file(
        cls,
        path: Path,
        *,
        expected_file_sha256: str,
        expected_model_fingerprint: str,
    ) -> "CPUByteLanguageAdapter":
        raw = Path(path).read_bytes()
        actual_file_sha256 = hashlib.sha256(raw).hexdigest()
        if actual_file_sha256 != expected_file_sha256:
            raise ValueError("CPU byte model file SHA-256 does not match registry manifest")
        model = ByteNGramModel.from_json_bytes(raw)
        if model.fingerprint != expected_model_fingerprint:
            raise ValueError("CPU byte model fingerprint does not match registry manifest")
        return cls(model, actual_file_sha256)

    @staticmethod
    def prompt_bytes(context: AgentObservationContext, task: str) -> bytes:
        """Build the exact prefix used by TEMP TrainingExample.to_training_bytes()."""
        if not isinstance(context, AgentObservationContext):
            raise TypeError("context must be a validated AgentObservationContext")
        if not isinstance(task, str) or not _TASK_NAME.fullmatch(task):
            raise ValueError("task must be a short stable identifier")
        return f"TASK={task}\\n".encode("utf-8") + (
            context.query_text.encode("utf-8") + b"TARGET_JSON="
        )

    def generate(
        self,
        context: AgentObservationContext,
        *,
        task: str = "describe_observation",
        max_new_tokens: int = 128,
    ) -> ContinuationCandidate:
        if not isinstance(context, AgentObservationContext):
            raise TypeError("context must be a validated AgentObservationContext")
        prompt = self.prompt_bytes(context, task)
        if type(max_new_tokens) is not int or not 0 <= max_new_tokens <= 4096:
            raise ValueError("max_new_tokens must be an integer in [0, 4096]")
        output = self.model.generate(prompt, max_new_tokens=max_new_tokens)
        return ContinuationCandidate(
            model_fingerprint=self.model.fingerprint,
            model_file_sha256=self.model_file_sha256,
            task=task,
            packet_fingerprint=context.packet_fingerprint,
            source_sha256=context.source_sha256,
            modality=context.modality,
            query_sha256=context.query_sha256,
            output_sha256=hashlib.sha256(output).hexdigest(),
            output_hex=output.hex(),
            output_text=output.decode("utf-8", errors="replace"),
            max_new_tokens=max_new_tokens,
        )
