"""Compact structural-vision and motion controllers lifted from Agent-Improv research notes."""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np

VISION_WEIGHTS = b"9UW?M@[:2d{gDMiJjA`Hqd@1P{qoGGC(R3xeFz6-+[C^R_H.oe0b1H5xe"
MOTION_WEIGHTS = b"1fjKa>'bv5}E,a}kFXz/XE;azEh'mAR=|/,pX]zLl#]!/a>$}Nd7iF"

def _image(image):
    x = np.asarray(image, dtype=np.float64)
    if x.shape != (28, 28):
        raise ValueError("expected a 28x28 egocentric image")
    if not np.isfinite(x).all():
        raise ValueError("image must contain only finite values")
    return x

def nested_k3_response(image):
    """X * grad(grad(X)); retains the nested-gradient observer channels."""
    x = _image(image)
    return x * np.gradient(np.gradient(x))

def motion_features(image, *, chiral=False):
    x = _image(image)
    if chiral:
        x = x[:, ::-1]
    return np.fft.irfftn(nested_k3_response(x)).transpose()[:3, :3].reshape(-1)

def structural_vision_features(image, *, center=True):
    x = _image(image)
    spectrum = np.abs(np.fft.rfftn(nested_k3_response(x))).transpose()
    feature = spectrum[:, :3].reshape(-1)[:57]
    return feature - feature.mean() if center else feature

def _integer_codebook(weights, start=11, stop=15):
    raw = np.frombuffer(weights, dtype=np.uint8).astype(np.int64)
    with np.errstate(over="ignore"):
        return raw[None, :] ** np.arange(start, stop, dtype=np.int64)[:, None]

def classify_topology(image):
    """Return the six-way source classifier's argmin index (not semantic labels)."""
    f = structural_vision_features(image, center=True)
    return int(np.argmin(_integer_codebook(VISION_WEIGHTS, 11, 17) @ f))

@dataclass
class AdaptiveSE2Controller:
    """Frozen 54-byte instinct plus Z2 chirality, winding, and thermostat state."""
    temperature: float = 0.25
    chirality: int = 0
    winding: float = 0.0

    def __post_init__(self):
        if not np.isfinite(self.temperature) or self.temperature <= 0:
            raise ValueError("temperature must be finite and positive")
        if self.chirality not in (0, 1):
            raise ValueError("chirality must be 0 or 1")
        if not np.isfinite(self.winding):
            raise ValueError("winding must be finite")

    def step(self, image, *, bumped=False, reward=1.0):
        if not isinstance(bumped, (bool, np.bool_)):
            raise ValueError("bumped must be boolean")
        if not np.isfinite(reward):
            raise ValueError("reward must be finite")
        if not np.isfinite(self.temperature) or self.temperature <= 0:
            raise ValueError("temperature must remain finite and positive")
        if self.chirality not in (0, 1) or not np.isfinite(self.winding):
            raise ValueError("controller state is invalid")
        if reward < 0:
            self.chirality ^= 1
        self.temperature = 0.6 * self.temperature + 0.4 * (0.05 if bumped else 0.25)
        if bumped:
            omega, speed = 0.35 * (1 - 2 * self.chirality), 0.0
        else:
            f = motion_features(image, chiral=bool(self.chirality))
            weights = _integer_codebook(MOTION_WEIGHTS)
            logits = weights @ f / 3.794e19
            z = -(logits - logits.mean()) / ((logits.std() + 1e-12) * self.temperature)
            p = np.exp(z - z.max())
            p /= p.sum()
            omega = 0.24 * (p[1] - p[2] + 1.8 * p[3]) * (1 - 2 * self.chirality)
            speed = 1.45 * (p[0] + 0.72 * (p[1] + p[2]) + 0.1 * p[3])
        self.winding += omega
        if abs(self.winding) > 2 * np.pi:
            self.chirality ^= 1
            self.winding = 0.0
        return float(omega), float(speed)
