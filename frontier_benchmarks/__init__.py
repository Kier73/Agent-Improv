"""Real-scale empirical frontier benchmarks inside `Agent Improv`.

All modules operate strictly on real, reproducible data and live VL-E native
libraries (`vl_core.dll`, `vl_wasm.wasm`, `embeddinggemma-2/model.safetensors`).
"""

from __future__ import annotations

import sys
from pathlib import Path

VLE_ROOT = Path(__file__).resolve().parents[2]
VL_PYTHON_DIR = VLE_ROOT / "The Virtual Layer" / "python"
EG2_SAFETENSORS_PATH = VLE_ROOT / "embeddinggemma-2" / "model.safetensors"


def ensure_vl_on_path() -> None:
    vl_str = str(VL_PYTHON_DIR)
    if vl_str not in sys.path:
        sys.path.insert(0, vl_str)
