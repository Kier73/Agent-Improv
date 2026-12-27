# Multimodal observation bridge: interface and training contract

**Status:** design contract with a successful CPU trimodal representation-bridge smoke test. The CPU Gemma text encoder and deterministic VLD audio/vision transforms now execute together on raw synthetic PCM and RGB24 fixtures. The bridge is implemented in `scripts/run_trimodal_cpu_bridge.py` and `/.github/workflows/trimodal-cpu-bridge.yml`. Learned cross-modal alignment and target-conditioned neural training remain proposed work.

## 1. Purpose

Connect the existing components without pretending that a common vector width means a common learned semantic space.

The intended path is:

```text
raw text / image / audio / video / external tool result
                         |
                         v
             modality-specific observer
                         |
                         v
       provenance-bound TEMP observation packet
                         |
                         v
       modality representation + uncertainty
                         |
                         v
       aligned event / relation sequence
                         |
                         v
       causal decoder + retrieval memory
                         |
                         v
       Agent Improv plan / observe / act / verify
```

The observer reports what was measured. The representation encodes those observations. The decoder predicts continuations. The agent decides what to do. These roles must remain distinguishable in receipts and APIs.

## 2. Existing components and boundaries

| Component | Reusable capability | Boundary |
|---|---|---|
| EmbeddingGemma 2 text runner | Verified 24-layer, 768-dimensional bidirectional text embeddings on CPU; pinned tokenizer; sealed text-tower shard loading | Embedding encoder, not a causal decoder |
| VLD vision ribosome | Deterministic Q16.16 16-layer spatial transform; now run on 4×4 patches from a raw 32×32 RGB24 frame | Verified on a synthetic optical-grating fixture; not general learned image perception |
| VLD audio ribosome | Deterministic Q16.16 12-layer temporal transform; now run on eight 768-dimensional PCM windows | Verified on a synthetic Doppler-shift fixture; not general learned audio perception |
| TEMP causal byte Transformer | 256-symbol byte vocabulary, causal attention, bounded autoregressive generation, CPU training | Compact model trained from scratch; current corpus is repository text and exchange messages |
| TEMP packet bridge / VLO adapters | Typed, digest-bound audio/video observer packets and verified synthetic description targets | Current examples are synthetic observer tasks, not open-domain media |
| Agent Improv | Evidence retrieval, bounded decisions, refusal, action ledger and evaluation control | Must not let the agent rewrite its own promotion criteria or challenge labels |

A 768-dimensional vector is a shape contract, not evidence that two encoders inhabit the same semantic coordinate system.

## 3. First CPU bridge result

The GitHub Actions run `52037840389` completed successfully on CPU. It loaded 413 Gemma text-tower tensors from 30/30 seal-verified chunks (120,419,648 bytes), executed the text embedding forward pass in 77 ms after a 7.46-second weight decode, processed eight 768-dimensional audio frames in 60 ms, processed sixteen 768-dimensional vision patches in 276 ms, and fused the three 768-dimensional vectors in under 1 ms. The source WAV and RGB24 digests, modality feature digests and 128/256/512/768 MRL digests are preserved in the run artifact.

These timings are one synthetic smoke run, not throughput guarantees. Audio/vision are deterministic Q16.16 transforms and the fusion weights are fixed (text 1/2, vision 1/4, audio 1/4). No learned cross-modal alignment was trained.

## 4. Canonical observation envelope

Every modality adapter should emit a versioned envelope containing:

- `schema`, `episode_id`, `observation_id`, `modality`.
- `source_sha256`, source format, and source revision where applicable.
- `sequence_index`, timestamp or sample interval, and spatial coordinates where applicable.
- `feature_schema`, encoder/operator fingerprint, quantization and normalization metadata.
- `feature_sha256`, shape, dtype and payload reference.
- `evidence_status`, `uncertainty`, and the exact verification checks performed.
- `parent_observation_ids[]` for cross-modal or derived observations.

Identity-only fields (repository names, file names, source hashes and timestamps) belong in provenance, not in the predictive feature payload unless the task explicitly requires them. This prevents models from solving tasks through source identity leakage.

## 5. Representation adapters

### Text

Keep raw UTF-8 bytes as the causal decoder's current input format. Use the Gemma text encoder as an independent semantic representation and retrieval index. Do not concatenate its 768 floating-point values into a Q16.16 vector without an explicit calibrated conversion.

### Audio

Start with the Virtual Layer Observer's parameterized PCM cases. Convert bounded windows into deterministic frame features, preserve sample rate and frame boundaries, then pass the Q16.16 frames through the VLD audio ribosome. Record the exact feature extraction algorithm and its digest. Real-world audio requires a separate dataset and evaluation track.

### Images and video

Start with RGB24 frame sequences. Preserve frame order, source dimensions, patch coordinates and observation intervals. Build patch vectors through a versioned deterministic adapter, then use the VLD vision ribosome. A video is an ordered sequence of frame and transition observations, not an unordered bag of frame embeddings.

