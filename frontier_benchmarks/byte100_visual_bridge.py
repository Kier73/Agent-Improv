"""100-byte visual bridge: route audio and text through image-like structure.

Unlike byte100_shared, this experiment changes the encoders:
- vision: grayscale raster;
- audio: short-time log-magnitude spectrum;
- language: character-byte bit raster.
All then pass through the same eight-statistic structural interpreter.
"""
from __future__ import annotations

import json
import numpy as np

from .byte100_shared import _shifted_signal
from .byte100_multimodal import (
    CLASSES, FEATURES, LABELS, MODALITIES, _as_modality_value,
    _synthetic_signal, structural_features,
)

MAGIC = b"VLB!"
MODEL_BYTES = 100


def audio_spectral_raster(value) -> np.ndarray:
    waveform = np.asarray(value, dtype=np.float64).reshape(-1)
    if waveform.size < 128 or not np.all(np.isfinite(waveform)):
        raise ValueError("audio waveform must contain at least 128 finite samples")
    frames = waveform[:128].reshape(8, 16)
    # Keep all 9 rFFT bins, including Nyquist (bin 8) for each 16-sample frame.
    return np.log1p(np.abs(np.fft.rfft(frames, axis=1)))


def visual_bridge_features(modality: str, value) -> np.ndarray:
    if modality == "vision":
        image = np.asarray(value, dtype=np.float64)
        if image.ndim != 2:
            raise ValueError("vision input must be a 2-D raster")
        return structural_features(image.reshape(-1))
    if modality == "audio":
        waveform = np.asarray(value, dtype=np.float64).reshape(-1)
        if waveform.size < 128 or not np.all(np.isfinite(waveform)):
            raise ValueError("audio waveform must contain at least 64 finite samples")
        frames = waveform[:128].reshape(8, 16)
        spectrum = np.abs(np.fft.rfft(frames, axis=1))
        return structural_features(np.log1p(spectrum).reshape(-1))
    if modality == "language":
        if not isinstance(value, str) or len(value) < 8:
            raise ValueError("language input must be a string of at least 8 characters")
        raw = np.frombuffer(value.encode("utf-8"), dtype=np.uint8)
        glyph_raster = np.unpackbits(raw).reshape(-1, 8)
        return structural_features(glyph_raster.reshape(-1))
    raise ValueError(f"unsupported modality: {modality}")


def _quantize(values: np.ndarray) -> np.ndarray:
    scale = max(float(np.max(np.abs(values))), 1e-12)
    return np.rint(values / scale * 127.0).clip(-127, 127).astype(np.int8)


def _train(seed: int = 300) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    x_rows, y_rows = [], []
    grouped: dict[tuple[int, str], list[np.ndarray]] = {}
    for label in range(CLASSES):
        for _ in range(200):
            signal = _synthetic_signal(label, rng)
            for modality in MODALITIES:
                value = _as_modality_value(modality, signal)
                feature = visual_bridge_features(modality, value)
                x_rows.append(feature)
                y_rows.append(label)
                grouped.setdefault((label, modality), []).append(feature)
    x, y = np.asarray(x_rows), np.asarray(y_rows)
    weights = np.zeros((CLASSES, FEATURES), dtype=np.float64)
    bias = np.zeros(CLASSES, dtype=np.float64)
    for _ in range(50):
        for idx in rng.permutation(len(y)):
            scores = weights @ x[idx] + bias
            pred, truth = int(np.argmax(scores)), int(y[idx])
            if pred != truth:
                weights[truth] += x[idx]
                weights[pred] -= x[idx]
                bias[truth] += 0.15
                bias[pred] -= 0.15
    prototypes = []
    for label in range(CLASSES):
        vision_audio = (np.mean(grouped[(label, "vision")], axis=0) +
                        np.mean(grouped[(label, "audio")], axis=0)) / 2.0
        language = np.mean(grouped[(label, "language")], axis=0)
        prototypes.extend((vision_audio, language))
    return _quantize(weights), _quantize(np.asarray(prototypes))


