"""Portable, explicit paths for Agent Improv's external Gemma assets."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Mapping


@dataclass(frozen=True)
class ModelAssetPaths:
    model_dir: Path
    safetensors_path: Path
    tokenizer_path: Path


def resolve_model_asset_paths(
    improv_dir: Path,
    environ: Mapping[str, str] | None = None,
) -> ModelAssetPaths:
    """Resolve exact model assets from explicit env overrides or a repo-local default."""
    env = os.environ if environ is None else environ
    model_dir = Path(
        env.get(
            "AGENT_IMPROV_MODEL_DIR",
            str(Path(improv_dir) / "assets" / "embeddinggemma-2"),
        )
    ).expanduser()
    safetensors_path = Path(
        env.get("AGENT_IMPROV_SAFETENSORS_PATH", str(model_dir / "model.safetensors"))
    ).expanduser()
    tokenizer_path = Path(
        env.get("AGENT_IMPROV_TOKENIZER_PATH", str(model_dir / "tokenizer.json"))
    ).expanduser()
    return ModelAssetPaths(
        model_dir=model_dir,
        safetensors_path=safetensors_path,
        tokenizer_path=tokenizer_path,
    )
