from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from agent_improv.repo_semantic_memory import RepoSemanticMemory
from scripts.build_repo_semantic_index import (
    EXCHANGE_SCHEMA,
    EXPECTED_EXTERNAL_PEERS,
    EXPECTED_PEER_COUNT,
    EXPECTED_EXCHANGE_COUNT,
    build_documents,
    _assign_unique_document_ids,
    build_documents,
)


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _digest(value):
    return hashlib.sha256(_canonical(value)).hexdigest()


def _sealed(value, field):
    value[field] = _digest(value)
    return value


def _external_profiles():
    return [
        ("Kier73/math", "mathematical_research_corpus", "openai/math", "Apache-2.0", True),
        ("Kier73/formal-math", "formalized_mathematics", "anthropics/formal-math", "Apache-2.0", True),
        ("Kier73/formal-papers", "formalized_papers_and_shared_library", "google-deepmind/formal-papers", "Apache-2.0", True),
        ("Kier73/rea", "software_reverse_engineering_capability", "morluto/rea", "MIT", True),
    ]


def _make_profile(repository, role, upstream, license_id=None, is_fork=False, with_artifact=True):
    files = []
    operation_count = 0
    if with_artifact:
        artifact = {
            "path": "src/module.py",
            "parser": "static-source-contracts-v1",
            "artifact_kind": "python_source",
            "content_sha256": "a" * 64,
            "byte_size": 128,
            "counts": {"operations": 1, "invariants": 0, "interfaces": 0, "test_evidence": 0},
            "operations": [{
                "name": "execute",
                "parameters": ["state"],
                "return_annotation": "State",
                "docstring_excerpt": "Applies a bounded transition.",
                "assertion_count": 0,
                "source_status": "static_callable_signature_observed",
            }],
            "invariants": [],
            "interfaces": [],
            "test_evidence": [],
            "workflow_pins": [],
            "schema_ids": [],
        }
        _sealed(artifact, "artifact_digest")
        files.append(artifact)
        operation_count = 1
    source_artifacts = {
        "schema": "kier73.source-artifacts/0.1",
        "repository": repository,
        "status": "observed",
        "tree_sha": "b" * 40,
        "tree_truncated": False,
        "files": files,
        "file_count": len(files),
        "operation_count": operation_count,
        "interface_count": 0,
        "test_evidence_count": 0,
        "invariant_count": 0,
        "schema_contract_count": 0,
        "workflow_pin_count": 0,
    }
    _sealed(source_artifacts, "profile_digest")
    claim = {
        "claim_type": "operation",
        "name": "execute",
        "source_path": "src/module.py",
        "interpretation_status": "static_callable_signature_observed",
    }
    _sealed(claim, "claim_digest")
    structural_profile = {
        "schema": "kier73.structural-profile/0.1",
        "source": "README.md",
        "source_sha256": "c" * 64,
        "claims": {"operations": [claim], "invariants": [], "interfaces": []},
        "claim_counts": {"operations": 1, "invariants": 0, "interfaces": 0},
    }
    _sealed(structural_profile, "profile_digest")
    profile = {
        "repository": repository,
        "repository_role": role,
        "upstream_repository": upstream,
        "is_fork": is_fork,
        "license_spdx_id": license_id,
        "status": "observed",
        "visibility": "public",
        "readme_excerpt": f"{repository} describes its bounded computational role.",
        "readme_sha256": "d" * 64,
        "source_artifacts": source_artifacts,
        "structural_profile": structural_profile,
    }
    _sealed(profile, "observation_digest")
    return profile


