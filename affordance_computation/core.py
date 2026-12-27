"""Typed affordance contracts, deterministic composition, and verified execution."""
from __future__ import annotations
from dataclasses import asdict, dataclass
import hashlib
import json
import re
from typing import Any, Callable, Mapping, Sequence

_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$")

def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()

def _identifier(value: str, label: str) -> None:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"{label} must be a non-empty stable identifier")

@dataclass(frozen=True)
class Affordance:
    """Portable contract for an operation provided by a repository."""
    operation_id: str
    input_type: str
    output_type: str
    preconditions: tuple[str, ...] = ()
    invariants: tuple[str, ...] = ()
    effects: tuple[str, ...] = ()
    provenance: tuple[str, ...] = ()
    version: int = 1

    def __post_init__(self) -> None:
        for name in ("operation_id", "input_type", "output_type"):
            _identifier(getattr(self, name), name)
        for name in ("preconditions", "invariants", "effects", "provenance"):
            values = getattr(self, name)
            if len(set(values)) != len(values):
                raise ValueError(f"{name} must not contain duplicates")
            if any(not isinstance(v, str) or not v.strip() for v in values):
                raise ValueError(f"{name} entries must be non-empty strings")
        if not self.provenance:
            raise ValueError("provenance must identify at least one source")
        if self.version != 1:
            raise ValueError("unsupported affordance contract version")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Affordance":
        fields = {"operation_id", "input_type", "output_type", "preconditions",
                  "invariants", "effects", "provenance", "version"}
        if set(data) != fields:
            raise ValueError("affordance fields do not match the version-1 schema")
        return cls(data["operation_id"], data["input_type"], data["output_type"],
                   tuple(data["preconditions"]), tuple(data["invariants"]),
                   tuple(data["effects"]), tuple(data["provenance"]), data["version"])

    @property
    def contract_digest(self) -> str:
        return _digest(self.to_dict())

@dataclass(frozen=True)
class Program:
    operations: tuple[Affordance, ...]
    input_type: str
    output_type: str

    def __post_init__(self) -> None:
        if not self.operations:
            raise ValueError("a program must contain at least one operation")
        if self.operations[0].input_type != self.input_type:
            raise ValueError("program input type does not match first operation")
        for left, right in zip(self.operations, self.operations[1:]):
            if left.output_type != right.input_type:
                raise ValueError(f"type discontinuity: {left.operation_id} produces "
                                 f"{left.output_type}, but {right.operation_id} requires {right.input_type}")
        if self.operations[-1].output_type != self.output_type:
            raise ValueError("program output type does not match last operation")

    @property
    def program_digest(self) -> str:
        return _digest({"input_type": self.input_type, "output_type": self.output_type,
                        "operations": [op.contract_digest for op in self.operations]})

@dataclass(frozen=True)
class ExecutionStep:
    index: int
    operation_id: str
    contract_digest: str
    input_digest: str
    output_digest: str
    checked_preconditions: tuple[str, ...]
    checked_invariants: tuple[str, ...]
    previous_chain_digest: str
    chain_digest: str

@dataclass(frozen=True)
class ExecutionReceipt:
    program_digest: str
    input_digest: str
    output_digest: str
    steps: tuple[ExecutionStep, ...]
    final_chain_digest: str

    def verify_chain(self) -> bool:
        if not self.steps:
            return False
        previous = _digest({"program_digest": self.program_digest, "input_digest": self.input_digest})
        expected_input = self.input_digest
        for index, step in enumerate(self.steps):
            if step.index != index or step.previous_chain_digest != previous:
                return False
            if step.input_digest != expected_input:
                return False
            payload = {"index": step.index, "operation_id": step.operation_id,
                       "contract_digest": step.contract_digest, "input_digest": step.input_digest,
                       "output_digest": step.output_digest,
                       "checked_preconditions": step.checked_preconditions,
                       "checked_invariants": step.checked_invariants,
                       "previous_chain_digest": previous}
            expected = _digest(payload)
            if step.chain_digest != expected:
                return False
            previous = expected
            expected_input = step.output_digest
        return expected_input == self.output_digest and previous == self.final_chain_digest

class ProgramExecutionError(RuntimeError):
    """A contract boundary failed; no successful receipt is emitted."""

Transform = Callable[[Any], Any]
Predicate = Callable[[Any], bool]

