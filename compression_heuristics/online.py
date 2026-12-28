"""Zero-initialized online RLS learner derived from source Earn."""
from __future__ import annotations

import numpy as np


class Earn:
    """Online linear learner with RLS updates and error-driven reset.

    The implementation follows the source's zero-weight initialization,
    recursive least-squares update, and CUSUM-like change detector. Accuracy
    and claimed invariance are not assumed; they require task-specific tests.
    """
    def __init__(self, feature_dim, classes, regularization=10.0):
        if not isinstance(feature_dim, int) or feature_dim < 1:
            raise ValueError("feature_dim must be positive")
        if not isinstance(classes, int) or classes < 2:
            raise ValueError("classes must be at least two")
        if not np.isfinite(regularization) or regularization <= 0:
            raise ValueError("regularization must be finite and positive")
        self.feature_dim = feature_dim
        self.classes = classes
        self.weights = np.zeros((classes, feature_dim + 1), dtype=float)
        self.inverse_covariance = np.eye(feature_dim + 1) * regularization
        self.threshold = 0.25
        self.cusum = 0.0
        self.observations = 0
        self.error_rate = 0.0

    def __call__(self, features, label=None):
        x = np.asarray(features, dtype=float).reshape(-1)
        if x.size != self.feature_dim:
            raise ValueError("feature vector has the wrong dimension")
        if not np.all(np.isfinite(x)):
            raise ValueError("features must be finite")
        augmented = np.concatenate([x, [1.0]])
        scores = self.weights @ augmented
        prediction = int(np.argmax(scores))
        if label is None:
            return prediction
        if not isinstance(label, (int, np.integer)) or not 0 <= int(label) < self.classes:
            raise ValueError("label is outside the configured class range")
        label = int(label)
        error = float(prediction != label)
        self.observations += 1

        if self.observations > 25:
            self.cusum = max(0.0, self.cusum + error - self.error_rate - 0.18)
            self.error_rate = 0.96 * self.error_rate + 0.04 * error
            if self.cusum > 3.2:
                self.weights.fill(0.0)
                self.inverse_covariance = np.eye(self.feature_dim + 1) * 10.0
                self.cusum, self.error_rate, self.observations = 0.0, 0.35, 0
        elif self.observations > 10:
            self.error_rate = 0.9 * self.error_rate + 0.1 * error

        projected = self.inverse_covariance @ augmented
        gain = projected / (1.0 + augmented @ projected)
        target = np.zeros(self.classes)
        target[label] = 1.0
        self.weights += np.outer(target - scores, gain)
        self.inverse_covariance -= np.outer(gain, projected)
        return prediction

    def reset(self):
        self.weights.fill(0.0)
        self.inverse_covariance = np.eye(self.feature_dim + 1) * 10.0
        self.cusum, self.error_rate, self.observations = 0.0, 0.0, 0