class VisualBridgeModel:
    def __init__(self, weights: np.ndarray, prototypes: np.ndarray):
        self.weights = np.asarray(weights, dtype=np.int8)
        self.prototypes = np.asarray(prototypes, dtype=np.int8)
        if self.weights.shape != (4, 8) or self.prototypes.shape != (8, 8):
            raise ValueError("visual bridge model requires 4x8 and 8x8 int8 arrays")

    @classmethod
    def train(cls, seed: int = 300) -> "VisualBridgeModel":
        return cls(*_train(seed))

    def to_bytes(self) -> bytes:
        blob = MAGIC + self.weights.tobytes() + self.prototypes.tobytes()
        if len(blob) != MODEL_BYTES:
            raise AssertionError("visual bridge model violates 100-byte budget")
        return blob

    @classmethod
    def from_bytes(cls, blob: bytes) -> "VisualBridgeModel":
        if len(blob) != MODEL_BYTES or blob[:4] != MAGIC:
            raise ValueError("invalid visual bridge model blob")
        return cls(np.frombuffer(blob[4:36], dtype=np.int8).copy().reshape(4, 8),
                   np.frombuffer(blob[36:], dtype=np.int8).copy().reshape(8, 8))

    def predict(self, modality: str, value) -> dict:
        feature = visual_bridge_features(modality, value)
        q = np.rint(feature * 127.0).clip(-127, 127).astype(np.int16)
        linear = self.weights.astype(np.int16) @ q
        p = self.prototypes.astype(np.float64)
        qf = q.astype(np.float64)
        cosine = (p @ qf) / (
            np.maximum(np.linalg.norm(p, axis=1), 1e-12) *
            max(float(np.linalg.norm(qf)), 1e-12)
        )
        proto = np.asarray([max(cosine[2*c], cosine[2*c+1]) for c in range(CLASSES)])
        lin = linear.astype(np.float64) / max(float(np.max(np.abs(linear))), 1.0)
        hybrid = lin + proto
        return {
            "linear": int(np.argmax(lin)),
            "prototype": int(np.argmax(proto)),
            "hybrid": int(np.argmax(hybrid)),
        }


def evaluate(seed: int = 20261227, samples_per_class: int = 80) -> dict:
    model = VisualBridgeModel.train()
    scores = {kind: {m: 0 for m in MODALITIES} for kind in
              ("linear", "prototype", "hybrid")}
    totals = {m: 0 for m in MODALITIES}
    for modality in MODALITIES:
        rng = np.random.default_rng(seed + 6000)
        for label in range(CLASSES):
            for _ in range(samples_per_class):
                value = _as_modality_value(modality, _synthetic_signal(label, rng))
                prediction = model.predict(modality, value)
                totals[modality] += 1
                for kind in scores:
                    scores[kind][modality] += int(prediction[kind] == label)
    accuracy = {kind: {m: scores[kind][m] / totals[m] for m in MODALITIES}
                for kind in scores}
    shifted_scores = {kind: {m: 0 for m in MODALITIES} for kind in scores}
    shifted_totals = {m: 0 for m in MODALITIES}
    for modality in MODALITIES:
        rng = np.random.default_rng(seed + 7000)
        for label in range(CLASSES):
            for _ in range(samples_per_class):
                value = _as_modality_value(modality, _shifted_signal(label, rng))
                prediction = model.predict(modality, value)
                shifted_totals[modality] += 1
                for kind in shifted_scores:
                    shifted_scores[kind][modality] += int(prediction[kind] == label)
    shifted_accuracy = {
        kind: {m: shifted_scores[kind][m] / shifted_totals[m] for m in MODALITIES}
        for kind in shifted_scores
    }
    return {
        "schema": "agent-improv.100-byte-visual-bridge.v1",
        "model_bytes": len(model.to_bytes()),
        "layout": {"header": 4, "shared_linear_head": 32, "prototype_memory": 64},
        "accuracy_on_synthetic_families": accuracy,
        "accuracy_under_distribution_shift": shifted_accuracy,
        "encoder_paths": {
            "vision": "grayscale raster -> structural statistics",
            "audio": "8x16 waveform frames -> 8x9 log-magnitude spectrum -> structural statistics",
            "language": "UTF-8 bytes -> 8-bit glyph raster -> structural statistics",
        },
        "limitations": [
            "synthetic structural-family recognition only",
            "character bitmaps are not lexical or semantic language representations",
            "short-time spectrum is not speech recognition",
            "grayscale raster is not object recognition",
            "feature extraction and runtime are excluded from the 100-byte learned-model budget",
        ],
    }


def main() -> int:
    print(json.dumps(evaluate(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
