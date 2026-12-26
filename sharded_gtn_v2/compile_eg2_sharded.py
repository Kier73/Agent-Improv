"""Full streaming compiler: embeddinggemma-2/model.safetensors -> <= 5 MB .gtn2c chunks.

Translates ALL 1,376 tensors (744,371,992 parameters, 1.49 GB BF16) with bounded
streaming RAM into immutable, content-addressed, 64-byte aligned <= 5 MB chunks
plus a Merkle-rooted manifest.json ready for standard Git repositories.
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

# Ensure local package import works when executed directly
_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR.parent) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR.parent))

from sharded_gtn_v2.codec import (
    CODEC_EXACT_Q16_ZLIB,
    CODEC_FWHT_Q4G128_ZLIB,
    CODEC_NAMES,
    DEFAULT_SEED,
    MAX_CHUNK_BYTES,
    align64,
    compute_merkle_root,
    decode_chunk,
    decode_exact_q16_zlib,
    decode_fwht_q4g128_zlib,
    encode_chunk,
    encode_exact_q16_zlib,
    encode_fwht_q4g128_zlib,
    verify_chunk,
)

SAFETENSORS_PATH = Path(r"C:\Users\kross\Downloads\VL-E\embeddinggemma-2\model.safetensors")
OUT_DIR = _THIS_DIR / "chunks"
MANIFEST_PATH = _THIS_DIR / "manifest.json"
RECEIPT_PATH = _THIS_DIR / "sharded_compile_receipt.json"

TARGET_SLICE_BYTES = 4_200_000
MAX_SINGLE_PAYLOAD_BYTES = 4_850_000


def _read_tensor_f32(f, base_offset: int, meta: Dict[str, Any], row_start: int = 0, row_end: int | None = None) -> np.ndarray:
    """Stream a full tensor or row-slice [row_start:row_end] as float32."""
    dtype = meta["dtype"]
    shape = meta["shape"]
    s_off, e_off = meta["data_offsets"]
    elem_bytes = 2 if dtype in ("BF16", "F16") else 4

    if row_end is not None and len(shape) >= 2:
        row_elems = 1
        for d in shape[1:]:
            row_elems *= d
        byte_start = base_offset + s_off + row_start * row_elems * elem_bytes
        byte_len = (row_end - row_start) * row_elems * elem_bytes
        out_shape = (row_end - row_start,) + tuple(shape[1:])
    else:
        byte_start = base_offset + s_off
        byte_len = e_off - s_off
        out_shape = tuple(shape)

    f.seek(byte_start)
    raw = f.read(byte_len)
    if dtype == "BF16":
        u16 = np.frombuffer(raw, dtype=np.uint16)
        arr = (u16.astype(np.uint32) << 16).view(np.float32)
    elif dtype == "F16":
        arr = np.frombuffer(raw, dtype=np.float16).astype(np.float32)
    elif dtype == "F32":
        arr = np.frombuffer(raw, dtype=np.float32).copy()
    else:
        raise ValueError(f"Unsupported dtype: {dtype}")
    return arr.reshape(out_shape)


def _tower_of(name: str) -> str:
    return name.split(".", 1)[0]


def _encode_slice_adaptive(
    arr_2d: np.ndarray,
    tensor_name: str,
    orig_shape: List[int],
    row_start: int,
    row_end: int,
    seed: int,
) -> List[Tuple[Dict[str, Any], bytes, Dict[str, Any]]]:
    """Encode a 2D slice with FWHT_Q4G128_ZLIB, bisecting if compressed size > MAX_SINGLE_PAYLOAD_BYTES."""
    payload, metrics = encode_fwht_q4g128_zlib(arr_2d, block_size=256, group_size=128, seed=seed, zlib_level=1)
    if len(payload) <= MAX_SINGLE_PAYLOAD_BYTES or arr_2d.shape[0] <= 1:
        entry = {
            "tensor": tensor_name,
            "codec_id": CODEC_FWHT_Q4G128_ZLIB,
            "codec": CODEC_NAMES[CODEC_FWHT_Q4G128_ZLIB],
            "orig_shape": orig_shape,
            "slice_shape": list(arr_2d.shape),
            "row_start": row_start,
            "row_end": row_end,
            "seed": seed,
        }
        return [(entry, payload, metrics)]
    mid = arr_2d.shape[0] // 2
    left = _encode_slice_adaptive(arr_2d[:mid], tensor_name, orig_shape, row_start, row_start + mid, seed)
    right = _encode_slice_adaptive(arr_2d[mid:], tensor_name, orig_shape, row_start + mid, row_end, seed)
    return left + right


def compile_full_model(
    safetensors_path: Path = SAFETENSORS_PATH,
    out_dir: Path = OUT_DIR,
    manifest_path: Path = MANIFEST_PATH,
    receipt_path: Path = RECEIPT_PATH,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    # Clean any stale .gtn2c files
    for old in out_dir.glob("*.gtn2c"):
        old.unlink()

    with open(safetensors_path, "rb") as f:
        hlen = struct.unpack("<Q", f.read(8))[0]
        hdr = json.loads(f.read(hlen))
        base_offset = 8 + hlen

        tensor_names = sorted(k for k in hdr.keys() if k != "__metadata__")
        # Group by tower in a deterministic canonical order
        tower_order = ["language_model", "vision_tower", "audio_tower", "embed_vision", "embed_audio"]
        grouped: Dict[str, List[str]] = defaultdict(list)
        for name in tensor_names:
            grouped[_tower_of(name)].append(name)
        for t in sorted(grouped.keys()):
            if t not in tower_order:
                tower_order.append(t)

        chunks_manifest: List[Dict[str, Any]] = []
        chunk_index = 0
        cur_tower = ""
        cur_entries: List[Dict[str, Any]] = []
        cur_payloads: List[bytes] = []
        cur_body_bytes = 0

        tower_stats: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
            "tensors": 0,
            "shards": 0,
            "params": 0,
            "source_bytes": 0,
            "compressed_payload_bytes": 0,
            "dot": 0.0,
            "norm_orig_sq": 0.0,
            "norm_hat_sq": 0.0,
            "chunks": 0,
        })

        def flush_chunk():
            nonlocal chunk_index, cur_entries, cur_payloads, cur_body_bytes
            if not cur_entries:
                return
            chunk_bytes, info = encode_chunk(chunk_index, cur_entries, cur_payloads)
            if len(chunk_bytes) > MAX_CHUNK_BYTES:
                raise RuntimeError(
                    f"Chunk {chunk_index} exceeded MAX_CHUNK_BYTES: {len(chunk_bytes)} > {MAX_CHUNK_BYTES}"
                )
            ver = verify_chunk(chunk_bytes)
            if not ver["ok"]:
                raise RuntimeError(f"Immediate verify failed for chunk {chunk_index}: {ver}")
            fname = f"chunk_{chunk_index:04d}_{cur_tower}.gtn2c"
            fpath = out_dir / fname
            fpath.write_bytes(chunk_bytes)

            chunks_manifest.append({
                "chunk_index": chunk_index,
                "filename": fname,
                "tower": cur_tower,
                "size_bytes": len(chunk_bytes),
                "sha256": info["sha256"],
                "istar8_hex": info["istar8_hex"],
                "val5_guard": info["val5_guard"],
                "num_entries": info["num_entries"],
                "entries": [
                    {
                        "tensor": e["tensor"],
                        "codec": e["codec"],
                        "orig_shape": e["orig_shape"],
                        "row_start": e.get("row_start", 0),
                        "row_end": e.get("row_end", 0),
                    }
                    for e in cur_entries
                ],
            })
            tower_stats[cur_tower]["chunks"] += 1
            chunk_index += 1
            cur_entries = []
            cur_payloads = []
            cur_body_bytes = 0

        total_params = 0
        total_source_bytes = 0
        codec_counts: Dict[str, int] = defaultdict(int)

        for tower in tower_order:
            names = grouped.get(tower, [])
            if not names:
                continue
            if cur_entries:
                flush_chunk()
            cur_tower = tower

            for t_idx, name in enumerate(names):
                meta = hdr[name]
                shape = list(meta["shape"])
                n_params = 1
                for d in shape:
                    n_params *= d
                src_bytes = meta["data_offsets"][1] - meta["data_offsets"][0]
                total_params += n_params
                total_source_bytes += src_bytes
                tower_stats[tower]["tensors"] += 1
                tower_stats[tower]["params"] += n_params
                tower_stats[tower]["source_bytes"] += src_bytes

                use_fwht = (len(shape) >= 2 and shape[-1] >= 256 and n_params >= 4096)
                if use_fwht:
                    cols = shape[-1]
                    total_rows = n_params // cols
                    # Estimate rows per slice safely under TARGET_SLICE_BYTES (~0.52 B/param)
                    est_bytes_per_row = max(1, int(cols * 0.56))
                    max_rows = max(1, TARGET_SLICE_BYTES // est_bytes_per_row)
                    # Align max_rows to a clean power/multiple of 64 if large
                    if max_rows > 128:
                        max_rows = (max_rows // 64) * 64
                    seed = (DEFAULT_SEED ^ (t_idx * 2654435761)) & 0xFFFFFFFF

                    # Stream in row chunks if 2D, or load whole 3D tensor (largest 3D is 31.46 MB)
                    if len(shape) == 2:
                        for r0 in range(0, total_rows, max_rows):
                            r1 = min(total_rows, r0 + max_rows)
                            arr = _read_tensor_f32(f, base_offset, meta, r0, r1)
                            slices = _encode_slice_adaptive(arr, name, shape, r0, r1, seed)
                            for entry, pay, met in slices:
                                est_meta = (len(cur_entries) + 1) * 260 + 2048
                                if cur_entries and (128 + align64(est_meta) + align64(cur_body_bytes + len(pay)) > MAX_CHUNK_BYTES):
                                    flush_chunk()
                                cur_entries.append(entry)
                                cur_payloads.append(pay)
                                cur_body_bytes += len(pay)
                                codec_counts[entry["codec"]] += 1
                                tower_stats[tower]["shards"] += 1
                                tower_stats[tower]["compressed_payload_bytes"] += len(pay)
                                tower_stats[tower]["dot"] += met["dot"]
                                tower_stats[tower]["norm_orig_sq"] += met["norm_orig_sq"]
                                tower_stats[tower]["norm_hat_sq"] += met["norm_hat_sq"]
                    else:
                        full_arr = _read_tensor_f32(f, base_offset, meta).reshape(total_rows, cols)
                        for r0 in range(0, total_rows, max_rows):
                            r1 = min(total_rows, r0 + max_rows)
                            slices = _encode_slice_adaptive(full_arr[r0:r1], name, shape, r0, r1, seed)
                            for entry, pay, met in slices:
                                est_meta = (len(cur_entries) + 1) * 260 + 2048
                                if cur_entries and (128 + align64(est_meta) + align64(cur_body_bytes + len(pay)) > MAX_CHUNK_BYTES):
                                    flush_chunk()
                                cur_entries.append(entry)
                                cur_payloads.append(pay)
                                cur_body_bytes += len(pay)
                                codec_counts[entry["codec"]] += 1
                                tower_stats[tower]["shards"] += 1
                                tower_stats[tower]["compressed_payload_bytes"] += len(pay)
                                tower_stats[tower]["dot"] += met["dot"]
                                tower_stats[tower]["norm_orig_sq"] += met["norm_orig_sq"]
                                tower_stats[tower]["norm_hat_sq"] += met["norm_hat_sq"]
                else:
                    arr = _read_tensor_f32(f, base_offset, meta)
                    pay, met = encode_exact_q16_zlib(arr, zlib_level=1)
                    entry = {
                        "tensor": name,
                        "codec_id": CODEC_EXACT_Q16_ZLIB,
                        "codec": CODEC_NAMES[CODEC_EXACT_Q16_ZLIB],
                        "orig_shape": shape,
                        "slice_shape": shape,
                        "row_start": 0,
                        "row_end": shape[0] if shape else 1,
                    }
                    est_meta = (len(cur_entries) + 1) * 260 + 2048
                    if cur_entries and (128 + align64(est_meta) + align64(cur_body_bytes + len(pay)) > MAX_CHUNK_BYTES):
                        flush_chunk()
                    cur_entries.append(entry)
                    cur_payloads.append(pay)
                    cur_body_bytes += len(pay)
                    codec_counts[entry["codec"]] += 1
                    tower_stats[tower]["shards"] += 1
                    tower_stats[tower]["compressed_payload_bytes"] += len(pay)
                    tower_stats[tower]["dot"] += met["dot"]
                    tower_stats[tower]["norm_orig_sq"] += met["norm_orig_sq"]
                    tower_stats[tower]["norm_hat_sq"] += met["norm_hat_sq"]

            flush_chunk()

    elapsed_s = time.perf_counter() - t0
    chunk_sizes = [c["size_bytes"] for c in chunks_manifest]
    total_chunk_bytes = sum(chunk_sizes)
    merkle_root = compute_merkle_root([c["sha256"] for c in chunks_manifest])

    # Spot-check round-trip decode from disk on 1 chunk per major tower against raw safetensors
    roundtrip_checks = []
    with open(safetensors_path, "rb") as f:
        hlen = struct.unpack("<Q", f.read(8))[0]
        hdr = json.loads(f.read(hlen))
        base_offset = 8 + hlen
        seen_towers = set()
        for c in chunks_manifest:
            if c["tower"] in seen_towers:
                continue
            seen_towers.add(c["tower"])
            raw_chunk = (out_dir / c["filename"]).read_bytes()
            entries, payloads = decode_chunk(raw_chunk)
            # Pick first FWHT entry (or first entry) in this chunk
            idx = 0
            for i, e in enumerate(entries):
                if e["codec_id"] == CODEC_FWHT_Q4G128_ZLIB:
                    idx = i
                    break
            e = entries[idx]
            pay = payloads[idx]
            meta = hdr[e["tensor"]]
            if e["codec_id"] == CODEC_FWHT_Q4G128_ZLIB:
                rec = decode_fwht_q4g128_zlib(pay)
                if len(e["orig_shape"]) == 2:
                    orig = _read_tensor_f32(f, base_offset, meta, e["row_start"], e["row_end"])
                else:
                    cols = e["orig_shape"][-1]
                    orig = _read_tensor_f32(f, base_offset, meta).reshape(-1, cols)[e["row_start"]:e["row_end"]]
            else:
                rec = decode_exact_q16_zlib(pay, tuple(e["orig_shape"]))
                orig = _read_tensor_f32(f, base_offset, meta)
            dot = float(np.sum(orig.astype(np.float64) * rec.astype(np.float64)))
            n1 = float(np.sum(orig.astype(np.float64) ** 2))
            n2 = float(np.sum(rec.astype(np.float64) ** 2))
            cos = dot / math.sqrt(n1 * n2) if (n1 > 0 and n2 > 0) else 1.0
            rmse = float(np.sqrt(np.mean((orig - rec) ** 2)))
            roundtrip_checks.append({
                "chunk": c["filename"],
                "tensor": e["tensor"],
                "codec": e["codec"],
                "slice_shape": e["slice_shape"],
                "cosine": round(cos, 6),
                "rmse": round(rmse, 6),
            })

    # Compute per-tower & global aggregate cosines
    tower_summary = {}
    g_dot = g_n1 = g_n2 = 0.0
    for tower, st in tower_stats.items():
        g_dot += st["dot"]
        g_n1 += st["norm_orig_sq"]
        g_n2 += st["norm_hat_sq"]
        denom = math.sqrt(st["norm_orig_sq"] * st["norm_hat_sq"]) if (st["norm_orig_sq"] > 0 and st["norm_hat_sq"] > 0) else 1.0
        tower_summary[tower] = {
            "tensors": st["tensors"],
            "shards": st["shards"],
            "chunks": st["chunks"],
            "params": st["params"],
            "source_bytes": st["source_bytes"],
            "compressed_payload_bytes": st["compressed_payload_bytes"],
            "effective_bpp": round(st["compressed_payload_bytes"] * 8.0 / st["params"], 4),
            "compression_ratio": round(st["source_bytes"] / max(1, st["compressed_payload_bytes"]), 4),
            "aggregate_cosine": round(st["dot"] / denom, 6),
        }
    global_cos = g_dot / math.sqrt(g_n1 * g_n2) if (g_n1 > 0 and g_n2 > 0) else 1.0

    manifest = {
        "schema": "vl.sharded-gtn.v2",
        "version": 1,
        "source_file": str(safetensors_path),
        "source_total_bytes": safetensors_path.stat().st_size,
        "max_chunk_bytes_limit": MAX_CHUNK_BYTES,
        "num_chunks": len(chunks_manifest),
        "max_chunk_bytes_actual": max(chunk_sizes),
        "min_chunk_bytes_actual": min(chunk_sizes),
        "mean_chunk_bytes_actual": int(total_chunk_bytes / len(chunks_manifest)),
        "total_chunk_bytes": total_chunk_bytes,
        "total_tensors": len(tensor_names),
        "total_params": total_params,
        "effective_bpp": round(total_chunk_bytes * 8.0 / total_params, 4),
        "compression_ratio_vs_bf16": round(total_source_bytes / total_chunk_bytes, 4),
        "global_weight_cosine": round(global_cos, 6),
        "merkle_root": merkle_root,
        "deltas": [],
        "chunks": chunks_manifest,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    receipt = {
        "schema": "vl.sharded-gtn-compile-receipt.v2",
        "elapsed_seconds": round(elapsed_s, 3),
        "source_total_bytes": safetensors_path.stat().st_size,
        "total_tensors": len(tensor_names),
        "total_params": total_params,
        "num_chunks": len(chunks_manifest),
        "max_chunk_bytes_limit": MAX_CHUNK_BYTES,
        "max_chunk_bytes_actual": max(chunk_sizes),
        "all_chunks_under_5mb": all(sz <= MAX_CHUNK_BYTES for sz in chunk_sizes),
        "total_chunk_bytes": total_chunk_bytes,
        "effective_bpp": manifest["effective_bpp"],
        "compression_ratio_vs_bf16": manifest["compression_ratio_vs_bf16"],
        "global_weight_cosine": manifest["global_weight_cosine"],
        "merkle_root": merkle_root,
        "codec_shard_counts": dict(codec_counts),
        "tower_summary": tower_summary,
        "disk_roundtrip_checks": roundtrip_checks,
    }
    receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    return receipt


if __name__ == "__main__":
    rec = compile_full_model()
    print(json.dumps(rec, indent=2))
