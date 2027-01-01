from __future__ import annotations

import base64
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
    audit_source_locator_privacy,
    audit_zero_float_receipt,
    download_artifact,
    discover_latest_vld_artifact,
    fetch_current_main_pointer,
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
            "selected_tensor_count": 2,
            "github_model_pointer": {
                "repository": SOURCE_REPOSITORY,
                "api_url": "https://api.github.com/repos/Kier73/VLD-Genomic-Algebra/contents/model_sources/pointer.json?ref=fixture-commit",
                "resolved_locator": "https://cdn.example.test/xet/object-id",
                "commit_sha": "c" * 40,
                "git_blob_sha": "a" * 40,
                "declared_model_sha256_status": "not_verified_partial_ingestion",
                "model": {"name": "google/embeddinggemma-2", "format": "safetensors", "scope": "text"},
                "source": {
                    "revision": "d" * 40,
                    "sha256": "e" * 64,
                    "url": "https://huggingface.co/google/embeddinggemma-2/resolve/dddddddddddddddddddddddddddddddddddddddd/model.safetensors",
                },
            },
            "source": {"locator": "https://cdn.example.test/xet/object-id"},
            "source_resolution": {
                "requested_locator": "https://huggingface.co/google/embeddinggemma-2/resolve/dddddddddddddddddddddddddddddddddddddddd/model.safetensors",
                "final_locator": "https://cdn.example.test/xet/object-id",
                "redirect_chain": [[302, "https://huggingface.co/google/embeddinggemma-2/resolve/dddddddddddddddddddddddddddddddddddddddd/model.safetensors", "https://cdn.example.test/xet/object-id"]],
            },
            "information_envelopes": [
                {"source": {"uri": "https://cdn.example.test/xet/object-id"}}
            ],
            "container_verification": {
                "status": "MASTER_SEAL_VERIFIED",
                "verified": True,
                "aligned_64b": True,
                "locus_seals_verified": True,
                "master_istar8_verified": True,
                "master_val5_verified": True,
                "container_sha256": gtn_sha,
                "total_bytes": len(gtn),
                "locus_count": 2,
                "master_istar8_u32": [1, 2, 3, 4, 5, 6, 7, 8],
                "master_val5": {"sum_mod_5_12": 42, "v5_guard": 0},
                "pre_seal_sha256": "ab" * 32,
                "val5_guard": 0,
            },
            "compiler_receipt": {
                "contains_float": False,
                "source_file_bytes": 100,
                "source_scope_raw_bytes": 50,
                "total_tensors": 2,
                "total_params": 16,
                "master_istar8_u32": [1, 2, 3, 4, 5, 6, 7, 8],
                "master_val5": {"sum_mod_5_12": 42, "v5_guard": 0},
                "master_sha256_prefix": "ab" * 32,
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
                expected_pointer_blob_sha="a" * 40,
                expected_model_revision="d" * 40,
                expected_gtn_bytes=len(b"small deterministic GTN fixture"),
                expected_source_bytes=100,
                expected_selected_bytes=50,
                expected_total_tensors=2,
                expected_total_params=16,
                current_main_pointer_blob_sha="a" * 40,
                current_main_pointer={
                    "model": {
                        "name": "google/embeddinggemma-2",
                        "format": "safetensors",
                        "scope": "text",
                    },
                    "source": {
                        "revision": "d" * 40,
                        "url": "https://huggingface.co/google/embeddinggemma-2/resolve/" + "d" * 40 + "/model.safetensors",
                        "sha256": "e" * 64,
                    },
                },
                source_run={
                    "id": 77,
                    "head_branch": "main",
                    "conclusion": "success",
                    "head_sha": "c" * 40,
                    "html_url": "https://github.com/Kier73/VLD-Genomic-Algebra/actions/runs/77",
                    "created_at": "2027-01-01T00:00:00Z",
                },
                source_artifact={
                    "id": 88,
                    "name": "github-model-pointer-gtn-77-1",
                    "expired": False,
                    "created_at": "2027-01-01T00:01:00Z",
                },
            )
            self.assertEqual(result["status"], "verified")
            self.assertTrue(result["verification"]["pointer_blob_matches_main"])
            self.assertEqual(result["source"]["workflow_run_id"], 77)
            self.assertEqual(result["source"]["artifact_id"], 88)
            self.assertTrue((root / "out" / "gtn_handoff_receipt.json").is_file())


    def test_rejects_artifact_when_run_head_does_not_match_pointer_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive, zip_sha, gtn_sha = self._fixture_archive(root)
            with self.assertRaisesRegex(ValueError, "pointer commit differs"):
                verify_artifact_zip(
                    archive,
                    root / "out",
                    expected_zip_sha256=zip_sha,
                    expected_gtn_sha256=gtn_sha,
                    expected_pointer_blob_sha="a" * 40,
                    expected_model_revision="d" * 40,
                    expected_gtn_bytes=len(b"small deterministic GTN fixture"),
                    expected_source_bytes=100,
                    expected_selected_bytes=50,
                    expected_total_tensors=2,
                    expected_total_params=16,
                    current_main_pointer_blob_sha="a" * 40,
                    source_run={
                        "id": 77,
                        "head_branch": "main",
                        "conclusion": "success",
                        "head_sha": "f" * 40,
                    },
                    source_artifact={
                        "id": 88,
                        "name": "github-model-pointer-gtn-77-1",
                        "expired": False,
                    },
                )

    def test_rejects_master_seal_receipt_divergence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive, _zip_sha, gtn_sha = self._fixture_archive(root)
            with zipfile.ZipFile(archive) as source:
                gtn = source.read("embeddinggemma2-text.gtn")
                receipt = json.loads(source.read("embeddinggemma2-text.receipt.json"))
            receipt["container_verification"]["master_istar8_u32"][0] = 99
            tampered = root / "tampered.zip"
            with zipfile.ZipFile(tampered, "w", compression=zipfile.ZIP_DEFLATED) as output:
                output.writestr("embeddinggemma2-text.gtn", gtn)
                output.writestr(
                    "embeddinggemma2-text.receipt.json",
                    json.dumps(receipt, separators=(",", ":")),
                )
            tampered_zip_sha = hashlib.sha256(tampered.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, "master IStar8 seal"):
                verify_artifact_zip(
                    tampered,
                    root / "out",
                    expected_zip_sha256=tampered_zip_sha,
                    expected_gtn_sha256=gtn_sha,
                    expected_pointer_blob_sha="a" * 40,
                    expected_model_revision="d" * 40,
                    expected_gtn_bytes=len(gtn),
                    expected_source_bytes=100,
                    expected_selected_bytes=50,
                    expected_total_tensors=2,
                    expected_total_params=16,
                    current_main_pointer_blob_sha="a" * 40,
                )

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
                    expected_pointer_blob_sha="a" * 40,
                    expected_model_revision="d" * 40,
                    expected_gtn_bytes=len(b"small deterministic GTN fixture"),
                    expected_source_bytes=100,
                    expected_selected_bytes=50,
                    expected_total_tensors=2,
                    expected_total_params=16,
                    current_main_pointer_blob_sha="b" * 40,
                )



    def test_fetch_current_pointer_decodes_git_blob_content(self) -> None:
        class Response(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                self.close()

        pointer = {
            "model": {"name": "google/embeddinggemma-2", "format": "safetensors", "scope": "text"},
            "source": {
                "revision": "d" * 40,
                "url": "https://huggingface.co/google/embeddinggemma-2/resolve/" + "d" * 40 + "/model.safetensors",
                "sha256": "e" * 64,
            },
        }
        payload = {
            "sha": "a" * 40,
            "content": base64.b64encode(json.dumps(pointer).encode("utf-8")).decode("ascii"),
        }
        with patch(
            "scripts.fetch_vld_gtn_artifact.urlopen",
            return_value=Response(json.dumps(payload).encode("utf-8")),
        ):
            blob_sha, decoded = fetch_current_main_pointer()
        self.assertEqual(blob_sha, "a" * 40)
        self.assertEqual(decoded, pointer)

    def test_discovery_skips_expired_latest_artifact_and_uses_newest_available(self) -> None:
        class Response(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                self.close()

        runs = {
            "workflow_runs": [
                {
                    "id": 200,
                    "run_number": 20,
                    "head_branch": "main",
                    "status": "completed",
                    "conclusion": "success",
                    "created_at": "2027-01-02T00:00:00Z",
                },
                {
                    "id": 100,
                    "run_number": 10,
                    "head_branch": "main",
                    "status": "completed",
                    "conclusion": "success",
                    "created_at": "2027-01-01T00:00:00Z",
                },
            ]
        }
        latest_artifacts = {
            "artifacts": [{
                "id": 201,
                "name": "github-model-pointer-gtn-200-1",
                "expired": True,
                "created_at": "2027-01-02T00:01:00Z",
            }]
        }
        older_artifacts = {
            "artifacts": [{
                "id": 101,
                "name": "github-model-pointer-gtn-100-2",
                "expired": False,
                "created_at": "2027-01-01T00:01:00Z",
            }]
        }
        with patch(
            "scripts.fetch_vld_gtn_artifact.urlopen",
            side_effect=[
                Response(json.dumps(runs).encode("utf-8")),
                Response(json.dumps(latest_artifacts).encode("utf-8")),
                Response(json.dumps(older_artifacts).encode("utf-8")),
            ],
        ):
            run, artifact = discover_latest_vld_artifact("fine-grained-test-token")
        self.assertEqual(run["id"], 100)
        self.assertEqual(artifact["id"], 101)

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

        run_payload = {
            "workflow_runs": [{
                "id": 123,
                "run_number": 9,
                "head_branch": "main",
                "status": "completed",
                "conclusion": "success",
                "head_sha": "f" * 40,
                "html_url": "https://github.com/Kier73/VLD-Genomic-Algebra/actions/runs/123",
                "created_at": "2027-01-01T00:00:00Z",
            }]
        }
        artifact_payload = {
            "artifacts": [{
                "id": 456,
                "name": "github-model-pointer-gtn-123-1",
                "expired": False,
                "created_at": "2027-01-01T00:01:00Z",
            }]
        }
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "artifact.zip"
            with patch.dict(os.environ, {"VLD_READ_TOKEN": "fine-grained-test-token"}):
                with patch(
                    "scripts.fetch_vld_gtn_artifact.urlopen",
                    side_effect=[
                        Response(json.dumps(run_payload).encode("utf-8")),
                        Response(json.dumps(artifact_payload).encode("utf-8")),
                        Response(b"zip-bytes"),
                    ],
                ) as mocked:
                    run, artifact = download_artifact(destination)
            request = mocked.call_args_list[-1].args[0]
            self.assertEqual(
                request.get_header("Authorization"),
                "Bearer fine-grained-test-token",
            )
            self.assertIn("/artifacts/456/zip", request.full_url)
            self.assertEqual(run["id"], 123)
            self.assertEqual(artifact["id"], 456)
            self.assertEqual(destination.read_bytes(), b"zip-bytes")

    def test_rejects_query_bearing_resolved_locator(self) -> None:
        receipt = {
            "github_model_pointer": {
                "resolved_url": "https://cdn.example.test/object?token=secret",
                "resolved_locator": "https://cdn.example.test/object?token=secret",
            }
        }
        with self.assertRaisesRegex(ValueError, "signed download URLs"):
            audit_source_locator_privacy(receipt)

    def test_allows_commit_ref_but_rejects_signed_redirect_query(self) -> None:
        receipt = {
            "github_model_pointer": {
                "api_url": "https://api.github.com/repos/Kier73/VLD-Genomic-Algebra/contents/pointer.json?ref=main",
                "resolved_locator": "https://cdn.example.test/object",
                "source": {"url": "https://huggingface.co/model/resolve/revision/file"},
            },
            "source_resolution": {
                "requested_locator": "https://huggingface.co/model/resolve/revision/file",
                "final_locator": "https://cdn.example.test/object",
                "redirect_chain": [
                    [302, "https://huggingface.co/model/resolve/revision/file", "https://cdn.example.test/object?X-Amz-Signature=secret"]
                ],
            },
        }
        with self.assertRaisesRegex(ValueError, "query or fragment"):
            audit_source_locator_privacy(receipt)

    def test_zero_float_audit_rejects_json_float_tokens(self) -> None:
        with self.assertRaisesRegex(ValueError, "floating-point JSON token"):
            audit_zero_float_receipt('{"contains_float":false,"measurement":0.25}')

    def test_zero_float_audit_requires_boolean_false(self) -> None:
        with self.assertRaisesRegex(ValueError, "must be boolean false"):
            audit_zero_float_receipt('{"contains_float":true,"value":1}')


if __name__ == "__main__":
    unittest.main()
