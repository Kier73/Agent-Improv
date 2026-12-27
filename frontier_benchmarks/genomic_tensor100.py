"""A compact genomic-tensor container and profile-neutral interpreter prototype.

The 100-byte format is deliberately split into:
  4 bytes  container header
 32 bytes  vDNA-style quad-codon instruction strand (32 8-bit codons)
 64 bytes  signed-int8 8x8 tensor locus

This is a learned-artifact experiment, not a complete model or a secure sandbox.
Interpreter code, feature extraction, input buffers and runtime are outside the
100-byte payload and must be measured separately.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

MAGIC = b"GTN1"
HEADER_BYTES = 4
STRAND_BYTES = 32
TENSOR_BYTES = 64
MODEL_BYTES = HEADER_BYTES + STRAND_BYTES + TENSOR_BYTES
BASES = "ACGT"


def encode_bases(values: Iterable[int]) -> bytes:
    """Pack four 2-bit bases per byte, most-significant base first."""
    bases = tuple(int(v) for v in values)
    if len(bases) % 4:
        raise ValueError("base count must be divisible by four")
    if any(v < 0 or v > 3 for v in bases):
        raise ValueError("base values must be in [0, 3]")
    out = bytearray()
    for i in range(0, len(bases), 4):
        a, b, c, d = bases[i:i + 4]
        out.append((a << 6) | (b << 4) | (c << 2) | d)
    return bytes(out)


def decode_bases(blob: bytes) -> tuple[int, ...]:
    return tuple(v for byte in blob for v in
                 ((byte >> 6) & 3, (byte >> 4) & 3,
                  (byte >> 2) & 3, byte & 3))


@dataclass(frozen=True)
class GenomeTensor:
    strand: bytes
    tensor: bytes

    def __post_init__(self) -> None:
        if len(self.strand) != STRAND_BYTES:
            raise ValueError("strand must contain exactly 32 bytes")
        if len(self.tensor) != TENSOR_BYTES:
            raise ValueError("tensor locus must contain exactly 64 bytes")

    def to_bytes(self) -> bytes:
        blob = MAGIC + self.strand + self.tensor
        if len(blob) != MODEL_BYTES:
            raise AssertionError("genomic tensor must serialize to exactly 100 bytes")
        return blob

    @classmethod
    def from_bytes(cls, blob: bytes) -> "GenomeTensor":
        if len(blob) != MODEL_BYTES or blob[:4] != MAGIC:
            raise ValueError("invalid GTN1 artifact")
        return cls(blob[4:36], blob[36:100])

    @property
    def bases(self) -> tuple[int, ...]:
        return decode_bases(self.strand)

    @property
    def tensor_values(self) -> tuple[int, ...]:
        return tuple(v if v < 128 else v - 256 for v in self.tensor)


def fit_linear_classifier(
    samples: Iterable[tuple[Iterable[int], int]],
    *,
    epochs: int = 12,
    seed_rows: bytes | None = None,
) -> GenomeTensor:
    """Fit the first four tensor rows with a deterministic multiclass perceptron.

    The instruction strand is a fixed four-DOT program; only the 8x8 int8
    tensor is learned. Samples are (eight signed-int8 lanes, class 0..3).
    This isolates tensor learning from program synthesis.
    """
    if type(epochs) is not int or epochs < 1:
        raise ValueError("epochs must be a positive integer")
    materialized = [(tuple(int(v) for v in x), int(y)) for x, y in samples]
    if not materialized:
        raise ValueError("at least one training sample is required")
    for x, y in materialized:
        if len(x) != 8 or any(v < -128 or v > 127 for v in x):
            raise ValueError("each sample must contain eight signed-int8 lanes")
        if y not in range(4):
            raise ValueError("class labels must be in [0, 3]")
    weights = [[0 for _ in range(8)] for _ in range(8)]
    if seed_rows is not None:
        if len(seed_rows) != 64:
            raise ValueError("seed_rows must contain exactly 64 bytes")
        weights = [
            [v if v < 128 else v - 256 for v in seed_rows[i:i + 8]]
            for i in range(0, 64, 8)
        ]
    # Stable order is intentional: replaying training produces identical bytes.
    for _ in range(epochs):
        for x, truth in materialized:
            scores = [sum(w * v for w, v in zip(weights[k], x)) for k in range(4)]
            predicted = max(range(4), key=lambda k: (scores[k], -k))
            if predicted != truth:
                for j, value in enumerate(x):
                    weights[truth][j] = max(-127, min(127, weights[truth][j] + value))
                    weights[predicted][j] = max(-127, min(127, weights[predicted][j] - value))
    tensor = bytes((v & 0xFF) for row in weights for v in row)
    # Four DOT instructions route one learned row to each class accumulator.
    strand = bytes([0x01] * 4 + [0x00] * 28)
    return GenomeTensor(strand, tensor)


def fit_retrieval_policy(
    samples: Iterable[tuple[Iterable[Iterable[int]], int]],
    *,
    epochs: int = 8,
    slot: int = 0,
    base_genome: GenomeTensor | None = None,
) -> GenomeTensor:
    """Learn a shared ranking vector from four-candidate observation episodes.

    The genome uses the 0x07 SCORE_CANDIDATES instruction. One learned 8-lane
    vector scores each of four candidate summaries. Pairwise perceptron updates
    compare the true target against the highest-ranked incorrect candidate.
    """
    if type(epochs) is not int or epochs < 1:
        raise ValueError("epochs must be a positive integer")
    if type(slot) is not int or slot not in range(8):
        raise ValueError("policy slot must be in [0, 7]")
    if base_genome is not None and (
        base_genome.strand[0] != 0x07 or any(op != 0x00 for op in base_genome.strand[1:])
    ):
        raise ValueError("base genome must contain the SCORE_CANDIDATES program")
    episodes = []
    for candidates, target in samples:
        rows = tuple(tuple(int(v) for v in row) for row in candidates)
        target = int(target)
        if len(rows) != 4 or any(len(row) != 8 for row in rows):
            raise ValueError("each episode must contain four eight-lane candidates")
        if any(v < -128 or v > 127 for row in rows for v in row):
            raise ValueError("candidate features must be signed int8")
        if target not in range(4):
            raise ValueError("target index must be in [0, 3]")
        episodes.append((rows, target))
    if not episodes:
        raise ValueError("at least one training episode is required")

    weights = [0] * 8
    for _ in range(epochs):
        for candidates, truth in episodes:
            scores = [sum(w * v for w, v in zip(weights, row)) for row in candidates]
            predicted = max(range(4), key=lambda i: (scores[i], -i))
            if predicted != truth:
                for lane in range(8):
                    delta = candidates[truth][lane] - candidates[predicted][lane]
                    weights[lane] = max(-127, min(127, weights[lane] + delta))
    matrix = [
        list(base_genome.tensor_values[i:i + 8]) if base_genome is not None else [0] * 8
        for i in range(0, 64, 8)
    ]
    matrix[slot] = weights
    tensor = bytes(value & 0xFF for row in matrix for value in row)
    strand = bytes([0x07] + [0x00] * 31)
    return GenomeTensor(strand, tensor)


def rank_candidates(
    genome: GenomeTensor,
    candidates: Iterable[Iterable[int]],
    *,
    slot: int = 0,
) -> tuple[int, ...]:
    """Rank four candidate summaries using the genome's shared learned locus."""
    if type(slot) is not int or slot not in range(8):
        raise ValueError("policy slot must be in [0, 7]")
    rows = tuple(tuple(int(v) for v in row) for row in candidates)
    if len(rows) != 4 or any(len(row) != 8 for row in rows):
        raise ValueError("exactly four candidates with eight lanes are required")
    if any(v < -128 or v > 127 for row in rows for v in row):
        raise ValueError("candidate features must be signed int8")
    if genome.strand[0] != 0x07 or any(op != 0x00 for op in genome.strand[1:]):
        raise ValueError("genome does not contain the SCORE_CANDIDATES program")
    weights = genome.tensor_values[slot * 8:(slot + 1) * 8]
    scores = [sum(w * v for w, v in zip(weights, row)) for row in rows]
    return tuple(sorted(range(4), key=lambda i: (-scores[i], i)))


