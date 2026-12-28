"""Query the content-addressed 28-peer semantic memory using EmbeddingGemma 2."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

import torch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_improv.repo_semantic_memory import RepoSemanticMemory
from gtn_activation_repair.gemma2_text_runner import (
    forward_embeddinggemma2_text,
    load_lm_weights_from_gtn2c,
    load_tokenizer,
    tokenize_batch,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", required=True)
    parser.add_argument("--index-dir", default=os.environ.get("REPO_SEMANTIC_INDEX_DIR", "repo-semantic-index"))
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--output", type=Path, default=None, help="Optional path to preserve the query result JSON.")
    parser.add_argument(
        "--evidence-class",
        action="append",
        default=None,
        help="Optional evidence class filter; repeat to include multiple classes.",
    )
    parser.add_argument(
        "--kind",
        action="append",
        default=None,
        help="Optional document kind filter; repeat to include multiple kinds.",
    )
    args = parser.parse_args()

    torch.set_num_threads(2)
    torch.set_grad_enabled(False)
    if torch.cuda.is_available():
        raise RuntimeError("semantic query smoke test must run on CPU")

    memory = RepoSemanticMemory.load(args.index_dir)
    tokenizer_path = Path(os.environ["AGENT_IMPROV_TOKENIZER_PATH"])
    tokenizer_sha256 = hashlib.sha256(tokenizer_path.read_bytes()).hexdigest()
    if tokenizer_sha256 != memory.manifest["tokenizer_sha256"]:
        raise RuntimeError("query tokenizer does not match the index tokenizer")

    indexed_agent_commit = memory.manifest["source"].get("agent_improv_commit")
    current_agent_commit = os.environ.get("AGENT_IMPROV_COMMIT")
    if indexed_agent_commit and current_agent_commit and indexed_agent_commit != current_agent_commit:
        raise RuntimeError("semantic index was built from a different Agent Improv model-weight commit")

    tokenizer = load_tokenizer()
    weights, receipt = load_lm_weights_from_gtn2c(verify_seals=True)
    indexed_receipt = memory.manifest["weight_receipt"]
    for field in ("lm_chunks_loaded", "lm_chunks_seal_verified", "lm_tensors_decoded", "lm_total_chunk_bytes"):
        if receipt[field] != indexed_receipt[field]:
            raise RuntimeError(f"query text tower differs from index build for {field}")

    input_ids, attention_mask = tokenize_batch(tokenizer, [args.query], max_len=128)
    with torch.inference_mode():
        embeddings, _ = forward_embeddinggemma2_text(
            weights, input_ids, attention_mask, capture_activations=False
        )
    results = memory.search(
        embeddings[0].detach().cpu().numpy(),
        top_k=args.top_k,
        evidence_classes=args.evidence_class,
        kinds=args.kind,
    )
    source = memory.manifest["source"]
    payload = {
        "query": args.query,
        "index_schema": memory.manifest["schema"],
        "index_document_count": memory.manifest["document_count"],
        "exchange_schema": source["exchange_schema"],
        "peer_count": source["peer_count"],
        "directed_exchange_count": source["directed_exchange_count"],
        "evidence_class_filter": args.evidence_class,
        "kind_filter": args.kind,
        "results": results,
    }
    rendered = json.dumps(payload, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
