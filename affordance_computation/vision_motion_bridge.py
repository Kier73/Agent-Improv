"""JSON-safe adapters that expose compact vision/motion stages as affordances."""
from __future__ import annotations
import numpy as np

from .core import Affordance, AffordanceRegistry, compose
from .vision_motion import (
    MOTION_WEIGHTS, VISION_WEIGHTS, _integer_codebook,
    nested_k3_response,
)

VISION_SOURCE = "Agent-Improv@84508b285476b6c1ee9e9acaf7b82b8debd94010"
AFFORDANCE_SOURCE = "Agent-Improv@6278221ab745aab688398abefab3d79fc2e1417b"

def _array(value):
    return np.asarray(value, dtype=np.float64)

def _is_image(value):
    try:
        a = _array(value)
        return a.shape == (28, 28) and bool(np.isfinite(a).all())
    except (TypeError, ValueError):
        return False

def _is_k3(value):
    try:
        a = _array(value)
        return a.shape == (3, 2, 28, 28) and bool(np.isfinite(a).all())
    except (TypeError, ValueError):
        return False

def _is_vector(value, size):
    try:
        a = _array(value)
        return a.shape == (size,) and bool(np.isfinite(a).all())
    except (TypeError, ValueError):
        return False

def _vision_features_from_k3(response):
    spectrum = np.abs(np.fft.rfftn(_array(response))).transpose()
    f = spectrum[:, :3].reshape(-1)[:57]
    return (f - f.mean()).tolist()

def _motion_features_from_k3(response):
    return np.fft.irfftn(_array(response)).transpose()[:3, :3].reshape(-1).tolist()

def _classify(features):
    f = _array(features)
    raw = np.frombuffer(VISION_WEIGHTS, dtype=np.uint8).astype(np.int64)
    with np.errstate(over="ignore"):
        codebook = raw[None, :] ** np.arange(11, 17, dtype=np.int64)[:, None]
    return int(np.argmin(codebook @ f))

def _motion_logits(features):
    return (_integer_codebook(MOTION_WEIGHTS) @ _array(features) / 3.794e19).tolist()

def register_vision_motion_affordances(registry: AffordanceRegistry) -> None:
    """Register JSON-native vision and motion DAG stages on a fresh registry."""
    predicates = {
        "vision.is_image28": _is_image,
        "vision.is_k3_response": _is_k3,
        "vision.is_feature57": lambda x: _is_vector(x, 57),
        "motion.is_feature54": lambda x: _is_vector(x, 54),
        "motion.is_logits4": lambda x: _is_vector(x, 4),
        "vision.is_class_index": lambda x: isinstance(x, int) and not isinstance(x, bool) and 0 <= x < 6,
    }
    for name, predicate in predicates.items():
        registry.register_predicate(name, predicate)

    contracts = (
        (Affordance("vision.validate_frame", "raw_image", "image28",
                    preconditions=("vision.is_image28",), invariants=("vision.is_image28",),
                    provenance=(VISION_SOURCE,)), lambda x: _array(x).tolist()),
        (Affordance("vision.k3_response", "image28", "k3_response",
                    preconditions=("vision.is_image28",), invariants=("vision.is_k3_response",),
                    provenance=(VISION_SOURCE, AFFORDANCE_SOURCE)), lambda x: nested_k3_response(_array(x)).tolist()),
        (Affordance("vision.spectral_features", "k3_response", "vision_feature57",
                    preconditions=("vision.is_k3_response",), invariants=("vision.is_feature57",),
                    provenance=(VISION_SOURCE,)), _vision_features_from_k3),
        (Affordance("vision.classify_topology", "vision_feature57", "class_index",
                    preconditions=("vision.is_feature57",), invariants=("vision.is_class_index",),
                    provenance=(VISION_SOURCE,)), _classify),
        (Affordance("motion.inverse_features", "k3_response", "motion_feature54",
                    preconditions=("vision.is_k3_response",), invariants=("motion.is_feature54",),
                    provenance=(VISION_SOURCE,)), _motion_features_from_k3),
        (Affordance("motion.policy_logits", "motion_feature54", "motion_logits4",
                    preconditions=("motion.is_feature54",), invariants=("motion.is_logits4",),
                    provenance=(VISION_SOURCE,)), _motion_logits),
    )
    for contract, transform in contracts:
        registry.register(contract, transform)

def vision_classification_program(registry: AffordanceRegistry):
    """Return the explicitly ordered image → K3 → spectrum → class program."""
    by_id = [registry.get(name) for name in (
        "vision.validate_frame", "vision.k3_response",
        "vision.spectral_features", "vision.classify_topology",
    )]
    return compose(by_id)

def motion_observation_program(registry: AffordanceRegistry):
    """Return the explicitly ordered image → K3 → inverse-spectrum → logits program."""
    by_id = [registry.get(name) for name in (
        "vision.validate_frame", "vision.k3_response",
        "motion.inverse_features", "motion.policy_logits",
    )]
    return compose(by_id)
