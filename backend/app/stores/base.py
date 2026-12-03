"""Store adapter contract. One adapter per memory store; each knows how to delete and count its rows.

Two failure types matter to erasure:
- StoreUnavailable: the delete was not performed. Safe to retry.
- StoreTimeout: the delete may have committed but the reply was lost. Deletes are idempotent, so
  a retry is safe, and verification decides the final outcome.
"""

from typing import Any, Protocol

from sqlalchemy import ColumnElement, and_, false, or_
from sqlalchemy.ext.asyncio import AsyncSession


class StoreUnavailable(Exception):
    """The store refused or failed before any change was committed."""


class StoreTimeout(Exception):
    """The store call missed its deadline after a commit may have happened."""

    def __init__(self, deleted: int):
        self.deleted = deleted
        super().__init__("store reply lost")


def scope_condition(
    *,
    tenant_column: Any,
    subject_column: Any,
    id_column: Any,
    tenant_id: str,
    subject_ref: str | None,
    record_ids: list[str],
) -> ColumnElement[bool]:
    """Tenant-bound predicate: rows for the subject, or for the listed record ids. Never tenant-free."""
    clauses: list[ColumnElement[bool]] = []
    if subject_ref:
        clauses.append(subject_column == subject_ref)
    if record_ids:
        clauses.append(id_column.in_(record_ids))
    if not clauses:
        return false()
    return and_(tenant_column == tenant_id, or_(*clauses))


class StoreAdapter(Protocol):
    name: str

    async def delete(
        self,
        session: AsyncSession,
        tenant_id: str,
        subject_ref: str | None,
        record_ids: list[str],
    ) -> int: ...

    async def residue(
        self,
        session: AsyncSession,
        tenant_id: str,
        subject_ref: str | None,
        record_ids: list[str],
    ) -> int: ...
