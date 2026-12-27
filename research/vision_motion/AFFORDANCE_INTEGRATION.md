# Affordance pipeline × compact vision/motion intelligence

## Synthesis

The two research notes describe complementary layers, not one monolithic algorithm.

- **Affordance.md** defines an ordered operator pipeline: constrain/restrict the ambient system, project into observer-specific views, close the combined action fields under Lie composition, evaluate reachable value/holonomy, differentiate with respect to scarcity, then optimize. Its central warning is that these operations are generally non-commutative: reordering restriction, projection, and closure can change the reachable structure.
- **Vision and Motion from code exploration.md** supplies a compact local perceptual/motor substrate: nested-gradient K3 response, spectral feature maps, fixed byte codebooks, and low-dimensional adaptation through chirality, winding, and temperature.

A useful Agent-Improv design is to represent each stage as a typed affordance and compose them in the documented order. The generated program should preserve intermediate observations and receipts rather than flattening the entire chain into an opaque callable.

## Lifted R&D artifact

- **affordance_computation/vision_motion.py**: normalized Python module for nested K3 features, 57-value topology feature/classifier, and the 54-byte adaptive SE(2) controller.
- **affordance_computation/vision_motion_bridge.py**: JSON-native typed stages for image validation, K3 response, vision classification, and motion policy logits; emits the existing hash-chained execution receipts.
- **tests/test_vision_motion.py** and **tests/test_vision_motion_bridge.py**: transcription, shape, state-transition, typed-path, and receipt checks.
- **research/vision_motion/SOURCE_SNAPSHOT.md**: preserved compact source excerpts and their original weight strings.

The classifier returns the source model's six-way argmin index only. The source note does not provide a portable semantic label mapping, so the module deliberately does not invent one.

## Candidate affordance graph

1. AcquireFrame: source-linked 28×28 observation, timestamp, coordinate frame, and input digest.
2. ValidateFrame: finite-value, shape, range, and calibration checks.
3. K3Response: compute X·grad(grad(X)); retain channel/axis metadata.
4. VisionGauge: compute multi-channel magnitude rfftn, preserve frequency coordinates, center the feature vector, and emit a 57-value observation.
5. MotionGauge: compute the inverse-real-FFT feature ordering and optional chiral reflection, emitting the 54-value motor observation.
6. FrozenCodebook: apply the versioned integer codebook with explicit arithmetic semantics and overflow profile.
7. Policy: produce action logits/probabilities and selected control.
8. Adaptation: update only the bounded Z2 × positive-temperature state (chirality, winding, temperature); retain the frozen codebook unchanged.
9. Receipt: bind source frame, feature digest, codebook version, controller state before/after, action, and evidence.

Keep the vision and motion gauges separate. The source experiments report a classification/navigation gauge duality: spectral magnitude improves structural classification but can discard directional information needed for motion; the inverse transform retains a different useful signal. A single universal feature vector would erase this distinction.

## Improvements and required tests

### 1. Make affordances context-aware

Each operation should declare input/output shape, dtype, coordinate frame, and modality; allowed numeric range and overflow behavior; invariants and preconditions; source/codebook digest and version; state reads/writes; resource budget; and failure/refusal conditions.

### 2. Preserve non-commutative order

Do not commute restriction, observer projection, feature extraction, normalization, and adaptation without a specific equivalence proof. Add metamorphic tests for each proposed reorder and retain counterexamples where equality fails.

### 3. Separate observation from interpretation

A spectral feature is not itself a semantic claim. Store raw/source-linked observations, derived features, classifier index, and interpretation as distinct receipt fields. Unknown or out-of-distribution observations should remain unknown rather than being forced into one of six classes.

### 4. Harden adaptation

The one-bit chirality flip and winding threshold are compact hypotheses, not universal navigation laws. Test false winding from noisy angular estimates; non-simple and self-intersecting paths; repeated loops and winding reset policy; asymmetric obstacle contacts; reward sign errors and delayed feedback; and multiple simultaneous semantic changes.

Use hysteresis, bounded state, reset semantics, and explicit event provenance. Reward-triggered reversal should become a typed SurpriseEvent, not an unqualified scalar sign check.

### 5. Verify the arithmetic profile

The codebook intentionally relies on signed int64 overflow in the source's compact expression. Make the arithmetic profile explicit, test exact output vectors across supported NumPy versions and platforms, and compare against a mathematically specified modulo-2^64 reference. Do not silently replace it with arbitrary-precision integers or floating-point powers.

### 6. Benchmark with controls

Recreate the source datasets and generators with frozen seeds, train/test separation, class-order metadata, and independent baselines. Include ablations for nested-gradient versus linear second derivatives; K3 mixing versus 2D spectra; magnitude versus phase-preserving transforms; centered versus uncentered features; byte codebook versus random/fixed integer baselines; and frozen policy versus chirality-only, winding-only, and thermostat-only adaptation.

Report confidence intervals, per-domain confusion matrices, collisions, path efficiency, jerk, and resource use. The source's headline percentages remain claims to reproduce, not established by these unit tests.

## Scope boundary

The current module is a research lift of the compact feature and controller structure, not a certified autonomous system. It has not yet reproduced the complete source benchmark suite or established the broader theorems stated in the notes. The next stage is independent benchmark reconstruction and affordance-contract integration.
