"""Cold-start runner for `Agent Improv/frontier_benchmarks`.

Executes all real-scale benchmarks live and writes verbatim telemetry to
`Agent Improv/frontier_benchmarks_data.json`.

Run:
    python frontier_benchmarks/run_frontier_benchmarks.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from frontier_benchmarks.arx_and_ca_scaling import (
    benchmark_64bit_finalizers,
    benchmark_eca_scaling,
    benchmark_speck32_arx,
)
from frontier_benchmarks.safetensors_fwht_probe import run_safetensors_fwht_probe


def main() -> int:
    t0 = time.perf_counter_ns()

    print("[1/4] Running 64-bit SplitMix64 & MurmurHash3 fmix64 exact inversion (1000 trials)...", flush=True)
    fin = benchmark_64bit_finalizers(1000)

    print("[2/4] Running reduced-round Speck-32/64 ARX CNF key recovery & 3-way RUP UNSAT...", flush=True)
    speck = benchmark_speck32_arx(max_conflicts=250000)

    print("[3/4] Running 64-bit & 128-bit Rule 30 / Rule 110 ECA scaling & 3-way RUP GoE...", flush=True)
    eca = benchmark_eca_scaling(max_conflicts=250000)

    print("[4/4] Running bounded-RAM byte-range FWHT-256 probe on real 1.49 GB embeddinggemma-2...", flush=True)
    eg2 = run_safetensors_fwht_probe()

    total_ms = round((time.perf_counter_ns() - t0) / 1_000_000.0, 2)
    out = {
        "schema": "vl.frontier-benchmarks.v1",
        "total_runtime_ms": total_ms,
        "finalizers_64bit": fin,
        "speck32_arx": speck,
        "eca_scaling": eca,
        "embeddinggemma2_fwht_probe": eg2,
    }

    out_path = ROOT / "frontier_benchmarks_data.json"
    out_path.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Print compact summary (omitting per-tensor list to keep stdout readable)
    summary = dict(out)
    eg2_summary = {k: v for k, v in eg2.items() if k != "per_tensor"}
    summary["embeddinggemma2_fwht_probe"] = eg2_summary
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
