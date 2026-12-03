# Architecture: P18 Memory Governance and Deletion

## Components

```text
 browser ──▶ nginx (ui :5218) ──/api──▶ FastAPI (api :8000 in Compose, :8218 native)
                                         │
              X-API-Key → tenant + role  │  (tenant never read from the body)
                                         ▼
  ┌──────────────── MemoryService / ErasureService ─────────────────┐
  │ consent gate → write 4 stores in one transaction → audit append  │
  │ retention sweep ─┐                                               │
  │ legal holds ─────┼─▶ cascade: recall_cache → summaries → vectors │
  │                  │            → records → verification → receipt │
  └──────────────────┴───────────────────────────────────────────────┘
                                         │
                       PostgreSQL 16 + pgvector (one database)
```

## Layers and files

| Layer | Files | Responsibility |
|---|---|---|
| Ingress | `app/main.py` | Authentication, governance role gate, error shape, OpenAPI, allowlisted source endpoint |
| Contracts | `app/contracts.py` | Versioned Pydantic models; `extra="forbid"`; error taxonomy |
| Services | `app/service.py`, `app/erasure_service.py` | Writes, recall, policies, holds, sweeps; the erasure state machine |
| Governance rules | `app/governance/*.py` | One file per rule: consent, retention, legal hold, scope, cascade, verification, faults, audit chain, subject reference |
| Store adapters | `app/stores/*.py` | One file per store: `records`, `vectors`, `summaries`, `cache`, plus the shared `base` predicate |
| Embeddings | `app/embeddings/*.py` | Fixture (offline default) and Azure OpenAI adapters behind one interface |
| Persistence | `app/db.py`, `deploy/init.sql` | ORM models and the schema of record |

## Erasure state machine

```text
request ─▶ scoped ─▶ executing ─▶ completed   (residue 0 in every store; terminal)
                         └─────▶ failed       (residue remains; re-run after recovery)
scoped | failed | blocked ─▶ blocked          (active legal hold; nothing deleted)
```

Phases shown in the UI: request, scope, hold check, deletion, verification, receipt.

## Deletion semantics

- Each store attempt has a deadline (`STORE_TIMEOUT_SECONDS`) and at most `MAX_ATTEMPTS` tries.
- A lost reply is an **unknown outcome**. Deletes are idempotent, so the cascade retries. A retry that
  confirms the state is reported as `retried_ok`. If every attempt is lost, the step is `unknown_outcome`.
- An unavailable store is reported as `unavailable` with no change confirmed.
- Verification counts residue by subject reference and record IDs in every store. Only zero residue is
  recorded as `verified`, and the receipt hash covers the residue counts.

## Audit chain

Each event stores `prev_hash` and `event_hash = SHA-256(canonical JSON of all fields)`. The chain
starts at 64 zeros. Verification walks the tenant's events in sequence order and reports the first
sequence number whose hash, previous link or contiguity is wrong.

## Privacy controls

- Subjects are referenced by `SHA-256("p18-subject" | tenant | subject_id)`. Raw subject IDs do not
  appear in any table, log or receipt. This is pseudonymisation, not anonymisation.
- Memory content is untrusted data: stored, returned with `untrusted_content: true`, never executed.
- Validation errors never echo request content.

## Known limits

See `README.md` section "Known limitations". Architecture decisions are in `docs/adr/`.
