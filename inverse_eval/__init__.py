"""Exact pre-image evaluation, unreachability certification, reversible 2I
compilation, and sheaf-based state recovery using live VL-E resources.

Dependencies from sibling repositories (read-only):
  - `The Virtual Layer/python`: native Rust `vl_core.dll` (`vl.accel.BRIDGE`),
    3-way RUP verifier (`vl.rup_proof`), exact-Q cellular sheaf (`vl.sheaf`).
  - `I_star/istar-subos/spec/istar_tables.json`: canonical 120-element binary
    icosahedral group 2I multiplication and inverse tables.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

VLE_ROOT = Path(__file__).resolve().parents[2]
VL_PYTHON_DIR = VLE_ROOT / "The Virtual Layer" / "python"
ISTAR_TABLE_PATH = VLE_ROOT / "I_star" / "istar-subos" / "spec" / "istar_tables.json"


def ensure_vl_on_path() -> None:
    """Add `The Virtual Layer/python` to sys.path if not already present."""
    vl_str = str(VL_PYTHON_DIR)
    if vl_str not in sys.path:
        sys.path.insert(0, vl_str)


def canonical_json_bytes(obj: Any) -> bytes:
    """Serialize `obj` to canonical JSON, rejecting any floating-point values."""
    _assert_zero_float(obj)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def _assert_zero_float(obj: Any, path: str = "$") -> None:
    if isinstance(obj, float):
        raise ValueError(f"Zero-float violation at {path}: {obj!r}")
    if isinstance(obj, dict):
        for k, v in obj.items():
            _assert_zero_float(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            _assert_zero_float(v, f"{path}[{i}]")


def canonical_digest(schema: str, payload: dict[str, Any]) -> str:
    """Compute domain-separated SHA-256 over canonical zero-float JSON."""
    raw = schema.encode("utf-8") + b"\x00" + canonical_json_bytes(payload)
    return hashlib.sha256(raw).hexdigest()
