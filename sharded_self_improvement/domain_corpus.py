"""Disjoint hard-negative technical retrieval corpus for teacher-free .gtn2d self-improvement.

Contains:
  - DOMAIN_TRAIN_PAIRS: 24 query-document pairs (48 texts) across 4 technical domains
    (6 per domain: SAT/proof systems, tensor/spectral algorithms, neural quantization,
    and systems/cryptography).
  - DOMAIN_TEST_PAIRS: 24 strictly disjoint held-out query-document pairs (48 texts)
    across the same 4 domains, using distinct mechanisms and non-overlapping sentences.

Queries describe operational symptoms, failure modes, or engineering constraints;
matching documents describe the underlying mathematical mechanism or algorithm, with
close same-domain distractors so zero-shot retrieval has genuine headroom.
"""

from __future__ import annotations

from typing import List, Tuple

DOMAIN_TRAIN_PAIRS: List[Tuple[str, str]] = [
    # --- Cluster 1: SAT / Proof Certification (6 train pairs) ---
    (
        "Why does a clause-deletion hint reduce peak memory during proof checking?",
        "LRAT proofs attach explicit antecedent clause IDs and deletion directives so the checker can discard redundant lemmas immediately after unit propagation.",
    ),
    (
        "How can a search tree split a hard unsatisfiable formula into independent parallel subproblems?",
        "Cube-and-Conquer partitions the assignment space with lookahead decision cubes whose conjunction with the original CNF is refuted independently by CDCL workers.",
    ),
    (
        "What happens when an abstraction loop discards too few clauses on a dense combinatorial instance?",
        "When the minimal unsatisfiable core occupies nearly the entire formula, non-incremental CEGAR restarts repeat work and lose to direct conflict-driven search.",
    ),
    (
        "How do you prevent a solver from exploring isomorphic colorings of a symmetric graph?",
        "Lexicographic symmetry-breaking predicates enforce a canonical ordering on vertex orbits so equivalent permutations are pruned before branching.",
    ),
    (
        "Why do learned conflict clauses require an explicit resolution chain for third-party verification?",
        "Reverse unit propagation checks that negating a candidate lemma triggers a contradiction under previously derived clauses without trusting solver heuristics.",
    ),
    (
        "How do you confirm that a proof verifier itself has no hidden host-environment side effects?",
        "Compiling the checker to a zero-import WebAssembly module isolates memory and guarantees deterministic exit status solely from the input formula and proof bytes.",
    ),
    # --- Cluster 2: Tensor / Spectral Methods (6 train pairs) ---
    (
        "Why does an unweighted degree heuristic fail when rare short clauses dominate the energy?",
        "Homogeneous tensor iterations on unbounded spheres localize onto low-arity boundary terms unless clause contributions are normalized to a bounded interval.",
    ),
    (
        "How can you compute hypergraph gradients without materializing a dense multi-dimensional array?",
        "Matrix-free incidence evaluation accumulates literal products per clause in linear time proportional to the sum of clause arities.",
    ),
    (
        "What signal distinguishes buried unsatisfiable core clauses from random satisfiable background clauses?",
        "Continuous relaxation stress measures how much residual violation persists on each clause after damped gradient ascent on the multilinear objective.",
    ),
    (
        "Why does a power iteration on a symmetric tensor sometimes oscillate instead of converging?",
        "Shifted higher-order power methods add a positive multiple of the current iterate to enforce convexity along the unit sphere and stabilize fixed points.",
    ),
    (
        "How do you align two low-rank subspaces measured under different input feature scales?",
        "Whitening the error matrix by the square root of the input activation covariance weights singular directions according to observed signal variance.",
    ),
    (
        "Why can first-order output gradients outperform local layerwise reconstruction error?",
        "Adjoint sensitivity weights each parameter perturbation by its exact inner product with the downstream loss gradient rather than local Frobenius norm.",
    ),
    # --- Cluster 3: Neural Compression & Sharded Formats (6 train pairs) ---
    (
        "How do you distribute a multi-gigabyte neural checkpoint across a repository with strict file-size caps?",
        "Deterministic row-sliced sharding partitions every parameter tensor into self-contained binary chunks under five megabytes indexed by a Merkle root.",
    ),
    (
        "Why does applying a fast orthogonal rotation before 4-bit quantization reduce outlier distortion?",
        "Walsh-Hadamard transforms spread extreme coordinate magnitudes evenly across group blocks so uniform per-group scaling preserves cosine geometry.",
    ),
    (
        "How can a frozen quantized model receive incremental updates without rewriting base weight shards?",
        "Append-only low-rank delta files store compact factored matrices that add directly to linear projections at inference time while leaving base chunks immutable.",
    ),
    (
        "Why do narrow per-layer projection bottlenecks cause disproportionate embedding drift under quantization?",
        "High-variance residual streams amplify small weight quantization noise when multiplied through compact square projection blocks at every transformer layer.",
    ),
    (
        "How do you store low-rank adapter factors without floating-point platform nondeterminism?",
        "Fixed-point Q16.16 integer quantization paired with deterministic zlib compression yields bit-identical byte streams across CPU architectures.",
    ),
    (
        "Why does zero-initializing one factor of a low-rank adapter stabilize early fine-tuning?",
        "Setting the output projection factor to zero ensures the adapted network starts identically equal to the frozen base model at optimization step zero.",
    ),
    # --- Cluster 4: Systems, Verification & Integrity (6 train pairs) ---
    (
        "How can you detect single-byte tampering inside a binary shard before decoding any weights?",
        "Each chunk header embeds a SHA-256 digest alongside an iterated ARX involution seal verified over the exact payload byte sequence.",
    ),
    (
        "Why is an extra arithmetic valuation check useful alongside a standard cryptographic hash?",
        "A 5-adic valuation guard catches structural header framing corruption and provides an independent algebraic invariant over the serialized block.",
    ),
    (
        "How do you verify that an evaluation benchmark has no accidental data leakage from calibration?",
        "Enforcing disjoint sentence inventories between optimization and evaluation sets ensures reported retrieval gains reflect true out-of-sample generalization.",
    ),
    (
        "Why should automated R&D pipelines emit machine-readable receipts alongside prose summaries?",
        "Structured JSON receipts record exact timings, checksums, and cold-start exit codes so downstream audits can reproduce every claimed metric directly.",
    ),
    (
        "What causes a local script to fail when invoked from a clean process without cached globals?",
        "Cold-start verification executes each entry point in a fresh interpreter to expose hidden path assumptions, stale state, or missing dependencies.",
    ),
    (
        "How do you combine two independent low-rank weight patches without retraining the network?",
        "Block concatenation stacks the left factors horizontally and right factors vertically so their matrix product equals the exact sum of both deltas.",
    ),
]

