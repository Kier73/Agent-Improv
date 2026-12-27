"""Digest-verified CPU semantic memory for the connected repository evidence corpus."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np


class RepoSemanticMemory:
    """A compact immutable cosine index over provenance-bound text embeddings."""

    def __init__(self, records: list[dict[str, Any]], vectors: np.ndarray, manifest: dict[str, Any]):
        if vectors.ndim != 2 or vectors.shape[0] != len(records):
            raise ValueError("semantic index record/vector cardinality mismatch")
        if vectors.shape[1] != int(manifest.get("embedding_dimensions", 0)):
            raise ValueError("semantic index embedding dimension mismatch")
        document_ids = [record.get("document_id") for record in records]
        if any(not isinstance(document_id, str) or not document_id for document_id in document_ids):
            raise ValueError("semantic index contains an invalid document identifier")
        if len(set(document_ids)) != len(document_ids):
            raise ValueError("semantic index contains duplicate document identifiers")
        if not np.isfinite(vectors).all():
            raise ValueError("semantic index contains non-finite values")
        norms = np.linalg.norm(vectors, axis=1)
        if not np.allclose(norms, 1.0, atol=2e-4, rtol=2e-4):
            raise ValueError("semantic index vectors must be L2 normalized")
        self.records = records
        self.vectors = vectors.astype(np.float32, copy=False)
        self.manifest = manifest

    @classmethod
    def load(cls, index_dir: str | Path) -> "RepoSemanticMemory":
        root = Path(index_dir)
        manifest_path = root / "manifest.json"
        manifest_bytes = manifest_path.read_bytes()
        manifest = json.loads(manifest_bytes)
        receipt_path = root / "build-receipt.json"
        if receipt_path.exists():
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            manifest_digest = hashlib.sha256(manifest_bytes).hexdigest()
            if receipt.get("manifest_sha256") != manifest_digest:
                raise ValueError("semantic index manifest digest mismatch")
            if receipt.get("vectors_sha256") != manifest.get("vectors_sha256"):
                raise ValueError("semantic index receipt/vector digest disagreement")
        vectors_path = root / manifest["vectors_file"]
        vector_bytes = vectors_path.read_bytes()
        actual_digest = hashlib.sha256(vector_bytes).hexdigest()
        if actual_digest != manifest["vectors_sha256"]:
            raise ValueError("semantic index vector digest mismatch")
        records = manifest["records"]
        dimensions = int(manifest["embedding_dimensions"])
        expected_bytes = len(records) * dimensions * 4
        if len(vector_bytes) != expected_bytes:
            raise ValueError("semantic index vector file has an unexpected byte length")
        vectors = np.frombuffer(vector_bytes, dtype="<f4").reshape(len(records), dimensions)
        return cls(records, vectors, manifest)

    def search(self, query_embedding: Any, *, top_k: int = 5) -> list[dict[str, Any]]:
        if not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k must be a positive integer")
        query = np.asarray(query_embedding, dtype=np.float32).reshape(-1)
        if query.shape[0] != self.vectors.shape[1]:
            raise ValueError("query embedding dimension mismatch")
        if not np.isfinite(query).all():
            raise ValueError("query embedding contains non-finite values")
        norm = float(np.linalg.norm(query))
        if norm <= 1e-12:
            raise ValueError("query embedding has zero norm")
        query = query / norm
        scores = self.vectors @ query
        limit = min(top_k, len(self.records))
        indices = np.argsort(-scores, kind="stable")[:limit]
        return [
            {**self.records[int(index)], "cosine_similarity": float(scores[int(index)])}
            for index in indices
        ]
