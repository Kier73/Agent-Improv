"""Bounded-RAM byte-range probe of real `embeddinggemma-2/model.safetensors` (1.49 GB)
using native Rust `vl_core.dll` Sylvester Walsh-Hadamard transform (`BRIDGE.fwht_f32`).

Reads only the 171 KiB safetensors JSON header and seeks directly to targeted
BF16 2D weight slices across sliding and full-attention layers (0, 5, 11, 17, 23)
without loading the 1.49 GB checkpoint into RAM. Measures:
  1. Exact bytes read vs. total file size (bounded-RAM ratio).
  2. Real outlier crest-factor (max|w| / rms(w)) before vs. after Rademacher
     Sylvester FWHT-256 (matching VLD Genomic-Algebra's orthogonal rotation).
  3. Exact involution round-trip error ||FWHT(FWHT(W)) - W||_inf.
  4. Native Rust `vl_core.dll` vs. Python FWHT-256 wall-time speedup.
"""

from __future__ import annotations

import json
import os
import struct
import time
from pathlib import Path
from typing import Any

import numpy as np

from frontier_benchmarks import EG2_SAFETENSORS_PATH, ensure_vl_on_path


def _read_safetensors_header(path: Path) -> tuple[dict[str, Any], int, int]:
    """Read only the JSON header of a .safetensors file.

    Returns `(header_dict, data_base_offset, file_size_bytes)`.
    """
    file_size = os.path.getsize(path)
    with open(path, "rb") as f:
        hdr_len = struct.unpack("<Q", f.read(8))[0]
        hdr_bytes = f.read(hdr_len)
    header = json.loads(hdr_bytes.decode("utf-8"))
    return header, 8 + hdr_len, file_size


def _read_bf16_slice_f32(
    path: Path,
    data_base_offset: int,
    tensor_meta: dict[str, Any],
    *,
    rows: int = 256,
    cols: int = 256,
) -> tuple[np.ndarray, int]:
    """Seek directly to a BF16 tensor and decode a bounded `(rows, cols)` float32 slice."""
    start_off, end_off = tensor_meta["data_offsets"]
    shape = tensor_meta["shape"]
    total_rows, total_cols = int(shape[0]), int(shape[1])
    r = min(rows, total_rows)
    c = min(cols, total_cols)

    # Read contiguous prefix of `r` full rows, then slice first `c` columns
    row_bytes = total_cols * 2
    bytes_to_read = r * row_bytes
    assert start_off + bytes_to_read <= end_off

    with open(path, "rb") as f:
        f.seek(data_base_offset + start_off)
        raw = f.read(bytes_to_read)

    u16 = np.frombuffer(raw, dtype=np.uint16).reshape(r, total_cols)[:, :c]
    u32 = u16.astype(np.uint32) << np.uint32(16)
    arr = u32.view(np.float32).copy()
    return arr, bytes_to_read


def _crest_factor(arr: np.ndarray) -> float:
    rms = float(np.sqrt(np.mean(arr.astype(np.float64) ** 2)))
    if rms == 0.0:
        return 0.0
    return float(np.max(np.abs(arr))) / rms


def _deterministic_rademacher(n: int, seed: int = 20261226) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.choice(np.array([-1.0, 1.0], dtype=np.float32), size=(n, 1))


