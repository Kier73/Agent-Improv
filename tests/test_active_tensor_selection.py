import hashlib
import json
import re
import struct
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace

from filevisor.contracts import ResourceBudget
from filevisor.http_range import HTTPResponse, RemoteHTTPSource, resolve_public_https_redirects
from vld_genomic_algebra.compiler import compile_safetensors_to_gtn

from frontier_benchmarks.model_information import ModelInformationEnvelope
from frontier_benchmarks.active_tensor_selection import (
    TASKS,
    TensorCandidate,
    compile_selected_tensor,
    evaluate_tensor_policy,
    rank_tensor_candidates,
    rank_tensor_candidates_hierarchical,
    train_tensor_policy_bank,
)


PUBLIC_DNS = lambda host, port, type=None: [
    (None, None, None, None, ("8.8.8.8", 443))
]


def model_candidates():
    return (
        TensorCandidate(
            "language_model.embed_tokens.weight", "embedding", "text",
            (8, 8), "F32", 256, 0, True,
        ),
        TensorCandidate(
            "language_model.layers.0.self_attn.q_proj.weight", "attention", "text",
            (8, 8), "F32", 256, 0, True,
        ),
        TensorCandidate(
            "vision_model.proj.weight", "vision", "vision",
            (8, 8), "F32", 256, 0, True,
        ),
        TensorCandidate(
            "classifier.weight", "classifier", "text",
            (4, 8), "F32", 128, -1, True,
        ),
        TensorCandidate(
            "language_model.layers.1.self_attn.q_proj.weight", "attention", "text",
            (8, 8), "F32", 256, 1, True,
        ),
        TensorCandidate(
            "language_model.layers.0.mlp.down_proj.weight", "other", "text",
            (8, 8), "F32", 256, 0, True,
        ),
        TensorCandidate(
            "audio_model.proj.weight", "other", "audio",
            (8, 8), "F32", 256, 0, True,
        ),
        TensorCandidate(
            "language_model.embed_positions.weight", "embedding", "text",
            (8, 8), "F32", 256, 0, True,
        ),
    )


def make_safetensors(candidates):
    header = {}
    payloads = []
    offsets = {}
    cursor = 0
    for index, candidate in enumerate(candidates):
        count = 1
        for dim in candidate.shape:
            count *= dim
        values = [((i + index * 3) % 17 - 8) / 16 for i in range(count)]
        data = struct.pack(f"<{count}f", *values)
        header[candidate.name] = {
            "dtype": candidate.dtype,
            "shape": list(candidate.shape),
            "data_offsets": [cursor, cursor + len(data)],
        }
        offsets[candidate.name] = (cursor, cursor + len(data))
        payloads.append(data)
        cursor += len(data)
    header_bytes = json.dumps(header, sort_keys=True, separators=(",", ":")).encode()
    prefix = struct.pack("<Q", len(header_bytes))
    data_base = 8 + len(header_bytes)
    absolute_ranges = {
        name: (data_base + start, data_base + end - 1)
        for name, (start, end) in offsets.items()
    }
    return prefix + header_bytes + b"".join(payloads), header_bytes, absolute_ranges


class MemoryHTTPTransport:
    def __init__(self, payload):
        self.payload = payload
        self.etag = '"tensor-model-v1"'
        self.ranges = []
        self.get_count = 0

    def request(self, method, url, headers, timeout, max_body_bytes):
        common = {
            "etag": self.etag,
            "content-type": "application/octet-stream",
            "accept-ranges": "bytes",
            "content-encoding": "identity",
        }
        if method == "HEAD":
            common["content-length"] = str(len(self.payload))
            return HTTPResponse(200, common, b"")
        if method != "GET":
            return HTTPResponse(405, common, b"")
        self.get_count += 1
        if headers.get("If-Match") and headers["If-Match"] != self.etag:
            return HTTPResponse(412, common, b"")
        match = re.fullmatch(r"bytes=(\d+)-(\d+)", headers.get("Range", ""))
        if not match:
            return HTTPResponse(400, common, b"")
        start, end = map(int, match.groups())
        if start >= len(self.payload):
            return HTTPResponse(416, common, b"")
        end = min(end, len(self.payload) - 1)
        body = self.payload[start:end + 1]
        common["content-range"] = f"bytes {start}-{end}/{len(self.payload)}"
        common["content-length"] = str(len(body))
        self.ranges.append((start, end))
        return HTTPResponse(206, common, body)


class MemoryRedirectTransport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, headers, timeout, max_body_bytes):
        self.calls.append((method, url))
        if not self.responses:
            raise AssertionError("Unexpected redirect-resolution request")
        return self.responses.pop(0)


class ActiveTensorSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.genome = train_tensor_policy_bank(count=1536, epochs=16)
        cls.candidates = model_candidates()

    def test_one_hundred_byte_policy_bank_learns_four_tensor_tasks(self):
        self.assertEqual(len(self.genome.to_bytes()), 100)
        for slot, task in enumerate(TASKS):
            report = evaluate_tensor_policy(self.genome, task, episodes=128)
            self.assertGreater(report["top1_accuracy"], 0.90, (task, report))
            self.assertEqual(report["policy_slot"], slot)
        for task in TASKS:
            ranked = rank_tensor_candidates(self.genome, self.candidates[:4], task)
            self.assertEqual(ranked[0], next(c.name for c in self.candidates[:4] if c.role == task))

    def test_hierarchical_policy_scales_to_sixteen_tensor_candidates(self):
        expanded = tuple(
            replace(candidate, name=f"{candidate.name}.replica{replica}",
                    layer=candidate.layer + replica)
            for replica in range(2)
            for candidate in self.candidates
        )
        winner, trace = rank_tensor_candidates_hierarchical(
            self.genome, expanded, "attention"
        )
        self.assertEqual(len(expanded), 16)
        self.assertEqual(winner, "language_model.layers.0.self_attn.q_proj.weight.replica0")
        self.assertEqual(len(trace), 5)
        self.assertEqual(trace[-1]["winner"], winner)

    def test_learned_policy_drives_redirected_remote_tensor_compilation(self):
        payload, header_bytes, absolute_ranges = make_safetensors(self.candidates)
        allowed_hosts = {"models.example", "cdn.models.example"}
        resolver_transport = MemoryRedirectTransport(
            HTTPResponse(302, {
                "location": "https://cdn.models.example/objects/model.safetensors?token=secret",
            }, b""),
            HTTPResponse(200, {
                "content-length": str(len(payload)),
                "etag": '"tensor-model-v1"',
                "content-encoding": "identity",
            }, b""),
        )
        resolution = resolve_public_https_redirects(
            "https://models.example/org/model/resolve/immutable/model.safetensors",
            allowed_hosts=allowed_hosts,
            transport=resolver_transport,
            resolver=PUBLIC_DNS,
        )
        range_transport = MemoryHTTPTransport(payload)
        source = RemoteHTTPSource(
            resolution.final_url,
            allowed_hosts=allowed_hosts,
            budget=ResourceBudget(
                max_bytes=64, max_total_bytes=8192, max_requests=100,
                max_memory_bytes=64, timeout_seconds=5,
            ),
            transport=range_transport,
            resolver=PUBLIC_DNS,
        )

        selected, selection_trace = rank_tensor_candidates_hierarchical(
            self.genome, self.candidates, "attention"
        )
        self.assertEqual(selected, "language_model.layers.0.self_attn.q_proj.weight")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "selected.gtn"
            receipt_path = root / "selected.receipt.json"
            receipt = compile_selected_tensor(
                self.genome,
                "attention",
                self.candidates,
                source,
                output,
                source_resolution=resolution,
                receipt_path=receipt_path,
                range_chunk_bytes=64,
            )

            self.assertEqual(receipt["gtn_policy"]["selected_tensor"], selected)
            self.assertEqual(receipt["gtn_policy"]["task"], "attention")
            self.assertEqual(receipt["gtn_policy"]["candidate_count"], 8)
            self.assertEqual(receipt["gtn_policy"]["selection_trace"], list(selection_trace))
            self.assertEqual(receipt["selected_tensor_names"], [selected])
            self.assertEqual(receipt["selected_tensor_count"], 1)
            self.assertEqual(len(receipt["information_envelopes"]), 1)
            information = ModelInformationEnvelope.from_dict(
                receipt["information_envelopes"][0]
            )
            self.assertEqual(information.logical_name, selected)
            self.assertEqual(information.source_uri,
                             "https://cdn.models.example/objects/model.safetensors")
            tensor_header = json.loads(header_bytes)[selected]
            tensor_start, tensor_end = tensor_header["data_offsets"]
            expected_digest = hashlib.sha256(
                payload[8 + len(header_bytes) + tensor_start:
                        8 + len(header_bytes) + tensor_end]
            ).hexdigest()
            self.assertEqual(information.content_sha256, expected_digest)
            self.assertEqual(information.scope, "verified_range")
            self.assertEqual(
                receipt["remote_payload_bytes"],
                8 + len(header_bytes) + self.candidates[1].byte_length,
            )
            self.assertEqual(
                receipt["source_resolution"]["final_locator"],
                "https://cdn.models.example/objects/model.safetensors",
            )
            self.assertNotIn("token=secret", json.dumps(receipt))

            raw = output.read_bytes()
            manifest_length = struct.unpack_from("<Q", raw, 8)[0]
            manifest = json.loads(raw[16:16 + manifest_length])
            self.assertEqual(manifest["tensor_count"], 1)
            self.assertEqual(manifest["chromosomes"][0]["name"], selected)

            selected_start, selected_end = absolute_ranges[selected]
            for name, (start, end) in absolute_ranges.items():
                if name == selected:
                    continue
                self.assertFalse(any(
                    not (read_end < start or read_start > end)
                    for read_start, read_end in range_transport.ranges
                ), f"unselected tensor payload was fetched: {name}")

            local_source = root / "local.safetensors"
            local_source.write_bytes(payload)
            local_output = root / "local.gtn"
            compile_safetensors_to_gtn(
                local_source,
                local_output,
                scope="all",
                selected_tensor_names=[selected],
            )
            local_raw = local_output.read_bytes()
            local_header_length = struct.unpack_from("<Q", local_raw, 8)[0]
            local_manifest = json.loads(local_raw[16:16 + local_header_length])
            remote_arena_start = 16 + manifest_length
            local_arena_start = 16 + local_header_length
            remote_arena = raw[
                remote_arena_start:remote_arena_start + manifest["arena_bytes"]
            ]
            local_arena = local_raw[
                local_arena_start:local_arena_start + local_manifest["arena_bytes"]
            ]
            self.assertEqual(remote_arena, local_arena)
            self.assertEqual(json.loads(receipt_path.read_text()), receipt)


if __name__ == "__main__":
    unittest.main()
