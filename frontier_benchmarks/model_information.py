"""Canonical, source-pinned model-information envelope for GTN ingestion.

This describes observed model information; it does not download or execute it.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any, Mapping

SCHEMA_VERSION = "gtn.model-information/1"
ARTIFACT_KINDS = frozenset({
    "model_card", "config", "tokenizer", "tensor_index", "tensor_header",
    "tensor_range", "graph", "recipe", "evaluation", "unknown",
})
SCOPES = frozenset({
    "complete_object", "verified_range", "metadata_only",
    "partial_capture", "synthetic_fixture",
})
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REVISION = re.compile(r"^[0-9a-f]{40,64}$")


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


@dataclass(frozen=True)
class ModelInformationEnvelope:
    provider: str
    source_id: str
    source_uri: str
    revision: str
    artifact_kind: str
    logical_name: str
    encoding: str
    scope: str
    locator: Mapping[str, Any]
    byte_length: int
    content_sha256: str
    interpretation: Mapping[str, Any]
    evidence: Mapping[str, Any]
    cost: Mapping[str, int]
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        for name in ("provider", "source_id", "source_uri", "logical_name", "encoding"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError("unsupported model-information schema version")
        if not _REVISION.fullmatch(self.revision):
            raise ValueError("revision must be a full immutable 40-64 character hex commit")
        if self.artifact_kind not in ARTIFACT_KINDS:
            raise ValueError("unsupported artifact_kind")
        if self.scope not in SCOPES:
            raise ValueError("unsupported observation scope")
        if type(self.byte_length) is not int or self.byte_length < 0:
            raise ValueError("byte_length must be a non-negative integer")
        if not _SHA256.fullmatch(self.content_sha256):
            raise ValueError("content_sha256 must be a lowercase SHA-256 digest")
        for name in ("locator", "interpretation", "evidence", "cost"):
            value = getattr(self, name)
            if not isinstance(value, Mapping):
                raise ValueError(f"{name} must be a mapping")
        if any(not isinstance(k, str) for k in self.locator):
            raise ValueError("locator keys must be strings")
        if any(not isinstance(k, str) or type(v) is not int or v < 0
               for k, v in self.cost.items()):
            raise ValueError("cost entries must be named non-negative integers")
        # Require enough evidence to distinguish verified remote reads from claims.
        if self.scope == "verified_range":
            required = {"http_status", "range", "revision_verified"}
            if not required.issubset(self.evidence):
                raise ValueError("verified_range requires status, range, and revision evidence")
            if self.evidence["http_status"] != 206:
                raise ValueError("verified_range requires HTTP 206 evidence")
            if self.evidence["revision_verified"] is not True:
                raise ValueError("verified_range requires verified source revision")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source": {
                "provider": self.provider,
                "source_id": self.source_id,
                "uri": self.source_uri,
                "revision": self.revision,
            },
            "artifact": {
                "kind": self.artifact_kind,
                "logical_name": self.logical_name,
                "encoding": self.encoding,
            },
            "scope": self.scope,
            "locator": dict(self.locator),
            "content": {
                "byte_length": self.byte_length,
                "sha256": self.content_sha256,
            },
            "interpretation": dict(self.interpretation),
            "evidence": dict(self.evidence),
            "cost": dict(self.cost),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ModelInformationEnvelope":
        if not isinstance(value, Mapping):
            raise ValueError("model-information envelope must be a mapping")
        try:
            source = value["source"]
            artifact = value["artifact"]
            content = value["content"]
            return cls(
                provider=source["provider"],
                source_id=source["source_id"],
                source_uri=source["uri"],
                revision=source["revision"],
                artifact_kind=artifact["kind"],
                logical_name=artifact["logical_name"],
                encoding=artifact["encoding"],
                scope=value["scope"],
                locator=value["locator"],
                byte_length=content["byte_length"],
                content_sha256=content["sha256"],
                interpretation=value["interpretation"],
                evidence=value["evidence"],
                cost=value["cost"],
                schema_version=value["schema_version"],
            )
        except (KeyError, TypeError) as exc:
            raise ValueError("model-information envelope is missing a required field") from exc

    def canonical_bytes(self) -> bytes:
        return _canonical(self.to_dict())

    def envelope_sha256(self) -> str:
        return hashlib.sha256(self.canonical_bytes()).hexdigest()
