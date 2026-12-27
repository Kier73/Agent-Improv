# Vision-motion reproducibility round

## Purpose

This harness is a deterministic diagnostic for the compact structural-vision and adaptive-motion lift. It is intentionally not represented as a reproduction of the original note's headline benchmarks or as evidence of real-world navigation performance.

Run:

\`\`\`bash
python -m frontier_benchmarks.vision_motion_reproducibility
\`\`\`

The runner emits JSON with a fixed seed and records:

- class-conditional feature distances for the nested-gradient spectral representation;
- the same statistic for a raw-spectrum ablation;
- feature cosine stability under a small deterministic noise perturbation;
- six-way codebook index counts and entropy, without inventing semantic labels;
- controller replay determinism, angular/speed extrema, chirality transitions, and winding-state bounds.

## Correctness hardening in this round

The controller previously returned early on obstacle events before checking the winding threshold. A repeated obstacle-only sequence could therefore bypass the reset and grow winding without bound. The update applies the winding transition check after both ordinary and obstacle actions.

The controller now also validates its initial and ongoing state: positive finite temperature, binary chirality, finite winding, finite reward, and boolean obstacle input.

The codebook test compares NumPy's signed-int64 power behavior against an explicit Python-integer modulo-\(2^{64}\) reference. This documents the actual two's-complement wraparound profile rather than treating overflow as an incidental implementation detail.

## Interpretation rules

- Synthetic-family separability is a controlled diagnostic, not generalization accuracy.
- Classifier indices remain uninterpreted because the source note does not provide a portable semantic label mapping.
- A lower or higher feature-distance ratio is not automatically better without a task-specific objective and held-out data.
- The controller's bounded internal state is a software invariant, not a physical safety guarantee.
- Source-reported results remain separate from measurements emitted by this harness.

## Next research step

Reconstruct the original maze and vision datasets, including label order, environment dynamics, and exact feature extraction, before making any benchmark-equivalence claim. Then compare the compact controller with random, fixed-turn, reactive, and conventional occupancy-grid baselines under identical seeds and obstacle layouts.


# Procedural intelligence research: reproducibility and operator order

This round adds two safeguards to the procedural-computation line.

## Reproducible vision-motion diagnostics

See \`frontier_benchmarks/vision_motion_reproducibility.py\` and \`research/vision_motion/REPRODUCIBILITY_ROUND.md\`. The harness uses deterministic synthetic families to report feature separation, noise stability, codebook-index distribution, controller replay, and state bounds. It is explicitly not a reproduction of the original note's semantic accuracy or navigation claims.

The adaptive controller was corrected so obstacle-only events cannot bypass the winding reset. Initial and ongoing controller state is validated. Signed-int64 codebook arithmetic is compared to an explicit modulo-2^64 reference.

## Non-commutative order contracts

\`affordance_computation/ordered_pipeline.py\` adds a declarative \`OrderContract\`. A contract records required operation IDs, pairwise precedence constraints, rationale, and provenance; it has a stable digest and rejects missing, duplicate, or reordered operations.

The canonical order from \`Affordance.md\` can be represented as:

1. Restrict the ambient system.
2. Project into observer-specific subspaces.
3. Close the combined action fields under Lie composition.
4. Evaluate reachable value and holonomy.
5. Differentiate value with respect to scarcity/constraint parameters.
6. Optimize the admissible constraints.

This is an executable ordering policy, not a proof of every mathematical proposition in the source note. It prevents a procedural generator from silently treating declared non-commuting stages as freely interchangeable.

## Next advancement

Bind order contracts to cross-repository program manifests. A producer should publish an affordance contract, implementation/version digest, preconditions, invariants, effects, and provenance. A consumer should negotiate compatible input/output types and order policies before code generation. Execution receipts should include the selected contract digests and the exact cross-repository dependency versions.
