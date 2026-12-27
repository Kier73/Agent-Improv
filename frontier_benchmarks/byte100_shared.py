"""Second 100-byte design: one shared head plus modality-spanning prototype memory.

Exact layout: 4-byte header + 4x8 int8 linear head + 8x8 int8 prototypes = 100 bytes.
Two prototypes per class are implicit in row order: pooled vision/audio and language.
"""
from __future__ import annotations

import json
import numpy as np

from .byte100_multimodal import (
    CLASSES, FEATURES, LABELS, MODALITIES, _as_modality_value,
    _synthetic_signal, modality_input,
)

MAGIC = b"VL2!"
MODEL_BYTES = 100


def _quantize_rows(values: np.ndarray) -> np.ndarray:
    scale = max(float(np.max(np.abs(values))), 1e-12)
    return np.rint(values / scale * 127.0).clip(-127, 127).astype(np.int8)


def train_shared(seed: int = 200) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    rows, targets = [], []
    grouped: dict[tuple[int, str], list[np.ndarray]] = {}
    for label in range(CLASSES):
        for _ in range(160):
            signal = _synthetic_signal(label, rng)
            for modality in MODALITIES:
                feature = modality_input(modality, _as_modality_value(modality, signal))
                rows.append(feature)
                targets.append(label)
                grouped.setdefault((label, modality), []).append(feature)
    x = np.asarray(rows)
    y = np.asarray(targets)
    weights = np.zeros((CLASSES, FEATURES), dtype=np.float64)
    bias = np.zeros(CLASSES, dtype=np.float64)
    for _ in range(40):
        for index in rng.permutation(len(y)):
            scores = weights @ x[index] + bias
            predicted, truth = int(np.argmax(scores)), int(y[index])
            if predicted != truth:
                weights[truth] += x[index]
                weights[predicted] -= x[index]
                bias[truth] += 0.15
                bias[predicted] -= 0.15
    prototypes = []
    for label in range(CLASSES):
        # The first prototype pools vision/audio; the second retains language's
        # distinct character-code geometry instead of forcing it to disappear.
        visual_audio = (np.mean(grouped[(label, "vision")], axis=0) +
                        np.mean(grouped[(label, "audio")], axis=0)) / 2.0
        language = np.mean(grouped[(label, "language")], axis=0)
        prototypes.extend((visual_audio, language))
    return _quantize_rows(weights), _quantize_rows(np.asarray(prototypes))


def _shifted_signal(label: int, rng: np.random.Generator, n: int = 128) -> np.ndarray:
    """Distribution-shifted families, intentionally unlike the training generator."""
    t = np.arange(n, dtype=np.float64)
    if label == 0:
        period = rng.uniform(8.0, 32.0)
        phase = rng.uniform(0.0, 2.0 * np.pi)
        amplitude = rng.uniform(0.15, 0.48)
        x = 0.5 + amplitude * np.sin(2.0 * np.pi * t / period + phase)
    elif label == 1:
        x = np.full(n, rng.uniform(0.02, 0.18))
        count = int(rng.integers(2, 25))
        positions = rng.choice(n, size=count, replace=False)
        x[positions] = rng.uniform(0.65, 1.0, count)
    elif label == 2:
        period = int(rng.choice([2, 4]))
        duty = rng.uniform(0.2, 0.8)
        phase = int(rng.integers(0, period))
        x = np.where(((t + phase) % period) < period * duty, 0.85, 0.15)
    else:
        x = np.clip(rng.normal(0.5, rng.uniform(0.12, 0.32), n), 0.0, 1.0)
    return np.clip(x + rng.normal(0.0, 0.035, n), 0.0, 1.0)


