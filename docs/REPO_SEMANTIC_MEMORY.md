# 28-peer semantic memory

## Purpose

Agent Improv builds a CPU semantic index over the versioned In-Formation-Space exchange epoch. It is an evidence-retrieval layer for the connected repository system, not a trained language generator and not a claim that repository descriptions or lexical overlaps are ground truth.

The index now consumes both:
- typed, source-linked repository observations; and
- directed cross-repository exchange messages and their structural, contract and capability-handoff candidates.

The two evidence families remain explicitly distinguished in every indexed record.

## Exchange contract and integrity

The builder accepts only the current `kier73.repository-exchange/0.3` epoch with exactly **28 observed public peers** and **756 directed messages**. It rejects stale 25-peer epochs, duplicate or missing directed pairs, role mismatches, unavailable peers, and mismatched source/recipient observation references.

Before indexing, it recomputes and verifies:
- exchange-summary digest;
- each observation digest;
- each source-artifact bundle and artifact digest;
- structural-profile and typed-claim digests;
- every directed exchange digest.

It also reconciles the summary's source-artifact, operation, interface, invariant, test, schema, workflow-pin, typed-claim and candidate counts against the underlying records.

The four external research/capability peers retain their distinct roles and upstream identities:

| Peer | Role | Upstream |
|---|---|---|
| `Kier73/math` | Mathematical research corpus | `openai/math` |
| `Kier73/formal-math` | Formalized mathematics | `anthropics/formal-math` |
| `Kier73/formal-papers` | Formalized papers and shared library | `google-deepmind/formal-papers` |
| `Kier73/rea` | Software reverse-engineering capability | `morluto/rea` |

Fork status and SPDX license identifiers are preserved. This index sees bounded repository observations and source-artifact summaries; it does **not** ingest full manuscript PDFs or raw Lean proof bodies, and it does not execute REA's local analysis tools. VL-MATH's formalization intake and the future host-side REA adapter remain separate evidence paths.

## Indexed document classes

1. **source_observation** — static operations, invariants, interfaces, tests, workflow pins and schema identifiers derived from source artifacts.
2. **readme_claim** — bounded README fallback when no typed source artifact is available; explicitly marked textual and unverified.
3. **lexical_candidate** — one directed exchange message, marked `lexical_candidate_only`.
4. **structural_candidate** — candidate relations between source claims; not proof of semantic equivalence.
5. **contract_candidate** — candidate interface, workflow or schema relationships; not a compatibility guarantee.
6. **capability_handoff_candidate** — possible capability transfer; does not grant execution authority or certify compatibility.

One observed epoch contained 278 source artifacts, 2,081 operations, 455 invariants, 200 interfaces, 302 test-evidence records, 106 schema contracts, 38 workflow pins, 554 typed claims, 474 lexical candidates, 1,245 structural candidates, 177 contract candidates and 5 capability handoffs. These are snapshot counts, not permanent constants.

## Build

The GitHub Actions workflow is:

`.github/workflows/repo-semantic-memory-cpu.yml`

It selects the latest complete exchange epoch, checks the schema and top-level counts, then the builder performs full digest and relation validation. The CPU EmbeddingGemma 2 text tower embeds the resulting documents. The workflow is scheduled hourly after the In-Formation-Space exchange pulse.

The artifact contains:
- `manifest.json`: schema `agent-improv.repo-semantic-index.v2`, typed records, source roles, upstream/license/fork provenance, exchange summary digest, summary/observation/exchange file hashes, source and candidate counts, model/tokenizer provenance and vector digest;
- `vectors.f32le`: L2-normalized 768-dimensional embeddings;
- `build-receipt.json`: schema `agent-improv.repo-semantic-index-build.v2`, execution details and a copy of the exact source receipt, including the capability-receipt index digest and count.

The index is rebuilt from a complete epoch rather than silently appended. The receipt binds the exact In-Formation-Space source commit, workflow run, epoch path, and Agent Improv commit.

## Query

After building or downloading an index artifact, set:
- `REPO_SEMANTIC_INDEX_DIR` to the directory containing the manifest and vectors;
- `AGENT_IMPROV_TOKENIZER_PATH` to the pinned tokenizer file;
- `AGENT_IMPROV_COMMIT` to the Agent Improv commit used to build the index, when exact model-code provenance is required.

Search source evidence only:

```bash
python scripts/query_repo_semantic_index.py \
  --query "Find operations that enforce invariants and verify reversible state transitions." \
  --index-dir "$REPO_SEMANTIC_INDEX_DIR" \
  --top-k 5 \
  --evidence-class source_observation \
  --evidence-class readme_claim
```

