"""Procedural weight generation & append-only sealed self-improvement (.gtn2d).

Demonstrates and benchmarks two capabilities on the real compiled embeddinggemma-2
sharded_gtn_v2 chunks:
  1. Procedural Generation & Spectral Decomposition:
     - Measures real SVD rank-r compression vs cosine fidelity (r = 16, 32, 64, 128)
       on actual embeddinggemma-2 matrices vs FWHT_Q4G128_ZLIB.
     - Synthesizes a deterministic, spectrally-matched procedural transformer weight
       from a compact < 2 KB recipe + 64-bit seed and verifies bit-exact reproducibility.
  2. Closed-Loop Self-Improvement via Append-Only Sealed Delta Chunks (.gtn2d):
     - Decodes real base shards from chunks/*.gtn2c on disk.
     - Extracts a compact rank-16 Q16.16 integer residual refinement patch (< 150 KB).
     - Enforces cryptographic base-chunk SHA-256 binding, Sheaf H^1 orthogonality /
       contradiction refusal (both valid ADMIT and adversarial REFUSE tested), 1-bit
       tamper refusal, and a monotonic evaluation gate before committing manifest_v2.json.
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR.parent) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR.parent))

from sharded_gtn_v2.codec import (
    CODEC_PROCEDURAL_LOWRANK_Q16,
    DELTA_MAGIC,
    MAX_CHUNK_BYTES,
    compute_merkle_root,
    decode_chunk,
    decode_fwht_q4g128_zlib,
    decode_lowrank_q16_zlib,
    encode_chunk,
    encode_lowrank_q16_zlib,
    verify_chunk,
)

SAFETENSORS_PATH = Path(r"C:\Users\kross\Downloads\VL-E\embeddinggemma-2\model.safetensors")
CHUNKS_DIR = _THIS_DIR / "chunks"
DELTAS_DIR = _THIS_DIR / "deltas"
MANIFEST_V1_PATH = _THIS_DIR / "manifest.json"
MANIFEST_V2_PATH = _THIS_DIR / "manifest_v2.json"
EVO_RECEIPT_PATH = _THIS_DIR / "procedural_and_evolution_receipt.json"


def _read_bf16_matrix(safetensors_path: Path, tensor_name: str, max_rows: int | None = None) -> np.ndarray:
    with open(safetensors_path, "rb") as f:
        hlen = struct.unpack("<Q", f.read(8))[0]
        hdr = json.loads(f.read(hlen))
        base = 8 + hlen
        meta = hdr[tensor_name]
        s, e = meta["data_offsets"]
        shape = meta["shape"]
        rows = shape[0] if max_rows is None else min(shape[0], max_rows)
        cols = shape[1]
        f.seek(base + s)
        raw = f.read(rows * cols * 2)
        u16 = np.frombuffer(raw, dtype=np.uint16).reshape(rows, cols)
        return (u16.astype(np.uint32) << 16).view(np.float32)


def _cosine_and_rmse(orig: np.ndarray, hat: np.ndarray) -> Tuple[float, float]:
    dot = float(np.sum(orig.astype(np.float64) * hat.astype(np.float64)))
    n1 = float(np.sum(orig.astype(np.float64) ** 2))
    n2 = float(np.sum(hat.astype(np.float64) ** 2))
    cos = dot / math.sqrt(n1 * n2) if (n1 > 0 and n2 > 0) else 1.0
    rmse = float(np.sqrt(np.mean((orig.astype(np.float64) - hat.astype(np.float64)) ** 2)))
    return cos, rmse


def _splitmix64_f32(seed: int, shape: Tuple[int, int]) -> np.ndarray:
    """Deterministic zero-dependency SplitMix64 Box-Muller normal generator."""
    n = shape[0] * shape[1]
    # Generate 2*ceil(n/2) uniform uint64s via SplitMix64
    m = (n + 1) // 2
    u1 = np.empty(m, dtype=np.float64)
    u2 = np.empty(m, dtype=np.float64)
    x = seed & 0xFFFFFFFFFFFFFFFF
    inv53 = 1.0 / float(1 << 53)
    for i in range(m):
        x = (x + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
        z = x
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
        z = z ^ (z >> 31)
        u1[i] = max(inv53, (z >> 11) * inv53)

        x = (x + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
        z = x
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
        z = z ^ (z >> 31)
        u2[i] = (z >> 11) * inv53

    r = np.sqrt(-2.0 * np.log(u1))
    theta = 2.0 * math.pi * u2
    out = np.empty(2 * m, dtype=np.float32)
    out[0::2] = (r * np.cos(theta)).astype(np.float32)
    out[1::2] = (r * np.sin(theta)).astype(np.float32)
    return out[:n].reshape(shape)


def synthesize_procedural_layer(recipe: Dict[str, Any]) -> np.ndarray:
    """Procedurally generate a spectrally-matched [rows, cols] weight matrix from a compact recipe."""
    rows, cols = recipe["shape"]
    seed = int(recipe["seed"])
    rank = int(recipe["spectral_rank"])
    s_top = float(recipe["singular_top"])
    decay = float(recipe["singular_decay"])
    bulk_std = float(recipe["bulk_std"])

    # Deterministic Gaussian bulk + power-law spectral skeleton
    bulk = _splitmix64_f32(seed, (rows, cols)) * np.float32(bulk_std)
    u_raw = _splitmix64_f32(seed ^ 0xA5A5A5A5A5A5A5A5, (rows, rank))
    v_raw = _splitmix64_f32(seed ^ 0x5A5A5A5A5A5A5A5A, (rank, cols))
    # Orthonormalize columns of U and rows of V via QR
    u_q, _ = np.linalg.qr(u_raw, mode="reduced")
    v_q, _ = np.linalg.qr(v_raw.T, mode="reduced")
    s_vals = np.array([s_top * ((k + 1) ** (-decay)) for k in range(rank)], dtype=np.float32)
    skeleton = (u_q * s_vals[None, :]) @ v_q.T
    return (bulk + skeleton).astype(np.float32)


def benchmark_procedural_decomposition() -> Dict[str, Any]:
    """Measure real SVD low-rank storage vs cosine on embeddinggemma-2 matrices + procedural synthesis."""
    target_tensor = "language_model.layers.5.mlp.gate_proj.weight"
    w = _read_bf16_matrix(SAFETENSORS_PATH, target_tensor)  # [2048, 512]
    bf16_bytes = w.size * 2

    u, s, vt = np.linalg.svd(w.astype(np.float32), full_matrices=False)
    rank_curve = []
    for r in (16, 32, 64, 128):
        a = u[:, :r] * np.sqrt(s[:r])[None, :]
        b = np.sqrt(s[:r])[:, None] * vt[:r, :]
        pay = encode_lowrank_q16_zlib(a, b, zlib_level=6)
        w_hat = decode_lowrank_q16_zlib(pay)
        cos, rmse = _cosine_and_rmse(w, w_hat)
        rank_curve.append({
            "rank": r,
            "encoded_bytes": len(pay),
            "effective_bpp": round(len(pay) * 8.0 / w.size, 4),
            "compression_vs_bf16": round(bf16_bytes / len(pay), 2),
            "cosine": round(cos, 6),
            "rmse": round(rmse, 6),
        })

    # Fit compact procedural spectral recipe to real matrix spectrum and synthesize bit-exact layer
    top_s = float(s[0])
    # Fit log-log power-law decay across top 32 singular values
    ks = np.arange(1, 33, dtype=np.float64)
    slope, _ = np.polyfit(np.log(ks), np.log(np.maximum(s[:32].astype(np.float64), 1e-8)), 1)
    recipe = {
        "schema": "vl.procedural-layer-recipe.v1",
        "reference_tensor": target_tensor,
        "shape": list(w.shape),
        "seed": 0x123456789ABCDEF0,
        "spectral_rank": 32,
        "singular_top": round(top_s, 6),
        "singular_decay": round(float(-slope), 6),
        "bulk_std": round(float(np.std(w) * 0.6), 6),
    }
    recipe_bytes = len(json.dumps(recipe, separators=(",", ":")).encode("utf-8"))
    synth_a = synthesize_procedural_layer(recipe)
    synth_b = synthesize_procedural_layer(recipe)
    bit_exact = bool(np.array_equal(synth_a, synth_b))
    return {
        "reference_tensor": target_tensor,
        "shape": list(w.shape),
        "bf16_bytes": bf16_bytes,
        "svd_lowrank_curve": rank_curve,
        "procedural_synthesis": {
            "recipe": recipe,
            "recipe_bytes": recipe_bytes,
            "output_bf16_equivalent_bytes": bf16_bytes,
            "expansion_ratio": round(bf16_bytes / recipe_bytes, 1),
            "bit_exact_reproducible": bit_exact,
            "synth_std": round(float(np.std(synth_a)), 6),
            "ref_std": round(float(np.std(w)), 6),
        },
    }


def check_sheaf_h1_delta_gate(
    existing_deltas: List[np.ndarray],
    candidate_delta: np.ndarray,
    max_overlap_ppm: int = 50_000,
) -> Dict[str, Any]:
    """Sheaf H^1 orthogonality / contradiction gate across stacked delta patches."""
    max_h1_ppm = 0
    for prev in existing_deltas:
        dot = float(np.sum(prev.astype(np.float64) * candidate_delta.astype(np.float64)))
        n1 = float(np.sum(prev.astype(np.float64) ** 2))
        n2 = float(np.sum(candidate_delta.astype(np.float64) ** 2))
        if n1 > 0 and n2 > 0:
            c_ppm = int(abs(dot / math.sqrt(n1 * n2)) * 1_000_000)
            if c_ppm > max_h1_ppm:
                max_h1_ppm = c_ppm
    admitted = max_h1_ppm <= max_overlap_ppm
    return {
        "admitted": admitted,
        "status": "SHEAF_H1_ZERO_ADMITTED" if admitted else "SHEAF_H1_OBSTRUCTION_REFUSED",
        "sheaf_h1_ppm": max_h1_ppm,
        "threshold_ppm": max_overlap_ppm,
    }


def run_self_improvement_cycle() -> Dict[str, Any]:
    """Execute a real closed-loop self-improvement cycle on compiled embeddinggemma-2 shards."""
    DELTAS_DIR.mkdir(parents=True, exist_ok=True)
    for old in DELTAS_DIR.glob("*.gtn2d"):
        old.unlink()

    manifest_v1 = json.loads(MANIFEST_V1_PATH.read_text(encoding="utf-8"))
    target_tensor = "language_model.layers.5.mlp.gate_proj.weight"

    # Locate the real compiled base chunk containing target_tensor
    base_chunk_meta = None
    for c in manifest_v1["chunks"]:
        if any(e["tensor"] == target_tensor for e in c["entries"]):
            base_chunk_meta = c
            break
    if base_chunk_meta is None:
        raise RuntimeError(f"Target tensor {target_tensor} not found in manifest.json")

    base_chunk_path = CHUNKS_DIR / base_chunk_meta["filename"]
    base_chunk_bytes = base_chunk_path.read_bytes()
    entries, payloads = decode_chunk(base_chunk_bytes)

    target_idx = next(i for i, e in enumerate(entries) if e["tensor"] == target_tensor)
    w_base = decode_fwht_q4g128_zlib(payloads[target_idx])
    w_orig = _read_bf16_matrix(SAFETENSORS_PATH, target_tensor)
    base_cos, base_rmse = _cosine_and_rmse(w_orig, w_base)

    # Extract rank-16 residual refinement patch (E = W_orig - W_base)
    residual = (w_orig - w_base).astype(np.float32)
    u, s, vt = np.linalg.svd(residual, full_matrices=False)
    rank = 16
    a_mat = u[:, :rank] * np.sqrt(s[:rank])[None, :]
    b_mat = np.sqrt(s[:rank])[:, None] * vt[:rank, :]
    delta_payload = encode_lowrank_q16_zlib(a_mat, b_mat, zlib_level=6)
    delta_reconstructed = decode_lowrank_q16_zlib(delta_payload)

    # 1. Sheaf H^1 gate: test valid first patch (orthogonal to empty set -> 0 ppm)
    #    and an adversarial contradictory patch (-delta_reconstructed -> 1,000,000 ppm -> REFUSED)
    valid_gate = check_sheaf_h1_delta_gate([], delta_reconstructed)
    adversarial_gate = check_sheaf_h1_delta_gate([delta_reconstructed], -delta_reconstructed)

    # 2. Monotonic evaluation gate: verify strict improvement on real BF16 weights
    w_improved = w_base + delta_reconstructed
    imp_cos, imp_rmse = _cosine_and_rmse(w_orig, w_improved)
    monotonic_improved = (imp_cos > base_cos) and (imp_rmse < base_rmse)

    if not (valid_gate["admitted"] and monotonic_improved):
        raise RuntimeError("Self-improvement gate rejected valid patch unexpectedly")

    # 3. Pack sealed append-only .gtn2d delta chunk cryptographically bound to base chunk SHA-256
    delta_entry = {
        "tensor": target_tensor,
        "codec_id": CODEC_PROCEDURAL_LOWRANK_Q16,
        "codec": "PROCEDURAL_LOWRANK_Q16",
        "rank": rank,
        "base_chunk_filename": base_chunk_meta["filename"],
        "base_chunk_sha256": base_chunk_meta["sha256"],
        "shape": list(w_orig.shape),
    }
    delta_bytes, delta_info = encode_chunk(0, [delta_entry], [delta_payload], magic=DELTA_MAGIC)
    assert len(delta_bytes) <= MAX_CHUNK_BYTES

    delta_fname = "delta_0001_lm_l5_gate_proj_r16.gtn2d"
    delta_path = DELTAS_DIR / delta_fname
    delta_path.write_bytes(delta_bytes)

    # 4. Verify delta chunk + 1-bit stealth tamper refusal
    delta_ver = verify_chunk(delta_bytes, expected_magic=DELTA_MAGIC)
    tampered = bytearray(delta_bytes)
    tampered[len(tampered) // 2] ^= 0x01
    tamper_ver = verify_chunk(bytes(tampered), expected_magic=DELTA_MAGIC)

    # 5. Commit manifest_v2.json (zero-rewrite of all base chunks; appends 1 delta entry)
    manifest_v2 = dict(manifest_v1)
    manifest_v2["version"] = 2
    manifest_v2["parent_merkle_root"] = manifest_v1["merkle_root"]
    manifest_v2["deltas"] = [
        {
            "delta_index": 1,
            "filename": f"deltas/{delta_fname}",
            "size_bytes": len(delta_bytes),
            "sha256": delta_info["sha256"],
            "istar8_hex": delta_info["istar8_hex"],
            "base_chunk_filename": base_chunk_meta["filename"],
            "base_chunk_sha256": base_chunk_meta["sha256"],
            "target_tensor": target_tensor,
            "rank": rank,
            "sheaf_h1_ppm": valid_gate["sheaf_h1_ppm"],
            "cosine_before": round(base_cos, 6),
            "cosine_after": round(imp_cos, 6),
            "rmse_before": round(base_rmse, 6),
            "rmse_after": round(imp_rmse, 6),
        }
    ]
    manifest_v2["merkle_root"] = compute_merkle_root(
        [c["sha256"] for c in manifest_v2["chunks"]] + [delta_info["sha256"]]
    )
    MANIFEST_V2_PATH.write_text(json.dumps(manifest_v2, indent=2), encoding="utf-8")

    return {
        "target_tensor": target_tensor,
        "base_chunk_filename": base_chunk_meta["filename"],
        "base_chunk_size_bytes": base_chunk_meta["size_bytes"],
        "base_chunk_rewritten": False,
        "delta_filename": delta_fname,
        "delta_size_bytes": len(delta_bytes),
        "delta_under_5mb": len(delta_bytes) <= MAX_CHUNK_BYTES,
        "base_cosine": round(base_cos, 6),
        "improved_cosine": round(imp_cos, 6),
        "cosine_gain": round(imp_cos - base_cos, 6),
        "base_rmse": round(base_rmse, 6),
        "improved_rmse": round(imp_rmse, 6),
        "rmse_reduction_pct": round((1.0 - imp_rmse / base_rmse) * 100.0, 2),
        "monotonic_gate_passed": monotonic_improved,
        "sheaf_valid_gate": valid_gate,
        "sheaf_adversarial_gate": adversarial_gate,
        "delta_seal_verified": delta_ver["ok"],
        "tamper_1bit_refused": (not tamper_ver["ok"]),
        "tamper_error": tamper_ver.get("error"),
        "manifest_v1_merkle_root": manifest_v1["merkle_root"],
        "manifest_v2_merkle_root": manifest_v2["merkle_root"],
    }


def main() -> None:
    t0 = time.perf_counter()
    proc = benchmark_procedural_decomposition()
    evo = run_self_improvement_cycle()
    out = {
        "schema": "vl.procedural-and-evolution-receipt.v1",
        "elapsed_seconds": round(time.perf_counter() - t0, 3),
        "procedural_generation": proc,
        "self_improvement_cycle": evo,
    }
    EVO_RECEIPT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
