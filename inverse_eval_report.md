# `inverse_eval` — Technical Report & Verification Log

Self-contained zero-float Python package inside `Agent Improv/inverse_eval/` implementing four inverse-evaluation and verification routines using read-only live dependencies from sibling `VL-E` repositories:

- `The Virtual Layer/python`: native Rust `vl_core.dll` (`vl.accel.BRIDGE`), 3-way RUP prover/verifier (`vl.rup_proof`), exact-$\mathbb{Q}$ cellular sheaf solver (`vl.sheaf`).
- `I_star/istar-subos/spec/istar_tables.json`: canonical 120-element binary icosahedral group ($2I \subset \mathrm{SU}(2)$) multiplication and inverse tables.

---

## 1. Module Inventory

| Module | Function | Primary Algorithms / Data Structures | External `VL-E` Dependency |
|---|---|---|---|
| `inverse_eval/hensel_lifting.py` | Pre-image solving and unreachability checking for modular polynomial vector maps over $(\mathbb{Z}/2^k\mathbb{Z})^m$ | Bit-by-bit 2-adic Hensel lifting ($b = 1 \dots k$) with exact fiber branching on singular Jacobians and mod-$2^{k^*}$ unreachability verification | None (pure integer Python) |
| `inverse_eval/eca_preimage_rup.py` | Pre-image solving and Garden-of-Eden UNSAT certification for periodic 1D Elementary Cellular Automata | Exact 4-literal truth-table DIMACS CNF encoding of $F^T(x_0) = y$ | `vl.rup_proof.solve_and_certify_cnf_3way` (Python + Rust `vl_core.dll` + 0-import `vl_wasm.wasm`) |
| `inverse_eval/barrington_2i.py` | Zero-ancilla reversible Boolean formula compilation, exact uncomputation, and instruction-order tamper check | Barrington branching-program compilation over $2I$ ($[89, 91] = 88$), central-involution $O(k)$ XOR compilation, exact inverse word $W^{-1}$ | `I_star/istar-subos/spec/istar_tables.json` (SHA-256 `90e3d2062e8bed34...`) |
| `inverse_eval/sheaf_state_recovery.py` | Multi-channel 64-bit modular affine state recovery from partial future observations with faulty-observer isolation | $O(\log T)$ modular affine inversion $A(t)^{-1}(y - B(t)) \bmod 2^{64}$, anchor-coupled exact-$\mathbb{Q}$ cellular sheaf $H^1$ check & stalk quarantine | `vl.sheaf.CellularSheaf`, `vl.accel.BRIDGE.lcg_jump_u64` (native Rust `vl_core.dll`) |

---

## 2. Cold-Start Verification Results (`python -W error tests/verify_inverse_eval.py`)

Verbatim output from `inverse_eval_receipt.json` (`schema = "vl.inverse-eval.v1"`, `receipt_sha256 = 88b0ddde6c9b21dbae3f18dd883a5799b24aa564f373325d4deb09b75a1ca252`, total runtime **`322.4 ms`**, `contains_float = false`, `0` AST float violations across `5/5` files):

| Suite | Test Case | Measured Result | Verification Method |
|---|---|---|---|
| **1. Hensel Lifting** | 4-round coupled cubic bijection on $(\mathbb{Z}/2^{64}\mathbb{Z})^2$ | `865 us` (`256` nodes visited); `20/20` random trials exact | Independent 4-round forward re-evaluation |
| **1. Hensel Lifting** | Singular-Jacobian quadratic map on $(\mathbb{Z}/2^{64}\mathbb{Z})^2$ | `8` pre-images found in `1,555 us`; unreachable target rejected at bit `k* = 2` in `11 us` | Forward check on all `8` pre-images; exhaustive mod-$2^2$ grid check for unreachability |
| **2. ECA Pre-image + RUP** | 3-round periodic 32-bit Rule 30 pre-image (SAT) | `172.6 ms` | Independent forward Rule 30 simulation (`0`-bit mismatch) |
| **2. ECA Pre-image + RUP** | 1-round periodic 32-bit Rule 110 (`0101...`) & Rule 30 (`111...1`) Garden-of-Eden (UNSAT) | Rule 110: `53.5 ms` (`4` trimmed RUP steps); Rule 30: `53.9 ms` (`4` trimmed RUP steps) | 3-way RUP verification (`["rust", "python", "wasm0"]`) |
| **3. Barrington $2I$** | 4-input formula `((x0 & x1) ^ (x2 | ~x3))` + 16-var XOR | `43` instructions (`98 us`, `0` ancilla bits); `16` instructions for 16-var XOR; `25` non-commuting swaps & `1` gate mutation detected | Exhaustive `16/16` forward evaluation and `16/16` exact inverse uncomputation ($W \cdot W^{-1} = e$) |
| **4. Sheaf State Recovery** | 3-channel 64-bit affine state (192 bits) observed by 5 partial observers up to $T = 10^{12}$, 1-bit LSB fault on `obs_2` at $T = 10^{10}$ | Clean: `2.55 ms`; Fault-isolated: `3.02 ms` ($H^1 \neq 0$, `3` edges flagged, `"obs_2"` quarantined, exact 192-bit $x_0$ recovered) | Forward verification against all clean observers via native Rust `BRIDGE.lcg_jump_u64` |

---

## 3. Implementation Findings & Explicit Scope Limits

### Findings Caught During Testing
1. **Rivest's permutation condition (`hensel_lifting.py`):** An initial test polynomial (`3x^3 + 2x^2 + 5x`) had odd cubic coefficient `3`, making $\partial/\partial x \equiv x^2 + 1 \equiv 0 \pmod 2$ on odd $x$ and producing 64+ colliding pre-images instead of a bijection. Switching to even cubic coefficients (`2x^3`, `4y^3`) satisfied Rivest's theorem ($\det J \equiv 1 \pmod 2$ everywhere).
2. **Exact coboundary vanishing (`sheaf_state_recovery.py`):** Placing raw pairwise differences `pulled[v] - pulled[u]` directly on observer-to-observer edges forms an exact coboundary ($\delta^1 \circ \delta^0 = 0$), which always yields $H^1 = 0$ even when an observer is corrupted. Anchoring each observer's pulled-back value to a shared `t0_anchor` stalk alongside `0`-discrepancy pairwise agreement edges produces non-zero triangle holonomy whenever observers disagree.

### Honest Scope Boundaries
- **`hensel_lifting.py`:** Works only for ring-compatible modular maps (operations that commute with reduction mod $2^b$, e.g., integer polynomials, `+`, `-`, `*`, bitwise `&`/`|`/`^`, left shifts). Operations that mix high bits into low bits (right shifts, bit rotations) break 2-adic locality. High-ramification singular maps can exceed `max_fiber_width` and return `FIBER_CAP_REACHED`.
- **`eca_preimage_rup.py`:** Demonstrated on 32-bit width (3 rounds SAT, 1 round UNSAT). Multi-round chaotic ECA UNSAT or larger widths ($W \ge 64, T \ge 6$) will scale with CDCL conflict hardness.
- **`barrington_2i.py`:** Standard Barrington compilation grows as $O(4^d)$ in formula depth $d$; suitable for shallow formulas/policy predicates or linear XOR chains (via central involution), not deep unbalanced arithmetic circuits.
- **`sheaf_state_recovery.py`:** Assumes invertible affine dynamics ($\gcd(a, 2^{64}) = 1$) and an honest majority per channel sufficient for `CellularSheaf.quarantine_faulty_stalks` to isolate faulty stalks.
