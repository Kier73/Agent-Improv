"""Deterministic active-observation experiment for the 100-byte genomic tensor.

A source exposes four lightweight region summaries. A learned genome ranks them;
the observer then reads full regions in that order until it finds the target or
exhausts its read budget. The source's target is derived from a latent relevance
function, not directly supplied to the policy.

All file/source simulation, receipts, training examples and runtime are outside
the 100-byte learned-artifact budget and are reported separately.
"""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass

from frontier_benchmarks.genomic_tensor100 import (
    GenomeTensor, MODEL_BYTES, fit_retrieval_policy, rank_candidates,
)

REGION_COUNT = 4
FEATURE_COUNT = 8
METADATA_BYTES_PER_REGION = 8
FULL_REGION_BYTES = 64
CHECKPOINT_BYTES = 16


@dataclass(frozen=True)
class Episode:
    candidates: tuple[tuple[int, ...], ...]
    target_index: int


@dataclass(frozen=True)
class ObservationResult:
    found: bool
    reads: int
    bytes_read: int
    checkpoint_bytes: int
    receipt_root: str
    order: tuple[int, ...]


TASK_WEIGHTS = (
    (3, 2, -2, 1, 0, 0, 0, 0),
    (-2, 3, 1, -2, 0, 0, 0, 0),
    (1, -2, 3, 2, 0, 0, 0, 0),
    (2, 1, 1, -3, 0, 0, 0, 0),
    (-3, 1, 2, 2, 0, 0, 0, 0),
    (1, 3, -1, -2, 0, 0, 0, 0),
    (2, -3, 1, 1, 0, 0, 0, 0),
    (-1, -2, 3, 1, 0, 0, 0, 0),
)


def _utility(features: tuple[int, ...], task: int = 0) -> int:
    return sum(weight * value for weight, value in zip(TASK_WEIGHTS[task], features))


def make_episode(seed: int, *, shifted: bool = False, task: int = 0) -> Episode:
    if type(task) is not int or task not in range(len(TASK_WEIGHTS)):
        raise ValueError("task must be in [0, 7]")
    rng = random.Random(seed)
    candidates = []
    for _ in range(REGION_COUNT):
        values = [rng.randint(-10, 10) for _ in range(FEATURE_COUNT)]
        if shifted:
            # Shift nuisance lanes, not the relevance rule.
            values[4] = max(-128, min(127, values[4] + 7))
            values[5] = max(-128, min(127, values[5] - 6))
        candidates.append(tuple(values))
    target = max(range(REGION_COUNT), key=lambda i: (_utility(candidates[i], task), -i))
    return Episode(tuple(candidates), target)


def train_policy(
    *, count: int = 768, epochs: int = 8, task: int = 0, slot: int = 0,
    base_genome: GenomeTensor | None = None,
) -> GenomeTensor:
    if type(count) is not int or count < 16:
        raise ValueError("training count must be an integer >= 16")
    episodes = [make_episode(100_000 + i, task=task) for i in range(count)]
    samples = [(episode.candidates, episode.target_index) for episode in episodes]
    return fit_retrieval_policy(samples, epochs=epochs, slot=slot, base_genome=base_genome)


def observe(
    episode: Episode,
    genome: GenomeTensor,
    *,
    budget: int = 2,
    policy: str = "genome",
    episode_id: int = 0,
) -> ObservationResult:
    if type(budget) is not int or not 1 <= budget <= REGION_COUNT:
        raise ValueError("read budget must be in [1, 4]")
    if policy == "genome":
        order = rank_candidates(genome, episode.candidates)
    elif policy == "fixed":
        order = tuple(range(REGION_COUNT))
    elif policy == "random":
        order_list = list(range(REGION_COUNT))
        random.Random(episode_id).shuffle(order_list)
        order = tuple(order_list)
    else:
        raise ValueError(f"unknown observation policy: {policy}")

    # All four compact summaries are read once; full content is demand-paged.
    bytes_read = REGION_COUNT * METADATA_BYTES_PER_REGION
    reads = 0
    found = False
    previous = bytes(32)
    for region_index in order[:budget]:
        reads += 1
        bytes_read += FULL_REGION_BYTES
        # Simulated content digest binds the full read to the summary and source.
        content = bytes((value & 0xFF) for value in episode.candidates[region_index])
        content_digest = hashlib.sha256(content + bytes([region_index])).digest()
        hit = region_index == episode.target_index
        event = (
            previous
            + int(episode_id).to_bytes(8, "big", signed=False)
            + bytes([region_index, int(hit)])
            + content_digest
        )
        previous = hashlib.sha256(event).digest()
        if hit:
            found = True
            break

    # A compact checkpoint records source-independent cursor/evidence metadata.
    checkpoint = json.dumps(
        {"episode": episode_id, "order": list(order), "reads": reads,
         "found": found, "receipt_root": previous.hex()},
        sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    return ObservationResult(
        found=found,
        reads=reads,
        bytes_read=bytes_read,
        checkpoint_bytes=len(checkpoint),
        receipt_root=previous.hex(),
        order=tuple(order),
    )


def evaluate(
    genome: GenomeTensor,
    *,
    episodes: int = 512,
    budget: int = 2,
    shifted: bool = False,
) -> dict[str, object]:
    if len(genome.to_bytes()) != MODEL_BYTES:
        raise ValueError("policy artifact must be exactly 100 bytes")
    results: dict[str, list[ObservationResult]] = {
        name: [] for name in ("genome", "fixed", "random")
    }
    for i in range(episodes):
        episode = make_episode(900_000 + i, shifted=shifted)
        for name in results:
            results[name].append(
                observe(episode, genome, budget=budget, policy=name, episode_id=i)
            )

    summary = {}
    for name, rows in results.items():
        summary[name] = {
            "success_rate": sum(row.found for row in rows) / episodes,
            "mean_full_reads": sum(row.reads for row in rows) / episodes,
            "mean_bytes_read": sum(row.bytes_read for row in rows) / episodes,
            "mean_checkpoint_bytes": sum(row.checkpoint_bytes for row in rows) / episodes,
            "receipt_roots_reproducible": all(
                observe(
                    make_episode(900_000 + i, shifted=shifted), genome,
                    budget=budget, policy=name, episode_id=i,
                ).receipt_root == rows[i].receipt_root
                for i in range(episodes)
            ),
        }
    return {
        "schema": "agent-improv.active-observation.v1",
        "learned_artifact_bytes": len(genome.to_bytes()),
        "interpreter_and_runtime_bytes": "not measured in this prototype",
        "metadata_bytes_per_episode": REGION_COUNT * METADATA_BYTES_PER_REGION,
        "full_region_bytes": FULL_REGION_BYTES,
        "read_budget": budget,
        "distribution": "shifted nuisance features" if shifted else "base",
        "episodes": episodes,
        "policies": summary,
        "limitations": [
            "synthetic four-region retrieval, not general file understanding",
            "region summaries are supplied by the observer and are not learned by the genome",
            "latent relevance rule is fixed and deliberately transparent",
            "hash-chain receipts provide integrity/replay evidence, not authentication",
            "training examples, feature extraction, interpreter, and runtime are outside the 100-byte payload",
        ],
    }


if __name__ == "__main__":
    import json
    model = train_policy()
    print(json.dumps({
        "base": evaluate(model),
        "shifted": evaluate(model, shifted=True),
        "learned_weights": list(model.tensor_values[:8]),
    }, indent=2, sort_keys=True))
