# Mechanistic audit experiment: ablations and transformations

This round adds an executable diagnostic rather than relying only on qualitative explanation.

Run:

```bash
python -m frontier_benchmarks.vision_motion_mechanistic_audit
```

The runner uses the same fixed-seed synthetic four-family distribution as the reproducibility round. It compares:

- raw-frame spectrum;
- nested-gradient spectrum before frame gating;
- source-equivalent frame-gated nested-gradient spectrum;
- the same source spectrum without feature centering;
- a spatially flattened gated-gradient ablation;
- the source feature function itself as an equivalence control.

For every representation it reports mean within-family distance, mean between-family distance, and their ratio. It also measures feature cosine similarity after one-pixel translations, horizontal reflection, contrast scaling, and additive offset. These are measurements, not assumptions that the representation ought to be invariant to those transformations.

The audit checks that its source-equivalent feature path matches the lifted source function on a deterministic sample. This protects the ablation from silently testing a subtly different operator.

## How to read the results

A larger between/within ratio indicates stronger separation of these four synthetic families under this particular Euclidean feature metric. It is not a general quality score: centering and feature scale can change distances, and the dataset is deliberately narrow. Transformation cosine values expose sensitivity; high similarity is not automatically desirable, because some tasks require orientation, phase, or chirality information.

The most informative result is the *difference between ablations*, not any one absolute ratio. If gating improves separation, that supports the hypothesis that local amplitude gates differential structure. If the FFT improves separation over spatial flattening, that supports a frequency-coordinate advantage for these patterns. If centering changes little, it may be numerically incidental for this distribution; if it changes substantially, it is an important part of the decision surface.

No causal claim is made until the same ablations are run on the original source dataset with original labels and train/test separation. Runtime profiling and memory accounting should be performed separately from this deterministic feature-quality report.


## Source-level operator reconstruction

A subtle but consequential detail is that the lifted code relies on NumPy defaults:

- For a 2-D frame (X\in\mathbb{R}^{28\times28}), the inner `np.gradient(X)` returns two spatial-gradient arrays.
- The outer `np.gradient(np.gradient(X))` receives that pair as an array with shape ((2,28,28)), then differentiates along all three axes by default. It therefore returns three arrays, each shaped ((2,28,28)).
- Multiplication by (X) broadcasts the frame across those arrays, producing a tensor of shape ((3,2,28,28)).
- `np.fft.rfftn` is called without an `axes` argument. It transforms **all four axes**, including the two derivative/channel axes, not only the image's spatial axes. The subsequent transpose reverses all axes before the fixed slice is selected.

This means the actual representation is a coupled transform over spatial and derivative-channel coordinates. It should not be casually rewritten as a conventional 2-D image FFT or a textbook Hessian. A future refactor must first establish exact numerical equivalence.

The byte codebooks are also not ordinary learned floating-point weights. Each byte in the compact source string is interpreted as an unsigned integer, raised to powers in signed int64 arithmetic, and therefore wraps modulo (2^{64}). The resulting small matrix is multiplied by the feature vector. Vision selects the minimum-scoring row; motion scales four scores and applies a temperature-controlled softmax. This is a compact *storage encoding*, but runtime codebook expansion and matrix products still need profiling before calling it compute-optimal.

## Controller bounds derivable from the equations

For the non-obstacle branch, the four softmax probabilities sum to one:

[
\omega=0.24(p_1-p_2+1.8p_3)(1-2c)
]

Thus the pre-chirality angular output lies in ([-0.24,0.432]) radians per step. For speed,

[
v=1.45(p_0+0.72(p_1+p_2)+0.1p_3)
]

so the non-obstacle speed lies in ([0.145,1.45]). The obstacle branch instead emits angular output (\pm0.35) and zero speed. After each update, winding is reset to zero if its absolute value exceeds (2\pi), so the post-step stored winding is bounded by (2\pi), assuming finite arithmetic and a successful step.

Temperature follows a convex update toward either 0.05 (obstacle) or 0.25 (ordinary step). With a positive finite initial temperature, this preserves positivity; it does not by itself establish an optimal exploration schedule. Negative reward flips the binary chirality before the motion calculation, while winding overflow can flip it again at the end of the same step. That double-transition case deserves an explicit test and a policy-level explanation.

These bounds are mathematical consequences of the implemented equations, not empirical performance claims. They should be turned into property tests and compared with the intended control semantics.

## Additional identity boundary: callable versus source artifact

The implementation binding now records two distinct hashes: the SHA-256 of the repository artifact bytes and a digest of the registered Python code object. The registry rechecks the code-object digest before execution, so replacing a registered function's code after registration is detected. To avoid hidden mutable closure/default state, this first implementation accepts plain Python functions without closures or default arguments.

The association between a code object and a source artifact is still established by the trusted registration act; it is not independently proven by hashing alone. A stronger future loader should compile/import the pinned artifact in a controlled environment and derive the callable from those exact bytes. That step must be designed with an explicit trust boundary because loading executable source is code execution.


## First measured ablation results

The fixed-seed runner (48 samples; 12 per synthetic family) produced the following between/within mean-distance ratios:

| Representation | Ratio |
|---|---:|
| Raw-frame spectrum | 10.5870 |
| Ungated nested-gradient spectrum | 10.0312 |
| Gated nested-gradient spectrum (source path) | 4.2827 |
| Gated nested-gradient spectrum, uncentered | 4.3515 |
| Spatially flattened gated gradients | 1.0411 |

On this synthetic distribution, spectral coordinates are much more useful than the truncated spatial flattening, but frame gating reduces the separation ratio substantially relative to the raw and ungated spectra. Centering has only a small effect and slightly lowers this particular ratio. This falsifies the simple hypothesis that amplitude gating is the source of superior separation for these pattern families.

For one representative sample, feature cosine similarities under transformations were:

| Transformation | Cosine to original |
|---|---:|
| One-pixel horizontal translation | 0.9153 |
| One-pixel vertical translation | 0.9992 |
| Horizontal reflection | 0.9974 |
| Contrast scale by 0.5 | 1.0000 |
| Additive offset of 0.25 | 0.8380 |

The axis asymmetry is a warning sign worth investigating: the all-axis FFT and fixed spectral slice may privilege one coordinate direction. Contrast-scale cosine invariance is expected from the quadratic gating: scaling the image by positive \(a\) scales the gated tensor by \(a^2\), and the normalized cosine ignores positive scalar magnitude. Additive offsets do not share that property because they alter the multiplicative gate.

These are diagnostic observations, not a benchmark claim. The next experiment should vary pattern orientation continuously, rotate/translate the same underlying samples, test several phases and contrast levels, and evaluate whether the axis asymmetry follows the image or the array/FFT coordinate convention. Then repeat on the original source dataset with the original label mapping.
