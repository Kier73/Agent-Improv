# Multimodal autonomous model: integration and build roadmap

Status: architecture and integration plan, 2026-12-26.

This document separates capabilities already present in the connected repositories from capabilities that still need to be built and independently measured. The objective is a multimodal, tool-using, continually improvable model whose learning and operation can progress on CPU-only infrastructure, with accelerators as optional capacity.

## 1. Current assets and honest boundaries

### Existing, reusable assets

- **Agent Improv:** compact sealed GTN2C model shards; append-only GTN2D adaptations; teacher-free self-improvement; multi-domain continual adaptation; analytical operator authoring; core-space delta merging; specialist routing experiments; a zero-BF16 epistemic retrieval engine; two-pass refusal and hash-chained decision ledgers; exact inverse evaluation.
- **TEMP:** deterministic CPU byte n-gram model training; train/validation/challenge partitions; promotion guards; content-addressed checkpoint design; typed provenance-bound multimodal observation packets; explicit Q16.16 quantization.
- **Virtual Layer Observer:** synthetic PCM audio and RGB24 video generators; exact transition detection; sparse probing; sheaf consistency checks; native C11/Verilog twins and parity receipts.
- **Structural Vision / V.I.P / S.A.V.C.E / vDNA-Lang / VLD-Genomic-Algebra / I_Star:** candidate perception, active observation, feature and compositional structures to be connected through explicit adapters.
- **In-Formation-Space:** 24-peer read-only repository observation and directed exchange, hourly immutable exchange epochs, CPU model training and planned durable model registry.

### What is not yet established

1. A general real-world image/audio/video encoder is not established by synthetic Signal8 audio/video experiments.
2. The current Agent Improv Gemma runner is a bidirectional text encoder/retrieval stack, not a causal text generator. It does not by itself provide autoregressive language generation.
3. The runner refers to a local Windows model directory and a tokenizer file not currently tracked in this repository. Its model assets are therefore not yet a portable cold-start Actions runtime.
4. TEMP's byte n-gram model is a useful generative baseline, not a neural-scale language model.
5. A shared packet schema is not yet equivalent to learned cross-modal alignment.
6. The present CPU CI validates bounded algorithms and contracts; it does not prove that a large neural model can be trained economically on GitHub-hosted runners.

These are build targets, not reasons to abandon the direction.

## 2. Proposed system layers

```text
External files / streams / tools
            |
            v
  Modality-specific observers
  text | image | audio | video | structure | action
            |
            v
  Typed observation packets (TEMP schema)
  source digest | time | features | relations | uncertainty | evidence
            |
            v
  Shared temporal / relational sequence
  event tokens | state transitions | cross-modal links
            |
            v
  CPU-first predictive core
  byte model | sparse context memory | structured transition model
  optional quantized neural encoder / low-rank adapters
            |
            v
  Agent Improv epistemic controller
  retrieve | predict | plan | request observation | refuse | verify
            |
            v
  Bounded tool broker and external interaction
            |
            v
  Append-only episode ledger and evaluation
            |
            +----> candidate model / policy / operator
                         |
                         v
               isolated challenge evaluation
                         |
                         v
                  guarded promotion
```

The key separation is between observation, representation, prediction, decision, action and evidence. A prediction is never silently promoted to an observation.

## 3. Canonical episode contract

Every agent episode should be serializable and replayable. The initial contract should contain:

- `episode_schema`: explicit version.
- `episode_id`: stable identifier.
- `observations[]`: TEMP modality packets or references to immutable packet files.
- `context_refs[]`: model, adapter, tool and policy fingerprints.
- `goal`: a bounded task description with a measurable success predicate.
- `budget`: maximum tool calls, steps, bytes read/written, CPU time and memory.
- `actions[]`: proposed and executed actions kept distinct.
- `tool_receipts[]`: exact input/output digests, exit status and duration.
- `predictions[]`: predicted outcomes, confidence and evidence basis.
- `outcome`: observed result, evaluator result and unresolved discrepancies.
- `lineage`: parent episode, source commit, dataset split and model fingerprints.

