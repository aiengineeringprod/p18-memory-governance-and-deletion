"""Legal hold rule: an active hold on a subject blocks erasure and retention deletion for that subject.

Holds are placed and released by governance principals only. Releasing a hold does not delete
anything; it only lets a later erasure or sweep proceed.
"""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..contracts import DomainError
from ..db import LegalHold


async def active_hold(session: AsyncSession, tenant_id: str, subject_ref: str) -> LegalHold | None:
    return (
        await session.execute(
            select(LegalHold)
            .where(
                LegalHold.tenant_id == tenant_id,
                LegalHold.subject_ref == subject_ref,
                LegalHold.released_at.is_(None),
            )
            .limit(1)
        )
    ).scalar_one_or_none()


async def held_subject_refs(session: AsyncSession, tenant_id: str) -> set[str]:
    rows = await session.execute(
        select(LegalHold.subject_ref).where(
            LegalHold.tenant_id == tenant_id, LegalHold.released_at.is_(None)
        )
    )
    return {row[0] for row in rows.all()}


async def place_hold(
    session: AsyncSession, *, tenant_id: str, subject_ref: str, reason: str, placed_by: str
) -> LegalHold:
    if await active_hold(session, tenant_id, subject_ref) is not None:
        raise DomainError(
            409, "HOLD_ALREADY_ACTIVE", "This subject already has an active hold", "conflict"
        )
    hold = LegalHold(
        id=str(uuid4()),
        tenant_id=tenant_id,
        subject_ref=subject_ref,
        reason=reason,
        placed_by=placed_by,
        placed_at=datetime.now(UTC),
        released_at=None,
    )
    session.add(hold)
    await session.flush()
    return hold


async def release_hold(session: AsyncSession, *, tenant_id: str, hold_id: str) -> LegalHold:
    hold = (
        await session.execute(
            select(LegalHold).where(LegalHold.tenant_id == tenant_id, LegalHold.id == hold_id)
        )
    ).scalar_one_or_none()
    if hold is None:
        raise DomainError(404, "HOLD_NOT_FOUND", "No such legal hold in this tenant", "not_found")
    if hold.released_at is None:
        hold.released_at = datetime.now(UTC)
        await session.flush()
    return hold
