"""CPU smoke test for Agent Improv's sealed EmbeddingGemma 2 text tower."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import time

import torch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gtn_activation_repair.gemma2_text_runner import (
    forward_embeddinggemma2_text,
    load_lm_weights_from_gtn2c,
    load_tokenizer,
    tokenize_batch,
)


def main() -> None:
    torch.set_num_threads(2)
    torch.set_grad_enabled(False)
    if torch.cuda.is_available():
        raise RuntimeError("This smoke test must run on CPU only")

    tokenizer_path = Path(os.environ["AGENT_IMPROV_TOKENIZER_PATH"])
    tokenizer_sha256 = hashlib.sha256(tokenizer_path.read_bytes()).hexdigest()
    expected_tokenizer_sha256 = "4d777ef5bdc1aa36227abdfb77c3e49e7b9c892d16e1b6bda41c393504828be4"
    if tokenizer_sha256 != expected_tokenizer_sha256:
        raise RuntimeError("EmbeddingGemma 2 tokenizer digest does not match pinned upstream revision")

    tokenizer = load_tokenizer()
    texts = [
        "The Virtual Layer is an adaptive invariant computational space.",
        "A synthetic audio signal changes harmonic mode at a measured sample.",
        "A video frame sequence contains a spatially varying optical grating.",
        "The Virtual Layer is an adaptive invariant computational space.",
    ]
    input_ids, attention_mask = tokenize_batch(tokenizer, texts, max_len=64)

    decode_start = time.perf_counter()
    weights, load_receipt = load_lm_weights_from_gtn2c(verify_seals=True)
    decode_ms = round((time.perf_counter() - decode_start) * 1000.0, 2)
    if load_receipt["lm_chunks_loaded"] != load_receipt["lm_chunks_seal_verified"]:
        raise RuntimeError("not every loaded language-model chunk was seal-verified")
    if load_receipt["lm_tensors_decoded"] != 413:
        raise RuntimeError(f"expected 413 text-tower tensors, got {load_receipt['lm_tensors_decoded']}")

    forward_start = time.perf_counter()
    with torch.inference_mode():
        embeddings, activations = forward_embeddinggemma2_text(
            weights,
            input_ids,
            attention_mask,
            capture_activations=False,
        )
    forward_ms = round((time.perf_counter() - forward_start) * 1000.0, 2)

    if tuple(embeddings.shape) != (len(texts), 768):
        raise RuntimeError(f"unexpected embedding shape: {tuple(embeddings.shape)}")
    if not bool(torch.isfinite(embeddings).all()):
        raise RuntimeError("text encoder produced non-finite embeddings")
    norms = torch.linalg.vector_norm(embeddings, dim=-1)
    if not bool(torch.allclose(norms, torch.ones_like(norms), atol=1e-4, rtol=1e-4)):
        raise RuntimeError(f"embedding L2 normalization failed: {norms.tolist()}")
    if not bool(torch.allclose(embeddings[0], embeddings[3], atol=1e-6, rtol=1e-6)):
        raise RuntimeError("identical input text did not produce deterministic embeddings")
    if float(torch.linalg.vector_norm(embeddings[0] - embeddings[1])) <= 1e-4:
        raise RuntimeError("distinct input texts collapsed to the same embedding")

    embedding_bytes = embeddings.detach().cpu().numpy().astype("<f4", copy=False).tobytes()
    receipt = {
        "schema": "agent-improv.embeddinggemma2-cpu-smoke.v1",
        "model": "google/embeddinggemma-2",
        "model_role": "bidirectional_text_embedding_encoder_not_causal_decoder",
        "device": "cpu",
        "tokenizer_revision": "75c274c824f336ceab700681334ea7f15c71edb5",
        "tokenizer_sha256": tokenizer_sha256,
        "input_count": len(texts),
        "sequence_length": int(input_ids.shape[1]),
        "embedding_dimensions": int(embeddings.shape[1]),
        "embedding_sha256": hashlib.sha256(embedding_bytes).hexdigest(),
        "embedding_norms": [float(value) for value in norms.tolist()],
        "identical_text_deterministic": True,
        "distinct_texts_nonidentical": True,
        "weights": load_receipt,
        "decode_ms": decode_ms,
        "forward_ms": forward_ms,
        "captured_activations": len(activations),
    }
    output_path = Path(os.environ.get("GEMMA2_SMOKE_RECEIPT", "gemma2-cpu-smoke-receipt.json"))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(receipt, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(receipt, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
