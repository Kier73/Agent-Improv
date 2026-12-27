# Implementation identity and mechanistic audit

## Why implementation identity is a separate layer

An affordance contract describes an operation's declared interface and obligations. It does not identify the code that performs it. Two repositories can publish the same contract while executing different algorithms. The existing execution chain binds the contract digest and input/output digests, but not the callable's source artifact.

This round introduces an implementation descriptor containing:

- repository and full commit SHA;
- repository-relative artifact path;
- SHA-256 of the exact artifact bytes;
- runtime declaration;
- explicit dependency pins.

Registration verifies the supplied artifact bytes against the descriptor. Execution refuses operations without a verified descriptor and emits a bound receipt envelope containing each operation ID, contract digest, implementation-descriptor digest, optional order-contract digest, and the underlying execution-chain digest.

The envelope is tamper-evident, not an authenticity proof. A SHA-256 digest establishes byte identity relative to the supplied bytes; repository/commit fields are claims until independently checked against Git history or a signed attestation. The wrapper does not sandbox code or guarantee hermetic dependencies.

## Mechanistic audit: compact vision/motion implementation

The lifted implementation is small in source representation, but source compactness is not synonymous with low runtime cost. The key transformations are:

1. Validate a finite 28×28 frame.
2. Form nested finite-difference gradient channels using NumPy's default gradient behavior.
3. Multiply those channels by the original frame.
4. Apply multidimensional FFT transforms.
5. Retain a narrow spectral slice and center it.
6. Apply a fixed integer-derived codebook and an argmin (vision) or normalized softmax (motion).

### Candidate reasons it may work

- **Local derivative emphasis:** gradient operators suppress constant regions and amplify spatial transitions. Multiplication by the original frame gates derivative responses by local signal amplitude.
- **Multi-channel structure:** nested gradients preserve directional/axis-derived channels rather than reducing the frame immediately to a scalar summary.
- **Frequency-domain compression:** the spectral stage can make repeated spatial motifs and orientation structure easier to compare while retaining a small feature vector.
- **Centering:** subtracting the feature mean removes a common offset component, making the classifier depend on relative spectral structure.
- **Fixed codebook:** inference has no online parameter update, so the same input and runtime produce repeatable outputs. The codebook is extremely compact as bytes, though its power expansion and matrix products may not be computationally cheap.
- **Controller state:** chirality, winding, and temperature provide a small stateful policy layer. Chirality supplies a two-state reflection choice; winding accumulates angular output; temperature changes the sharpness of the softmax policy after obstacle/reward events.

These are mechanistic hypotheses, not established explanations of task success. In particular, the exact channel layout, FFT axes, integer overflow semantics, byte-to-codebook mapping, feature ordering, and class-index meaning must be treated as part of the implementation—not inferred from variable names.

### Cost model and cautions

For an image with N=28×28 samples, the spatial gradient and elementwise operations are O(N). A multidimensional FFT over the stacked channel tensor is approximately O(M log M), where M is the total transformed element count. The codebook multiply is O(CF), with C=6 vision codewords and F=57 features (or four motion logits and 54 features). These small dimensions make inference bounded, but the power-expanded int64 codebook is generated at runtime and can dominate a naive implementation.

The signed-int64 powers intentionally wrap modulo 2^64 in the current NumPy implementation. This is now tested against an explicit Python-integer reference. Such wraparound is an implementation semantic, not ordinary unbounded exponentiation and not a portable mathematical assumption.

The current synthetic benchmark is useful for determinism, noise sensitivity, and feature-distance diagnostics. It does not establish semantic accuracy, generalization, causal feature importance, or navigation safety. The class indices have no portable label mapping in the available source.

## Experiments required before claiming an explanation

- Ablate frame gating, nested gradients, FFT, centering, and retained spectral bands independently.
- Compare exact feature vectors and outputs against a direct reference implementation.
- Measure wall time, allocations, and peak memory for each stage; compare codebook precomputation with per-call expansion.
- Test invariance/equivariance under translation, rotation, reflection, contrast scaling, additive offsets, and controlled noise.
- Use held-out real source data and preserve original label order before computing semantic accuracy.
- Compare the controller against random, fixed-turn, reactive, and conventional baselines on identical maps and seeds.
- Test long trajectories, adversarial obstacle patterns, reward sequences, and parameter perturbations.
- Record all seeds, input hashes, source commit, artifact hashes, runtime versions, and benchmark configuration.

## Current conclusion

The strongest defensible explanation is architectural: local differential structure is transformed into a compact frequency representation, then a fixed codebook supplies a low-dimensional decision surface; a small state machine converts motion features into bounded action tendencies. The exact source semantics and task-level advantage remain to be demonstrated by ablations and source-faithful benchmarks.
