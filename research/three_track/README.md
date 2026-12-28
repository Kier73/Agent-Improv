# Three-track multimodal / dynamics / genomic-tensor programme

Status: research design and reference prototype; no claim of general model capability.

## Objective

Investigate whether a compact learned structural artifact can be shared across modalities and interpreted by multiple model profiles. Three tracks proceed independently and meet at a common benchmark.

## Track 1 — compositional learner (continuation of the 100-byte study)

Replace four global signal families with relational tasks that require composition:
- vision: two objects, attributes, and relative position;
- audio: local temporal/frequency events and order;
- language: role-sensitive statements, reversals, and negation.

Use train/test splits that hold out combinations, not merely random samples. Report per-seed confidence intervals, confusion matrices, calibration, and cross-modal transfer. A modality's feature extractor must not directly emit the answer label. Include encoder ablations and a simple symbolic baseline.

Audio must preserve local time-frequency structure: patch descriptors, onset density, harmonicity, modulation, and temporal order. The Nyquist-bin correction is retained, but global statistics remain a known failure mode.

## Track 2 — dynamics from the Virtual Layer ecosystem

### Structural Vision
Use a typed scene graph: entities, attributes, relations, confidence, and provenance. The learner should receive observations, not privileged labels. A realization registry maps abstract operations to bounded concrete implementations. Measure whether relational representations improve held-out composition over flattened features.

### FileVisor
Represent input as an address space plus a read contract. The agent requests bounded regions, records observations and dependencies, and checkpoints a resumable cursor. Avoid loading the whole source by default. Track bytes requested/read, cache bytes, rereads, checkpoint size, and recovery correctness. This is an I/O and observation policy, not free information access.

### VL-64
Use explicit-width integer state, deterministic transitions, overflow policy, and replayable traces. Compare reference integer execution with any optimized implementation on identical inputs. Include boundary, overflow, and cross-platform conformance tests.

### Shared dynamics contract
An observation event is immutable and records: source identity, address/region, transform identity, output digest, resource use, and predecessor event. A state transition consumes observations and emits a new state plus a receipt. Replay must reproduce the state root; a mismatch is a counterexample.

## Track 3 — genomic tensor as a portable model substrate

Prototype format: `GTN1`, exactly 100 bytes:
- 4-byte framing header;
- 32-byte vDNA-style quad-codon strand (128 two-bit bases / 32 eight-bit codons);
- 64-byte signed-int8 tensor locus (8×8).

The reference implementation in `frontier_benchmarks/genomic_tensor100.py` demonstrates framing, round-trip serialization, bounded integer execution, and four interpreter profiles:
- classifier: emits one of four classes;
- sequence transducer: emits a four-lane signed sequence;
- retrieval policy: ranks four candidate regions;
- controller: emits a bounded four-lane action vector.

The profile is supplied by the ribosome, not stored as a learned semantic label. The same bytes can therefore be evaluated under different output contracts. This is only a reference interpreter demonstration: it does not establish that one genome is equally useful for all profiles, nor that arbitrary neural architectures fit this representation.

### Learning the structure

Next implement a trainer that searches strand programs and tensor values jointly against a task family. It must optimize held-out compositional performance, not training accuracy alone. Compare:
1. fixed strand + learned tensor;
2. learned strand + fixed tensor;
3. joint search;
4. randomly initialized genomes;
5. symbolic hand-designed programs;
6. conventional 100-byte baselines.

Use mutation/crossover only as candidate generators; accept a genome only through measured validation and invariant checks. Keep task descriptions, fitness functions, and evaluation sets outside the learned payload and disclose their cost.

### Integrity and portability

The current 100-byte format has framing only. It has no embedded cryptographic seal, authenticity guarantee, or safety sandbox. A future larger container may bind genome digest, interpreter digest, numeric semantics, resource limits, and execution receipt. Hashes establish identity/integrity, not author authenticity.

## Measurement rules

Always report separately:
- learned artifact bytes;
- interpreter / executable bytes;
- encoder and tokenizer bytes;
- static tables and lookup data;
- peak working memory;
- input bytes read and retained;
- operation count and latency;
- training data and training compute.

Do not describe a model as 100 bytes total unless every deployed byte is included.

## Acceptance gates

A result advances only if:
1. deterministic serialization and malformed-input refusal pass;
2. reference and optimized execution agree exactly;
3. evaluation uses held-out generators and multiple seeds;
4. no encoder leaks target labels;
5. cross-modal transfer is measured without adaptation;
6. improvements survive ablation and a baseline comparison;
7. limitations and failures are logged.

## Initial hypothesis

The potentially reusable object is not a fixed modality-specific classifier. It is a compact program-plus-tensor over relational observations, with a bounded interpreter and explicit I/O dynamics. This is a hypothesis. The benchmark is designed to falsify it.
