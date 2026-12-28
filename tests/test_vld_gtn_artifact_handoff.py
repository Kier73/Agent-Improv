from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from unittest.mock import patch
from pathlib import Path

from scripts.fetch_vld_gtn_artifact import (
    SOURCE_REPOSITORY,
    audit_zero_float_receipt,
    download_artifact,
    verify_artifact_zip,
)


class VLDGTNHandoffTests(unittest.TestCase):
    def _fixture_archive(self, root: Path) -> tuple[Path, str, str]:
        gtn = b"small deterministic GTN fixture"
        gtn_sha = hashlib.sha256(gtn).hexdigest()
        receipt = {
            "contains_float": False,
            "output_gtn": "embeddinggemma2-text.gtn",
            "output_gtn_bytes": len(gtn),
            "output_gtn_sha256": gtn_sha,
            "github_model_pointer": {
                "repository": SOURCE_REPOSITORY,
                "commit_sha": "fixture-commit",
                "git_blob_sha": "fixture-blob",
                "declared_model_sha256_status": "not_verified_partial_ingestion",
                "model": {"name": "google/embeddinggemma-2", "scope": "text"},
                "source": {"revision": "fixture-revision"},
            },
            "compiler_receipt": {
                "contains_float": False,
                "source_file_bytes": 100,
                "source_scope_raw_bytes": 50,
                "total_tensors": 2,
                "total_params": 16,
            },
        }
        archive = root / "fixture.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as output:
            output.writestr("embeddinggemma2-text.gtn", gtn)
            output.writestr(
                "embeddinggemma2-text.receipt.json",
                json.dumps(receipt, separators=(",", ":")),
            )
        zip_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
        return archive, zip_sha, gtn_sha

    def test_verifies_digest_bound_artifact_and_pointer_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive, zip_sha, gtn_sha = self._fixture_archive(root)
            result = verify_artifact_zip(
                archive,
                root / "out",
                expected_zip_sha256=zip_sha,
                expected_gtn_sha256=gtn_sha,
                expected_pointer_blob_sha="fixture-blob",
                expected_model_revision="fixture-revision",
                expected_gtn_bytes=len(b"small deterministic GTN fixture"),
                expected_source_bytes=100,
                expected_selected_bytes=50,
                expected_total_tensors=2,
                expected_total_params=16,
                current_main_pointer_blob_sha="fixture-blob",
            )
            self.assertEqual(result["status"], "verified")
            self.assertTrue(result["verification"]["pointer_blob_matches_main"])
            self.assertTrue((root / "out" / "gtn_handoff_receipt.json").is_file())

    def test_rejects_current_main_pointer_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive, zip_sha, gtn_sha = self._fixture_archive(root)
            with self.assertRaisesRegex(ValueError, "current VLD main pointer"):
                verify_artifact_zip(
                    archive,
                    root / "out",
                    expected_zip_sha256=zip_sha,
                    expected_gtn_sha256=gtn_sha,
                    expected_pointer_blob_sha="fixture-blob",
                    expected_model_revision="fixture-revision",
                    expected_gtn_bytes=len(b"small deterministic GTN fixture"),
                    expected_source_bytes=100,
                    expected_selected_bytes=50,
                    expected_total_tensors=2,
                    expected_total_params=16,
                    current_main_pointer_blob_sha="different-blob",
                )

    def test_download_requires_cross_repository_read_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(RuntimeError, "VLD_READ_TOKEN"):
                    download_artifact(Path(tmp) / "artifact.zip")

    def test_download_uses_cross_repository_read_token(self) -> None:
        class Response(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                self.close()

        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "artifact.zip"
            with patch.dict(os.environ, {"VLD_READ_TOKEN": "fine-grained-test-token"}):
                with patch(
                    "scripts.fetch_vld_gtn_artifact.urlopen",
                    return_value=Response(b"zip-bytes"),
                ) as mocked:
                    download_artifact(destination)
            request = mocked.call_args.args[0]
            self.assertEqual(
                request.get_header("Authorization"),
                "Bearer fine-grained-test-token",
            )
            self.assertEqual(destination.read_bytes(), b"zip-bytes")

    def test_zero_float_audit_rejects_json_float_tokens(self) -> None:
        with self.assertRaisesRegex(ValueError, "floating-point JSON token"):
            audit_zero_float_receipt('{"contains_float":false,"measurement":0.25}')

    def test_zero_float_audit_requires_boolean_false(self) -> None:
        with self.assertRaisesRegex(ValueError, "must be boolean false"):
            audit_zero_float_receipt('{"contains_float":true,"value":1}')


if __name__ == "__main__":
    unittest.main()
