r"""Module 18 Campaign: OAS-Spectral Stage-1 + Corpus-Self-Calibrated LOO Normalization +
Two-Pass Borderline-Refusal Verification Controller.

Cold-start verifiable over frozen 3.55 bpp `.gtn2c` shards (zero BF16 weights used for
authoring, gating, or reranking):

Exp 1 — Corpus-Self-Calibrated LOO Energy & CSLS Normalization (Zero OOD Labels):
  - For each 96-doc LODO corpus D, computes leave-one-doc-out corpus free energy
    E_LOO(d_i; D \ {d_i}) and LOO CSLS to obtain (mu_E(D), sigma_E(D)) with zero queries.
  - Compares raw `energy_lse` vs. corpus-normalized `z_energy_loo` and `z_csls_loo` on
    both `hand_abtt_k1_4KB` and `oas_cone_orth_r16_g010_52KB` (Pooled AUROC + worst-fold drift).

Exp 2 — Two-Pass Borderline-Refusal Verification Controller (600 LODO Mixed Queries):
  - Stage 1: `oas_cone_orth_r16_g010` (52.69 KB) or `hand_abtt_k1` (4.0 KB) + pure SMART MaxSim.
  - Stage 2: `composed_core_plus_abtt_k1` (868 KB) + `fused_csls_idf_energy` + pure SMART MaxSim.
  - 4-outcome routing:
      g_O1 < tau_low                    -> REFUSE_FAST (1.0x pass)
      tau_low <= g_O1 < tau_high        -> Stage-2 Verify -> REFUSE_S2 or ADMIT_S2_VERIFY (2.0x pass)
      g_O1 >= tau_high & g_C1 < tau_E   -> ESCALATE_S2 (2.0x pass)
      g_O1 >= tau_high & g_C1 >= tau_E  -> ADMIT_S1 (1.0x pass)
  - Strictly out-of-fold calibrated across the 5 LODO folds; compares directly against
    Module 17's single-pass refusal baseline on Unans Recall, Worst-Fold Recall, Refusal F1,
    Admitted Answerable MRR/Top-1, and Effective Forward Passes.

Exp 3 — Hash-Chained Two-Pass Verification Ledger (`two_pass_controller_ledger.jsonl`):
  - 600-entry SHA-256 hash-chained decision log cold-verified from disk.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import torch

_THIS_DIR = Path(__file__).resolve().parent
_IMPROV_DIR = _THIS_DIR.parent
if str(_IMPROV_DIR) not in sys.path:
    sys.path.insert(0, str(_IMPROV_DIR))

from continual_gtn2d_evolution.domain_b_corpus import DOMAIN_B_TEST_PAIRS, DOMAIN_B_TRAIN_PAIRS
from continual_gtn2d_scaling.domains_cd_corpus import (
    DOMAIN_C_TEST_PAIRS,
    DOMAIN_C_TRAIN_PAIRS,
    DOMAIN_D_TEST_PAIRS,
    DOMAIN_D_TRAIN_PAIRS,
)
from epistemic_gtn2d_retrieval.epistemic_core import (
    compute_confidence_scores,
    forward_with_token_states,
)
from epistemic_spectral_controller.run_epistemic_spectral_campaign import (
    evaluate_lodo_open_world_signals,
)
from gtn_activation_repair.activation_repair import load_sealed_gtn2d_patch
from gtn_activation_repair.gemma2_text_runner import (
    MANIFEST_PATH,
    load_lm_weights_from_gtn2c,
    load_tokenizer,
    tokenize_batch,
)
from gtn_activation_repair.run_activation_repair_campaign import HELD_OUT_PAIRS
from handcrafted_gtn2d_operators.run_handcrafted_and_routing_campaign import compute_auroc
from routed_gtn2d_moe.run_routed_moe_campaign import BENCH_KEYS, DOM_KEYS
from sharded_self_improvement.domain_corpus import DOMAIN_TEST_PAIRS, DOMAIN_TRAIN_PAIRS


def _flatten_pairs(pairs: List[Tuple[str, str]]) -> List[str]:
    return [q for q, _ in pairs] + [d for _, d in pairs]


def _smart_maxsim_rect(
    q_toks: List[np.ndarray],
    d_toks: List[np.ndarray],
    sim_mat: np.ndarray,
    u1_tok: np.ndarray,
    top_c: int = 15,
) -> np.ndarray:
    n_q, n_d = sim_mat.shape
    out = np.full((n_q, n_d), -1e9, dtype=np.float64)

    def _prep(m: np.ndarray) -> np.ndarray:
        x = m.astype(np.float64)
        x = x - (x @ u1_tok) @ u1_tok.T
        return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-8)

    qp = [_prep(m) for m in q_toks]
    dp = [_prep(m) for m in d_toks]
    k = min(top_c, n_d)
    for i in range(n_q):
        cands = np.argsort(-sim_mat[i])[:k]
        qi = qp[i]
        for j in cands:
            out[i, j] = float(np.mean((qi @ dp[j].T).max(axis=1)))
    return out


def compute_corpus_loo_normalized_signals(
    embs_by_bench: Dict[str, torch.Tensor],
    fold_records: List[Dict[str, Any]],
    temp_e: float = 0.08,
    csls_k: int = 10,
) -> Dict[str, Any]:
    """Attach corpus-self-calibrated leave-one-doc-out (LOO) normalized energy and CSLS to fold_records.

    For each LODO fold's 96-doc corpus D (zero queries used for calibration):
      - E_LOO(d_i) = T * log sum_{j != i} exp(cos(d_i, d_j) / T)
      - z_energy_loo(q) = (E(q; D) - mean(E_LOO)) / std(E_LOO)
      - Similarly for LOO CSLS top-1 across docs.
    """
    ds_all = torch.cat([embs_by_bench[b][embs_by_bench[b].shape[0] // 2 :] for b in BENCH_KEYS], dim=0).numpy().astype(np.float64)

    for rec in fold_records:
        d_sub = ds_all[rec["doc_idx"]]  # [96, 768]
        n_d = d_sub.shape[0]
        sim_dd = (d_sub @ d_sub.T).astype(np.float64)
        # Mask diagonal out for leave-one-out corpus statistics
        sim_dd_loo = sim_dd.copy()
        np.fill_diagonal(sim_dd_loo, -1e9)

        # LOO Corpus Free Energy per doc
        s_max = np.max(sim_dd_loo, axis=1, keepdims=True)
        # Subtract 1/N bias implicitly via same N-1 vs N scaling (log(N/(N-1)) is tiny ~0.01)
        e_loo = s_max[:, 0] + temp_e * np.log(np.sum(np.exp((sim_dd_loo - s_max) / temp_e), axis=1))
        mu_e = float(np.mean(e_loo))
        sd_e = max(float(np.std(e_loo)), 1e-8)

        # LOO CSLS top-1 per doc
        k = min(csls_k, n_d - 1)
        r_d = np.sort(sim_dd_loo, axis=1)[:, -k:].mean(axis=1)  # [N_d]
        csls_dd = 2.0 * sim_dd_loo - r_d[:, None] - r_d[None, :]
        np.fill_diagonal(csls_dd, -1e9)
        csls_loo_top1 = np.max(csls_dd, axis=1)
        mu_c = float(np.mean(csls_loo_top1))
        sd_c = max(float(np.std(csls_loo_top1)), 1e-8)

        e_q = rec["signals"]["energy_lse"]
        c_q = rec["signals"]["csls_top1"]
        rec["signals"]["z_energy_loo"] = (e_q - mu_e) / sd_e
        rec["signals"]["z_csls_loo"] = (c_q - mu_c) / sd_c
        rec["loo_stats"] = {
            "mu_e": round(mu_e, 5),
            "sd_e": round(sd_e, 5),
            "mu_c": round(mu_c, 5),
            "sd_c": round(sd_c, 5),
        }

    # Evaluate pooled AUROC + fold-to-fold threshold stability at OOF quantile ref_q=0.20
    summary: Dict[str, Any] = {}
    for sig_key in ("energy_lse", "z_energy_loo", "csls_top1", "z_csls_loo"):
        ans_all = np.concatenate([r["signals"][sig_key][r["q_ans_mask"]] for r in fold_records])
        unans_all = np.concatenate([r["signals"][sig_key][r["q_unans_mask"]] for r in fold_records])
        auroc = compute_auroc(ans_all, unans_all)

        fold_unans_rec: List[float] = []
        fold_false_ref: List[float] = []
        for f in range(len(fold_records)):
            tr_vals = np.concatenate([fold_records[j]["signals"][sig_key] for j in range(len(fold_records)) if j != f])
            tau = float(np.quantile(tr_vals, 0.20))
            val = fold_records[f]["signals"][sig_key]
            ref = val < tau
            fold_unans_rec.append(float(np.mean(ref[fold_records[f]["q_unans_mask"]])))
            fold_false_ref.append(float(np.mean(ref[fold_records[f]["q_ans_mask"]])))

        summary[sig_key] = {
            "pooled_auroc": auroc,
            "oof20_mean_unans_recall": round(float(np.mean(fold_unans_rec)), 4),
            "oof20_worst_fold_unans_recall": round(float(min(fold_unans_rec)), 4),
            "oof20_std_unans_recall": round(float(np.std(fold_unans_rec)), 4),
            "oof20_mean_false_refusal": round(float(np.mean(fold_false_ref)), 4),
            "oof20_std_false_refusal": round(float(np.std(fold_false_ref)), 4),
        }
    return summary


def run_two_pass_borderline_controller(
    fold_records_s1: List[Dict[str, Any]],
    fold_records_s2: List[Dict[str, Any]],
    q_tokens_s1: List[np.ndarray],
    d_tokens_s1: List[np.ndarray],
    q_tokens_s2: List[np.ndarray],
    d_tokens_s2: List[np.ndarray],
    u1_tok: np.ndarray,
    s1_open_key: str,
    s2_open_key: str,
    merkle_root: str,
    s1_sha: str,
    s2_sha: str,
    ledger_path: Path,
) -> Dict[str, Any]:
    """Evaluate 1-pass vs. 2-pass borderline-refusal verification across all 600 LODO mixed queries."""
    fold_cache: List[Dict[str, Any]] = []
    for rec1, rec2 in zip(fold_records_s1, fold_records_s2):
        doc_idx = rec1["doc_idx"]
        sim_s1 = rec1["sim"]
        sim_s2 = rec2["sim"]
        d_tok_s1_sub = [d_tokens_s1[i] for i in doc_idx]
        d_tok_s2_sub = [d_tokens_s2[i] for i in doc_idx]

        s1_late = _smart_maxsim_rect(q_tokens_s1, d_tok_s1_sub, sim_s1, u1_tok, top_c=15)
        s1_hyb = np.where(s1_late > -1e8, sim_s1 + 0.3 * s1_late, sim_s1 - 10.0)
        s2_late = _smart_maxsim_rect(q_tokens_s2, d_tok_s2_sub, sim_s2, u1_tok, top_c=15)
        s2_hyb = np.where(s2_late > -1e8, sim_s2 + 0.3 * s2_late, sim_s2 - 10.0)

        doc_pos_map = {int(orig_d): col for col, orig_d in enumerate(doc_idx)}
        ranks_s1 = np.full(120, -1, dtype=np.int64)
        ranks_s2 = np.full(120, -1, dtype=np.int64)
        top1_s1 = np.argmax(s1_hyb, axis=1)
        top1_s2 = np.argmax(s2_hyb, axis=1)
        for q_i in range(120):
            if rec1["q_ans_mask"][q_i]:
                true_col = doc_pos_map[q_i]
                ranks_s1[q_i] = int(np.where(np.argsort(-s1_hyb[q_i]) == true_col)[0][0]) + 1
                ranks_s2[q_i] = int(np.where(np.argsort(-s2_hyb[q_i]) == true_col)[0][0]) + 1

        fold_cache.append({
            "fold_idx": rec1["fold_idx"],
            "held_out_bench": rec1["held_out_bench"],
            "q_ans_mask": rec1["q_ans_mask"],
            "q_unans_mask": rec1["q_unans_mask"],
            "g_o1": rec1["signals"][s1_open_key],
            "g_c1": rec1["signals"]["z_score"],
            "g_o2": rec2["signals"][s2_open_key],
            "ranks_s1": ranks_s1,
            "ranks_s2": ranks_s2,
            "top1_s1": top1_s1,
            "top1_s2": top1_s2,
        })

    # Configs: (label, q_low_fast_refuse, q_high_borderline, q_s2_refuse, q_esc_closed)
    # When q_low == q_high, it is a 1-pass refusal gate (no borderline verification).
    configs = [
        ("1pass_oas_ref20_esc35", 0.20, 0.20, 0.20, 0.35),
        ("2pass_fast10_bord35_s2ref20_esc35", 0.10, 0.35, 0.20, 0.35),
        ("2pass_fast05_bord40_s2ref20_esc35", 0.05, 0.40, 0.20, 0.35),
        ("2pass_fast10_bord40_s2ref25_esc35", 0.10, 0.40, 0.25, 0.35),
        ("2pass_fast00_bord45_s2ref22_esc35", 0.00, 0.45, 0.22, 0.35),
    ]

    results: List[Dict[str, Any]] = []
    best_ledger_rows: List[Dict[str, Any]] = []
    best_ledger_label = ""
    best_f1 = -1.0

    for label, q_low, q_high, q_s2, q_esc in configs:
        tp_ref = fp_ref = fn_ref = tn_ref = 0
        counts = {"REFUSE_FAST": 0, "REFUSE_S2": 0, "ADMIT_S2_VERIFY": 0, "ESCALATE_S2": 0, "ADMIT_S1": 0}
        verify_stats = {"s2_rescued_ans": 0, "s2_caught_unans": 0, "s2_false_ref_ans": 0, "s2_missed_unans": 0}
        admitted_ans_ranks: List[int] = []
        fold_unans_recalls: List[float] = []
        fold_false_refs: List[float] = []
        rows_cfg: List[Dict[str, Any]] = []

        for f in range(len(BENCH_KEYS)):
            fc = fold_cache[f]
            tr_o1 = np.concatenate([fold_cache[j]["g_o1"] for j in range(len(BENCH_KEYS)) if j != f])
            tr_o2 = np.concatenate([fold_cache[j]["g_o2"] for j in range(len(BENCH_KEYS)) if j != f])

            tau_low = float(np.quantile(tr_o1, q_low)) if q_low > 0.0 else -1e9
            tau_high = float(np.quantile(tr_o1, q_high)) if q_high > 0.0 else -1e9
            tau_s2 = float(np.quantile(tr_o2, q_s2)) if q_s2 > 0.0 else -1e9

            tr_nonref_c1 = np.concatenate([
                fold_cache[j]["g_c1"][fold_cache[j]["g_o1"] >= tau_high]
                for j in range(len(BENCH_KEYS)) if j != f
            ])
            tau_e = float(np.quantile(tr_nonref_c1, q_esc)) if (q_esc > 0.0 and len(tr_nonref_c1) > 0) else -1e9

            f_tp = 0
            f_fp = 0
            for q_i in range(120):
                go1 = float(fc["g_o1"][q_i])
                gc1 = float(fc["g_c1"][q_i])
                go2 = float(fc["g_o2"][q_i])
                is_ans = bool(fc["q_ans_mask"][q_i])

                if go1 < tau_low:
                    action = "REFUSE_FAST"
                    counts[action] += 1
                    if not is_ans:
                        tp_ref += 1
                        f_tp += 1
                    else:
                        fp_ref += 1
                        f_fp += 1
                    chosen_doc = -1
                elif go1 < tau_high:
                    # Borderline zone -> Stage-2 verification
                    if go2 < tau_s2:
                        action = "REFUSE_S2"
                        counts[action] += 1
                        if not is_ans:
                            tp_ref += 1
                            f_tp += 1
                            verify_stats["s2_caught_unans"] += 1
                        else:
                            fp_ref += 1
                            f_fp += 1
                            verify_stats["s2_false_ref_ans"] += 1
                        chosen_doc = -1
                    else:
                        action = "ADMIT_S2_VERIFY"
                        counts[action] += 1
                        if is_ans:
                            tn_ref += 1
                            verify_stats["s2_rescued_ans"] += 1
                            admitted_ans_ranks.append(int(fc["ranks_s2"][q_i]))
                        else:
                            fn_ref += 1
                            verify_stats["s2_missed_unans"] += 1
                        chosen_doc = int(fc["top1_s2"][q_i])
                elif gc1 < tau_e:
                    action = "ESCALATE_S2"
                    counts[action] += 1
                    if is_ans:
                        tn_ref += 1
                        admitted_ans_ranks.append(int(fc["ranks_s2"][q_i]))
                    else:
                        fn_ref += 1
                    chosen_doc = int(fc["top1_s2"][q_i])
                else:
                    action = "ADMIT_S1"
                    counts[action] += 1
                    if is_ans:
                        tn_ref += 1
                        admitted_ans_ranks.append(int(fc["ranks_s1"][q_i]))
                    else:
                        fn_ref += 1
                    chosen_doc = int(fc["top1_s1"][q_i])

                rows_cfg.append({
                    "fold": fc["held_out_bench"],
                    "query_idx": q_i,
                    "is_answerable": is_ans,
                    "action": action,
                    "g_o1": round(go1, 5),
                    "g_c1": round(gc1, 5),
                    "g_o2": round(go2, 5),
                    "selected_doc_col": chosen_doc,
                })

            fold_unans_recalls.append(f_tp / 24.0)
            fold_false_refs.append(f_fp / 96.0)

        unans_rec = tp_ref / 120.0
        false_ref = fp_ref / 480.0
        ref_prec = tp_ref / max(tp_ref + fp_ref, 1)
        ref_f1 = (2.0 * ref_prec * unans_rec / max(ref_prec + unans_rec, 1e-12)) if tp_ref > 0 else 0.0
        r_arr = np.array(admitted_ans_ranks, dtype=np.float64)
        n_s2_runs = counts["REFUSE_S2"] + counts["ADMIT_S2_VERIFY"] + counts["ESCALATE_S2"]
        eff_passes = (600.0 + float(n_s2_runs)) / 600.0

        row_res = {
            "label": label,
            "params": {"q_low": q_low, "q_high": q_high, "q_s2": q_s2, "q_esc": q_esc},
            "counts": counts,
            "verify_breakdown": verify_stats,
            "unans_recall": round(unans_rec, 4),
            "worst_fold_unans_recall": round(float(min(fold_unans_recalls)), 4),
            "per_fold_unans_recall": {BENCH_KEYS[i]: round(fold_unans_recalls[i], 4) for i in range(len(BENCH_KEYS))},
            "ans_false_refusal": round(false_ref, 4),
            "worst_fold_false_refusal": round(float(max(fold_false_refs)), 4),
            "refusal_precision": round(ref_prec, 4),
            "refusal_f1": round(ref_f1, 4),
            "admitted_ans_mrr": round(float(np.mean(1.0 / r_arr)), 4) if len(r_arr) else 0.0,
            "admitted_ans_top1": round(float(np.mean(r_arr == 1.0)), 4) if len(r_arr) else 0.0,
            "admitted_ans_top3": round(float(np.mean(r_arr <= 3.0)), 4) if len(r_arr) else 0.0,
            "effective_passes": round(eff_passes, 3),
        }
        results.append(row_res)
        if ref_f1 > best_f1:
            best_f1 = ref_f1
            best_ledger_rows = rows_cfg
            best_ledger_label = label

    # Write & cold-verify SHA-256 hash-chained ledger for best Refusal-F1 configuration
    genesis = hashlib.sha256(
        f"GENESIS|{merkle_root}|{s1_sha}|{s2_sha}|{best_ledger_label}".encode("utf-8")
    ).hexdigest()
    prev_hash = genesis
    with open(ledger_path, "w", encoding="utf-8") as f_out:
        for step_id, row in enumerate(best_ledger_rows):
            rec_out = {"step_id": step_id, "prev_hash": prev_hash, **row}
            payload = json.dumps(rec_out, sort_keys=True, separators=(",", ":")).encode("utf-8")
            rec_hash = hashlib.sha256(payload).hexdigest()
            rec_out["record_hash"] = rec_hash
            f_out.write(json.dumps(rec_out, sort_keys=True) + "\n")
            prev_hash = rec_hash

    verified = 0
    check_prev = genesis
    with open(ledger_path, "r", encoding="utf-8") as f_in:
        for line in f_in:
            obj = json.loads(line)
            claimed = obj.pop("record_hash")
            assert obj["prev_hash"] == check_prev
            recomputed = hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
            assert recomputed == claimed
            check_prev = claimed
            verified += 1

    return {
        "s1_open_gate": s1_open_key,
        "s2_open_gate": s2_open_key,
        "operating_points": results,
        "best_f1_label": best_ledger_label,
        "ledger": {
            "path": ledger_path.name,
            "entries_verified": verified,
            "total_entries": len(best_ledger_rows),
            "terminal_sha256": check_prev,
        },
    }


def main() -> None:
    t0 = time.perf_counter()
    print("=== Module 18: OAS Stage-1 + Corpus-LOO Normalization + Two-Pass Borderline Verification ===")

    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    merkle_root = manifest["merkle_root"]

    tokenizer = load_tokenizer()
    w_gtn, gtn_meta = load_lm_weights_from_gtn2c(verify_seals=True)

    train_pairs = {
        "dom_a": DOMAIN_TRAIN_PAIRS,
        "dom_b": DOMAIN_B_TRAIN_PAIRS,
        "dom_c": DOMAIN_C_TRAIN_PAIRS,
        "dom_d": DOMAIN_D_TRAIN_PAIRS,
    }
    test_pairs = {
        "dom_a": DOMAIN_TEST_PAIRS,
        "dom_b": DOMAIN_B_TEST_PAIRS,
        "dom_c": DOMAIN_C_TEST_PAIRS,
        "dom_d": DOMAIN_D_TEST_PAIRS,
        "general": HELD_OUT_PAIRS,
    }
    train_toks = {k: tokenize_batch(tokenizer, _flatten_pairs(v)) for k, v in train_pairs.items()}
    test_toks = {k: tokenize_batch(tokenizer, _flatten_pairs(v)) for k, v in test_pairs.items()}

    # Unlabeled token cone u1_tok for R2 MaxSim
    train_tok_vecs: List[np.ndarray] = []
    for k in DOM_KEYS:
        ids, mask = train_toks[k]
        _, h_norm = forward_with_token_states(w_gtn, ids, mask)
        m_np = mask.numpy() > 0.5
        h_np = h_norm.numpy()
        for r in range(h_np.shape[0]):
            train_tok_vecs.append(h_np[r][m_np[r]])
    all_tr_toks = np.concatenate(train_tok_vecs, axis=0).astype(np.float64)
    _, _, vt_tok = np.linalg.svd(all_tr_toks, full_matrices=False)
    u1_tok = vt_tok[0:1, :].T

    # Load verified sealed `.gtn2d` operators from Modules 14 & 17
    abtt1_path = _IMPROV_DIR / "handcrafted_gtn2d_operators" / "patches" / "hand_unlabeled_abtt_k1.gtn2d"
    oas16_path = _IMPROV_DIR / "epistemic_spectral_controller" / "patches" / "oas_cone_orth_r16_g010.gtn2d"
    s2_path = _IMPROV_DIR / "handcrafted_gtn2d_operators" / "patches" / "composed_core_plus_hand_abtt_k1.gtn2d"

    d_abtt1 = load_sealed_gtn2d_patch(abtt1_path)
    d_oas16 = load_sealed_gtn2d_patch(oas16_path)
    d_s2 = load_sealed_gtn2d_patch(s2_path)
    oas_sha = hashlib.sha256(oas16_path.read_bytes()).hexdigest()[:16]
    s2_sha = hashlib.sha256(s2_path.read_bytes()).hexdigest()[:16]

    embs_abtt1: Dict[str, torch.Tensor] = {}
    embs_oas16: Dict[str, torch.Tensor] = {}
    embs_s2: Dict[str, torch.Tensor] = {}
    q_toks_s1: List[np.ndarray] = []
    d_toks_s1: List[np.ndarray] = []
    q_toks_s2: List[np.ndarray] = []
    d_toks_s2: List[np.ndarray] = []
    q_ids_all: List[np.ndarray] = []
    d_ids_all: List[np.ndarray] = []

    for b in BENCH_KEYS:
        ids, mask = test_toks[b]
        n_q = ids.shape[0] // 2
        m_np = mask.numpy() > 0.5
        ids_np = ids.numpy()

        e_a, _ = forward_with_token_states(w_gtn, ids, mask, deltas=d_abtt1)
        e_o, h_o = forward_with_token_states(w_gtn, ids, mask, deltas=d_oas16)
        e_2, h_2 = forward_with_token_states(w_gtn, ids, mask, deltas=d_s2)
        embs_abtt1[b] = e_a
        embs_oas16[b] = e_o
        embs_s2[b] = e_2

        ho_np = h_o.numpy()
        h2_np = h_2.numpy()
        for r in range(n_q):
            q_toks_s1.append(ho_np[r][m_np[r]])
            q_toks_s2.append(h2_np[r][m_np[r]])
            q_ids_all.append(ids_np[r][m_np[r]])
        for r in range(n_q, 2 * n_q):
            d_toks_s1.append(ho_np[r][m_np[r]])
            d_toks_s2.append(h2_np[r][m_np[r]])
            d_ids_all.append(ids_np[r][m_np[r]])

    # -----------------------------------------------------------------------
    # EXP 1: Corpus-Self-Calibrated LOO Energy & CSLS Normalization
    # -----------------------------------------------------------------------
    _, folds_abtt1 = evaluate_lodo_open_world_signals(embs_abtt1, q_toks_s1, d_toks_s1, q_ids_all, d_ids_all, u1_tok)
    _, folds_oas16 = evaluate_lodo_open_world_signals(embs_oas16, q_toks_s1, d_toks_s1, q_ids_all, d_ids_all, u1_tok)
    _, folds_s2 = evaluate_lodo_open_world_signals(embs_s2, q_toks_s2, d_toks_s2, q_ids_all, d_ids_all, u1_tok)

    exp1_abtt1 = compute_corpus_loo_normalized_signals(embs_abtt1, folds_abtt1)
    exp1_oas16 = compute_corpus_loo_normalized_signals(embs_oas16, folds_oas16)

    # Pick the better Stage-1 open-world signal on OAS-r16 between raw energy_lse and z_energy_loo
    s1_best_key = (
        "z_energy_loo"
        if exp1_oas16["z_energy_loo"]["oof20_worst_fold_unans_recall"] > exp1_oas16["energy_lse"]["oof20_worst_fold_unans_recall"]
        or (
            exp1_oas16["z_energy_loo"]["oof20_worst_fold_unans_recall"] == exp1_oas16["energy_lse"]["oof20_worst_fold_unans_recall"]
            and exp1_oas16["z_energy_loo"]["pooled_auroc"] >= exp1_oas16["energy_lse"]["pooled_auroc"]
        )
        else "energy_lse"
    )

    # -----------------------------------------------------------------------
    # EXP 2 & 3: Two-Pass Borderline-Refusal Controller + Hash-Chained Ledger
    # -----------------------------------------------------------------------
    ledger_path = _THIS_DIR / "two_pass_controller_ledger.jsonl"
    exp2_res = run_two_pass_borderline_controller(
        fold_records_s1=folds_oas16,
        fold_records_s2=folds_s2,
        q_tokens_s1=q_toks_s1,
        d_tokens_s1=d_toks_s1,
        q_tokens_s2=q_toks_s2,
        d_tokens_s2=d_toks_s2,
        u1_tok=u1_tok,
        s1_open_key=s1_best_key,
        s2_open_key="fused_csls_idf_energy",
        merkle_root=merkle_root,
        s1_sha=oas_sha,
        s2_sha=s2_sha,
        ledger_path=ledger_path,
    )

    total_s = round(time.perf_counter() - t0, 3)
    receipt = {
        "schema_version": "two_pass_refusal_controller_v1",
        "total_runtime_s": total_s,
        "bf16_used": False,
        "base_shards_meta": gtn_meta,
        "exp1_corpus_loo_normalization": {
            "hand_abtt_k1_4KB": exp1_abtt1,
            "oas_cone_orth_r16_g010_52KB": exp1_oas16,
            "selected_s1_open_gate": s1_best_key,
        },
        "exp2_two_pass_borderline_controller": exp2_res,
    }
    receipt_path = _THIS_DIR / "two_pass_controller_receipt.json"
    with open(receipt_path, "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2)

    print(f"\nCOMPLETED two_pass_refusal_controller in {total_s:.3f}s")
    print("\n--- EXP 1: CORPUS-SELF-CALIBRATED LOO NORMALIZATION (OOF ref_q=0.20) ---")
    for mname, d in (("hand_abtt_k1_4KB", exp1_abtt1), ("oas_cone_orth_r16_g010_52KB", exp1_oas16)):
        print(f"[{mname}]")
        for sk, v in d.items():
            print(
                f"  {sk:14s} | AUROC={v['pooled_auroc']:.4f} | "
                f"UnansRec={v['oof20_mean_unans_recall']*100:4.1f}% (worst={v['oof20_worst_fold_unans_recall']*100:4.1f}%, std={v['oof20_std_unans_recall']*100:4.1f}%) | "
                f"FalseRef={v['oof20_mean_false_refusal']*100:4.1f}% (std={v['oof20_std_false_refusal']*100:4.1f}%)"
            )

    print(f"\n--- EXP 2: TWO-PASS BORDERLINE VERIFICATION (S1={s1_best_key} on OAS-r16, S2=fused_csls_idf_energy) ---")
    for op in exp2_res["operating_points"]:
        vb = op["verify_breakdown"]
        print(
            f"{op['label']:34s} | UnansRec={op['unans_recall']*100:4.1f}% (worst={op['worst_fold_unans_recall']*100:4.1f}%) "
            f"FalseRef={op['ans_false_refusal']*100:4.1f}% RefF1={op['refusal_f1']:.4f} | "
            f"AdmMRR={op['admitted_ans_mrr']:.4f} T1={op['admitted_ans_top1']*100:4.1f}% | "
            f"Passes={op['effective_passes']:.3f}x | S2(resc={vb['s2_rescued_ans']}, caught={vb['s2_caught_unans']})"
        )
    led = exp2_res["ledger"]
    print(f"Ledger verified ({exp2_res['best_f1_label']}): {led['entries_verified']}/{led['total_entries']} sha256={led['terminal_sha256'][:24]}...")


if __name__ == "__main__":
    main()
