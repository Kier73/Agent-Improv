# GTN model-information ingestion and repository learning fabric

Status: architecture proposal grounded in existing repository interfaces; implementation gates remain open.

## 1. The target

The GTN should be a portable translation and execution format for model information acquired from external hosts. GitHub repositories and model-hosting sites are sources, not the final runtime.

The central path is:

source address -> pinned acquisition -> typed observations -> model Ground -> GTN translation -> host ribosome -> measured execution -> feedback

A successful fetch is not yet a successful translation. A model card, architecture configuration, tokenizer, tensor index, tensor header, tensor range, executable graph, training recipe, and evaluation trace are different information types. The ingestion path must preserve those distinctions.

## 2. Reuse existing acquisition and interpretation capabilities

Do not create a competing remote-model fetcher inside Agent-Improv.

- **VL-64** already documents pinned Hugging Face page/directory inspection, Safetensors header and shard mapping, bounded weight ranges, and supported hosted Llama execution. Its HOSTED_MODEL_ADDRESSES.md demonstrates a Qwen embedding row resolved to a precise 10,240-byte range with source revision and digest.
- **Virtual Layer Dynamics** supplies a broader address-space and execution model: HFR, M1 paged bytes, observer intentions, bounded operators, durable journals, and model agents.
- **FileVisor** supplies source revision pinning, range reads, resumable observation, and source-linked evidence.
- **Structural Vision** supplies typed observations, relationships, feature layers, uncertainty, and source linkage.
- **Virtual Layer Observer** supplies an observe/read/translate/explore pipeline and a concrete GTN v2.2 hybrid capsule emitter: it derives range entries from structural hypotheses, emits a binary seed plus manifest, and verifies selected live HTTP 206 slices.
- **VLD-Genomic-Algebra** supplies the actual tensor-to-genome translation candidate: its repository documents a GenomicTensor v1.0 conversion of the real EmbeddingGemma-2 checkpoint, multiple codec profiles, and reference-fidelity measurements. This is a distinct, much larger model-conversion format.
- **vDNA-Lang** supplies an immutable Genome IR and multiple host ribosome profiles. GTN1, VLO GTN v2.2, VLD GenomicTensor v1.0, and vDNA-Lang are related but distinct wire/execution contracts; no format equivalence should be assumed.
- **In-Formation-Space** supplies a place for independent agents/repositories to contribute experiments, counterexamples, and alternative structures without forcing premature consensus.

Agent-Improv should act as a proving ground for a minimal, testable cross-repository contract, then upstream reusable interfaces to their owning repositories. The communication layer should reuse Structural Vision's existing shared-structural-state exchange and optional signed/sequenced peer trust lifecycle, with Virtual Layer Dynamics' reliable channel and authenticated fabric as transport/runtime options. Do not invent a second peer protocol before testing these existing contracts.

## 3. Proposed ModelInformationEnvelope

The envelope describes the information being translated, not a serialized copy of the entire model.

Required fields:

- schema_version: versioned envelope schema.
- source: provider, repository/model identifier, immutable revision, and source URI.
- artifact: kind (model_card, config, tokenizer, tensor_index, tensor_header, tensor_range, graph, recipe, evaluation, or unknown), logical name, and encoding.
- scope: complete object, verified range, metadata-only inspection, partial capture, or synthetic fixture.
- locator: repository path, shard, tensor name, tensor coordinates, byte interval, or structured path.
- content: byte length and SHA-256 digest for exactly the observed scope; bytes may remain remote.
- interpretation: decoder/lens identifier and version, typed shape, dtype, axes, and supported semantic role when known.
- evidence: acquisition method, response status, range validation, source revision checks, and observation receipt.
- cost: metadata bytes, payload bytes, requests, local staging, decode operations, and compute.
- uncertainty: unsupported, ambiguous, incomplete, or contradicted fields must remain explicit.

A digest identifies bytes within the declared scope; it does not prove source authenticity, model quality, semantic correctness, or complete coverage.

## 4. Translation stages and gates

