"""Heuristic compression research primitives.

The byte predictor, arithmetic codec, and navigator stay NumPy-free. Structural
features and the RLS learner load NumPy lazily when explicitly requested.
"""
from .byte_model import AdaptiveByteModel
from .arithmetic import compress, decompress
from .navigation import Nav

__all__ = ["AdaptiveByteModel", "compress", "decompress",
           "universal_features", "Earn", "Nav"]


def __getattr__(name):
    if name == "universal_features":
        from .structure import universal_features
        return universal_features
    if name == "Earn":
        from .online import Earn
        return Earn
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
