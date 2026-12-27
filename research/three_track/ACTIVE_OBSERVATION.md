# Active observation: genomic policy × navigable information

Status: first synthetic end-to-end experiment; not a general file agent.

## Question

Can a 100-byte learned genome choose which region to inspect, then stop once enough evidence has been found, rather than classify a fully materialized input?

## Environment

Each episode exposes four eight-lane region summaries (32 metadata bytes). A hidden, fixed relevance relation selects the target region. The genome ranks the four summaries. The observer then reads full 64-byte regions in rank order, stopping on a hit or after a two-region budget.

The relevance relation is deliberately transparent for scientific audit:
`3*f0 + 2*f1 - 2*f2 + f3`.
The remaining four lanes are nuisance features. A shifted evaluation changes two nuisance lanes but preserves the relevance relation. The target is not supplied as a label to the policy at inference time; it is revealed only by a simulated full-region read.

## Learned program

The 100-byte GTN1 artifact uses:
- 4-byte header;
- 32-byte strand beginning with `SCORE_CANDIDATES` (opcode `0x07`);
- 64-byte tensor locus, with one shared signed-int8 vector replicated across the four rows.

A deterministic pairwise perceptron learns the shared ranking vector from episodes. At inference, the ribosome applies that vector independently to each candidate summary and returns a deterministic ranking.

## Observation and evidence

`frontier_benchmarks/active_observation.py` implements:
- metadata scan accounting;
- policy-ranked, fixed-order, and seeded-random full-region reads;
- a configurable read budget;
- early stopping when the target is found;
- checkpoint-size accounting;
- append-only SHA-256 hash-chain receipts binding episode, region, hit result, content digest, and predecessor receipt.

The receipt is replayable and tamper-evident as a chain, but it is not signed and does not authenticate the source. The bridge now consumes the actual FileVisor source interface. CI checks out the FileVisor repository and instantiates its real RemoteHTTPSource against a deterministic in-memory HTTP transport, exercising HEAD discovery, ETag revision pinning, exact HTTP 206 ranges, and policy-ranked reads without relying on an external network. This validates the source API path, not a live remote host or production deployment.

## Initial result

The first holdout experiment uses 768 training episodes, eight deterministic training epochs, and 512 evaluation episodes per distribution, with a two-full-read budget. The CI report is the authoritative record for exact run metrics.

Expected comparison:
- learned genome policy;
- fixed region order;
- seeded random order.

Measure success rate, full reads, bytes read, checkpoint bytes, and receipt replay reproducibility. The metadata scan costs 32 bytes per episode; each full-region read costs 64 bytes. A checkpoint is accounted separately from the learned artifact.

### First measured outcome (512 held-out episodes per distribution)

With a two-full-read budget, the learned genome achieved 99.41% target discovery in both the base and nuisance-shifted synthetic distributions. Fixed order achieved 50.00%; seeded random order achieved 50.78%. Mean full-region reads were 1.107 for the learned policy, 1.740 for fixed order, and 1.756 for random. Mean total bytes read (32 metadata bytes plus 64 per full read) were 102.875, 143.375, and 144.375 respectively. Hash-chain receipt replay was reproducible for all three policies.

These numbers show that the learned ranking rule can exploit the disclosed synthetic relevance relation to order reads efficiently. The "shift" only perturbs two nuisance lanes; it is not a strong semantic or adversarial distribution shift. The high score is therefore a controlled proof of mechanism, not evidence of broad generalization. A harder test must vary the latent relation, query, source structure, and summary quality.

## Interpretation and limitations

A successful result demonstrates a learned *observation-order policy* under a controlled synthetic relevance rule. It does not demonstrate open-ended file understanding, semantic retrieval, multimodal perception, or a general autonomous agent. The summary encoder is supplied by the environment; the genome learns the ranking rule only. Training episodes and runtime are not included in the 100-byte model budget.

## Next falsification steps

1. Replace the fixed linear relevance function with multiple hidden task families and query-conditioned relevance.
2. Make summaries lossy and require active requests for additional features or byte ranges.
3. Introduce source revisions and stale-checkpoint rejection.
4. Compare learned observation policies with oracle, heuristic, random, and full-read baselines.
5. Transfer one genome across visual scene regions, audio time-frequency regions, and language/file segments without retraining.
6. Integrate actual FileVisor range evidence, Structural Vision typed observations, and VL-64 resource/transition receipts.
7. Report multiple training seeds, confidence intervals, confusion matrices, and complete resource accounting.

## Architectural hypothesis

The learned object may become a compact policy over *what evidence to acquire next*. FileVisor supplies addressable observations; Structural Vision supplies typed relations and realizations; VL-64 supplies deterministic, bounded execution. The genome can then learn trajectories through information, not just labels over completed inputs. This remains a hypothesis pending the falsification steps above.


## Real FileVisor protocol bridge

The experiment now includes frontier_benchmarks/filevisor_bridge.py. It consumes the actual FileVisor source contract (describe plus read_range) without copying FileVisor code or adding a mandatory dependency. It reads four compact metadata windows, ranks them with the learned genome, then reads full regions in policy order. It checks source identity and revision on every accepted range, requires a strong revision by default, enforces an adapter byte ceiling, and produces a digest-bound checkpoint and hash-chained evidence root.

Optional adapters delegate observed ranges to FileVisor's maintained Structural-Vision and VL-64 integrations. A caller-supplied match function remains responsible for task-specific interpretation. Tests use a FileVisor-compatible source double to exercise bounded reads, early stopping, and fail-closed revision drift. A live HTTPS/local FileVisor deployment has not yet been run in this PR.


## Reproducibility and cross-repository provenance

The validated integration run used these exact source revisions:
- Agent-Improv: `c0c5010e4d7eb79fc10a9f2a5f01f1d9470ecd06`
- FileVisor: `c5e5e9450c062f1b1fc88e3f2dbfc47b8395d916`
- Structural-Vision: `1be9afce35aa5fb5d8bb3beb3ea174b86d8c6836`
- VL-64: `10e5d91952c1fdfd0f55804511555e8dd1f847d3`
- Structural evidence dependency from In-Formation-Space: `7286dfac16316873ffdb42e0b3d8c71433158cc9`

The dedicated workflow passed 30 tests, including the actual FileVisor RemoteHTTPSource, Structural-Vision receipt adapter, and VL-64 partial-capture adapter. The complete Agent-Improv cold-start verification workflow was separately triggered on the same Agent-Improv commit and was still running at the time this note was written. The integration workflow is the validated result for this experiment; the cold-start workflow should not be represented as passed until its terminal result is observed.