def _make_epoch(root: Path, *, peer_count=28, tamper_exchange=False, role_mismatch=False, external_license_mismatch=False, include_intelligent_emulation=False):
    profiles = []
    for index in range(24):
        repository = (
            "Kier73/Intelligent-Emulation"
            if include_intelligent_emulation and index == 0
            else f"Kier73/core-{index:02d}"
        )
        role = "intelligent_emulation_runtime" if repository == "Kier73/Intelligent-Emulation" else "virtual_layer_project"
        profiles.append(_make_profile(
            repository, role, repository,
            license_id="MIT", is_fork=False, with_artifact=index != 23,
        ))
    for repository, role, upstream, license_id, is_fork in _external_profiles():
        if external_license_mismatch and repository == "Kier73/rea":
            license_id = "Apache-2.0"
        profiles.append(_make_profile(repository, role, upstream, license_id, is_fork, True))
    if peer_count < len(profiles):
        profiles = profiles[:peer_count]
    by_name = {profile["repository"]: profile for profile in profiles}
    exchanges = []
    ordered = list(by_name)
    for source in ordered:
        for recipient in ordered:
            if source == recipient:
                continue
            source_profile = by_name[source]
            target_profile = by_name[recipient]
            if role_mismatch and source == ordered[0] and recipient == ordered[1]:
                source_role = "wrong_role"
            else:
                source_role = source_profile["repository_role"]
            message = {
                "schema": EXCHANGE_SCHEMA,
                "kind": "directed_peer_exchange",
                "source": source,
                "recipient": recipient,
                "source_role": source_role,
                "recipient_role": target_profile["repository_role"],
                "source_observation_digest": source_profile["observation_digest"],
                "recipient_observation_digest": target_profile["observation_digest"],
                "signal": "shared_vocabulary_candidate",
                "shared_terms": ["virtual", "invariant"],
                "jaccard_similarity": 0.1,
                "interpretation_status": "lexical_candidate_only",
                "limitations": ["lexical overlap is not semantic equivalence"],
                "structural_relations": [],
                "contract_relations": [],
                "capability_handoffs": [],
            }
            if source == ordered[0] and recipient == ordered[1]:
                structural = {
                    "relation": "operation_to_invariant_candidate",
                    "source": source,
                    "target": recipient,
                    "source_claim_digest": "e" * 64,
                    "target_claim_digest": "f" * 64,
                    "shared_terms": ["operation"],
                    "overlap_count": 1,
                    "jaccard_similarity": 0.5,
                    "interpretation_status": "structural_lexical_candidate_only",
                }
                contract = {
                    "relation": "schema_contract_match_candidate",
                    "source": source,
                    "target": recipient,
                    "schema_id": "example.schema.v1",
                    "interpretation_status": "static_schema_contract_candidate_unverified",
                }
                handoff = {
                    "relation": "capability_handoff_candidate",
                    "source": source,
                    "target": recipient,
                    "capability": "bounded-read",
                    "interpretation_status": "capability_handoff_candidate_unverified",
                }
                message["structural_relations"].append(structural)
                message["contract_relations"].extend([contract, handoff])
                message["capability_handoffs"].append(handoff)
            _sealed(message, "exchange_digest")
            exchanges.append(message)

    source_counts = {
        "source_artifact_count": sum(p["source_artifacts"]["file_count"] for p in profiles),
        "source_operation_count": sum(p["source_artifacts"]["operation_count"] for p in profiles),
        "source_interface_count": 0,
        "source_test_evidence_count": 0,
        "source_invariant_count": 0,
        "source_schema_contract_count": 0,
        "source_workflow_pin_count": 0,
        "typed_claim_count": sum(sum(p["structural_profile"]["claim_counts"].values()) for p in profiles),
    }
    summary = {
        "schema": EXCHANGE_SCHEMA,
        "peer_count": len(profiles),
        "directed_exchange_count": len(exchanges),
        "observed_public_peers": len(profiles),
        "unavailable_peers": 0,
        "withheld_private_or_unknown_peers": 0,
        **source_counts,
        "lexical_candidate_count": sum(e["signal"] == "shared_vocabulary_candidate" for e in exchanges),
        "structural_candidate_count": sum(len(e["structural_relations"]) for e in exchanges),
        "contract_candidate_count": sum(len(e["contract_relations"]) for e in exchanges),
        "schema_reference_candidate_count": 0,
        "capability_handoff_candidate_count": sum(len(e["capability_handoffs"]) for e in exchanges),
        "capability_receipt_count": 0,
        "capability_receipt_rejected_count": 0,
        "capability_receipt_status": "not_configured",
        "claim_boundary": "Exchange and relation records are candidates, not semantic equivalence or verification.",
        "execution": {
            "source_commit": "1" * 40,
            "run_id": 12345,
            "run_url": "https://github.com/Kier73/In-Formation-Space/actions/runs/12345",
        },
    }
    _sealed(summary, "summary_digest")
    if tamper_exchange and exchanges:
        exchanges[0]["shared_terms"] = ["tampered"]
    observations_path = root / "observations.json"
    summary_path = root / "summary.json"
    exchanges_path = root / "exchanges.json"
    observations_path.write_text(json.dumps(profiles), encoding="utf-8")
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    exchanges_path.write_text(json.dumps(exchanges), encoding="utf-8")
    return observations_path, summary_path, exchanges_path, profiles, exchanges


