"""Protocol adapter for real FileVisor range sources.

Consumes FileVisor RemoteHTTPSource / LocalFileRangeSource through describe()
and read_range(start, length). It does not import or vendor FileVisor.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Callable, Iterable

from frontier_benchmarks.genomic_tensor100 import GenomeTensor, rank_candidates


@dataclass(frozen=True)
class FileVisorPolicyResult:
    found: bool
    source_id: str
    revision_id: str
    revision_strength: str
    order: tuple[int, ...]
    read_regions: tuple[int, ...]
    bytes_read: int
    request_count: int
    receipt_root: str
    checkpoint_digest: str


def _signed_lanes(data: bytes) -> tuple[int, ...]:
    return tuple(value if value < 128 else value - 256 for value in data)


def observe_filevisor_source(
    source,
    genome: GenomeTensor,
    *,
    metadata_offsets: Iterable[int],
    payload_offsets: Iterable[int],
    match_fn: Callable[[bytes, int], bool],
    read_budget: int = 2,
    metadata_width: int = 8,
    payload_width: int = 64,
    max_total_bytes: int = 1_048_576,
    require_strong_revision: bool = True,
    on_observation: Callable[[str, int, object, object], None] | None = None,
) -> FileVisorPolicyResult:
    """Rank four regions, then demand-read them under a pinned revision.

    match_fn receives only bytes actually read and the region index. The policy
    does not receive the hidden match label before the full-region read.
    """
    metadata_offsets = tuple(metadata_offsets)
    payload_offsets = tuple(payload_offsets)
    if len(metadata_offsets) != 4 or len(payload_offsets) != 4:
        raise ValueError("exactly four metadata and payload offsets are required")
    if type(read_budget) is not int or not 1 <= read_budget <= 4:
        raise ValueError("read_budget must be in [1, 4]")
    if type(metadata_width) is not int or metadata_width != 8:
        raise ValueError("metadata_width must be exactly eight bytes")
    if type(payload_width) is not int or payload_width < 1:
        raise ValueError("payload_width must be positive")
    if type(max_total_bytes) is not int or max_total_bytes < 1:
        raise ValueError("max_total_bytes must be positive")
    if not callable(match_fn):
        raise TypeError("match_fn must be callable")

    pinned = source.describe()
    if pinned.size is None:
        raise ValueError("FileVisor source must expose a known size")
    if require_strong_revision and pinned.revision_strength != "strong":
        raise ValueError("strong source revision required for resumable observation")

    bytes_read = 0
    requests_before = getattr(source, "request_count", 0)
    previous = bytes(32)
    metadata = []

    def read_exact(offset: int, length: int, kind: str, index: int):
        nonlocal bytes_read, previous
        if type(offset) is not int or offset < 0 or offset + length > pinned.size:
            raise ValueError("requested range is outside the pinned source")
        if bytes_read + length > max_total_bytes:
            raise ValueError("adapter cumulative byte budget exhausted")
        observation = source.read_range(offset, length)
        if observation.source_id != pinned.source_id:
            raise ValueError("FileVisor source identity changed during observation")
        if observation.revision_id != pinned.revision_id:
            raise ValueError("FileVisor source revision changed during observation")
        if len(observation.data) != length or observation.bytes_transferred != length:
            raise ValueError("FileVisor returned an incomplete range")
        if hashlib.sha256(observation.data).hexdigest() != observation.content_digest:
            raise ValueError("FileVisor range digest mismatch")
        bytes_read += length
        body = {
            "source_id": pinned.source_id,
            "revision_id": pinned.revision_id,
            "kind": kind,
            "index": index,
            "start": offset,
            "end": offset + length - 1,
            "content_digest": observation.content_digest,
            "bytes_transferred": observation.bytes_transferred,
        }
        encoded = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        previous = hashlib.sha256(previous + encoded).digest()
        if on_observation is not None:
            on_observation(kind, index, observation, pinned)
        return observation.data

    for i, offset in enumerate(metadata_offsets):
        metadata.append(_signed_lanes(read_exact(offset, metadata_width, "metadata", i)))

    order = rank_candidates(genome, metadata)
    read_regions = []
    found = False
    for index in order[:read_budget]:
        payload = read_exact(payload_offsets[index], payload_width, "payload", index)
        read_regions.append(index)
        if bool(match_fn(payload, index)):
            found = True
            break

    current = source.describe()
    if current.source_id != pinned.source_id or current.revision_id != pinned.revision_id:
        raise ValueError("FileVisor source changed before observation checkpoint")

    checkpoint = {
        "source_id": pinned.source_id,
        "revision_id": pinned.revision_id,
        "revision_strength": pinned.revision_strength,
        "order": list(order),
        "read_regions": read_regions,
        "found": found,
        "bytes_read": bytes_read,
        "receipt_root": previous.hex(),
    }
    checkpoint_digest = hashlib.sha256(
        json.dumps(checkpoint, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return FileVisorPolicyResult(
        found=found,
        source_id=pinned.source_id,
        revision_id=pinned.revision_id,
        revision_strength=pinned.revision_strength,
        order=tuple(order),
        read_regions=tuple(read_regions),
        bytes_read=bytes_read,
        request_count=getattr(source, "request_count", requests_before) - requests_before,
        receipt_root=previous.hex(),
        checkpoint_digest=checkpoint_digest,
    )


def adapt_to_structural_vision(observation, descriptor, *, task="interpret observed file region"):
    """Delegate to FileVisor's maintained Structural-Vision contract adapter."""
    try:
        from filevisor.integrations.structural_vision import build_bundle
    except ImportError as exc:
        raise RuntimeError("FileVisor and Structural-Vision packages are required") from exc
    return build_bundle(observation, descriptor, task=task)


def adapt_to_vl64(observation, descriptor, *, hint=""):
    """Delegate to FileVisor's maintained VL-64 byte-fabric bridge."""
    try:
        from filevisor.integrations.vl64 import build_ground
    except ImportError as exc:
        raise RuntimeError("FileVisor and VL-64 research packages are required") from exc
    return build_ground(observation, descriptor, hint=hint)