The packet's source digest must bind raw media or external data; packet fingerprints bind the structured observation; episode fingerprints bind the complete ordered trajectory.

## 4. Learning objectives

Use multiple objectives rather than treating every task as next-token prediction.

### A. Causal event prediction

Predict the next typed event or state transition from the preceding packet sequence. This is the first objective for the CPU byte model and a later causal neural decoder.

### B. Masked feature reconstruction

Hide selected observed features and reconstruct them from the remaining context. Score only against held-out observed/verified features.

### C. Cross-modal correspondence

Given an audio event, retrieve or predict the corresponding video/structural event, and vice versa. Use only examples with explicit time alignment or independently verified correspondence.

### D. Temporal law induction

Infer compact transition rules from observed sequences, then test them on later, disjoint trajectories. Virtual Layer Observer's Signal8 cases are the initial exact synthetic benchmark.

### E. Tool outcome prediction

Predict the result of a proposed read-only tool action before execution. Compare prediction with the resulting receipt; use discrepancy to improve the planner.

### F. Epistemic calibration

Estimate whether evidence is sufficient, whether another observation is worth its cost, and when to refuse or escalate. Reuse Agent Improv's two-pass controller as a baseline, but evaluate on disjoint domains and report worst-fold behaviour.

## 5. CPU-first model formation

Use a staged ladder, each stage producing a usable model and a measurable upper bound for the next.

1. **Byte n-gram baseline:** retain TEMP's deterministic integer-count model, and add packet-aware typed markers and separate corpora per task.
2. **Sparse transition memory:** learn event-to-event and relation-to-relation counts, with decay or bounded replacement for continual streams.
3. **Structured predictive model:** model packet fields and relations as finite-state transitions; exploit exact algebraic and reversible operators where the transition law permits.
4. **Low-rank adaptation:** reuse Agent Improv's sealed GTN2C base and GTN2D deltas where the exact tokenizer, model provenance and portable inference assets are available.
5. **Quantized neural adapter:** train small rank-limited or block-sparse adapters, initially on CPU, with integer/Q-format feature boundaries and explicit quantization error.
6. **Causal decoder:** a separate causal generation component is required. Do not relabel the current bidirectional embedding encoder as a decoder.
7. **Hybrid controller:** let the causal core generate candidate continuations, the epistemic engine retrieve supporting evidence, and the planner choose whether to answer, observe, act or refuse.

### Compute substitution experiments

When a GPU is unavailable, compare (do not assume superiority of) these alternatives:

- Variable-order byte n-grams and context tries.
- Sparse transition matrices and event-indexed maps.
- Incremental sufficient statistics and reservoir sampling.
- Fixed-point / integer arithmetic at representation boundaries.
- Low-rank delta composition and analytical operators.
- Block-coordinate and alternating minimization for small adapters.
- Evolutionary search over compact policies, prompts and operator parameters.
- Reversible program transformations and exact state-space jumps.
- Retrieval-augmented inference with cached representations.

Every alternative must be compared with a baseline on the same data split, compute budget and evaluation metric. Report wall time, peak memory, model bytes, training examples, inference latency and quality. A fast exact algorithm for a narrow synthetic task is not automatically a substitute for general neural learning.

## 6. Multimodal adapter progression

### Audio

Start with Virtual Layer Observer's exact integer PCM Signal8 observer. Export a TEMP packet with source SHA-256, sample rate, sample/frame interval, detected transition, lifted modes, parity result and evidence status. Then add real audio only through a separately versioned encoder and labeled/verified evaluation set.

### Video and images

Start with the RGB24 observer and Structural Vision's spatial/structural outputs. Preserve patch coordinates, frame index, temporal interval, feature extraction method and source digest. Do not equate a synthetic optical grating with open-domain image understanding.

### Text

Use byte-level input first. Integrate the Agent Improv Gemma encoder only after its tokenizer and complete model assets have a portable, content-addressed acquisition path. Keep embedding retrieval and causal generation as separate model interfaces.

### Cross-modal alignment

