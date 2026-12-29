# Discovery Log: Teacher-Free Zero-Float GTN Self-Improvement & Polyploid Zero-Forgetting Compounding

**Repositories:** `Agent Improv` + `VLD Genomic-Algebra` (read-only cross-repo verification with `The Virtual Layer`)  
**Artifact Under Study:** Real 149.83 MB (`149,827,840 B`, `413` loci, `271,002,648` params) `VLD Genomic-Algebra/artifacts/eg2_text_hybrid_v1.gtn` (compiled from `google/embeddinggemma-2`, **ZERO BF16 weights touched during acquisition, synthesis, composition, or evaluation**)  
**Certified Zero-Float Receipt:** [teacher_free_gtn_receipt.json](teacher_free_gtn/teacher_free_gtn_receipt.json) (`contains_float: false`, verified by both Python and Node.js raw-regex zero-float auditors)  
**Zero-Float AST Audit:** [q16_self_improve_core.py](teacher_free_gtn/q16_self_improve_core.py) (`0` violations under `VLD Genomic-Algebra/tests/audit_zero_float.py` — zero `float`/`complex`, zero `/`, zero `math`/`numpy`/`scipy`/`torch`)

---

## 1. Governing Equations & Problem Geometry

### 1.1 Selective HTTP-206 Wire Bound (Model Without Downloading)
Let $\mathcal{G}$ be the remote 413-locus compressed GTN1 container of size $B_{\text{total}} = 149{,}827{,}840\text{ B}$ pinned by strong ETag $E_{\text{pin}} = \texttt{"5adc3ac48c8db3ea9fd218987d26b87a"}$. Given corpus token set $\mathcal{T} \subset \{0,\dots,262143\}$ (`|\mathcal{T}| = 1{,}884`) and Theorem-D+ readout locus $W_0 = \texttt{language\_model.embedding\_projection.weight} \in \mathbb{Z}^{768 \times 512}_{\mathrm{Q16}}$ (`FWHT_Q4G32`, `245,760 B`, with `language_model.norm.weight` already absorbed at `0 B`), the wire acquisition ratio over FileVisor-compatible HTTP-206 Range + `If-Match` requests is:

$$\eta_{\text{wire}} = \frac{|\mathcal{T}| \cdot s_{\text{row}} + |W_0|}{B_{\text{total}}} = \frac{1{,}884 \times 320 + 245{,}760}{149{,}827{,}840} = \frac{848{,}640}{149{,}827{,}840} = 0.005664 \;\; (5{,}664\text{ ppm} \ll 20{,}000\text{ ppm} = 2\%)$$

with $N_{\text{GET-200}} = 0$ full-file downloads and `1,885` `gtn.model-information/1` envelopes verified via `ModelInformationEnvelope.from_dict`.

### 1.2 Compressed Q16.16 Readout + Triple-Master-Sealed `GTNP1` Low-Rank Patch
For any tokenized text $s = (t_1, \dots, t_L)$, each acquired `FWHT_Q4G32` row is decoded strictly in Q16.16, scaled by $\lfloor \sqrt{512} \cdot 2^{16} \rceil = 1{,}482{,}752$, RMS-normalized, and mean-pooled to $h(s) \in \mathbb{Z}^{512}_{\mathrm{Q16}}$. A rank-$r$ Triple-Master-Sealed `GTNP1` patch $(U \in \mathbb{Z}^{768 \times r}_{\mathrm{Q16}}, V \in \mathbb{Z}^{512 \times r}_{\mathrm{Q16}})$ updates the frozen compressed locus without modifying a single base byte:

$$t = \left\lfloor \frac{V^\top h + 2^{15}}{2^{16}} \right\rfloor, \qquad y = \operatorname{clamp}_{\mathrm{i32}}\!\left(W_0^{\mathrm{GTN}} h + \left\lfloor \frac{U t + 2^{15}}{2^{16}} \right\rfloor\right), \qquad \hat{y} = \operatorname{L2Norm}_{\mathrm{Q16}}(y)$$

