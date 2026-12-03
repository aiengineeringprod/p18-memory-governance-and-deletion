"""Scope resolution: which records and derived copies belong to one data subject in one tenant.

The scope is computed before any deletion, stored on the erasure request, and shown in the UI.
Counts come from every store, so a copy that exists only in a derived store is still in scope.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import MemoryRecord
from ..stores.cache import RecallCacheStore
from ..stores.records import RecordStore
from ..stores.summaries import SummaryStore
from ..stores.vectors import VectorStore
from .legal_hold import active_hold


async def resolve_scope(
    session: AsyncSession,
    *,
    tenant_id: str,
    subject_ref: str,
    stores: dict[str, object],
) -> dict:
    record_ids = [
        row[0]
        for row in (
            await session.execute(
                select(MemoryRecord.id).where(
                    MemoryRecord.tenant_id == tenant_id, MemoryRecord.subject_ref == subject_ref
                )
            )
        ).all()
    ]
    counts: dict[str, int] = {}
    for name in (RecallCacheStore.name, SummaryStore.name, VectorStore.name, RecordStore.name):
        store = stores[name]
        counts[name] = await store.residue(session, tenant_id, subject_ref, [])  # type: ignore[attr-defined]
    hold = await active_hold(session, tenant_id, subject_ref)
    return {
        "record_ids": record_ids,
        "records_scoped": len(record_ids),
        "planned_by_store": counts,
        "legal_hold_active": hold is not None,
        "legal_hold_id": hold.id if hold else None,
        "deletion_order": [
            RecallCacheStore.name,
            SummaryStore.name,
            VectorStore.name,
            RecordStore.name,
        ],
    }
