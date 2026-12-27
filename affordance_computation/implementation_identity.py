"""Artifact-verified implementation bindings for affordance execution.

A descriptor is metadata, not an authenticity signature. Registration verifies the
provided artifact bytes against SHA-256; repository/commit metadata remains a
claim until checked against a trusted Git host or signed attestation.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import re
from typing import Any, Callable, Sequence

from .core import Affordance, AffordanceRegistry, ExecutionReceipt, Program
from .ordered_pipeline import OrderContract

_HEX = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class ImplementationDescriptor:
    repository: str
    commit: str
    path: str
    artifact_sha256: str
    runtime: str
    dependencies: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.repository.strip() or "/" not in self.repository:
            raise ValueError("repository must be owner/name")
        if not _HEX.fullmatch(self.commit):
            raise ValueError("commit must be a full 40- or 64-character lowercase hex SHA")
        if not self.path.strip() or self.path.startswith("/") or ".." in self.path.split("/"):
            raise ValueError("path must be a safe repository-relative path")
        if not re.fullmatch(r"[0-9a-f]{64}", self.artifact_sha256):
            raise ValueError("artifact_sha256 must be a lowercase SHA-256 digest")
        if not self.runtime.strip():
            raise ValueError("runtime must be explicit")
        if len(set(self.dependencies)) != len(self.dependencies):
            raise ValueError("dependencies must be unique")
        if any(not item.strip() for item in self.dependencies):
            raise ValueError("dependency pins must be non-empty")

    @property
    def digest(self) -> str:
        return _sha256(_canonical(asdict(self)))

    def verify_bytes(self, artifact: bytes) -> bool:
        return _sha256(artifact) == self.artifact_sha256


@dataclass(frozen=True)
class ImplementationBinding:
    operation_id: str
    contract_digest: str
    implementation_digest: str
    descriptor: ImplementationDescriptor


@dataclass(frozen=True)
class BoundExecutionReceipt:
    """Execution receipt envelope that binds contracts to exact implementation artifacts."""
    program_digest: str
    execution_receipt: ExecutionReceipt
    bindings: tuple[ImplementationBinding, ...]
    order_contract_digest: str | None
    manifest_digest: str
    binding_chain_digest: str

    def verify(self) -> bool:
        if not self.execution_receipt.verify_chain():
            return False
        if self.program_digest != self.execution_receipt.program_digest:
            return False
        if len(self.bindings) != len(self.execution_receipt.steps):
            return False
        for binding, step in zip(self.bindings, self.execution_receipt.steps):
            if (binding.operation_id != step.operation_id or
                    binding.contract_digest != step.contract_digest or
                    binding.implementation_digest != binding.descriptor.digest):
                return False
        manifest = _sha256(_canonical({
            "bindings": [asdict(item) for item in self.bindings],
            "order_contract_digest": self.order_contract_digest,
        }))
        if manifest != self.manifest_digest:
            return False
        expected = _sha256(_canonical({
            "program_digest": self.program_digest,
            "execution_chain": self.execution_receipt.final_chain_digest,
            "manifest_digest": self.manifest_digest,
        }))
        return expected == self.binding_chain_digest


class ImplementationRegistry:
    """Bind trusted callables to verified artifact bytes before executing programs.

    This wrapper deliberately does not sandbox callables or authenticate Git authors.
    It verifies byte identity and records claimed repository/commit provenance.
    """
    def __init__(self) -> None:
        self.registry = AffordanceRegistry()
        self._descriptors: dict[str, ImplementationDescriptor] = {}

    def register_predicate(self, name: str, predicate: Callable[[Any], bool]) -> None:
        self.registry.register_predicate(name, predicate)

    def register(
        self, affordance: Affordance, transform: Callable[[Any], Any],
        descriptor: ImplementationDescriptor, artifact_bytes: bytes,
    ) -> None:
        if not descriptor.verify_bytes(artifact_bytes):
            raise ValueError("implementation artifact bytes do not match descriptor SHA-256")
        if affordance.operation_id in self._descriptors:
            raise ValueError(f"implementation already bound: {affordance.operation_id}")
        self.registry.register(affordance, transform)
        self._descriptors[affordance.operation_id] = descriptor

    def execute(
        self, program: Program, value: Any, *,
        order_contract: OrderContract | None = None,
    ) -> tuple[Any, BoundExecutionReceipt]:
        operation_ids = tuple(op.operation_id for op in program.operations)
        if order_contract is not None:
            order_contract.validate(operation_ids)
        missing = set(operation_ids) - self._descriptors.keys()
        if missing:
            raise ValueError(f"operations lack verified implementation bindings: {sorted(missing)}")
        output, receipt = self.registry.execute(program, value)
        bindings = tuple(
            ImplementationBinding(
                operation_id=op.operation_id,
                contract_digest=op.contract_digest,
                implementation_digest=self._descriptors[op.operation_id].digest,
                descriptor=self._descriptors[op.operation_id],
            )
            for op in program.operations
        )
        order_digest = order_contract.digest if order_contract is not None else None
        manifest = _sha256(_canonical({
            "bindings": [asdict(item) for item in bindings],
            "order_contract_digest": order_digest,
        }))
        chain = _sha256(_canonical({
            "program_digest": program.program_digest,
            "execution_chain": receipt.final_chain_digest,
            "manifest_digest": manifest,
        }))
        bound = BoundExecutionReceipt(
            program_digest=program.program_digest,
            execution_receipt=receipt,
            bindings=bindings,
            order_contract_digest=order_digest,
            manifest_digest=manifest,
            binding_chain_digest=chain,
        )
        if not bound.verify():
            raise RuntimeError("implementation-bound receipt failed self-verification")
        return output, bound
