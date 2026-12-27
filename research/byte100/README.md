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