# A tiny deterministic reference ribosome. The same genome can be interpreted
# through distinct profiles; profiles change output contracts, not the bytes.
def execute(genome: GenomeTensor, inputs: Iterable[int], profile: str = "classifier"):
    x = tuple(int(v) for v in inputs)
    if len(x) != 8:
        raise ValueError("reference ribosome requires exactly eight input lanes")
    if any(v < -128 or v > 127 for v in x):
        raise ValueError("input lanes must be signed int8")
    weights = genome.tensor_values
    rows = [weights[i:i + 8] for i in range(0, 64, 8)]
    accumulator = [0, 0, 0, 0]
    pc = 0
    for opcode in genome.strand:
        if opcode == 0x00:       # NOP
            continue
        if opcode == 0x01:       # DOT current tensor row with input
            row = rows[pc % 8]
            accumulator[pc % 4] += sum(a * b for a, b in zip(row, x))
        elif opcode == 0x02:     # SUM input
            accumulator[pc % 4] += sum(x)
        elif opcode == 0x03:     # MAX input
            accumulator[pc % 4] += max(x)
        elif opcode == 0x04:     # MIN input
            accumulator[pc % 4] += min(x)
        elif opcode == 0x05:     # NEGATE selected lane accumulator
            accumulator[pc % 4] = -accumulator[pc % 4]
        elif opcode == 0x06:     # ABS selected lane accumulator
            accumulator[pc % 4] = abs(accumulator[pc % 4])
        else:
            raise ValueError(f"unsupported codon opcode: 0x{opcode:02x}")
        pc += 1

    if profile == "classifier":
        return max(range(4), key=lambda i: (accumulator[i], -i))
    if profile == "sequence_transducer":
        return tuple(max(-128, min(127, value // 8)) for value in accumulator)
    if profile == "retrieval_policy":
        # Return a bounded, deterministic ordering of four candidate regions.
        return tuple(sorted(range(4), key=lambda i: (-accumulator[i], i)))
    if profile == "controller":
        # A compact signed action vector; actuator authority remains external.
        return tuple(max(-127, min(127, value // 64)) for value in accumulator)
    raise ValueError(f"unknown interpreter profile: {profile}")
