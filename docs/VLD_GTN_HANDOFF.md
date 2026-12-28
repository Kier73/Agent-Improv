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
