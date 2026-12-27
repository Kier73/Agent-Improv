"""Affordance-driven procedural computation primitives."""
from .core import (
    Affordance, AffordanceRegistry, ExecutionReceipt, ExecutionStep, Program,
    ProgramExecutionError, compose, render_python,
)
from .implementation_identity import (
    BoundExecutionReceipt, ImplementationBinding, ImplementationDescriptor,
    ImplementationRegistry,
)
__all__ = [
    "Affordance", "AffordanceRegistry", "ExecutionReceipt", "ExecutionStep",
    "Program", "ProgramExecutionError", "compose", "render_python",
    "BoundExecutionReceipt", "ImplementationBinding", "ImplementationDescriptor",
    "ImplementationRegistry",
]
