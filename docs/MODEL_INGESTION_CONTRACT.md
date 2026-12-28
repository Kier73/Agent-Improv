# External model ingestion contract

Agent Improv now declares a consumer-side request schema that references the VLD-owned GitHub model-pointer schema at an immutable VLD commit:

`schemas/model_ingestion_request.v1.json`

This establishes a typed boundary for a future handoff:
- VLD owns discovery of the model pointer, external host resolution, bounded range acquisition, and GTN compilation.
- Agent Improv can request a model source through the provider's schema rather than duplicating its definition.
- The requested output is GTN1 with a required source-bound receipt.

**Current status:** this is a static contract reference only. Agent Improv does not yet execute the VLD ingestion workflow or consume its GTN artifact. The reference is commit-pinned so future schema changes cannot silently alter the contract observed by this repository.
