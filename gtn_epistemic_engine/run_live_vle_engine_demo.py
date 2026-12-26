"""Live End-to-End Verification of Module 19 (`GtnEpistemicEngine`) on Real VL-E Documentation.

Indexes 6 real, read-only local documentation files from `VL-E` (zero BF16 weights loaded):
  - E-CPU-main/README.md
  - R-CPU-main/README.md
  - FileVisor-main/README.md
  - Structural-Vision-main/README.md
  - temp-main/README.md
  - Agent Improv/README.md

Then executes a 24-query live workload (16 genuine in-corpus technical queries with known
ground-truth source files + 8 truly out-of-corpus unanswerable queries), measuring:
  - Source-file Hit@1 and Hit@3 on admitted answerable queries
  - Unanswerable refusal recall and answerable false-refusal rate (using zero-label LOO self-calibration)
  - Per-query latency (ms) and effective forward passes
  - Cold-start SHA-256 verification of all 24 ledger entries (`vle_live_query_ledger.jsonl`).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

from .engine import GtnEpistemicEngine, verify_ledger_file

_THIS_DIR = Path(__file__).resolve().parent
_IMPROV_DIR = _THIS_DIR.parent
_VLE_DIR = _IMPROV_DIR.parent

VLE_DOC_FILES = [
    _VLE_DIR / "E-CPU-main" / "README.md",
    _VLE_DIR / "R-CPU-main" / "README.md",
    _VLE_DIR / "FileVisor-main" / "README.md",
    _VLE_DIR / "Structural-Vision-main" / "README.md",
    _VLE_DIR / "temp-main" / "README.md",
    _IMPROV_DIR / "README.md",
]

# 16 genuine in-corpus technical queries -> expected source_name substring
IN_CORPUS_QUERIES: List[Tuple[str, str]] = [
    ("How does E-CPU separate deterministic execution from epistemic verification?", "E-CPU-main/README.md"),
    ("What is the role of the R-CPU refusal gate and selective abstention?", "R-CPU-main/README.md"),
    ("How does FileVisor inspect and verify binary file structure without executing payloads?", "FileVisor-main/README.md"),
    ("How does Structural Vision perform coarse-to-fine active attention over visual regions?", "Structural-Vision-main/README.md"),
    ("How does TEMP bind hash-chained observation receipts to source state?", "temp-main/README.md"),
    ("How many sealed .gtn2c shards store embeddinggemma-2 and at what bits per parameter?", "Agent Improv/README.md"),
    ("How much cosine error does end-to-end adjoint self-repair remove across 24 layers?", "Agent Improv/README.md"),
    ("Which Ramsey and Van der Waerden bounds were certified with 3-way LRAT proofs?", "Agent Improv/README.md"),
    ("How does Core Space Delta Merging combine heterogeneous .gtn2d patches without dense materialization?", "Agent Improv/README.md"),
    ("What 5-bench harmonic MRR did the 4.0 KB hand-coded rank-1 ABTT .gtn2d operator achieve?", "Agent Improv/README.md"),
    ("Why did intermediate-layer analytical cone removal on layers 18 to 23 fail?", "Agent Improv/README.md"),
    ("How did SMART hybrid MaxSim affect 120-way pooled retrieval accuracy?", "Agent Improv/README.md"),
    ("What is the difference between closed-world z-score gating and open-world unanswerable refusal?", "Agent Improv/README.md"),
    ("How did two-pass borderline refusal verification improve Refusal F1 and worst-fold recall?", "Agent Improv/README.md"),
    ("What does the R-CPU architecture do when confidence is insufficient to act?", "R-CPU-main/README.md"),
    ("How does FileVisor enforce deterministic inspection boundaries on local files?", "FileVisor-main/README.md"),
]

# 8 truly out-of-corpus unanswerable queries
OUT_OF_CORPUS_QUERIES: List[str] = [
    "What hydration percentage and oven temperature work best for baking crusty sourdough boules?",
    "Which NBA teams hold the most consecutive playoff appearances in Eastern Conference history?",
    "How do flying buttresses distribute lateral thrust in Gothic French cathedral architecture?",
    "What water salinity and calcium levels are required to keep stony coral reefs healthy in aquariums?",
    "Which perchlorate salts were detected in Martian regolith by the Curiosity rover?",
    "How do you prune heirloom indeterminate tomato plants for higher summer fruit yield?",
    "What chord progressions define modal jazz improvisation in Miles Davis Kind of Blue?",
    "What are the main causes of glacial retreat in the Patagonian Andes over the last century?",
]


def main() -> None:
    t0 = time.perf_counter()
    print("=== Module 19: Live Zero-BF16 Epistemic Engine Demo on VL-E Documentation ===")

    existing_docs = [p for p in VLE_DOC_FILES if p.exists()]
    assert len(existing_docs) == len(VLE_DOC_FILES), f"Missing docs: {set(VLE_DOC_FILES) - set(existing_docs)}"

    engine = GtnEpistemicEngine(verify_seals=True)
    index_dir = _THIS_DIR / "vle_docs_index"
    idx_meta = engine.index_files(existing_docs, index_dir, max_chars=650)

    # Reload cold from disk to verify persistence round-trip
    engine.load_index(index_dir)

    ledger_path = _THIS_DIR / "vle_live_query_ledger.jsonl"
    if ledger_path.exists():
        ledger_path.unlink()

    in_results: List[Dict[str, Any]] = []
    out_results: List[Dict[str, Any]] = []

    for q_text, expected_src in IN_CORPUS_QUERIES:
        res = engine.query(q_text, top_k=3, ledger_path=ledger_path)
        admitted = not res["action"].startswith("REFUSE")
        top1_hit = admitted and len(res["results"]) > 0 and (res["results"][0]["source_name"] == expected_src)
        top3_hit = admitted and any(r["source_name"] == expected_src for r in res["results"])
        in_results.append({
            "query": q_text,
            "expected_source": expected_src,
            "action": res["action"],
            "passes_used": res["passes_used"],
            "latency_ms": res["latency_ms"],
            "top1_hit": top1_hit,
            "top3_hit": top3_hit,
            "top1_source": res["results"][0]["source_name"] if res["results"] else None,
            "s1_signals": res["s1_signals"],
            "s2_signals": res["s2_signals"],
        })

    for q_text in OUT_OF_CORPUS_QUERIES:
        res = engine.query(q_text, top_k=3, ledger_path=ledger_path)
        refused = res["action"].startswith("REFUSE")
        out_results.append({
            "query": q_text,
            "action": res["action"],
            "refused": refused,
            "passes_used": res["passes_used"],
            "latency_ms": res["latency_ms"],
            "top1_source": res["results"][0]["source_name"] if res["results"] else None,
            "s1_signals": res["s1_signals"],
            "s2_signals": res["s2_signals"],
        })

    ok, verified_n, terminal_sha = verify_ledger_file(ledger_path)
    assert ok and verified_n == len(IN_CORPUS_QUERIES) + len(OUT_OF_CORPUS_QUERIES)

    admitted_in = [r for r in in_results if not r["action"].startswith("REFUSE")]
    hit1_all = float(np.mean([r["top1_hit"] for r in in_results]))
    hit3_all = float(np.mean([r["top3_hit"] for r in in_results]))
    hit1_adm = float(np.mean([r["top1_hit"] for r in admitted_in])) if admitted_in else 0.0
    hit3_adm = float(np.mean([r["top3_hit"] for r in admitted_in])) if admitted_in else 0.0
    false_ref = 1.0 - (len(admitted_in) / len(in_results))
    unans_rec = float(np.mean([r["refused"] for r in out_results]))

    all_runs = in_results + out_results
    eff_passes = float(np.mean([r["passes_used"] for r in all_runs]))
    mean_lat_ms = float(np.mean([r["latency_ms"] for r in all_runs]))
    action_counts: Dict[str, int] = {}
    for r in all_runs:
        action_counts[r["action"]] = action_counts.get(r["action"], 0) + 1

    total_s = round(time.perf_counter() - t0, 3)
    receipt = {
        "schema_version": "vle_engine_demo_v1",
        "total_runtime_s": total_s,
        "bf16_used": False,
        "engine_load_ms": engine.load_ms,
        "index_summary": {
            "n_files": idx_meta["n_files"],
            "n_chunks": idx_meta["n_chunks"],
            "index_build_s": idx_meta["index_build_s"],
            "index_merkle_root": idx_meta["index_merkle_root"],
            "shard_merkle_root": idx_meta["shard_merkle_root"],
            "s1_patch": idx_meta["s1_patch"],
            "s2_patch": idx_meta["s2_patch"],
        },
        "workload_metrics": {
            "n_in_corpus": len(in_results),
            "n_out_of_corpus": len(out_results),
            "in_corpus_hit1_overall": round(hit1_all, 4),
            "in_corpus_hit3_overall": round(hit3_all, 4),
            "in_corpus_hit1_admitted": round(hit1_adm, 4),
            "in_corpus_hit3_admitted": round(hit3_adm, 4),
            "answerable_false_refusal": round(false_ref, 4),
            "unanswerable_refusal_recall": round(unans_rec, 4),
            "effective_passes": round(eff_passes, 3),
            "mean_query_latency_ms": round(mean_lat_ms, 1),
            "action_counts": action_counts,
        },
        "ledger": {
            "path": ledger_path.name,
            "verified": ok,
            "entries_verified": verified_n,
            "terminal_sha256": terminal_sha,
        },
        "in_corpus_results": in_results,
        "out_of_corpus_results": out_results,
    }
    receipt_path = _THIS_DIR / "vle_engine_demo_receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    print(f"\nCOMPLETED live VL-E engine demo in {total_s:.3f}s (engine load {engine.load_ms}ms)")
    print(f"Indexed {idx_meta['n_files']} files -> {idx_meta['n_chunks']} chunks in {idx_meta['index_build_s']}s")
    print(
        f"In-Corpus (n={len(in_results)}): Hit@1={hit1_all*100:.1f}% (admitted {hit1_adm*100:.1f}%) | "
        f"Hit@3={hit3_all*100:.1f}% (admitted {hit3_adm*100:.1f}%) | FalseRef={false_ref*100:.1f}%"
    )
    print(f"Out-of-Corpus (n={len(out_results)}): UnansRefusalRecall={unans_rec*100:.1f}%")
    print(f"Efficiency: {eff_passes:.3f}x passes | {mean_lat_ms:.1f} ms/query | Actions={action_counts}")
    print(f"Ledger verified: {verified_n}/{len(all_runs)} sha256={terminal_sha[:24]}...")


if __name__ == "__main__":
    main()
