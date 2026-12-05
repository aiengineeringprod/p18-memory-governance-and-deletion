# P18 | Memory Governance and Deletion

## Run with Docker Compose (primary path)

```bash
cp .env.example .env            # then set real random values; .env stays local and is never committed
#   P18_API_KEY, P18_GOVERNANCE_KEY and POSTGRES_PASSWORD: openssl rand -hex 32
docker compose up --build -d
curl http://127.0.0.1:5218/health/ready     # via nginx proxy: {"status":"ready"}
```

Open **http://127.0.0.1:5218**, connect with `P18_GOVERNANCE_KEY` (or `P18_API_KEY` for engineer-only
actions), and use the left menu. Swagger is at `/docs` through the UI, and the raw spec at `/openapi.json`.
Traces (when enabled) go to Jaeger at http://127.0.0.1:16718.

> **Status:** Compose was **not run** in the verification session because the Docker engine did not
> respond. The services and checks above are the intended path. The native run below was verified.

### Screenshots

| Memory Ledger | Erasure Flow |
|---|---|
| ![Memory Ledger](docs/screenshots/memory-ledger.png) | ![Erasure Flow](docs/screenshots/erasure-flow.png) |

| Retention, holds and audit | Knowledge base |
|---|---|
| ![Retention, holds and audit](docs/screenshots/retention-holds-audit.png) | ![Knowledge base](docs/screenshots/knowledge-base.png) |

| Check My Understanding | API Explorer |
|---|---|
| ![Check My Understanding](docs/screenshots/understanding.png) | ![API Explorer](docs/screenshots/api-explorer.png) |

## What the project does

1. **Consented memory.** Every record names a lawful basis (`consent`, `contract`, `legal_obligation`,
   `legitimate_interest`) and a reference whose prefix must match it. A write lands in four stores in one
   transaction: source record, vector, summary and recall cache.
2. **Retention.** Versioned maximum age per memory kind. A sweep deletes expired records through the same
   cascade and verification as erasure, skips subjects under legal hold, and records the policy versions.
3. **Legal holds.** One active hold per subject. A hold blocks erasure and retention. Release deletes nothing.
4. **Right to erasure.** Request → scope resolution → hold check → cascade deletion (derived copies first) →
   verification by residue count → receipt with a hash.
5. **Tamper-evident audit.** A per-tenant SHA-256 hash chain. Verification reports the first broken sequence number.
6. **Tenant isolation.** The tenant comes from the credential only. Cross-tenant lookups return 404.

## Architecture

See [docs/architecture.md](docs/architecture.md) and [docs/adr/0001-hash-chained-audit-and-store-adapters.md](docs/adr/0001-hash-chained-audit-and-store-adapters.md).

```text
UI (nginx) → /api → FastAPI → services → governance rules → store adapters → PostgreSQL 16 + pgvector
```

Layout: `backend/app/governance/` (one file per rule), `backend/app/stores/` (one file per store),
`frontend/src/` (console and Knowledge Base), `api/openapi.json`, `deploy/` (init SQL and Azure Bicep), `docs/`.

## Local development without Docker

Requires Python 3.11+, Node 22+, and a PostgreSQL 16+ server with the `vector` extension.

```bash
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[test]'
export DATABASE_URL=postgresql+asyncpg://p18:<password>@127.0.0.1:5432/p18
export AUTH_KEYS='{"<32+ char engineer key>":{"tenant_id":"learning-lab","caller_id":"me","role":"engineer"},"<32+ char governance key>":{"tenant_id":"learning-lab","caller_id":"officer","role":"governance"}}'
export ALLOW_FAULT_INJECTION=true
uvicorn app.main:app --host 127.0.0.1 --port 8218

cd ../frontend && npm ci && npm run dev     # UI on http://127.0.0.1:5218, proxies /api to 8218
```

## Test