Each rank-$r$ `GTNP1` container occupies exactly:

$$\operatorname{bytes}(r) = 64_{\text{hdr}} + 4 r (768 + 512) + 64_{\text{seal}} = 128 + 5{,}120 r\text{ bytes}$$

yielding **`30,848 B` (`30.1 KiB`)** per rank-6 skill patch and **`61,568 B` (`60.1 KiB < 64 KiB`)** even for the composed rank-12 single-pass polyploid cartridge.

### 1.3 Pure-Integer Teacher-Free Self-Improvement (No BF16, No Float Gradients)
Each skill patch $\Delta W = \Delta W_{\text{cone}} + \Delta W_{\text{con}}$ (`k_cone = 2`, `k_con = 4`, `rank = 6`) is synthesized directly in arbitrary-precision pure-integer Q16.16 arithmetic (`q16_self_improve_core.py`):
1. **Unlabeled Cone Nulling (`k_cone = 2`):** Extracts top-2 right singular directions $\{u_k\}$ of base GTN1 outputs $Y^{(0)}$ via overflow-free integer deflated power iteration, pulls back $v_k = W_{\text{eff}}^\top u_k$, and sets $\Delta W_{\text{cone}} = -\sum_{k=1}^{2} u_k v_k^\top$.
2. **Self-Anchored Symmetric Q16.16 InfoNCE (`k_con = 4`, 16 steps):** Initializes $V_{\text{con}}$ from top-4 centered training input directions (with zero-mean fallback to max-norm row initialization) and $U_{\text{con}} = 0$, computes exact integer cosine similarities $s_{ij}$, row/column softmax probabilities $P_q, P_d$ using VLD's integer `exp_neg_lut` (`1,537` entries, $\tau^{-1} = 10$), projects symmetric contrastive + self-anchor (`0.25`) forces onto the unit sphere tangent plane, and updates $U_{\text{con}}$ purely via integer shifts (`lr_shift = 15`, weight decay `u >> 6`).

### 1.4 Why Naive Summation Fails: Double-Cone Phase Inversion Theorem
Empirically, the top singular value ratio of base GTN1 outputs is $\sigma_1 / \sigma_2 \in [2.53, 2.93]$ and the top principal angle between Domain A and Domain B has $\cos \theta_1 = 0.948$ (`~40%` of variance sits in the shared English anisotropy cone $u_1$). Consequently, two independently trained skill patches $\Delta W_A$ and $\Delta W_B$ both learn $\approx -u_1 (W_0^\top u_1)^\top$, yielding `max|cos(V_A, V_B)| = 904,398 ppm` (`0.9044`). Their naive sum produces destructive **double-cone phase inversion**:

$$(W_0 + \Delta W_A + \Delta W_B) h \approx (I - 2 u_1 u_1^\top) W_0 h + \dots \implies \text{cone sign flips } (+1 \to -1)!$$

Observed live in motion: positive cosine jumps back from `0.12` to `0.49` (restoring the inverted anisotropy cone!), collapsing Domain A held-out MRR by **`-0.1106` (`-23.5%` relative)** and Domain B by **`-0.0511`**!

### 1.5 SAVCE Gate-2a MGS2 Orthogonal Subspace Isolation
Let $Q_A \in \mathbb{Z}^{512 \times m}_{\mathrm{Q16}}$ (`m = 11`) be the orthonormal Q16.16 basis of Skill A's active input subspace $\mathcal{S}_A = \operatorname{span}(V_A) + \operatorname{span}(\text{top-}6(H_{A,\text{train}}))$, constructed via **two-pass Modified Gram-Schmidt (MGS2)**:

$$\Pi_{\mathcal{S}_A^\perp}(v) = (I - Q_A Q_A^\top)^2 v$$

