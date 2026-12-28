# 100-byte multimodal probe: first improvisation

## Question

Can a learned artifact of exactly 100 bytes support a common structural vocabulary across vision, audio, and language-like input?

This experiment treats the budget as **learned model bytes**, not total executable size. The exact layout is four header bytes plus three modality-specific 4-class linear heads, each with eight signed-int8 coefficients:

`4 + 3 × 4 × 8 = 100 bytes`.

Feature extraction, Python/NumPy runtime, synthetic training data, and inference code are explicitly outside the learned-parameter budget. This is an honest narrow interpretation of the constraint; a later round should count the executable and all runtime tables too.

## Shared structural interface

Each modality is reduced to eight bounded statistics: centered amplitude, adjacent-difference sign changes, lag-1 and lag-2 correlation, coarse histogram entropy, extreme-value sparsity, mean absolute first difference, and normalized mean.

- Vision: grayscale raster flattened in row-major order.
- Audio: scalar waveform samples.
- Language: Unicode characters mapped to their low byte, then treated as a scalar sequence.

This is intentionally a low-level structural probe. It does not parse words, phonemes, objects, scenes, or speaker identity. It asks whether a small model can detect recurring patterns in three very different carriers after a deliberately shared abstraction.

## Training and evaluation

A deterministic synthetic generator creates four families: periodic, sparse impulses, alternating, and noise. Each modality receives its own quantized linear head, trained with a simple multiclass perceptron. The three heads share the same class IDs, but their parameters are trained independently. The cross-modal agreement check sends the same underlying synthetic sequence through all three encoders and compares predicted IDs.

The report includes per-modality accuracy, confusion matrices, and cross-modal agreement. A successful result would show that these coarse structural families survive changes in carrier representation. It would **not** show semantic language understanding or general multimodal intelligence.

## Why this may be interesting

The experiment isolates a possible architectural advantage: a tiny shared structural vocabulary with modality-specific front ends. If this works at all, the relevant object is not the raw bytes but the invariants preserved by the encoders. If it fails, the confusion matrices should tell us whether the bottleneck is feature extraction, quantization, class overlap, or modality-specific mismatch.

The next experiments should:
1. Compare modality-specific heads with one shared head.
2. Remove each feature in turn to measure its contribution.
3. Train on one carrier and test on another without retraining.
4. Add temporal order and local compositional structure to language rather than relying on character histograms.
5. Replace synthetic classes with real, clearly licensed datasets and held-out splits.
6. Count total deployment bytes, including the executable, lookup tables, and any interpreter.

## Falsifiability and limitations

The model is not a language model, speech recognizer, or vision model in the ordinary task sense. The language path is not lexical; the audio path is not acoustic-phonetic; the vision path is not spatially semantic. The model is a 100-byte learned classifier over eight handcrafted statistics per modality. Its code and runtime are larger than 100 bytes. Results are synthetic diagnostics, not evidence of real-world understanding.

A meaningful breakthrough would require cross-modal transfer on held-out real examples, robustness under transformations, and an ablation showing that the shared structural interface contributes beyond modality-specific shortcuts.


## First run: what happened

The initial CI run successfully serialized a 100-byte model, passed all four unit tests, and produced these held-out synthetic accuracies (80 examples per class):

| Input path | Accuracy |
|---|---:|
| Grayscale raster | 100.0% |
| Scalar waveform | 75.0% |
| Character sequence | 99.6875% |

The audio confusion matrix identifies the weakness: all 80 alternating examples were classified as sparse impulses. The other three audio families were classified correctly. This is a useful failure, not a reason to hide the score. The current eight statistics do not adequately distinguish alternating high/low structure from sparse extremes in the waveform path.

Same-signal predictions from the three separately trained heads agreed on periodic, sparse, and noise examples, but disagreed on the alternating example (vision=alternating, audio=sparse, language=alternating). This is only one generated sample per family, so it is a smoke test, not a statistically meaningful cross-modal agreement estimate.

