# Agent Improv — Conceptual Framing and Theory Index

This document indexes the conceptual and mathematical framing documents for `Agent Improv` outside `README.md`.

## Conceptual Essays and Programme Notes

- [../Affordance.md](../Affordance.md) and [AFFORDANCE_DRIVEN_PROCEDURAL_COMPUTATION.md](AFFORDANCE_DRIVEN_PROCEDURAL_COMPUTATION.md) — Affordance-driven procedural computation framing.
- [../Compression via Heuristic Intelligence.md](../Compression%20via%20Heuristic%20Intelligence.md) and [COMPRESSION_HEURISTICS_AUDIT.md](COMPRESSION_HEURISTICS_AUDIT.md) — Compression heuristics and audit methodology.
- [../Computational Causal Renormalization.md](../Computational%20Causal%20Renormalization.md) — Causal renormalization framing for continual delta merging and spectral control.
- [../Vision and Motion from code exploration.md](../Vision%20and%20Motion%20from%20code%20exploration.md) and [MULTIMODAL_OBSERVATION_BRIDGE.md](MULTIMODAL_OBSERVATION_BRIDGE.md) — Multimodal observation framing.
- [CONNECTED_PROGRAMME.md](CONNECTED_PROGRAMME.md) — Cross-repository programme context.
- [MODEL_INGESTION_CONTRACT.md](MODEL_INGESTION_CONTRACT.md), [REPO_SEMANTIC_MEMORY.md](REPO_SEMANTIC_MEMORY.md), and [VLD_GTN_HANDOFF.md](VLD_GTN_HANDOFF.md) — Data ingestion, semantic memory, and GTN handoff contracts.

## Hierarchical GTN Tensor Acquisition Design

GTN1's `SCORE_CANDIDATES` instruction compares four candidates. The active tensor selector composes that primitive as a tournament: each group contributes its learned winner to the next level until one tensor remains. The genome stays 100 bytes regardless of manifest size, and the receipt records each group, ranked order, and winner. The tournament extends usability to larger manifests without changing the four-way primitive itself.
