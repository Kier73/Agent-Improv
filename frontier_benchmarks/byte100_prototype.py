"""100-byte prototype-only memory: spend all learned bytes on structural exemplars."""
from __future__ import annotations

import json
import numpy as np

from .byte100_multimodal import (
    CLASSES, FEATURES, LABELS, MODALITIES, _as_modality_value,
    _synthetic_signal, modality_input,
)
from .byte100_shared import _shifted_signal

MAGIC = b"VLM!"
MODEL_BYTES = 100
PROTOTYPES_PER_CLASS = 3


def _fit_prototypes(seed: int = 400) -> np.ndarray:
    rng = np.random.default_rng(seed)
    rows: dict[int, list[np.ndarray]] = {c: [] for c in range(CLASSES)}
    modality_rows: dict[tuple[int, str], list[np.ndarray]] = {}
    for label in range(CLASSES):
        for _ in range(160):
            signal = _synthetic_signal(label, rng)
            for modality in MODALITIES:
                feature = modality_input(modality, _as_modality_value(modality, signal))
                rows[label].append(feature)
                modality_rows.setdefault((label, modality), []).append(feature)
    prototypes = []
    for label in range(CLASSES):
        values = np.asarray(rows[label])
        visual_audio = (np.mean(modality_rows[(label, "vision")], axis=0) +
                        np.mean(modality_rows[(label, "audio")], axis=0)) / 2.0
        language = np.mean(modality_rows[(label, "language")], axis=0)
        centers = np.stack((visual_audio, language))
        nearest = np.min(np.linalg.norm(values[:, None, :] - centers[None, :, :], axis=2), axis=1)
        centers = np.vstack((centers, values[int(np.argmax(nearest))]))
        for _ in range(24):
            distances = np.linalg.norm(values[:, None, :] - centers[None, :, :], axis=2)
            assignment = np.argmin(distances, axis=1)
            updated = np.stack([
                values[assignment == k].mean(axis=0) if np.any(assignment == k)
                else centers[k] for k in range(PROTOTYPES_PER_CLASS)
            ])
            if np.allclose(updated, centers, atol=1e-10):
                centers = updated
                break
            centers = updated
        prototypes.extend(centers)
    p = np.asarray(prototypes)
    scale = max(float(np.max(np.abs(p))), 1e-12)
    return np.rint(p / scale * 127.0).clip(-127, 127).astype(np.int8)


class PrototypeByteModel:
    def __init__(self, prototypes: np.ndarray):
        self.prototypes = np.asarray(prototypes, dtype=np.int8)
        if self.prototypes.shape != (12, 8):
            raise ValueError("prototype model requires 12x8 int8 memory")

    @classmethod
    def train(cls, seed: int = 400) -> "PrototypeByteModel":
        return cls(_fit_prototypes(seed))

    def to_bytes(self) -> bytes:
        blob = MAGIC + self.prototypes.tobytes()
        if len(blob) != MODEL_BYTES:
            raise AssertionError("prototype model violates 100-byte budget")
        return blob

    @classmethod
    def from_bytes(cls, blob: bytes) -> "PrototypeByteModel":
        if len(blob) != MODEL_BYTES or blob[:4] != MAGIC:
            raise ValueError("invalid prototype-only 100-byte model")
        return cls(np.frombuffer(blob[4:], dtype=np.int8).copy().reshape(12, 8))

    def predict(self, modality: str, value) -> int:
        feature = modality_input(modality, value)
        q = np.rint(feature * 127.0).clip(-127, 127).astype(np.float64)
        p = self.prototypes.astype(np.float64)
        cosine = (p @ q) / (
            np.maximum(np.linalg.norm(p, axis=1), 1e-12) *
            max(float(np.linalg.norm(q)), 1e-12)
        )
        return int(np.argmax(cosine) // PROTOTYPES_PER_CLASS)


def evaluate(seed: int = 20261227, samples_per_class: int = 80) -> dict:
    model = PrototypeByteModel.train()
    fixed = {m: 0 for m in MODALITIES}
    shifted = {m: 0 for m in MODALITIES}
    totals = {m: 0 for m in MODALITIES}
    for modality in MODALITIES:
        rng_fixed = np.random.default_rng(seed + 8000)
        rng_shift = np.random.default_rng(seed + 9000)
        for label in range(CLASSES):
            for _ in range(samples_per_class):
                value = _as_modality_value(modality, _synthetic_signal(label, rng_fixed))
                fixed[modality] += int(model.predict(modality, value) == label)
                shifted_value = _as_modality_value(modality, _shifted_signal(label, rng_shift))
                shifted[modality] += int(model.predict(modality, shifted_value) == label)
                totals[modality] += 1
    return {
        "schema": "agent-improv.100-byte-prototype-only.v1",
        "model_bytes": len(model.to_bytes()),
        "layout": {"header": 4, "prototypes": 96, "prototypes_per_class": 3},
        "accuracy_on_synthetic_families": {m: fixed[m] / totals[m] for m in MODALITIES},
        "accuracy_under_distribution_shift": {m: shifted[m] / totals[m] for m in MODALITIES},
        "limitations": [
            "synthetic structural-family recognition only",
            "no semantic language, speech, or object recognition",
            "feature extraction and runtime are excluded from the 100-byte learned-model budget",
        ],
    }


def main() -> int:
    print(json.dumps(evaluate(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
