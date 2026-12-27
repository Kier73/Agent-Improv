"""100-byte multimodal structural probe: deliberately tiny, measurable, and falsifiable.

The persistent learned model is exactly 100 bytes:
  4-byte header + 3 modalities * (4 classes * 8 signed-int8 weights).
The feature extractors and inference code are algorithmic scaffolding, not counted
as learned parameters. This distinction is essential: this is not a 100-byte
executable or a claim of general language/vision/audio understanding.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Iterable

import numpy as np

MAGIC = b"VL10"
VERSION = 1
MODALITIES = ("vision", "audio", "language")
LABELS = ("periodic", "sparse", "alternating", "noise")
FEATURES = 8
CLASSES = len(LABELS)
HEADER_BYTES = 4
MODEL_BYTES = HEADER_BYTES + len(MODALITIES) * CLASSES * FEATURES


def _as_signal(value: Iterable[float]) -> np.ndarray:
    x = np.asarray(value, dtype=np.float64).reshape(-1)
    if x.size < 8 or not np.all(np.isfinite(x)):
        raise ValueError("input must contain at least 8 finite scalar values")
    return x


def structural_features(value: Iterable[float]) -> np.ndarray:
    """Map any modality's scalarized observation to eight bounded descriptors."""
    x = _as_signal(value)
    lo, hi = float(np.min(x)), float(np.max(x))
    span = hi - lo
    z = (x - lo) / span if span > 1e-12 else np.zeros_like(x)
    centered = z - float(z.mean())
    rms = float(np.sqrt(np.mean(centered * centered)))
    d = np.diff(z)
    signs = np.sign(d)
    crossing = float(np.mean(signs[1:] != signs[:-1])) if len(signs) > 1 else 0.0
    lag1 = float(np.dot(centered[:-1], centered[1:]) /
                 max(float(np.dot(centered, centered)), 1e-12))
    lag2 = float(np.dot(centered[:-2], centered[2:]) /
                 max(float(np.dot(centered, centered)), 1e-12))
    hist, _ = np.histogram(z, bins=8, range=(0.0, 1.0))
    p = hist[hist > 0] / max(int(hist.sum()), 1)
    entropy = float(-np.sum(p * np.log2(p)) / 3.0)
    sparse = float(np.mean((z < 0.08) | (z > 0.92)))
    diff_energy = float(np.mean(np.abs(d))) if len(d) else 0.0
    # Features are all dimensionless and clipped to a stable compact range.
    return np.clip(np.asarray([
        rms * 2.0, crossing, lag1, lag2, entropy, sparse,
        diff_energy, float(np.mean(z)),
    ], dtype=np.float64), -1.0, 1.0)


def modality_input(modality: str, value) -> np.ndarray:
    if modality == "vision":
        arr = np.asarray(value, dtype=np.float64)
        if arr.ndim != 2:
            raise ValueError("vision input must be a 2-D grayscale array")
        return structural_features(arr.reshape(-1))
    if modality == "audio":
        return structural_features(value)
    if modality == "language":
        if not isinstance(value, str) or len(value) < 8:
            raise ValueError("language input must be a string of at least 8 characters")
        # Character-code sequence is intentionally primitive and transparent.
        return structural_features([ord(ch) % 256 for ch in value])
    raise ValueError(f"unsupported modality: {modality}")


def _synthetic_signal(label: int, rng: np.random.Generator, n: int = 128) -> np.ndarray:
    t = np.arange(n, dtype=np.float64)
    if label == 0:
        x = 0.5 + 0.42 * np.sin(2 * np.pi * t / 16 + rng.uniform(0, 2*np.pi))
    elif label == 1:
        x = np.full(n, 0.08)
        x[rng.choice(n, size=8, replace=False)] = rng.uniform(0.75, 1.0, 8)
    elif label == 2:
        x = np.where((t.astype(int) % 2) == 0, 0.9, 0.1)
    else:
        x = rng.uniform(0.0, 1.0, n)
    return np.clip(x + rng.normal(0.0, 0.025, n), 0.0, 1.0)


def _as_modality_value(modality: str, signal: np.ndarray):
    if modality == "vision":
        return signal.reshape(8, 16)
    if modality == "audio":
        return signal
    # Quantize signal values into a stable, printable alphabet.
    alphabet = " .:-=+*#%@"
    indices = np.minimum((signal * (len(alphabet) - 1)).astype(int), len(alphabet)-1)
    return "".join(alphabet[i] for i in indices)


