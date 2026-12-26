"""Sharded Genomic Algebra v2 (<= 5 MB chunked, sealed, procedural, self-improving).

Translates full HuggingFace .safetensors checkpoints (including the 1.49 GB,
744.4M-parameter tri-modal embeddinggemma-2) into immutable, content-addressed,
<= 5 MB binary chunks suitable for standard Git repositories, with support for
procedural weight synthesis and append-only sealed delta self-improvement.
"""

from .codec import (
    CODEC_EXACT_Q16_ZLIB,
    CODEC_FWHT_Q4G128_ZLIB,
    CODEC_PROCEDURAL_LOWRANK_Q16,
    MAX_CHUNK_BYTES,
    decode_chunk,
    encode_chunk,
    verify_chunk,
)

__all__ = [
    "CODEC_EXACT_Q16_ZLIB",
    "CODEC_FWHT_Q4G128_ZLIB",
    "CODEC_PROCEDURAL_LOWRANK_Q16",
    "MAX_CHUNK_BYTES",
    "decode_chunk",
    "encode_chunk",
    "verify_chunk",
]
