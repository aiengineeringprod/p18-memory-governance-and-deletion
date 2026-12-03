"""Database-backed tests: audit chain tamper detection, deletion residue, holds, retention and isolation."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.contracts import (
    ErasureRequestIn,
    LegalHoldIn,
    MemoryWrite,
    RetentionPolicyIn,
    SearchRequest,
)
from app.governance.audit_chain import verify_chain
from app.governance.legal_hold import held_subject_refs
from tests.conftest import ENGINEER, GOVERNANCE, TENANT_B, count_rows, write_body

pytestmark = pytest.mark.db

TABLES_PER_RECORD = ["memory_records", "memory_vectors", "memory_summaries", "recall_cache"]


async def write(services, principal, subject, content, key, kind="preference"):
    body = MemoryWrite(**write_body(subject, content, kind))
    record, created = await services["memory"].write(principal, body, key)
    assert created
    return record


async def raw_count(db, table, where="TRUE", params=None):
    async with db.engine.connect() as connection:
        result = await connection.execute(
            text(f"SELECT count(*) FROM {table} WHERE {where}"), params or {}
        )
        return int(result.scalar_one())


async def backdate(db, days):
    async with db.engine.begin() as connection:
        await connection.execute(
            text("UPDATE memory_records SET created_at = :ts"),
            {"ts": datetime.now(UTC) - timedelta(days=days)},
        )


# Audit hash chain


async def test_audit_chain_verifies_after_normal_activity(services):
    await write(services, ENGINEER, "s-1", "Likes tea.", "k-1")
    await write(services, ENGINEER, "s-2", "Likes coffee.", "k-2")
    async with services["db"].sessions() as session:
        result = await verify_chain(session, ENGINEER.tenant_id)
    assert result.valid is True
    assert result.events_checked == 2


async def test_audit_chain_detects_a_tampered_payload(services):
    db = services["db"]
    await write(services, ENGINEER, "s-1", "Likes tea.", "k-1")
    await write(services, ENGINEER, "s-2", "Likes coffee.", "k-2")
    async with db.engine.begin() as connection:
        await connection.execute(
            text(
                "UPDATE audit_events SET payload = jsonb_set(payload, '{record_id}', '\"forged\"') WHERE tenant_seq = 1"
            )
        )
    async with db.sessions() as session:
        result = await verify_chain(session, ENGINEER.tenant_id)
    assert result.valid is False
    assert result.first_broken_seq == 1


async def test_audit_chain_detects_a_deleted_event(services):
    db = services["db"]
    await write(services, ENGINEER, "s-1", "Likes tea.", "k-1")
    await write(services, ENGINEER, "s-2", "Likes coffee.", "k-2")
    await write(services, ENGINEER, "s-3", "Likes milk.", "k-3")
    async with db.engine.begin() as connection:
        await connection.execute(text("DELETE FROM audit_events WHERE tenant_seq = 2"))
    async with db.sessions() as session:
        result = await verify_chain(session, ENGINEER.tenant_id)
    assert result.valid is False
    assert result.first_broken_seq == 3


async def test_audit_chain_is_per_tenant(services):
    await write(services, ENGINEER, "s-1", "Likes tea.", "k-1")
    async with services["db"].sessions() as session:
        other = await verify_chain(session, TENANT_B.tenant_id)
    assert other.events_checked == 0
    assert other.valid is True


# Deletion residue


async def test_erasure_leaves_no_residue_in_any_store(services):
    db = services["db"]
    await write(services, ENGINEER, "s-erase", "Prefers email over phone calls.", "k-1")
    await write(
        services, ENGINEER, "s-erase", "Lives in the north district.", "k-2", kind="profile_fact"
    )
    await write(services, ENGINEER, "s-keep", "Likes tea.", "k-3")
    scope = await services["erasure"].create(
        GOVERNANCE, ErasureRequestIn(subject_id="s-erase", reason="Data subject request"), "e-1"
    )
    erasure, _ = scope
    assert erasure.scope["record_count"] == 2
    done = await services["erasure"].execute(GOVERNANCE, erasure.id, "none")
    assert done.status == "completed"
    assert done.receipt is not None and done.receipt.verified is True
    assert done.receipt.residue_total == 0
    subject_ref = done.subject_ref
    for table in TABLES_PER_RECORD:
        assert (
            await raw_count(
                db,
                table,
                "tenant_id = :t AND subject_ref = :s",
                {"t": ENGINEER.tenant_id, "s": subject_ref},
            )
            == 0
        ), table
    # The other subject in the same tenant is untouched in every store.
    for table in TABLES_PER_RECORD:
        assert await count_rows(db, table, ENGINEER.tenant_id) == 1, table
    assert await raw_count(db, "memory_vectors", "tenant_id = :t", {"t": ENGINEER.tenant_id}) == 1
    assert await raw_count(db, "memory_records", "tenant_id = :t", {"t": ENGINEER.tenant_id}) == 1


async def test_erasure_retries_after_a_lost_reply_and_still_verifies(services):
    db = services["db"]
    await write(services, ENGINEER, "s-x", "Likes jazz.", "k-1")
    erasure, _ = await services["erasure"].create(
        GOVERNANCE, ErasureRequestIn(subject_id="s-x", reason="Lost reply drill"), "e-1"
    )
    done = await services["erasure"].execute(GOVERNANCE, erasure.id, "vector_timeout_once")
    vectors = next(step for step in done.steps if step.store == "memory_vectors")
    assert vectors.outcome == "retried_ok"
    assert vectors.attempts == 2
    assert done.status == "completed"
    assert await raw_count(db, "memory_vectors", "tenant_id = :t", {"t": ENGINEER.tenant_id}) == 0


async def test_unavailable_store_leaves_residue_and_the_request_fails_then_recovers(services):
    db = services["db"]
    await write(services, ENGINEER, "s-y", "Likes chess.", "k-1")
    erasure, _ = await services["erasure"].create(
        GOVERNANCE, ErasureRequestIn(subject_id="s-y", reason="Cache outage drill"), "e-1"
    )
    failed = await services["erasure"].execute(GOVERNANCE, erasure.id, "cache_unavailable")
    assert failed.status == "failed"
    assert failed.error is not None and failed.error.code == "DELETION_INCOMPLETE"
    assert failed.receipt is not None and failed.receipt.verified is False
    assert failed.receipt.stores["recall_cache"]["residue_after"] == 1
    assert await raw_count(db, "recall_cache", "tenant_id = :t", {"t": ENGINEER.tenant_id}) == 1
    recovered = await services["erasure"].execute(GOVERNANCE, erasure.id, "none")
    assert recovered.status == "completed"
    assert await raw_count(db, "recall_cache", "tenant_id = :t", {"t": ENGINEER.tenant_id}) == 0


async def test_completed_erasure_is_terminal_and_returns_the_same_receipt(services):
    await write(services, ENGINEER, "s-z", "Likes maps.", "k-1")
    erasure, _ = await services["erasure"].create(
        GOVERNANCE, ErasureRequestIn(subject_id="s-z", reason="Repeat call test"), "e-1"
    )
    first = await services["erasure"].execute(GOVERNANCE, erasure.id, "none")
    second = await services["erasure"].execute(GOVERNANCE, erasure.id, "none")
    assert first.receipt.receipt_hash == second.receipt.receipt_hash
    assert second.status == "completed"


# Legal holds


async def test_legal_hold_blocks_erasure_and_deletes_nothing(services):
    db = services["db"]
    await write(services, ENGINEER, "s-h", "Subject to litigation.", "k-1")
    hold = await services["memory"].place_hold(
        GOVERNANCE, LegalHoldIn(subject_id="s-h", reason="Litigation hold 7")
    )
    erasure, _ = await services["erasure"].create(
        GOVERNANCE, ErasureRequestIn(subject_id="s-h", reason="Erasure while held"), "e-1"
    )
    assert erasure.status == "blocked"
    assert erasure.error is not None and erasure.error.code == "LEGAL_HOLD_ACTIVE"
    blocked = await services["erasure"].execute(GOVERNANCE, erasure.id, "none")
    assert blocked.status == "blocked"
    assert await raw_count(db, "memory_records", "tenant_id = :t", {"t": ENGINEER.tenant_id}) == 1
    await services["memory"].release_hold(GOVERNANCE, hold.id)
    completed = await services["erasure"].execute(GOVERNANCE, erasure.id, "none")
    assert completed.status == "completed"


async def test_legal_hold_is_exclusive_per_subject(services):
    await services["memory"].place_hold(
        GOVERNANCE, LegalHoldIn(subject_id="s-dup", reason="First hold order")
    )
    from app.contracts import DomainError

    with pytest.raises(DomainError) as caught:
        await services["memory"].place_hold(
            GOVERNANCE, LegalHoldIn(subject_id="s-dup", reason="Second hold order")
        )
    assert caught.value.code == "HOLD_ALREADY_ACTIVE"


async def test_held_subjects_are_listed_only_while_active(services):
    hold = await services["memory"].place_hold(
        GOVERNANCE, LegalHoldIn(subject_id="s-l", reason="Hold listing check")
    )
    async with services["db"].sessions() as session:
        assert len(await held_subject_refs(session, GOVERNANCE.tenant_id)) == 1
    await services["memory"].release_hold(GOVERNANCE, hold.id)
    async with services["db"].sessions() as session:
        assert await held_subject_refs(session, GOVERNANCE.tenant_id) == set()


# Retention


async def test_retention_sweep_deletes_only_expired_unheld_records(services):
    db = services["db"]
    await write(services, ENGINEER, "s-old", "Old preference.", "k-1")
    await write(services, ENGINEER, "s-held", "Old but held.", "k-2")
    await write(services, ENGINEER, "s-new", "Fresh preference.", "k-3")
    await services["memory"].set_policy(
        GOVERNANCE, RetentionPolicyIn(kind="preference", max_age_days=30)
    )
    await services["memory"].place_hold(
        GOVERNANCE, LegalHoldIn(subject_id="s-held", reason="Retention hold check")
    )
    await backdate(db, 45)
    async with db.engine.begin() as connection:
        await connection.execute(
            text("UPDATE memory_records SET created_at = now() WHERE content = 'Fresh preference.'")
        )
    report = await services["memory"].sweep(GOVERNANCE)
    assert report.expired == 2
    assert report.skipped_held_subjects == 1
    assert report.deleted == 1
    assert report.residue_after == 0
    assert report.policy_versions["preference"] == 1
    assert await raw_count(db, "memory_records", "tenant_id = :t", {"t": ENGINEER.tenant_id}) == 2


async def test_retention_policy_versions_increase_and_are_audited(services):
    first = await services["memory"].set_policy(
        GOVERNANCE, RetentionPolicyIn(kind="profile_fact", max_age_days=90)
    )
    second = await services["memory"].set_policy(
        GOVERNANCE, RetentionPolicyIn(kind="profile_fact", max_age_days=60)
    )
    assert (first.version, second.version) == (1, 2)
    async with services["db"].sessions() as session:
        result = await verify_chain(session, GOVERNANCE.tenant_id)
    assert result.events_checked == 2
    assert result.valid is True


# Tenant isolation


async def test_tenant_b_cannot_see_or_erase_tenant_a_copies_of_the_same_subject(services):
    await write(services, ENGINEER, "shared-id", "Tenant A secret preference.", "k-a")
    await write(services, TENANT_B, "shared-id", "Tenant B own note.", "k-b")
    hits = await services["memory"].search(
        TENANT_B, SearchRequest(query="secret preference", top_k=5)
    )
    assert all("Tenant A" not in hit.record.content for hit in hits.hits)
    erasure, _ = await services["erasure"].create(
        TENANT_B, ErasureRequestIn(subject_id="shared-id", reason="Tenant B erasure"), "eb-1"
    )
    await services["erasure"].execute(TENANT_B, erasure.id, "none")
    assert (
        await raw_count(
            services["db"], "memory_records", "tenant_id = :t", {"t": ENGINEER.tenant_id}
        )
        == 1
    )
    assert (
        await raw_count(
            services["db"], "memory_vectors", "tenant_id = :t", {"t": ENGINEER.tenant_id}
        )
        == 1
    )