The first result therefore supports a narrow claim: tiny learned heads can classify selected coarse patterns from synthetic grayscale, waveform, and character streams. It also reveals that a shared eight-statistic interface does not automatically guarantee modality equivalence. Audio's alternating-vs-sparse confusion is the first target for feature ablation and transfer tests.

A follow-up run adds a full head-to-input transfer matrix. This asks whether one modality's learned head can classify another modality's representation without retraining—a more meaningful test of whether the shared structural vocabulary is genuinely shared.


## Experimental correction: paired samples and head transfer

The first run used a single advancing random generator across modality training/evaluation. That unintentionally gave each modality different synthetic examples and optimizer permutations. Its 75% audio score and some apparent modality asymmetries were therefore confounded by sample/order variation. They are retained above as the historical first run, but should not be interpreted as modality effects.

The corrected run resets the generator for each modality, so each head sees the same underlying synthetic examples and the same training order. This creates an exact invariant in the current implementation: vision flattens an 8×16 raster in row-major order, while audio consumes that same 128-value vector. Their eight feature vectors are therefore identical, their trained int8 heads should be byte-identical, and cross-head transfer between these two paths should be perfect. A regression test now asserts this equality.

This is a meaningful design discovery but also a limitation: the experiment has not demonstrated a genuinely different visual and acoustic representation. It has demonstrated that a raster can be used as a carrier for an audio-like scalar sequence without losing the handcrafted statistics. The next step is to test richer visual encodings (spatiotemporal frames or spectrograms) against raw waveforms, and richer text encodings (glyph images or token-layout maps) against character sequences. Only then can we ask whether routing audio/language through vision adds representational power rather than merely reshaping the same numbers.


## Second architecture: shared classifier plus cross-modal memory

A second candidate uses the same 100-byte budget differently:

`4-byte header + 32-byte shared linear head + 64-byte prototype memory = 100 bytes`.

The 64-byte memory holds eight 8-dimensional prototypes: two per structural family. One prototype summarizes the paired vision/audio feature distribution; the other preserves the language character-code distribution. Inference compares a query with both prototypes for each class and combines the best prototype similarity with the shared linear score.

This design tests a different hypothesis from three independent heads: perhaps a tiny common classifier can be complemented by a small episodic memory that preserves modality-specific geometry. The report separately scores the linear head, prototype lookup, and their hybrid. This is a controlled architecture comparison, not an assumption that nearest-prototype memory is superior.

The paired-data correction is used in this training path: all three modalities see the same underlying synthetic signals. This makes cross-modal transfer comparisons interpretable and lets us distinguish true representation differences from random sample selection.


## Corrected paired-data results

The paired-data revision was validated in GitHub Actions. Eight tests passed, including the exact 100-byte serialization round trips and an assertion that the vision/audio feature vectors and trained heads are byte-identical under the current rasterization.

For the independent-head design, held-out synthetic accuracy was:

| Head | Vision input | Audio input | Language input |
|---|---:|---:|---:|
| Vision | 100.0% | 100.0% | 50.0% |
| Audio | 100.0% | 100.0% | 50.0% |
| Language | 83.1% | 83.1% | 99.1% |

This is the more revealing transfer matrix. Vision and audio are not merely similar in this experiment: their current encoders are mathematically identical after flattening, so their heads are duplicates. Language character-code features form a different geometry. The language head transfers partially to vision/audio, but the visual/audio heads do not transfer well to the language path.

## Shared-head plus prototype-memory result

The second 100-byte design was also tested successfully:

| Inference path | Vision | Audio | Language |
|---|---:|---:|---:|
| Shared linear head | 100.0% | 100.0% | 99.7% |
| Prototype memory alone | 100.0% | 100.0% | 100.0% |
| Linear + prototype hybrid | 100.0% | 100.0% | 99.7% |

Its exact layout is four header bytes, 32 bytes of shared linear weights, and 64 bytes of prototype memory. The prototype memory stores two representatives per class: one pooled vision/audio representative and one language representative.

