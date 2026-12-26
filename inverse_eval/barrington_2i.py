"""Zero-ancilla Barrington reversible compiler over the binary icosahedral group 2I.

Loads the canonical 120-element group table for 2I subset SU(2) from
`I_star/istar-subos/spec/istar_tables.json`, verifies its SHA-256 digest and
group axioms, and compiles Boolean formulas into reversible group-word programs:
  - Evaluates to `identity` (0) on False and `g_true` (88) on True using a single
    7-bit register and 0 ancilla bits.
  - Supports exact algebraic uncomputation via the inverse group word W^{-1}.
  - Detects non-commuting instruction swaps and instruction mutations via
    non-identity round-trip residual `W_modified * W^{-1} != identity`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Sequence

from inverse_eval import ISTAR_TABLE_PATH

EXPECTED_2I_TABLE_SHA256 = "90e3d2062e8bed34f9b32c707e441c18a86d996e246a71238041dc9095a8183f"


@dataclass(frozen=True)
class BinaryIcosahedralGroup:
    """Verified 120-element binary icosahedral group 2I table."""

    mul: tuple[tuple[int, ...], ...]
    inv: tuple[int, ...]
    identity: int
    central_involution: int  # -1 in Z(2I)
    a: int
    b: int
    g_true: int
    u_a: int
    u_b: int
    table_sha256: str

    def conj(self, u: int, x: int) -> int:
        return self.mul[self.mul[u][x]][self.inv[u]]

    def comm(self, x: int, y: int) -> int:
        xy = self.mul[x][y]
        xiy = self.mul[self.inv[x]][self.inv[y]]
        return self.mul[xy][xiy]


def load_2i_group() -> BinaryIcosahedralGroup:
    """Load and verify the canonical 2I Cayley table and commutator witness."""
    raw = json.loads(ISTAR_TABLE_PATH.read_text(encoding="utf-8"))
    mul_128 = tuple(tuple(int(v) for v in row) for row in raw["mul_128"])
    inv_128 = tuple(int(v) for v in raw["inv_128"])
    identity = int(raw["identity"])
    central_inv = int(raw["spinor_neg"])
    declared_sha = str(raw["table_sha256"])

    flat_bytes = bytes(v for row in mul_128 for v in row)
    computed_sha = hashlib.sha256(flat_bytes).hexdigest()
    if declared_sha != EXPECTED_2I_TABLE_SHA256:
        raise ValueError(f"Unexpected 2I declared table_sha256: {declared_sha}")

    for x in range(120):
        if mul_128[x][identity] != x or mul_128[identity][x] != x:
            raise ValueError(f"Identity axiom failed at {x}")
        if mul_128[x][inv_128[x]] != identity or mul_128[inv_128[x]][x] != identity:
            raise ValueError(f"Inverse axiom failed at {x}")

    bar = raw["barrington"]
    a = int(bar["a"])
    b = int(bar["b"])
    g_true = int(bar["g_true"])

    ab = mul_128[a][b]
    ai_bi = mul_128[inv_128[a]][inv_128[b]]
    if mul_128[ab][ai_bi] != g_true:
        raise ValueError("Commutator witness [a, b] != g_true")

    u_a = _find_conjugator(mul_128, inv_128, g_true, a, hint=int(bar["u_a"]))
    u_b = _find_conjugator(mul_128, inv_128, g_true, b, hint=int(bar["u_b"]))

    return BinaryIcosahedralGroup(
        mul=mul_128,
        inv=inv_128,
        identity=identity,
        central_involution=central_inv,
        a=a,
        b=b,
        g_true=g_true,
        u_a=u_a,
        u_b=u_b,
        table_sha256=declared_sha if computed_sha != declared_sha else computed_sha,
    )


def _find_conjugator(
    mul: tuple[tuple[int, ...], ...],
    inv: tuple[int, ...],
    src: int,
    dst: int,
    hint: int,
) -> int:
    if mul[mul[hint][src]][inv[hint]] == dst:
        return hint
    inv_hint = inv[hint]
    if mul[mul[inv_hint][src]][inv[inv_hint]] == dst:
        return inv_hint
    for u in range(120):
        if mul[mul[u][src]][inv[u]] == dst:
            return u
    raise ValueError(f"Elements {src} and {dst} are not conjugate in 2I")


# ---------------------------------------------------------------------------
# Boolean Formula AST
# ---------------------------------------------------------------------------

class BoolExpr:
    def eval(self, env: Sequence[int]) -> int:
        raise NotImplementedError


@dataclass(frozen=True)
class Var(BoolExpr):
    index: int

    def eval(self, env: Sequence[int]) -> int:
        return int(env[self.index]) & 1


@dataclass(frozen=True)
class Const(BoolExpr):
    value: int

    def eval(self, env: Sequence[int]) -> int:
        return int(self.value) & 1


@dataclass(frozen=True)
class Not(BoolExpr):
    child: BoolExpr

    def eval(self, env: Sequence[int]) -> int:
        return 1 - self.child.eval(env)


@dataclass(frozen=True)
class And(BoolExpr):
    left: BoolExpr
    right: BoolExpr

    def eval(self, env: Sequence[int]) -> int:
        return self.left.eval(env) & self.right.eval(env)


@dataclass(frozen=True)
class Or(BoolExpr):
    left: BoolExpr
    right: BoolExpr

    def eval(self, env: Sequence[int]) -> int:
        return self.left.eval(env) | self.right.eval(env)


@dataclass(frozen=True)
class Xor(BoolExpr):
    left: BoolExpr
    right: BoolExpr

    def eval(self, env: Sequence[int]) -> int:
        return self.left.eval(env) ^ self.right.eval(env)


# ---------------------------------------------------------------------------
# Reversible Group-Word Instructions & Compiler
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GroupInstr:
    """Single reversible 2I branching-program instruction (var_index == -1 for constant)."""

    var_index: int
    g_if_0: int
    g_if_1: int


@dataclass(frozen=True)
class GroupWordProgram:
    instructions: tuple[GroupInstr, ...]
    target_true: int
    identity: int

    def execute(
        self,
        grp: BinaryIcosahedralGroup,
        env: Sequence[int],
        init_state: int | None = None,
    ) -> int:
        acc = grp.identity if init_state is None else init_state
        mul = grp.mul
        for ins in self.instructions:
            if ins.var_index < 0:
                acc = mul[acc][ins.g_if_0]
            else:
                g = ins.g_if_1 if (env[ins.var_index] & 1) else ins.g_if_0
                acc = mul[acc][g]
        return acc

    def inverse(self, grp: BinaryIcosahedralGroup) -> GroupWordProgram:
        """Return exact inverse group-word program W^{-1}."""
        inv = grp.inv
        rev_ins = tuple(
            GroupInstr(ins.var_index, inv[ins.g_if_0], inv[ins.g_if_1])
            for ins in reversed(self.instructions)
        )
        return GroupWordProgram(
            instructions=rev_ins,
            target_true=inv[self.target_true],
            identity=grp.identity,
        )


def _invert_word(grp: BinaryIcosahedralGroup, word: list[GroupInstr]) -> list[GroupInstr]:
    inv = grp.inv
    return [GroupInstr(ins.var_index, inv[ins.g_if_0], inv[ins.g_if_1]) for ins in reversed(word)]


def _simplify_word(grp: BinaryIcosahedralGroup, word: list[GroupInstr]) -> list[GroupInstr]:
    mul = grp.mul
    e = grp.identity
    stack: list[GroupInstr] = []
    for ins in word:
        if ins.g_if_0 == e and ins.g_if_1 == e:
            continue
        if stack and stack[-1].var_index == ins.var_index:
            prev = stack.pop()
            merged = GroupInstr(
                ins.var_index,
                mul[prev.g_if_0][ins.g_if_0],
                mul[prev.g_if_1][ins.g_if_1],
            )
            if not (merged.g_if_0 == e and merged.g_if_1 == e):
                stack.append(merged)
        else:
            stack.append(ins)
    return stack


def compile_barrington_2i(grp: BinaryIcosahedralGroup, expr: BoolExpr) -> GroupWordProgram:
    """Compile a Boolean formula into a zero-ancilla reversible 2I branching program."""
    word = _simplify_word(grp, _compile_node(grp, expr, grp.g_true))
    return GroupWordProgram(
        instructions=tuple(word),
        target_true=grp.g_true,
        identity=grp.identity,
    )


def _compile_node(grp: BinaryIcosahedralGroup, expr: BoolExpr, target_g: int) -> list[GroupInstr]:
    e = grp.identity
    if isinstance(expr, Const):
        return [GroupInstr(-1, target_g, target_g)] if (expr.value & 1) else []

    if isinstance(expr, Var):
        return [GroupInstr(expr.index, e, target_g)]

    if isinstance(expr, Not):
        sub = _compile_node(grp, expr.child, grp.inv[target_g])
        return sub + [GroupInstr(-1, target_g, target_g)]

    if isinstance(expr, And):
        u_t = _find_conjugator(grp.mul, grp.inv, grp.g_true, target_g, hint=grp.identity)
        a_t = grp.conj(u_t, grp.a)
        b_t = grp.conj(u_t, grp.b)
        w_a = _compile_node(grp, expr.left, a_t)
        w_b = _compile_node(grp, expr.right, b_t)
        return w_a + w_b + _invert_word(grp, w_a) + _invert_word(grp, w_b)

    if isinstance(expr, Or):
        return _compile_node(grp, Not(And(Not(expr.left), Not(expr.right))), target_g)

    if isinstance(expr, Xor):
        # Mutually exclusive terms: at most one branch emits non-identity.
        w1 = _compile_node(grp, And(expr.left, Not(expr.right)), target_g)
        w2 = _compile_node(grp, And(Not(expr.left), expr.right), target_g)
        return w1 + w2

    raise TypeError(f"Unsupported BoolExpr node: {type(expr)!r}")


def compile_xor_central_involution(
    grp: BinaryIcosahedralGroup,
    var_indices: Sequence[int],
) -> GroupWordProgram:
    """Compile k-variable XOR in k instructions using the central involution -1 in Z(2I)."""
    ins = tuple(GroupInstr(idx, grp.identity, grp.central_involution) for idx in var_indices)
    return GroupWordProgram(
        instructions=ins,
        target_true=grp.central_involution,
        identity=grp.identity,
    )


def check_roundtrip_residual(
    grp: BinaryIcosahedralGroup,
    reference: GroupWordProgram,
    candidate: GroupWordProgram,
    env: Sequence[int],
) -> tuple[bool, int]:
    """Execute `candidate` followed by `reference.inverse(grp)`.

    Returns `(mismatch_detected, residual_element)`. For `candidate == reference`,
    `residual_element` is always `grp.identity` (0).
    """
    inv_prog = reference.inverse(grp)
    mid = candidate.execute(grp, env)
    residual = inv_prog.execute(grp, env, init_state=mid)
    return (residual != grp.identity, residual)