class AffordanceRegistry:
    """Process-local registry of trusted implementations and named predicates."""
    def __init__(self) -> None:
        self._entries: dict[str, tuple[Affordance, Transform]] = {}
        self._predicates: dict[str, Predicate] = {}

    def register_predicate(self, name: str, predicate: Predicate) -> None:
        _identifier(name, "predicate name")
        if name in self._predicates:
            raise ValueError(f"predicate already registered: {name}")
        self._predicates[name] = predicate

    def register(self, affordance: Affordance, transform: Transform) -> None:
        if affordance.operation_id in self._entries:
            raise ValueError(f"operation already registered: {affordance.operation_id}")
        missing = set(affordance.preconditions + affordance.invariants) - self._predicates.keys()
        if missing:
            raise ValueError(f"unregistered contract predicates: {sorted(missing)}")
        self._entries[affordance.operation_id] = (affordance, transform)

    def get(self, operation_id: str) -> Affordance:
        try:
            return self._entries[operation_id][0]
        except KeyError as exc:
            raise KeyError(f"unknown affordance: {operation_id}") from exc

    def apply(self, operation_id: str, value: Any) -> Any:
        affordance, transform = self._entries[operation_id]
        for name in affordance.preconditions:
            if not self._predicates[name](value):
                raise ProgramExecutionError(f"precondition {name!r} failed for {operation_id!r}")
        output = transform(value)
        for name in affordance.invariants:
            if not self._predicates[name](output):
                raise ProgramExecutionError(f"invariant {name!r} failed after {operation_id!r}")
        return output

    def find_programs(self, input_type: str, output_type: str,
                      max_depth: int = 5) -> tuple[Program, ...]:
        """Enumerate deterministic simple typed paths; operation order is preserved."""
        if max_depth < 1:
            raise ValueError("max_depth must be at least one")
        by_input: dict[str, list[Affordance]] = {}
        for affordance, _ in self._entries.values():
            by_input.setdefault(affordance.input_type, []).append(affordance)
        for candidates in by_input.values():
            candidates.sort(key=lambda item: item.operation_id)
        found: list[Program] = []
        def visit(current: str, path: tuple[Affordance, ...]) -> None:
            if path and current == output_type:
                found.append(Program(path, input_type, output_type))
                return
            if len(path) >= max_depth:
                return
            for candidate in by_input.get(current, ()):
                if any(item.operation_id == candidate.operation_id for item in path):
                    continue
                visit(candidate.output_type, path + (candidate,))
        visit(input_type, ())
        return tuple(found)

    def execute(self, program: Program, value: Any) -> tuple[Any, ExecutionReceipt]:
        current = value
        input_digest = _digest(value)
        previous = _digest({"program_digest": program.program_digest, "input_digest": input_digest})
        steps: list[ExecutionStep] = []
        for index, contract in enumerate(program.operations):
            registered = self.get(contract.operation_id)
            if registered.contract_digest != contract.contract_digest:
                raise ProgramExecutionError(f"registered contract changed for {contract.operation_id!r}")
            before = _digest(current)
            try:
                output = self.apply(contract.operation_id, current)
            except Exception as exc:
                raise ProgramExecutionError(f"step {index} ({contract.operation_id}) failed: {exc}") from exc
            after = _digest(output)
            payload = {"index": index, "operation_id": contract.operation_id,
                       "contract_digest": contract.contract_digest, "input_digest": before,
                       "output_digest": after, "checked_preconditions": contract.preconditions,
                       "checked_invariants": contract.invariants,
                       "previous_chain_digest": previous}
            chain = _digest(payload)
            steps.append(ExecutionStep(index, contract.operation_id, contract.contract_digest,
                                        before, after, contract.preconditions, contract.invariants,
                                        previous, chain))
            previous, current = chain, output
        receipt = ExecutionReceipt(program.program_digest, input_digest, _digest(current),
                                    tuple(steps), previous)
        if not receipt.verify_chain():
            raise ProgramExecutionError("internal execution receipt chain verification failed")
        return current, receipt

def compose(operations: Sequence[Affordance]) -> Program:
    """Compose contracts in supplied order; never silently reorder them."""
    ordered = tuple(operations)
    if not ordered:
        raise ValueError("cannot compose an empty operation sequence")
    return Program(ordered, ordered[0].input_type, ordered[-1].output_type)

def render_python(program: Program, function_name: str = "generated_program") -> str:
    """Render an auditable wrapper that calls only host-registered operations."""
    _identifier(function_name, "function_name")
    lines = [f"def {function_name}(input_value, registry):", "    value = input_value"]
    for operation in program.operations:
        lines.append(f"    value = registry.apply({operation.operation_id!r}, value)")
    lines.append("    return value")
    return "\n".join(lines) + "\n"
