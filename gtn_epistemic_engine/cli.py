"""CLI for Module 19 Zero-BF16 Epistemic Retrieval Engine.

Usage:
  python -m gtn_epistemic_engine.cli index --index-dir <dir> <file1> <file2> ...
  python -m gtn_epistemic_engine.cli query --index-dir <dir> [--ledger <jsonl>] --text "<query>"
  python -m gtn_epistemic_engine.cli verify-ledger --ledger <jsonl>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .engine import GtnEpistemicEngine, verify_ledger_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Zero-BF16 Epistemic Retrieval Engine CLI (.gtn2c + .gtn2d)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_idx = sub.add_parser("index", help="Index local Markdown/text files into a self-calibrated index")
    p_idx.add_argument("--index-dir", required=True, type=Path)
    p_idx.add_argument("--max-chars", type=int, default=650)
    p_idx.add_argument("files", nargs="+", type=Path)

    p_q = sub.add_parser("query", help="Run a query through the two-pass epistemic controller")
    p_q.add_argument("--index-dir", required=True, type=Path)
    p_q.add_argument("--text", required=True, type=str)
    p_q.add_argument("--top-k", type=int, default=3)
    p_q.add_argument("--ledger", type=Path, default=None)

    p_v = sub.add_parser("verify-ledger", help="Cold-verify a SHA-256 hash-chained query ledger")
    p_v.add_argument("--ledger", required=True, type=Path)

    args = parser.parse_args()

    if args.cmd == "verify-ledger":
        ok, count, terminal = verify_ledger_file(args.ledger)
        print(json.dumps({"verified": ok, "entries": count, "terminal_sha256": terminal}, indent=2))
        if not ok:
            raise SystemExit(1)
        return

    engine = GtnEpistemicEngine(verify_seals=True)
    if args.cmd == "index":
        meta = engine.index_files(args.files, args.index_dir, max_chars=args.max_chars)
        print(json.dumps(meta, indent=2))
    elif args.cmd == "query":
        engine.load_index(args.index_dir)
        out = engine.query(args.text, top_k=args.top_k, ledger_path=args.ledger)
        print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
