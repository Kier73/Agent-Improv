#!/usr/bin/env python3
"""Fetch and verify a pinned VLD GTN Actions artifact with cross-repository read access."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SOURCE_REPOSITORY = "Kier73/VLD-Genomic-Algebra"
SOURCE_RUN_ID = 52217325523
SOURCE_ARTIFACT_ID = 18017859439
SOURCE_ARTIFACT_NAME = "github-model-pointer-gtn-52217325523-1"
EXPECTED_ZIP_SHA256 = "189ca28e86af27a8689b691de4b317008348ec42a0f467c2b746eb1da4436d84"
EXPECTED_GTN_SHA256 = "6186ff9c4c1aa7d1500fee2b9550f81a45755a69548c5dc7bfc50c6c56d6a2f6"
EXPECTED_POINTER_BLOB_SHA = "3f80935296e4de90d3998a03b06b3675cab67da8"
EXPECTED_MODEL_REVISION = "75c274c824f336ceab700681334ea7f15c71edb5"
EXPECTED_SOURCE_BYTES = 1_488_915_288
EXPECTED_SELECTED_BYTES = 542_005_296
EXPECTED_GTNS_BYTES = 149_827_840

_FLOAT_TOKEN = re.compile(
    r'"(?:\\.|[^"\\])*"|'
    r'(?P<float>-?(?:0|[1-9]\d*)(?:\.\d+(?:[eE][+-]?\d+)?|[eE][+-]?\d+))'
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _reject_float(value: str) -> None:
    raise ValueError(f"JSON floating-point token is forbidden: {value}")


def audit_zero_float_receipt(text: str) -> dict:
    for match in _FLOAT_TOKEN.finditer(text):
        value = match.group("float")
        if value is not None:
            raise ValueError(f"receipt contains floating-point JSON token {value!r}")
    receipt = json.loads(text, parse_float=_reject_float)

    def walk(value: object, path: str = "$") -> None:
        if isinstance(value, float):
            raise ValueError(f"receipt contains float at {path}")
        if isinstance(value, dict):
            if "contains_float" in value and value["contains_float"] is not False:
                raise ValueError(f"{path}.contains_float must be boolean false")
            for key, child in value.items():
                walk(child, f"{path}.{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, f"{path}[{index}]")

    walk(receipt)
    if receipt.get("contains_float") is not False:
        raise ValueError("top-level contains_float must be boolean false")
    if receipt.get("compiler_receipt", {}).get("contains_float") is not False:
        raise ValueError("compiler receipt contains_float must be boolean false")
    return receipt


def verify_artifact_zip(
    archive_path: Path,
    output_dir: Path,
    *,
    expected_zip_sha256: str = EXPECTED_ZIP_SHA256,
    expected_gtn_sha256: str = EXPECTED_GTN_SHA256,
    expected_pointer_blob_sha: str = EXPECTED_POINTER_BLOB_SHA,
    expected_model_revision: str = EXPECTED_MODEL_REVISION,
    expected_gtn_bytes: int = EXPECTED_GTNS_BYTES,
    expected_source_bytes: int = EXPECTED_SOURCE_BYTES,
    expected_selected_bytes: int = EXPECTED_SELECTED_BYTES,
    expected_total_tensors: int = 413,
    expected_total_params: int = 271_002_648,
    current_main_pointer_blob_sha: str | None = None,
) -> dict:
    actual_zip_sha = sha256_file(archive_path)
    if actual_zip_sha != expected_zip_sha256:
        raise ValueError(f"artifact ZIP digest mismatch: {actual_zip_sha}")

    output_dir.mkdir(parents=True, exist_ok=True)
    gtn_name = "embeddinggemma2-text.gtn"
    receipt_name = "embeddinggemma2-text.receipt.json"
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        if sorted(names) != sorted([gtn_name, receipt_name]):
            raise ValueError(f"unexpected artifact members: {names!r}")
        for name, limit in ((gtn_name, 200_000_000), (receipt_name, 5_000_000)):
            info = archive.getinfo(name)
            if info.file_size > limit:
                raise ValueError(f"artifact member exceeds size limit: {name}")
            destination = output_dir / name
            with archive.open(info) as source, destination.open("wb") as target:
                shutil.copyfileobj(source, target)

    gtn_path = output_dir / gtn_name
    receipt_path = output_dir / receipt_name
    receipt_text = receipt_path.read_text(encoding="utf-8")
    source_receipt = audit_zero_float_receipt(receipt_text)
    actual_gtn_sha = sha256_file(gtn_path)
    if actual_gtn_sha != expected_gtn_sha256:
        raise ValueError(f"GTN digest mismatch: {actual_gtn_sha}")
    if gtn_path.stat().st_size != expected_gtn_bytes:
        raise ValueError("GTN byte length differs from the pinned build")
    if source_receipt.get("output_gtn_sha256") != actual_gtn_sha:
        raise ValueError("GTN digest does not match the compiler receipt")
    if source_receipt.get("output_gtn_bytes") != gtn_path.stat().st_size:
        raise ValueError("GTN size does not match the compiler receipt")

    pointer = source_receipt["github_model_pointer"]
    compiler = source_receipt["compiler_receipt"]
    if pointer.get("repository") != SOURCE_REPOSITORY:
        raise ValueError("unexpected source repository")
    if pointer.get("git_blob_sha") != expected_pointer_blob_sha:
        raise ValueError("source pointer blob SHA mismatch")
    current_main_blob_sha = current_main_pointer_blob_sha or fetch_current_main_pointer_blob()
    if current_main_blob_sha != expected_pointer_blob_sha:
        raise ValueError("current VLD main pointer blob SHA changed")
    if pointer.get("source", {}).get("revision") != expected_model_revision:
        raise ValueError("external model revision mismatch")
    if pointer.get("declared_model_sha256_status") != "not_verified_partial_ingestion":
        raise ValueError("whole-model digest boundary was not preserved")
    if compiler.get("source_file_bytes") != expected_source_bytes:
        raise ValueError("source file size differs from the pinned build")
    if compiler.get("source_scope_raw_bytes") != expected_selected_bytes:
        raise ValueError("selected tensor source byte count differs")
    if compiler.get("total_tensors") != expected_total_tensors or compiler.get("total_params") != expected_total_params:
        raise ValueError("selected tensor/parameter counts differ from the pinned build")

    handoff = {
        "schema": "agent_improv.vld_gtn_handoff_receipt/1.0",
        "status": "verified",
        "source": {
            "repository": SOURCE_REPOSITORY,
            "workflow_run_id": SOURCE_RUN_ID,
            "artifact_id": SOURCE_ARTIFACT_ID,
            "artifact_name": SOURCE_ARTIFACT_NAME,
            "artifact_zip_sha256": actual_zip_sha,
            "pointer_commit": pointer.get("commit_sha"),
            "pointer_blob_sha": pointer.get("git_blob_sha"),
            "model_revision": pointer.get("source", {}).get("revision"),
        },
        "model": {
            "name": pointer.get("model", {}).get("name"),
            "scope": pointer.get("model", {}).get("scope"),
            "selected_tensors": compiler.get("total_tensors"),
            "parameters": compiler.get("total_params"),
            "source_file_bytes": compiler.get("source_file_bytes"),
            "selected_source_bytes": compiler.get("source_scope_raw_bytes"),
        },
        "artifact": {
            "filename": gtn_name,
            "bytes": gtn_path.stat().st_size,
            "sha256": actual_gtn_sha,
            "contains_float": False,
        },
        "verification": {
            "artifact_zip_digest_matches": True,
            "gtn_digest_matches_receipt": True,
            "gtn_size_matches_receipt": True,
            "receipt_zero_float_audit": True,
            "pointer_blob_matches_main": current_main_blob_sha == pointer.get("git_blob_sha"),
            "whole_source_sha256": "not_verified_partial_ingestion",
        },
    }
    (output_dir / "gtn_handoff_receipt.json").write_text(
        json.dumps(handoff, indent=2, sort_keys=True) + chr(10),
        encoding="utf-8",
    )
    return handoff


def fetch_current_main_pointer_blob() -> str:
    url = (
        f"https://api.github.com/repos/{SOURCE_REPOSITORY}/contents/"
        "model_sources/embeddinggemma2.model_source.json?ref=main"
    )
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "Agent-Improv-VLD-GTN-Handoff/1.0",
        },
        method="GET",
    )
    try:
        with urlopen(request, timeout=30) as response:
            data = json.load(response)
    except (HTTPError, URLError) as exc:
        raise RuntimeError(f"could not verify current VLD main pointer: {exc}") from exc
    blob_sha = data.get("sha")
    if not isinstance(blob_sha, str):
        raise ValueError("current VLD pointer response omitted its Git blob SHA")
    return blob_sha


def download_artifact(destination: Path) -> None:
    token = os.environ.get("VLD_READ_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "VLD_READ_TOKEN is not configured; add a fine-grained token with "
            "Actions: read access to Kier73/VLD-Genomic-Algebra in Agent-Improv secrets"
        )
    url = (
        f"https://api.github.com/repos/{SOURCE_REPOSITORY}/actions/"
        f"artifacts/{SOURCE_ARTIFACT_ID}/zip"
    )
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "Agent-Improv-VLD-GTN-Handoff/1.0",
            "Authorization": f"Bearer {token}",
        },
        method="GET",
    )
    try:
        with urlopen(request, timeout=120) as response, destination.open("wb") as target:
            shutil.copyfileobj(response, target)
    except HTTPError as exc:
        raise RuntimeError(
            f"cross-repository Actions artifact download returned HTTP {exc.code}; "
            "a durable release asset or cross-repository Actions credential may be required"
        ) from exc
    except URLError as exc:
        raise RuntimeError(f"could not reach public VLD Actions artifact: {exc}") from exc


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    archive = args.archive or (args.output_dir / "vld-gtn-artifact.zip")
    if args.archive is None:
        download_artifact(archive)
    handoff = verify_artifact_zip(archive, args.output_dir)
    print(json.dumps(handoff, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[VLD GTN HANDOFF FAIL] {exc}", file=sys.stderr)
        raise SystemExit(1)
