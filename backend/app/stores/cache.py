"""Store adapter for recall_cache. A per-record cache that often outlives the source it copied."""

from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import RecallCacheEntry
from .base import scope_condition


def _scope(tenant_id: str, subject_ref: str | None, record_ids: list[str]):
    return scope_condition(
        tenant_column=RecallCacheEntry.tenant_id,
        subject_column=RecallCacheEntry.subject_ref,
        id_column=RecallCacheEntry.record_id,
        tenant_id=tenant_id,
        subject_ref=subject_ref,
        record_ids=record_ids,
    )


class RecallCacheStore:
    name = "recall_cache"

    async def put(
        self,
        session: AsyncSession,
        tenant_id: str,
        record_id: str,
        subject_ref: str,
        payload: dict[str, Any],
    ) -> None:
        session.add(
            RecallCacheEntry(
                cache_key=f"recall:{record_id}",
                tenant_id=tenant_id,
                subject_ref=subject_ref,
                record_id=record_id,
                payload=payload,
            )
        )
        await session.flush()

    async def delete(
        self, session: AsyncSession, tenant_id: str, subject_ref: str | None, record_ids: list[str]
    ) -> int:
        result = await session.execute(
            delete(RecallCacheEntry).where(_scope(tenant_id, subject_ref, record_ids))
        )
        return result.rowcount or 0

    async def residue(
        self, session: AsyncSession, tenant_id: str, subject_ref: str | None, record_ids: list[str]
    ) -> int:
        result = await session.execute(
            select(func.count())
            .select_from(RecallCacheEntry)
            .where(_scope(tenant_id, subject_ref, record_ids))
        )
        return int(result.scalar_one())
