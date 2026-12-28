"""Learned tensor acquisition for source-pinned GenomicTensor compilation.

The 100-byte genome ranks typed tensor candidates in four-way groups and composes local winners hierarchically for larger manifests.
The selected tensor name is then passed to VLD-Genomic-Algebra's remote compiler;
the interpreter, candidate extraction, host access, and compiler remain external
to the 100-byte learned artifact.
"""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from frontier_benchmarks.genomic_tensor100 import (
    GenomeTensor,
    MODEL_BYTES,
    fit_retrieval_policy,
    rank_candidates,
)

TASKS = ("embedding", "attention", "vision", "classifier")
TASK_SLOTS = {task: index for index, task in enumerate(TASKS)}
TASK_SPECS = {
    "embedding": ("text", 0, 2),
    "attention": ("text", 0, 2),
    "vision": ("vision", 0, 2),
    "classifier": ("text", -1, 2),
}
# Hidden relevance functions used to create deterministic training/evaluation
# episodes. The genome receives only the eight candidate feature lanes.
TASK_WEIGHTS = {
    "embedding": (8, 0, 0, 0, 1, 1, 1, 1),
    "attention": (0, 8, 0, 0, 1, 1, 1, 1),
    "vision": (0, 0, 8, 0, 1, 1, 1, 1),
    "classifier": (0, 0, 0, 8, 1, 1, 1, 1),
}
_DTYPE_BYTES = {"F32": 4, "F16": 2, "BF16": 2, "I8": 1}
_SUPPORTED_DTYPES = frozenset({"F32", "F16", "BF16"})


@dataclass(frozen=True)
class TensorCandidate:
    """Typed tensor observation supplied by a model-header interpreter."""

    name: str
    role: str
    modality: str
    shape: tuple[int, ...]
    dtype: str
    byte_length: int
    layer: int
    revision_verified: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("tensor name must be non-empty")
        if self.role not in (*TASKS, "other"):
            raise ValueError("unsupported tensor role")
        if self.modality not in ("text", "vision", "audio", "other"):
            raise ValueError("unsupported tensor modality")
        if (not isinstance(self.shape, tuple) or not self.shape
                or any(type(dim) is not int or dim < 1 for dim in self.shape)):
            raise ValueError("tensor shape must contain positive integer dimensions")
        if self.dtype not in _DTYPE_BYTES:
            raise ValueError("unsupported tensor dtype")
        if type(self.byte_length) is not int or self.byte_length < 1:
            raise ValueError("byte_length must be a positive integer")
        if type(self.layer) is not int:
            raise ValueError("layer must be an integer")
        if type(self.revision_verified) is not bool:
            raise ValueError("revision_verified must be boolean")


def tensor_features(candidate: TensorCandidate, task: str) -> tuple[int, ...]:
    """Convert typed tensor metadata and task intention into eight signed-int8 lanes."""
    if task not in TASK_SPECS:
        raise ValueError(f"unknown tensor-selection task: {task}")
    modality, target_layer, expected_rank = TASK_SPECS[task]
    # Four one-hot role lanes let separate genome slots specialize in
    # different operator families. Remaining lanes carry modality, layer,
    # numerical-layout, and resource/provenance evidence.
    role_lanes = tuple(4 if candidate.role == role else -2 for role in TASKS)
    modality_match = 4 if candidate.modality == modality else -2
    layer_affinity = max(-4, 4 - abs(candidate.layer - target_layer))
    format_support = (
        4 if candidate.dtype in _SUPPORTED_DTYPES
        and len(candidate.shape) == expected_rank
        and candidate.shape[-1] % 8 == 0 else -4
    )
    resource_evidence = (
        4 if candidate.byte_length <= 4096 and candidate.revision_verified else -4
    )
    return (*role_lanes, modality_match, layer_affinity, format_support, resource_evidence)


def _utility(features: tuple[int, ...], task: str) -> int:
    return sum(weight * value for weight, value in zip(TASK_WEIGHTS[task], features))


