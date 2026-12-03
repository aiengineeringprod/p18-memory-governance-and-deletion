-- Schema of record for P18. The API also runs an idempotent CREATE ... IF NOT EXISTS
-- (SQLAlchemy create_all) at start-up, so this file and backend/app/db.py must stay equivalent.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS memory_records (
    id               VARCHAR(36) PRIMARY KEY,
    tenant_id        VARCHAR(80) NOT NULL,
    subject_ref      VARCHAR(64) NOT NULL,
    kind             VARCHAR(40) NOT NULL,
    content          TEXT NOT NULL,
    content_sha256   VARCHAR(64) NOT NULL,
    consent_basis    VARCHAR(32) NOT NULL,
    consent_reference VARCHAR(120) NOT NULL,
    purpose          VARCHAR(200) NOT NULL,
    idempotency_key  VARCHAR(128) NOT NULL,
    fingerprint      VARCHAR(64) NOT NULL,
    created_at       TIMESTAMPTZ DEFAULT now(),
    CONSTRAINT uq_memory_idem UNIQUE (tenant_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS ix_memory_records_tenant ON memory_records (tenant_id);
CREATE INDEX IF NOT EXISTS ix_memory_records_subject ON memory_records (subject_ref);

CREATE TABLE IF NOT EXISTS memory_vectors (
    record_id    VARCHAR(36) PRIMARY KEY,
    tenant_id    VARCHAR(80) NOT NULL,
    subject_ref  VARCHAR(64) NOT NULL,
    embedding    VECTOR(256) NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_memory_vectors_tenant ON memory_vectors (tenant_id);
CREATE INDEX IF NOT EXISTS ix_memory_vectors_subject ON memory_vectors (subject_ref);

CREATE TABLE IF NOT EXISTS memory_summaries (
    record_id    VARCHAR(36) PRIMARY KEY,
    tenant_id    VARCHAR(80) NOT NULL,
    subject_ref  VARCHAR(64) NOT NULL,
    summary      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_memory_summaries_tenant ON memory_summaries (tenant_id);
CREATE INDEX IF NOT EXISTS ix_memory_summaries_subject ON memory_summaries (subject_ref);

CREATE TABLE IF NOT EXISTS recall_cache (
    cache_key    VARCHAR(120) PRIMARY KEY,
    tenant_id    VARCHAR(80) NOT NULL,
    subject_ref  VARCHAR(64) NOT NULL,
    record_id    VARCHAR(36) NOT NULL,
    payload      JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_recall_cache_tenant ON recall_cache (tenant_id);
CREATE INDEX IF NOT EXISTS ix_recall_cache_subject ON recall_cache (subject_ref);
CREATE INDEX IF NOT EXISTS ix_recall_cache_record ON recall_cache (record_id);

CREATE TABLE IF NOT EXISTS legal_holds (
    id           VARCHAR(36) PRIMARY KEY,
    tenant_id    VARCHAR(80) NOT NULL,
    subject_ref  VARCHAR(64) NOT NULL,
    reason       VARCHAR(200) NOT NULL,
    placed_by    VARCHAR(80) NOT NULL,
    placed_at    TIMESTAMPTZ DEFAULT now(),
    released_at  TIMESTAMPTZ NULL
);
CREATE INDEX IF NOT EXISTS ix_legal_holds_tenant ON legal_holds (tenant_id);
CREATE INDEX IF NOT EXISTS ix_legal_holds_subject ON legal_holds (subject_ref);

CREATE TABLE IF NOT EXISTS retention_policies (
    tenant_id    VARCHAR(80) NOT NULL,
    kind         VARCHAR(40) NOT NULL,
    max_age_days INTEGER NOT NULL,
    version      INTEGER NOT NULL,
    updated_at   TIMESTAMPTZ DEFAULT now(),
    PRIMARY KEY (tenant_id, kind)
);

CREATE TABLE IF NOT EXISTS erasure_requests (
    id               VARCHAR(36) PRIMARY KEY,
    tenant_id        VARCHAR(80) NOT NULL,
    subject_ref      VARCHAR(64) NOT NULL,
    reason           VARCHAR(200) NOT NULL,
    requested_by     VARCHAR(80) NOT NULL,
    idempotency_key  VARCHAR(128) NOT NULL,
    fingerprint      VARCHAR(64) NOT NULL,
    status           VARCHAR(24) NOT NULL,
    scope            JSONB NOT NULL DEFAULT '{}'::jsonb,
    phases           JSONB NOT NULL DEFAULT '[]'::jsonb,
    steps            JSONB NOT NULL DEFAULT '[]'::jsonb,
    receipt          JSONB NULL,
    error            JSONB NULL,
    created_at       TIMESTAMPTZ DEFAULT now(),
    completed_at     TIMESTAMPTZ NULL,
    CONSTRAINT uq_erasure_idem UNIQUE (tenant_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS ix_erasure_requests_tenant ON erasure_requests (tenant_id);
CREATE INDEX IF NOT EXISTS ix_erasure_requests_subject ON erasure_requests (subject_ref);

CREATE TABLE IF NOT EXISTS audit_events (
    id            BIGSERIAL PRIMARY KEY,
    tenant_id     VARCHAR(80) NOT NULL,
    tenant_seq    INTEGER NOT NULL,
    event_type    VARCHAR(64) NOT NULL,
    actor         VARCHAR(80) NOT NULL,
    resource      VARCHAR(80) NOT NULL,
    outcome       VARCHAR(32) NOT NULL,
    policy_version VARCHAR(255) NOT NULL,
    occurred_at   VARCHAR(40) NOT NULL,
    payload       JSONB NOT NULL,
    prev_hash     VARCHAR(64) NOT NULL,
    event_hash    VARCHAR(64) NOT NULL,
    CONSTRAINT uq_audit_tenant_seq UNIQUE (tenant_id, tenant_seq)
);
CREATE INDEX IF NOT EXISTS ix_audit_events_tenant ON audit_events (tenant_id);
