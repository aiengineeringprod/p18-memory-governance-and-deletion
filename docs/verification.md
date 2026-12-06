# Verification: P18 acceptance criteria mapped to tests

## Current fixture container release (2026-12-06)

[Source-matched report](../../../quality/ci-checks/p18-browser-release/results.json):
**52 backend / 18 frontend / 1 browser test passed, zero skipped**.
Compose configuration, runtime/test image builds, readiness, OpenAPI/Swagger,
browser scenarios and cleanup passed. Six fresh README-linked screenshots
are persisted in `docs/screenshots/`.

The browser exercises consented writes, verified four-store erasure, an unavailable
cache producing `DELETION_INCOMPLETE`, audit-chain validation and seven-answer quiz
grading. These are local fixture-store checks, not proof of deletion from external
cloud services. CI exports a learning-lab governance credential. A component
regression covers the repaired Knowledge Base icon mapping.

Repeat from this project:

```bash
python3 .github/scripts/compose_ci.py --project-id p18 --browser
```

This was an isolated working-tree fixture run, not hosted Actions, a clean-checkout
release, live Azure verification or independent acceptance. Existing databases
were untouched; the temporary stack and volumes were removed.

## Historical native verification

Run date: 2026-12-03. Environment: macOS (Darwin 27.2), native PostgreSQL 18 with pgvector on
127.0.0.1:55442 (test database `p18_test`, dev database `p18`), Python 3.14 venv, Node 26.

## Run status

| Check | Status | Notes |
|---|---|---|
| Docker engine (`timeout 15 docker info`) | Did not respond | Docker was not restarted. `docker compose config` and `up --build` were **not run**. |
| Backend pytest | 52 passed, 0 failed | Native run. Container `test` target not run. |
| Frontend `tsc --noEmit` | Passed | Run in place. |
| Frontend Vitest | 17 passed, 0 failed (4 files) | Run from a colon-free mirror of the frontend (the workspace path contains `:`). |
| Frontend `vite build` | Passed | Run in place. |
| Live API + UI | Running natively: API 127.0.0.1:8218, UI 127.0.0.1:5218 (Vite dev, proxies `/api`) | `GET /health/ready` returns ready. |
| Playwright end-to-end | 1 passed | Run with `node` from the colon-free mirror. |
| OpenAPI export | `api/openapi.json` | 22 operations, exported from the running app. |
| Azure | Not verified | No subscription reachable. Embeddings use fixture mode. |

## Acceptance criteria

| # | Criterion (PRD section 12) | Evidence | Test or check |
|---|---|---|---|
| AC1 | Setup and execution from a clean checkout with documented commands | README; native start verified; Compose not run | Manual: `/health/ready` ready; e2e run |
| AC2 | API contracts and configuration are versioned | `CONTRACT_VERSION = p18.v1`; OpenAPI exported | `test_health_and_taxonomy_are_reachable`; `test_openapi_documents_every_operation_with_summaries` |
| AC3 | At least 10 positive, negative and boundary cases | 52 backend + 17 frontend tests | See rows below; boundary cases: `test_retention_expiry_boundary_is_inclusive_at_the_cutoff`, `test_oversized_and_unknown_fields_are_refused`, `test_memory_write_rejects_unknown_kind_and_oversized_content` |
| AC4 | Authorization and tenant isolation tests pass | Role gate, body tenant rejection, cross-tenant lookup and execute | `test_engineer_cannot_govern_but_governance_can`; `test_body_cannot_choose_the_tenant`; `test_cross_tenant_erasure_lookup_is_not_found`; `test_tenant_b_cannot_see_or_erase_tenant_a_copies_of_the_same_subject`; `test_audit_chain_is_per_tenant` |
| AC5 | Timeout, retry and unknown-outcome behaviour demonstrated | Lost reply retried and verified; unavailable store fails with residue; fault gate | `test_erasure_retries_after_a_lost_reply_and_still_verifies`; `test_unavailable_store_leaves_residue_and_the_request_fails_then_recovers`; `test_fault_injection_is_denied_when_disabled_in_the_deployment` |
| AC6 | Traces and operational metrics are queryable | `/metrics` (governance only) exposes erasure and store-step counters; cascade span emitted via OpenTelemetry | `test_operational_metrics_are_queryable_by_governance_only` |
| AC7 | README covers architecture, local run, test, security, troubleshooting | README.md, docs/architecture.md, deploy/azure/README.md | Review |
| AC8 | Known limitations and deferred controls documented | README "Known limitations"; ADR 0001 consequences | Review |

## Governance and deletion evidence

| Requirement | Test |
|---|---|
| Deletion leaves no residual rows in any store (raw SQL count per table) | `test_erasure_leaves_no_residue_in_any_store` |
| Verification receipt reports zero residue and a stable hash | `test_erasure_leaves_no_residue_in_any_store`; `test_completed_erasure_is_terminal_and_returns_the_same_receipt` |
| Legal hold blocks erasure and deletes nothing; release allows it | `test_legal_hold_blocks_erasure_and_deletes_nothing` |
| One active hold per subject | `test_legal_hold_is_exclusive_per_subject` |
| Retention sweep deletes only expired, unheld records and names policy versions | `test_retention_sweep_deletes_only_expired_unheld_records`; `test_retention_policy_versions_increase_and_are_audited` |
| Consent reference must match its basis | `test_consent_reference_must_match_basis`; `test_consent_reference_must_match_its_basis` (parametrised) |
| Hash chain detects a tampered payload | `test_audit_chain_detects_a_tampered_payload` |
| Hash chain detects a deleted event | `test_audit_chain_detects_a_deleted_event` |
| Idempotent writes and conflicts | `test_write_requires_idempotency_key_and_replays_safely` |
| Untrusted memory text is data, not instructions | `test_memory_content_is_returned_as_untrusted_data` |
| Fixture embeddings are deterministic and normalised | `test_fixture_embedding_is_deterministic_normalised_and_sized`; `test_fixture_embedding_ranks_shared_words_closer` |
| Knowledge source is allowlisted | `test_knowledge_source_is_allowlisted` |

## Frontend

| Requirement | Test |
|---|---|
| Quiz: at least 4 tracks with 7 questions each, scoring and reset | `Quiz.test.tsx` (structure, grading, reset) |
| Deletion flow shows the real stages and a receipt | `ErasureFlow.test.tsx`; `erasure-state.test.ts` |
| Blocked erasure never shows a verified receipt | `ErasureFlow.test.tsx` (blocked case) |
| Labels and receipt wording are honest in both directions | `format.test.ts` |
| Full path: write, erase, receipt, audit verify, screenshots | `e2e/project.spec.ts` (Playwright) |

## Not verified

- Docker Compose was not run (engine unresponsive). `compose.yaml` was written but not validated with `docker compose config`.
- Live Azure OpenAI embeddings and the Bicep template were not deployed or validated.
- No load test, latency percentiles, or evaluation dataset run (the PRD's evaluation report is deferred).
- Traces were not inspected in Jaeger; spans are emitted only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
