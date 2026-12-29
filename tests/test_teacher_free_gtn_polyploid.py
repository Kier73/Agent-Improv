"""Comprehensive tests for Remote HTTP-206 Teacher-Free Zero-Float GTN1 Self-Improvement & Polyploid Compounding."""

from __future__ import annotations

import ast
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_VL_ROOT = _REPO_ROOT.parent
_VLD_SRC = _VL_ROOT / "VLD Genomic-Algebra" / "src"
_VL_PY = _VL_ROOT / "The Virtual Layer" / "python"

for _p in (str(_REPO_ROOT), str(_VLD_SRC), str(_VL_PY)):
    if Path(_p).is_dir() and _p not in sys.path:
        sys.path.insert(0, _p)

from teacher_free_gtn.capability_export import (
    CAPABILITY_ENVELOPE_SCHEMA,
    compute_envelope_sha256,
)
from teacher_free_gtn.q16_self_improve_core import (
    compute_gate2a_orthogonality_ppm,
    gram_schmidt_q16,
    l2_normalize_q16,
    project_out_mgs2_q16,
    verify_and_admit_patch_gate,
)
from teacher_free_gtn.remote_gtn_pipeline import (
    DEFAULT_REAL_GTN_PATH,
    MAX_PATCH_BYTES_DEFAULT,
    build_synthetic_gtn1_benchmark_model,
    run_teacher_free_gtn_campaign,
)

BANNED_FLOAT_MODULES = frozenset({
    "math",
    "cmath",
    "numpy",
    "scipy",
    "torch",
    "statistics",
    "decimal",
    "fractions",
})
JSON_STRING_OR_FLOAT_RE = re.compile(
    r'"(?:\\.|[^"\\])*"|(-?(?:0|[1-9][0-9]*)(?:\.[0-9]+(?:[eE][+-]?[0-9]+)?|[eE][+-]?[0-9]+))'
)


def _assert_zero_float_json(text: str) -> None:
    for m in JSON_STRING_OR_FLOAT_RE.finditer(text):
        if m.group(1) is not None:
            raise AssertionError(f"Floating-point JSON token forbidden: {m.group(1)!r}")
    parsed = json.loads(text)
    if parsed.get("contains_float") is not False:
        raise AssertionError("Receipt must declare contains_float == False")

    def _walk(v: object, path: str) -> None:
        if type(v) is float:
            raise AssertionError(f"Float object at {path}: {v!r}")
        if isinstance(v, dict):
            for k, val in v.items():
                _walk(val, f"{path}.{k}")
        elif isinstance(v, list):
            for i, val in enumerate(v):
                _walk(val, f"{path}[{i}]")

    _walk(parsed, "$")


