"""Cascading delete across memory stores, with a deadline, bounded retries and unknown-outcome handling.

Order: derived copies first (recall cache, summaries, vectors), then the source record. Each store
delete runs in its own transaction under a per-attempt deadline.

Outcome rules per store:
- A clean delete reports deleted (or already_absent when nothing matched).
- A lost reply (StoreTimeout) is an unknown outcome. Deletes are idempotent, so the store is
  retried; if the retry succeeds the step is retried_ok, otherwise unknown_outcome.
- An unavailable store is retried with backoff and then reported as unavailable.
Verification (verification.py) decides whether the subject is actually gone; a step outcome
alone never proves erasure.
"""

import asyncio
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import async_sessionmaker

from ..stores.base import StoreTimeout, StoreUnavailable
from .faults import FaultPlan


@dataclass
class StepRecord:
    store: str
    outcome: str
    attempts: int
    deleted: int
    detail: str

    def as_dict(self) -> dict:
        return {
            "store": self.store,
            "outcome": self.outcome,
            "attempts": self.attempts,
            "deleted": self.deleted,
            "detail": self.detail,
        }


async def _attempt(
    sessions: async_sessionmaker,
    store,
    *,
    tenant_id: str,
    subject_ref: str | None,
    record_ids: list[str],
    faults: FaultPlan,
    attempt: int,
) -> int:
    decision = faults.decide(store.name, attempt)
    if decision == "unavailable":
        raise StoreUnavailable(store.name)
    async with sessions() as session, session.begin():
        deleted = await store.delete(session, tenant_id, subject_ref, record_ids)
    if decision == "lost_reply":
        raise StoreTimeout(deleted)
    return deleted


async def run_cascade(
    sessions: async_sessionmaker,
    stores: list,
    *,
    tenant_id: str,
    subject_ref: str | None,
    record_ids: list[str],
    faults: FaultPlan,
    timeout_seconds: float,
    max_attempts: int,
    backoff_seconds: float,
) -> list[StepRecord]:
    steps: list[StepRecord] = []
    for store in stores:
        deleted_total = 0
        attempts = 0
        unknown = False
        outcome = None
        detail = ""
        while attempts < max_attempts and outcome is None:
            attempts += 1
            try:
                deleted = await asyncio.wait_for(
                    _attempt(
                        sessions,
                        store,
                        tenant_id=tenant_id,
                        subject_ref=subject_ref,
                        record_ids=record_ids,
                        faults=faults,
                        attempt=attempts,
                    ),
                    timeout=timeout_seconds,
                )
                deleted_total += deleted
                if unknown:
                    outcome = "retried_ok"
                    detail = "Earlier reply was lost; the idempotent retry confirmed the state."
                else:
                    outcome = "deleted" if deleted else "already_absent"
                    detail = f"{deleted} row(s) removed."
            except StoreTimeout as exc:
                deleted_total += exc.deleted
                unknown = True
                detail = "Reply lost or deadline exceeded after a possible commit."
            except (TimeoutError, StoreUnavailable):
                if not unknown:
                    detail = "Store unavailable; no change confirmed."
                if attempts < max_attempts:
                    await asyncio.sleep(backoff_seconds * attempts)
        if outcome is None:
            outcome = "unknown_outcome" if unknown else "unavailable"
        steps.append(
            StepRecord(
                store=store.name,
                outcome=outcome,
                attempts=attempts,
                deleted=deleted_total,
                detail=detail,
            )
        )
    return steps
