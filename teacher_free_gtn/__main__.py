"""CLI entrypoint for `python -m teacher_free_gtn`."""

from __future__ import annotations

import json
from pathlib import Path

from .remote_gtn_pipeline import run_teacher_free_gtn_campaign


def main() -> int:
    pkg_dir = Path(__file__).resolve().parent
    out_receipt = pkg_dir / "teacher_free_gtn_receipt.json"
    out_patches = pkg_dir / "patches"
    res = run_teacher_free_gtn_campaign(
        receipt_path=out_receipt,
        save_patches_dir=out_patches,
    )
    print(
        json.dumps(
            {
                "passed": res["passed"],
                "used_real_local_artifact": res["source_artifact"]["used_real_local_artifact"],
                "acquisition": res["http206_acquisition"],
                "forgetting_and_compounding": res["forgetting_and_compounding_summary"],
                "parity": res["parity_proofs"],
                "receipt_path": str(out_receipt),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