DOMAIN_TEST_PAIRS: List[Tuple[str, str]] = [
    # --- Cluster 1: SAT / Proof Certification (6 held-out test pairs) ---
    (
        "What makes a subset refutation automatically valid for the full original CNF formula?",
        "Because every clause in the extracted subset belongs to the parent formula, a verified proof of unsatisfiability on the subset immediately certifies the superset.",
    ),
    (
        "Why do lookahead heuristics evaluate both polarities of a candidate branching variable?",
        "Measuring unit propagation cascades for assigning a literal true versus false estimates how evenly a split reduces both child subproblems.",
    ),
    (
        "How can a proof pipeline eliminate single-implementation verifier bugs?",
        "Cross-checking the same LRAT certificate across independent Rust, WebAssembly, and Python verifiers requires unanimous acceptance before recording success.",
    ),
    (
        "What happens if a branching variable triggers immediate contradiction under one polarity?",
        "Unit propagation prunes the refuted branch during cube construction, cutting the total number of subproblems dispatched to downstream solvers.",
    ),
    (
        "Why does random clause sampling struggle to isolate a small unsatisfiable core in a large formula?",
        "Uniform draws waste budget on satisfiable background constraints, forcing many refinement iterations before enough core clauses enter the active working set.",
    ),
    (
        "How do you certify a lower bound for a Ramsey or Van der Waerden number?",
        "Providing a concrete truth assignment that satisfies every monochromatic-avoidance clause proves the threshold has not yet been reached.",
    ),
    # --- Cluster 2: Tensor / Spectral Methods (6 held-out test pairs) ---
    (
        "Why is a damping factor needed when updating continuous truth assignments in a dynamical solver?",
        "Interpolating between the previous iterate and the normalized gradient step prevents step-size overshoot and smooths trajectories near saddle points.",
    ),
    (
        "How do you measure whether a continuous ranking metric truly separates core from noise clauses?",
        "Computing the area under the receiver operating characteristic curve evaluates how consistently core clauses receive higher stress scores than background clauses.",
    ),
    (
        "Why does truncating a singular value decomposition minimize Frobenius error for a given rank?",
        "By the Eckart-Young theorem, retaining the largest singular triplets captures the maximum possible squared norm among all matrices of that rank.",
    ),
    (
        "What causes naive coordinate-wise quantization error to misrank which transformer layers matter most?",
        "Layers with large raw weight norms can sit in low-variance input subspaces where perturbations barely affect final pooled representations.",
    ),
    (
        "How can you estimate the impact of a parameter perturbation without running a full forward pass per layer?",
        "A single reverse-mode differentiation pass yields exact gradients for every matrix simultaneously, enabling first-order sensitivity ranking in constant passes.",
    ),
    (
        "Why does adding a small ridge term to an empirical activation covariance prevent numerical blowup?",
        "Tikhonov damping shifts near-zero eigenvalues away from singularity so inverting the square-root covariance factor remains well-conditioned.",
    ),
    # --- Cluster 3: Neural Compression & Sharded Formats (6 held-out test pairs) ---
    (
        "How can a compressed model improve on a specialized domain when the original full-precision weights are gone?",
        "Contrastive self-improvement optimizes low-rank adapter deltas directly against domain query-document pairs using only the frozen quantized shards.",
    ),
    (
        "What risk arises when fine-tuning a quantized encoder solely on narrow domain pairs?",
        "Unregularized contrastive updates can pull general-purpose semantic representations away from their original geometry and degrade unrelated retrieval tasks.",
    ),
    (
        "How do you limit general-domain embedding drift during teacher-free adaptation?",
        "Anchoring adapted embeddings with a cosine penalty toward the frozen base shard outputs preserves global geometry while permitting task-specific separation.",
    ),
    (
        "Why does bidirectional mean pooling differ from causal last-token pooling in an embedding encoder?",
        "Averaging hidden states across all non-padding tokens with unmasked self-attention lets every position attend to both preceding and following context.",
    ),
    (
        "How does rotary position encoding inject token order without adding a learned lookup table?",
        "Multiplying query and key pairs by position-dependent sine and cosine rotations makes attention dot products depend smoothly on relative token offsets.",
    ),
    (
        "Why do grouped-query attention layers shrink parameter count compared to full multi-head attention?",
        "Sharing each key and value projection across multiple query heads reduces linear matrix dimensions while maintaining expressive attention patterns.",
    ),
    # --- Cluster 4: Systems, Verification & Integrity (6 held-out test pairs) ---
    (
        "Why should a repository manifest bind all individual chunk hashes into a single root digest?",
        "A Merkle tree root commits to the exact ordered set of shards so missing, reordered, or substituted files are detected immediately at load time.",
    ),
    (
        "How do you prevent an experiment from silently mutating shared sibling repositories during exploration?",
        "Isolating all generated scripts, binary outputs, and version-control state inside a dedicated working directory keeps external codebases strictly read-only.",
    ),
    (
        "What metric reveals whether positive matches are cleanly separated from the closest wrong candidate?",
        "The positive-to-hardest-negative cosine margin subtracts the highest distractor similarity from the true pair similarity for each query.",
    ),
    (
        "Why is mean reciprocal rank more informative than top-1 accuracy alone on small retrieval suites?",
        "Reciprocal rank rewards moving the correct document from fifth place to second place, capturing ranking progress even before top-1 flips.",
    ),
    (
        "How can you test whether two independently trained adapter patches interfere with each other?",
        "Evaluating their exact algebraic sum on both the original alignment benchmark and the new domain benchmark exposes any destructive cancellation.",
    ),
    (
        "Why should a patch loader verify cryptographic seals before instantiating tensors in memory?",
        "Validating hashes and framing invariants on raw disk bytes prevents corrupted or truncated payloads from silently injecting NaNs into inference.",
    ),
]
