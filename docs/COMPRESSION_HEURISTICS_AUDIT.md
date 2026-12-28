# Compression via Heuristic Intelligence — implementation audit

## Source provenance
- Source: \`Compression via Heuristic Intelligence.md\`
- Intake blob SHA: \`4974a06a33d2bb4f3857852e09749ed4dba5d330\`
- Derived implementation branch: \`compression-heuristics-foundation\`
- The research source remains unchanged.

## First extraction: WB-HDP-Mix
The 453-byte \`Mix\` snippet is an online probability estimator. It returns \`-log2(p)\` per byte: prequential code length / cross-entropy, not a complete compressed byte stream. It has no range/arithmetic encoder, decoder, framing, or round-trip test. This implementation therefore makes no claim that the snippet is a drop-in compressor or beats standard codecs.

The source snippet updates lower-order context counts while calculating higher-order predictions. That means later components in the same prediction step can see the current symbol, violating strict prequential scoring. The derived implementation computes all component probabilities from the pre-observation state, updates fixed-share weights, and only then updates context counts.

## Implemented
\`compression_heuristics.AdaptiveByteModel\` provides byte validation, hierarchical Witten-Bell-style backoff, fixed-share depth mixing, read-only prediction, prequential observation, cumulative bit-cost, and reset.

## Not yet promoted
- No range coder/decoder or lossless round trip.
- No reproduction of the five-stream 1.942 bpb average.
- No reproduction of the combined 2,521-byte suite or modality accuracies.
- \`U(X)\`, \`Earn\`, and \`Nav\` remain source material pending separate extraction and adversarial tests.
- The 2-adic ASCII codebook claims require byte-exact reproduction and proper baselines.
- Navigation claims require full environment definitions, seeds, reward conventions, and baselines.

## Next experiments
1. Compare this estimator with a faithful source-version fixture.
2. Add a range coder using the exact deterministic probability/update protocol; test empty, singleton, all-byte, repetitive, random, and regime-switching streams.
3. Report predictive bits/byte separately from total encoded bytes, headers, and initialization.
4. Re-run multiple seeds and publish per-stream distributions.
5. Extract \`U\`, \`Earn\`, and \`Nav\` independently; test invariance, numerical stability, leakage, determinism, and generalization.
