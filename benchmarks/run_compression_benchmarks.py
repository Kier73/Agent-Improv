"""Reproducible size/runtime comparison for heuristic and standard codecs."""
from __future__ import annotations
import argparse, bz2, json, lzma, random, time, zlib
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from compression_heuristics.arithmetic import compress, decompress


def corpus(seed=20261228, smoke=False):
    rng = random.Random(seed)
    scale = 1 if smoke else 16
    text = b"the quick brown fox jumps over the lazy dog\n" * (256 * scale)
    source = ((b"def transform(value):\n    return (value * 17 + 3) % 251\n"
               b"# invariant-preserving transform\n") * (128 * scale))
    structured = json.dumps({
        "schema": "agent-improv/v1",
        "values": [((i * 31) ^ (i >> 2)) % 997 for i in range(1024 * scale)],
        "labels": ["observe", "compress", "predict", "adapt"] * (128 * scale),
    }, separators=(",", ":")).encode()
    random_bytes = bytes(rng.randrange(256) for _ in range(4096 * scale))
    regime = (b"A" * (2048 * scale) + bytes(rng.randrange(256) for _ in range(2048 * scale))
              + b"BCDE" * (1024 * scale))
    return {"text": text, "source_code": source, "json": structured,
            "random": random_bytes, "regime_switching": regime}


def run(smoke=False):
    rows = []
    for name, payload in corpus(smoke=smoke).items():
        codecs = {
            "heuristic_arithmetic": compress,
            "zlib_9": lambda b: zlib.compress(b, 9),
            "bz2_9": lambda b: bz2.compress(b, compresslevel=9),
            "lzma_6": lambda b: lzma.compress(b, preset=6),
        }
        for codec, fn in codecs.items():
            start = time.perf_counter()
            encoded = fn(payload)
            elapsed = time.perf_counter() - start
            if codec == "heuristic_arithmetic" and decompress(encoded) != payload:
                raise AssertionError(f"round-trip failed on {name}")
            rows.append({
                "corpus": name, "codec": codec, "input_bytes": len(payload),
                "encoded_bytes": len(encoded),
                "bits_per_byte": 8 * len(encoded) / max(1, len(payload)),
                "ratio": len(encoded) / max(1, len(payload)),
                "encode_seconds": elapsed,
            })
    return {"schema": "agent-improv/compression-benchmark-v1",
            "seed": 20261228, "smoke": smoke, "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = run(smoke=args.smoke)
    if args.json:
        print(json.dumps(result, sort_keys=True))
    else:
        for row in result["rows"]:
            print("{corpus:16} {codec:24} {input_bytes:8d} -> {encoded_bytes:8d} bytes "
                  "({bits_per_byte:.3f} bpb, {encode_seconds:.4f}s)".format(**row))
