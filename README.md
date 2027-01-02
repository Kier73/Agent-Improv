# Agent Improv

Agent Improv hosts experimental R&D modules for zero-float inverse evaluation, sharded `.gtn2c`/`.gtn2d` delta composition, continual teacher-free model adaptation, and LRAT proof certification. Modules emit cold-start SHA-256 receipts and sealed capability envelopes.

## Ecosystem Role

- **Consumes:** `VLD Genomic-Algebra` (`vld.gtn.delta-patch-repair`), `FileVisor-main` (HTTP 206 ranges), `The Virtual Layer` (`vl-core`/`vl-wasm`), and `Virtual Layer Observer`.
- **Produces:** Sealed `GTNP1` polyploid patches, zero-float `vl.inverse-eval.v1` receipts, and 2 capability manifests (`agent-improv.gtn.teacher-free-self-improve`, `agent-improv.gtn.polyploid-zero-forgetting`).
- **Used by:** `VL-E` capability conformance graph and continual-adaptation R&D pipelines feeding `VLD Genomic-Algebra` and `The Virtual Layer`.

## Run and Verify

- **Runtime:** Python >=3.11 and `numpy` (optional `torch`, `safetensors`, `tokenizers`, `vl-core`/`vl-wasm` for specific modules).

```sh
python -m pytest tests/test_teacher_free_gtn_polyploid.py -q
python tests/verify_inverse_eval.py
```

Observed results on cold local runs: `6 passed` (`test_teacher_free_gtn_polyploid.py`); `verify_inverse_eval.py` returns `"all_suites_passed": true`, `"contains_float": false`, and `0` AST float violations.

## Layout

- `teacher_free_gtn/`, `sharded_gtn_v2/`, `core_space_delta_merging/`, `gtn_epistemic_engine/`: Sharded `.gtn2c`/`.gtn2d`/`GTNP1` compression, continual merging, and retrieval experiments.
- `inverse_eval/`, `tensor_cubing_lrat/`, `hypergraph_tensor_cnc/`, `ctds_cegar_lrat/`, `certified_ramsey_r36/`: Algebraic inversion, cube-and-conquer, and 3-way LRAT certification modules.
- `agent_improv/`, `compression_heuristics/`, `affordance_computation/`: Repository semantic memory, adaptive codecs, and affordance prototypes.
- `capabilities/`, `tests/`, `schemas/`, `scripts/`: Capability manifests, verification suites, and build scripts.
- `docs/`: [THEORY.md](docs/THEORY.md) (conceptual essays index) and [STATUS.md](docs/STATUS.md) (Modules 1–20 scoped benchmark chronicles).

## Boundaries

- This repository is an experimental R&D workshop; each module's metrics in [docs/STATUS.md](docs/STATUS.md) apply only to its named checkpoint, held-out split, and cold-start script.
- Cross-base `.gtn2d` delta composition fails closed on base-Merkle mismatch.
- Modules referencing `embeddinggemma-2` BF16 checkpoints or local `.gtn2c` shards require those external artifacts to reproduce full training/evaluation runs.
