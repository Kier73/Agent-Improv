from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gtn_activation_repair.model_assets import resolve_model_asset_paths


class ModelAssetPathTests(unittest.TestCase):
    def test_default_assets_are_repo_relative_not_machine_specific(self):
        paths = resolve_model_asset_paths(Path("/workspace/Agent-Improv"), {})
        self.assertEqual(paths.model_dir, Path("/workspace/Agent-Improv/assets/embeddinggemma-2"))
        self.assertEqual(paths.safetensors_path, paths.model_dir / "model.safetensors")
        self.assertEqual(paths.tokenizer_path, paths.model_dir / "tokenizer.json")

    def test_model_directory_override_controls_default_asset_locations(self):
        paths = resolve_model_asset_paths(
            Path("/workspace/Agent-Improv"),
            {"AGENT_IMPROV_MODEL_DIR": "/mnt/models/gemma"},
        )
        self.assertEqual(paths.model_dir, Path("/mnt/models/gemma"))
        self.assertEqual(paths.safetensors_path, Path("/mnt/models/gemma/model.safetensors"))
        self.assertEqual(paths.tokenizer_path, Path("/mnt/models/gemma/tokenizer.json"))

    def test_individual_asset_overrides_take_precedence(self):
        paths = resolve_model_asset_paths(
            Path("/workspace/Agent-Improv"),
            {
                "AGENT_IMPROV_MODEL_DIR": "/mnt/models/gemma",
                "AGENT_IMPROV_TOKENIZER_PATH": "/mnt/tokenizers/gemma-tokenizer.json",
                "AGENT_IMPROV_SAFETENSORS_PATH": "/mnt/weights/reference.safetensors",
            },
        )
        self.assertEqual(paths.tokenizer_path, Path("/mnt/tokenizers/gemma-tokenizer.json"))
        self.assertEqual(paths.safetensors_path, Path("/mnt/weights/reference.safetensors"))

    def test_path_resolution_does_not_claim_assets_exist(self):
        paths = resolve_model_asset_paths(Path("/repo"), {})
        self.assertFalse(paths.tokenizer_path.exists())
        self.assertFalse(paths.safetensors_path.exists())


if __name__ == "__main__":
    unittest.main()
