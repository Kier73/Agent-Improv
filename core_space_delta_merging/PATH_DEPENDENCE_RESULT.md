# Core Space compression path dependence

## Result

The deterministic CPU audit in \`run_algebraic_invariant_audit.py\` now includes a constructed three-update counterexample. It isolates a key distinction:

- Exact low-rank factor concatenation is associative and commutative after reconstructing the weight-space update (up to floating-point error).
- Rank-bounded projection after every intermediate update is not associative. It can irreversibly discard a direction that later updates make important.

## Counterexample

Use three rank-one updates in a two-dimensional space:

\[
A = \begin{bmatrix}1.1 & 0\\0&0\end{bmatrix},\qquad
B = \begin{bmatrix}0 & 0\\0&1\end{bmatrix},\qquad
C = \begin{bmatrix}-1.1 & 0\\0&0\end{bmatrix}.
\]

Their exact sum is:

\[
A+B+C = \begin{bmatrix}0&0\\0&1\end{bmatrix}.
\]

A single rank-one projection after composing all three updates is exact. In contrast, projecting \(A+B\) to rank one first retains the larger \(A\) component and discards \(B\). Adding \(C\) then cancels the retained component, leaving the zero matrix.

| Strategy | Residual against exact final update |
|---|---:|
| Compose all three, then project to rank 1 | 0 |
| Project A+B to rank 1, then add C and project again | 1 |

The deterministic CI receipt measured a relative path distance of \`1.0000000000000027\` and sequential residual of \`1.0000000000000027\`; the one-shot residual was exactly \`0.0\` in the observed run.

## Architectural implication

Keep exact, lineage-bound deltas during the learning trajectory. Defer rank-bounded compression until an explicit consolidation or promotion boundary whenever storage and compute budgets permit. At that boundary, record the projection rank, approximation residual, source patch digests and common base-model Merkle root.

This is a small synthetic algebraic counterexample, not an end-to-end neural task-quality result. It establishes path dependence of the operator, not the quality of any trained model.