class RepoSemanticMemoryTests(unittest.TestCase):
    def _source_receipt(self):
        return {
            "exchange_schema": "kier73.repository-exchange/0.3",
            "peer_count": 28,
            "directed_exchange_count": 756,
            "summary_digest": "a" * 64,
            "summary_sha256": "b" * 64,
            "observations_sha256": "c" * 64,
            "exchanges_sha256": "d" * 64,
            "claim_boundary": "Candidates are not verification.",
            "capability_receipt_count": 0,
            "capability_receipts_status": "not_configured",
            "capability_receipts_sha256": "e" * 64,
            "external_peer_roles": {
                "Kier73/math": {"repository_role": "mathematical_research_corpus", "upstream_repository": "openai/math", "license_spdx_id": "Apache-2.0", "is_fork": True},
                "Kier73/formal-math": {"repository_role": "formalized_mathematics", "upstream_repository": "anthropics/formal-math", "license_spdx_id": "Apache-2.0", "is_fork": True},
                "Kier73/formal-papers": {"repository_role": "formalized_papers_and_shared_library", "upstream_repository": "google-deepmind/formal-papers", "license_spdx_id": "Apache-2.0", "is_fork": True},
                "Kier73/rea": {"repository_role": "software_reverse_engineering_capability", "upstream_repository": "morluto/rea", "license_spdx_id": "MIT", "is_fork": True},
            },
        }

    def _record(self, document_id, repository, kind, evidence_class="source_observation", evidence_status="static_observed"):
        return {
            "document_id": document_id,
            "repository": repository,
            "repository_role": "virtual_layer_project",
            "upstream_repository": repository,
            "observation_digest": "e" * 64,
            "source_path": "src/module.py",
            "kind": kind,
            "evidence_class": evidence_class,
            "evidence_status": evidence_status,
            "interpretation_status": evidence_status,
            "content_sha256": "f" * 64,
        }

    def _write_index(self, directory: Path) -> None:
        vectors = np.asarray([[1.0, 0.0], [0.0, 1.0], [0.70710677, 0.70710677]], dtype="<f4")
        vector_bytes = vectors.tobytes(order="C")
        (directory / "vectors.f32le").write_bytes(vector_bytes)
        source = self._source_receipt()
        receipt_record = self._record(
            "c", "Kier73/temp", "capability_receipt",
            "content_addressed_capability_receipt",
            "content_addressed_receipt_verified_runner_unattested",
        )
        receipt_record.update({
            "release_tag": "temp-anf-capability-" + "a" * 24,
            "capability_receipt_sha256": "1" * 64,
            "capability_receipt_asset_sha256": "2" * 64,
            "capability_manifest_asset_sha256": "3" * 64,
            "producer_commit": "4" * 40,
            "producer_source_revision": "5" * 64,
            "producer_address_fingerprint": "6" * 64,
            "producer_model_fingerprint": "7" * 64,
            "producer_envelope_fingerprint": "8" * 64,
            "consumer_repository": "Kier73/Intelligent-Emulation",
            "consumer_operation": "boolean_evidence_to_genome",
            "heldout_count": 16,
            "verified_samples": 4,
        })
        records = [
            self._record("a", "owner/a", "operation"),
            self._record("b", "owner/b", "invariant"),
            receipt_record,
        ]
        manifest = {
            "schema": "agent-improv.repo-semantic-index.v2",
            "embedding_dimensions": 2,
            "vectors_file": "vectors.f32le",
            "vectors_sha256": hashlib.sha256(vector_bytes).hexdigest(),
            "document_count": len(records),
            "source": source,
            "records": records,
        }
        manifest_bytes = json.dumps(manifest, sort_keys=True, indent=2).encode("utf-8")
        (directory / "manifest.json").write_bytes(manifest_bytes)
        (directory / "build-receipt.json").write_text(json.dumps({
            "schema": "agent-improv.repo-semantic-index-build.v2",
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "vectors_sha256": manifest["vectors_sha256"],
            "source": source,
        }), encoding="utf-8")

    def test_load_and_rank_by_cosine_similarity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_index(root)
            memory = RepoSemanticMemory.load(root)
            results = memory.search([1.0, 0.0], top_k=2)
        self.assertEqual(results[0]["document_id"], "a")
        self.assertAlmostEqual(results[0]["cosine_similarity"], 1.0, places=6)
        self.assertEqual(results[1]["document_id"], "b")

    def test_vector_digest_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_index(root)
            (root / "vectors.f32le").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                RepoSemanticMemory.load(root)

    def test_build_receipt_binds_manifest_digest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_index(root)
            receipt = json.loads((root / "build-receipt.json").read_text())
            receipt["manifest_sha256"] = "0" * 64
            (root / "build-receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "manifest digest mismatch"):
                RepoSemanticMemory.load(root)

    def test_build_receipt_binds_source_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_index(root)
            receipt = json.loads((root / "build-receipt.json").read_text())
            receipt["source"]["summary_digest"] = "0" * 64
            (root / "build-receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "source receipt disagreement"):
                RepoSemanticMemory.load(root)

    def test_search_can_filter_evidence_classes_and_kinds(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_index(root)
            memory = RepoSemanticMemory.load(root)
            results = memory.search([1.0, 0.0], top_k=5, evidence_classes=["source_observation"], kinds=["operation"])
            empty = memory.search([1.0, 0.0], top_k=5, evidence_classes=["capability_handoff_candidate"])
            receipts = memory.search(
                [1.0, 0.0], top_k=5,
                evidence_classes=["content_addressed_capability_receipt"],
                kinds=["capability_receipt"],
            )
        self.assertEqual([item["document_id"] for item in results], ["a"])
        self.assertEqual(empty, [])
        self.assertEqual([item["document_id"] for item in receipts], ["c"])

    def test_content_addressed_capability_receipt_is_indexed_separately(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            observations, summary_path, exchanges, _, _ = _make_epoch(root)
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            summary["capability_receipt_count"] = 1
            summary["capability_receipt_rejected_count"] = 0
            summary.pop("summary_digest", None)
            _sealed(summary, "summary_digest")
            summary_path.write_text(json.dumps(summary), encoding="utf-8")
            tag = "temp-anf-capability-" + "a" * 24
            item = {
                "capability_id": "tempsynth.boolean_anf_to_intelligent_emulation_genome",
                "repository": "Kier73/Intelligent-Emulation",
                "tag": tag,
                "release_url": f"https://github.com/Kier73/Intelligent-Emulation/releases/tag/{tag}",
                "receipt_sha256": "1" * 64,
                "receipt_asset_sha256": "2" * 64,
                "manifest_asset_sha256": "3" * 64,
                "interpretation_status": "content_addressed_receipt_verified_runner_unattested",
                "producer": {
                    "repository": "Kier73/temp", "commit": "4" * 40,
                    "schema": "tempsynth.boolean-anf-source-ground.v2",
                    "source_revision": "5" * 64, "address_fingerprint": "6" * 64,
                    "model_fingerprint": "7" * 64, "envelope_fingerprint": "8" * 64,
                },
                "consumer": {
                    "repository": "Kier73/Intelligent-Emulation",
                    "operation": "boolean_evidence_to_genome", "dimension": 12,
                    "domain_size": 4096, "genome_system_id": "temp-boolean:test",
                },
                "verification": {
                    "heldout_passed": True, "heldout_count": 16,
                    "independent_genome_execution": True, "verified_samples": 4,
                },
                "limitations": ["Synthetic fixture; runner attestation absent."],
            }
            receipt_path = root / "capability_receipts.json"
            receipt_path.write_text(json.dumps({
                "provider": "github-release", "repository": "Kier73/Intelligent-Emulation",
                "status": "observed", "item_count": 1, "rejected_count": 0,
                "items": [item], "rejected": [],
            }), encoding="utf-8")
            documents, receipt = build_documents(observations, summary_path, exchanges, receipt_path)
        records = [entry["record"] for entry in documents]
        capability = [record for record in records if record["kind"] == "capability_receipt"]
        self.assertEqual(len(capability), 1)
        self.assertEqual(capability[0]["repository"], "Kier73/temp")
        self.assertEqual(capability[0]["consumer_repository"], "Kier73/Intelligent-Emulation")
        self.assertEqual(capability[0]["evidence_class"], "content_addressed_capability_receipt")
        self.assertEqual(capability[0]["evidence_status"], "content_addressed_receipt_verified_runner_unattested")
        self.assertEqual(capability[0]["verified_samples"], 4)
        self.assertEqual(receipt["capability_receipt_count"], 1)
        self.assertEqual(receipt["capability_receipt_rejected_count"], 0)
        self.assertEqual(receipt["document_kind_counts"]["capability_receipt"], 1)

    def test_tampered_capability_receipt_digest_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            observations, summary_path, exchanges, _, _ = _make_epoch(root)
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            summary["capability_receipt_count"] = 1
            summary.pop("summary_digest", None)
            _sealed(summary, "summary_digest")
            summary_path.write_text(json.dumps(summary), encoding="utf-8")
            tag = "temp-anf-capability-" + "a" * 24
            item = {
                "capability_id": "tempsynth.boolean_anf_to_intelligent_emulation_genome",
                "tag": tag,
                "release_url": f"https://github.com/Kier73/Intelligent-Emulation/releases/tag/{tag}",
                "receipt_sha256": "1" * 64, "receipt_asset_sha256": "invalid",
                "manifest_asset_sha256": "3" * 64,
                "interpretation_status": "content_addressed_receipt_verified_runner_unattested",
                "producer": {
                    "repository": "Kier73/temp", "commit": "4" * 40,
                    "schema": "tempsynth.boolean-anf-source-ground.v2",
                    "source_revision": "5" * 64, "address_fingerprint": "6" * 64,
                    "model_fingerprint": "7" * 64, "envelope_fingerprint": "8" * 64,
                },
                "consumer": {
                    "repository": "Kier73/Intelligent-Emulation",
                    "operation": "boolean_evidence_to_genome", "dimension": 12,
                    "domain_size": 4096, "genome_system_id": "temp-boolean:test",
                },
                "verification": {
                    "heldout_passed": True, "heldout_count": 16,
                    "independent_genome_execution": True, "verified_samples": 4,
                },
                "limitations": [],
            }
            receipt_path = root / "capability_receipts.json"
            receipt_path.write_text(json.dumps({
                "provider": "github-release", "repository": "Kier73/Intelligent-Emulation",
                "status": "observed", "item_count": 1, "rejected_count": 0,
                "items": [item], "rejected": [],
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "receipt_asset_sha256"):
                build_documents(observations, summary_path, exchanges, receipt_path)

    def test_tampered_capability_receipt_digest_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_index(root)
            manifest_path = root / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            receipt = next(record for record in manifest["records"] if record["kind"] == "capability_receipt")
            receipt["capability_receipt_sha256"] = "invalid"
            manifest_bytes = json.dumps(manifest, sort_keys=True, indent=2).encode("utf-8")
            manifest_path.write_bytes(manifest_bytes)
            build_receipt_path = root / "build-receipt.json"
            build_receipt = json.loads(build_receipt_path.read_text(encoding="utf-8"))
            build_receipt["manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()
            build_receipt_path.write_text(json.dumps(build_receipt), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid capability_receipt_sha256"):
                RepoSemanticMemory.load(root)

    def test_28_peer_epoch_indexes_sources_and_candidates_with_distinct_status(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            observations, summary, exchanges, profiles, exchange_records = _make_epoch(root)
            documents, receipt = build_documents(observations, summary, exchanges)
        records = [item["record"] for item in documents]
        self.assertEqual(receipt["profile_count"], 28)
        self.assertEqual(receipt["directed_exchange_count"], 756)
        self.assertEqual(receipt["external_peer_count"], 4)
        self.assertEqual(receipt["document_kind_counts"]["exchange_candidate"], 756)
        self.assertEqual(receipt["document_kind_counts"]["structural_relation_candidate"], 1)
        self.assertEqual(receipt["document_kind_counts"]["contract_relation_candidate"], 1)
        self.assertEqual(receipt["document_kind_counts"]["capability_handoff_candidate"], 1)
        self.assertTrue(all("observation_digest" in record for record in records))
        exchange_record = next(record for record in records if record["kind"] == "exchange_candidate")
        self.assertEqual(exchange_record["evidence_status"], "lexical_candidate_only")
        self.assertEqual(exchange_record["interpretation_status"], "lexical_candidate_only")
        self.assertIn("recipient_repository", exchange_record)
        fallback = next(record for record in records if record["kind"] == "readme_excerpt")
        self.assertEqual(fallback["evidence_class"], "readme_claim")
        self.assertEqual(fallback["evidence_status"], "readme_excerpt_only")

    def test_verified_capability_receipt_is_indexed_as_separate_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            observations, summary_path, exchanges_path, profiles, _ = _make_epoch(
                root, include_intelligent_emulation=True
            )
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            tag = "temp-anf-capability-" + "1" * 24
            item = {
                "provider": "github-release",
                "repository": "Kier73/Intelligent-Emulation",
                "tag": tag,
                "release_url": f"https://github.com/Kier73/Intelligent-Emulation/releases/tag/{tag}",
                "capability_id": "tempsynth.boolean_anf_to_intelligent_emulation_genome",
                "receipt_sha256": "a" * 64,
                "receipt_asset_sha256": "b" * 64,
                "manifest_asset_sha256": "c" * 64,
                "producer": {
                    "repository": "Kier73/temp",
                    "commit": "d" * 40,
                    "schema": "tempsynth.boolean-anf-source-ground.v2",
                    "address_fingerprint": "e" * 64,
                    "model_fingerprint": "f" * 64,
                    "envelope_fingerprint": "1" * 64,
                },
                "consumer": {
                    "repository": "Kier73/Intelligent-Emulation",
                    "operation": "boolean_evidence_to_genome",
                    "dimension": 12,
                    "domain_size": 4096,
                },
                "verification": {
                    "heldout_passed": True,
                    "heldout_count": 16,
                    "verified_samples": 4,
                    "independent_genome_execution": True,
                },
                "limitations": ["synthetic source fixture", "runner not cryptographically attested"],
                "interpretation_status": "content_addressed_receipt_verified_runner_unattested",
            }
            receipt_index = {
                "provider": "github-release",
                "status": "observed",
                "items": [item],
                "item_count": 1,
                "rejected_count": 0,
            }
            receipt_path = root / "capability_receipts.json"
            receipt_path.write_text(json.dumps(receipt_index), encoding="utf-8")
            summary["capability_receipt_count"] = 1
            summary["capability_receipt_rejected_count"] = 0
            summary["capability_receipt_status"] = "observed"
            summary.pop("summary_digest", None)
            _sealed(summary, "summary_digest")
            summary_path.write_text(json.dumps(summary), encoding="utf-8")

            documents, source_receipt = build_documents(
                observations, summary_path, exchanges_path, receipt_path
            )

        records = [entry["record"] for entry in documents]
        receipt_record = next(record for record in records if record["kind"] == "capability_receipt")
        self.assertEqual(receipt_record["evidence_class"], "verified_capability_receipt")
        self.assertEqual(receipt_record["interpretation_status"],
                         "content_addressed_receipt_verified_runner_unattested")
        self.assertEqual(receipt_record["producer_repository"], "Kier73/temp")
        self.assertEqual(receipt_record["consumer_operation"], "boolean_evidence_to_genome")
        self.assertEqual(source_receipt["capability_receipt_count"], 1)
        self.assertEqual(source_receipt["capability_receipts_status"], "observed")
        self.assertEqual(source_receipt["verified_capability_receipt_document_count"], 1)

    def test_semantic_memory_can_filter_verified_capability_receipts(self):
        record = self._record(
            "receipt-document", "Kier73/Intelligent-Emulation", "capability_receipt",
            "verified_capability_receipt", "content_addressed_receipt_verified_runner_unattested",
        )
        tag = "temp-anf-capability-" + "1" * 24
        record.update({
            "capability_receipt_sha256": "a" * 64,
            "capability_receipt_asset_sha256": "b" * 64,
            "capability_manifest_asset_sha256": "c" * 64,
            "capability_receipts_file_sha256": "d" * 64,
            "producer_commit": "e" * 40,
            "capability_release_url": f"https://github.com/Kier73/Intelligent-Emulation/releases/tag/{tag}",
        })
        source = self._source_receipt()
        source["capability_receipt_count"] = 1
        source["capability_receipts_status"] = "observed"
        manifest = {
            "schema": "agent-improv.repo-semantic-index.v2",
            "source": source,
            "embedding_dimensions": 2,
            "document_count": 1,
        }
        memory = RepoSemanticMemory([record], np.asarray([[1.0, 0.0]], dtype=np.float32), manifest)
        results = memory.search(
            [1.0, 0.0], top_k=1,
            evidence_classes=["verified_capability_receipt"],
            kinds=["capability_receipt"],
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["capability_release_url"], record["capability_release_url"])

    def test_repeated_observations_receive_distinct_stable_document_ids(self):
        records = [
            {"document_id": "same"},
            {"document_id": "same"},
            {"document_id": "other"},
            {"document_id": "same"},
        ]
        collisions = _assign_unique_document_ids(records)
        identifiers = [record["document_id"] for record in records]
        self.assertEqual(collisions, 2)
        self.assertEqual(len(set(identifiers)), len(records))
        self.assertEqual(records[1]["document_id_collision_index"], 1)
        self.assertEqual(records[3]["document_id_collision_index"], 2)
        repeated = [{"document_id": "same"} for _ in range(3)]
        _assign_unique_document_ids(repeated)
        self.assertEqual(
            identifiers[:2],
            [record["document_id"] for record in repeated[:2]],
        )

    def test_stale_25_peer_epoch_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            observations, summary, exchanges, _, _ = _make_epoch(root, peer_count=25)
            with self.assertRaisesRegex(ValueError, "expected exactly 28 peers"):
                build_documents(observations, summary, exchanges)

    def test_tampered_exchange_digest_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            observations, summary, exchanges, _, _ = _make_epoch(root, tamper_exchange=True)
            with self.assertRaisesRegex(ValueError, "exchange digest mismatch"):
                build_documents(observations, summary, exchanges)

    def test_exchange_role_mismatch_is_rejected_even_with_valid_message_digest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            observations, summary, exchanges, profiles, exchange_records = _make_epoch(root, role_mismatch=True)
            exchange_records[0]["exchange_digest"] = _digest({k:v for k,v in exchange_records[0].items() if k != "exchange_digest"})
            exchanges.write_text(json.dumps(exchange_records), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "source role does not match"):
                build_documents(observations, summary, exchanges)

    def test_external_license_provenance_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            observations, summary, exchanges, _, _ = _make_epoch(root, external_license_mismatch=True)
            with self.assertRaisesRegex(ValueError, "unexpected license_spdx_id"):
                build_documents(observations, summary, exchanges)

    def test_invalid_queries_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_index(root)
            memory = RepoSemanticMemory.load(root)
        with self.assertRaisesRegex(ValueError, "dimension mismatch"):
            memory.search([1.0], top_k=1)
        with self.assertRaisesRegex(ValueError, "zero norm"):
            memory.search([0.0, 0.0], top_k=1)
        with self.assertRaisesRegex(ValueError, "top_k"):
            memory.search([1.0, 0.0], top_k=0)


if __name__ == "__main__":
    unittest.main()
