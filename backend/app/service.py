"""Memory ledger service: consented writes, recall, retention policies, legal holds and sweeps.

Every write goes to four stores in one transaction, so a record is never half-stored. The tenant
always comes from the authenticated principal, never from the request body.
"""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from .config import Settings
from .contracts import (
    DomainError,
    FootprintOut,
    LegalHoldIn,
    LegalHoldOut,
    MemoryOut,
    MemoryWrite,
    Principal,
    RetentionPolicyIn,
    RetentionPolicyOut,
    SearchHit,
    SearchOut,
    SearchRequest,
    SweepOut,
    sha256_text,
)
from .db import Database, LegalHold, MemoryRecord, RetentionPolicy
from .embeddings.base import Embedder
from .governance.audit_chain import append_event
from .governance.consent import require_consent_reference
from .governance.erasure_cascade import run_cascade
from .governance.faults import FaultPlan
from .governance.legal_hold import active_hold, held_subject_refs, place_hold, release_hold
from .governance.retention import RetentionRule, cutoff_for, default_rule
from .governance.subject import subject_ref_for
from .governance.verification import measure_residue
from .stores import DELETION_ORDER
from .stores.cache import RecallCacheStore
from .stores.records import RecordStore
from .stores.summaries import SummaryStore
from .stores.vectors import VectorStore
from .telemetry import audit_events, policy_denials, store_steps

KINDS: tuple[str, ...] = ("preference", "conversation_note", "profile_fact", "document_excerpt")


def to_memory_out(row: MemoryRecord) -> MemoryOut:
    return MemoryOut(
        id=row.id,
        subject_ref=row.subject_ref,
        kind=row.kind,
        content=row.content,
        consent_basis=row.consent_basis,
        consent_reference=row.consent_reference,
        purpose=row.purpose,
        content_sha256=row.content_sha256,
        created_at=row.created_at,
    )


def summarise(content: str, limit: int = 160) -> str:
    collapsed = " ".join(content.split())
    return collapsed if len(collapsed) <= limit else collapsed[: limit - 1] + "..."


