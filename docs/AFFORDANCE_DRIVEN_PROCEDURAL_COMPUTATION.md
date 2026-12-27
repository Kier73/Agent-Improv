# Affordance-Driven Procedural Computation

## Purpose

This experiment turns repository communication into a typed, testable interface for
procedural code construction. It is an initial implementation, not a claim that
general-purpose autonomous program synthesis has been solved.

The implementation separates four concerns:

1. **Affordance contracts** describe an operation's input/output types, preconditions,
   invariants, effects, version, and provenance.
2. **Composition** connects operations only when adjacent output and input types match.
   The supplied order is preserved because transformations may be non-commutative.
3. **Procedural handwriting** renders an auditable Python wrapper that calls only
   operations registered by the host runtime.
4. **Execution verification** checks named predicates at each operation boundary and
   emits a SHA-256 hash-chained receipt containing contract and state digests.

## Contract exchange

An affordance is JSON-serializable and has a strict version-1 schema. A receiving
repository can validate the schema and provenance before deciding whether it trusts
the operation implementation. A contract is not executable code and is not proof
that the declared behavior is true.

Example:

    {
      "operation_id": "vision.extract",
      "input_type": "raw_text",
      "output_type": "text",
      "preconditions": ["is_text"],
      "invariants": ["non_empty"],
      "effects": [],
      "provenance": ["Structural-vision@commit-sha"],
      "version": 1
    }

## Execution boundary

The runtime requires an explicitly registered callable for every operation and
explicitly registered predicate for every precondition and invariant. Generated
source contains only calls to registry.apply; it does not import modules, evaluate
contract text, or execute arbitrary expressions from another repository.

This is a trust boundary, not a sandbox. Registered callables execute with the
host process's permissions and must be reviewed accordingly.

## Limitations and next experiments

- Type names are nominal labels; richer structural types and schema compatibility
  remain future work.
- Predicate checks currently inspect one value. Context-aware predicates, effects,
  capabilities, and resource budgets need explicit semantics before implementation.
- The registry is process-local. A signed, versioned cross-repository contract
  exchange and revocation model is still required.
- The receipt chain detects alteration of the recorded sequence, but is not a
  cryptographic signature and does not independently prove execution correctness.
- Program discovery enumerates simple typed paths. Cost-aware search, cycles,
  branching, and learned affordance ranking are future extensions.
- Non-commutativity should be tested with paired execution experiments and explicit
  equivalence criteria, not inferred merely from different program digests.

## Minimal verification

    python -W error -m unittest tests.test_affordance_computation -v
