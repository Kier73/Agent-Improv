# VLD GTN cross-repository handoff

The VLD build artifact is stored as a GitHub Actions artifact in
`Kier73/VLD-Genomic-Algebra`. GitHub requires authentication to download
Actions artifacts across repositories, even when the source repository is
public. The Agent-Improv handoff workflow therefore uses a narrowly scoped
read token rather than attempting an anonymous fetch.

## Enable the handoff workflow

1. Create a fine-grained personal access token for the VLD repository only.
2. Grant **Actions: read-only** permission to
   `Kier73/VLD-Genomic-Algebra`. Contents read-only is optional for the
   artifact download; the current pointer check is public.
3. In the Agent-Improv repository, open **Settings → Secrets and variables →
   Actions → New repository secret**.
4. Name the secret `VLD_READ_TOKEN` and paste the token value.
5. Run **VLD GTN cross-repository artifact handoff** from the Actions tab.

The token is read only, is not written to receipts, and is never printed by
the workflow. The handoff preserves only a query-free verification receipt;
it does not republish the GTN model binary or the raw VLD source receipt.

## Public distribution alternative

EmbeddingGemma 2's model card identifies the model as Apache 2.0, and Google's
launch announcement describes that license as commercially permissive. A
public GitHub Release asset for the GTN derivative is therefore a possible
alternative, subject to preserving the applicable Apache 2.0 notices and
following the Gemma Prohibited Use Policy. That is a separate publication
decision; the current workflow does not create a public release.

- [EmbeddingGemma 2 model card](https://huggingface.co/google/embeddinggemma-2)
- [Google launch announcement](https://blog.google/innovation-and-ai/technology/developers-tools/embeddinggemma-2/)


## Current verified VLD build

The handoff now discovers the newest successful run of
`compile-github-model-pointer.yml` on VLD's `main` branch that still has an
unexpired artifact named `github-model-pointer-gtn-{run_id}-{attempt}`. It
skips expired artifacts and binds the receipt to both the selected workflow
run's head SHA and the current main-branch model-pointer blob. An optional
`source_run_id` workflow input selects one exact successful run instead of
the newest available run.

The following is the known verified baseline build that originally established
the handoff contract; it is retained as historical evidence, not as a
hardcoded download target:

- Workflow run: [52221319248](https://github.com/Kier73/VLD-Genomic-Algebra/actions/runs/52221319248)
- Actions artifact: `18020153751` (`github-model-pointer-gtn-52221319248-1`)
- Artifact ZIP SHA-256: `a6b49743d115ae60dd0fde95a9f6346f3da0f20c860f8966a407605ac68744f7`
- GTN SHA-256: `2182847d08b525ca19e75796a07199bd3e72b4f49d51148a40ad81f2d77bbbaa`
- GTN size: 149,827,840 bytes
- Verified loci: 413; parameters: 271,002,648
- Source model revision: `75c274c824f336ceab700681334ea7f15c71edb5`
- Source file size: 1,488,915,288 bytes; selected raw tensor scope: 542,005,296 bytes
- Range reads: 761; transferred bytes: 542,176,600
- Payload compression ratio: approximately 3.62:1

The VLD receipt reports `MASTER_SEAL_VERIFIED`: 64-byte alignment, all 413
per-locus seals, the master IStar8 seal, the master Val5 guard and the
container SHA-256 all passed. The Agent-Improv handoff rechecks these values
against the compiler receipt before writing its own receipt. The full source
model SHA-256 remains explicitly unverified because only selected tensor
ranges were ingested; do not describe this as a full-file integrity check.

The historical baseline artifact expires on 2027-01-27. Dynamic selection
will skip it after expiration and will fail closed if no successful run has an
unexpired GTN artifact. Re-run the VLD compile workflow to publish a fresh
artifact when required. Receipts contain a commit-pinned, query-free source
locator and no temporary signed CDN URL.

The handoff verifies the GTN artifact and its selected tensor seals, but the
full source model SHA-256 remains explicitly unverified because only selected
tensor ranges were ingested. This boundary is preserved in every generated
receipt.
