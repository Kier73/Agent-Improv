#!/usr/bin/env python3
"""Fetch and verify a pinned VLD GTN Actions artifact with cross-repository read access."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

SOURCE_REPOSITORY = "Kier73/VLD-Genomic-Algebra"
SOURCE_WORKFLOW_PATH = ".github/workflows/compile-github-model-pointer.yml"
GITHUB_API_ROOT = "https://api.github.com"
SOURCE_RUN_ID = 52221319248
SOURCE_ARTIFACT_ID = 18020153751
SOURCE_ARTIFACT_NAME = "github-model-pointer-gtn-52221319248-1"
EXPECTED_ZIP_SHA256 = "a6b49743d115ae60dd0fde95a9f6346f3da0f20c860f8966a407605ac68744f7"
EXPECTED_GTN_SHA256 = "2182847d08b525ca19e75796a07199bd3e72b4f49d51148a40ad81f2d77bbbaa"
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


def audit_source_locator_privacy(receipt: dict) -> None:
    pointer = receipt.get("github_model_pointer")
    if not isinstance(pointer, dict):
        raise ValueError("source receipt omitted GitHub model pointer")
    if "resolved_url" in pointer or "final_url" in pointer:
        raise ValueError("receipt must not persist temporary signed download URLs")

    def require_query_free(value: object, path: str) -> None:
        if not isinstance(value, str) or not value:
            raise ValueError(f"{path} must be a non-empty URL string")
        if "?" in value or "#" in value:
            raise ValueError(f"{path} must not contain a query or fragment")

    require_query_free(pointer.get("resolved_locator"), "$.github_model_pointer.resolved_locator")
    source_pointer = pointer.get("source", {})
    if isinstance(source_pointer, dict) and source_pointer.get("url"):
        require_query_free(source_pointer["url"], "$.github_model_pointer.source.url")

    api_url = pointer.get("api_url")
    if isinstance(api_url, str):
        parsed = urlsplit(api_url)
        query = parse_qs(parsed.query, keep_blank_values=True)
        if set(query) - {"ref"} or any(
            marker in api_url.lower()
            for marker in ("xet-auth", "x-amz-signature", "signature=", "token=")
        ):
            raise ValueError("GitHub pointer API URL contains unexpected query data")

    resolution = receipt.get("source_resolution", {})
    if isinstance(resolution, dict):
        for field in ("requested_locator", "final_locator"):
            if resolution.get(field):
                require_query_free(resolution[field], f"$.source_resolution.{field}")
        for index, hop in enumerate(resolution.get("redirect_chain", [])):
            if isinstance(hop, list):
                for url_index, value in enumerate(hop[1:3], start=1):
                    require_query_free(
                        value,
                        f"$.source_resolution.redirect_chain[{index}][{url_index}]",
                    )

    source = receipt.get("source", {})
    if isinstance(source, dict) and source.get("locator"):
        require_query_free(source["locator"], "$.source.locator")
    for index, envelope in enumerate(receipt.get("information_envelopes", [])):
        if isinstance(envelope, dict):
            envelope_source = envelope.get("source", {})
            if isinstance(envelope_source, dict) and envelope_source.get("uri"):
                require_query_free(
                    envelope_source["uri"],
                    f"$.information_envelopes[{index}].source.uri",
                )

    def reject_signed_query_values(value: object, path: str = "$") -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                reject_signed_query_values(child, f"{path}.{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                reject_signed_query_values(child, f"{path}[{index}]")
        elif isinstance(value, str):
            lowered = value.lower()
            if any(
                marker in lowered
                for marker in ("xet-auth", "x-amz-signature", "signature=", "token=")
            ):
                raise ValueError(f"signed URL material found at {path}")

    reject_signed_query_values(receipt)


def audit_compiler_container(
    receipt: dict,
    *,
    gtn_sha256: str,
    gtn_bytes: int,
) -> dict:
    verification = receipt.get("container_verification")
    compiler = receipt.get("compiler_receipt")
    if not isinstance(verification, dict) or not isinstance(compiler, dict):
        raise ValueError("compiler-specific GTN container verification is missing")
    required_true = (
        "verified",
        "aligned_64b",
        "locus_seals_verified",
        "master_istar8_verified",
        "master_val5_verified",
    )
    if verification.get("status") != "MASTER_SEAL_VERIFIED":
        raise ValueError("GTN container did not reach MASTER_SEAL_VERIFIED")
    for field in required_true:
        if verification.get(field) is not True:
            raise ValueError(f"GTN container verification flag {field} is not true")
    if verification.get("container_sha256") != gtn_sha256:
        raise ValueError("container verifier SHA-256 differs from downloaded GTN")
    if verification.get("total_bytes") != gtn_bytes:
        raise ValueError("container verifier byte count differs from downloaded GTN")
    if verification.get("locus_count") != receipt.get("selected_tensor_count"):
        raise ValueError("verified locus count differs from selected tensor count")
    if verification.get("locus_count") != compiler.get("total_tensors"):
        raise ValueError("verified locus count differs from compiler tensor count")
    if verification.get("master_istar8_u32") != compiler.get("master_istar8_u32"):
        raise ValueError("verified master IStar8 seal differs from compiler receipt")
    if verification.get("master_val5") != compiler.get("master_val5"):
        raise ValueError("verified master Val5 seal differs from compiler receipt")
    if verification.get("pre_seal_sha256") != compiler.get("master_sha256_prefix"):
        raise ValueError("verified pre-seal SHA-256 differs from compiler receipt")
    return verification


def verify_artifact_zip(
    archive_path: Path,
    output_dir: Path,
    *,
    expected_zip_sha256: str | None = None,
    expected_gtn_sha256: str | None = None,
    expected_pointer_blob_sha: str | None = None,
    expected_model_revision: str | None = None,
    expected_gtn_bytes: int | None = None,
    expected_source_bytes: int | None = None,
    expected_selected_bytes: int | None = None,
    expected_total_tensors: int | None = None,
    expected_total_params: int | None = None,
    current_main_pointer_blob_sha: str | None = None,
    current_main_pointer: dict | None = None,
    source_run: dict | None = None,
    source_artifact: dict | None = None,
) -> dict:
    actual_zip_sha = sha256_file(archive_path)
    if expected_zip_sha256 is not None and actual_zip_sha != expected_zip_sha256:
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
    audit_source_locator_privacy(source_receipt)
    actual_gtn_sha = sha256_file(gtn_path)
    if expected_gtn_sha256 is not None and actual_gtn_sha != expected_gtn_sha256:
        raise ValueError(f"GTN digest mismatch: {actual_gtn_sha}")
    if expected_gtn_bytes is not None and gtn_path.stat().st_size != expected_gtn_bytes:
        raise ValueError("GTN byte length differs from the pinned build")
    if source_receipt.get("output_gtn_sha256") != actual_gtn_sha:
        raise ValueError("GTN digest does not match the compiler receipt")
    if source_receipt.get("output_gtn_bytes") != gtn_path.stat().st_size:
        raise ValueError("GTN size does not match the compiler receipt")
    container_verification = audit_compiler_container(
        source_receipt,
        gtn_sha256=actual_gtn_sha,
        gtn_bytes=gtn_path.stat().st_size,
    )

    pointer = source_receipt["github_model_pointer"]
    compiler = source_receipt["compiler_receipt"]
    if pointer.get("repository") != SOURCE_REPOSITORY:
        raise ValueError("unexpected source repository")
    pointer_blob_sha = pointer.get("git_blob_sha")
    if not isinstance(pointer_blob_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", pointer_blob_sha):
        raise ValueError("source pointer blob SHA is malformed")
    if expected_pointer_blob_sha is not None and pointer_blob_sha != expected_pointer_blob_sha:
        raise ValueError("source pointer blob SHA mismatch")

    if current_main_pointer is None and current_main_pointer_blob_sha is None:
        current_main_pointer_blob_sha, current_main_pointer = fetch_current_main_pointer()
    current_main_blob_sha = current_main_pointer_blob_sha or pointer_blob_sha
    if current_main_blob_sha != pointer_blob_sha:
        raise ValueError("current VLD main pointer blob SHA changed")
    if current_main_pointer is not None:
        current_model = current_main_pointer.get("model", {})
        current_source = current_main_pointer.get("source", {})
        receipt_model = pointer.get("model", {})
        receipt_source = pointer.get("source", {})
        for field in ("name", "format", "scope"):
            if receipt_model.get(field) != current_model.get(field):
                raise ValueError(f"source model pointer {field} differs from current VLD main")
        for field in ("revision", "url", "sha256"):
            if receipt_source.get(field) != current_source.get(field):
                raise ValueError(f"source model pointer {field} differs from current VLD main")

    model_revision = pointer.get("source", {}).get("revision")
    if not isinstance(model_revision, str) or not re.fullmatch(r"[0-9a-f]{40,64}", model_revision):
        raise ValueError("external model revision is malformed")
    if expected_model_revision is not None and model_revision != expected_model_revision:
        raise ValueError("external model revision mismatch")
    if pointer.get("declared_model_sha256_status") != "not_verified_partial_ingestion":
        raise ValueError("whole-model digest boundary was not preserved")

    if source_run is not None:
        if source_run.get("head_branch") != "main" or source_run.get("conclusion") != "success":
            raise ValueError("source workflow run is not a successful main-branch run")
        if pointer.get("commit_sha") != source_run.get("head_sha"):
            raise ValueError("source pointer commit differs from the selected VLD workflow run")
    if source_artifact is not None:
        if source_artifact.get("expired") is not False:
            raise ValueError("selected VLD artifact is expired")
        if not str(source_artifact.get("name", "")).startswith(
            f"github-model-pointer-gtn-{source_run.get('id') if source_run else SOURCE_RUN_ID}-"
        ):
            raise ValueError("selected VLD artifact name is not bound to the selected run")

    source_file_bytes = compiler.get("source_file_bytes")
    selected_source_bytes = compiler.get("source_scope_raw_bytes")
    total_tensors = compiler.get("total_tensors")
    total_params = compiler.get("total_params")
    for field, value in (
        ("source_file_bytes", source_file_bytes),
        ("source_scope_raw_bytes", selected_source_bytes),
        ("total_tensors", total_tensors),
        ("total_params", total_params),
    ):
        if type(value) is not int or value <= 0:
            raise ValueError(f"compiler receipt {field} must be a positive integer")
    if selected_source_bytes > source_file_bytes:
        raise ValueError("selected source bytes exceed the source file size")
    if expected_source_bytes is not None and source_file_bytes != expected_source_bytes:
        raise ValueError("source file size differs from the expected build")
    if expected_selected_bytes is not None and selected_source_bytes != expected_selected_bytes:
        raise ValueError("selected tensor source byte count differs from the expected build")
    if expected_total_tensors is not None and total_tensors != expected_total_tensors:
        raise ValueError("selected tensor count differs from the expected build")
    if expected_total_params is not None and total_params != expected_total_params:
        raise ValueError("selected parameter count differs from the expected build")

    handoff = {
        "schema": "agent_improv.vld_gtn_handoff_receipt/1.0",
        "status": "verified",
        "source": {
            "repository": SOURCE_REPOSITORY,
            "workflow_run_id": source_run.get("id", SOURCE_RUN_ID) if source_run else SOURCE_RUN_ID,
            "workflow_run_url": source_run.get("html_url") if source_run else None,
            "workflow_run_head_sha": source_run.get("head_sha") if source_run else pointer.get("commit_sha"),
            "workflow_run_created_at": source_run.get("created_at") if source_run else None,
            "artifact_id": source_artifact.get("id", SOURCE_ARTIFACT_ID) if source_artifact else SOURCE_ARTIFACT_ID,
            "artifact_name": source_artifact.get("name", SOURCE_ARTIFACT_NAME) if source_artifact else SOURCE_ARTIFACT_NAME,
            "artifact_created_at": source_artifact.get("created_at") if source_artifact else None,
            "artifact_zip_sha256": actual_zip_sha,
            "pointer_commit": pointer.get("commit_sha"),
            "pointer_blob_sha": pointer_blob_sha,
            "model_revision": model_revision,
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
            "container_seal_status": container_verification["status"],
            "verified_loci": container_verification["locus_count"],
        },
        "container_verification": {
            "status": container_verification["status"],
            "locus_count": container_verification["locus_count"],
            "master_istar8_u32": container_verification["master_istar8_u32"],
            "master_val5": container_verification["master_val5"],
            "pre_seal_sha256": container_verification["pre_seal_sha256"],
        },
        "verification": {
            "artifact_zip_sha256_computed": True,
            "artifact_zip_digest_matches_expected": (
                expected_zip_sha256 is not None and actual_zip_sha == expected_zip_sha256
            ),
            "gtn_digest_matches_receipt": True,
            "gtn_size_matches_receipt": True,
            "receipt_zero_float_audit": True,
            "compiler_container_verified": True,
            "master_istar8_verified": True,
            "master_val5_verified": True,
            "locus_seals_verified": True,
            "query_free_source_locators": True,
            "pointer_blob_matches_main": current_main_blob_sha == pointer_blob_sha,
            "source_run_head_matches_pointer_commit": (
                source_run.get("head_sha") == pointer.get("commit_sha") if source_run else None
            ),
            "source_model_pointer_matches_main": (current_main_pointer is not None),
            "whole_source_sha256": "not_verified_partial_ingestion",
        },
    }
    (output_dir / "gtn_handoff_receipt.json").write_text(
        json.dumps(handoff, indent=2, sort_keys=True) + chr(10),
        encoding="utf-8",
    )
    return handoff


def _api_get_json(url: str, token: str | None = None) -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Agent-Improv-VLD-GTN-Handoff/1.0",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, headers=headers, method="GET")
    try:
        with urlopen(request, timeout=30) as response:
            payload = json.load(response)
    except (HTTPError, URLError) as exc:
        raise RuntimeError(f"GitHub API request failed for {url}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("GitHub API returned a non-object response")
    return payload


def discover_latest_vld_artifact(token: str, source_run_id: int | None = None) -> tuple[dict, dict]:
    """Find the newest successful main-branch GTN artifact, skipping expired artifacts."""
    workflow_url = (
        f"{GITHUB_API_ROOT}/repos/{SOURCE_REPOSITORY}/actions/workflows/"
        f"{SOURCE_WORKFLOW_PATH}/runs?branch=main&status=success&per_page=100"
    )
    runs_payload = _api_get_json(workflow_url, token)
    runs = runs_payload.get("workflow_runs")
    if not isinstance(runs, list):
        raise ValueError("VLD workflow-runs response omitted workflow_runs")
    if source_run_id is not None:
        runs = [run for run in runs if isinstance(run, dict) and run.get("id") == source_run_id]
        if not runs:
            raise ValueError(f"requested VLD workflow run {source_run_id} was not found")
    runs = sorted(
        (
            run for run in runs
            if isinstance(run, dict)
            and run.get("head_branch") == "main"
            and run.get("status") == "completed"
            and run.get("conclusion") == "success"
            and type(run.get("id")) is int
        ),
        key=lambda run: (run.get("run_number", 0), run.get("created_at", "")),
        reverse=True,
    )
    for run in runs:
        run_id = run["id"]
        artifacts_url = (
            f"{GITHUB_API_ROOT}/repos/{SOURCE_REPOSITORY}/actions/runs/"
            f"{run_id}/artifacts?per_page=100"
        )
        artifact_payload = _api_get_json(artifacts_url, token)
        artifacts = artifact_payload.get("artifacts")
        if not isinstance(artifacts, list):
            raise ValueError(f"VLD run {run_id} artifact response omitted artifacts")
        prefix = f"github-model-pointer-gtn-{run_id}-"
        candidates = [
            artifact for artifact in artifacts
            if isinstance(artifact, dict)
            and isinstance(artifact.get("id"), int)
            and isinstance(artifact.get("name"), str)
            and artifact["name"].startswith(prefix)
            and artifact.get("expired") is False
        ]
        if candidates:
            candidates.sort(key=lambda artifact: artifact.get("created_at", ""), reverse=True)
            return run, candidates[0]
        if source_run_id is not None:
            raise ValueError(f"VLD run {run_id} has no unexpired GTN artifact")
    raise RuntimeError("no successful main-branch VLD GTN artifact is currently available")


def fetch_current_main_pointer() -> tuple[str, dict]:
    url = (
        f"{GITHUB_API_ROOT}/repos/{SOURCE_REPOSITORY}/contents/"
        "model_sources/embeddinggemma2.model_source.json?ref=main"
    )
    data = _api_get_json(url)
    blob_sha = data.get("sha")
    encoded = data.get("content")
    if not isinstance(blob_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", blob_sha):
        raise ValueError("current VLD pointer response omitted its Git blob SHA")
    if not isinstance(encoded, str) or not encoded.strip():
        raise ValueError("current VLD pointer response omitted base64 content")
    try:
        pointer = json.loads(base64.b64decode(encoded).decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("current VLD pointer content is not valid base64 JSON") from exc
    if not isinstance(pointer, dict):
        raise ValueError("current VLD pointer content must be an object")
    return blob_sha, pointer


def fetch_current_main_pointer_blob() -> str:
    return fetch_current_main_pointer()[0]


def download_artifact(
    destination: Path,
    *,
    source_run_id: int | None = None,
) -> tuple[dict, dict]:
    token = os.environ.get("VLD_READ_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "VLD_READ_TOKEN is not configured; add a fine-grained token with "
            "Actions: read access to Kier73/VLD-Genomic-Algebra in Agent-Improv secrets"
        )
    run, artifact = discover_latest_vld_artifact(token, source_run_id=source_run_id)
    artifact_id = artifact["id"]
    url = (
        f"{GITHUB_API_ROOT}/repos/{SOURCE_REPOSITORY}/actions/"
        f"artifacts/{artifact_id}/zip"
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
        with urlopen(request, timeout=180) as response, destination.open("wb") as target:
            shutil.copyfileobj(response, target)
    except HTTPError as exc:
        raise RuntimeError(
            f"cross-repository Actions artifact download returned HTTP {exc.code}; "
            "confirm the VLD_READ_TOKEN has Actions: read permission"
        ) from exc
    except URLError as exc:
        raise RuntimeError(f"could not reach VLD Actions artifact: {exc}") from exc
    return run, artifact


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    parser.add_argument(
        "--source-run-id",
        type=int,
        help="Optional exact successful VLD workflow run; defaults to newest successful main run with an unexpired GTN artifact",
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    archive = args.archive or (args.output_dir / "vld-gtn-artifact.zip")
    source_run = None
    source_artifact = None
    if args.archive is None:
        source_run, source_artifact = download_artifact(
            archive,
            source_run_id=args.source_run_id,
        )
    current_main_blob_sha, current_main_pointer = fetch_current_main_pointer()
    handoff = verify_artifact_zip(
        archive,
        args.output_dir,
        current_main_pointer_blob_sha=current_main_blob_sha,
        current_main_pointer=current_main_pointer,
        source_run=source_run,
        source_artifact=source_artifact,
    )
    print(json.dumps(handoff, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[VLD GTN HANDOFF FAIL] {exc}", file=sys.stderr)
        raise SystemExit(1)
