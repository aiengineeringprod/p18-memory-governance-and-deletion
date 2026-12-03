"""Store adapter for memory_vectors (pgvector). Derived data: erased with its record."""

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import MemoryVector
from .base import scope_condition


def _scope(tenant_id: str, subject_ref: str | None, record_ids: list[str]):
    return scope_condition(
        tenant_column=MemoryVector.tenant_id,
        subject_column=MemoryVector.subject_ref,
        id_column=MemoryVector.record_id,
        tenant_id=tenant_id,
        subject_ref=subject_ref,
        record_ids=record_ids,
    )


class VectorStore:
    name = "memory_vectors"

    async def put(
        self,
        session: AsyncSession,
        tenant_id: str,
        record_id: str,
        subject_ref: str,
        embedding: list[float],
    ) -> None:
        session.add(
            MemoryVector(
                record_id=record_id,
                tenant_id=tenant_id,
                subject_ref=subject_ref,
                embedding=embedding,
            )
        )
        await session.flush()

    async def search(
        self,
        session: AsyncSession,
        tenant_id: str,
        query_embedding: list[float],
        top_k: int,
        subject_ref: str | None,
    ) -> list[tuple[str, float]]:
        distance = MemoryVector.embedding.cosine_distance(query_embedding).label("distance")
        query = select(MemoryVector.record_id, distance).where(MemoryVector.tenant_id == tenant_id)
        if subject_ref:
            query = query.where(MemoryVector.subject_ref == subject_ref)
        rows = await session.execute(query.order_by(distance).limit(top_k))
        return [(row[0], float(row[1])) for row in rows.all()]

    async def delete(
        self, session: AsyncSession, tenant_id: str, subject_ref: str | None, record_ids: list[str]
    ) -> int:
        result = await session.execute(
            delete(MemoryVector).where(_scope(tenant_id, subject_ref, record_ids))
        )
        return result.rowcount or 0

    async def residue(
        self, session: AsyncSession, tenant_id: str, subject_ref: str | None, record_ids: list[str]
    ) -> int:
        result = await session.execute(
            select(func.count())
            .select_from(MemoryVector)
            .where(_scope(tenant_id, subject_ref, record_ids))
        )
        return int(result.scalar_one())
