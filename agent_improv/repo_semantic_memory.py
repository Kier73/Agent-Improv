"""Digest-verified CPU semantic memory for the 28-peer repository evidence corpus."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import numpy as np

EXPECTED_SCHEMA = "agent-improv.repo-semantic-index.v2"
EXPECTED_EXCHANGE_SCHEMA = "kier73.repository-exchange/0.3"
EXPECTED_PEER_COUNT = 28
EXPECTED_DIRECTED_EXCHANGES = 756
REQUIRED_EXTERNAL_PEERS = {
    "Kier73/math": ("mathematical_research_corpus", "openai/math", "Apache-2.0"),
    "Kier73/formal-math": ("formalized_mathematics", "anthropics/formal-math", "Apache-2.0"),
    "Kier73/formal-papers": ("formalized_papers_and_shared_library", "google-deepmind/formal-papers", "Apache-2.0"),
    "Kier73/rea": ("software_reverse_engineering_capability", "morluto/rea", "MIT"),
}
REQUIRED_RECORD_FIELDS = (
    "document_id",
    "repository",
    "repository_role",
    "upstream_repository",
    "observation_digest",
    "source_path",
    "kind",
    "evidence_class",
    "evidence_status",
    "interpretation_status",
    "content_sha256",
)


def _is_sha256(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 64:
        return False
    try:
        int(value, 16)
    except ValueError:
        return False
    return True


class RepoSemanticMemory:
    """An immutable cosine index with explicit source and candidate evidence classes."""

    def __init__(self, records: list[dict[str, Any]], vectors: np.ndarray, manifest: dict[str, Any]):
        if manifest.get("schema") != EXPECTED_SCHEMA:
            raise ValueError(f"unsupported semantic index schema: {manifest.get('schema')!r}")
        source = manifest.get("source")
        if not isinstance(source, dict):
            raise ValueError("semantic index omitted its source exchange receipt")
        if source.get("exchange_schema") != EXPECTED_EXCHANGE_SCHEMA:
            raise ValueError("semantic index source exchange schema mismatch")
        if source.get("peer_count") != EXPECTED_PEER_COUNT:
            raise ValueError("semantic index must bind exactly 28 peers")
        if source.get("directed_exchange_count") != EXPECTED_DIRECTED_EXCHANGES:
            raise ValueError("semantic index must bind exactly 756 directed messages")
        for field in ("summary_digest", "summary_sha256", "observations_sha256", "exchanges_sha256"):
            if not _is_sha256(source.get(field)):
                raise ValueError(f"semantic index source receipt omitted valid {field}")
        if not isinstance(source.get("claim_boundary"), str) or not source["claim_boundary"]:
            raise ValueError("semantic index omitted the exchange claim boundary")
        receipt_count = source.get("capability_receipt_count")
        if type(receipt_count) is not int or receipt_count < 0:
            raise ValueError("semantic index omitted a valid capability receipt count")
        if not _is_sha256(source.get("capability_receipts_sha256")):
            raise ValueError("semantic index omitted the capability receipt file digest")
        if not isinstance(source.get("capability_receipts_status"), str) or not source["capability_receipts_status"]:
            raise ValueError("semantic index omitted capability receipt status")
        relation_count = source.get("capability_receipt_relation_count")
        if type(relation_count) is not int or relation_count < 0:
            raise ValueError("semantic index omitted a valid capability receipt relation count")
        if not _is_sha256(source.get("capability_receipt_relations_sha256")):
            raise ValueError("semantic index omitted the capability receipt relation file digest")
        external_roles = source.get("external_peer_roles")
        if not isinstance(external_roles, dict):
            raise ValueError("semantic index omitted external peer role provenance")
        for repository, (expected_role, expected_upstream, expected_license) in REQUIRED_EXTERNAL_PEERS.items():
            item = external_roles.get(repository)
            if not isinstance(item, dict):
                raise ValueError(f"semantic index external peer provenance missing for {repository}")
            if item.get("repository_role") != expected_role:
                raise ValueError(f"semantic index external peer role mismatch for {repository}")
            if item.get("upstream_repository") != expected_upstream:
                raise ValueError(f"semantic index external peer upstream mismatch for {repository}")
            if item.get("license_spdx_id") != expected_license or item.get("is_fork") is not True:
                raise ValueError(f"semantic index external peer license/fork provenance mismatch for {repository}")

        if vectors.ndim != 2 or vectors.shape[0] != len(records):
            raise ValueError("semantic index record/vector cardinality mismatch")
        if vectors.shape[1] != int(manifest.get("embedding_dimensions", 0)):
            raise ValueError("semantic index embedding dimension mismatch")
        if manifest.get("document_count") != len(records):
            raise ValueError("semantic index document_count does not match records")
        document_ids = [record.get("document_id") for record in records]
        if any(not isinstance(document_id, str) or not document_id for document_id in document_ids):
            raise ValueError("semantic index contains an invalid document identifier")
        if len(set(document_ids)) != len(document_ids):
            raise ValueError("semantic index contains duplicate document identifiers")
        for record in records:
            missing = [field for field in REQUIRED_RECORD_FIELDS if field not in record]
            if missing:
                raise ValueError(f"semantic index record omitted provenance fields: {', '.join(missing)}")
            if not isinstance(record["repository_role"], str) or not record["repository_role"]:
                raise ValueError("semantic index record has an empty repository_role")
            if not isinstance(record["upstream_repository"], str) or not record["upstream_repository"]:
                raise ValueError("semantic index record has an empty upstream_repository")
            if not _is_sha256(record["observation_digest"]) or not _is_sha256(record["content_sha256"]):
                raise ValueError("semantic index record contains an invalid source digest")
            if not isinstance(record["evidence_class"], str) or not isinstance(record["evidence_status"], str):
                raise ValueError("semantic index record omitted its evidence classification")
            if record["repository"] in external_roles:
                expected_peer = external_roles[record["repository"]]
                for field, record_field in (
                    ("repository_role", "repository_role"),
                    ("upstream_repository", "upstream_repository"),
                    ("license_spdx_id", "license_spdx_id"),
                    ("is_fork", "is_fork"),
                ):
                    if record.get(record_field) != expected_peer.get(field):
                        raise ValueError(f"semantic index record external provenance mismatch for {record['repository']}")
            for digest_field in (
                "source_artifact_digest", "source_artifact_content_sha256",
                "exchange_digest", "relation_digest", "recipient_observation_digest",
                "source_claim_digest", "target_claim_digest", "capability_receipts_file_sha256",
            ):
                if record.get(digest_field) is not None and not _is_sha256(record[digest_field]):
                    raise ValueError(f"semantic index record contains invalid {digest_field}")
            recipient_repository = record.get("recipient_repository")
            if recipient_repository in external_roles:
                expected_recipient = external_roles[recipient_repository]
                if record.get("recipient_role") != expected_recipient.get("repository_role"):
                    raise ValueError(f"semantic index recipient role mismatch for {recipient_repository}")
                if record.get("recipient_upstream_repository") != expected_recipient.get("upstream_repository"):
                    raise ValueError(f"semantic index recipient upstream mismatch for {recipient_repository}")
                if record.get("recipient_license_spdx_id") != expected_recipient.get("license_spdx_id"):
                    raise ValueError(f"semantic index recipient license mismatch for {recipient_repository}")
            if record["kind"] == "exchange_candidate" and record["evidence_status"] != "lexical_candidate_only":
                raise ValueError("exchange candidate was promoted beyond lexical_candidate_only")
            if record["evidence_class"] in {
                "lexical_candidate", "structural_candidate", "contract_candidate",
                "capability_handoff_candidate", "capability_receipt_relation",
            } and not record.get("exchange_digest"):
                raise ValueError("candidate record omitted its exchange digest")
            if record["evidence_class"] == "verified_capability_receipt":
                if record.get("kind") != "capability_receipt":
                    raise ValueError("verified capability receipt has an unexpected document kind")
                if record.get("interpretation_status") != "content_addressed_receipt_verified_runner_unattested":
                    raise ValueError("capability receipt was promoted beyond its trust boundary")
                for field in (
                    "capability_receipt_sha256", "capability_receipt_asset_sha256",
                    "capability_manifest_asset_sha256", "capability_receipts_file_sha256",
                ):
                    if not _is_sha256(record.get(field)):
                        raise ValueError(f"capability receipt record omitted valid {field}")
                if not isinstance(record.get("producer_commit"), str) or len(record["producer_commit"]) != 40:
                    raise ValueError("capability receipt record omitted its pinned producer commit")
                if not isinstance(record.get("capability_release_url"), str) or not record[
                    "capability_release_url"
                ].startswith("https://github.com/Kier73/Intelligent-Emulation/releases/tag/"):
                    raise ValueError("capability receipt record omitted its release URL")
            if record["evidence_class"] == "capability_receipt_relation":
                if record.get("kind") != "capability_receipt_relation":
                    raise ValueError("capability receipt relation has an unexpected document kind")
                allowed_statuses = {
                    "receipt_identity_matches_candidate_runner_unattested",
                    "historical_receipt_context_candidate_not_revision_or_operation_equivalent",
                }
                status = record.get("interpretation_status")
                if status not in allowed_statuses or record.get("evidence_status") != status:
                    raise ValueError("capability receipt relation was promoted beyond its identity boundary")
                for field in (
                    "relation_digest", "handoff_candidate_digest", "capability_receipt_sha256",
                    "capability_receipt_relations_file_sha256", "exchange_digest",
                ):
                    if not _is_sha256(record.get(field)):
                        raise ValueError(f"capability receipt relation omitted valid {field}")
                for field in ("producer_commit", "candidate_pinned_ref"):
                    value = record.get(field)
                    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{40}", value) is None:
                        raise ValueError(f"capability receipt relation {field} is not a pinned revision")
                receipt_operation = record.get("receipt_consumer_operation")
                candidate_operation = record.get("candidate_target_operation")
                if not isinstance(receipt_operation, str) or not receipt_operation:
                    raise ValueError("capability receipt relation omitted its receipt consumer operation")
                if not isinstance(candidate_operation, str) or not candidate_operation:
                    raise ValueError("capability receipt relation omitted its candidate target operation")
                if record.get("producer_commit_matches_candidate_pin") is not (
                    record["producer_commit"] == record["candidate_pinned_ref"]
                ):
                    raise ValueError("capability receipt relation producer revision comparison is inconsistent")
                if record.get("consumer_operation_matches_candidate") is not (
                    receipt_operation == candidate_operation
                ):
                    raise ValueError("capability receipt relation operation comparison is inconsistent")
                exact = record["producer_commit"] == record["candidate_pinned_ref"] and receipt_operation == candidate_operation
                expected_status = (
                    "receipt_identity_matches_candidate_runner_unattested"
                    if exact else
                    "historical_receipt_context_candidate_not_revision_or_operation_equivalent"
                )
                if status != expected_status:
                    raise ValueError("capability receipt relation status disagrees with its identity comparisons")
                tag = record.get("capability_release_tag")
                if not isinstance(tag, str) or re.fullmatch(r"temp-anf-capability-[0-9a-f]{24}", tag) is None:
                    raise ValueError("capability receipt relation release tag is invalid")
                expected_url = f"https://github.com/Kier73/Intelligent-Emulation/releases/tag/{tag}"
                if record.get("capability_release_url") != expected_url:
                    raise ValueError("capability receipt relation release URL is invalid")
                if record.get("receipt_heldout_passed") is not True or record.get("receipt_independent_execution") is not True:
                    raise ValueError("capability receipt relation omitted successful declared checks")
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
            if receipt.get("schema") != "agent-improv.repo-semantic-index-build.v2":
                raise ValueError("unsupported semantic index build receipt schema")
            manifest_digest = hashlib.sha256(manifest_bytes).hexdigest()
            if receipt.get("manifest_sha256") != manifest_digest:
                raise ValueError("semantic index manifest digest mismatch")
            if receipt.get("vectors_sha256") != manifest.get("vectors_sha256"):
                raise ValueError("semantic index receipt/vector digest disagreement")
            if receipt.get("source") != manifest.get("source"):
                raise ValueError("semantic index source receipt disagreement")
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

    def search(
        self,
        query_embedding: Any,
        *,
        top_k: int = 5,
        evidence_classes: list[str] | None = None,
        kinds: list[str] | None = None,
    ) -> list[dict[str, Any]]:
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
        allowed_classes = set(evidence_classes) if evidence_classes is not None else None
        allowed_kinds = set(kinds) if kinds is not None else None
        eligible = [
            index for index, record in enumerate(self.records)
            if (allowed_classes is None or record["evidence_class"] in allowed_classes)
            and (allowed_kinds is None or record["kind"] in allowed_kinds)
        ]
        if not eligible:
            return []
        scores = self.vectors[eligible] @ query
        order = np.argsort(-scores, kind="stable")[: min(top_k, len(eligible))]
        return [
            {**self.records[eligible[int(index)]], "cosine_similarity": float(scores[int(index)])}
            for index in order
        ]