class TeacherFreeGTNPolyploidTests(unittest.TestCase):
    def test_q16_core_strict_zero_float_ast_purity(self) -> None:
        """Enforce strict SAVCE zero-float AST purity on q16_self_improve_core.py."""
        core_path = _REPO_ROOT / "teacher_free_gtn" / "q16_self_improve_core.py"
        tree = ast.parse(core_path.read_text(encoding="utf-8"), filename=str(core_path))
        violations: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, (float, complex)):
                violations.append(f"L{node.lineno}: float/complex literal {node.value!r}")
            elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
                violations.append(f"L{node.lineno}: true division /")
            elif isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Div):
                violations.append(f"L{node.lineno}: true division /=")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in BANNED_FLOAT_MODULES:
                        violations.append(f"L{node.lineno}: banned import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.split(".")[0] in BANNED_FLOAT_MODULES:
                    violations.append(f"L{node.lineno}: banned from-import {node.module}")
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("float", "complex")
            ):
                violations.append(f"L{node.lineno}: banned call {node.func.id}()")
        self.assertEqual(violations, [], f"Zero-float AST violations: {violations}")

    def test_mgs2_orthogonal_subspace_projection_zero_leakage(self) -> None:
        """Two-pass Modified Gram-Schmidt (MGS2) drives cross-factor overlap near 0 ppm."""
        va = [
            l2_normalize_q16([((i * 37 + c * 113) % 101) - 50 for i in range(64)])
            for c in range(4)
        ]
        basis = gram_schmidt_q16(va)
        vb_raw = [
            l2_normalize_q16([((i * 19 + c * 73) % 97) - 48 + (va[0][i] >> 12) for i in range(64)])
            for c in range(4)
        ]
        vb_orth = [l2_normalize_q16(project_out_mgs2_q16(v, basis)) for v in vb_raw]
        naive_ov = compute_gate2a_orthogonality_ppm(va, vb_raw)
        orth_ov = compute_gate2a_orthogonality_ppm(va, vb_orth)
        self.assertGreater(naive_ov["max_factor_cos_ppm"], 100_000)
        self.assertLess(orth_ov["max_factor_cos_ppm"], 1000)

    def test_fail_closed_admission_and_rollback_gate(self) -> None:
        """Verify every fail-closed refusal condition in verify_and_admit_patch_gate."""
        ok = verify_and_admit_patch_gate(
            seal_ok=True,
            seal_status="DELTA_PATCH_VERIFIED",
            patch_bytes=30848,
            max_patch_bytes=65536,
            sheaf_h1_ppm=120,
            max_overlap_ppm=50000,
            baseline_mrr_ppm=325739,
            candidate_mrr_ppm=465120,
            prior_skill_before_mrr_ppm=465120,
            prior_skill_after_mrr_ppm=488425,
            max_forgetting_ppm=0,
        )
        self.assertTrue(ok["admitted"])
        self.assertFalse(ok["rollback_triggered"])
        self.assertEqual(ok["status"], "PATCH_VERIFIED_ADMITTED")
        self.assertEqual(ok["forgetting_ppm"], 0)

        tamper = verify_and_admit_patch_gate(
            seal_ok=False,
            seal_status="DELTA_PATCH_SEAL_TAMPER_DETECTED",
            patch_bytes=30848,
            max_patch_bytes=65536,
            sheaf_h1_ppm=0,
            max_overlap_ppm=50000,
            baseline_mrr_ppm=300000,
            candidate_mrr_ppm=500000,
        )
        self.assertFalse(tamper["admitted"])
        self.assertTrue(tamper["rollback_triggered"])
        self.assertEqual(tamper["status"], "DELTA_PATCH_SEAL_TAMPER_DETECTED")

        oversize = verify_and_admit_patch_gate(
            seal_ok=True,
            seal_status="DELTA_PATCH_VERIFIED",
            patch_bytes=70000,
            max_patch_bytes=65536,
            sheaf_h1_ppm=0,
            max_overlap_ppm=50000,
            baseline_mrr_ppm=300000,
            candidate_mrr_ppm=500000,
        )
        self.assertFalse(oversize["admitted"])
        self.assertEqual(oversize["status"], "PATCH_FOOTPRINT_EXCEEDED_REFUSED")

        sheaf_bad = verify_and_admit_patch_gate(
            seal_ok=True,
            seal_status="DELTA_PATCH_VERIFIED",
            patch_bytes=61568,
            max_patch_bytes=65536,
            sheaf_h1_ppm=904218,
            max_overlap_ppm=50000,
            baseline_mrr_ppm=300000,
            candidate_mrr_ppm=500000,
        )
        self.assertFalse(sheaf_bad["admitted"])
        self.assertEqual(sheaf_bad["status"], "SHEAF_H1_OBSTRUCTION_REFUSED")

        regress = verify_and_admit_patch_gate(
            seal_ok=True,
            seal_status="DELTA_PATCH_VERIFIED",
            patch_bytes=30848,
            max_patch_bytes=65536,
            sheaf_h1_ppm=0,
            max_overlap_ppm=50000,
            baseline_mrr_ppm=325739,
            candidate_mrr_ppm=210000,
        )
        self.assertFalse(regress["admitted"])
        self.assertEqual(regress["status"], "CANDIDATE_REGRESSION_REFUSED")

        forgot = verify_and_admit_patch_gate(
            seal_ok=True,
            seal_status="DELTA_PATCH_VERIFIED",
            patch_bytes=61568,
            max_patch_bytes=65536,
            sheaf_h1_ppm=200,
            max_overlap_ppm=50000,
            baseline_mrr_ppm=500000,
            candidate_mrr_ppm=550000,
            prior_skill_before_mrr_ppm=480000,
            prior_skill_after_mrr_ppm=420000,
            max_forgetting_ppm=5000,
        )
        self.assertFalse(forgot["admitted"])
        self.assertEqual(forgot["status"], "FORGETTING_BOUND_EXCEEDED_REFUSED")
        self.assertEqual(forgot["forgetting_ppm"], 60000)

    def test_synthetic_end_to_end_http206_zero_bf16_and_rollback(self) -> None:
        """Portable CI test over a synthetic compressed GTN1 container (zero local 150 MB dependency)."""
        with tempfile.TemporaryDirectory(prefix="vl_test_synth_tf_") as tmp_str:
            tmp = Path(tmp_str)
            synth_gtn = build_synthetic_gtn1_benchmark_model(
                tmp / "synth_gtn1.gtn",
                vocab_size=16384,
                d_in=256,
                d_out=384,
                num_extra_layers=12,
            )
            rec_path = tmp / "synth_receipt.json"
            receipt = run_teacher_free_gtn_campaign(
                gtn_path=synth_gtn,
                k_cone=2,
                k_con=3,
                n_steps=8,
                run_adversarial_wire_checks=True,
                verify_native_parity=True,
                receipt_path=rec_path,
            )
            _assert_zero_float_json(rec_path.read_text(encoding="utf-8"))
            self.assertEqual(receipt["http206_acquisition"]["full_get_requests"], 0)
            self.assertLess(receipt["http206_acquisition"]["acquisition_ratio_ppm"], 50000)
            self.assertTrue(all(receipt["adversarial_wire_guards"].values()))
            self.assertLessEqual(receipt["patches"]["skill_a"]["size_bytes"], MAX_PATCH_BYTES_DEFAULT)
            self.assertLessEqual(
                receipt["patches"]["polyploid_ab_orth_gate2a"]["size_bytes"], MAX_PATCH_BYTES_DEFAULT
            )
            fc = receipt["forgetting_and_compounding_summary"]
            self.assertLess(fc["orth_gate2a_max_cos_ppm"], fc["naive_gate2a_max_cos_ppm"])
            self.assertLess(fc["orth_gate2a_max_cos_ppm"], 2000)
            rb = receipt["fail_closed_rollback_proofs"]
            self.assertFalse(rb["adversarial_degrading_patch"]["gate_decision"]["admitted"])
            self.assertTrue(rb["adversarial_degrading_patch"]["bit_identical_rollback_preserved"])
            self.assertEqual(rb["tampered_1bit_patch_refusal"]["status"], "DELTA_PATCH_SEAL_TAMPER_DETECTED")
            self.assertEqual(
                rb["wrong_target_locus_refusal"]["status"], "DELTA_PATCH_TARGET_BINDING_MISMATCH"
            )
            self.assertTrue(receipt["parity_proofs"]["all_python_substrates_bit_exact"])
            nat = receipt["parity_proofs"]["native_slice_parity"]
            if nat.get("native_checked"):
                self.assertTrue(nat["avx2_parity_exact"])
                self.assertTrue(nat["scalar_parity_exact"])

    @unittest.skipUnless(DEFAULT_REAL_GTN_PATH.is_file(), "Real 149.8 MB eg2_text_hybrid_v1.gtn not present locally")
    def test_real_eg2_150mb_http206_teacher_free_polyploid_campaign(self) -> None:
        """Full end-to-end proof over the real 149.8 MB / 413-locus eg2_text_hybrid_v1.gtn."""
        with tempfile.TemporaryDirectory(prefix="vl_test_real_eg2_") as tmp_str:
            rec_path = Path(tmp_str) / "real_eg2_receipt.json"
            receipt = run_teacher_free_gtn_campaign(
                gtn_path=DEFAULT_REAL_GTN_PATH,
                receipt_path=rec_path,
            )
            _assert_zero_float_json(rec_path.read_text(encoding="utf-8"))
            self.assertTrue(receipt["passed"])
            self.assertTrue(receipt["zero_bf16_weights_touched"])
            self.assertTrue(receipt["source_artifact"]["used_real_local_artifact"])
            self.assertEqual(receipt["source_artifact"]["total_loci"], 413)

            acq = receipt["http206_acquisition"]
            self.assertEqual(acq["full_get_requests"], 0)
            self.assertLess(acq["acquisition_ratio_ppm"], 20000)  # < 2% (actual ~0.57%)
            self.assertGreater(acq["validated_model_info_envelopes"], 1000)
            self.assertTrue(all(receipt["adversarial_wire_guards"].values()))

            # Compact < 64 KB GTNP1 patches
            self.assertLessEqual(receipt["patches"]["skill_a"]["size_bytes"], 65536)
            self.assertLessEqual(receipt["patches"]["skill_b_standalone"]["size_bytes"], 65536)
            self.assertLessEqual(receipt["patches"]["polyploid_ab_orth_gate2a"]["size_bytes"], 65536)

            # Quantitative improvement & zero-forgetting compounding vs naive collapse
            ev = receipt["held_out_evaluation"]
            fc = receipt["forgetting_and_compounding_summary"]
            self.assertGreater(ev["skill_a_alone"]["domain_a"]["mrr_ppm"], ev["baseline"]["domain_a"]["mrr_ppm"] + 100_000)
            self.assertGreater(ev["skill_b_alone"]["domain_b"]["mrr_ppm"], ev["baseline"]["domain_b"]["mrr_ppm"])
            self.assertGreater(fc["naive_forgetting_on_a_ppm"], 80_000)
            self.assertEqual(fc["orth_forgetting_on_a_ppm"], 0)
            self.assertGreater(ev["polyploid_orth_gate2a_ab"]["domain_a"]["mrr_ppm"], ev["skill_a_alone"]["domain_a"]["mrr_ppm"])
            self.assertGreater(ev["polyploid_orth_gate2a_ab"]["domain_b"]["mrr_ppm"], ev["baseline"]["domain_b"]["mrr_ppm"])
            self.assertGreater(ev["polyploid_orth_gate2a_ab"]["domain_b"]["mrr_ppm"], ev["naive_sum_ab"]["domain_b"]["mrr_ppm"])
            self.assertGreater(ev["polyploid_orth_gate2a_ab"]["pool_ab"]["mrr_ppm"], ev["naive_sum_ab"]["pool_ab"]["mrr_ppm"])
            self.assertGreater(fc["naive_gate2a_max_cos_ppm"], 800_000)
            self.assertLess(fc["orth_gate2a_max_cos_ppm"], 5000)

            # Fail-closed rollback & refusals
            rb = receipt["fail_closed_rollback_proofs"]
            self.assertFalse(rb["adversarial_degrading_patch"]["gate_decision"]["admitted"])
            self.assertTrue(rb["adversarial_degrading_patch"]["bit_identical_rollback_preserved"])
            self.assertEqual(rb["naive_non_orthogonal_sheaf_h1_refusal"]["status"], "SHEAF_H1_OBSTRUCTION_REFUSED")
            self.assertEqual(rb["tampered_1bit_patch_refusal"]["status"], "DELTA_PATCH_SEAL_TAMPER_DETECTED")
            self.assertEqual(rb["wrong_target_locus_refusal"]["status"], "DELTA_PATCH_TARGET_BINDING_MISMATCH")

            # Bit-exact parity across Python + Native AVX2 + Native Scalar
            par = receipt["parity_proofs"]
            self.assertTrue(par["all_python_substrates_bit_exact"])
            self.assertTrue(par["native_slice_parity"]["native_checked"])
            self.assertTrue(par["native_slice_parity"]["avx2_parity_exact"])
            self.assertTrue(par["native_slice_parity"]["scalar_parity_exact"])

    def test_cross_repo_capability_envelopes_and_resolver_execution(self) -> None:
        """Verify 15-key vl.capability-envelope.v1 manifests via live CapabilityResolver."""
        cap_dir = _REPO_ROOT / "capabilities"
        expected_ids = (
            "agent-improv.gtn.teacher-free-self-improve",
            "agent-improv.gtn.polyploid-zero-forgetting",
        )
        for ident in expected_ids:
            fp = cap_dir / f"{ident}.capability.json"
            self.assertTrue(fp.is_file(), f"Missing capability manifest: {fp}")
            env = json.loads(fp.read_text(encoding="utf-8"))
            self.assertEqual(len(env), 15)
            self.assertEqual(env["schema"], CAPABILITY_ENVELOPE_SCHEMA)
            self.assertEqual(env["provenance"]["envelope_sha256"], compute_envelope_sha256(env))

        vld_root = _VL_ROOT / "VLD Genomic-Algebra"
        if not (_VL_PY / "vl" / "capability_protocol.py").is_file() or not vld_root.is_dir():
            return

        from vl.capability_protocol import (
            CapabilityResolver,
            RuntimeHostProfile,
            verify_execution_receipt,
        )

        resolver = CapabilityResolver(
            host_profile=RuntimeHostProfile(max_wall_seconds=90.0),
            verify_artifacts=True,
            strict_keys=True,
        )
        discovered = resolver.discover([vld_root, _REPO_ROOT], strict=True)
        discovered_ids = {cap.identity for cap in discovered}
        for ident in expected_ids:
            self.assertIn(ident, discovered_ids)

        dag = resolver.resolve_dependency_dag("agent-improv.gtn.polyploid-zero-forgetting")
        dag_ids = [c.identity for c in dag]
        self.assertEqual(
            dag_ids,
            [
                "vld.model-manifest.selective-acquire",
                "vld.gtn.selective-zero-float-infer",
                "vld.gtn.delta-patch-repair",
                "agent-improv.gtn.teacher-free-self-improve",
                "agent-improv.gtn.polyploid-zero-forgetting",
            ],
        )

        rec_improve = resolver.execute(
            "agent-improv.gtn.teacher-free-self-improve",
            {"domain": "domain_a", "k_cone": 2, "k_con": 4, "n_steps": 12},
        )
        self.assertTrue(verify_execution_receipt(rec_improve))
        self.assertEqual(rec_improve.output["full_get_requests"], 0)
        self.assertLess(rec_improve.output["acquisition_ratio_ppm"], 20000)

        rec_poly = resolver.execute(
            "agent-improv.gtn.polyploid-zero-forgetting",
            {"k_cone": 2, "k_con": 4, "n_steps": 16},
        )
        self.assertTrue(verify_execution_receipt(rec_poly))
        self.assertEqual(rec_poly.output["orth_forgetting_on_a_ppm"], 0)
        self.assertTrue(rec_poly.output["naive_sheaf_h1_refused"])
        self.assertTrue(rec_poly.output["adversarial_rollback_verified"])


if __name__ == "__main__":
    unittest.main()