Synthesizing Skill B sequentially on top of frozen $(W_0 + \Delta W_A)$ with every right-factor column projected by $\Pi_{\mathcal{S}_A^\perp}$ yields:
- Exact orthogonality: $\max_{i,j} |\cos(v_{A,i}, v_{B^\perp,j})|$ drops by **45,220×** (`904,398 ppm -> 20 ppm`), eliminating double-cone phase inversion while bounding held-out leakage by:

$$\|\Delta W_{B^\perp} h_A^{\text{test}}\|_2 \le \|\Delta W_{B^\perp}\|_2 \cdot \|\Pi_{\mathcal{S}_A^\perp} h_A^{\text{test}}\|_2$$

---

## 2. Quantitative Results (Real 149.83 MB `eg2_text_hybrid_v1.gtn`, Strictly Held-Out Benchmarks)

### 2.1 Remote HTTP-206 Acquisition & Adversarial Wire Guard Accounting

| Metric | Measured Value | Budget / Contract |
|---|---:|---|
| Source Artifact | `eg2_text_hybrid_v1.gtn` (`413` loci, `hybrid_v1`) | Real local GTN1 (`0` BF16 loaded) |
| Total Remote Model Size | `149,827,840 B` (`149.83 MiB`) | — |
| Unique Token Rows Acquired (`embed_tokens`, `320 B/row`) | `1,884` tokens = `602,880 B` | Per-row SHA-256 verified |
| Readout Projection Acquired (`embedding_projection`, `FWHT_Q4G32`) | `245,760 B` (`[768, 512]`) | SHA-256 + `(I*)^8` + `val5` verified |
| **Total Bytes Transferred (Client & Wire Server)** | **`848,640 B` (`828.75 KiB`)** | — |
| **Wire Acquisition Ratio ($\eta_{\text{wire}}$)** | **`0.5664%` (`5,664 ppm`)** | **`< 2.00%` (`< 20,000 ppm`) PASS** |
| HTTP-206 Range Requests / HTTP-200 Full GETs | `1,888` / **`0`** | `0` full-file GETs PASS |
| Strong ETag (`If-Match`) | `"5adc3ac48c8db3ea9fd218987d26b87a"` | Pinned end-to-end |
| Validated `gtn.model-information/1` Envelopes | `1,885 / 1,885` | `ModelInformationEnvelope` PASS |
| Live Wire Adversarial Guards (Unrequested / 412 / 1-bit Tamper / 200 Fallback) | **4/4 Refused Fail-Closed** | `100%` PASS |

### 2.2 Held-Out Retrieval & Polyploid Zero-Forgetting Scorecard

Evaluated on strictly disjoint, zero-overlap held-out benchmarks: **Domain A** (`24` pairs: SAT/proofs, spectral/tensor, neural compression, cryptographic systems), **Domain B** (`24` pairs: molecular biology, condensed matter, quantitative finance, distributed DBs), and **Pooled AB** (`48`-way cross-domain retrieval index). All metrics computed in exact zero-float integer `ppm` (shown as decimals `ppm / 10^6`).

