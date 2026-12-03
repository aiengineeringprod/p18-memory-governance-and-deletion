"""Right-to-erasure workflow: request -> scope -> hold check -> cascade deletion -> verification -> receipt.

State machine (erasure_requests.status):
  scoped    -> executing -> completed                 (residue zero in every store)
  scoped    -> executing -> failed                    (residue remains; re-run after recovery)
  scoped|failed|blocked -> blocked                    (active legal hold; nothing is deleted)
  completed is terminal and returns the stored receipt on every later call.
"""
from __future__ import annotations  # defers annotations: a class in this module defines a method named list

import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from .config import Settings
from .contracts import (
    DomainError,
    ErasureOut,
    ErasureRequestIn,
    ErrorInfo,
    Phase,
    Principal,
    Receipt,
    StoreStep,
    canonical_json,
    sha256_text,
)
from .db import Database, ErasureRequest
from .governance.audit_chain import append_event
from .governance.erasure_cascade import run_cascade
from .governance.erasure_scope import resolve_scope
from .governance.faults import FaultPlan
from .governance.subject import subject_ref_for
from .governance.verification import measure_residue, receipt_hash
from .stores import DELETION_ORDER
from .telemetry import erasure_latency, erasure_outcomes, policy_denials, store_steps, tracer


def _phase(name: str, status: str, detail: str) -> dict[str, str]:
    return {"name": name, "status": status, "detail": detail}


def _to_out(row: ErasureRequest) -> ErasureOut:
    return ErasureOut(
        id=row.id,
        subject_ref=row.subject_ref,
        status=row.status,  # type: ignore[arg-type]
        reason=row.reason,
        scope=row.scope or {},
        phases=[Phase(**phase) for phase in row.phases or []],
        steps=[StoreStep(**step) for step in row.steps or []],
        receipt=Receipt(**row.receipt) if row.receipt else None,
        error=ErrorInfo(**row.error) if row.error else None,
        created_at=row.created_at,
        completed_at=row.completed_at,
    )


def _scope_summary(scope: dict[str, Any]) -> dict[str, Any]:
    return {
        "record_count": scope["records_scoped"],
        "planned_by_store": scope["planned_by_store"],
        "legal_hold_active": scope["legal_hold_active"],
        "legal_hold_id": scope["legal_hold_id"],
        "deletion_order": scope["deletion_order"],
    }


