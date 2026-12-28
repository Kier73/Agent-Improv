"""Build a CPU Gemma semantic index from the validated 28-peer exchange and typed source evidence."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
import sys
import time
from typing import Any

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_improv.repo_semantic_memory import RepoSemanticMemory
from gtn_activation_repair.gemma2_text_runner import (
    forward_embeddinggemma2_text,
    load_lm_weights_from_gtn2c,
    load_tokenizer,
    tokenize_batch,
)


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def as_list(value: Any) -> list:
    return value if isinstance(value, list) else []



EXPECTED_PEER_COUNT = 28
EXPECTED_EXCHANGE_COUNT = EXPECTED_PEER_COUNT * (EXPECTED_PEER_COUNT - 1)
EXCHANGE_SCHEMA = "kier73.repository-exchange/0.3"
EXPECTED_EXTERNAL_PEERS = {
    "Kier73/math": {
        "repository_role": "mathematical_research_corpus",
        "upstream_repository": "openai/math",
        "license_spdx_id": "Apache-2.0",
    },
    "Kier73/formal-math": {
        "repository_role": "formalized_mathematics",
        "upstream_repository": "anthropics/formal-math",
        "license_spdx_id": "Apache-2.0",
    },
    "Kier73/formal-papers": {
        "repository_role": "formalized_papers_and_shared_library",
        "upstream_repository": "google-deepmind/formal-papers",
        "license_spdx_id": "Apache-2.0",
    },
    "Kier73/rea": {
        "repository_role": "software_reverse_engineering_capability",
        "upstream_repository": "morluto/rea",
        "license_spdx_id": "MIT",
    },
}


def _verify_digest(value: dict[str, Any], field: str, label: str) -> str:
    expected = value.get(field)
    if not isinstance(expected, str) or len(expected) != 64:
        raise ValueError(f"{label} omitted a valid {field}")
    payload = dict(value)
    payload.pop(field, None)
    actual = sha256_bytes(canonical_json(payload))
    if actual != expected:
        raise ValueError(f"{label} digest mismatch")
    return expected


def _verify_nested_source_evidence(profile: dict[str, Any]) -> None:
    bundle = profile.get("source_artifacts")
    if not isinstance(bundle, dict):
        raise ValueError(f"{profile.get('repository')} omitted source_artifacts")
    _verify_digest(bundle, "profile_digest", f"{profile['repository']} source-artifact profile")
    for artifact in as_list(bundle.get("files")):
        _verify_digest(artifact, "artifact_digest", f"{profile['repository']}:{artifact.get('path', 'unknown')}")
    structural = profile.get("structural_profile")
    if isinstance(structural, dict):
        _verify_digest(structural, "profile_digest", f"{profile['repository']} structural profile")
        for claim_group in (structural.get("claims") or {}).values():
            for claim in as_list(claim_group):
                _verify_digest(claim, "claim_digest", f"{profile['repository']} structural claim")


def _validate_exchange_epoch(
    observations_path: Path, summary_path: Path, exchanges_path: Path
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    profiles_root = json.loads(observations_path.read_text(encoding="utf-8"))
    exchanges = json.loads(exchanges_path.read_text(encoding="utf-8"))
    if not isinstance(profiles_root, list) or not isinstance(exchanges, list):
        raise ValueError("observations.json and exchanges.json must contain JSON arrays")
    if summary.get("schema") != EXCHANGE_SCHEMA:
        raise ValueError(f"unsupported exchange schema: {summary.get('schema')!r}")
    _verify_digest(summary, "summary_digest", "exchange summary")
    if summary.get("peer_count") != EXPECTED_PEER_COUNT:
        raise ValueError(f"expected exactly {EXPECTED_PEER_COUNT} peers, received {summary.get('peer_count')}")
    if summary.get("directed_exchange_count") != EXPECTED_EXCHANGE_COUNT:
        raise ValueError(f"expected {EXPECTED_EXCHANGE_COUNT} directed messages, received {summary.get('directed_exchange_count')}")
    if summary.get("observed_public_peers") != EXPECTED_PEER_COUNT:
        raise ValueError("all 28 peers must be publicly observed")
    if summary.get("unavailable_peers") != 0 or summary.get("withheld_private_or_unknown_peers") != 0:
        raise ValueError("the selected 28-peer epoch contains unavailable or withheld peers")
    if len(profiles_root) != EXPECTED_PEER_COUNT:
        raise ValueError(f"expected {EXPECTED_PEER_COUNT} observation profiles, received {len(profiles_root)}")
    if len(exchanges) != EXPECTED_EXCHANGE_COUNT:
        raise ValueError(f"expected {EXPECTED_EXCHANGE_COUNT} directed exchange records, received {len(exchanges)}")

    by_name: dict[str, dict[str, Any]] = {}
    for profile in profiles_root:
        repository = profile.get("repository")
        if not isinstance(repository, str) or not repository or repository in by_name:
            raise ValueError("observation profiles contain a missing or duplicate repository")
        if profile.get("status") != "observed" or profile.get("visibility") != "public":
            raise ValueError(f"{repository} is not an observed public peer")
        if not isinstance(profile.get("repository_role"), str) or not profile["repository_role"]:
            raise ValueError(f"{repository} omitted repository_role")
        if not isinstance(profile.get("upstream_repository"), str) or not profile["upstream_repository"]:
            raise ValueError(f"{repository} omitted upstream_repository")
        _verify_digest(profile, "observation_digest", f"{repository} observation")
        _verify_nested_source_evidence(profile)
        by_name[repository] = profile

    if len(by_name) != EXPECTED_PEER_COUNT:
        raise ValueError("observation repository cardinality mismatch")
    for repository, expected in EXPECTED_EXTERNAL_PEERS.items():
        profile = by_name.get(repository)
        if profile is None:
            raise ValueError(f"missing external research/capability peer: {repository}")
        for field, value in expected.items():
            if profile.get(field) != value:
                raise ValueError(f"{repository} has unexpected {field}: {profile.get(field)!r}")
        if profile.get("is_fork") is not True:
            raise ValueError(f"{repository} must preserve its fork provenance")

    expected_pairs = {
        (source, recipient)
        for source in by_name
        for recipient in by_name
        if source != recipient
    }
    seen_pairs: set[tuple[str, str]] = set()
    for exchange in exchanges:
        if exchange.get("schema") != EXCHANGE_SCHEMA or exchange.get("kind") != "directed_peer_exchange":
            raise ValueError("exchange record has an unsupported schema or kind")
        if exchange.get("interpretation_status") != "lexical_candidate_only":
            raise ValueError("exchange messages must preserve lexical_candidate_only status")
        source, recipient = exchange.get("source"), exchange.get("recipient")
        pair = (source, recipient)
        if pair not in expected_pairs or pair in seen_pairs:
            raise ValueError("exchange records contain an invalid or duplicate directed pair")
        seen_pairs.add(pair)
        source_profile, recipient_profile = by_name[source], by_name[recipient]
        if exchange.get("source_role") != source_profile.get("repository_role"):
            raise ValueError(f"{source}->{recipient} source role does not match its observation")
        if exchange.get("recipient_role") != recipient_profile.get("repository_role"):
            raise ValueError(f"{source}->{recipient} recipient role does not match its observation")
        if exchange.get("source_observation_digest") != source_profile.get("observation_digest"):
            raise ValueError(f"{source}->{recipient} source observation digest mismatch")
        if exchange.get("recipient_observation_digest") != recipient_profile.get("observation_digest"):
            raise ValueError(f"{source}->{recipient} recipient observation digest mismatch")
        _verify_digest(exchange, "exchange_digest", f"{source}->{recipient} exchange")

    if seen_pairs != expected_pairs:
        raise ValueError("exchange epoch is missing one or more directed peer pairs")

    count_checks = {
        "lexical_candidate_count": sum(item.get("signal") == "shared_vocabulary_candidate" for item in exchanges),
        "structural_candidate_count": sum(len(as_list(item.get("structural_relations"))) for item in exchanges),
        "contract_candidate_count": sum(len(as_list(item.get("contract_relations"))) for item in exchanges),
        "capability_handoff_candidate_count": sum(len(as_list(item.get("capability_handoffs"))) for item in exchanges),
        "source_artifact_count": sum(int((item.get("source_artifacts") or {}).get("file_count", 0)) for item in profiles_root),
        "source_operation_count": sum(int((item.get("source_artifacts") or {}).get("operation_count", 0)) for item in profiles_root),
        "source_interface_count": sum(int((item.get("source_artifacts") or {}).get("interface_count", 0)) for item in profiles_root),
        "source_test_evidence_count": sum(int((item.get("source_artifacts") or {}).get("test_evidence_count", 0)) for item in profiles_root),
        "source_invariant_count": sum(int((item.get("source_artifacts") or {}).get("invariant_count", 0)) for item in profiles_root),
        "source_schema_contract_count": sum(int((item.get("source_artifacts") or {}).get("schema_contract_count", 0)) for item in profiles_root),
        "source_workflow_pin_count": sum(int((item.get("source_artifacts") or {}).get("workflow_pin_count", 0)) for item in profiles_root),
        "typed_claim_count": sum(
            sum(int(count) for count in ((item.get("structural_profile") or {}).get("claim_counts") or {}).values())
            for item in profiles_root
        ),
    }
    for field, expected in count_checks.items():
        if summary.get(field) != expected:
            raise ValueError(f"exchange summary {field} mismatch: expected {expected}, received {summary.get(field)}")
    schema_reference_count = sum(
        relation.get("relation") == "schema_reference_candidate"
        for exchange in exchanges
        for relation in as_list(exchange.get("contract_relations"))
    )
    if summary.get("schema_reference_candidate_count") != schema_reference_count:
        raise ValueError("exchange summary schema_reference_candidate_count mismatch")

    return profiles_root, by_name, exchanges, summary


def _assign_unique_document_ids(records: list[dict[str, Any]]) -> int:
    """Preserve repeated observations while assigning deterministic unique IDs.

    Identical source observations can legitimately recur in separate extracted
    positions. Keep every record and mark later occurrences instead of allowing
    the semantic index loader to fail on duplicate identifiers.
    """
    seen: set[str] = set()
    occurrences: dict[str, int] = {}
    collisions = 0
    for record in records:
        base_id = record["document_id"]
        occurrence = occurrences.get(base_id, 0)
        candidate = base_id if occurrence == 0 else ""
        while not candidate or candidate in seen:
            if occurrence:
                candidate = sha256_bytes(canonical_json({
                    "base_document_id": base_id,
                    "collision_index": occurrence,
                }))[:24]
            occurrence += 1
        occurrences[base_id] = occurrence
        if occurrence > 1:
            record["document_id_collision_index"] = occurrence - 1
            collisions += 1
        record["document_id"] = candidate
        seen.add(candidate)
    return collisions


def _load_capability_receipts(
    path: Path | None,
    summary: dict[str, Any],
    by_name: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], str]:
    """Validate the exchange's content-addressed capability receipt index."""
    default = {
        "provider": "github-release",
        "status": "not_configured",
        "items": [],
        "item_count": 0,
        "rejected_count": 0,
    }
    if path is None or not path.exists():
        if summary.get("capability_receipt_count", 0):
            raise ValueError("exchange summary declares capability receipts but the receipt file is missing")
        raw = canonical_json(default)
        return default, sha256_bytes(raw)

    raw = path.read_bytes()
    if len(raw) > 2_000_000:
        raise ValueError("capability receipt index exceeds the size limit")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("provider") != "github-release":
        raise ValueError("capability receipt index has an unsupported provider")
    items = as_list(data.get("items"))
    if data.get("item_count") != len(items):
        raise ValueError("capability receipt item_count does not match its items")
    if summary.get("capability_receipt_count", 0) != len(items):
        raise ValueError("exchange summary capability receipt count mismatch")
    if summary.get("capability_receipt_rejected_count", 0) != data.get("rejected_count", 0):
        raise ValueError("exchange summary rejected capability receipt count mismatch")
    if summary.get("capability_receipt_status", data.get("status")) != data.get("status"):
        raise ValueError("exchange summary capability receipt status mismatch")

    seen_tags: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("capability receipt index contains a non-object item")
        tag = item.get("tag")
        if not isinstance(tag, str) or re.fullmatch(r"temp-anf-capability-[0-9a-f]{24}", tag) is None:
            raise ValueError("capability receipt tag is not content-addressed")
        if tag in seen_tags:
            raise ValueError("capability receipt index contains duplicate tags")
        seen_tags.add(tag)
        if item.get("interpretation_status") != "content_addressed_receipt_verified_runner_unattested":
            raise ValueError("capability receipt has not passed the exchange receipt verifier")
        if item.get("capability_id") != "tempsynth.boolean_anf_to_intelligent_emulation_genome":
            raise ValueError("capability receipt identity is not allowlisted")
        producer = item.get("producer")
        consumer = item.get("consumer")
        verification = item.get("verification")
        if not all(isinstance(section, dict) for section in (producer, consumer, verification)):
            raise ValueError("capability receipt omitted producer, consumer or verification provenance")
        if producer.get("repository") != "Kier73/temp" or consumer.get("repository") != "Kier73/Intelligent-Emulation":
            raise ValueError("capability receipt producer/consumer repository mismatch")
        if not isinstance(producer.get("commit"), str) or re.fullmatch(r"[0-9a-f]{40}", producer["commit"]) is None:
            raise ValueError("capability receipt producer commit is not pinned")
        for field in ("address_fingerprint", "model_fingerprint", "envelope_fingerprint"):
            value = producer.get(field)
            if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
                raise ValueError(f"capability receipt producer {field} is invalid")
        if consumer.get("operation") != "boolean_evidence_to_genome":
            raise ValueError("capability receipt consumer operation mismatch")
        dimension = consumer.get("dimension")
        if type(dimension) is not int or dimension < 1 or consumer.get("domain_size") != 1 << dimension:
            raise ValueError("capability receipt consumer dimensions are invalid")
        if verification.get("heldout_passed") is not True or verification.get(
            "independent_genome_execution"
        ) is not True:
            raise ValueError("capability receipt verification did not pass")
        if type(verification.get("heldout_count")) is not int or verification["heldout_count"] < 1:
            raise ValueError("capability receipt omitted held-out verification count")
        if type(verification.get("verified_samples")) is not int or verification["verified_samples"] < 1:
            raise ValueError("capability receipt omitted committed Genome execution samples")
        for field in ("receipt_sha256", "receipt_asset_sha256", "manifest_asset_sha256"):
            value = item.get(field)
            if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
                raise ValueError(f"capability receipt {field} is invalid")
        expected_url = f"https://github.com/Kier73/Intelligent-Emulation/releases/tag/{tag}"
        if item.get("release_url") != expected_url:
            raise ValueError("capability receipt release URL does not match its tag")
        if not isinstance(item.get("limitations"), list) or not item["limitations"]:
            raise ValueError("capability receipt limitations are missing")
        if consumer["repository"] not in by_name:
            raise ValueError("capability receipt consumer is not a member of the 28-peer exchange")
    return data, sha256_bytes(raw)


