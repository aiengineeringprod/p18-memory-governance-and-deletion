# ADR 0001: Per-tenant hash-chained audit log and one adapter per memory store

Status: accepted for the P18 learning project.

## Context
Erasure must be provable. A deletion needs evidence that cannot be quietly edited, and every memory
store (source records, vectors, summaries, recall cache) must be cleaned by the same policy.

## Decision
1. Each tenant has its own SHA-256 hash chain of audit events. Each event hashes all of its fields plus
   the previous event hash. Appends take a transaction-scoped advisory lock per tenant.
2. Each memory store is one adapter file with `delete` and `residue` methods, bound to the tenant and to
   the subject reference or record IDs. A new store is one more adapter in the registry.
3. Deletion order is derived copies first, then the source record. Verification counts residue in every
   store, and only zero residue is recorded as verified.

## Consequences
- Tampering, deletion or reordering of audit rows is detected at the first affected sequence number.
  The chain does not prevent a database superuser from rewriting the whole chain; an external anchor
  (for example, periodic head-hash publication) is a deferred control.
- Adding a store requires an adapter and a registry entry. Forgetting one is caught by residue
  verification only if the new store is in the registry, so the registry is the control point.
- Lost replies are handled by idempotent retries plus verification, not by assuming success.