def make_training_episode(seed: int, task: str):
    """Generate one four-candidate task with an explicit, deterministic relevance rule."""
    if task not in TASK_SPECS:
        raise ValueError(f"unknown tensor-selection task: {task}")
    rng = random.Random(seed)
    candidates = []
    decoy_roles = [role for role in (*TASKS, "other") if role != task]
    roles = [task] + rng.sample(decoy_roles, 3)
    rng.shuffle(roles)
    modalities = ("text", "vision", "audio", "other")
    dtypes = tuple(_DTYPE_BYTES)
    for index in range(4):
        role = roles[index]
        modality = rng.choice(modalities)
        layer = rng.randint(-1, 5)
        if rng.random() < 0.7:
            shape = (rng.choice((2, 4, 8, 16, 32, 64)), rng.choice((8, 16, 32)))
        else:
            shape = (rng.choice((8, 16, 32)),)
        dtype = rng.choice(dtypes)
        byte_length = 1
        for dim in shape:
            byte_length *= dim
        byte_length *= _DTYPE_BYTES[dtype]
        verified = rng.random() < 0.85
        candidates.append(TensorCandidate(
            name=f"{role}.candidate.{seed}.{index}",
            role=role,
            modality=modality,
            shape=shape,
            dtype=dtype,
            byte_length=byte_length,
            layer=layer,
            revision_verified=verified,
        ))
    rows = tuple(tensor_features(candidate, task) for candidate in candidates)
    target = max(range(4), key=lambda i: (_utility(rows[i], task), -i))
    return tuple(candidates), rows, target


def train_tensor_policy(
    task: str,
    *,
    count: int = 1536,
    epochs: int = 16,
    slot: int | None = None,
    base_genome: GenomeTensor | None = None,
) -> GenomeTensor:
    if task not in TASK_SPECS:
        raise ValueError(f"unknown tensor-selection task: {task}")
    if type(count) is not int or count < 16:
        raise ValueError("training count must be an integer >= 16")
    if type(epochs) is not int or epochs < 1:
        raise ValueError("epochs must be a positive integer")
    policy_slot = TASK_SLOTS[task] if slot is None else slot
    samples = []
    for index in range(count):
        _, rows, target = make_training_episode(310_000 + index, task)
        samples.append((rows, target))
    return fit_retrieval_policy(
        samples,
        epochs=epochs,
        slot=policy_slot,
        base_genome=base_genome,
    )


def train_tensor_policy_bank(
    *,
    count: int = 1536,
    epochs: int = 16,
) -> GenomeTensor:
    """Compose four intention-specific ranking policies in one 100-byte genome."""
    genome = None
    for task in TASKS:
        genome = train_tensor_policy(
            task, count=count, epochs=epochs,
            slot=TASK_SLOTS[task], base_genome=genome,
        )
    assert genome is not None
    return genome


def _rank_tensor_group(
    genome: GenomeTensor,
    candidates: tuple[TensorCandidate, ...],
    task: str,
) -> tuple[TensorCandidate, tuple[str, ...]]:
    if not 1 <= len(candidates) <= 4:
        raise ValueError("a GTN1 ranking group must contain one to four tensors")
    slot = TASK_SLOTS[task]
    rows = [tensor_features(candidate, task) for candidate in candidates]
    names: list[str | None] = [candidate.name for candidate in candidates]
    weights = genome.tensor_values[slot * 8:(slot + 1) * 8]
    # The padding row is the minimum possible score under the current weights.
    # It cannot outrank a real candidate whose feature lanes are int8-bounded.
    sentinel = tuple(-128 if weight > 0 else 127 if weight < 0 else 0
                     for weight in weights)
    while len(rows) < 4:
        rows.append(sentinel)
        names.append(None)
    order = rank_candidates(genome, tuple(rows), slot=slot)
    ranked_names = tuple(names[index] for index in order if names[index] is not None)
    winner_name = ranked_names[0]
    winner = next(candidate for candidate in candidates if candidate.name == winner_name)
    return winner, ranked_names


def rank_tensor_candidates(
    genome: GenomeTensor,
    candidates: Iterable[TensorCandidate],
    task: str,
) -> tuple[str, ...]:
    rows = tuple(candidates)
    if len(rows) != 4:
        raise ValueError("rank_tensor_candidates is the single four-tensor GTN1 operation")
    if len({candidate.name for candidate in rows}) != len(rows):
        raise ValueError("tensor candidate names must be unique")
    _, order = _rank_tensor_group(genome, rows, task)
    return order