Build aligned event sequences from known synthetic correspondences first. Use contrastive or predictive alignment only when positive/negative pair construction is independently justified. Keep ambiguous associations as candidate relations, not labels.

## 7. Agent Improv's role

Agent Improv should own the experimental loop around model and policy improvement:

1. Read an immutable task/observation bundle.
2. Retrieve relevant evidence with the existing epistemic engine when its assets are available.
3. Generate bounded candidate plans or compact adaptation proposals.
4. Execute only allowlisted read-only tools in the first release.
5. Compare predicted and observed outcomes.
6. Produce a replayable episode receipt.
7. Evaluate candidate policy/model changes on held-out and challenge suites.
8. Promote only through an independent CI gate.

The agent may propose changes to its own tools or code, but it cannot grant itself permissions, alter evaluation labels, change promotion thresholds or approve its own candidate.

## 8. GitHub Actions topology

- **Per-repository CI:** syntax, unit tests, contract compatibility, native parity and local benchmark smoke tests.
- **Hourly In-Formation-Space exchange:** static bounded peer observation; no execution of remote peer code.
- **Training job:** download one immutable exchange epoch, construct leakage-safe corpora, train CPU baselines and write a receipt.
- **Challenge job:** score the candidate on held-out repositories and modality suites not used in fitting.
- **Agent Improv experiment job:** run a fixed set of agent episodes against a frozen tool sandbox and baseline policy.
- **Promotion job:** require all gates; publish immutable model files and manifest with trainer commit, source epoch digest, model fingerprint and evaluation receipt.

Use GitHub-hosted runners for bounded CPU jobs. If future neural training exceeds practical runner limits, use an explicitly configured self-hosted runner or external compute provider; keep the same input/output contracts and provenance rules. Do not make Actions appear to have GPU capacity it does not possess.

## 9. Evaluation and promotion gates

Minimum reporting per candidate:

- Training/validation/challenge dataset digests and disjointness proof.
- Byte-level bits-per-byte or task-appropriate predictive loss.
- Cross-modal retrieval / correspondence accuracy with exact split provenance.
- Temporal transition accuracy and prediction horizon.
- Tool success, recovery and unintended-action rate.
- Calibration, refusal precision/recall and worst-fold metrics.
- Model size, adapter size, CPU time, peak memory and inference latency.
- Deterministic replay status and receipt verification.

Reject a candidate if it improves training or validation while materially regressing challenge performance, leaks challenge data, loses provenance, exceeds its budget, or cannot reproduce its receipt.

## 10. Immediate implementation order

1. Keep the TEMP typed packet contract and VLO parameterized synthetic observer as merged, tested interfaces.
2. Connect Agent Improv as the 24th exchange peer, initially challenge-only.
3. Keep the trainer pinned to the 24-peer TEMP commit and verify one full hourly exchange/training/promotion run.
4. Extend Agent Improv CI to compile all tracked Python modules and add integrity checks for the committed GTN2C/GTN2D assets.
5. Make the Gemma tokenizer and source model provenance portable; until then, mark the Gemma runtime as locally provisioned rather than Actions-reproducible.
6. Add a packet-to-episode adapter and deterministic CPU agent baseline.
7. Train a packet-aware causal byte model on observed/verified examples, with a strict separate challenge corpus.
8. Add cross-modal event prediction and then a small causal neural decoder/adapter experiment.
9. Compare CPU alternatives and optional accelerators under identical evaluation budgets.
10. Promote only models that pass independent challenge, calibration and provenance gates.

## 11. First milestone definition

The first meaningful end-to-end milestone is not a claim of general intelligence. It is a reproducible CPU agent that:

- receives a text/audio/video/structure observation packet;
- predicts a subsequent event or requests another bounded observation;
- explains which verified features support its prediction;
- refuses when evidence is insufficient;
- records every action and outcome in a verifiable episode ledger;
- improves a held-out predictive or tool-use score over its frozen baseline;
- can be replayed from immutable inputs and model fingerprints.

That milestone would connect the existing repositories into a genuine learning-and-action loop while leaving the larger generative multimodal model as an explicit next stage.
