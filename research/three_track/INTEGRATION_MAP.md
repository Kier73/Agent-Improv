# Ecosystem integration map for the three-track experiment

This map is based on current source inspection. It records reusable contracts, not an assertion that the repositories already form one integrated runtime.

## Structural-Vision contributions

- `src/structural_vision/model_state.py`: typed model-state tensors bind dtype, shape, bit width, byte length, content digest, and content-addressed BlobRef. This is a stronger foundation for tensor loci than an untyped byte array.
- `src/structural_vision/realization.py`: realization requests bind an operation, source-ground identity, and observer intention; realization responses bind the selected RealizerSpec, output digest, measured ResourceVector, and receipt.
- `docs/shared-structural-state.md`: immutable peer contributions are source-bound, digest-addressed, merge by deterministic set union, preserve divergence, and do not mistake digest integrity or peer labels for authentication or correctness.
- `src/structural_vision/features.py`: deterministic content-derived measurements are available as baseline features, but the relational benchmark must retain explicit entity and relation structure rather than collapse everything into global statistics.

**Transfer:** represent the learned input as a typed relational observation with source/representation/ground identity. Keep competing interpretations as separate contributions; do not silently overwrite or majority-vote disagreements.

## FileVisor contributions

- `src/filevisor/contracts.py`: immutable source descriptors, revision pins, range observations, and explicit resource budgets.
- `src/filevisor/observer.py`: progressive event sequence of plan → evidence → result → receipt; range reads can avoid materializing the remote object.
- `src/filevisor/recovery.py`: recovery envelopes validate a consistent cut across session state, operation records, observations, and observation uses.
- `src/filevisor/integrations/vl64.py`: a concrete optional bridge adapts FileVisor range evidence into VL-64 byte-fabric capture, retaining range offsets, revision, content digest, and whether the capture is complete.

**Transfer:** the model's observation policy becomes an explicit sequence of bounded reads. Every observation has a source revision and digest; checkpoints retain cursor and evidence lineage. If the source revision changes, restore must refuse or explicitly restart rather than silently continue against different bytes.

## VL-64 contributions

- `src/vld64/micro_kernel.py`: canonical serialization and domain-separated digest primitives, alongside deterministic integer/algebraic operations.
- `src/vld64/micro_control.py`: componentwise resource ceilings, Pareto dominance, intention-to-realization selection, and write-ahead effect sequencing.
- `src/vld64/micro_operators.py`: structured operator families and quantized tensor codecs; useful candidates for compressed/low-rank genomic loci, but floating-point operator implementations must not be mislabeled as zero-float.
- `src/vld64/micro_control.py`'s EffectLedger: stage intent before effect, commit receipt after effect, and preserve ambiguous outcomes to avoid unsafe duplicate execution.

**Transfer:** bound each ribosome execution by compute, memory, byte movement, and recovery budgets. Use deterministic integer semantics for the portable reference path; any optimized path must produce matching outputs and state roots.

## Integration boundary proposed for Agent-Improv

A future `GenomeExecutionRequest` should bind:
1. genome digest and exact 100-byte payload;
2. interpreter / ribosome identifier, version, and implementation digest;
3. model profile and numeric semantics;
4. input source identity, revision, region, and observation digest;
5. resource ceilings;
6. requested output contract.

A corresponding receipt should bind the request digest, output digest, actual resource use, predecessor receipt, and checkpoint digest. This is an integration proposal; the current GTN1 prototype does not yet implement these bindings.

## Important distinctions

- A 100-byte GTN1 artifact is a learned payload, not a 100-byte deployed system.
- Structural Vision's content-addressed model state is not itself the learned genome; it is a typed, resumable storage/state mechanism.
- FileVisor's remote reads do not grant unlimited access; every read is bounded by policy, source revision, and resource budget.
- VL-64's broad operator repertoire is not automatically safe or portable as a genome instruction set. The GTN1 ribosome should admit a small explicit subset and refuse unknown codons.
- Digests establish content identity and tamper evidence, not author identity, truth, or semantic correctness.
