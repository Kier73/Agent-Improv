import hashlib
import unittest
from types import SimpleNamespace

from frontier_benchmarks.active_observation import make_episode, train_policy
from frontier_benchmarks.filevisor_bridge import observe_filevisor_source


class FakeFileVisorSource:
    def __init__(self, data, *, mutate_after=None):
        self.data = bytes(data)
        self.source_id = "a" * 64
        self.revision_id = "b" * 64
        self.request_count = 0
        self.mutate_after = mutate_after

    def describe(self):
        return SimpleNamespace(
            size=len(self.data), source_id=self.source_id,
            revision_id=self.revision_id, revision_strength="strong",
        )

    def read_range(self, start, length):
        self.request_count += 1
        data = self.data[start:start + length]
        revision = self.revision_id
        if self.mutate_after is not None and self.request_count >= self.mutate_after:
            revision = "c" * 64
        return SimpleNamespace(
            source_id=self.source_id, revision_id=revision, data=data,
            bytes_transferred=len(data),
            content_digest=hashlib.sha256(data).hexdigest(),
        )


class FileVisorBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.genome = train_policy(count=768, epochs=8)

    def make_source(self, seed):
        episode = make_episode(seed)
        data = bytearray(32 + 4 * 64)
        for i, features in enumerate(episode.candidates):
            data[i * 8:(i + 1) * 8] = bytes(value & 0xFF for value in features)
        data[32 + episode.target_index * 64] = 1
        return FakeFileVisorSource(data), episode.target_index

    def test_reads_real_filevisor_contract_in_policy_order(self):
        source, target = self.make_source(12345)
        result = observe_filevisor_source(
            source, self.genome,
            metadata_offsets=(0, 8, 16, 24),
            payload_offsets=(32, 96, 160, 224),
            match_fn=lambda payload, index: payload[0] == 1,
            read_budget=2,
        )
        self.assertTrue(result.found)
        self.assertEqual(result.read_regions[0], target)
        self.assertEqual(result.bytes_read, 32 + 64)
        self.assertEqual(result.request_count, 5)
        self.assertEqual(len(result.receipt_root), 64)
        self.assertEqual(len(result.checkpoint_digest), 64)

    def test_fails_closed_when_source_revision_changes(self):
        source, _ = self.make_source(54321)
        source.mutate_after = 2
        with self.assertRaisesRegex(ValueError, "revision changed"):
            observe_filevisor_source(
                source, self.genome,
                metadata_offsets=(0, 8, 16, 24),
                payload_offsets=(32, 96, 160, 224),
                match_fn=lambda payload, index: payload[0] == 1,
            )

    def test_rejects_weak_revision_by_default(self):
        source, _ = self.make_source(999)
        source.describe = lambda: SimpleNamespace(
            size=len(source.data), source_id=source.source_id,
            revision_id=source.revision_id, revision_strength="weak",
        )
        with self.assertRaisesRegex(ValueError, "strong source revision"):
            observe_filevisor_source(
                source, self.genome,
                metadata_offsets=(0, 8, 16, 24),
                payload_offsets=(32, 96, 160, 224),
                match_fn=lambda payload, index: payload[0] == 1,
            )


class MemoryHTTPTransport:
    def __init__(self, data):
        self.data = bytes(data)
        self.etag = '"filevisor-test-revision-1"'

    def request(self, method, url, headers, timeout, max_body_bytes):
        from filevisor.http_range import HTTPResponse
        if method == "HEAD":
            return HTTPResponse(200, {
                "content-length": str(len(self.data)),
                "etag": self.etag,
                "accept-ranges": "bytes",
                "content-type": "application/octet-stream",
            }, b"")
        start_text, end_text = headers["Range"].removeprefix("bytes=").split("-")
        start, end = int(start_text), int(end_text)
        if headers.get("If-Match") != self.etag:
            return HTTPResponse(412, {}, b"")
        body = self.data[start:end + 1]
        return HTTPResponse(206, {
            "content-range": f"bytes {start}-{end}/{len(self.data)}",
            "content-length": str(len(body)),
            "etag": self.etag,
            "content-encoding": "identity",
        }, body)


class ActualFileVisorSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.genome = train_policy(count=768, epochs=8)

    def test_real_remote_http_source_drives_genomic_policy(self):
        import os
        import sys
        from pathlib import Path

        source_root = os.environ.get("FILEVISOR_SRC")
        if not source_root:
            source_root = str(Path(__file__).resolve().parents[1] / "FileVisor" / "src")
        if not Path(source_root).exists():
            self.skipTest("FileVisor checkout is not available")
        sys.path.insert(0, source_root)
        from filevisor.http_range import RemoteHTTPSource

        episode = make_episode(12345)
        data = bytearray(32 + 4 * 64)
        for i, features in enumerate(episode.candidates):
            data[i * 8:(i + 1) * 8] = bytes(value & 0xFF for value in features)
        data[32 + episode.target_index * 64] = 1
        transport = MemoryHTTPTransport(data)

        def resolver(host, port, type=None):
            import socket
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))]

        source = RemoteHTTPSource(
            "https://example.com/virtual-data.bin",
            allowed_hosts={"example.com"},
            transport=transport,
            resolver=resolver,
        )
        result = observe_filevisor_source(
            source, self.genome,
            metadata_offsets=(0, 8, 16, 24),
            payload_offsets=(32, 96, 160, 224),
            match_fn=lambda payload, index: payload[0] == 1,
            read_budget=2,
        )
        self.assertTrue(result.found)
        self.assertEqual(result.read_regions[0], episode.target_index)
        self.assertEqual(result.bytes_read, 96)
        self.assertEqual(result.request_count, 5)
        self.assertEqual(result.revision_strength, "strong")


if __name__ == "__main__":
    unittest.main()