class MemoryService:
    def __init__(
        self,
        db: Database,
        stores: dict[str, object],
        embedder: Embedder,
        settings: Settings,
    ):
        self.db = db
        self.sessions: async_sessionmaker = db.sessions
        self.stores = stores
        self.embedder = embedder
        self.settings = settings
        self.records = stores[RecordStore.name]
        self.vectors = stores[VectorStore.name]
        self.summaries = stores[SummaryStore.name]
        self.cache = stores[RecallCacheStore.name]

    # Writes and recall

    async def write(
        self, principal: Principal, body: MemoryWrite, idempotency_key: str
    ) -> tuple[MemoryOut, bool]:
        require_consent_reference(body.consent_basis, body.consent_reference)
        tenant = principal.tenant_id
        subject_ref = subject_ref_for(tenant, body.subject_id)
        fingerprint = body.fingerprint()
        existing = await self._replay(tenant, idempotency_key, fingerprint)
        if existing is not None:
            return to_memory_out(existing), False
        embedding = await self.embedder.embed(body.content)
        record_id = str(uuid4())
        summary = summarise(body.content)
        row = MemoryRecord(
            id=record_id,
            tenant_id=tenant,
            subject_ref=subject_ref,
            kind=body.kind,
            content=body.content,
            content_sha256=sha256_text(body.content),
            consent_basis=body.consent_basis,
            consent_reference=body.consent_reference,
            purpose=body.purpose,
            idempotency_key=idempotency_key,
            fingerprint=fingerprint,
            created_at=datetime.now(UTC),
        )
        try:
            async with self.sessions() as session, session.begin():
                await self.records.insert(session, row)
                await self.vectors.put(session, tenant, record_id, subject_ref, embedding)
                await self.summaries.put(session, tenant, record_id, subject_ref, summary)
                await self.cache.put(
                    session, tenant, record_id, subject_ref, {"kind": body.kind, "preview": summary}
                )
                await append_event(
                    session,
                    tenant_id=tenant,
                    event_type="memory.written",
                    actor=principal.caller_id,
                    resource=f"memory:{record_id}",
                    outcome="stored",
                    policy_version="consent-v1",
                    payload={
                        "record_id": record_id,
                        "kind": body.kind,
                        "consent_basis": body.consent_basis,
                        "content_sha256": row.content_sha256,
                    },
                )
        except IntegrityError as exc:
            existing = await self._replay(tenant, idempotency_key, fingerprint)
            if existing is None:
                raise DomainError(
                    409, "IDEMPOTENCY_CONFLICT", "Concurrent write with this key", "conflict"
                ) from exc
            return to_memory_out(existing), False
        audit_events.labels("memory.written").inc()
        return to_memory_out(row), True

    async def _replay(self, tenant: str, key: str, fingerprint: str) -> MemoryRecord | None:
        async with self.sessions() as session:
            existing = await self.records.get_by_key(session, tenant, key)
        if existing is None:
            return None
        if existing.fingerprint != fingerprint:
            raise DomainError(
                409,
                "IDEMPOTENCY_CONFLICT",
                "This Idempotency-Key was used with a different payload",
                "conflict",
            )
        return existing

    async def list_records(self, principal: Principal, subject_id: str | None) -> list[MemoryOut]:
        subject_ref = subject_ref_for(principal.tenant_id, subject_id) if subject_id else None
        async with self.sessions() as session:
            rows = await self.records.list_for(session, principal.tenant_id, subject_ref)
        return [to_memory_out(row) for row in rows]

    async def search(self, principal: Principal, body: SearchRequest) -> SearchOut:
        tenant = principal.tenant_id
        subject_ref = subject_ref_for(tenant, body.subject_id) if body.subject_id else None
        query_vector = await self.embedder.embed(body.query)
        async with self.sessions() as session:
            matches = await self.vectors.search(
                session, tenant, query_vector, body.top_k, subject_ref
            )
            hits: list[SearchHit] = []
            for record_id, distance in matches:
                row = await self.records.get(session, tenant, record_id)
                if row is not None:
                    hits.append(SearchHit(record=to_memory_out(row), distance=round(distance, 6)))
        return SearchOut(hits=hits)

    async def footprint(self, principal: Principal, subject_id: str) -> FootprintOut:
        tenant = principal.tenant_id
        subject_ref = subject_ref_for(tenant, subject_id)
        async with self.sessions() as session:
            counts = {
                name: await store.residue(session, tenant, subject_ref, [])
                for name, store in self.stores.items()
            }
            hold = await active_hold(session, tenant, subject_ref)
        return FootprintOut(
            subject_ref=subject_ref, stores=counts, active_legal_hold=hold is not None
        )

    # Retention policies

    async def rules(self, tenant: str) -> dict[str, RetentionRule]:
        async with self.sessions() as session:
            rows = (
                await session.execute(
                    select(RetentionPolicy).where(RetentionPolicy.tenant_id == tenant)
                )
            ).scalars()
            stored = {
                row.kind: RetentionRule(row.kind, row.max_age_days, row.version) for row in rows
            }
        return {kind: stored.get(kind, default_rule(kind)) for kind in KINDS}

    async def set_policy(self, principal: Principal, body: RetentionPolicyIn) -> RetentionPolicyOut:
        tenant = principal.tenant_id
        async with self.sessions() as session, session.begin():
            row = (
                await session.execute(
                    select(RetentionPolicy).where(
                        RetentionPolicy.tenant_id == tenant, RetentionPolicy.kind == body.kind
                    )
                )
            ).scalar_one_or_none()
            version = (row.version + 1) if row else 1
            if row is None:
                row = RetentionPolicy(tenant_id=tenant, kind=body.kind)
                session.add(row)
            row.max_age_days = body.max_age_days
            row.version = version
            row.updated_at = datetime.now(UTC)
            await session.flush()
            await append_event(
                session,
                tenant_id=tenant,
                event_type="retention.policy_set",
                actor=principal.caller_id,
                resource=f"retention:{body.kind}",
                outcome="applied",
                policy_version=f"retention:{body.kind}:v{version}",
                payload={"max_age_days": body.max_age_days, "version": version},
            )
        audit_events.labels("retention.policy_set").inc()
        return RetentionPolicyOut(
            kind=body.kind,
            max_age_days=body.max_age_days,
            version=version,
            updated_at=row.updated_at,
        )

    async def list_policies(self, principal: Principal) -> list[RetentionPolicyOut]:
        rules = await self.rules(principal.tenant_id)
        async with self.sessions() as session:
            stored = {
                row.kind: row
                for row in (
                    await session.execute(
                        select(RetentionPolicy).where(
                            RetentionPolicy.tenant_id == principal.tenant_id
                        )
                    )
                ).scalars()
            }
        now = datetime.now(UTC)
        return [
            RetentionPolicyOut(
                kind=kind,
                max_age_days=rule.max_age_days,
                version=rule.version,
                updated_at=stored[kind].updated_at if kind in stored else now,
            )
            for kind, rule in rules.items()
        ]

    async def sweep(self, principal: Principal) -> SweepOut:
        tenant = principal.tenant_id
        now = datetime.now(UTC)
        rules = await self.rules(tenant)
        async with self.sessions() as session:
            held = await held_subject_refs(session, tenant)
            evaluated = len(await self.records.list_for(session, tenant, None, limit=10_000))
            expired: list[tuple[str, str]] = []
            for kind, rule in rules.items():
                expired.extend(
                    await self.records.expired_ids(session, tenant, kind, cutoff_for(now, rule))
                )
        skipped = [pair for pair in expired if pair[1] in held]
        to_delete = [record_id for record_id, subject in expired if subject not in held]
        residue_total = 0
        deleted = 0
        if to_delete:
            ordered = [self.stores[name] for name in DELETION_ORDER]
            steps = await run_cascade(
                self.sessions,
                ordered,
                tenant_id=tenant,
                subject_ref=None,
                record_ids=to_delete,
                faults=FaultPlan("none", allowed=False),
                timeout_seconds=self.settings.store_timeout_seconds,
                max_attempts=self.settings.max_attempts,
                backoff_seconds=self.settings.backoff_seconds,
            )
            for step in steps:
                store_steps.labels(step.store, step.outcome).inc()
            residue = await measure_residue(
                self.sessions, ordered, tenant_id=tenant, subject_ref=None, record_ids=to_delete
            )
            residue_total = sum(residue.values())
            # Records still present after the cascade were not deleted; the rest were verified gone.
            deleted = len(to_delete) - residue[RecordStore.name]
        policy_versions = {kind: rule.version for kind, rule in rules.items()}
        for _ in skipped:
            policy_denials.labels("legal_hold_retention").inc()
        audit_seq = None
        async with self.sessions() as session, session.begin():
            event = await append_event(
                session,
                tenant_id=tenant,
                event_type="retention.swept",
                actor=principal.caller_id,
                resource="retention:sweep",
                outcome="verified" if residue_total == 0 else "incomplete",
                policy_version=",".join(f"{k}:v{v}" for k, v in sorted(policy_versions.items())),
                payload={
                    "expired": len(expired),
                    "deleted": deleted,
                    "skipped_held": len(skipped),
                    "residue_total": residue_total,
                },
            )
            audit_seq = event.tenant_seq
        audit_events.labels("retention.swept").inc()
        return SweepOut(
            evaluated=evaluated,
            expired=len(expired),
            deleted=deleted,
            skipped_held_subjects=len(skipped),
            residue_after=residue_total,
            policy_versions=policy_versions,
            audit_seq=audit_seq,
        )

    # Legal holds

    async def place_hold(self, principal: Principal, body: LegalHoldIn) -> LegalHoldOut:
        tenant = principal.tenant_id
        subject_ref = subject_ref_for(tenant, body.subject_id)
        async with self.sessions() as session, session.begin():
            hold = await place_hold(
                session,
                tenant_id=tenant,
                subject_ref=subject_ref,
                reason=body.reason,
                placed_by=principal.caller_id,
            )
            await append_event(
                session,
                tenant_id=tenant,
                event_type="legal_hold.placed",
                actor=principal.caller_id,
                resource=f"hold:{hold.id}",
                outcome="active",
                policy_version="legal-hold-v1",
                payload={"subject_ref": subject_ref, "reason": body.reason},
            )
        audit_events.labels("legal_hold.placed").inc()
        return self._hold_out(hold)

    async def release_hold(self, principal: Principal, hold_id: str) -> LegalHoldOut:
        tenant = principal.tenant_id
        async with self.sessions() as session, session.begin():
            hold = await release_hold(session, tenant_id=tenant, hold_id=hold_id)
            await append_event(
                session,
                tenant_id=tenant,
                event_type="legal_hold.released",
                actor=principal.caller_id,
                resource=f"hold:{hold.id}",
                outcome="released",
                policy_version="legal-hold-v1",
                payload={"subject_ref": hold.subject_ref},
            )
        audit_events.labels("legal_hold.released").inc()
        return self._hold_out(hold)

    async def list_holds(self, principal: Principal) -> list[LegalHoldOut]:
        async with self.sessions() as session:
            rows = (
                await session.execute(
                    select(LegalHold)
                    .where(LegalHold.tenant_id == principal.tenant_id)
                    .order_by(LegalHold.placed_at.desc())
                    .limit(100)
                )
            ).scalars()
            return [self._hold_out(row) for row in rows]

    @staticmethod
    def _hold_out(hold: LegalHold) -> LegalHoldOut:
        return LegalHoldOut(
            id=hold.id,
            subject_ref=hold.subject_ref,
            reason=hold.reason,
            placed_by=hold.placed_by,
            placed_at=hold.placed_at,
            released_at=hold.released_at,
        )


__all__ = ["KINDS", "MemoryService", "summarise", "to_memory_out"]
