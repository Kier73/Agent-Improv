import numpy as np
import pytest
from affordance_computation.vision_motion import (
    AdaptiveSE2Controller, MOTION_WEIGHTS, VISION_WEIGHTS,
    motion_features, nested_k3_response, structural_vision_features,
)

def test_lifted_weight_lengths():
    assert len(MOTION_WEIGHTS) == 54
    assert len(VISION_WEIGHTS) == 57

def test_nested_k3_and_feature_dimensions():
    x = np.arange(28 * 28, dtype=float).reshape(28, 28) / 784
    assert nested_k3_response(x).shape == (3, 2, 28, 28)
    assert motion_features(x).shape == (54,)
    assert structural_vision_features(x).shape == (57,)

def test_controller_state_and_finite_outputs():
    x = np.random.default_rng(4).normal(size=(28, 28))
    controller = AdaptiveSE2Controller()
    omega, speed = controller.step(x)
    assert np.isfinite([omega, speed]).all()
    assert speed >= 0
    old = controller.chirality
    controller.step(x, reward=-1)
    assert controller.chirality == (old ^ 1)

def test_controller_rejects_wrong_shape():
    with pytest.raises(ValueError):
        motion_features(np.zeros((8, 8)))