```bash
# Backend: unit, database residue, tamper, holds, retention, HTTP contract and isolation tests
cd backend && TEST_DATABASE_URL=postgresql+asyncpg://p18:<password>@127.0.0.1:5432/p18_test python -m pytest -q

# Frontend: type check, unit tests and production build
cd frontend && node node_modules/typescript/bin/tsc --noEmit && node node_modules/vitest/vitest.mjs run && node node_modules/vite/bin/vite.js build

# End-to-end (needs the running stack and P18_GOVERNANCE_KEY)
cd frontend && P18_GOVERNANCE_KEY=<key> node node_modules/@playwright/test/cli.js test

# Compose test profile
docker compose --profile test run --rm tests
```

The database tests truncate the tables in `p18_test`. Never point `TEST_DATABASE_URL` at a real database.

## Security notes

- **Secrets:** API keys and the database password come from the environment. `.env` is gitignored.
- **Authentication:** `X-API-Key` is compared in constant time and maps to tenant, caller and role.
- **Authorization:** governance actions (holds, policies, sweeps, erasure execution, audit) need the
  `governance` role. Others get `403 GOVERNANCE_ROLE_REQUIRED`.
- **Tenant binding:** no request body accepts `tenant_id` or `role`; extra fields are rejected with 422.
- **Untrusted content:** memory text is stored as data and returned with `untrusted_content: true`.
- **Pseudonymous subjects:** a tenant-salted SHA-256 reference replaces raw subject IDs in tables, logs and receipts.
- **Fault injection:** fault scenarios return 403 unless `ALLOW_FAULT_INJECTION=true`. Keep it `false` in production.
- **Threat model:** spoofing (keys), tampering (hash chain and receipt hash), repudiation (audit events with
  actor), information disclosure (tenant binding, no raw IDs), denial of service (per-store deadlines and
  bounded retries), elevation of privilege (role gate at the endpoint). Residual risks are below.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `AUTHENTICATION_REQUIRED` | Wrong or missing key. Check `.env` and reconnect in the UI. |
| `GOVERNANCE_ROLE_REQUIRED` | An engineer key was used for an erasure or hold. Connect with the governance key. |
| `CONSENT_REFERENCE_INVALID` | The reference prefix does not match the basis (for example `cr-` for consent). |
| `LEGAL_HOLD_ACTIVE` | The subject has an active hold. Release it first; the erasure can then be executed. |
| `DELETION_INCOMPLETE` | A store still has residue. Fix the store and execute the request again. |
| `FAULT_INJECTION_DISABLED` | Set `ALLOW_FAULT_INJECTION=true` for the lab, or remove the fault scenario. |
| `/health/ready` returns 503 | The database is unreachable. Check `DATABASE_URL` and that the `vector` extension is installed. |
| `IDEMPOTENCY_CONFLICT` | The same `Idempotency-Key` was used with a different payload. Use a new key. |
| `audit/verify` reports `valid: false` | Audit rows were edited or removed. Investigate before trusting the log. |

## Known limitations and deferred controls

- Compose was not run in the verification session; live Azure was not verified (fixture embeddings are the default).
- The hash chain is tamper-evident inside the database. A superuser can rewrite the whole chain. External head-hash anchoring is deferred.
- Subject references are pseudonymous, not anonymous. Whoever knows a subject ID can recompute the reference.
- The recall cache is a database table, not an external cache. Real cache products need their own adapter.
- No backup, point-in-time recovery, encryption-at-rest policy, or key rotation is implemented.
- Retention is evaluated on demand (`POST /api/v1/retention/sweep`), not on a schedule.
- No load test, latency percentiles, or evaluation dataset run; the PRD's evaluation report is deferred.
- Azure Bicep is a template only and was not deployed. See [deploy/azure/README.md](deploy/azure/README.md).
- Rate limiting is listed in the error taxonomy but is not enforced by this service.

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
Browser scenarios are not part of this project's baseline CI gate.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p18
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
