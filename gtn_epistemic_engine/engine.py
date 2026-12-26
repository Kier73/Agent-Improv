r"""Zero-BF16 Epistemic Retrieval Engine over Sealed `.gtn2c` Shards and `.gtn2d` Operators.

Packages the full verified stack (Modules 3–18) into a reusable local index + query engine:
  - Frozen 3.55 bpp `.gtn2c` shards (30/30 SHA-256 seal-verified at load, zero BF16 weights).
  - Stage 1: 52.69 KB analytical `oas_cone_orth_r16_g010.gtn2d` + pure SMART hybrid MaxSim.
  - Stage 2: 868.0 KB `composed_core_plus_hand_abtt_k1.gtn2d` + `fused_csls_idf_energy` + SMART MaxSim.
  - Zero-label corpus self-calibration: computes leave-one-doc-out (LOO) corpus energy & CSLS
    baselines directly from the indexed documents (no labeled OOD training data required).
  - Two-Pass Epistemic Controller: `REFUSE_FAST`, `REFUSE_S2`, `ADMIT_S2_VERIFY`, `ESCALATE_S2`, `ADMIT_S1`.
  - TEMP-style SHA-256 hash-chained query/decision ledger with independent cold-start verifier.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import torch

_THIS_DIR = Path(__file__).resolve().parent
_IMPROV_DIR = _THIS_DIR.parent
if str(_IMPROV_DIR) not in sys.path:
    sys.path.insert(0, str(_IMPROV_DIR))

from epistemic_gtn2d_retrieval.epistemic_core import forward_with_token_states
from gtn_activation_repair.activation_repair import load_sealed_gtn2d_patch
from gtn_activation_repair.gemma2_text_runner import (
    MANIFEST_PATH,
    load_lm_weights_from_gtn2c,
    load_tokenizer,
    tokenize_batch,
)

DEFAULT_S1_PATCH = _IMPROV_DIR / "epistemic_spectral_controller" / "patches" / "oas_cone_orth_r16_g010.gtn2d"
DEFAULT_S2_PATCH = _IMPROV_DIR / "handcrafted_gtn2d_operators" / "patches" / "composed_core_plus_hand_abtt_k1.gtn2d"
SPECIAL_TOKEN_IDS = (0, 1, 2)


def chunk_text_file(path: Path, max_chars: int = 650, min_chars: int = 80) -> List[Dict[str, Any]]:
    """Deterministically chunk a Markdown/text file by headings and paragraphs with exact line spans."""
    raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    chunks: List[Dict[str, Any]] = []
    cur_heading = path.name
    buf_lines: List[str] = []
    buf_start = 1

    def _flush(end_line: int) -> None:
        text = "\n".join(buf_lines).strip()
        # Strip pure code fences / noise-only blocks if too short
        cleaned = re.sub(r"\s+", " ", text).strip()
        if len(cleaned) >= min_chars:
            full_text = f"{cur_heading}: {cleaned}" if cur_heading and not cleaned.startswith(cur_heading) else cleaned
            chunks.append({
                "source_path": str(path),
                "source_name": f"{path.parent.name}/{path.name}",
                "heading": cur_heading,
                "start_line": buf_start,
                "end_line": end_line,
                "text": full_text[: max_chars + 160],
                "chunk_sha256": hashlib.sha256(full_text.encode("utf-8")).hexdigest()[:16],
            })

    for idx, line in enumerate(raw_lines, start=1):
        stripped = line.strip()
        if stripped.startswith("#"):
            if buf_lines:
                _flush(idx - 1)
                buf_lines = []
            cur_heading = stripped.lstrip("#").strip() or path.name
            buf_start = idx
            continue

        if not stripped:
            if sum(len(x) for x in buf_lines) >= max_chars // 2:
                _flush(idx - 1)
                buf_lines = []
                buf_start = idx + 1
            continue

        if not buf_lines:
            buf_start = idx
        buf_lines.append(stripped)
        if sum(len(x) for x in buf_lines) >= max_chars:
            _flush(idx)
            buf_lines = []
            buf_start = idx + 1

    if buf_lines:
        _flush(len(raw_lines))
    return chunks


def verify_ledger_file(ledger_path: Path) -> Tuple[bool, int, str]:
    """Cold-start verify a SHA-256 hash-chained query ledger from disk."""
    if not ledger_path.exists():
        return False, 0, ""
    lines = [ln for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        return True, 0, ""
    prev_hash = None
    verified = 0
    for ln in lines:
        obj = json.loads(ln)
        claimed = obj.pop("record_hash", None)
        if claimed is None:
            return False, verified, ""
        if prev_hash is not None and obj.get("prev_hash") != prev_hash:
            return False, verified, ""
        recomputed = hashlib.sha256(
            json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if recomputed != claimed:
            return False, verified, ""
        prev_hash = claimed
        verified += 1
    return True, verified, str(prev_hash or "")


class GtnEpistemicEngine:
    """Reusable zero-BF16 epistemic retrieval engine with two-pass refusal and hash-chained receipts."""

    def __init__(
        self,
        s1_patch_path: Path = DEFAULT_S1_PATCH,
        s2_patch_path: Path = DEFAULT_S2_PATCH,
        verify_seals: bool = True,
    ) -> None:
        t0 = time.perf_counter()
        with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
            manifest = json.load(f)
        self.shard_merkle_root: str = manifest["merkle_root"]
        self.tokenizer = load_tokenizer()
        self.w_gtn, self.gtn_meta = load_lm_weights_from_gtn2c(verify_seals=verify_seals)

        self.s1_patch_path = Path(s1_patch_path)
        self.s2_patch_path = Path(s2_patch_path)
        self.deltas_s1 = load_sealed_gtn2d_patch(self.s1_patch_path)
        self.deltas_s2 = load_sealed_gtn2d_patch(self.s2_patch_path)
        self.s1_sha = hashlib.sha256(self.s1_patch_path.read_bytes()).hexdigest()[:16]
        self.s2_sha = hashlib.sha256(self.s2_patch_path.read_bytes()).hexdigest()[:16]
        self.load_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        # Populated by index_files() or load_index()
        self.chunks: List[Dict[str, Any]] = []
        self.d_embs_s1: Optional[np.ndarray] = None
        self.d_embs_s2: Optional[np.ndarray] = None
        self.d_toks_s1: List[np.ndarray] = []
        self.d_toks_s2: List[np.ndarray] = []
        self.d_ids: List[np.ndarray] = []
        self.u1_tok: Optional[np.ndarray] = None
        self.df: Dict[int, int] = {}
        self.index_meta: Dict[str, Any] = {}

    def _encode_batch(
        self,
        texts: Sequence[str],
        deltas: Dict[str, Tuple[torch.Tensor, torch.Tensor]],
        batch_size: int = 32,
    ) -> Tuple[np.ndarray, List[np.ndarray], List[np.ndarray]]:
        all_embs: List[np.ndarray] = []
        all_toks: List[np.ndarray] = []
        all_ids: List[np.ndarray] = []
        for start in range(0, len(texts), batch_size):
            batch = list(texts[start : start + batch_size])
            ids, mask = tokenize_batch(self.tokenizer, batch)
            embs, h_norm = forward_with_token_states(self.w_gtn, ids, mask, deltas=deltas)
            all_embs.append(embs.detach().cpu().numpy().astype(np.float64))
            m_np = mask.numpy() > 0.5
            h_np = h_norm.detach().cpu().numpy().astype(np.float32)
            ids_np = ids.numpy()
            for r in range(len(batch)):
                all_toks.append(h_np[r][m_np[r]])
                all_ids.append(ids_np[r][m_np[r]])
        return np.concatenate(all_embs, axis=0), all_toks, all_ids

    @staticmethod
    def _compute_loo_corpus_stats(d_embs: np.ndarray, temp_e: float = 0.08, csls_k: int = 10) -> Dict[str, Any]:
        """Self-calibrate corpus energy and CSLS distributions via leave-one-doc-out (zero queries)."""
        n_d = d_embs.shape[0]
        sim_dd = (d_embs @ d_embs.T).astype(np.float64)
        sim_loo = sim_dd.copy()
        np.fill_diagonal(sim_loo, -1e9)

        # LOO Corpus Free Energy
        s_max = np.max(sim_loo, axis=1, keepdims=True)
        e_loo = s_max[:, 0] + temp_e * np.log(np.sum(np.exp((sim_loo - s_max) / temp_e), axis=1))

        # LOO CSLS top-1
        k = min(csls_k, max(1, n_d - 1))
        r_d = np.sort(sim_loo, axis=1)[:, -k:].mean(axis=1)
        csls_dd = 2.0 * sim_loo - r_d[:, None] - r_d[None, :]
        np.fill_diagonal(csls_dd, -1e9)
        csls_loo_top1 = np.max(csls_dd, axis=1)

        return {
            "n_docs": int(n_d),
            "temp_e": temp_e,
            "csls_k": k,
            "r_d": r_d.tolist(),
            "mu_e": float(np.mean(e_loo)),
            "sd_e": max(float(np.std(e_loo)), 1e-8),
            "q10_e": float(np.quantile(e_loo, 0.10)),
            "q25_e": float(np.quantile(e_loo, 0.25)),
            "mu_c": float(np.mean(csls_loo_top1)),
            "sd_c": max(float(np.std(csls_loo_top1)), 1e-8),
            "q10_c": float(np.quantile(csls_loo_top1, 0.10)),
            "q25_c": float(np.quantile(csls_loo_top1, 0.25)),
        }

    def index_files(self, paths: Sequence[Path], index_dir: Path, max_chars: int = 650) -> Dict[str, Any]:
        """Chunk, encode, self-calibrate, and persist a verifiable local index."""
        t0 = time.perf_counter()
        chunks: List[Dict[str, Any]] = []
        for p in paths:
            chunks.extend(chunk_text_file(Path(p), max_chars=max_chars))
        if not chunks:
            raise ValueError("No indexable chunks extracted from provided files.")

        texts = [c["text"] for c in chunks]
        e1, t1, d_ids = self._encode_batch(texts, self.deltas_s1)
        e2, t2, _ = self._encode_batch(texts, self.deltas_s2)

        # Estimate token cone u1_tok directly from indexed corpus tokens (zero external data!)
        tok_sample = np.concatenate(t1, axis=0).astype(np.float64)
        if tok_sample.shape[0] > 3000:
            step = max(1, tok_sample.shape[0] // 3000)
            tok_sample = tok_sample[::step]
        _, _, vt_tok = np.linalg.svd(tok_sample, full_matrices=False)
        u1_tok = vt_tok[0:1, :].T  # [512, 1]

        # Build corpus document frequency table for IDF-weighted MaxSim
        df: Dict[int, int] = {}
        for dids in d_ids:
            for tid in set(int(x) for x in dids if int(x) not in SPECIAL_TOKEN_IDS):
                df[tid] = df.get(tid, 0) + 1

        self.chunks = chunks
        self.d_embs_s1 = e1
        self.d_embs_s2 = e2
        self.d_toks_s1 = t1
        self.d_toks_s2 = t2
        self.d_ids = d_ids
        self.u1_tok = u1_tok
        self.df = df

        loo_s1 = self._compute_loo_corpus_stats(e1, temp_e=0.08, csls_k=10)
        loo_s2 = self._compute_loo_corpus_stats(e2, temp_e=0.08, csls_k=10)

        # Length-matched short-query self-calibration (zero external labels):
        # Score up to 48 short 14-word lead clauses from indexed chunks against the corpus
        # EXCLUDING their own chunk so the calibration geometry matches real short queries.
        step_q = max(1, len(chunks) // 48)
        cal_idx = list(range(0, len(chunks), step_q))[:48]
        cal_texts = [" ".join(chunks[i]["text"].split()[:14]) for i in cal_idx]
        cq_e1, cq_t1, cq_ids = self._encode_batch(cal_texts, self.deltas_s1)
        cq_e2, cq_t2, _ = self._encode_batch(cal_texts, self.deltas_s2)

        def _short_cal_stats(
            cq_e: np.ndarray, cq_t: List[np.ndarray], d_e: np.ndarray, d_t: List[np.ndarray], loo: Dict[str, Any]
        ) -> Dict[str, float]:
            top1s, energies, idfs = [], [], []
            temp_e = float(loo["temp_e"])
            for row_i, orig_i in enumerate(cal_idx):
                sim = (cq_e[row_i] @ d_e.T).astype(np.float64)
                sim[orig_i] = -1e9  # leave-own-chunk-out
                s_max = float(np.max(sim))
                e_val = s_max + temp_e * math.log(float(np.sum(np.exp((sim - s_max) / temp_e))))
                _, idf_val = self._smart_maxsim_and_idf(cq_t[row_i], cq_ids[row_i], sim, d_t, top_c=15)
                top1s.append(s_max)
                energies.append(e_val)
                idfs.append(idf_val)
            return {
                "q_mu_top1": float(np.mean(top1s)),
                "q_sd_top1": max(float(np.std(top1s)), 1e-6),
                "q_mu_energy": float(np.mean(energies)),
                "q_sd_energy": max(float(np.std(energies)), 1e-6),
                "q_mu_idf": float(np.mean(idfs)),
                "q_sd_idf": max(float(np.std(idfs)), 1e-6),
            }

        loo_s1.update(_short_cal_stats(cq_e1, cq_t1, e1, t1, loo_s1))
        loo_s2.update(_short_cal_stats(cq_e2, cq_t2, e2, t2, loo_s2))

        index_merkle = hashlib.sha256(
            "|".join(c["chunk_sha256"] for c in chunks).encode("utf-8")
        ).hexdigest()

        self.index_meta = {
            "schema_version": "gtn_epistemic_index_v2",
            "index_merkle_root": index_merkle,
            "shard_merkle_root": self.shard_merkle_root,
            "s1_patch": self.s1_patch_path.name,
            "s1_sha": self.s1_sha,
            "s2_patch": self.s2_patch_path.name,
            "s2_sha": self.s2_sha,
            "n_files": len(paths),
            "n_chunks": len(chunks),
            "index_build_s": round(time.perf_counter() - t0, 3),
            "loo_s1": loo_s1,
            "loo_s2": loo_s2,
        }

        index_dir = Path(index_dir)
        index_dir.mkdir(parents=True, exist_ok=True)
        (index_dir / "chunks.json").write_text(json.dumps(chunks, indent=2), encoding="utf-8")
        (index_dir / "index_meta.json").write_text(json.dumps(self.index_meta, indent=2), encoding="utf-8")
        (index_dir / "df_vocab.json").write_text(json.dumps({str(k): v for k, v in df.items()}), encoding="utf-8")
        np.savez_compressed(
            index_dir / "vectors.npz",
            d_embs_s1=e1.astype(np.float32),
            d_embs_s2=e2.astype(np.float32),
            u1_tok=u1_tok.astype(np.float32),
            t1_flat=np.concatenate(t1, axis=0).astype(np.float16),
            t2_flat=np.concatenate(t2, axis=0).astype(np.float16),
            ids_flat=np.concatenate(d_ids, axis=0).astype(np.int32),
            tok_lengths=np.array([len(x) for x in d_ids], dtype=np.int32),
        )
        return self.index_meta

    def load_index(self, index_dir: Path) -> Dict[str, Any]:
        """Load a persisted local index from disk."""
        index_dir = Path(index_dir)
        self.chunks = json.loads((index_dir / "chunks.json").read_text(encoding="utf-8"))
        self.index_meta = json.loads((index_dir / "index_meta.json").read_text(encoding="utf-8"))
        raw_df = json.loads((index_dir / "df_vocab.json").read_text(encoding="utf-8"))
        self.df = {int(k): int(v) for k, v in raw_df.items()}

        npz = np.load(index_dir / "vectors.npz")
        self.d_embs_s1 = npz["d_embs_s1"].astype(np.float64)
        self.d_embs_s2 = npz["d_embs_s2"].astype(np.float64)
        self.u1_tok = npz["u1_tok"].astype(np.float64)
        lengths = npz["tok_lengths"].tolist()
        t1_flat = npz["t1_flat"].astype(np.float32)
        t2_flat = npz["t2_flat"].astype(np.float32)
        ids_flat = npz["ids_flat"].astype(np.int64)

        self.d_toks_s1, self.d_toks_s2, self.d_ids = [], [], []
        off = 0
        for ln in lengths:
            self.d_toks_s1.append(t1_flat[off : off + ln])
            self.d_toks_s2.append(t2_flat[off : off + ln])
            self.d_ids.append(ids_flat[off : off + ln])
            off += ln
        return self.index_meta

    def _prep_tok(self, mat: np.ndarray) -> np.ndarray:
        assert self.u1_tok is not None
        x = mat.astype(np.float64)
        x = x - (x @ self.u1_tok) @ self.u1_tok.T
        return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-8)

    def _smart_maxsim_and_idf(
        self,
        q_tok: np.ndarray,
        q_ids: np.ndarray,
        sim_vec: np.ndarray,
        d_toks: List[np.ndarray],
        top_c: int = 15,
    ) -> Tuple[np.ndarray, float]:
        """Compute pure SMART hybrid MaxSim scores over top-C candidates + IDF-weighted MaxSim top-1."""
        n_d = len(d_toks)
        k = min(top_c, n_d)
        cands = np.argsort(-sim_vec)[:k]
        qp = self._prep_tok(q_tok)

        keep_q = np.array([int(t) not in SPECIAL_TOKEN_IDS for t in q_ids], dtype=bool)
        if not np.any(keep_q):
            keep_q = np.ones(len(q_ids), dtype=bool)
        qp_c = qp[keep_q]
        w_q = np.array([math.log((n_d + 1.0) / (self.df.get(int(t), 0) + 1.0)) + 1.0 for t in q_ids[keep_q]], dtype=np.float64)
        w_sum = max(float(np.sum(w_q)), 1e-8)

        hyb = sim_vec - 10.0
        best_idf = -1e9
        for j in cands:
            dp = self._prep_tok(d_toks[j])
            ms_all = float(np.mean((qp @ dp.T).max(axis=1)))
            hyb[j] = float(sim_vec[j]) + 0.3 * ms_all

            keep_d = np.array([int(t) not in SPECIAL_TOKEN_IDS for t in self.d_ids[j]], dtype=bool)
            if not np.any(keep_d):
                keep_d = np.ones(len(self.d_ids[j]), dtype=bool)
            m_q = (qp_c @ dp[keep_d].T).max(axis=1)
            idf_val = float(np.sum(w_q * m_q) / w_sum)
            if idf_val > best_idf:
                best_idf = idf_val
        return hyb, best_idf

    def _score_stage(
        self,
        q_emb: np.ndarray,
        q_tok: np.ndarray,
        q_ids: np.ndarray,
        d_embs: np.ndarray,
        d_toks: List[np.ndarray],
        loo_stats: Dict[str, Any],
    ) -> Dict[str, Any]:
        sim = (q_emb @ d_embs.T).astype(np.float64)  # [N_d]
        s_max = float(np.max(sim))
        temp_e = float(loo_stats["temp_e"])
        energy_lse = s_max + temp_e * math.log(float(np.sum(np.exp((sim - s_max) / temp_e))))

        # Within-query z-score (closed-world disambiguation)
        z_closed = (s_max - float(np.mean(sim))) / max(float(np.std(sim)), 1e-8)

        # CSLS top-1 using precomputed corpus r_d
        k = int(loo_stats["csls_k"])
        r_q = float(np.mean(np.sort(sim)[-k:]))
        r_d = np.array(loo_stats["r_d"], dtype=np.float64)
        csls_top1 = float(np.max(2.0 * sim - r_q - r_d))

        # Corpus-self-calibrated LOO z-scores (zero labeled queries!)
        z_csls_loo = (csls_top1 - float(loo_stats["mu_c"])) / float(loo_stats["sd_c"])
        z_energy_loo = (energy_lse - float(loo_stats["mu_e"])) / float(loo_stats["sd_e"])

        hyb, idf_ms = self._smart_maxsim_and_idf(q_tok, q_ids, sim, d_toks, top_c=15)
        # Length-matched short-query self-calibrated composite open-world z-score
        z_q_top1 = (s_max - float(loo_stats["q_mu_top1"])) / float(loo_stats["q_sd_top1"])
        z_q_energy = (energy_lse - float(loo_stats["q_mu_energy"])) / float(loo_stats["q_sd_energy"])
        z_q_idf = (idf_ms - float(loo_stats["q_mu_idf"])) / float(loo_stats["q_sd_idf"])
        z_open_short = (z_q_top1 + z_q_energy + z_q_idf) / 3.0
        return {
            "sim": sim,
            "hyb": hyb,
            "top1_cos": s_max,
            "energy_lse": energy_lse,
            "csls_top1": csls_top1,
            "z_csls_loo": z_csls_loo,
            "z_energy_loo": z_energy_loo,
            "z_open_short": z_open_short,
            "z_closed": z_closed,
            "idf_maxsim_top1": idf_ms,
        }

    def query(
        self,
        text: str,
        top_k: int = 3,
        z_fast_refuse: float = -2.00,
        z_borderline: float = -0.60,
        s2_open_refuse: float = -1.45,
        z_closed_esc: float = 3.20,
        ledger_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """Run a live query through the Two-Pass Epistemic Controller and optionally append to a SHA-256 ledger."""
        assert self.d_embs_s1 is not None and self.d_embs_s2 is not None
        t0 = time.perf_counter()

        # Stage-1 forward pass (52.69 KB OAS spectral readout)
        q_e1, q_t1, q_ids = self._encode_batch([text], self.deltas_s1, batch_size=1)
        s1 = self._score_stage(q_e1[0], q_t1[0], q_ids[0], self.d_embs_s1, self.d_toks_s1, self.index_meta["loo_s1"])
        passes_used = 1
        s2_scores: Optional[Dict[str, Any]] = None
        chosen_hyb = s1["hyb"]

        if s1["z_open_short"] < z_fast_refuse:
            action = "REFUSE_FAST"
        elif s1["z_open_short"] < z_borderline:
            # Borderline zone -> Stage-2 verification (868 KB Core-Space + ABTT + SMART MaxSim)
            q_e2, q_t2, _ = self._encode_batch([text], self.deltas_s2, batch_size=1)
            s2_scores = self._score_stage(q_e2[0], q_t2[0], q_ids[0], self.d_embs_s2, self.d_toks_s2, self.index_meta["loo_s2"])
            passes_used = 2
            if s2_scores["z_open_short"] < s2_open_refuse:
                action = "REFUSE_S2"
            else:
                action = "ADMIT_S2_VERIFY"
                chosen_hyb = s2_scores["hyb"]
        elif s1["z_closed"] < z_closed_esc:
            # Closed-world disambiguation escalation
            q_e2, q_t2, _ = self._encode_batch([text], self.deltas_s2, batch_size=1)
            s2_scores = self._score_stage(q_e2[0], q_t2[0], q_ids[0], self.d_embs_s2, self.d_toks_s2, self.index_meta["loo_s2"])
            passes_used = 2
            action = "ESCALATE_S2"
            chosen_hyb = s2_scores["hyb"]
        else:
            action = "ADMIT_S1"

        results: List[Dict[str, Any]] = []
        if not action.startswith("REFUSE"):
            order = np.argsort(-chosen_hyb)[:top_k]
            for rank, idx in enumerate(order, start=1):
                ch = self.chunks[int(idx)]
                results.append({
                    "rank": rank,
                    "source_name": ch["source_name"],
                    "heading": ch["heading"],
                    "lines": f"{ch['start_line']}-{ch['end_line']}",
                    "hybrid_score": round(float(chosen_hyb[idx]), 4),
                    "chunk_sha256": ch["chunk_sha256"],
                    "snippet": ch["text"][:180],
                })

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        out = {
            "query": text,
            "action": action,
            "passes_used": passes_used,
            "latency_ms": latency_ms,
            "s1_signals": {
                "top1_cos": round(s1["top1_cos"], 4),
                "energy_lse": round(s1["energy_lse"], 4),
                "z_open_short": round(s1["z_open_short"], 4),
                "z_closed": round(s1["z_closed"], 4),
                "idf_maxsim_top1": round(s1["idf_maxsim_top1"], 4),
            },
            "s2_signals": (
                {
                    "top1_cos": round(s2_scores["top1_cos"], 4),
                    "z_open_short": round(s2_scores["z_open_short"], 4),
                    "idf_maxsim_top1": round(s2_scores["idf_maxsim_top1"], 4),
                }
                if s2_scores is not None
                else None
            ),
            "results": results,
        }

        if ledger_path is not None:
            self._append_ledger(Path(ledger_path), out)
        return out

    def _append_ledger(self, ledger_path: Path, query_out: Dict[str, Any]) -> str:
        ledger_path.parent.mkdir(parents=True, exist_ok=True)
        prev_hash = hashlib.sha256(
            f"GENESIS|{self.shard_merkle_root}|{self.index_meta['index_merkle_root']}|{self.s1_sha}|{self.s2_sha}".encode("utf-8")
        ).hexdigest()
        step_id = 0
        if ledger_path.exists():
            lines = [ln for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            if lines:
                last = json.loads(lines[-1])
                prev_hash = last["record_hash"]
                step_id = int(last["step_id"]) + 1

        rec = {
            "step_id": step_id,
            "prev_hash": prev_hash,
            "query_sha256": hashlib.sha256(query_out["query"].encode("utf-8")).hexdigest()[:16],
            "action": query_out["action"],
            "passes_used": query_out["passes_used"],
            "s1_signals": query_out["s1_signals"],
            "s2_signals": query_out["s2_signals"],
            "top1_source": query_out["results"][0]["source_name"] if query_out["results"] else None,
            "top1_chunk_sha256": query_out["results"][0]["chunk_sha256"] if query_out["results"] else None,
        }
        rec_hash = hashlib.sha256(
            json.dumps(rec, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        rec["record_hash"] = rec_hash
        with open(ledger_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, sort_keys=True) + "\n")
        return rec_hash