def _load_capability_receipt_relations(path, summary, by_name, exchanges, receipts):
    """Validate receipt-to-handoff joins without erasing revision or operation gaps."""
    if path is None:
        candidate_path = Path(summary.get("_epoch_directory", "")) / "capability_receipt_relations.json"
        path = candidate_path if candidate_path.is_file() else None
    if path is None or not path.exists():
        if summary.get("capability_receipt_relation_count", 0):
            raise ValueError("exchange summary declares capability receipt relations but the relation file is missing")
        return [], sha256_bytes(canonical_json([]))
    raw = path.read_bytes()
    if len(raw) > 2_000_000:
        raise ValueError("capability receipt relation index exceeds the size limit")
    relations = json.loads(raw)
    if not isinstance(relations, list):
        raise ValueError("capability receipt relation index must be a JSON array")
    if summary.get("capability_receipt_relation_count", 0) != len(relations):
        raise ValueError("exchange summary capability receipt relation count mismatch")
    receipts_by_tag = {item.get("tag"): item for item in receipts if isinstance(item, dict)}
    handoffs, attached = {}, []
    for exchange in exchanges:
        for handoff in as_list(exchange.get("capability_handoffs")):
            if isinstance(handoff.get("candidate_digest"), str):
                candidate_body = {key: value for key, value in handoff.items() if key != "candidate_digest"}
                if sha256_bytes(canonical_json(candidate_body)) != handoff["candidate_digest"]:
                    raise ValueError("capability handoff candidate digest mismatch")
                handoffs[handoff["candidate_digest"]] = (handoff, exchange)
        attached.extend(as_list(exchange.get("capability_receipt_relations")))
    if canonical_json(attached) != canonical_json(relations):
        raise ValueError("capability receipt relation file disagrees with directed exchanges")
    seen = set()
    for relation in relations:
        if not isinstance(relation, dict):
            raise ValueError("capability receipt relation index contains a non-object item")
        relation_digest = relation.get("relation_digest")
        if not isinstance(relation_digest, str) or re.fullmatch(r"[0-9a-f]{64}", relation_digest) is None:
            raise ValueError("capability receipt relation digest is invalid")
        body = {key: value for key, value in relation.items() if key != "relation_digest"}
        if sha256_bytes(canonical_json(body)) != relation_digest:
            raise ValueError("capability receipt relation digest mismatch")
        if relation_digest in seen:
            raise ValueError("capability receipt relation index contains duplicate digests")
        seen.add(relation_digest)
        if relation.get("relation") != "capability_receipt_context_candidate":
            raise ValueError("capability receipt relation has an unsupported type")
        source, target = relation.get("source"), relation.get("target")
        if source not in by_name or target not in by_name:
            raise ValueError("capability receipt relation references a peer outside the 28-peer epoch")
        handoff_digest = relation.get("handoff_candidate_digest")
        if handoff_digest not in handoffs:
            raise ValueError("capability receipt relation does not reference an observed handoff candidate")
        handoff, exchange = handoffs[handoff_digest]
        for relation_field, handoff_field in (
            ("source", "source"), ("target", "target"), ("schema_id", "schema_id"),
            ("candidate_pinned_ref", "pinned_ref"), ("candidate_target_operation", "target_operation"),
        ):
            if relation.get(relation_field) != handoff.get(handoff_field):
                raise ValueError(f"capability receipt relation {relation_field} disagrees with its handoff")
        if exchange.get("source") != source or exchange.get("recipient") != target:
            raise ValueError("capability receipt relation handoff belongs to a different directed exchange")
        producer_commit, candidate_pin = relation.get("producer_commit"), relation.get("candidate_pinned_ref")
        consumer_operation, candidate_operation = relation.get("receipt_consumer_operation"), relation.get("candidate_target_operation")
        if not isinstance(producer_commit, str) or re.fullmatch(r"[0-9a-f]{40}", producer_commit) is None:
            raise ValueError("capability receipt relation producer commit is not pinned")
        if not isinstance(candidate_pin, str) or re.fullmatch(r"[0-9a-f]{40}", candidate_pin) is None:
            raise ValueError("capability receipt relation candidate pin is not pinned")
        if not isinstance(consumer_operation, str) or not consumer_operation or not isinstance(candidate_operation, str) or not candidate_operation:
            raise ValueError("capability receipt relation omitted an operation identity")
        if relation.get("producer_commit_matches_candidate_pin") is not (producer_commit == candidate_pin):
            raise ValueError("capability receipt relation producer revision comparison is inconsistent")
        if relation.get("consumer_operation_matches_candidate") is not (consumer_operation == candidate_operation):
            raise ValueError("capability receipt relation consumer operation comparison is inconsistent")
        exact = producer_commit == candidate_pin and consumer_operation == candidate_operation
        expected_status = "receipt_identity_matches_candidate_runner_unattested" if exact else "historical_receipt_context_candidate_not_revision_or_operation_equivalent"
        if relation.get("interpretation_status") != expected_status:
            raise ValueError("capability receipt relation interpretation status overstates or misstates identity")
        if relation.get("receipt_interpretation_status") != "content_addressed_receipt_verified_runner_unattested":
            raise ValueError("capability receipt relation references a receipt outside its trust boundary")
        tag = relation.get("receipt_tag")
        if not isinstance(tag, str) or re.fullmatch(r"temp-anf-capability-[0-9a-f]{24}", tag) is None:
            raise ValueError("capability receipt relation tag is not content-addressed")
        if relation.get("receipt_release_url") != f"https://github.com/Kier73/Intelligent-Emulation/releases/tag/{tag}":
            raise ValueError("capability receipt relation release URL does not match its tag")
        if not isinstance(relation.get("receipt_sha256"), str) or re.fullmatch(r"[0-9a-f]{64}", relation["receipt_sha256"]) is None:
            raise ValueError("capability receipt relation receipt digest is invalid")
        receipt = receipts_by_tag.get(tag)
        if receipt is None:
            raise ValueError("capability receipt relation references a receipt absent from the verified receipt index")
        if receipt.get("receipt_sha256") != relation.get("receipt_sha256"):
            raise ValueError("capability receipt relation digest disagrees with the verified receipt")
        producer = receipt.get("producer") or {}
        consumer = receipt.get("consumer") or {}
        if (
            producer.get("repository") != source
            or consumer.get("repository") != target
            or producer.get("schema") != relation.get("schema_id")
            or producer.get("commit") != producer_commit
            or consumer.get("operation") != consumer_operation
        ):
            raise ValueError("capability receipt relation identity disagrees with the verified receipt")
        if relation.get("receipt_heldout_passed") is not True or relation.get("receipt_independent_execution") is not True:
            raise ValueError("capability receipt relation omitted successful declared checks")
    return relations, sha256_bytes(raw)