This is the strongest result so far, but it remains a deliberately easy synthetic benchmark. The training and test generators share the same four structural families, with different random draws. The perfect prototype score therefore shows that this compact memory captures these generated families; it does not show natural speech, semantic language, object recognition, or broad generalization. The prototype-only result also suggests the linear head may be unnecessary for this narrow task, so its value must be demonstrated by harder distribution shifts before keeping both components.

The failed workflow immediately before this run was a CI command-formatting error: the test suite and both 100-byte assertions passed, but the report step contained a literal escaped newline and did not execute. The workflow was corrected to use a proper multiline shell block; the subsequent run completed successfully. This is recorded to distinguish infrastructure failure from model/test failure.


## Third architecture: make audio and language visual

The visual-bridge candidate keeps the 100-byte shared-head/prototype layout but changes the front ends before the shared structural interpreter:

- Audio becomes an 8-frame by 8-bin log-magnitude short-time spectrum.
- Language becomes a two-dimensional raster of UTF-8 byte bits (eight columns per byte).
- Vision remains a grayscale raster.

This tests the stronger version of the "through vision" idea: not simply flatten every carrier into a scalar list, but transform each into a structured spatial field before extracting common invariants. The audio path now exposes local time-frequency structure; the language path exposes byte/glyph bit structure. The model still only predicts the four synthetic structural families. It is not being described as speech or semantic language understanding.

This experiment is deliberately separate from the first two so that any improvement or failure can be attributed to the encoder change rather than silently changing an earlier result.


## Distribution-shift warning

The shared-head/prototype model's near-perfect fixed-family score did not survive the first harder generator. Under shifted periods, amplitudes, sparse-event counts, alternating duty cycles, and noise distributions, the held-out accuracy was:

| Method | Vision | Audio | Language |
|---|---:|---:|---:|
| Shared linear head | 73.1% | 73.1% | 57.2% |
| Prototype memory | 76.3% | 76.3% | 63.4% |
| Hybrid | 72.8% | 72.8% | 62.8% |

The prototype memory is best on this shifted test, but its scores are far below the fixed-generator result. This is the central caution: the model learned the original generator's statistical fingerprints, not robust modality understanding. The perfect fixed-family scores should not be used as evidence of broad capability.

The visual-bridge candidate now receives the same shifted-family evaluation. Its comparison will help distinguish whether the spectrogram/glyph-raster front ends preserve useful structure under changed distributions, or merely make the easy training families easier to separate.


## First visual-bridge run — corrected interpretation

The initial visual-bridge CI run passed its tests and exact 100-byte assertion. Its actual fixed-family results were:

| Input encoding | Accuracy |
|---|---:|
| Grayscale raster | 88.4% |
| Audio log-spectrum raster | 47.2% |
| UTF-8 bit raster | 92.8% |

The visual bridge therefore **did not** match the direct waveform/character-code route. The audio path was especially poor. Its first implementation used 16-sample FFT frames and retained only bins 0 through 7, discarding the 8th Nyquist bin. The alternating synthetic family has strong energy at that Nyquist frequency, so the representation discarded a highly diagnostic component. This is a concrete, testable explanation for at least part of the failure.

The shifted-family results were also weak:

| Method | Vision | Audio | Language |
|---|---:|---:|---:|
| Linear head | 55.6% | 67.2% | 22.5% |
| Prototype memory | 74.4% | 54.1% | 76.3% |
| Hybrid | 60.6% | 69.1% | 22.5% |

The language bit-raster prototype retained some shifted performance, but the linear/hybrid heads collapsed. The next code revision preserves the Nyquist bin (all nine real-FFT bins). We will rerun the exact same test suite and generator to see whether the audio improvement follows from restoring that omitted frequency.


## Fourth architecture: prototype-only 100-byte memory

The shared model's shifted-distribution test showed that the linear head could reduce accuracy relative to prototype lookup. This motivates a direct allocation experiment: remove the linear head and spend all 96 payload bytes on twelve 8-dimensional prototypes (three per class):

