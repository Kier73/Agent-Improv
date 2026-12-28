from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from agent_improv.repo_semantic_memory import RepoSemanticMemory
from scripts.build_repo_semantic_index import build_documents


class RepoSemanticMemoryTests(unittest.TestCase):
    def _write_index(self, directory: Path) -> None:
        vectors = np.asarray([[1.0, 0.0], [0.0, 1.0]], dtype="<f4")
        vector_bytes = vectors.tobytes(order="C")
        (directory / "vectors.f32le").write_bytes(vector_bytes)
        manifest = {
            "schema": "test",
            "embedding_dimensions": 2,
            "vectors_file": "vectors.f32le",
            "vectors_sha256": hashlib.sha256(vector_bytes).hexdigest(),
            "records": [
                {"document_id": "a", "repository": "owner/a", "kind": "operation"},
                {"document_id": "b", "repository": "owner/b", "kind": "invariant"},
            ],
        }
        (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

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
            (root / "build-receipt.json").write_text(
                json.dumps({
                    "manifest_sha256": "0" * 64,
                    "vectors_sha256": json.loads((root / "manifest.json").read_text())["vectors_sha256"],
                }),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "manifest digest mismatch"):
                RepoSemanticMemory.load(root)


    def test_readme_only_peer_is_retained_with_lower_epistemic_status(self):
        profiles = []
        for index in range(25):
            repository = f"owner/repo-{index:02d}"
            profile = {
                "repository": repository,
                "source_artifacts": {"files": []},
                "readme_excerpt": f"Repository {index} describes its public purpose.",
                "readme_sha256": f"{index:064x}",
            }
            if index < 24:
                profile["source_artifacts"]["files"] = [{
                    "path": "src/module.py",
                    "artifact_kind": "python_source",
                    "counts": {"operations": 1, "invariants": 0, "interfaces": 0, "test_evidence": 0},
                    "operations": [{
                        "name": "operation",
                        "parameters": [],
                        "return_annotation": "None",
                        "docstring_excerpt": "A source-observed operation.",
                        "assertion_count": 0,
                        "source_status": "static_callable_signature_observed",
                    }],
                }]
            profiles.append(profile)

        with tempfile.TemporaryDirectory() as temporary:
            observations = Path(temporary) / "observations.json"
            observations.write_text(json.dumps(profiles), encoding="utf-8")
            documents, receipt = build_documents(observations)

        fallback = next(
            item for item in documents
            if item["record"]["repository"] == "owner/repo-24"
        )
        self.assertEqual(receipt["profile_count"], 25)
        self.assertEqual(receipt["documents_by_repository"]["owner/repo-24"], 1)
        self.assertEqual(fallback["record"]["kind"], "readme_excerpt")
        self.assertEqual(fallback["record"]["source_status"], "readme_excerpt_only")
        self.assertEqual(fallback["record"]["source_sha256"], f"{24:064x}")
        self.assertIn("not runtime-verified", fallback["text"])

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
