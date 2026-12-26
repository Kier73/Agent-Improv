"""Cold-start runner for Track 1 (3-Tensor Geometry) and Track 2 (CnC + 3-Way LRAT)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR.parent) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR.parent))

from tensor_cubing_lrat.cnc_lrat_frontier import run_track2
from tensor_cubing_lrat.tensor_geometry_sat import run_track1

RECEIPT_PATH = _THIS_DIR / "tensor_cubing_lrat_receipt.json"


def main() -> None:
    t0 = time.perf_counter()
    t1 = run_track1()
    t2 = run_track2()
    out = {
        "schema": "vl.tensor-cubing-lrat.v1",
        "total_elapsed_seconds": round(time.perf_counter() - t0, 3),
        "track1_tensor_geometry": t1,
        "track2_cnc_lrat_frontier": t2,
    }
    RECEIPT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
