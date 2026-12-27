from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sharded_gtn_v2.codec import compute_merkle_root, verify_chunk

SHARDS = ROOT / "sharded_gtn_v2"
MANIFEST = SHARDS / "manifest.json"


class ShardedModelIntegrityTests(unittest.TestCase):
    def test_all_committed_language_model_chunks_match_seals_and_merkle_root(self):
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        chunks = manifest["chunks"]
        self.assertEqual(len(chunks), manifest["num_chunks"])
        self.assertEqual(len(chunks), 82)

        observed_digests = []
        total_bytes = 0
        for item in chunks:
            path = SHARDS / "chunks" / item["filename"]
            blob = path.read_bytes()
            total_bytes += len(blob)
            self.assertLessEqual(len(blob), manifest["max_chunk_bytes_limit"])
            self.assertEqual(len(blob), item["size_bytes"])

            verified = verify_chunk(blob)
            self.assertTrue(verified["ok"], f"{item['filename']}: {verified}")
            self.assertEqual(verified["chunk_index"], item["chunk_index"])
            self.assertEqual(verified["sha256"], item["sha256"])

            stored_seal = struct.unpack_from("<8I", blob, len(blob) - 64)
            stored_seal_hex = "".join(f"{word:08x}" for word in stored_seal)
            self.assertEqual(stored_seal_hex, item["istar8_hex"])

            header = struct.unpack_from("<8sIIIIQQ24s", blob[:-64], 0)
            self.assertEqual(header[6], item["val5_guard"])
            observed_digests.append(verified["sha256"])

        self.assertEqual(total_bytes, manifest["total_chunk_bytes"])
        self.assertEqual(compute_merkle_root(observed_digests), manifest["merkle_root"])


if __name__ == "__main__":
    unittest.main()