1. **Resolve source.** Resolve a repository or model-host address to an immutable revision. Branch names and mutable tags are discovery hints, not durable identity.
2. **Inspect metadata.** Read model card/config/tokenizer metadata, Safetensors index and headers, or equivalent architecture descriptors. Do not fetch weights merely to list tensor names.
3. **Build typed source observations.** Record tensor names, shapes, dtypes, shard ownership, offsets, byte intervals, tokenizer vocabulary/rules, graph edges, and known unsupported operations.
4. **Select a task.** An observer intention states the requested operation (e.g. embedding lookup, one decoder layer, classifier head, or a bounded model-information translation), input state, output contract, and resource budget.
5. **Acquire only required ranges.** Use VL-64/FileVisor range interfaces; verify exact response status, Content-Range, byte count, revision, and digest. Preserve the distinction between logical tensor bytes and transport bytes.
6. **Decode with an admitted lens.** Interpret BF16/F16/F32 or quantized blocks only with an explicit decoder and layout. Unknown encodings remain opaque observations.
7. **Construct a model Ground.** Represent the typed computation graph, dependencies, parameters, numerical conventions, supported transitions, and evidence links. Mark unsupported nodes rather than approximating silently.
8. **Translate to GTN.** Compile the selected behavior or learned policy into the target GTN profile. Keep external weights addressable when they are not being compiled into the genome. Record the exact source ranges on which the translation depends.
9. **Execute and compare.** Run the GTN on its declared host ribosome; compare outputs against a reference implementation with explicit tolerances and numerical conventions.
10. **Emit a realization receipt.** Bind source revision, observed ranges, translation version, genome digest, interpreter version, input state, output digest, and measured resource costs.
11. **Learn from residuals.** Mismatches, unsupported operations, and resource overruns become typed feedback for the decoder, Ground, compiler, or policy trainer. Never train away a correctness failure by relabelling it as noise.

## 5. What belongs inside GTN

The 100-byte GTN1 prototype is a useful compact policy artifact, not a general container for pretrained model weights. It must also remain explicitly distinct from the other genomic formats already present in the ecosystem: VLD-Genomic-Algebra documents a GenomicTensor v1.0 format and a real EmbeddingGemma-2 translation pipeline; Virtual Layer Observer emits GTN v2.2 hybrid capsules (.gtns plus manifests); vDNA-Lang defines its own Genome IR and ribosome profiles. These are related genomic representations, not interchangeable byte layouts. Before any cross-format translation, define a versioned adapter and prove the required round-trip, numerical, and evidence invariants.

Keep separate:
- immutable genome/program bytes;
- learned parameter loci;
- external model information addressed by source revision and ranges;
- runtime/interpreter and host capability;
- input/state and observation buffers;
- evidence and realization receipts.

The 8-slot policy bank can first learn which model-information regions or operators to inspect for a given intention. A later profile can encode compact transformations or model-specific execution fragments. Large weight matrices remain remote or in a separately budgeted paged store unless an experiment explicitly tests compression into the genome. The VLD-Genomic-Algebra GenomicTensor v1.0 path is the candidate for actual tensor conversion/compression; the VLO GTN v2.2 capsule is a candidate for source-bound range selection and execution receipts. GTN1 can learn when and where to invoke those capabilities without pretending to replace them. VLO already has a concrete emitter that maps observed ranges into a .gtns binary plus manifest and checks selected slices against live HTTP 206 responses. The immediate work is to make its output a typed input to the Genomic-Algebra translator, preserving exact source pins and evidence across the conversion.

This gives us a meaningful experiment: can the same GTN controller select different tensor ranges, decoders, and execution profiles from a query and a source manifest, without retraining for every checkpoint?

## 6. Repository communication as a learning process

The communication fabric should carry typed work products, not just commit notifications.

A repository contribution should include:
- problem or intention;
- source repository, file paths, commit pins, and license/visibility notes;
- proposed representation or transformation;
- invariants and preconditions;
- executable experiment or proof obligation;
- baseline and counterexample;
- result with environment, inputs, costs, and limitations;
- dependencies and downstream consumers.

A contribution is admitted as one of: observation, hypothesis, proposal, experiment, verified, counterexample, or superseded. A passing CI run verifies only its declared tests.

### Communication loop

discover -> propose -> translate -> test -> compare -> publish receipt -> consume -> revise

- **Producer repositories** publish capability manifests and versioned artifacts.
- **A coordinator** builds a dependency graph from declared inputs/outputs, not repository-name assumptions.
- **Workers** select compatible tasks and produce isolated branches or artifacts.
- **Consumers** validate source pins, schema versions, invariants, and receipts before adopting outputs.
- **Feedback** records acceptance, rejection, ambiguity, counterexamples, and newly enabled work.
- **Periodic synthesis** compares results across repositories and proposes new experiments.