### Cross-modal alignment

Do not assume that text, audio and vision vectors are aligned because all have 768 dimensions. Establish correspondence with paired, independently generated examples. First compare untrained cosine similarity, then a simple linear/ridge projection, then a small contrastive or predictive adapter. Split by source seed and trajectory family; report recall@1, recall@k, calibration and worst-fold results. Keep ambiguous pairs unlabelled.

## 6. Causal training format

The current byte Transformer can consume only byte tokens. For the first multimodal experiments, serialize packets with a deterministic ASCII representation and fixed modality/task markers. Hex or another reversible encoding may be used for packed Q16.16 payloads until a reserved-token tokenizer is introduced.

A supervised example should be represented as:

```text
TASK=describe_observation
INPUT_PACKET=<canonical observation serialization>
TARGET_JSON=<verified target continuation>
```

The prompt is conditioning context, not a target. Compute loss only over target continuation bytes. Never train the model to predict source identifiers, hidden challenge labels, or audit-only fields.

Use multiple objectives as separate tasks:

1. **Next-event prediction:** predict the next verified event from prior observations.
2. **Target-conditioned description:** verbalize measured observer output.
3. **Cross-modal correspondence:** retrieve the paired event under explicit alignment.
4. **Masked feature reconstruction:** reconstruct only held-out measured features.
5. **Tool outcome prediction:** predict a bounded action's result before execution, then compare with the tool receipt.

Each task needs its own baseline and metrics. Do not collapse all objectives into one undifferentiated loss.

## 7. Leakage-safe evaluation

- Split by source seed, trajectory family and repository before generating examples.
- Keep train, validation and challenge source digests disjoint.
- Select architecture, checkpoint and hyperparameters on validation only.
- Evaluate the selected candidate on challenge once.
- Compare neural models with byte n-grams, sparse transition memory and deterministic Q16.16 baselines under the same data and compute budgets.
- Record model parameters, checkpoint digest, training time, peak memory, inference latency, loss, retrieval accuracy and task success.
- A candidate is not promoted solely because it beats a unigram baseline.

For synthetic data, vary the generating law and parameters between splits. Repeating one deterministic signal with different source IDs is not an independent challenge set.

## 8. Agent control and autonomy

Agent Improv should orchestrate bounded episodes:

1. Read an immutable observation bundle.
2. Retrieve relevant evidence and model/tool fingerprints.
3. Generate a bounded prediction or action proposal.
4. Request another observation when its expected value exceeds its cost.
5. Execute only allowlisted tools.
6. Compare predicted and observed outcomes.
7. Append an episode receipt with source, action, output and model digests.
8. Propose model or policy changes for independent evaluation.

The agent may author candidate code and operators, but must not alter permissions, promotion thresholds, challenge labels or its own approval gate. Repository changes and model releases remain separate from inference-time autonomy.

## 9. First target-conditioned description evaluation

Agent Improv's CPU VLO description run `52039435026` selected an order-7 byte n-gram candidate. Its validation bits-per-byte improved by 90.78% relative to the unigram baseline, and its challenge loss guard ratio was 0.1206. However, exact-match generation was 0.0 on both validation and challenge. The promotion decision was therefore `REJECTED`.

This is a second independent example of why predictive loss alone is insufficient. The VLO observer packets and statistical decoder can model local byte distributions, but the current candidate does not reliably produce the requested target continuation. It remains an experiment artifact, not a promoted language model.

The next decoder experiment must report target-only loss, exact-match or task accuracy, UTF-8/schema validity, repetition and held-out generalization. It should use more diverse paired examples and a stronger conditional architecture rather than simply increasing n-gram order.

## 10. Next implementation sequence

1. **Completed smoke:** raw PCM and RGB24 synthetic fixtures are converted into Q16.16 features and run through the VLD audio/vision operators; the Gemma text encoder and fixed fusion operator produce a joint representation with provenance receipts.
2. Add unit/property tests for adapter parity, edge cases, quantization error and repeated-run determinism.
3. Produce larger paired audio/video/text examples from disjoint parameter families and source trajectories.
4. Benchmark VLD modality outputs against the Gemma text embedding space without assuming alignment.
5. Train a small CPU alignment adapter and evaluate held-out retrieval.
6. Extend TEMP's causal trainer with target-only loss over serialized observation packets.
7. Connect the resulting model artifact to Agent Improv through a digest-verified adapter.
8. Run bounded agent episodes and measure prediction, observation selection, tool outcomes and refusal calibration.
9. Promote only after independent challenge evaluation and reproducible receipts.

The first success criterion is a CPU agent that receives a provenance-bound multimodal observation, predicts a later verified event or asks for another observation, and improves a held-out score over frozen statistical and deterministic baselines. It is not a claim of general multimodal intelligence.
