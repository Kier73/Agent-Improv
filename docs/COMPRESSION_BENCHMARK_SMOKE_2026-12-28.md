# Heuristic compression benchmark — CI smoke run

- Workflow run: [52359821171](https://github.com/Kier73/Agent-Improv/actions/runs/52359821171)
- Commit recorded by run: `60438be7eb655e4c8b9a8a346b8ec850048cbbb3`
- Seed: `20261228`
- Mode: smoke corpus; synthetic, deliberately small.
- This is the pre-optimization baseline; a subsequent change replaced per-byte sorting in frequency quantization with a linear cumulative quantizer.
- All encoded byte counts include the HIC2 framing and CRC32.

| Corpus | Input bytes | Heuristic codec | zlib -9 | bz2 -9 | lzma -6 |
|---|---:|---:|---:|---:|---:|
| Repeated text | 11,264 | **74** | 99 | 132 | 156 |
| Repeated source code | 11,392 | **134** | 140 | 176 | 184 |
| Structured JSON | 9,009 | 1,735 | 2,004 | **1,698** | 1,808 |
| Seeded random bytes | 4,096 | 4,207 | **4,107** | 4,582 | 4,156 |
| Regime-switching bytes | 8,192 | 2,609 | **2,145** | 2,498 | 2,180 |

## Interpretation

The adaptive model is competitive on these highly repetitive text and source-code fixtures, where it narrowly beats zlib by encoded size. It loses to bz2 on the JSON fixture, and loses to zlib/lzma on random and regime-switching fixtures. This is a useful mixed result, not evidence of a generally superior compressor.

The measured heuristic encoder took approximately 2.08–7.38 seconds per fixture, versus milliseconds or less for the standard libraries. This implementation is currently a research prototype with a high Python-level computation cost. Optimization is a separate objective from predictive-model quality and must not obscure the size comparison.

The corpus is synthetic and contains substantial repetition. These results do **not** reproduce the source document's reported five-stream 1.942 bpb average. A broader benchmark must use public, versioned, representative corpora, include decode time and peak memory, report per-file outcomes, and compare against established codecs with consistent settings.

## Artifact

The complete machine-readable JSON is preserved in the workflow artifact `heuristic-compression-benchmark-52359821171-1` (artifact ID `18076438024`).

## Optimized quantizer rerun

- Workflow run: [52360261083](https://github.com/Kier73/Agent-Improv/actions/runs/52360261083)
- Commit: `aab8ad677879ca660372a9d28f29acc357d183c9`
- Artifact: `heuristic-compression-benchmark-52360261083-1` (artifact ID `18078280556`)
- The CDF quantizer was changed from sorting 256 fractional remainders per byte to a linear cumulative-rounding pass with a positive-frequency reserve for every remaining symbol.

| Corpus | Input bytes | Optimized heuristic bytes | zlib -9 | bz2 -9 | lzma -6 | Heuristic encode time |
|---|---:|---:|---:|---:|---:|---:|
| Repeated text | 11,264 | **73** | 99 | 132 | 156 | 4.11 s |
| Repeated source code | 11,392 | **133** | 140 | 176 | 184 | 4.21 s |
| Structured JSON | 9,009 | 1,738 | 2,004 | **1,698** | 1,808 | 3.18 s |
| Seeded random bytes | 4,096 | 4,207 | **4,107** | 4,582 | 4,156 | 1.18 s |
| Regime-switching bytes | 8,192 | 2,608 | **2,145** | 2,498 | 2,180 | 2.85 s |

Compared with the first smoke run, the heuristic encoder time fell by roughly 1.7–1.8× across these fixtures. Encoded sizes remained essentially unchanged (a few bytes either way). This confirms the quantizer optimization improved runtime without changing the high-level performance picture: strong results on these repeated fixtures, mixed or weaker results on JSON/random/regime-switching data, and still far slower than native standard-library codecs.

The focused CI workflow passed on this rerun, including the unit/round-trip suite, benchmark smoke run, and artifact upload. The synthetic corpus and evidence limits described above still apply.
