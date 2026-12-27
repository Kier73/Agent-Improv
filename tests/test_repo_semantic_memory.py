from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from agent_improv.repo_semantic_memory import RepoSemanticMemory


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