def rank_tensor_candidates_hierarchical(
    genome: GenomeTensor,
    candidates: Iterable[TensorCandidate],
    task: str,
) -> tuple[str, tuple[dict[str, Any], ...]]:
    """Select the global best from an arbitrary manifest via four-way GTN tournaments."""
    rows = tuple(candidates)
    if not rows:
        raise ValueError("at least one tensor candidate is required")
    if len({candidate.name for candidate in rows}) != len(rows):
        raise ValueError("tensor candidate names must be unique")
    if task not in TASK_SPECS:
        raise ValueError(f"unknown tensor-selection task: {task}")
    current = rows
    trace: list[dict[str, Any]] = []
    level = 0
    while len(current) > 1:
        winners = []
        for group_index, start in enumerate(range(0, len(current), 4)):
            group = current[start:start + 4]
            if len(group) == 1:
                winner, ranked_names = group[0], (group[0].name,)
            else:
                winner, ranked_names = _rank_tensor_group(genome, group, task)
            winners.append(winner)
            trace.append({
                "level": level,
                "group": group_index,
                "candidates": [candidate.name for candidate in group],
                "ranked_order": list(ranked_names),
                "winner": winner.name,
            })
        current = tuple(winners)
        level += 1
    return current[0].name, tuple(trace)


def evaluate_tensor_policy(
    genome: GenomeTensor,
    task: str,
    *,
    episodes: int = 256,
    seed_offset: int = 910_000,
) -> dict[str, Any]:
    if type(episodes) is not int or episodes < 1:
        raise ValueError("episodes must be a positive integer")
    correct = 0
    for index in range(episodes):
        candidates, features, target = make_training_episode(seed_offset + index, task)
        ranked = rank_candidates(genome, features, slot=TASK_SLOTS[task])
        correct += int(ranked[0] == target)
    return {
        "task": task,
        "episodes": episodes,
        "top1_accuracy": correct / episodes,
        "policy_slot": TASK_SLOTS[task],
        "genome_bytes": len(genome.to_bytes()),
    }


def compile_selected_tensor(
    genome: GenomeTensor,
    task: str,
    candidates: Iterable[TensorCandidate],
    source: Any,
    output_path: Path,
    *,
    source_resolution: Any | None = None,
    receipt_path: Path | None = None,
    **compiler_options: Any,
) -> dict[str, Any]:
    """Select one tensor with GTN1, then compile only that tensor through VLD."""
    candidate_rows = tuple(candidates)
    selected_name, selection_trace = rank_tensor_candidates_hierarchical(
        genome, candidate_rows, task
    )
    ordered_names = tuple(candidate.name for candidate in candidate_rows)
    from vld_genomic_algebra.remote_safetensors import compile_remote_safetensors_to_gtn

    receipt = compile_remote_safetensors_to_gtn(
        source,
        output_path,
        scope="all",
        selected_tensor_names=[selected_name],
        source_resolution=source_resolution,
        receipt_path=None,
        **compiler_options,
    )
    receipt["gtn_policy"] = {
        "schema": "agent-improv.gtn-tensor-selection/1",
        "task": task,
        "policy_slot": TASK_SLOTS[task],
        "genome_sha256": hashlib.sha256(genome.to_bytes()).hexdigest(),
        "candidate_count": len(candidate_rows),
        "candidate_order": list(ordered_names),
        "selection_trace": list(selection_trace),
        "selected_tensor": selected_name,
    }
    if receipt_path is not None:
        receipt_path = Path(receipt_path)
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(
            json.dumps(receipt, sort_keys=True, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    return receipt


if __name__ == "__main__":
    report = {"schema": "agent-improv.remote-tensor-selection.v1"}
    genome = train_tensor_policy_bank()
    report["genome_bytes"] = len(genome.to_bytes())
    report["tasks"] = {
        task: evaluate_tensor_policy(genome, task)
        for task in TASKS
    }
    print(json.dumps(report, sort_keys=True, indent=2))