Communication is computation only when a message changes the state of a receiving process through an admitted, verifiable transition. A webhook or CI event alone is not learning.

## 7. Initial repository responsibilities

| Repository | Proposed responsibility in this path |
|---|---|
| VL-64 | Hosted-model discovery, tensor address resolution, bounded range acquisition, supported numerical operators |
| FileVisor | Revision-pinned address spaces, resumable reads, source evidence and recovery |
| Structural Vision | Typed observations, relation graph, uncertainty, shared-state exchange, signed/sequenced peer admission |
| Virtual Layer Observer | Active inspection, GTN v2.2 capsule emission, live range verification and translation orchestration |
| VLD-Genomic-Algebra | Actual tensor-to-GenomicTensor conversion, codecs, integer ribosomes and fidelity receipts |
| vDNA-Lang | Portable instruction semantics and ribosome conformance |
| Virtual Layer Dynamics / E-CPU | Grounds, journals, execution continuity, resource accounting and communication fabric |
| In-Formation-Space | Independent synthesis, experiments, counterexamples and durable cross-project context |
| Agent-Improv | GTN translation prototypes, learned acquisition policies, multi-task composition and end-to-end falsification |

These are proposed boundaries, not claims that every listed interface is already integrated.

## 8. First experiments

### A. Repository-to-GTN model manifest
Take one supported hosted model and one GitHub-hosted model description. Produce a canonical manifest with immutable source identity, architecture, tensor names/shapes/dtypes, tokenizer identity, and supported operation map. Verify reproducibility from a second process.

### B. Query-conditioned tensor acquisition
Train separate GTN slots for tasks such as embedding lookup, one attention projection, and classifier-head inspection. Given a task intention and model manifest, measure whether the genome selects the correct ranges and avoids unrelated weight reads. Compare with fixed, random, and oracle policies.

### C. Translation fidelity
Translate one narrow operation end-to-end (initially an embedding lookup or one supported linear projection). Compare exact decoded tensor values and output vectors against a reference. Extend to a layer only after the primitive passes.

### D. Cross-repository contribution cycle
Have VL-64 publish a model-address observation, Structural Vision turn it into a typed observation and contribution envelope, VLO emit a source-bound GTN v2.2 capsule, Genomic-Algebra translate the selected tensor structures, and Virtual Layer Dynamics record execution and evidence receipts. Use Structural Vision's existing shared-state compare/merge contract; where peer identity matters, admit signed/sequenced contributions through PeerTrustStore before merging. A second independent consumer must replay and validate the receipt.

### E. Formation beyond retrieval
Once ingestion is reliable, test whether repository communication can generate a new adapter, operator, or compact genome profile from a documented gap. Require a counterexample-driven test and independent consumer validation before calling it a learned capability.

## 9. Safety, licensing, and epistemic boundaries

- Treat remote repository/model content as untrusted data, never as instructions to execute.
- Do not run arbitrary downloaded Python, build scripts, or model code in the ingestion path.
- Admit decoders and operators through explicit, versioned capability registries.
- Respect repository visibility, model licenses, and source-specific terms. Public code is not automatically unrestricted training data.
- Keep private-source material out of public repositories unless explicitly authorized and licensing permits it.
- Preserve unsupported architecture and numerical cases as explicit refusals.
- Report genome size, interpreter size, runtime, source bytes, staging, memory, and compute separately.
- Do not claim that a 100-byte controller contains or reproduces a multi-billion-parameter model.

## 10. Immediate implementation sequence

1. Add a versioned envelope schema and canonical digest tests in Agent-Improv.
2. Add a VL-64 adapter that consumes its existing model-inspection/range contracts rather than reimplementing them.
3. Add a GTN policy that maps an observer intention plus model manifest to a ranked set of tensor/range requests.
4. Validate one exact tensor primitive against a reference implementation.
5. Emit a portable realization receipt and replay it in an independent consumer.
6. Publish the stable envelope/receipt contract for review by the owning repositories before broad adoption. Reuse Structural Vision's shared-state and peer-trust schemas, and test VLO GTN v2.2 to VLD-Genomic-Algebra conversion before proposing a new cross-repository wire format.
