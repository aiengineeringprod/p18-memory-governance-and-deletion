"""Store adapter for memory_summaries. A preview copy of content, so it is personal data too."""

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import MemorySummary
from .base import scope_condition


def _scope(tenant_id: str, subject_ref: str | None, record_ids: list[str]):
    return scope_condition(
        tenant_column=MemorySummary.tenant_id,
        subject_column=MemorySummary.subject_ref,
        id_column=MemorySummary.record_id,
        tenant_id=tenant_id,
        subject_ref=subject_ref,
        record_ids=record_ids,
    )


class SummaryStore:
    name = "memory_summaries"

    async def put(
        self, session: AsyncSession, tenant_id: str, record_id: str, subject_ref: str, summary: str
    ) -> None:
        session.add(
            MemorySummary(
                record_id=record_id, tenant_id=tenant_id, subject_ref=subject_ref, summary=summary
            )
        )
        await session.flush()

    async def delete(
        self, session: AsyncSession, tenant_id: str, subject_ref: str | None, record_ids: list[str]
    ) -> int:
        result = await session.execute(
            delete(MemorySummary).where(_scope(tenant_id, subject_ref, record_ids))
        )
        return result.rowcount or 0

    async def residue(
        self, session: AsyncSession, tenant_id: str, subject_ref: str | None, record_ids: list[str]
    ) -> int:
        result = await session.execute(
            select(func.count())
            .select_from(MemorySummary)
            .where(_scope(tenant_id, subject_ref, record_ids))
        )
        return int(result.scalar_one())
