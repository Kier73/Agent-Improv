from __future__ import annotations

import tempfile
from pathlib import Path
import unittest

import numpy as np

from gtn_activation_repair.activation_repair import (
    load_sealed_gtn2d_patch,
    save_sealed_gtn2d_patch,
)
from sharded_self_improvement.delta_algebra import (
    compose_sealed_patches,
    inspect_delta_lineage,
)


BASE_A = "a" * 64
BASE_B = "b" * 64


class SealedDeltaLineageCompositionTests(unittest.TestCase):
    def _write_patch(self, path: Path, base_root: str, a: np.ndarray, b: np.ndarray) -> None:
        save_sealed_gtn2d_patch(
            path,
            {"language_model.test.weight": (a, b)},
            manifest_merkle_root=base_root,
            strategy_name="unit_test",
        )

    def test_same_base_composes_exactly_and_preserves_lineage(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            patch_a = root / "a.gtn2d"
            patch_b = root / "b.gtn2d"
            output = root / "composed.gtn2d"

            a1 = np.array([[0.5], [0.0]], dtype=np.float32)
            b1 = np.array([[1.0, 0.25]], dtype=np.float32)
            a2 = np.array([[0.0], [0.25]], dtype=np.float32)
            b2 = np.array([[0.5, 1.0]], dtype=np.float32)
            self._write_patch(patch_a, BASE_A, a1, b1)
            self._write_patch(patch_b, BASE_A, a2, b2)

            receipt = compose_sealed_patches(
                patch_a, patch_b, output, scale_a=0.5, scale_b=2.0,
            )
            output_lineage = inspect_delta_lineage(output)
            factors = load_sealed_gtn2d_patch(output)
            actual = factors["language_model.test.weight"][0] @ factors["language_model.test.weight"][1]
            expected = (
                0.5 * (a1 @ b1) + 2.0 * (a2 @ b2)
            )

            self.assertTrue(receipt["output_seal_verified"])
            self.assertTrue(receipt["exact_before_q16_16_serialization"])
            self.assertEqual(receipt["base_merkle_root"], BASE_A)
            self.assertEqual(output_lineage["base_merkle_root"], BASE_A)
            self.assertEqual(receipt["tensor_count"], 1)
            np.testing.assert_allclose(actual.numpy(), expected, atol=1e-5, rtol=0.0)

    def test_different_base_models_are_refused_before_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            patch_a = root / "a.gtn2d"
            patch_b = root / "b.gtn2d"
            output = root / "must-not-exist.gtn2d"
            a = np.array([[0.5]], dtype=np.float32)
            b = np.array([[0.25]], dtype=np.float32)
            self._write_patch(patch_a, BASE_A, a, b)
            self._write_patch(patch_b, BASE_B, a, b)

            with self.assertRaisesRegex(ValueError, "different base Merkle roots"):
                compose_sealed_patches(patch_a, patch_b, output)
            self.assertFalse(output.exists())

    def test_invalid_base_root_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            patch = Path(temporary) / "invalid-root.gtn2d"
            self._write_patch(
                patch, "not-a-merkle-root",
                np.array([[0.5]], dtype=np.float32),
                np.array([[0.25]], dtype=np.float32),
            )
            with self.assertRaisesRegex(ValueError, "valid base-model Merkle root"):
                inspect_delta_lineage(patch)

    def test_tampered_patch_is_refused_before_composition(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            patch_a = root / "a.gtn2d"
            patch_b = root / "b.gtn2d"
            output = root / "must-not-exist.gtn2d"
            a = np.array([[0.5]], dtype=np.float32)
            b = np.array([[0.25]], dtype=np.float32)
            self._write_patch(patch_a, BASE_A, a, b)
            self._write_patch(patch_b, BASE_A, a, b)
            blob = bytearray(patch_b.read_bytes())
            blob[-1] ^= 0x01
            patch_b.write_bytes(blob)

            with self.assertRaisesRegex(RuntimeError, "Delta seal verification failed"):
                compose_sealed_patches(patch_a, patch_b, output)
            self.assertFalse(output.exists())

    def test_output_cannot_overwrite_an_input(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            patch_a = root / "a.gtn2d"
            patch_b = root / "b.gtn2d"
            a = np.array([[0.5]], dtype=np.float32)
            b = np.array([[0.25]], dtype=np.float32)
            self._write_patch(patch_a, BASE_A, a, b)
            self._write_patch(patch_b, BASE_A, a, b)
            with self.assertRaisesRegex(ValueError, "must not overwrite"):
                compose_sealed_patches(patch_a, patch_b, patch_a)


if __name__ == "__main__":
    unittest.main()
