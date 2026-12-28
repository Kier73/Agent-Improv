"""Robust 64-dimensional structural feature extraction derived from source U(X)."""
from __future__ import annotations

import numpy as np


def _unit(vector):
    vector = np.asarray(vector, dtype=float).ravel()
    norm = np.linalg.norm(vector)
    if not np.isfinite(norm) or norm <= 1e-12:
        return np.zeros_like(vector)
    return vector / norm


def _laplacian(array):
    if array.ndim == 1:
        return np.gradient(np.gradient(array))
    terms = []
    for axis, size in enumerate(array.shape):
        if size < 2:
            continue
        first = np.gradient(array, axis=axis)
        terms.append(np.gradient(first, axis=axis))
    if not terms:
        return np.zeros_like(array)
    return np.add.reduce(terms)


def _pad(vector, size):
    vector = np.asarray(vector, dtype=float).ravel()[:size]
    if len(vector) < size:
        vector = np.pad(vector, (0, size - len(vector)))
    return vector


def universal_features(value, output_dim=64):
    """Map 1D/2D/ND numeric input to a finite, normalized fixed-width vector.

    This is a repaired, shape-general implementation of the document's U(X)
    sketch. It preserves its derivative/spectral and relational-matrix motifs,
    while making dimensionality, degenerate inputs, and normalization explicit.
    """
    if not isinstance(output_dim, int) or output_dim < 1:
        raise ValueError("output_dim must be a positive integer")
    x = np.asarray(value, dtype=float)
    if x.ndim < 1 or x.size == 0:
        raise ValueError("input must be a non-empty numeric array")
    if not np.all(np.isfinite(x)):
        raise ValueError("input must contain only finite values")
    if any(size < 2 for size in x.shape):
        raise ValueError("every input axis must contain at least two values")

    if x.ndim == 1:
        z = (x - x.mean()) / (x.std() + 1e-12)
        dz = np.gradient(z)
        ddz = np.gradient(dz)
        spectral = _unit(np.abs(np.fft.rfftn(np.stack([z, z * dz, z * ddz])))[:, :12])
        relation = (x[:, None] == x[None, :]).astype(float)
        rolled = np.roll(relation, 1, axis=(0, 1))
        matrices = (
            relation,
            relation * rolled,
            relation * rolled * np.roll(relation, 2, axis=(0, 1)),
            relation * np.roll(relation, (1, -1), axis=(0, 1)),
        )
        relational = np.concatenate([_unit(np.linalg.svd(m, compute_uv=False)[:7])
                                     for m in matrices])
        result = np.concatenate([_pad(spectral, 36), _pad(relational, 28)])
    elif x.ndim == 2:
        spectral = _pad(_unit(np.abs(np.fft.rfftn(x * _laplacian(x))).T[:3, :2]), 36)
        if x.shape[0] == x.shape[1]:
            a = 0.5 * (x + x.T)
            b = a @ a
            blocks = [
                _unit(np.linalg.eigvalsh(m)[np.linspace(0, len(m) - 1, k).round().astype(int)])
                for m, k in ((a, 10), (a * b, 10), (b * b, 8))
            ]
        else:
            gram = x @ x.T / x.shape[1]
            diagonal = np.diag(gram)
            affinity = np.exp(-0.5 * np.maximum(
                0, diagonal[:, None] + diagonal[None, :] - 2 * gram
            ))
            blocks = [
                _unit(np.linalg.eigvalsh(m)[-k:][::-1])
                for m, k in (
                    (affinity, 10),
                    (affinity * (affinity @ affinity) / len(x), 10),
                    (gram ** 3, 8),
                )
            ]
        result = np.concatenate([spectral, _pad(np.concatenate(blocks), 28)])
    else:
        spectrum = np.abs(np.fft.rfftn(x * _laplacian(x)))
        # Omit the DC coefficient; retain a deterministic low-frequency prefix.
        result = _pad(_unit(spectrum.ravel()[1:]), output_dim)

    result = _pad(result, output_dim)
    if not np.all(np.isfinite(result)):
        raise ArithmeticError("structural feature extraction produced non-finite values")
    return result
