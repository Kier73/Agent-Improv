# 25-peer semantic memory

## Purpose

Agent Improv can now build a CPU semantic index over the latest complete In-Formation-Space source-observation epoch. This is an external evidence memory for the connected repository system, not a trained language generator and not a claim that repository descriptions are ground truth.

## Data path

1. In-Formation-Space publishes an hourly exchange epoch with one profile per connected repository.
2. Profiles contain typed source observations: operation signatures and docstrings, invariant/assertion expressions, interfaces, test evidence, workflow dependencies and schema identifiers. If a peer has no typed source artifacts in the selected epoch, its bounded README excerpt is retained as a lower-confidence `readme_excerpt_only` document with the observed README digest.
3. The semantic-index workflow selects the latest epoch containing both `observations.json` and `exchanges.json`.
4. Agent Improv converts each typed record into a compact text document. Repository and source-path identities remain in metadata; the embedding text contains the observed operation, invariant, interface, test or schema description.
5. The sealed EmbeddingGemma 2 text tower embeds documents on CPU. The tokenizer revision and SHA-256 are pinned, and every loaded model shard must pass seal verification.
6. A little-endian float32 matrix and manifest are written as a content-addressed workflow artifact.

The current source set contains at least 25 peer profiles. The index builder requires at least 25 unique peer profiles and one document per peer. A peer with no typed source artifacts may contribute only its source-linked README excerpt; this fallback is explicitly labeled and must not be treated as runtime evidence. The peer set may grow beyond 25.

## Build

The GitHub Actions workflow is:

`.github/workflows/repo-semantic-memory-cpu.yml`

It creates an artifact containing:
- `manifest.json`: document metadata, source observation digest, exact ledger and Agent Improv commits, model/tokenizer provenance, and vector-file digest;
- `vectors.f32le`: L2-normalized 768-dimensional embeddings;
- `build-receipt.json`: execution and verification receipt.

The index is rebuilt from the latest complete epoch; it is not silently appended to. Each artifact therefore represents a reproducible snapshot.

## Query

After building or downloading an index artifact, set:
- `REPO_SEMANTIC_INDEX_DIR` to the directory containing the manifest and vectors;
- `AGENT_IMPROV_TOKENIZER_PATH` to the pinned tokenizer file;
- `AGENT_IMPROV_COMMIT` to the Agent Improv commit used to build the index, when exact model-code provenance is required.

Then run:

```bash
python scripts/query_repo_semantic_index.py \
  --query "Find operations that enforce invariants and verify reversible state transitions." \
  --index-dir "$REPO_SEMANTIC_INDEX_DIR" \
  --top-k 5
```

The query path verifies the vector digest, manifest against the build receipt, dimensions, normalization, tokenizer digest and model-shard receipt before returning cosine-ranked evidence records.

Python callers can load the index with `RepoSemanticMemory.load(path)` and call `search(query_embedding, top_k=5)` after encoding the query with the same EmbeddingGemma 2 text tower.

## Boundaries and next steps

- The index is text-semantic retrieval over static source observations; it does not index raw code execution traces or prove runtime behavior.
- EmbeddingGemma 2 is a bidirectional text encoder, not an autoregressive decoder.
- The current index is not a learned audio/vision embedding space. VLD's Q16.16 audio/vision transforms remain separate until cross-modal alignment is trained and evaluated.
- Similarity is a ranking signal, not a truth score. Agent Improv should retain source paths, digests and test evidence when using retrieved records.
- Next: add retrieval benchmarks with repository-disjoint query sets, integrate evidence retrieval into bounded agent episodes, and learn audio/vision-to-text alignment using paired observations.
