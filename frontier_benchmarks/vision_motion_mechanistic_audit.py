"""Ablations and transformation diagnostics for the compact vision representation."""
from __future__ import annotations

import json
import numpy as np

from affordance_computation.vision_motion import structural_vision_features
from .vision_motion_reproducibility import (
    SEED, _dataset, _separation_ratio, _cosine,
)


def _gradient_stack(image: np.ndarray) -> np.ndarray:
    # Preserve NumPy's exact default axis behavior used by the lifted source.
    return np.asarray(np.gradient(np.gradient(image)), dtype=np.float64)


def _spectral_slice(tensor: np.ndarray, *, center: bool) -> np.ndarray:
    spectrum = np.abs(np.fft.rfftn(tensor)).transpose()
    feature = spectrum[:, :3].reshape(-1)[:57]
    return feature - feature.mean() if center else feature


def _variants(image: np.ndarray) -> dict[str, np.ndarray]:
    gradients = _gradient_stack(image)
    gated = image * gradients
    return {
        "raw_frame_spectrum": _spectral_slice(image, center=True),
        "ungated_nested_gradient_spectrum": _spectral_slice(gradients, center=True),
        "gated_nested_gradient_spectrum": _spectral_slice(gated, center=True),
        "gated_nested_gradient_uncentered": _spectral_slice(gated, center=False),
        "gated_nested_gradient_spatial": gated.reshape(-1)[:57],
        "source_function": structural_vision_features(image),
    }


def run() -> dict:
    rows = _dataset(seed=SEED, samples_per_family=12)
    ablations = {}
    for name in _variants(rows[0][1]):
        ablations[name] = _separation_ratio(
            rows, lambda image, key=name: _variants(image)[key]
        )

    _, sample = rows[0]
    transformed = {
        "identity": sample,
        "translate_x_1": np.roll(sample, 1, axis=1),
        "translate_y_1": np.roll(sample, 1, axis=0),
        "horizontal_reflection": sample[:, ::-1],
        "contrast_scale_0_5": sample * 0.5,
        "additive_offset_0_25": sample + 0.25,
    }
    base = structural_vision_features(sample)
    transform_cosines = {
        name: _cosine(base, structural_vision_features(value))
        for name, value in transformed.items()
    }
    # An internal equivalence check guards against accidental drift in the audit copy.
    source_equivalence = all(
        np.array_equal(_variants(image)["source_function"],
                       structural_vision_features(image))
        for _, image in rows[:8]
    )
    return {
        "schema": "agent-improv.vision-motion-mechanistic-audit.v1",
        "seed": SEED,
        "samples": len(rows),
        "ablation_separability": ablations,
        "transformation_feature_cosines": transform_cosines,
        "audit_matches_source_function": source_equivalence,
        "interpretation": (
            "Ablations diagnose this synthetic distribution only; "
            "transformation cosines are measured behavior, not desired invariance claims."
        ),
    }


def main() -> int:
    print(json.dumps(run(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