Search cross-repository candidates separately:

```bash
python scripts/query_repo_semantic_index.py \
  --query "Find candidate cross-repository structural, contract and capability relationships." \
  --index-dir "$REPO_SEMANTIC_INDEX_DIR" \
  --top-k 5 \
  --evidence-class lexical_candidate \
  --evidence-class structural_candidate \
  --evidence-class contract_candidate \
  --evidence-class capability_handoff_candidate
```

The query path verifies vector and manifest digests, source-receipt agreement, dimensions, normalization, tokenizer digest and model-shard receipt before ranking results. Every result includes its evidence class, status, source observation digest and relevant repository roles. Similarity is a retrieval score, not a truth score.

Search content-addressed capability receipts separately:

```bash
python scripts/query_repo_semantic_index.py \
  --query "Find verified cross-repository capabilities, their producer and consumer operations, execution evidence, and trust limitations." \
  --index-dir "$REPO_SEMANTIC_INDEX_DIR" \
  --top-k 5 \
  --evidence-class verified_capability_receipt \
  --kind capability_receipt
```

Capability receipt documents are sourced from the exchange's `capability_receipts.json`. The exchange verifies the public release asset digests and canonical receipt digest before indexing them. The semantic index preserves the producer commit, consumer operation, model/source fingerprints, release URL, held-out counts, and limitations. A content-addressed receipt is not a cryptographic attestation of the GitHub runner or proof of arbitrary external source truth.


Python callers can load the index with `RepoSemanticMemory.load(path)` and call `search(query_embedding, top_k=5, evidence_classes=[...], kinds=[...])` after encoding the query with the same EmbeddingGemma 2 text tower.

## Boundaries and next steps

- Exchange and relation candidates remain candidates; no lexical overlap is promoted to semantic equivalence, causality or verification.
- Static source observations do not prove runtime behavior.
- The index does not yet include full paper content, raw Lean proof terms, REA runtime traces, or complete model weights.
- The CPU README and exchange byte-language models now train against the full 28-peer schema 0.3 corpus using TEMP commit `e5edbb3b9771eb393a3d9e97d0cb1ba943094644`, with a disjoint 15/4/9 train/validation/challenge split. The corrected content-addressed release is [`byte-lm-e5edbb3b-40d7184aae8a7537-9bf6f87a9b36f3cb`](https://github.com/Kier73/In-Formation-Space/releases/tag/byte-lm-e5edbb3b-40d7184aae8a7537-9bf6f87a9b36f3cb). The earlier `byte-lm-13552f95-40d7184aae8a7537-b4f92fd3bb3a9006` release is superseded because its publisher stamped the previous trainer commit even though the training job had used the new 28-peer trainer.
- Next: benchmark retrieval with repository-disjoint queries, connect verified VL-MATH proof receipts and REA observations as new typed evidence classes, and let bounded Agent-Improv episodes propose cross-repository experiments while retaining evidence boundaries.

### Repeated source observations

The builder preserves repeated source observations rather than silently collapsing them. When two records produce the same base identity, later occurrences receive deterministic collision-indexed document IDs, and the build receipt records `document_id_collision_count`. This distinguishes repeated extraction positions while retaining the original source path, artifact digest, content digest, and evidence status.

## Receipt-to-handoff provenance queries

The semantic index also consumes `capability_receipt_relations.json` when the selected exchange epoch provides it. These records join a verified historical receipt to a static handoff candidate by producer repository, consumer repository and schema ID, while preserving two separate comparisons:

- producer commit versus the candidate's workflow pin;
- receipt consumer operation versus the candidate's inferred target operation.

A repository-pair/schema match is not an exact capability match. Relations with either mismatch are indexed as `historical_receipt_context_candidate_not_revision_or_operation_equivalent`; exact matches remain runner-unattested. The builder checks the relation digest, the referenced handoff digest, the enclosing directed exchange, the relation's agreement with the verified receipt index, and the explicit comparison flags before indexing.

Query the revision/operation gaps with:

```bash
python scripts/query_repo_semantic_index.py \
  --query "Find capability receipt relations where an earlier verified execution matches the repository pair and schema but not the current producer revision or consumer operation." \
  --index-dir "$REPO_SEMANTIC_INDEX_DIR" \
  --top-k 10 \
  --evidence-class capability_receipt_relation \
  --kind capability_receipt_relation
```

The workflow preserves the query output JSON alongside the index so subsequent repository workers can inspect and act on the same retrieval result without repeating the CPU embedding pass.
