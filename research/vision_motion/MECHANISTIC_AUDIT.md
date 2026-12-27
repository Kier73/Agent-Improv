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
