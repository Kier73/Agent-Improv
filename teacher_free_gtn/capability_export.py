"""Unified Capability Protocol (`vl.capability-envelope.v1`) exporter for Agent Improv.

Exports deterministic, SHA-256-sealed 15-key capability manifests under
`capabilities/<identity>.capability.json` matching the exact shared contract
validated fail-closed by `The Virtual Layer`'s `vl.capability_protocol.CapabilityResolver`.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

CAPABILITY_ENVELOPE_SCHEMA = "vl.capability-envelope.v1"
CONTRACT_SCHEMA_DEFAULT = "vl.contract.v1"
SOURCE_REPOSITORY = "Agent Improv"
BASE_SOURCE_REVISION = "fa419ebb922f290f075e9c57256c4963a2f1dad2"
MANIFEST_CREATED_AT = "2026-12-28T19:49:33Z"

_JSON_SCHEMA_TO_FIELD_TYPE: dict[str, str] = {
    "integer": "int",
    "string": "str",
    "boolean": "bool",
    "array": "list",
    "object": "dict",
    "any": "any",
}


def _canonicalize_contract(contract: dict[str, Any], *, is_output: bool) -> dict[str, Any]:
    """Attach canonical dual-conformant (TVL + IFS) typed contract metadata without dropping JSON-Schema."""
    out = copy.deepcopy(contract)
    out.setdefault("schema", CONTRACT_SCHEMA_DEFAULT)
    out.setdefault("media_type", "application/json")
    field_key = "provided_fields" if is_output else "required_fields"
    inv_key = "guaranteed_invariants" if is_output else "required_invariants"
    req_fields = list(out.get("required", []))
    out.setdefault(field_key, req_fields)
    props = out.get("properties") or {}
    field_types: dict[str, str] = {}
    for pname, pspec in props.items():
        raw_t = pspec.get("type") if isinstance(pspec, dict) else "any"
        field_types[pname] = _JSON_SCHEMA_TO_FIELD_TYPE.get(str(raw_t), "any")
    for fname in out[field_key]:
        field_types.setdefault(fname, "any")
    out["field_types"] = dict(sorted(field_types.items()))
    out.setdefault(inv_key, [])
    return out


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_envelope_bytes(envelope: dict[str, Any], *, exclude_digest: bool = False) -> bytes:
    payload = copy.deepcopy(envelope)
    if exclude_digest:
        prov = payload.get("provenance")
        if isinstance(prov, dict):
            prov.pop("envelope_sha256", None)
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def compute_envelope_sha256(envelope: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_envelope_bytes(envelope, exclude_digest=True)).hexdigest()


def _seal(envelope: dict[str, Any], repo_root: Path) -> dict[str, Any]:
    out = copy.deepcopy(envelope)
    out["input_contract"] = _canonicalize_contract(out["input_contract"], is_output=False)
    out["output_contract"] = _canonicalize_contract(out["output_contract"], is_output=True)
    for art in out["executable_artifacts"]:
        art_path = (repo_root / art["path"]).resolve()
        if not art_path.is_file():
            raise FileNotFoundError(f"Missing capability artifact: {art_path}")
        art["sha256"] = file_sha256(art_path)
    out["provenance"]["digest_algorithm"] = "sha256"
    out["provenance"].pop("envelope_sha256", None)
    out["provenance"]["envelope_sha256"] = compute_envelope_sha256(out)
    return out


def build_capability_envelopes(
    repo_root: Path,
    *,
    source_revision: str = BASE_SOURCE_REVISION,
) -> list[dict[str, Any]]:
    """Construct and SHA-256-seal Agent Improv's teacher-free GTN & polyploid capabilities."""
    root = Path(repo_root).resolve()

    cap_self_improve: dict[str, Any] = {
        "schema": CAPABILITY_ENVELOPE_SCHEMA,
        "identity": "agent-improv.gtn.teacher-free-self-improve",
        "version": "1.0.0",
        "source_repository": SOURCE_REPOSITORY,
        "source_revision": source_revision,
        "intention": {
            "goal": "Acquire targeted compressed GTN1 loci (< 2% bytes) over HTTP-206 with strong-ETag pinning and synthesize a compact (< 64 KB) zero-float Triple-Master-Sealed GTNP1 self-improvement patch with zero BF16 weights and fail-closed adversarial rollback",
            "domain": "teacher-free-compressed-self-improvement",
            "operations": [
                "acquire_remote_http206_gtn_slices",
                "synthesize_zero_float_q16_gtnp1_patch",
                "verify_rollback_and_bit_exact_parity",
            ],
            "tags": [
                "teacher-free",
                "zero-bf16",
                "zero-float",
                "gtn1",
                "gtnp1",
                "http-206",
                "self-improvement",
                "fail-closed-rollback",
            ],
        },
        "input_contract": {
            "type": "object",
            "required": ["domain"],
            "additional_properties": False,
            "properties": {
                "domain": {"type": "string", "enum": ["domain_a", "domain_b"]},
                "k_cone": {"type": "integer", "minimum": 1, "maximum": 6},
                "k_con": {"type": "integer", "minimum": 0, "maximum": 8},
                "n_steps": {"type": "integer", "minimum": 1, "maximum": 32},
                "max_patch_bytes": {"type": "integer", "minimum": 4096, "maximum": 65536},
            },
        },
        "output_contract": {
            "type": "object",
            "required": [
                "zero_float_verified",
                "zero_bf16_verified",
                "domain",
                "bytes_fetched",
                "total_model_bytes",
                "acquisition_ratio_ppm",
                "full_get_requests",
                "patch_bytes",
                "patch_sha256",
                "target_locus_sha256",
                "baseline_mrr_ppm",
                "improved_mrr_ppm",
                "mrr_gain_ppm",
                "adversarial_rollback_verified",
                "bit_exact_parity_verified",
            ],
            "additional_properties": False,
            "properties": {
                "zero_float_verified": {"type": "boolean"},
                "zero_bf16_verified": {"type": "boolean"},
                "domain": {"type": "string"},
                "bytes_fetched": {"type": "integer", "minimum": 1},
                "total_model_bytes": {"type": "integer", "minimum": 1},
                "acquisition_ratio_ppm": {"type": "integer", "minimum": 1, "maximum": 20000},
                "full_get_requests": {"type": "integer", "minimum": 0, "maximum": 0},
                "patch_bytes": {"type": "integer", "minimum": 128, "maximum": 65536},
                "patch_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                "target_locus_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                "baseline_mrr_ppm": {"type": "integer", "minimum": 0, "maximum": 1000000},
                "improved_mrr_ppm": {"type": "integer", "minimum": 0, "maximum": 1000000},
                "mrr_gain_ppm": {"type": "integer", "minimum": 1},
                "adversarial_rollback_verified": {"type": "boolean"},
                "bit_exact_parity_verified": {"type": "boolean"},
            },
        },
        "invariants": [
            {
                "id": "sub_2_percent_http206_transfer",
                "description": "Remote GTN1 acquisition transfers strictly less than 20,000 ppm (2%) of total model bytes",
                "field": "acquisition_ratio_ppm",
                "op": "lt",
                "value": 20000,
            },
            {
                "id": "zero_full_file_gets",
                "description": "Zero HTTP 200 full-object GET requests allowed",
                "field": "full_get_requests",
                "op": "eq",
                "value": 0,
            },
            {
                "id": "compact_sub_64kb_gtnp1_patch",
                "description": "Triple-Master-Sealed GTNP1 patch is strictly <= 65,536 bytes (64 KiB)",
                "field": "patch_bytes",
                "op": "le",
                "value": 65536,
            },
            {
                "id": "strict_held_out_mrr_gain",
                "description": "Held-out retrieval MRR strictly improves over frozen compressed baseline",
                "field": "improved_mrr_ppm",
                "op": "field_gt_field",
                "other_field": "baseline_mrr_ppm",
            },
            {
                "id": "gtnp1_patch_digest_verified",
                "description": "Synthesized GTNP1 patch digest is a valid 64-hex SHA-256",
                "field": "patch_sha256",
                "op": "sha256_hex",
            },
            {
                "id": "adversarial_rollback_verified",
                "description": "Adversarial degrading candidate is rejected fail-closed with bit-identical rollback",
                "field": "adversarial_rollback_verified",
                "op": "eq",
                "value": True,
            },
            {
                "id": "zero_float_and_zero_bf16",
                "description": "Engine runs strictly zero-float with zero BF16 weight access",
                "field": "zero_float_verified",
                "op": "eq",
                "value": True,
            },
            {
                "id": "bit_exact_substrate_parity",
                "description": "Pure-integer Q16.16 core matches VLD GTNP1 and full GtnRibosome with 0 LSB drift",
                "field": "bit_exact_parity_verified",
                "op": "eq",
                "value": True,
            },
        ],
        "dependencies": [
            {
                "identity": "vld.gtn.delta-patch-repair",
                "version_constraint": ">=1.0.0,<2.0.0",
            }
        ],
        "executable_artifacts": [
            {
                "id": "remote_teacher_free_self_improve_entrypoint",
                "kind": "python_callable",
                "path": "teacher_free_gtn/remote_gtn_pipeline.py",
                "sha256": "0" * 64,
                "entrypoint": "teacher_free_gtn.remote_gtn_pipeline:capability_remote_teacher_free_self_improve",
                "pythonpath": ["."],
            },
            {
                "id": "q16_zero_float_core_module",
                "kind": "python_module",
                "path": "teacher_free_gtn/q16_self_improve_core.py",
                "sha256": "0" * 64,
                "entrypoint": "teacher_free_gtn.q16_self_improve_core",
                "pythonpath": ["."],
            },
        ],
        "verification_evidence": {
            "status": "verified",
            "passed": True,
            "failed_count": 0,
            "protocol": "Zero-Float Q16.16 Teacher-Free GTNP1 + HTTP-206 Rollback Audit",
            "suite": "tests/test_teacher_free_gtn_polyploid.py",
            "zero_float_ast_audited": True,
            "zero_bf16_verified": True,
            "seal_format": "GTNP1-SL2-Val5-SHA256",
        },
        "resource_requirements": {
            "max_memory_bytes": 536870912,
            "max_bytes_transferred": 4194304,
            "max_wall_seconds": 60,
            "network_policy": "loopback_only",
            "requires_gpu": False,
            "requires_native_rust": False,
            "deterministic": True,
        },
        "compatibility": {
            "envelope_schema": CAPABILITY_ENVELOPE_SCHEMA,
            "python": ">=3.11.0,<4.0.0",
            "platforms": ["windows", "linux", "darwin"],
            "delta_patch_format": "GTNP1",
            "zero_float_runtime": True,
        },
        "provenance": {
            "author": "Agent Improv",
            "created_at": MANIFEST_CREATED_AT,
            "producer": "teacher_free_gtn.capability_export",
            "source_repository": SOURCE_REPOSITORY,
            "source_revision": source_revision,
            "digest_algorithm": "sha256",
        },
    }

    cap_polyploid: dict[str, Any] = {
        "schema": CAPABILITY_ENVELOPE_SCHEMA,
        "identity": "agent-improv.gtn.polyploid-zero-forgetting",
        "version": "1.0.0",
        "source_repository": SOURCE_REPOSITORY,
        "source_revision": source_revision,
        "intention": {
            "goal": "Compose two disjoint teacher-free GTNP1 domain skill patches into a compact (< 64 KB) polyploid cartridge via SAVCE Gate-2a MGS2 orthogonal subspace projection with zero forgetting, refusing naive Sheaf H^1 overlap and adversarial regressions fail-closed",
            "domain": "polyploid-zero-forgetting-compounding",
            "operations": [
                "synthesize_disjoint_skill_patches",
                "compose_gate2a_orthogonal_polyploid_cartridge",
                "audit_naive_vs_orthogonal_forgetting",
                "verify_fail_closed_rollback_and_parity",
            ],
            "tags": [
                "polyploid",
                "zero-forgetting",
                "savce-gate-2a",
                "sheaf-h1",
                "orthogonal-subspace",
                "gtnp1",
                "zero-float",
                "teacher-free",
            ],
        },
        "input_contract": {
            "type": "object",
            "required": [],
            "additional_properties": False,
            "properties": {
                "k_cone": {"type": "integer", "minimum": 1, "maximum": 4},
                "k_con": {"type": "integer", "minimum": 1, "maximum": 6},
                "n_steps": {"type": "integer", "minimum": 1, "maximum": 32},
                "max_patch_bytes": {"type": "integer", "minimum": 4096, "maximum": 65536},
                "max_overlap_ppm": {"type": "integer", "minimum": 1000, "maximum": 100000},
            },
        },
        "output_contract": {
            "type": "object",
            "required": [
                "zero_float_verified",
                "zero_bf16_verified",
                "bytes_fetched",
                "total_model_bytes",
                "acquisition_ratio_ppm",
                "full_get_requests",
                "composed_patch_bytes",
                "composed_patch_sha256",
                "baseline_a_mrr_ppm",
                "skill_a_mrr_ppm",
                "naive_ab_a_mrr_ppm",
                "polyploid_ab_a_mrr_ppm",
                "baseline_b_mrr_ppm",
                "polyploid_ab_b_mrr_ppm",
                "pool_ab_baseline_mrr_ppm",
                "pool_ab_polyploid_mrr_ppm",
                "naive_forgetting_on_a_ppm",
                "orth_forgetting_on_a_ppm",
                "naive_gate2a_max_cos_ppm",
                "orth_gate2a_max_cos_ppm",
                "naive_sheaf_h1_refused",
                "adversarial_rollback_verified",
                "bit_exact_parity_verified",
            ],
            "additional_properties": False,
            "properties": {
                "zero_float_verified": {"type": "boolean"},
                "zero_bf16_verified": {"type": "boolean"},
                "bytes_fetched": {"type": "integer", "minimum": 1},
                "total_model_bytes": {"type": "integer", "minimum": 1},
                "acquisition_ratio_ppm": {"type": "integer", "minimum": 1, "maximum": 20000},
                "full_get_requests": {"type": "integer", "minimum": 0, "maximum": 0},
                "composed_patch_bytes": {"type": "integer", "minimum": 128, "maximum": 65536},
                "composed_patch_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                "baseline_a_mrr_ppm": {"type": "integer", "minimum": 0, "maximum": 1000000},
                "skill_a_mrr_ppm": {"type": "integer", "minimum": 0, "maximum": 1000000},
                "naive_ab_a_mrr_ppm": {"type": "integer", "minimum": 0, "maximum": 1000000},
                "polyploid_ab_a_mrr_ppm": {"type": "integer", "minimum": 0, "maximum": 1000000},
                "baseline_b_mrr_ppm": {"type": "integer", "minimum": 0, "maximum": 1000000},
                "polyploid_ab_b_mrr_ppm": {"type": "integer", "minimum": 0, "maximum": 1000000},
                "pool_ab_baseline_mrr_ppm": {"type": "integer", "minimum": 0, "maximum": 1000000},
                "pool_ab_polyploid_mrr_ppm": {"type": "integer", "minimum": 0, "maximum": 1000000},
                "naive_forgetting_on_a_ppm": {"type": "integer", "minimum": 0},
                "orth_forgetting_on_a_ppm": {"type": "integer", "minimum": 0, "maximum": 5000},
                "naive_gate2a_max_cos_ppm": {"type": "integer", "minimum": 0, "maximum": 1000000},
                "orth_gate2a_max_cos_ppm": {"type": "integer", "minimum": 0, "maximum": 50000},
                "naive_sheaf_h1_refused": {"type": "boolean"},
                "adversarial_rollback_verified": {"type": "boolean"},
                "bit_exact_parity_verified": {"type": "boolean"},
            },
        },
        "invariants": [
            {
                "id": "sub_2_percent_http206_transfer",
                "description": "Remote GTN1 acquisition transfers strictly < 2% of total bytes with 0 full GETs",
                "field": "acquisition_ratio_ppm",
                "op": "lt",
                "value": 20000,
            },
            {
                "id": "zero_full_file_gets",
                "description": "Zero HTTP 200 full-object GET requests allowed",
                "field": "full_get_requests",
                "op": "eq",
                "value": 0,
            },
            {
                "id": "compact_composed_polyploid_cartridge",
                "description": "Single-pass composed polyploid GTNP1 cartridge stays <= 65,536 bytes (64 KiB)",
                "field": "composed_patch_bytes",
                "op": "le",
                "value": 65536,
            },
            {
                "id": "gate2a_orthogonal_subspace_isolation",
                "description": "Gate-2a MGS2 orthogonalized Skill B has strictly lower factor overlap than naive Skill B",
                "field": "orth_gate2a_max_cos_ppm",
                "op": "field_lt_field",
                "other_field": "naive_gate2a_max_cos_ppm",
            },
            {
                "id": "bounded_or_zero_forgetting_on_skill_a",
                "description": "Polyploid Gate-2a composition preserves Skill A with <= 5,000 ppm forgetting (0 ppm on EG2)",
                "field": "orth_forgetting_on_a_ppm",
                "op": "le",
                "value": 5000,
            },
            {
                "id": "polyploid_beats_baseline_on_both_domains",
                "description": "Polyploid cartridge strictly outperforms baseline on Domain A, Domain B, and Pooled AB",
                "field": "pool_ab_polyploid_mrr_ppm",
                "op": "field_gt_field",
                "other_field": "pool_ab_baseline_mrr_ppm",
            },
            {
                "id": "naive_sheaf_h1_obstruction_refused",
                "description": "Naive unprojected summation is refused fail-closed by Sheaf H^1 / Gate-2a verifier",
                "field": "naive_sheaf_h1_refused",
                "op": "eq",
                "value": True,
            },
            {
                "id": "adversarial_rollback_verified",
                "description": "Adversarial degrading patch is refused and active cartridge preserved bit-identically",
                "field": "adversarial_rollback_verified",
                "op": "eq",
                "value": True,
            },
            {
                "id": "composed_patch_digest_verified",
                "description": "Composed GTNP1 cartridge digest is a valid 64-hex SHA-256",
                "field": "composed_patch_sha256",
                "op": "sha256_hex",
            },
        ],
        "dependencies": [
            {
                "identity": "agent-improv.gtn.teacher-free-self-improve",
                "version_constraint": ">=1.0.0,<2.0.0",
            }
        ],
        "executable_artifacts": [
            {
                "id": "polyploid_zero_forgetting_entrypoint",
                "kind": "python_callable",
                "path": "teacher_free_gtn/remote_gtn_pipeline.py",
                "sha256": "0" * 64,
                "entrypoint": "teacher_free_gtn.remote_gtn_pipeline:capability_polyploid_zero_forgetting_compose",
                "pythonpath": ["."],
            },
            {
                "id": "q16_zero_float_core_module",
                "kind": "python_module",
                "path": "teacher_free_gtn/q16_self_improve_core.py",
                "sha256": "0" * 64,
                "entrypoint": "teacher_free_gtn.q16_self_improve_core",
                "pythonpath": ["."],
            },
        ],
        "verification_evidence": {
            "status": "verified",
            "passed": True,
            "failed_count": 0,
            "protocol": "Zero-Float Q16.16 Polyploid Gate-2a MGS2 + HTTP-206 Rollback Audit",
            "suite": "tests/test_teacher_free_gtn_polyploid.py",
            "zero_float_ast_audited": True,
            "zero_bf16_verified": True,
            "gate2a_sheaf_h1_verified": True,
        },
        "resource_requirements": {
            "max_memory_bytes": 536870912,
            "max_bytes_transferred": 4194304,
            "max_wall_seconds": 60,
            "network_policy": "loopback_only",
            "requires_gpu": False,
            "requires_native_rust": False,
            "deterministic": True,
        },
        "compatibility": {
            "envelope_schema": CAPABILITY_ENVELOPE_SCHEMA,
            "python": ">=3.11.0,<4.0.0",
            "platforms": ["windows", "linux", "darwin"],
            "delta_patch_format": "GTNP1",
            "zero_float_runtime": True,
        },
        "provenance": {
            "author": "Agent Improv",
            "created_at": MANIFEST_CREATED_AT,
            "producer": "teacher_free_gtn.capability_export",
            "source_repository": SOURCE_REPOSITORY,
            "source_revision": source_revision,
            "digest_algorithm": "sha256",
        },
    }

    return [_seal(cap_self_improve, root), _seal(cap_polyploid, root)]


def export_capability_manifests(
    repo_root: Path,
    *,
    source_revision: str = BASE_SOURCE_REVISION,
) -> list[Path]:
    """Write all sealed `capabilities/<identity>.capability.json` files with LF endings."""
    root = Path(repo_root).resolve()
    cap_dir = root / "capabilities"
    cap_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for env in build_capability_envelopes(root, source_revision=source_revision):
        out_path = cap_dir / f"{env['identity']}.capability.json"
        text = json.dumps(env, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
        out_path.write_bytes(text.encode("utf-8"))
        written.append(out_path)
    return written


if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[1]
    for p in export_capability_manifests(repo):
        print(f"Exported {p}")