| Configuration | `GTNP1` Size (Rank) | Gate-2a $\max\|\cos\|$ | Leakage on $H_A$ | Held-Out Domain A (`24` pairs) MRR · Top-1 · Top-3 · Margin | Held-Out Domain B (`24` pairs) MRR · Top-1 · Top-3 · Margin | Pooled 48-Way AB MRR · Top-1 · Top-3 | Skill A Forgetting |
|---|---:|---:|---:|---|---|---|---|
| **Baseline GTN1 (`0.5664%` HTTP-206)** | `0 B` (`r=0`) | — | — | `0.3257` · `4/24` (`16.7%`) · `8/24` · `-0.0795` | `0.5032` · `8/24` (`33.3%`) · `13/24` · `-0.0417` | `0.2852` · `6/48` · `18/48` | — |
| **Skill A Alone (`GTNP1`)** | `30,848 B` (`30.1 KiB`, `r=6`) | — | — | **`0.4705`** (`+0.1447` / `+44.4%`) · **`8/24`** (`33.3%`) · `13/24` · `-0.0815` | `0.5111` · `8/24` · `15/24` · `-0.0369` | `0.3774` · `11/48` · `20/48` | — |
| **Skill B Alone (`GTNP1`)** | `30,848 B` (`30.1 KiB`, `r=6`) | — | — | `0.4379` · `7/24` · `11/24` · `-0.0878` | **`0.5627`** (`+0.0594` / `+11.8%`) · **`9/24`** (`37.5%`) · `17/24` · `-0.0345` | `0.3911` · `11/48` · `21/48` | — |
| **Naive Unprojected Sum (`A + B`)** | `61,568 B` (`60.1 KiB`, `r=12`) | **`904,398 ppm`** (REFUSED!) | `64.66%` | **`0.3599`** (**`-0.1106` collapse!**) · **`4/24`** (`16.7%`) · `11/24` · `-0.0466` | `0.5116` (**`-0.0511` drop!**) · `8/24` · `15/24` · `-0.0255` | `0.3392` (worse than A or B!) · `8/48` · `17/48` | **`-0.1106`** (`-23.5%` collapse) |
| **Polyploid Gate-2a Orthogonal (`A + B_orth`, Single-Pass)** | **`61,568 B` (`60.1 KiB < 64 KiB`, `r=12`)** | **`20 ppm`** (**45,220× lower!**) | **`10.36%`** (**6.24× lower!**) | **`0.5130`** (**`+0.1873` / `+57.5%` vs Base; `+0.0426` ABOVE Skill A!**) · **`9/24`** (`37.5%`) · **`14/24`** · **`-0.0571`** | **`0.5463`** (`+0.0431` vs Base; `+0.0348` vs Naive) · `8/24` · `16/24` · **`-0.0185`** (best margin!) | **`0.4274`** (**`+49.9%` vs Base; ALL-TIME HIGH!**) · **`13/48`** · **`21/48`** | **`0.0000`** (**`+0.0426` positive transfer!**) |
| **Polyploid Autonomous Q16.16 Gated Router (`A` vs `B`)** | `2 × 30.1 KiB + 4.1 KiB` router | isolated slots | `76.0%` held-out route acc | `0.4482` (`-0.0223` vs A) · `7/24` · `12/24` · `-0.0885` (`38/48 = 79.2%` routed) | **`0.5839`** (`+0.0807` vs Base) · **`10/24`** (`41.7%`) · `16/24` · `-0.0257` (`35/48 = 72.9%` routed) | `0.3887` (`12/48`, `20/48`) — honest fragmentation boundary! | `-0.0223` (due to `20.8%` misroutes) |

### 2.3 Fail-Closed Rollback & Adversarial Refusal Verification

| Adversarial / Failure Case | Cryptographic Seal Valid? | Gate Decision | Active Cartridge Preserved Bit-Identically? |
|---|---:|---|---|
| **Degrading Candidate Patch** (`b9c0cd46...`, `30,848 B`, amplified sign-inversion -> Domain A MRR drops `0.3257 -> 0.1684`, `-0.1573`) | Yes (`GTNP1` valid!) | **REFUSED** (`CANDIDATE_REGRESSION_REFUSED`) | **YES** (`e753205d... == e753205d...`, probe output SHA-256 `8c66a8a1... == 8c66a8a1...`) |
| **Naive Non-Orthogonal `A + B`** (`ac71b827...`, `61,568 B`, `sheaf_h1_ppm = 904,398 > 50,000`) | Yes | **REFUSED** (`SHEAF_H1_OBSTRUCTION_REFUSED`) | **YES** (rollback triggered) |
| **1-Bit Tampered `GTNP1` Payload** (bit flip at byte offset 96) | **No** | **REFUSED** (`DELTA_PATCH_SEAL_TAMPER_DETECTED`) | **YES** (refused before unpack) |
| **Wrong Target Locus Binding** (`expected_target_locus_sha256 = 00..00`) | **No** | **REFUSED** (`DELTA_PATCH_TARGET_BINDING_MISMATCH`) | **YES** (cross-locus graft impossible) |

