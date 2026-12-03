"""Store adapter for memory_records, the source of truth. Also owns idempotent inserts."""

from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import MemoryRecord
from .base import scope_condition


def _scope(tenant_id: str, subject_ref: str | None, record_ids: list[str]):
    return scope_condition(
        tenant_column=MemoryRecord.tenant_id,
        subject_column=MemoryRecord.subject_ref,
        id_column=MemoryRecord.id,
        tenant_id=tenant_id,
        subject_ref=subject_ref,
        record_ids=record_ids,
    )


class RecordStore:
    name = "memory_records"

    async def insert(self, session: AsyncSession, row: MemoryRecord) -> None:
        session.add(row)
        await session.flush()

    async def get_by_key(
        self, session: AsyncSession, tenant_id: str, idempotency_key: str
    ) -> MemoryRecord | None:
        return (
            await session.execute(
                select(MemoryRecord).where(
                    MemoryRecord.tenant_id == tenant_id,
                    MemoryRecord.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()

    async def get(
        self, session: AsyncSession, tenant_id: str, record_id: str
    ) -> MemoryRecord | None:
        return (
            await session.execute(
                select(MemoryRecord).where(
                    MemoryRecord.tenant_id == tenant_id, MemoryRecord.id == record_id
                )
            )
        ).scalar_one_or_none()

    async def list_for(
        self, session: AsyncSession, tenant_id: str, subject_ref: str | None, limit: int = 50
    ) -> list[MemoryRecord]:
        query = select(MemoryRecord).where(MemoryRecord.tenant_id == tenant_id)
        if subject_ref:
            query = query.where(MemoryRecord.subject_ref == subject_ref)
        result = await session.execute(query.order_by(MemoryRecord.created_at.desc()).limit(limit))
        return list(result.scalars())

    async def expired_ids(
        self, session: AsyncSession, tenant_id: str, kind: str, cutoff: datetime
    ) -> list[tuple[str, str]]:
        """(record_id, subject_ref) for records of one kind created before the cutoff."""
        rows = await session.execute(
            select(MemoryRecord.id, MemoryRecord.subject_ref).where(
                MemoryRecord.tenant_id == tenant_id,
                MemoryRecord.kind == kind,
                MemoryRecord.created_at <= cutoff,
            )
        )
        return [(row[0], row[1]) for row in rows.all()]

    async def delete(
        self, session: AsyncSession, tenant_id: str, subject_ref: str | None, record_ids: list[str]
    ) -> int:
        result = await session.execute(
            delete(MemoryRecord).where(_scope(tenant_id, subject_ref, record_ids))
        )
        return result.rowcount or 0

    async def residue(
        self, session: AsyncSession, tenant_id: str, subject_ref: str | None, record_ids: list[str]
    ) -> int:
        result = await session.execute(
            select(func.count())
            .select_from(MemoryRecord)
            .where(_scope(tenant_id, subject_ref, record_ids))
        )
        return int(result.scalar_one())