def build_documents(
    observations_path: Path, summary_path: Path, exchanges_path: Path,
    capability_receipts_path: Path | None = None,
    capability_receipt_relations_path: Path | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    profiles, by_name, exchanges, summary = _validate_exchange_epoch(
        observations_path, summary_path, exchanges_path
    )
    if capability_receipts_path is None:
        candidate_path = observations_path.with_name("capability_receipts.json")
        if candidate_path.exists():
            capability_receipts_path = candidate_path
    capability_receipts, capability_receipts_sha256 = _load_capability_receipts(
        capability_receipts_path, summary, by_name
    )
    if capability_receipt_relations_path is None:
        candidate_path = observations_path.with_name("capability_receipt_relations.json")
        if candidate_path.exists():
            capability_receipt_relations_path = candidate_path
    capability_receipt_relations, capability_receipt_relations_sha256 = _load_capability_receipt_relations(
        capability_receipt_relations_path, summary, by_name, exchanges, capability_receipts.get("items", [])
    )
    handoff_exchange_digests = {
        handoff.get("candidate_digest"): exchange["exchange_digest"]
        for exchange in exchanges
        for handoff in as_list(exchange.get("capability_handoffs"))
    }
    records: list[dict[str, Any]] = []
    texts: list[str] = []
    artifact_count = 0
    claim_boundary = summary.get("claim_boundary") or (
        "Exchange messages and structural relations are candidates only, not semantic equivalence or independent verification."
    )

    def add(
        profile: dict[str, Any],
        source_path: str,
        kind: str,
        evidence_class: str,
        evidence_status: str,
        text: str,
        *,
        artifact: dict[str, Any] | None = None,
        interpretation_status: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        text = text.strip()
        if not text:
            return
        repository = profile["repository"]
        content_digest = sha256_bytes(text.encode("utf-8"))
        record: dict[str, Any] = {
            "repository": repository,
            "repository_role": profile.get("repository_role", "virtual_layer_project"),
            "upstream_repository": profile.get("upstream_repository", repository),
            "is_fork": bool(profile.get("is_fork", False)),
            "license_spdx_id": profile.get("license_spdx_id"),
            "observation_digest": profile["observation_digest"],
            "source_tree_sha": (profile.get("source_artifacts") or {}).get("tree_sha"),
            "readme_sha256": profile.get("readme_sha256"),
            "source_path": source_path,
            "kind": kind,
            "evidence_class": evidence_class,
            "evidence_status": evidence_status,
            "interpretation_status": interpretation_status or evidence_status,
            "content_sha256": content_digest,
        }
        if artifact is not None:
            record.update({
                "source_artifact_digest": artifact.get("artifact_digest"),
                "source_artifact_content_sha256": artifact.get("content_sha256"),
                "source_artifact_byte_size": artifact.get("byte_size"),
                "source_artifact_parser": artifact.get("parser"),
                "source_artifact_kind": artifact.get("artifact_kind"),
            })
        if extra:
            record.update(extra)
        identity = {
            key: record.get(key)
            for key in (
                "repository", "source_path", "kind", "evidence_class",
                "observation_digest", "source_artifact_digest", "exchange_digest",
                "relation_digest", "content_sha256",
            )
        }
        record["document_id"] = sha256_bytes(canonical_json(identity))[:24]
        records.append(record)
        texts.append(text)

    for profile in sorted(profiles, key=lambda item: item["repository"]):
        repository = profile["repository"]
        source_bundle = profile.get("source_artifacts") or {}
        files = sorted(as_list(source_bundle.get("files")), key=lambda item: item.get("path") or "")
        for artifact in files:
            artifact_count += 1
            source_path = artifact.get("path") or "unknown"
            artifact_kind = artifact.get("artifact_kind") or "unknown"
            counts = artifact.get("counts") or {}
            base = (
                f"Static source artifact kind: {artifact_kind}. "
                f"Operations: {counts.get('operations', 0)}. "
                f"Invariants: {counts.get('invariants', 0)}. "
                f"Interfaces: {counts.get('interfaces', 0)}. "
                f"Test evidence: {counts.get('test_evidence', 0)}. "
                f"Repository role: {profile.get('repository_role')}. "
                f"Upstream: {profile.get('upstream_repository')}."
            )
            add(profile, source_path, "artifact_summary", "source_observation",
                artifact.get("parser") or "static_source_artifact_observed", base,
                artifact=artifact)
            for item in as_list(artifact.get("operations")):
                text = (
                    f"Source operation: {item.get('name', '')}. "
                    f"Parameters: {', '.join(str(value) for value in (item.get('parameters') or []))}. "
                    f"Returns: {item.get('return_annotation') or 'unspecified'}. "
                    f"Description: {item.get('docstring_excerpt') or 'No docstring excerpt.'}. "
                    f"Assertions: {item.get('assertion_count', 0)}."
                )
                add(profile, source_path, "operation", "source_observation",
                    item.get("source_status") or "static_callable_signature_observed",
                    text, artifact=artifact)
            for item in as_list(artifact.get("invariants")):
                text = f"Source invariant: {item.get('expression', '')}. Kind: {item.get('kind', 'unspecified')}."
                add(profile, source_path, "invariant", "source_observation",
                    item.get("source_status") or "static_assertion_observed",
                    text, artifact=artifact)
            for item in as_list(artifact.get("interfaces")):
                fields = item.get("field_types") or []
                text = (
                    f"Source interface: {item.get('name', '')}. "
                    f"Kind: {item.get('interface_kind', 'unspecified')}. "
                    f"Parameters: {', '.join(str(value) for value in (item.get('parameter_names') or []))}. "
                    f"Properties: {', '.join(str(value) for value in (item.get('property_names') or []))}. "
                    f"Fields: {json.dumps(fields, sort_keys=True, ensure_ascii=False)}. "
                    f"Required: {', '.join(str(value) for value in (item.get('required') or []))}."
                )
                add(profile, source_path, "interface", "source_observation",
                    item.get("source_status") or "static_interface_structure_observed",
                    text, artifact=artifact)
            for item in as_list(artifact.get("test_evidence")):
                text = f"Test evidence: {item.get('test_name', '')}. Assertion count: {item.get('assertion_count', 0)}."
                add(profile, source_path, "test_evidence", "source_observation",
                    item.get("source_status") or "test_function_and_assertions_observed",
                    text, artifact=artifact)
            for item in as_list(artifact.get("workflow_pins")):
                text = (
                    f"Workflow dependency evidence in {item.get('workflow_path', '')}. "
                    f"Target repository: {item.get('target_repository', '')}. "
                    f"Pinned reference present: {bool(item.get('pinned_ref'))}."
                )
                add(profile, source_path, "workflow_dependency", "source_observation",
                    item.get("source_status") or "static_workflow_reference_observed",
                    text, artifact=artifact)
            for schema_id in sorted(as_list(artifact.get("schema_ids"))):
                add(profile, source_path, "schema", "source_observation",
                    "static_schema_id_observed", f"Schema identifier: {schema_id}.",
                    artifact=artifact)

        if not any(record["repository"] == repository for record in records):
            excerpt = profile.get("readme_excerpt")
            if isinstance(excerpt, str) and excerpt.strip():
                add(profile, "README.md#observed-excerpt", "readme_excerpt", "readme_claim",
                    "readme_excerpt_only",
                    f"Repository README excerpt (textual and not runtime-verified): {excerpt}",
                    interpretation_status="textual_claim_unverified",
                    extra={"source_sha256": profile.get("readme_sha256")})

    for exchange in exchanges:
        source, recipient = exchange["source"], exchange["recipient"]
        source_profile, target_profile = by_name[source], by_name[recipient]
        shared = ", ".join(exchange.get("shared_terms", [])) or "none"
        text = (
            f"Directed repository exchange candidate from {source} ({exchange['source_role']}) "
            f"to {recipient} ({exchange['recipient_role']}). Signal: {exchange.get('signal')}. "
            f"Shared vocabulary: {shared}. Jaccard similarity: {exchange.get('jaccard_similarity')}. "
            f"Interpretation: lexical_candidate_only. {claim_boundary}"
        )
        add(
            source_profile, f"exchange-ledger/exchanges.json#{exchange['exchange_digest']}",
            "exchange_candidate", "lexical_candidate", "lexical_candidate_only", text,
            interpretation_status="lexical_candidate_only",
            extra={
                "recipient_repository": recipient,
                "recipient_role": target_profile.get("repository_role"),
                "recipient_upstream_repository": target_profile.get("upstream_repository"),
                "recipient_license_spdx_id": target_profile.get("license_spdx_id"),
                "recipient_observation_digest": exchange["recipient_observation_digest"],
                "exchange_digest": exchange["exchange_digest"],
                "signal": exchange.get("signal"),
                "shared_terms": exchange.get("shared_terms", []),
                "jaccard_similarity": exchange.get("jaccard_similarity"),
                "limitations": exchange.get("limitations", []),
            },
        )
        handoff_digests = {sha256_bytes(canonical_json(item)) for item in as_list(exchange.get("capability_handoffs"))}
        for relation in as_list(exchange.get("structural_relations")):
            relation_digest = sha256_bytes(canonical_json(relation))
            target = relation.get("target") or recipient
            text = (
                f"Structural relation candidate {relation.get('relation')} from {source} to {target}. "
                f"Shared terms: {', '.join(relation.get('shared_terms', []))}. "
                f"Overlap count: {relation.get('overlap_count')}. "
                f"Jaccard similarity: {relation.get('jaccard_similarity')}. "
                f"Interpretation: structural_lexical_candidate_only. {claim_boundary}"
            )
            add(
                source_profile,
                f"exchange-ledger/exchanges.json#{exchange['exchange_digest']}/structural/{relation_digest}",
                "structural_relation_candidate", "structural_candidate",
                relation.get("interpretation_status") or "structural_lexical_candidate_only",
                text,
                interpretation_status=relation.get("interpretation_status") or "structural_lexical_candidate_only",
                extra={
                    "recipient_repository": target,
                    "recipient_role": by_name[target].get("repository_role") if target in by_name else None,
                    "recipient_upstream_repository": by_name[target].get("upstream_repository") if target in by_name else None,
                    "recipient_license_spdx_id": by_name[target].get("license_spdx_id") if target in by_name else None,
                    "recipient_observation_digest": by_name[target].get("observation_digest") if target in by_name else exchange["recipient_observation_digest"],
                    "exchange_digest": exchange["exchange_digest"],
                    "relation_digest": relation_digest,
                    "relation": relation.get("relation"),
                    "source_claim_digest": relation.get("source_claim_digest"),
                    "target_claim_digest": relation.get("target_claim_digest"),
                    "shared_terms": relation.get("shared_terms", []),
                    "jaccard_similarity": relation.get("jaccard_similarity"),
                },
            )
        for relation in as_list(exchange.get("contract_relations")):
            relation_digest = sha256_bytes(canonical_json(relation))
            if relation_digest in handoff_digests:
                continue
            target = relation.get("target") or recipient
            text = (
                f"Contract relation candidate {relation.get('relation') or relation.get('kind')} "
                f"from {source} to {target}. Evidence: {json.dumps(relation, sort_keys=True, ensure_ascii=False)}. "
                f"Interpretation is unverified. {claim_boundary}"
            )
            add(
                source_profile,
                f"exchange-ledger/exchanges.json#{exchange['exchange_digest']}/contracts/{relation_digest}",
                "contract_relation_candidate", "contract_candidate",
                relation.get("interpretation_status") or "static_contract_candidate_unverified",
                text,
                interpretation_status=relation.get("interpretation_status") or "static_contract_candidate_unverified",
                extra={
                    "recipient_repository": target,
                    "recipient_role": by_name[target].get("repository_role") if target in by_name else None,
                    "recipient_upstream_repository": by_name[target].get("upstream_repository") if target in by_name else None,
                    "recipient_license_spdx_id": by_name[target].get("license_spdx_id") if target in by_name else None,
                    "recipient_observation_digest": by_name[target].get("observation_digest") if target in by_name else exchange["recipient_observation_digest"],
                    "exchange_digest": exchange["exchange_digest"],
                    "relation_digest": relation_digest,
                    "relation": relation.get("relation"),
                    "schema_id": relation.get("schema_id"),
                    "shared_terms": relation.get("shared_terms", []),
                },
            )
        for relation in as_list(exchange.get("capability_handoffs")):
            relation_digest = sha256_bytes(canonical_json(relation))
            target = relation.get("target") or recipient
            text = (
                f"Capability handoff candidate from {source} to {target}. "
                f"Candidate relation: {json.dumps(relation, sort_keys=True, ensure_ascii=False)}. "
                f"No execution authority or verified compatibility is implied. {claim_boundary}"
            )
            add(
                source_profile,
                f"exchange-ledger/exchanges.json#{exchange['exchange_digest']}/handoffs/{relation_digest}",
                "capability_handoff_candidate", "capability_handoff_candidate",
                relation.get("interpretation_status") or "capability_handoff_candidate_unverified",
                text,
                interpretation_status=relation.get("interpretation_status") or "capability_handoff_candidate_unverified",
                extra={
                    "recipient_repository": target,
                    "recipient_role": by_name[target].get("repository_role") if target in by_name else None,
                    "recipient_upstream_repository": by_name[target].get("upstream_repository") if target in by_name else None,
                    "recipient_license_spdx_id": by_name[target].get("license_spdx_id") if target in by_name else None,
                    "recipient_observation_digest": by_name[target].get("observation_digest") if target in by_name else exchange["recipient_observation_digest"],
                    "exchange_digest": exchange["exchange_digest"],
                    "relation_digest": relation_digest,
                },
            )

    for relation in capability_receipt_relations:
        source = relation["source"]
        target = relation["target"]
        profile = by_name[source]
        recipient = by_name[target]
        relation_digest = relation["relation_digest"]
        exchange_digest = handoff_exchange_digests[relation["handoff_candidate_digest"]]
        text = (
            f"Capability receipt context relation from {source} to {target}. "
            f"Schema: {relation['schema_id']}. Producer commit: {relation['producer_commit']}; "
            f"candidate pin: {relation['candidate_pinned_ref']}; "
            f"revision match: {relation['producer_commit_matches_candidate_pin']}. "
            f"Receipt consumer operation: {relation['receipt_consumer_operation']}; "
            f"candidate operation: {relation['candidate_target_operation']}; "
            f"operation match: {relation['consumer_operation_matches_candidate']}. "
            f"Held-out checks passed: {relation['receipt_heldout_passed']}; "
            f"independent execution recorded: {relation['receipt_independent_execution']}. "
            f"Interpretation: {relation['interpretation_status']}. "
            f"Release: {relation['receipt_release_url']}. "
            f"Limitations: {'; '.join(relation.get('limitations', []))}."
        )
        add(
            profile,
            f"exchange-ledger/capability_receipt_relations.json#{relation_digest}",
            "capability_receipt_relation",
            "capability_receipt_relation",
            relation["interpretation_status"],
            text,
            interpretation_status=relation["interpretation_status"],
            extra={
                "recipient_repository": target,
                "recipient_role": recipient.get("repository_role"),
                "recipient_upstream_repository": recipient.get("upstream_repository"),
                "recipient_license_spdx_id": recipient.get("license_spdx_id"),
                "recipient_observation_digest": recipient.get("observation_digest"),
                "exchange_digest": exchange_digest,
                "relation_digest": relation_digest,
                "handoff_candidate_digest": relation["handoff_candidate_digest"],
                "schema_id": relation["schema_id"],
                "capability_release_tag": relation["receipt_tag"],
                "capability_release_url": relation["receipt_release_url"],
                "capability_receipt_sha256": relation["receipt_sha256"],
                "producer_commit": relation["producer_commit"],
                "candidate_pinned_ref": relation["candidate_pinned_ref"],
                "producer_commit_matches_candidate_pin": relation["producer_commit_matches_candidate_pin"],
                "receipt_consumer_operation": relation["receipt_consumer_operation"],
                "candidate_target_operation": relation["candidate_target_operation"],
                "consumer_operation_matches_candidate": relation["consumer_operation_matches_candidate"],
                "receipt_heldout_passed": relation["receipt_heldout_passed"],
                "receipt_independent_execution": relation["receipt_independent_execution"],
                "capability_receipt_relations_file_sha256": capability_receipt_relations_sha256,
                "limitations": relation.get("limitations", []),
            },
        )

    for item in capability_receipts.get("items", []):
        producer = item["producer"]
        consumer = item["consumer"]
        verification = item["verification"]
        profile = by_name[consumer["repository"]]
        limitations = "; ".join(str(value) for value in item.get("limitations", []))
        text = (
            f"Verified content-addressed cross-repository capability receipt: {item['capability_id']}. "
            f"Producer: {producer['repository']} at commit {producer['commit']}, schema {producer.get('schema')}. "
            f"Consumer: {consumer['repository']} operation {consumer['operation']}. "
            f"Genome dimension: {consumer.get('dimension')}; domain size: {consumer.get('domain_size')}. "
            f"Held-out checks passed: {verification.get('heldout_count')}; "
            f"committed independent Genome executions: {verification.get('verified_samples')}. "
            f"Receipt SHA-256: {item['receipt_sha256']}. Release: {item['release_url']}. "
            f"Limitations: {limitations}. "
            "The receipt verifies published artifact digests and declared checks, not runner honesty or external source truth."
        )
        add(
            profile,
            f"exchange-ledger/capability_receipts.json#{item['tag']}",
            "capability_receipt",
            "verified_capability_receipt",
            item["interpretation_status"],
            text,
            interpretation_status=item["interpretation_status"],
            extra={
                "capability_id": item["capability_id"],
                "capability_release_tag": item["tag"],
                "capability_release_url": item["release_url"],
                "capability_receipt_sha256": item["receipt_sha256"],
                "capability_receipt_asset_sha256": item["receipt_asset_sha256"],
                "capability_manifest_asset_sha256": item["manifest_asset_sha256"],
                "producer_repository": producer["repository"],
                "producer_commit": producer["commit"],
                "producer_schema": producer.get("schema"),
                "consumer_repository": consumer["repository"],
                "consumer_operation": consumer["operation"],
                "capability_dimension": consumer.get("dimension"),
                "capability_domain_size": consumer.get("domain_size"),
                "capability_heldout_count": verification.get("heldout_count"),
                "capability_verified_samples": verification.get("verified_samples"),
                "capability_receipts_file_sha256": capability_receipts_sha256,
                "limitations": item.get("limitations", []),
            },
        )

    document_id_collision_count = _assign_unique_document_ids(records)

    repositories = set(by_name)
    indexed_repositories = {record["repository"] for record in records}
    if indexed_repositories != repositories:
        raise ValueError("every peer must contribute at least one semantic document")
    if not records:
        raise ValueError("source observations produced no semantic documents")

    source_artifact_count = sum(int((profile.get("source_artifacts") or {}).get("file_count", 0)) for profile in profiles)
    candidate_count = sum(record["evidence_class"] in {"lexical_candidate", "structural_candidate", "contract_candidate", "capability_handoff_candidate", "capability_receipt_relation"} for record in records)
    receipt = {
        "exchange_schema": summary["schema"],
        "peer_count": EXPECTED_PEER_COUNT,
        "directed_exchange_count": EXPECTED_EXCHANGE_COUNT,
        "observed_public_peers": summary["observed_public_peers"],
        "unavailable_peers": summary["unavailable_peers"],
        "withheld_private_or_unknown_peers": summary["withheld_private_or_unknown_peers"],
        "summary_digest": summary["summary_digest"],
        "summary_sha256": sha256_bytes(summary_path.read_bytes()),
        "observations_sha256": sha256_bytes(observations_path.read_bytes()),
        "exchanges_sha256": sha256_bytes(exchanges_path.read_bytes()),
        "external_peer_count": len(EXPECTED_EXTERNAL_PEERS),
        "external_peer_roles": {
            name: {
                "repository_role": by_name[name]["repository_role"],
                "upstream_repository": by_name[name]["upstream_repository"],
                "license_spdx_id": by_name[name].get("license_spdx_id"),
                "is_fork": bool(by_name[name].get("is_fork", False)),
            }
            for name in sorted(EXPECTED_EXTERNAL_PEERS)
        },
        "claim_boundary": claim_boundary,
        "capability_receipt_count": len(capability_receipts.get("items", [])),
        "capability_receipts_status": capability_receipts.get("status", "not_configured"),
        "capability_receipts_sha256": capability_receipts_sha256,
        "capability_receipt_relation_count": len(capability_receipt_relations),
        "capability_receipt_relations_sha256": capability_receipt_relations_sha256,
        "source_counts": {
            key: summary.get(key)
            for key in (
                "source_artifact_count", "source_operation_count", "source_interface_count",
                "source_test_evidence_count", "source_invariant_count",
                "source_schema_contract_count", "source_workflow_pin_count",
                "typed_claim_count", "lexical_candidate_count", "structural_candidate_count",
                "contract_candidate_count", "capability_handoff_candidate_count",
                "capability_receipt_relation_count", "capability_receipt_relation_exact_match_count",
                "capability_receipt_relation_historical_count",
            )
        },
        "profile_count": len(profiles),
        "artifact_count": source_artifact_count,
        "document_count": len(records),
        "document_id_collision_count": document_id_collision_count,
        "candidate_document_count": candidate_count,
        "verified_capability_receipt_document_count": sum(record["kind"] == "capability_receipt" for record in records),
        "capability_receipt_relation_document_count": sum(record["kind"] == "capability_receipt_relation" for record in records),
        "documents_by_repository": {
            repository: sum(1 for record in records if record["repository"] == repository)
            for repository in sorted(repositories)
        },
        "document_kind_counts": {
            kind: sum(1 for record in records if record["kind"] == kind)
            for kind in sorted({record["kind"] for record in records})
        },
        "evidence_class_counts": {
            evidence_class: sum(1 for record in records if record["evidence_class"] == evidence_class)
            for evidence_class in sorted({record["evidence_class"] for record in records})
        },
        "content_policy": "Static source observations and exchange candidates are separately typed; lexical/structural/contract/handoff candidates are not verification or semantic equivalence. Capability receipts are content-addressed records of declared checks, not runner attestations or execution authority.",
    }
    return [{"record": record, "text": text} for record, text in zip(records, texts)], receipt

def main() -> None:
    torch.set_num_threads(2)
    torch.set_grad_enabled(False)
    if torch.cuda.is_available():
        raise RuntimeError("semantic index build must run on CPU")

    observations_path = Path(os.environ["IFS_OBSERVATIONS_PATH"])
    summary_path = Path(os.environ["IFS_SUMMARY_PATH"])
    exchanges_path = Path(os.environ["IFS_EXCHANGES_PATH"])
    capability_receipts_path = (
        Path(os.environ["IFS_CAPABILITY_RECEIPTS_PATH"])
        if os.environ.get("IFS_CAPABILITY_RECEIPTS_PATH") else None
    )
    capability_receipt_relations_path = (
        Path(os.environ["IFS_CAPABILITY_RECEIPT_RELATIONS_PATH"])
        if os.environ.get("IFS_CAPABILITY_RECEIPT_RELATIONS_PATH") else None
    )
    tokenizer_path = Path(os.environ["AGENT_IMPROV_TOKENIZER_PATH"])
    output_dir = Path(os.environ.get("REPO_SEMANTIC_INDEX_DIR", "repo-semantic-index"))
    output_dir.mkdir(parents=True, exist_ok=True)

    tokenizer_sha256 = sha256_bytes(tokenizer_path.read_bytes())
    expected_tokenizer_sha256 = "4d777ef5bdc1aa36227abdfb77c3e49e7b9c892d16e1b6bda41c393504828be4"
    if tokenizer_sha256 != expected_tokenizer_sha256:
        raise RuntimeError("tokenizer digest does not match pinned EmbeddingGemma 2 revision")

    documents, source_receipt = build_documents(
        observations_path, summary_path, exchanges_path,
        capability_receipts_path, capability_receipt_relations_path,
    )
    source_receipt["ledger_epoch_path"] = os.environ.get("IFS_EPOCH_PATH")
    source_receipt["ledger_commit"] = os.environ.get("IFS_LEDGER_COMMIT")
    source_receipt["ledger_head_commit"] = os.environ.get("IFS_LEDGER_HEAD_COMMIT")
    source_receipt["exchange_run_id"] = os.environ.get("IFS_EXCHANGE_RUN_ID")
    source_receipt["exchange_run_url"] = os.environ.get("IFS_EXCHANGE_RUN_URL")
    source_receipt["agent_improv_commit"] = os.environ.get("AGENT_IMPROV_COMMIT")
    tokenizer = load_tokenizer()

    load_start = time.perf_counter()
    weights, weight_receipt = load_lm_weights_from_gtn2c(verify_seals=True)
    load_seconds = time.perf_counter() - load_start
    if weight_receipt["lm_chunks_loaded"] != weight_receipt["lm_chunks_seal_verified"]:
        raise RuntimeError("not all loaded text-tower chunks passed seal verification")
    if weight_receipt["lm_tensors_decoded"] != 413:
        raise RuntimeError("unexpected Gemma text-tower tensor count")

    batch_size = 8
    max_length = 128
    vectors = []
    token_counts = []
    embed_start = time.perf_counter()
    for start in range(0, len(documents), batch_size):
        batch = documents[start : start + batch_size]
        input_ids, attention_mask = tokenize_batch(
            tokenizer,
            [item["text"] for item in batch],
            max_len=max_length,
        )
        with torch.inference_mode():
            embeddings, _ = forward_embeddinggemma2_text(
                weights,
                input_ids,
                attention_mask,
                capture_activations=False,
            )
        if tuple(embeddings.shape) != (len(batch), 768):
            raise RuntimeError(f"unexpected semantic embedding shape: {tuple(embeddings.shape)}")
        if not bool(torch.isfinite(embeddings).all()):
            raise RuntimeError("semantic encoder emitted non-finite vectors")
        norms = torch.linalg.vector_norm(embeddings, dim=-1)
        if not bool(torch.allclose(norms, torch.ones_like(norms), atol=2e-4, rtol=2e-4)):
            raise RuntimeError("semantic encoder outputs are not L2 normalized")
        vectors.append(embeddings.detach().cpu().numpy().astype("<f4", copy=False))
        token_counts.extend(int(value) for value in attention_mask.sum(dim=1).tolist())
    embed_seconds = time.perf_counter() - embed_start

    matrix = np.concatenate(vectors, axis=0)
    if matrix.shape != (len(documents), 768):
        raise RuntimeError("semantic matrix shape does not match document manifest")
    vector_bytes = matrix.astype("<f4", copy=False).tobytes(order="C")
    vector_path = output_dir / "vectors.f32le"
    vector_path.write_bytes(vector_bytes)

    records = []
    for item, token_count in zip(documents, token_counts):
        record = dict(item["record"])
        record["token_count"] = token_count
        records.append(record)

    manifest = {
        "schema": "agent-improv.repo-semantic-index.v2",
        "model": "google/embeddinggemma-2",
        "model_role": "bidirectional_text_embedding_encoder",
        "embedding_dimensions": 768,
        "vector_dtype": "little_endian_float32",
        "vectors_file": vector_path.name,
        "vectors_sha256": sha256_bytes(vector_bytes),
        "document_count": len(records),
        "max_token_length": max_length,
        "tokenizer_revision": "75c274c824f336ceab700681334ea7f15c71edb5",
        "tokenizer_sha256": tokenizer_sha256,
        "source": source_receipt,
        "weight_receipt": weight_receipt,
        "records": records,
    }
    manifest_bytes = json.dumps(
        manifest, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False
    ).encode("utf-8") + b"\n"
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_bytes(manifest_bytes)
    semantic_memory = RepoSemanticMemory.load(output_dir)
    self_test = semantic_memory.search(matrix[0], top_k=1)
    if self_test[0]["document_id"] != records[0]["document_id"]:
        raise RuntimeError("semantic index self-retrieval did not return the source document")

    receipt = {
        "schema": "agent-improv.repo-semantic-index-build.v2",
        "execution_device": "cpu",
        "document_count": len(records),
        "embedding_dimensions": 768,
        "vectors_sha256": manifest["vectors_sha256"],
        "manifest_sha256": sha256_bytes(manifest_bytes),
        "tokenizer_sha256": tokenizer_sha256,
        "weight_receipt": weight_receipt,
        "weight_load_seconds": load_seconds,
        "embedding_seconds": embed_seconds,
        "source": source_receipt,
        "self_retrieval_top1": self_test[0]["document_id"],
        "self_retrieval_cosine": self_test[0]["cosine_similarity"],
    }
    (output_dir / "build-receipt.json").write_text(
        json.dumps(receipt, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(receipt, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