class ErasureService:
    def __init__(self, db: Database, stores: dict[str, object], settings: Settings):
        self.db = db
        self.sessions: async_sessionmaker = db.sessions
        self.stores = stores
        self.settings = settings

    async def create(
        self, principal: Principal, body: ErasureRequestIn, idempotency_key: str
    ) -> tuple[ErasureOut, bool]:
        tenant = principal.tenant_id
        subject_ref = subject_ref_for(tenant, body.subject_id)
        fingerprint = sha256_text(
            canonical_json({"subject_ref": subject_ref, "reason": body.reason})
        )
        async with self.sessions() as session:
            existing = (
                await session.execute(
                    select(ErasureRequest).where(
                        ErasureRequest.tenant_id == tenant,
                        ErasureRequest.idempotency_key == idempotency_key,
                    )
                )
            ).scalar_one_or_none()
        if existing is not None:
            if existing.fingerprint != fingerprint:
                raise DomainError(
                    409,
                    "IDEMPOTENCY_CONFLICT",
                    "This Idempotency-Key was used with a different payload",
                    "conflict",
                )
            return _to_out(existing), False
        try:
            return await self._create_new(
                principal, body, subject_ref, fingerprint, idempotency_key
            ), True
        except IntegrityError as exc:
            raise DomainError(
                409, "IDEMPOTENCY_CONFLICT", "Concurrent request with this key", "conflict"
            ) from exc

    async def _create_new(
        self,
        principal: Principal,
        body: ErasureRequestIn,
        subject_ref: str,
        fingerprint: str,
        idempotency_key: str,
    ) -> ErasureOut:
        tenant = principal.tenant_id
        now = datetime.now(UTC)
        async with self.sessions() as session, session.begin():
            scope = await resolve_scope(
                session, tenant_id=tenant, subject_ref=subject_ref, stores=self.stores
            )
            held = scope["legal_hold_active"]
            phases = [
                _phase("request", "done", "Accepted with a reason and the caller's tenant scope."),
                _phase(
                    "scope",
                    "done",
                    f"Resolved {scope['records_scoped']} record(s) and derived copies across "
                    f"{len(DELETION_ORDER)} stores.",
                ),
                _phase(
                    "hold_check",
                    "blocked" if held else "done",
                    "Active legal hold: erasure is blocked." if held else "No active legal hold.",
                ),
                _phase("deletion", "pending", "Not started."),
                _phase("verification", "pending", "Not started."),
                _phase("receipt", "pending", "Not issued."),
            ]
            error = None
            status = "scoped"
            if held:
                status = "blocked"
                error = {
                    "code": "LEGAL_HOLD_ACTIVE",
                    "message": "An active legal hold blocks erasure for this subject",
                    "category": "policy_denied",
                }
                policy_denials.labels("legal_hold_erasure").inc()
            row = ErasureRequest(
                id=str(uuid4()),
                tenant_id=tenant,
                subject_ref=subject_ref,
                reason=body.reason,
                requested_by=principal.caller_id,
                idempotency_key=idempotency_key,
                fingerprint=fingerprint,
                status=status,
                scope=_scope_summary(scope),
                phases=phases,
                steps=[],
                receipt=None,
                error=error,
                created_at=now,
                completed_at=None,
            )
            session.add(row)
            await session.flush()
            await append_event(
                session,
                tenant_id=tenant,
                event_type="erasure.requested",
                actor=principal.caller_id,
                resource=f"erasure:{row.id}",
                outcome=status,
                policy_version="erasure-v1",
                payload={"subject_ref": subject_ref, "records_scoped": scope["records_scoped"]},
            )
        return _to_out(row)

    async def get(self, principal: Principal, erasure_id: str) -> ErasureOut:
        async with self.sessions() as session:
            row = await self._load(session, principal.tenant_id, erasure_id)
        return _to_out(row)

    async def list(self, principal: Principal) -> list[ErasureOut]:
        async with self.sessions() as session:
            rows = (
                await session.execute(
                    select(ErasureRequest)
                    .where(ErasureRequest.tenant_id == principal.tenant_id)
                    .order_by(ErasureRequest.created_at.desc())
                    .limit(50)
                )
            ).scalars()
            return [_to_out(row) for row in rows]

    async def _load(self, session, tenant: str, erasure_id: str) -> ErasureRequest:
        row = (
            await session.execute(
                select(ErasureRequest).where(
                    ErasureRequest.tenant_id == tenant, ErasureRequest.id == erasure_id
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise DomainError(
                404, "ERASURE_NOT_FOUND", "No such erasure request in this tenant", "not_found"
            )
        return row

    async def execute(
        self, principal: Principal, erasure_id: str, fault_scenario: str
    ) -> ErasureOut:
        tenant = principal.tenant_id
        faults = FaultPlan(fault_scenario, allowed=self.settings.allow_fault_injection)
        started = time.monotonic()
        async with self.sessions() as session:
            row = await self._load(session, tenant, erasure_id)
            if row.status == "completed":
                return _to_out(row)
            scope = await resolve_scope(
                session, tenant_id=tenant, subject_ref=row.subject_ref, stores=self.stores
            )
            subject_ref = row.subject_ref
        if scope["legal_hold_active"]:
            return await self._block(principal, erasure_id, scope)

        await self._mark(erasure_id, tenant, status="executing")
        ordered = [self.stores[name] for name in DELETION_ORDER]
        record_ids = scope["record_ids"]
        with tracer.start_as_current_span("erasure.cascade") as span:
            span.set_attribute("erasure.records", len(record_ids))
            steps = await run_cascade(
                self.sessions,
                ordered,
                tenant_id=tenant,
                subject_ref=subject_ref,
                record_ids=record_ids,
                faults=faults,
                timeout_seconds=self.settings.store_timeout_seconds,
                max_attempts=self.settings.max_attempts,
                backoff_seconds=self.settings.backoff_seconds,
            )
        residue = await measure_residue(
            self.sessions, ordered, tenant_id=tenant, subject_ref=subject_ref, record_ids=record_ids
        )
        residue_total = sum(residue.values())
        verified = residue_total == 0
        retried = [step.store for step in steps if step.attempts > 1]
        for step in steps:
            store_steps.labels(step.store, step.outcome).inc()

        receipt_id = str(uuid4())
        body = {
            "receipt_id": receipt_id,
            "subject_ref": subject_ref,
            "verified": verified,
            "residue_total": residue_total,
            "records_scoped": len(record_ids),
            "stores": {
                step.store: {"deleted": step.deleted, "residue_after": residue[step.store]}
                for step in steps
            },
        }
        digest = receipt_hash(body)
        completed_at = datetime.now(UTC)
        deletion_detail = (
            f"{len(steps)} store steps finished, {sum(s.deleted for s in steps)} rows removed."
        )
        if retried:
            deletion_detail += f" Retried after a lost reply: {', '.join(retried)}."
        verification = (
            _phase("verification", "done", "Residue is zero in every store.")
            if verified
            else _phase(
                "verification",
                "failed",
                "Residue remains in: " + ", ".join(k for k, v in residue.items() if v) + ".",
            )
        )
        async with self.sessions() as session, session.begin():
            event = await append_event(
                session,
                tenant_id=tenant,
                event_type="erasure.completed" if verified else "erasure.failed",
                actor=principal.caller_id,
                resource=f"erasure:{erasure_id}",
                outcome="verified" if verified else "incomplete",
                policy_version="erasure-v1",
                payload={
                    "receipt_hash": digest,
                    "residue_total": residue_total,
                    "steps": len(steps),
                },
            )
            receipt = {
                **body,
                "receipt_hash": digest,
                "audit_seq": event.tenant_seq,
                "completed_at": completed_at.isoformat(),
            }
            row = await self._load(session, tenant, erasure_id)
            row.status = "completed" if verified else "failed"
            row.scope = {**row.scope, "record_count": len(record_ids)}
            row.phases = [
                _phase("request", "done", "Accepted with a reason and the caller's tenant scope."),
                _phase("scope", "done", f"Resolved {len(record_ids)} record(s) before deletion."),
                _phase("hold_check", "done", "No active legal hold."),
                _phase("deletion", "done" if verified else "failed", deletion_detail),
                verification,
                _phase(
                    "receipt",
                    "done" if verified else "failed",
                    f"Receipt {receipt_id[:8]} with audit seq {event.tenant_seq}.",
                ),
            ]
            row.steps = [step.as_dict() | {"residue_after": residue[step.store]} for step in steps]
            row.receipt = receipt
            row.error = (
                None
                if verified
                else {
                    "code": "DELETION_INCOMPLETE",
                    "message": "Residue remains in at least one store. Re-run erasure after recovery.",
                    "category": "dependency_unavailable",
                }
            )
            row.completed_at = completed_at
        erasure_outcomes.labels(row.status).inc()
        erasure_latency.observe(time.monotonic() - started)
        return _to_out(row)

    async def _block(
        self, principal: Principal, erasure_id: str, scope: dict[str, Any]
    ) -> ErasureOut:
        policy_denials.labels("legal_hold_erasure").inc()
        async with self.sessions() as session, session.begin():
            row = await self._load(session, principal.tenant_id, erasure_id)
            row.status = "blocked"
            row.scope = _scope_summary(scope)
            row.error = {
                "code": "LEGAL_HOLD_ACTIVE",
                "message": "An active legal hold blocks erasure for this subject",
                "category": "policy_denied",
            }
            phases = [dict(phase) for phase in row.phases or []]
            for phase in phases:
                if phase["name"] == "hold_check":
                    phase.update(status="blocked", detail="Active legal hold: nothing was deleted.")
            row.phases = phases
            await append_event(
                session,
                tenant_id=principal.tenant_id,
                event_type="erasure.blocked",
                actor=principal.caller_id,
                resource=f"erasure:{erasure_id}",
                outcome="denied",
                policy_version="legal-hold-v1",
                payload={"legal_hold_id": scope["legal_hold_id"]},
            )
        erasure_outcomes.labels("blocked").inc()
        return _to_out(row)

    async def _mark(self, erasure_id: str, tenant: str, *, status: str) -> None:
        async with self.sessions() as session, session.begin():
            row = await self._load(session, tenant, erasure_id)
            row.status = status