### 2.4 Multi-Substrate Bit-Exact Parity (`0` LSB Drift) & MSVC Native Portability

| Substrate Pair | Verification Scope | Max LSB Drift (Q16.16) | Exact Digest Match |
|---|---|---:|---|
| `q16_self_improve_core.apply_low_rank_q16` vs `vld_genomic_algebra.gtn_zero_float_ops.apply_delta_patch_q16` | All 24 held-out Domain A queries after full `GTNP1` pack/verify/unpack round-trip | **`0`** | Exact |
| `q16_self_improve_core.l2_normalize_q16` vs `vld_genomic_algebra.ribosome._l2_normalize_q16` | All 24 held-out Domain A normalized embeddings | **`0`** | Exact |
| HTTP-206 selective execution vs Local full `GtnRibosome` (`eg2_text_hybrid_v1.gtn`) | Direct `FWHT_Q4G32` readout matvec parity | **`0`** | Exact |
| **Python `ribosome.py` vs Native `gtn_runtime.exe` (AVX2) vs Native `gtn_runtime_scalar.exe` (Scalar)** | Standalone `246,528 B` GTN1 slice materialized verbatim from HTTP-206 acquired `embedding_projection.weight` (zero BF16) | **`0`** | `PARITY_SHA256 = bda42b62f2863bacc330ed9f1c510f6fba05658e8aba3277a7e9d3fc6fcf1104` (verify + tamper-test PASS on both AVX2 & Scalar!) |
| **Upstream MSVC Portability Fix (`VLD Genomic-Algebra/native/gtn_codecs_v2_avx2.h`)** | Replaced GCC-only `__attribute__((aligned(...)))` with portable `GTN_ALIGNAS(n)` (`__declspec(align(n))` / `_Alignas(n)` / `__attribute__((aligned(n)))`); compiled with MSVC `/std:c11 /O2 /arch:AVX2 /W4` and `/O2 /W4` (`0` warnings) | **`0`** | `FP_COMPUTE_COUNT = 0`, `AVX_INT_SIMD_INSNS = 963`, full 24L `eg2_text_hybrid_v1.gtn` MRL-768 `bc6be5686e9bbb77...` bit-exact |

---

## 3. Real Scientific Barriers & Engineering Discoveries Encountered in Motion

1. **Int64 Overflow Hazard in Unnormalized Q16.16 Gram Products (`M^T M v`):**
   During initial prototyping with `np.int64`, computing deflated power iteration on unnormalized Q16.16 readout vectors ($\|y\|_2 \sim 10^6$) produced $\|M^\top (M v)\|_2^2 \sim 10^{26} > 2^{63} - 1$, wrapping negative and silently collapsing `norm_q16` to zero! Moving the core synthesizer to arbitrary-precision pure Python integers (`q16_self_improve_core.py` using `sum(map(operator.mul, ...))`) simultaneously eliminated all intermediate overflow **and** achieved `0` violations under `audit_zero_float.py`.
2. **Zero-Mean Degeneracy in Power Iteration Initialization:**
   Initializing rank-1 power iteration from the sample mean $\bar{x} = \frac{1}{N}\sum x_i$ works ideally for uncentered outputs $Y^{(0)}$ (capturing the dominant anisotropy cone immediately), **but** produces $\bar{x} \equiv 0$ on mean-centered inputs $H - \bar{H}$, terminating `top_k_svd_q16` at rank 0 if unchecked! Adding an explicit norm threshold fallback (`if ||mean||^2 <= Q16_ONE: init from max-norm row`) restored all 4 contrastive factors (`rank 6` per skill, lifting Domain A held-out MRR from `0.4974 -> 0.5130` and Pooled-48 MRR from `0.4210 -> 0.4274`).
