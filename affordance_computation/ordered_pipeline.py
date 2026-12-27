"""Declarative, provenance-bearing constraints for non-commutative pipelines."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Sequence


class OrderViolation(ValueError):
    """An operation sequence violates a declared ordering constraint."""


@dataclass(frozen=True)
class OrderConstraint:
    before: str
    after: str
    rationale: str
    provenance: str

    def __post_init__(self) -> None:
        if not self.before or not self.after or self.before == self.after:
            raise ValueError("order constraint needs two distinct operation IDs")
        if not self.rationale.strip() or not self.provenance.strip():
            raise ValueError("order constraints require rationale and provenance")


@dataclass(frozen=True)
class OrderContract:
    """A conservative partial-order contract; it never silently reorders work."""
    contract_id: str
    constraints: tuple[OrderConstraint, ...]
    required_operations: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.contract_id.strip():
            raise ValueError("contract_id must be non-empty")
        if len(set(self.required_operations)) != len(self.required_operations):
            raise ValueError("required operation IDs must be unique")
        pairs = [(c.before, c.after) for c in self.constraints]
        if len(set(pairs)) != len(pairs):
            raise ValueError("duplicate order constraints are not allowed")
        if set(self.required_operations) and not set(pairs).issubset(
            {(a, b) for a in self.required_operations for b in self.required_operations}
        ):
            raise ValueError("constraints reference operations outside the required set")

    @classmethod
    def from_sequence(
        cls, contract_id: str, operation_ids: Sequence[str], *,
        rationale: str, provenance: str,
    ) -> "OrderContract":
        ids = tuple(operation_ids)
        if len(ids) < 2 or len(set(ids)) != len(ids):
            raise ValueError("canonical sequence requires at least two unique operations")
        constraints = tuple(
            OrderConstraint(ids[i], ids[j], rationale, provenance)
            for i in range(len(ids)) for j in range(i + 1, len(ids))
        )
        return cls(contract_id, constraints, ids)

    @property
    def digest(self) -> str:
        payload = {
            "contract_id": self.contract_id,
            "required_operations": self.required_operations,
            "constraints": [
                {"before": c.before, "after": c.after,
                 "rationale": c.rationale, "provenance": c.provenance}
                for c in self.constraints
            ],
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def validate(self, operation_ids: Sequence[str]) -> bool:
        ids = tuple(operation_ids)
        if len(set(ids)) != len(ids):
            raise OrderViolation("operation sequence contains duplicate IDs")
        positions = {operation_id: index for index, operation_id in enumerate(ids)}
        missing = set(self.required_operations) - positions.keys()
        if missing:
            raise OrderViolation(f"required operations missing: {sorted(missing)}")
        for rule in self.constraints:
            if rule.before not in positions or rule.after not in positions:
                raise OrderViolation(
                    f"order constraint references missing operation: "
                    f"{rule.before} before {rule.after}"
                )
            if positions[rule.before] >= positions[rule.after]:
                raise OrderViolation(
                    f"{rule.before} must precede {rule.after}: {rule.rationale}"
                )
        return True


AFFORDANCE_O_PIPELINE = OrderContract.from_sequence(
    "affordance.canonical.O-pipeline",
    ("restrict", "project", "lie_close", "evaluate", "differentiate", "optimize"),
    rationale="The source framework declares this operator order non-commutative.",
    provenance="Agent-Improv/Affordance.md@6278221ab745aab688398abefab3d79fc2e1417b",
)


def execute_ordered(registry, program, contract: OrderContract, value):
    """Validate a program's operation order before handing it to the trusted registry."""
    operation_ids = tuple(operation.operation_id for operation in program.operations)
    contract.validate(operation_ids)
    return registry.execute(program, value)