`4-byte header + 12 × 8 signed-int8 prototype values = 100 bytes`.

The prototypes are fitted by deterministic three-cluster k-means within each class over paired samples from all three modalities. This tests whether a tiny memory of structural exemplars is a better use of the budget than combining a linear classifier with only two prototypes per class. It reports both fixed-family and shifted-family performance.


## Nyquist-bin ablation: the hypothesis was incomplete

The first visual-bridge audio raster omitted the Nyquist bin. Restoring all nine real-FFT bins was the correct signal-processing choice and is now covered by a unit test. However, it did **not** rescue the classifier. In the corrected run, fixed-family accuracy was approximately 49.4% (audio linear), 37.2% (audio prototype), and 50.0% (audio hybrid); the visual and language paths also shifted downward under this changed training geometry.

This is an important distinction: we found a real information-loss bug, but it was not the only cause of the poor result. The chosen eight global statistics may not preserve the local time-frequency patterns that the spectrogram introduces. A future audio path needs local patch/temporal pooling features rather than simply flattening the spectrogram and applying global scalar statistics.

## Prototype-only allocation result

The prototype-only 100-byte candidate passed its exact-size checks and tests. It uses four header bytes plus twelve 8-dimensional prototypes (three per class), with no linear head.

| Evaluation | Vision | Audio | Language |
|---|---:|---:|---:|
| Original synthetic families | 100.0% | 100.0% | 100.0% |
| Shifted families | 75.6% | 75.6% | 62.8% |

This is close to the shared-head/prototype candidate's best shifted scores, while removing the linear head entirely. The evidence suggests that, for this toy task, prototype memory is doing most of the useful work. The linear head is not yet justified by measured gains. The prototype-only candidate is now the simplest current baseline for further 100-byte work.


## Next research sequence

1. **Locality ablation for audio.** Replace global flattening with small time-frequency patch descriptors, preserving onset, harmonicity, modulation, and temporal order. Compare log-spectrum, mel-like bands, and raw-waveform local statistics. Keep the exact same shifted generator and report per-family confusion.
2. **Language composition, not byte statistics.** Construct controlled minimal pairs where word identity, order, role, negation, and relation change independently. Compare character scalar, UTF-8 bit-raster, and token/glyph-layout encodings. The test must require compositional generalization to unseen combinations, not merely memorization of a vocabulary.
3. **Visual relational tasks.** Move from global pattern families to object/attribute/relative-position examples. Measure whether spatial arrangement is preserved in the common representation.
4. **Cross-modal pairing.** Present the same latent relation in image, sound, and text, then train on two carriers and test the third without updating weights or prototypes. Use multiple random seeds and held-out transformations.
5. **Byte accounting escalation.** Keep the current learned-state budget at 100 bytes, then separately measure the full deployed system: encoder source, interpreter, runtime, tables, and buffers. Report model bytes, code bytes, peak memory, and operation counts independently.
6. **Scale law probe.** Only after the task is real and held out, vary the budget (100, 256, 1 KiB, 4 KiB) and track transfer, compositional depth, robustness, and inference cost. The aim is to discover which capability grows with representational capacity and which requires a better invariant or interface.

A promising architectural hypothesis is that each modality should expose a compact *relational field* rather than a modality-specific semantic label. A common interpreter could then compose role, order, boundary, repetition, and spatial/temporal relations across carriers. This remains a research hypothesis; the current experiments establish only a tiny structural classifier and expose the need for better encoders and genuinely compositional evaluation.


### Prototype count is not a monotonic scaling law

Candidate B's two-prototype-per-class memory, evaluated without its linear head, scored 76.3% on shifted vision/audio and 63.4% on shifted language. Candidate D's three-prototype-per-class memory scored 75.6% and 62.8%, respectively. More prototype capacity did not improve this test. The difference is small and only one fixed generator/seed, but it cautions against assuming that additional stored exemplars automatically produce better generalization. Prototype selection, feature geometry, and coverage matter at least as much as count.