3. **Single-Pass vs Two-Pass Modified Gram-Schmidt (MGS2) in Q16.16:**
   Single-pass Q16.16 Gram-Schmidt left `3,915 ppm` (`0.39%`) residual cross-factor cosine due to fixed-point rounding; upgrading to two-pass MGS2 (`project_out_mgs2_q16`) slashed cross-factor overlap by **195×** down to **`20 ppm` (`0.002%`)** — a **45,220×** reduction compared to naive unprojected summation (`904,398 ppm`).
4. **Honest Trade-Off Between Strict Gate-2a Isolation and Unconstrained Specialist Ceiling:**
   Constraining Skill B strictly into $\mathcal{S}_A^\perp$ (`dim(Q_A) = 11`) achieves **exact `0.0000` forgetting** (`+0.0426` super-additive positive transfer!) on Skill A and the highest 48-way pooled MRR (`0.4274`), at an honest cost of `-0.0163` MRR on Domain B relative to an unconstrained Skill B standalone specialist (`0.5463` vs `0.5627`) — still `+0.0431` above baseline and `+0.0348` above naive summation, with the best cosine margin (`-0.0185`) of any configuration.
5. **Honest Confirmation of Cross-Adapter Metric Fragmentation in Hard-Gated Routing:**
   Our autonomous pure-integer Q16.16 hinge-margin router (`4,100 B`, `100%` train accuracy, `76.0%` held-out accuracy across 96 unseen sentences) lifts Domain B to `0.5839` (`10/24` Top-1), **but** drops Domain A to `0.4482` and Pooled-48 MRR to `0.3887` (vs `0.4274` for single-pass Gate-2a) whenever queries and documents land on opposite sides of the hard decision boundary — independently confirming `Agent Improv` Module 13's metric-fragmentation boundary in strict zero-float Q16.16 space.
6. **Single-Readout Ceiling vs 24-Layer Contextual Attention:**
   Acquiring `< 0.6%` of bytes (`embed_tokens` rows + `embedding_projection.weight`) operates strictly in bag-of-tokens + linear-readout geometry (no 24-layer bidirectional self-attention). Even so, zero-float teacher-free self-improvement lifts held-out Domain A MRR from `0.3257 -> 0.5130` (`+57.5%`) and Pooled-48 MRR from `0.2852 -> 0.4274` (`+49.9%`) in `< 62 KiB` of sealed patches without ever downloading the remaining `99.43%` of the model or touching BF16 weights.

---

## 4. Unified Capability Exports & Reproduction Commands

Exported sealed 15-key `vl.capability-envelope.v1` manifests in `Agent Improv/capabilities/`:
- [agent-improv.gtn.teacher-free-self-improve.capability.json](capabilities/agent-improv.gtn.teacher-free-self-improve.capability.json) (depends on `vld.gtn.delta-patch-repair>=1.0.0,<2.0.0`)
- [agent-improv.gtn.polyploid-zero-forgetting.capability.json](capabilities/agent-improv.gtn.polyploid-zero-forgetting.capability.json) (depends on `agent-improv.gtn.teacher-free-self-improve>=1.0.0,<2.0.0`)

Reproduce from clean cold start:
```powershell
$env:PYTHONPATH = ".;..\VLD Genomic-Algebra\src;..\FileVisor-main\src;..\The Virtual Layer\python"
python -W error -m teacher_free_gtn
python -m pytest -v tests/test_teacher_free_gtn_polyploid.py
python -m ruff check teacher_free_gtn tests/test_teacher_free_gtn_polyploid.py
python "..\VLD Genomic-Algebra\tests\audit_zero_float.py" teacher_free_gtn/q16_self_improve_core.py
python "..\VLD Genomic-Algebra\verifiers\audit_receipts.py" teacher_free_gtn/teacher_free_gtn_receipt.json
node "..\VLD Genomic-Algebra\verifiers\audit_receipts.mjs" teacher_free_gtn/teacher_free_gtn_receipt.json
```