class SharedByteModel:
    def __init__(self, weights: np.ndarray, prototypes: np.ndarray):
        self.weights = np.asarray(weights, dtype=np.int8)
        self.prototypes = np.asarray(prototypes, dtype=np.int8)
        if self.weights.shape != (4, 8) or self.prototypes.shape != (8, 8):
            raise ValueError("shared model requires 4x8 weights and 8x8 prototypes")

    @classmethod
    def train(cls, seed: int = 200) -> "SharedByteModel":
        return cls(*train_shared(seed))

    def to_bytes(self) -> bytes:
        blob = MAGIC + self.weights.tobytes() + self.prototypes.tobytes()
        if len(blob) != MODEL_BYTES:
            raise AssertionError("shared model violates 100-byte budget")
        return blob

    @classmethod
    def from_bytes(cls, blob: bytes) -> "SharedByteModel":
        if len(blob) != MODEL_BYTES or blob[:4] != MAGIC:
            raise ValueError("invalid shared 100-byte model")
        weights = np.frombuffer(blob[4:36], dtype=np.int8).copy().reshape(4, 8)
        prototypes = np.frombuffer(blob[36:], dtype=np.int8).copy().reshape(8, 8)
        return cls(weights, prototypes)

    def predict(self, modality: str, value) -> dict:
        feature = modality_input(modality, value)
        q = np.rint(feature * 127.0).clip(-127, 127).astype(np.int16)
        linear = self.weights.astype(np.int16) @ q
        qf = q.astype(np.float64)
        p = self.prototypes.astype(np.float64)
        denom = max(float(np.linalg.norm(qf)), 1e-12)
        pdenom = np.maximum(np.linalg.norm(p, axis=1), 1e-12)
        cosine = (p @ qf) / (pdenom * denom)
        prototype_scores = np.asarray([
            max(cosine[2 * c], cosine[2 * c + 1]) for c in range(CLASSES)
        ])
        linear_scale = max(float(np.max(np.abs(linear))), 1.0)
        linear_scores = linear.astype(np.float64) / linear_scale
        hybrid_scores = linear_scores + prototype_scores
        return {
            "linear_class": int(np.argmax(linear_scores)),
            "prototype_class": int(np.argmax(prototype_scores)),
            "hybrid_class": int(np.argmax(hybrid_scores)),
            "linear_scores": linear_scores.tolist(),
            "prototype_scores": prototype_scores.tolist(),
            "hybrid_scores": hybrid_scores.tolist(),
        }


def evaluate(seed: int = 20261227, samples_per_class: int = 80) -> dict:
    model = SharedByteModel.train()
    metrics = {name: {m: 0 for m in MODALITIES} for name in
               ("linear", "prototype", "hybrid")}
    totals = {m: 0 for m in MODALITIES}
    for modality in MODALITIES:
        rng = np.random.default_rng(seed + 4000)
        for label in range(CLASSES):
            for _ in range(samples_per_class):
                signal = _synthetic_signal(label, rng)
                value = _as_modality_value(modality, signal)
                result = model.predict(modality, value)
                totals[modality] += 1
                metrics["linear"][modality] += int(result["linear_class"] == label)
                metrics["prototype"][modality] += int(result["prototype_class"] == label)
                metrics["hybrid"][modality] += int(result["hybrid_class"] == label)
    accuracy = {
        method: {m: metrics[method][m] / totals[m] for m in MODALITIES}
        for method in metrics
    }
    shifted = {method: {m: 0 for m in MODALITIES} for method in
               ("linear", "prototype", "hybrid")}
    shifted_totals = {m: 0 for m in MODALITIES}
    for modality in MODALITIES:
        rng = np.random.default_rng(seed + 5000)
        for label in range(CLASSES):
            for _ in range(samples_per_class):
                signal = _shifted_signal(label, rng)
                value = _as_modality_value(modality, signal)
                result = model.predict(modality, value)
                shifted_totals[modality] += 1
                shifted["linear"][modality] += int(result["linear_class"] == label)
                shifted["prototype"][modality] += int(result["prototype_class"] == label)
                shifted["hybrid"][modality] += int(result["hybrid_class"] == label)
    shifted_accuracy = {
        method: {m: shifted[method][m] / shifted_totals[m] for m in MODALITIES}
        for method in shifted
    }
    return {
        "schema": "agent-improv.100-byte-shared-prototype.v1",
        "model_bytes": len(model.to_bytes()),
        "layout": {"header": 4, "linear_head": 32, "prototype_memory": 64},
        "accuracy_on_synthetic_families": accuracy,
        "accuracy_under_distribution_shift": shifted_accuracy,
        "limitations": [
            "synthetic structural-family recognition only",
            "character-code language path is not semantic language understanding",
            "scalar audio path is not speech recognition",
            "grayscale raster path is not object recognition",
            "feature extraction and runtime code are excluded from the 100-byte model budget",
        ],
    }


def main() -> int:
    print(json.dumps(evaluate(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