def _train_weights(seed: int = 100) -> np.ndarray:
    """Train one tiny four-way linear head per modality, then quantize to int8."""
    rng = np.random.default_rng(seed)
    all_weights = []
    for modality in MODALITIES:
        # Pair the underlying synthetic examples across modalities. This prevents
        # optimizer/data-order randomness from masquerading as modality effects.
        rng = np.random.default_rng(seed)
        samples, labels = [], []
        for label in range(CLASSES):
            for _ in range(160):
                signal = _synthetic_signal(label, rng)
                samples.append(modality_input(modality, _as_modality_value(modality, signal)))
                labels.append(label)
        x = np.asarray(samples)
        y = np.asarray(labels)
        w = np.zeros((CLASSES, FEATURES), dtype=np.float64)
        bias = np.zeros(CLASSES, dtype=np.float64)
        # Deterministic averaged multiclass perceptron; no hidden optimizer state.
        for epoch in range(30):
            order = rng.permutation(len(y))
            for idx in order:
                scores = w @ x[idx] + bias
                pred = int(np.argmax(scores))
                truth = int(y[idx])
                if pred != truth:
                    w[truth] += x[idx]
                    w[pred] -= x[idx]
                    bias[truth] += 0.15
                    bias[pred] -= 0.15
        scale = max(float(np.max(np.abs(w))), 1e-12)
        q = np.rint(w / scale * 127.0).clip(-127, 127).astype(np.int8)
        all_weights.append(q)
    return np.stack(all_weights)


@dataclass(frozen=True)
class TinyModel:
    weights: np.ndarray

    @classmethod
    def train(cls, seed: int = 100) -> "TinyModel":
        return cls(_train_weights(seed))

    def to_bytes(self) -> bytes:
        if self.weights.shape != (3, 4, 8) or self.weights.dtype != np.int8:
            raise ValueError("model must be exactly 3x4x8 signed int8 weights")
        payload = MAGIC + self.weights.tobytes(order="C")
        if len(payload) != MODEL_BYTES:
            raise AssertionError("model byte budget violated")
        return payload

    @classmethod
    def from_bytes(cls, blob: bytes) -> "TinyModel":
        if len(blob) != MODEL_BYTES or blob[:4] != MAGIC:
            raise ValueError("invalid 100-byte model blob")
        return cls(np.frombuffer(blob[4:], dtype=np.int8).copy().reshape(3, 4, 8))

    def predict_with_head(self, head_modality: str, input_modality: str, value) -> dict:
        m = MODALITIES.index(head_modality)
        feature = modality_input(input_modality, value)
        quantized = np.rint(feature * 127.0).clip(-127, 127).astype(np.int16)
        scores = self.weights[m].astype(np.int16) @ quantized
        winner = int(np.argmax(scores))
        return {
            "head_modality": head_modality,
            "input_modality": input_modality,
            "label": LABELS[winner],
            "class_id": winner,
            "scores": scores.astype(int).tolist(),
            "feature_code": np.rint(feature * 127).astype(int).tolist(),
        }

    def predict(self, modality: str, value) -> dict:
        return self.predict_with_head(modality, modality, value)


def evaluate(seed: int = 20261227, samples_per_class: int = 80) -> dict:
    model = TinyModel.train()
    rng = np.random.default_rng(seed)
    accuracy, confusion, crossmodal, transfer = {}, {}, [], {}
    for modality in MODALITIES:
        matrix = np.zeros((CLASSES, CLASSES), dtype=int)
        for label in range(CLASSES):
            for _ in range(samples_per_class):
                signal = _synthetic_signal(label, rng)
                value = _as_modality_value(modality, signal)
                predicted = model.predict(modality, value)["class_id"]
                matrix[label, predicted] += 1
        accuracy[modality] = float(np.trace(matrix) / matrix.sum())
        confusion[modality] = matrix.tolist()
    for head in MODALITIES:
        transfer[head] = {}
        for input_name in MODALITIES:
            rng = np.random.default_rng(seed + 2000)
            correct = total = 0
            for label in range(CLASSES):
                for _ in range(samples_per_class):
                    signal = _synthetic_signal(label, rng)
                    value = _as_modality_value(input_name, signal)
                    pred = model.predict_with_head(head, input_name, value)["class_id"]
                    correct += int(pred == label)
                    total += 1
            transfer[head][input_name] = correct / total
    for label in range(CLASSES):
        rng = np.random.default_rng(seed + 3000 + label)
        signal = _synthetic_signal(label, rng)
        codes = [
            model.predict(m, _as_modality_value(m, signal))["class_id"]
            for m in MODALITIES
        ]
        crossmodal.append({"source_family": LABELS[label], "predictions": codes,
                           "agreement": len(set(codes)) == 1})
    blob = model.to_bytes()
    return {
        "schema": "agent-improv.100-byte-multimodal-probe.v1",
        "model_bytes": len(blob),
        "parameter_bytes": int(model.weights.nbytes),
        "header_bytes": HEADER_BYTES,
        "accuracy_on_synthetic_families": accuracy,
        "confusion_matrices": confusion,
        "zero_shot_head_to_input_transfer_accuracy": transfer,
        "cross_modal_same_signal_agreement": crossmodal,
        "limitations": [
            "synthetic structural-family recognition only",
            "language is character-code structure, not lexical or semantic understanding",
            "audio is scalar waveform statistics, not speech recognition",
            "vision is grayscale raster statistics, not object recognition",
            "feature extraction and runtime code are not included in the 100-byte learned-parameter budget",
            "no external benchmark or real-world generalization claim",
        ],
    }


def main() -> int:
    print(json.dumps(evaluate(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
