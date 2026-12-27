"""Deterministic, synthetic reproducibility suite for lifted vision/motion code.

This is a diagnostic benchmark, not a replacement for the source note's datasets.
It reports separability/stability and controller-state behavior without claiming
semantic classifier accuracy or real-world navigation performance.
Run: python -m frontier_benchmarks.vision_motion_reproducibility
"""
from __future__ import annotations

import json
import math
import time
from itertools import combinations

import numpy as np

from affordance_computation.vision_motion import (
    AdaptiveSE2Controller,
    classify_topology,
    motion_features,
    structural_vision_features,
)

SEED = 20261227
FAMILIES = ("vertical", "horizontal", "diagonal", "crosshatch")


def _frame(family: str, phase: float, noise: np.ndarray) -> np.ndarray:
    y, x = np.mgrid[-1:1:28j, -1:1:28j]
    if family == "vertical":
        base = np.sin(7.0 * x + phase)
    elif family == "horizontal":
        base = np.sin(7.0 * y + phase)
    elif family == "diagonal":
        base = np.sin(5.0 * (x + y) + phase)
    elif family == "crosshatch":
        base = np.sin(6.0 * x + phase) * np.sin(6.0 * y - phase)
    else:
        raise ValueError(f"unknown synthetic family: {family}")
    return np.asarray(base + noise, dtype=np.float64)


def _dataset(seed: int = SEED, samples_per_family: int = 12):
    rng = np.random.default_rng(seed)
    rows = []
    for label, family in enumerate(FAMILIES):
        for i in range(samples_per_family):
            noise = rng.normal(0.0, 0.08, (28, 28))
            phase = 2.0 * math.pi * i / samples_per_family
            rows.append((label, _frame(family, phase, noise)))
    return rows


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0.0:
        return 1.0 if np.array_equal(a, b) else 0.0
    return float(np.dot(a, b) / denom)


def _raw_spectral_features(image: np.ndarray) -> np.ndarray:
    spec = np.abs(np.fft.rfftn(image)).T
    values = spec[:, :3].reshape(-1)[:57]
    return values - values.mean()


def _separation_ratio(rows, feature_fn) -> dict:
    grouped = {}
    for label, image in rows:
        grouped.setdefault(label, []).append(feature_fn(image))
    within, between = [], []
    for label, vectors in grouped.items():
        within.extend(float(np.linalg.norm(a - b)) for a, b in combinations(vectors, 2))
    labels = sorted(grouped)
    for i, left in enumerate(labels):
        for right in labels[i + 1:]:
            between.extend(
                float(np.linalg.norm(a - b))
                for a in grouped[left] for b in grouped[right]
            )
    mean_within = float(np.mean(within)) if within else 0.0
    mean_between = float(np.mean(between)) if between else 0.0
    return {
        "mean_within_class_distance": mean_within,
        "mean_between_class_distance": mean_between,
        "between_to_within_ratio": mean_between / max(mean_within, 1e-12),
    }


def _vision_report(rows) -> dict:
    k3 = _separation_ratio(rows, structural_vision_features)
    raw = _separation_ratio(rows, _raw_spectral_features)
    rng = np.random.default_rng(SEED + 1)
    stability = []
    labels = []
    for _, image in rows:
        noisy = image + rng.normal(0.0, 0.02, image.shape)
        stability.append(_cosine(
            structural_vision_features(image),
            structural_vision_features(noisy),
        ))
        labels.append(classify_topology(image))
    counts = np.bincount(labels, minlength=6)
    probs = counts[counts > 0] / len(labels)
    entropy = float(-np.sum(probs * np.log2(probs)))
    return {
        "synthetic_families": list(FAMILIES),
        "samples": len(rows),
        "k3_spectral": k3,
        "raw_spectral_ablation": raw,
        "k3_noise_cosine_mean": float(np.mean(stability)),
        "classifier_index_counts": counts.tolist(),
        "classifier_index_entropy_bits": entropy,
        "semantic_accuracy": None,
        "interpretation": "diagnostic only; class-index semantics are not supplied by source",
    }


def _controller_trial(rows, steps: int = 256) -> dict:
    images = [image for _, image in rows]
    left, right = AdaptiveSE2Controller(), AdaptiveSE2Controller()
    outputs_a, outputs_b = [], []
    max_winding = 0.0
    flips = 0
    previous_chirality = left.chirality
    for i in range(steps):
        bumped = (i % 11 == 0) or (i % 37 == 0)
        reward = -1.0 if i % 43 == 0 else 1.0
        image = images[(i * 7) % len(images)]
        a = left.step(image, bumped=bumped, reward=reward)
        b = right.step(image, bumped=bumped, reward=reward)
        outputs_a.append(a)
        outputs_b.append(b)
        max_winding = max(max_winding, abs(left.winding))
        if left.chirality != previous_chirality:
            flips += 1
            previous_chirality = left.chirality
    arr = np.asarray(outputs_a)
    return {
        "steps": steps,
        "deterministic_replay": bool(np.array_equal(outputs_a, outputs_b)),
        "max_abs_winding": max_winding,
        "winding_limit": 2.0 * math.pi,
        "winding_within_limit": max_winding <= 2.0 * math.pi,
        "chirality_transitions": flips,
        "max_abs_angular_output": float(np.max(np.abs(arr[:, 0]))),
        "max_speed": float(np.max(arr[:, 1])),
        "min_speed": float(np.min(arr[:, 1])),
        "final_temperature": float(left.temperature),
        "final_chirality": int(left.chirality),
        "final_winding": float(left.winding),
    }


def run() -> dict:
    started = time.perf_counter_ns()
    rows = _dataset()
    vision = _vision_report(rows)
    controller = _controller_trial(rows)
    return {
        "schema": "agent-improv.vision-motion-reproducibility.v1",
        "seed": SEED,
        "runtime_ms": round((time.perf_counter_ns() - started) / 1e6, 3),
        "vision": vision,
        "controller": controller,
        "scope": "synthetic diagnostic; not a real-world accuracy or safety claim",
    }


def main() -> int:
    print(json.dumps(run(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
