# Compression via Heuristic Intelligence — implementation audit

## Source provenance
- Source: `Compression via Heuristic Intelligence.md`
- Intake blob SHA: `4974a06a33d2bb4f3857852e09749ed4dba5d330`
- Derived implementation branch: `compression-heuristics-foundation`
- The research source remains unchanged.

## First extraction: WB-HDP-Mix
The source `Mix` snippet is an online probability estimator. Its `-log2(p)` output is prequential code length / cross-entropy, not itself a compressed byte stream. The original snippet has no range encoder, decoder, framing, or round-trip contract.

The source updates each context's counts while still calculating deeper-context predictions. Later components in the same prediction step can therefore see the current symbol. This derived implementation calculates every component from the pre-observation state, updates the fixed-share mixture, and only then updates counts.

## Implemented
- Hierarchical Witten-Bell-style byte predictor with fixed-share context-depth mixture; the byte model, arithmetic codec, and navigator remain usable without NumPy.
- Complete, read-only predictive distribution.
- Deterministic 32-bit arithmetic encoder/decoder with a 16-bit integer frequency table and CRC32 payload integrity check.
- Self-framed stream format: `HIC2` magic, 64-bit uncompressed length, CRC32 checksum, arithmetic payload.
- Round-trip tests for empty, singleton, repetitive, full-alphabet, patterned, and mixed byte streams.

## Interpretation boundary
The codec is lossless when encoder and decoder use the same model implementation and defaults; CRC32 detects accidental payload corruption. It is not yet shown to outperform zlib, LZMA, bz2, or other codecs. The fixed 16-byte framing overhead is included in output size; benchmark reports compare total bytes, not just model cross-entropy.

## Structural and online engines\n\n`universal_features` is a shape-general, finite 64-dimensional repair of the source `U(X)` sketch. It retains derivative/spectral and relational/eigenspectrum feature motifs while making input shape and degenerate cases explicit. `Earn` is a zero-initialized RLS learner with a CUSUM-like reset mechanism. `Nav` is a blank-slate context navigator with decayed transition/reward counts, short value iteration, and an epistemic exploration bonus. Neither source benchmark accuracy nor the claimed full invariance has yet been reproduced. Navigation task scores likewise remain unverified until the original environments and baselines are reconstructed.\n\n## Not yet promoted
- No reproduction of the five-stream 1.942 bpb average.
- No reproduction of the combined 2,521-byte suite or modality accuracies.
- `U(X)`, `Earn`, and `Nav` remain source material pending separate extraction and adversarial tests.
- The 2-adic ASCII codebook claims require byte-exact reproduction and appropriate random/codebook baselines.
- Navigation claims require environment definitions, seeds, reward conventions, and baselines.

## Next experiments
1. Run round-trip and corruption tests in CI; add property-based randomized payloads.
2. Compare total encoded bytes and runtime against zlib, bz2, and lzma on text, source code, JSON, binary, random, and nonstationary data.
3. Compare predictor cross-entropy separately from actual encoded length and framing overhead.
4. Extract `U`, `Earn`, and `Nav` independently; test invariance, numerical stability, leakage, determinism, and generalization.
