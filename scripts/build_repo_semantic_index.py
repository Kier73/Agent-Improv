"""Build a CPU Gemma semantic index from the latest 25-peer source observations."""
from __future__ import annotations

import hashlib
import json
import os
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
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")


def as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def build_documents(observations_path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    root = json.loads(observations_path.read_text(encoding="utf-8"))
    if isinstance(root, list):
        profiles = root
    elif isinstance(root, dict):
        profiles = [
            value for value in root.values()
            if isinstance(value, dict) and isinstance(value.get("repository"), str)
        ]
    else:
        raise ValueError("observations.json must contain repository profiles")

    records = []
    texts = []
    artifact_count = 0

    def add(repository: str, source_path: str, kind: str, status: str | None, text: str) -> None:
        text = text.strip()
        if not text:
            return
        content_bytes = text.encode("utf-8")
        doc_id = hashlib.sha256(
            f"{repository}\0{source_path}\0{kind}\0{len(records)}".encode("utf-8")
        ).hexdigest()[:24]
        records.append({
            "document_id": doc_id,
            "repository": repository,
            "source_path": source_path,
            "kind": kind,
            "source_status": status,
            "content_sha256": sha256_bytes(content_bytes),
        })
        texts.append(text)

    for profile in sorted(profiles, key=lambda item: item["repository"]):
        repository = profile["repository"]
        source_bundle = profile.get("source_artifacts") or {}
        files = sorted(
            as_list(source_bundle.get("files")),
            key=lambda item: item.get("path") or "",
        )
        for artifact in files:
            artifact_count += 1
            source_path = artifact.get("path") or "unknown"
            artifact_kind = artifact.get("artifact_kind") or "unknown"
            counts = artifact.get("counts") or {}
            base = (
                f"Artifact kind: {artifact_kind}. "
                f"Operations: {counts.get('operations', 0)}. "
                f"Invariants: {counts.get('invariants', 0)}. "
                f"Interfaces: {counts.get('interfaces', 0)}. "
                f"Test evidence: {counts.get('test_evidence', 0)}."
            )
            add(repository, source_path, "artifact_summary", artifact.get("parser"), base)

            for item in as_list(artifact.get("operations")):
                text = (
                    f"Source operation: {item.get('name', '')}. "
                    f"Parameters: {', '.join(str(value) for value in (item.get('parameters') or []))}. "
                    f"Returns: {item.get('return_annotation') or 'unspecified'}. "
                    f"Description: {item.get('docstring_excerpt') or 'No docstring excerpt.'}. "
                    f"Assertions: {item.get('assertion_count', 0)}."
                )
                add(repository, source_path, "operation", item.get("source_status"), text)

            for item in as_list(artifact.get("invariants")):
                text = (
                    f"Source invariant: {item.get('expression', '')}. "
                    f"Kind: {item.get('kind', 'unspecified')}."
                )
                add(repository, source_path, "invariant", item.get("source_status"), text)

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
                add(repository, source_path, "interface", item.get("source_status"), text)

            for item in as_list(artifact.get("test_evidence")):
                text = (
                    f"Test evidence: {item.get('test_name', '')}. "
                    f"Assertion count: {item.get('assertion_count', 0)}."
                )
                add(repository, source_path, "test_evidence", item.get("source_status"), text)

            for item in as_list(artifact.get("workflow_pins")):
                text = (
                    f"Workflow dependency evidence in {item.get('workflow_path', '')}. "
                    f"Pinned reference present: {bool(item.get('pinned_ref'))}."
                )
                add(repository, source_path, "workflow_dependency", item.get("source_status"), text)

            for schema_id in sorted(as_list(artifact.get("schema_ids"))):
                add(
                    repository,
                    source_path,
                    "schema",
                    "static_schema_id_observed",
                    f"Schema identifier: {schema_id}.",
                )

        # A peer may be present in the exchange before its source sampler has
        # produced typed artifacts. Preserve its bounded README observation as
        # a lower-confidence fallback instead of silently dropping that peer.
        if not any(record["repository"] == repository for record in records):
            readme_excerpt = profile.get("readme_excerpt")
            if isinstance(readme_excerpt, str) and readme_excerpt.strip():
                add(
                    repository,
                    "README.md#observed-excerpt",
                    "readme_excerpt",
                    "readme_excerpt_only",
                    f"Repository README excerpt (not runtime-verified): {readme_excerpt}",
                )
                readme_sha256 = profile.get("readme_sha256")
                if (
                    isinstance(readme_sha256, str)
                    and len(readme_sha256) == 64
                    and all(character in "0123456789abcdef" for character in readme_sha256)
                ):
                    records[-1]["source_sha256"] = readme_sha256

    repositories = {profile["repository"] for profile in profiles}
    indexed_repositories = {record["repository"] for record in records}
    if len(repositories) < 25:
        raise ValueError(f"expected at least 25 unique peer profiles, received {len(repositories)}")
    if indexed_repositories != repositories:
        raise ValueError("every peer must contribute at least one semantic document")
    if not records:
        raise ValueError("source observations produced no semantic documents")

    receipt = {
        "profile_count": len(profiles),
        "artifact_count": artifact_count,
        "document_count": len(records),
        "documents_by_repository": {
            repository: sum(1 for record in records if record["repository"] == repository)
            for repository in sorted(repositories)
        },
        "observations_sha256": sha256_bytes(observations_path.read_bytes()),
        "document_kind_counts": {
            kind: sum(1 for record in records if record["kind"] == kind)
            for kind in sorted({record["kind"] for record in records})
        },
        "content_policy": "source-derived descriptions; repository and path are metadata, not embedded text",
    }
    return [{"record": record, "text": text} for record, text in zip(records, texts)], receipt


def main() -> None:
    torch.set_num_threads(2)
    torch.set_grad_enabled(False)
    if torch.cuda.is_available():
        raise RuntimeError("semantic index build must run on CPU")

    observations_path = Path(os.environ["IFS_OBSERVATIONS_PATH"])
    tokenizer_path = Path(os.environ["AGENT_IMPROV_TOKENIZER_PATH"])
    output_dir = Path(os.environ.get("REPO_SEMANTIC_INDEX_DIR", "repo-semantic-index"))
    output_dir.mkdir(parents=True, exist_ok=True)

    tokenizer_sha256 = sha256_bytes(tokenizer_path.read_bytes())
    expected_tokenizer_sha256 = "4d777ef5bdc1aa36227abdfb77c3e49e7b9c892d16e1b6bda41c393504828be4"
    if tokenizer_sha256 != expected_tokenizer_sha256:
        raise RuntimeError("tokenizer digest does not match pinned EmbeddingGemma 2 revision")

    documents, source_receipt = build_documents(observations_path)
    source_receipt["ledger_epoch_path"] = os.environ.get("IFS_EPOCH_PATH")
    source_receipt["ledger_commit"] = os.environ.get("IFS_LEDGER_COMMIT")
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
        "schema": "agent-improv.repo-semantic-index.v1",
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
        "schema": "agent-improv.repo-semantic-index-build.v1",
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