def run_safetensors_fwht_probe(
    path: Path = EG2_SAFETENSORS_PATH,
    target_layers: tuple[int, ...] = (0, 5, 11, 17, 23),
) -> dict[str, Any]:
    """Probe real BF16 weights from `embeddinggemma-2/model.safetensors` via Rust FWHT."""
    ensure_vl_on_path()
    from vl.accel import BRIDGE

    header, data_base, file_size = _read_safetensors_header(path)
    bytes_read_total = data_base

    # Discover real 2D BF16 text-model projection weights at target_layers
    candidates: list[str] = []
    for layer_idx in target_layers:
        prefix = f".layers.{layer_idx}."
        for k, meta in header.items():
            if k == "__metadata__":
                continue
            if "audio" in k or "vision" in k:
                continue
            if prefix not in k or meta.get("dtype") != "BF16":
                continue
            shape = meta.get("shape", [])
            if len(shape) == 2 and shape[0] >= 256 and shape[1] >= 256:
                if any(tag in k for tag in ("q_proj.weight", "gate_proj.weight", "down_proj.weight")):
                    candidates.append(k)

    candidates = sorted(set(candidates))
    signs = _deterministic_rademacher(256)

    per_tensor: list[dict[str, Any]] = []
    rust_total_ns = 0
    py_total_ns = 0

    for name in candidates:
        meta = header[name]
        w_f32, n_bytes = _read_bf16_slice_f32(path, data_base, meta, rows=256, cols=256)
        bytes_read_total += n_bytes

        # Note: BRIDGE.fwht_f32 transforms along axis 0 (R=256 rows, d=256 cols).
        # Apply deterministic Rademacher sign flip along axis 0, then normalized FWHT-256.
        w_signed = np.ascontiguousarray(w_f32 * signs, dtype=np.float32)
        crest_before = _crest_factor(w_f32)

        t0 = time.perf_counter_ns()
        w_rot = BRIDGE.fwht_f32(w_signed, normalize=True, force_python=False)
        rust_ns = time.perf_counter_ns() - t0
        rust_total_ns += rust_ns

        # Verify involution round-trip: FWHT(FWHT(w_signed)) == w_signed
        w_back = BRIDGE.fwht_f32(w_rot, normalize=True, force_python=False)
        involution_err = float(np.max(np.abs(w_back - w_signed)))

        # Compare against Python fallback on the first 3 tensors for accurate speedup measurement
        py_diff = None
        if len(per_tensor) < 3:
            t1 = time.perf_counter_ns()
            w_rot_py = BRIDGE.fwht_f32(w_signed, normalize=True, force_python=True)
            py_ns = time.perf_counter_ns() - t1
            py_total_ns += py_ns
            py_diff = float(np.max(np.abs(w_rot - w_rot_py)))

        crest_after = _crest_factor(w_rot)
        per_tensor.append({
            "tensor": name,
            "full_shape": list(meta["shape"]),
            "slice_shape": [256, 256],
            "bytes_read": n_bytes,
            "crest_before": round(crest_before, 4),
            "crest_after_fwht256": round(crest_after, 4),
            "crest_reduction_ratio": round(crest_before / crest_after, 4) if crest_after > 0 else 0.0,
            "involution_max_abs_err": involution_err,
            "rust_vs_py_max_abs_err": py_diff,
            "rust_fwht_us": rust_ns // 1000,
        })

    n_probed = len(per_tensor)
    avg_before = float(np.mean([r["crest_before"] for r in per_tensor])) if n_probed else 0.0
    avg_after = float(np.mean([r["crest_after_fwht256"] for r in per_tensor])) if n_probed else 0.0
    max_inv_err = max((r["involution_max_abs_err"] for r in per_tensor), default=0.0)
    rust_speedup = (py_total_ns / (rust_total_ns * (3 / max(n_probed, 1)))) if (rust_total_ns > 0 and py_total_ns > 0) else 0.0

    return {
        "checkpoint_file": str(path.name),
        "checkpoint_total_bytes": file_size,
        "total_tensors_in_header": len([k for k in header if k != "__metadata__"]),
        "tensors_probed": n_probed,
        "bytes_read_total": bytes_read_total,
        "bytes_read_pct": round(100.0 * bytes_read_total / file_size, 4),
        "rust_native_loaded": bool(BRIDGE.is_native_loaded),
        "mean_crest_before": round(avg_before, 4),
        "mean_crest_after_fwht256": round(avg_after, 4),
        "mean_crest_reduction_factor": round(avg_before / avg_after, 4) if avg_after > 0 else 0.0,
        "max_involution_abs_err": max_inv_err,
        "rust_vs_python_fwht_speedup_est": round(rust_speedup, 3),
        "per_tensor": per_tensor,
    }
