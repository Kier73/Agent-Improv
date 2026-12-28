# External model ingestion contract

Agent Improv now declares a consumer-side request schema that references the VLD-owned GitHub model-pointer schema at an immutable VLD commit:

`schemas/model_ingestion_request.v1.json`

This establishes a typed boundary for a future handoff:
- VLD owns discovery of the model pointer, external host resolution, bounded range acquisition, and GTN compilation.
- Agent Improv can request a model source through the provider's schema rather than duplicating its definition.
- The requested output is GTN1 with a required source-bound receipt.

**Current status:** this is a static contract reference only. Agent Improv does not yet execute the VLD ingestion workflow or consume its GTN artifact. The reference is commit-pinned so future schema changes cannot silently alter the contract observed by this repository.


## Observed provider-consumer relation

The In-Formation-Space exchange recorded the declared reference in complete epoch `52216651647`:

- consumer: `Kier73/Agent-Improv`, `schemas/model_ingestion_request.v1.json`;
- provider: `Kier73/VLD-Genomic-Algebra`, `schemas/github_model_pointer_ingestion.v1.json`;
- provider schema ID: `vld.github-model-pointer-ingestion.v1`;
- provider revision: `6dd847b5f38f1d8fa49e6243b0f347f964e33cd0`;
- `target_revision_observed: true`;
- exchange summary: one `schema_reference_candidate`.

This establishes a revision-grounded static dependency edge between the repositories. It is still not a runtime invocation or proof that Agent-Improv has consumed a GTN artifact. The schema relation remains explicitly unverified until a runtime handoff and its own receipt exist.
