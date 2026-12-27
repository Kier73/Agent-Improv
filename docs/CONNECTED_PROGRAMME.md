# Connected programme integration

Agent Improv is the agent adaptation, experiment design and model-improvement laboratory in the Kier73 repository network.

## Verified starting assets

The existing repository contains 19 documented research modules and 268 tracked paths at the integration baseline. Its work includes compact GTN model shards, analytical and learned delta operators, continual specialization, model-space merging, specialist routing, retrieval, epistemic refusal, inverse evaluation and certified combinatorial experiments.

The README and experiment receipts are repository claims and reproducible research artefacts; they are not, by themselves, independent proof of general-purpose capability. The CI workflow therefore begins by cold-starting the existing inverse-evaluation suite with its actual sibling-repository dependencies.

## Responsibilities

- Agent Improv: propose and compare agent policies, model adaptations, tool-use strategies and self-improvement experiments.
- TEMP: own shared typed multimodal packets, CPU byte-language-model training, corpus gates and model checkpoint semantics.
- Virtual Layer Observer: produce observed audio/video transition packets and native parity evidence.
- Structural Vision and related perception projects: contribute image and structural feature adapters.
- In-Formation-Space: distribute bounded repository observations, preserve exchange history and publish content-addressed model checkpoints.
- The Virtual Layer and I_Star: provide pinned native computation and algebraic reference assets needed by certified inverse-evaluation tests.

## Integration contract

Cross-repository artefacts should be consumed by immutable commit or release digest. A consumer must record the source repository, source commit, schema version, source digest, evidence state and evaluator version.

Agent Improv may emit experiment proposals and candidate adaptations. It must not self-approve a candidate. Promotion requires independent evaluation on held-out and challenge sets, regression checks, reproducible receipts and resource-budget compliance.

The repository-exchange workflow reads source files statically; it does not execute Agent Improv code. The Agent Improv CI workflow separately executes its own verification suite in a bounded GitHub-hosted runner with read-only repository permissions.

## GPU-independent improvement path

The preferred baseline is deterministic CPU execution. Candidate mechanisms include byte and n-gram models, sparse operators, analytical delta composition, low-rank updates, quantized integer features, reversible state transitions, event-driven computation and specialist routing. A GPU may accelerate a validated operation, but it is never a required dependency for the experiment protocol.


## First executable TEMP-to-Agent-Improv bridge

The `agent_improv.packet_bridge` adapter consumes TEMP's pinned `ModalityPacket` type and creates a deterministic retrieval/planning context. It preserves the packet fingerprint, raw-source SHA-256, modality, sequence index, evidence state and query digest.

The `agent_improv.cpu_language_adapter` loads a TEMP byte n-gram model only when both the model-file SHA-256 and model fingerprint match the registry manifest. It can generate a bounded continuation conditioned on the packet context. The output is explicitly marked `unverified_language_continuation_candidate`; it is not treated as a factual answer or verified modality interpretation.

Agent Improv CI now checks out the exact TEMP packet/model contract commit and downloads the content-addressed exchange model release. It verifies the release asset against its registry file digest, runs the packet bridge tests and exercises the published model against a synthetic audio packet. This is the first executable link from the multimodal packet contract through a released CPU language model into Agent Improv.

The bridge is intentionally a baseline. The released byte n-gram model was trained on repository text and lexical exchange messages, not on multimodal semantic labels. Real multimodal prediction requires packet-aware training examples, independently aligned cross-modal targets and held-out evaluation.


## Certified VLO-to-training examples

The `agent_improv.vlo_packet_adapter` module converts the Virtual Layer Observer's synthetic PCM audio and RGB24 video pipeline results into TEMP `TrainingExample` records.

The input packet contains only pre-transition observations: audio sample rate and pre-shift harmonic modes, or video dimensions and pre-shift spatial/temporal law. The known transition sample/frame is kept exclusively in the separate verified target. This prevents the training input from leaking the answer the model is meant to predict.

The adapter rejects examples unless the source file SHA-256 matches the observer receipt, transition detection matches ground truth, native C11 parity has zero LSB drift, and post-relift sheaf consistency is resolved. The video path additionally requires a defect-free spatial K3 guard.

Agent Improv CI checks out the exact VLO and TEMP commits and runs both complete synthetic observer pipelines before testing the resulting training examples. These are certified synthetic transition-prediction examples; they are not open-domain speech recognition or real-world video understanding.


## Provenance versus predictive input

TEMP now exposes two distinct serializations. The full packet token stream and canonical fingerprint retain packet ID, source SHA-256 and timestamp for audit/replay. The predictive model view retains modality, sequence, evidence, features and relations but excludes those identity-only fields.

Agent Improv's packet bridge uses the predictive view; its episode/continuation receipt still binds the full packet fingerprint and raw-source digest. The CPU adapter also prefixes the task and `TARGET_JSON=` boundary exactly as TEMP's supervised `TrainingExample` serializer does. This keeps training and inference prompts aligned while reducing source-identifier memorization and leakage.
