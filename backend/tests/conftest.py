"""Shared fixtures. DB tests use an isolated database (TEST_DATABASE_URL, name p18_test*)."""

import os
import secrets

import httpx
import pytest_asyncio
from sqlalchemy import text

from app.config import Settings
from app.contracts import Principal
from app.db import Database
from app.embeddings import FixtureEmbedder
from app.erasure_service import ErasureService
from app.main import create_app
from app.service import MemoryService
from app.stores import build_stores

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL", "postgresql+asyncpg://p18:p18localdev@127.0.0.1:55442/p18_test"
)
TABLES = [
    "audit_events",
    "erasure_requests",
    "legal_holds",
    "retention_policies",
    "recall_cache",
    "memory_summaries",
    "memory_vectors",
    "memory_records",
]

KEY_ENGINEER = secrets.token_urlsafe(32)
KEY_GOVERNANCE = secrets.token_urlsafe(32)
KEY_TENANT_B = secrets.token_urlsafe(32)
ENGINEER = Principal(tenant_id="tenant-a", caller_id="engineer-1", role="engineer")
GOVERNANCE = Principal(tenant_id="tenant-a", caller_id="officer-1", role="governance")
TENANT_B = Principal(tenant_id="tenant-b", caller_id="officer-b", role="governance")


def make_settings(allow_faults: bool = True) -> Settings:
    return Settings(
        database_url=TEST_DATABASE_URL,
        auth_keys={
            KEY_ENGINEER: ENGINEER,
            KEY_GOVERNANCE: GOVERNANCE,
            KEY_TENANT_B: TENANT_B,
        },
        allow_fault_injection=allow_faults,
        store_timeout_seconds=1.0,
        max_attempts=2,
        backoff_seconds=0.01,
    )


@pytest_asyncio.fixture
async def db():
    database = Database(TEST_DATABASE_URL)
    await database.initialize()
    async with database.engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
    yield database
    await database.close()


@pytest_asyncio.fixture
async def services(db):
    settings = make_settings()
    stores = build_stores()
    embedder = FixtureEmbedder()
    memory = MemoryService(db, stores, embedder, settings)
    erasure = ErasureService(db, stores, settings)
    return {"settings": settings, "stores": stores, "memory": memory, "erasure": erasure, "db": db}


@pytest_asyncio.fixture
async def client(db):
    settings = make_settings()
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http


def headers(key: str, idempotency: str | None = None) -> dict[str, str]:
    value = {"X-API-Key": key}
    if idempotency:
        value["Idempotency-Key"] = idempotency
    return value


async def count_rows(db: Database, table: str, tenant_id: str) -> int:
    async with db.engine.connect() as connection:
        result = await connection.execute(
            text(f"SELECT count(*) FROM {table} WHERE tenant_id = :tenant"), {"tenant": tenant_id}
        )
        return int(result.scalar_one())


def write_body(subject: str, content: str, kind: str = "preference") -> dict:
    return {
        "subject_id": subject,
        "kind": kind,
        "content": content,
        "consent_basis": "consent",
        "consent_reference": "cr-test-0001",
        "purpose": "Personalise the lab digest",
    }
