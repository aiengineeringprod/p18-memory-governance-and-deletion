"""Versioned request, response and error contracts for P18.

Tenant identity is never accepted from the request body. Every model forbids extra fields, so a
body that tries to smuggle tenant_id or role is rejected with a validation error.
"""

import hashlib
import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

CONTRACT_VERSION = "p18.v1"

MemoryKind = Literal["preference", "conversation_note", "profile_fact", "document_excerpt"]
ConsentBasis = Literal["consent", "contract", "legal_obligation", "legitimate_interest"]
Role = Literal["engineer", "governance"]
FaultScenario = Literal["none", "vector_timeout_once", "cache_unavailable"]
ErasureStatus = Literal["scoped", "executing", "blocked", "failed", "completed"]
StepOutcome = Literal["deleted", "already_absent", "retried_ok", "unknown_outcome", "unavailable"]

# category -> (retryable, HTTP status, meaning). Categories cover the PRD error taxonomy.
ERROR_TAXONOMY: dict[str, tuple[bool, int, str]] = {
    "validation": (False, 422, "The request shape or a policy input is invalid. Fix and resend."),
    "authentication": (False, 401, "No valid X-API-Key was presented."),
    "authorization": (False, 403, "The credential's role or tenant does not allow this action."),
    "not_found": (False, 404, "The resource does not exist inside this tenant."),
    "conflict": (
        False,
        409,
        "Idempotency key reused with a different payload, or a state conflict.",
    ),
    "policy_denied": (False, 423, "A governance rule blocks the action, such as a legal hold."),
    "rate_limit": (True, 429, "Capacity is exhausted. Retry later with backoff."),
    "dependency_timeout": (True, 504, "A store or provider missed its deadline. Safe to retry."),
    "dependency_unavailable": (True, 503, "A dependency is unavailable. Nothing was confirmed."),
    "unknown_remote_outcome": (False, 502, "The outcome is unknown. Reconcile before acting."),
    "internal": (False, 500, "Unexpected local failure. See logs by request_id."),
}


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str = Field(min_length=1, max_length=80)
    caller_id: str = Field(min_length=1, max_length=80)
    role: Role


class ErrorInfo(BaseModel):
    code: str
    message: str
    category: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorInfo
    request_id: str


class TaxonomyEntry(BaseModel):
    category: str
    retryable: bool
    http_status: int
    meaning: str


class DomainError(Exception):
    def __init__(self, status: int, code: str, message: str, category: str = "validation"):
        self.status = status
        self.code = code
        self.message = message
        self.category = category
        super().__init__(f"{category}:{code}")


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class MemoryWrite(BaseModel):
    """One memory record with the consent basis that allows it to be kept."""

    model_config = ConfigDict(extra="forbid")

    subject_id: str = Field(min_length=1, max_length=120, examples=["subject-0042"])
    kind: MemoryKind
    content: str = Field(
        min_length=1,
        max_length=2000,
        description="Untrusted user content. Stored as data, never executed or obeyed.",
    )
    consent_basis: ConsentBasis
    consent_reference: str = Field(min_length=3, max_length=120, examples=["cr-2026-0042"])
    purpose: str = Field(min_length=5, max_length=200)

    def fingerprint(self) -> str:
        return sha256_text(canonical_json(self.model_dump(mode="json")))


class MemoryOut(BaseModel):
    id: str
    subject_ref: str
    kind: str
    content: str
    consent_basis: str
    consent_reference: str
    purpose: str
    content_sha256: str
    created_at: datetime
    untrusted_content: bool = True


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=500)
    subject_id: str | None = Field(default=None, min_length=1, max_length=120)
    top_k: int = Field(default=5, ge=1, le=10)


class SearchHit(BaseModel):
    record: MemoryOut
    distance: float


class SearchOut(BaseModel):
    hits: list[SearchHit]


class RetentionPolicyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: MemoryKind
    max_age_days: int = Field(ge=1, le=3650)


class RetentionPolicyOut(BaseModel):
    kind: str
    max_age_days: int
    version: int
    updated_at: datetime


class SweepOut(BaseModel):
    evaluated: int
    expired: int
    deleted: int
    skipped_held_subjects: int
    residue_after: int
    policy_versions: dict[str, int]
    audit_seq: int | None


class LegalHoldIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_id: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=5, max_length=200)


class LegalHoldOut(BaseModel):
    id: str
    subject_ref: str
    reason: str
    placed_by: str
    placed_at: datetime
    released_at: datetime | None


class FootprintOut(BaseModel):
    subject_ref: str
    stores: dict[str, int]
    active_legal_hold: bool


class ErasureRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_id: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=5, max_length=200, examples=["Data subject erasure request"])


class ErasureExecuteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fault_scenario: FaultScenario = "none"


class Phase(BaseModel):
    name: str
    status: str
    detail: str


class StoreStep(BaseModel):
    store: str
    outcome: StepOutcome
    attempts: int
    deleted: int
    residue_after: int
    detail: str


class Receipt(BaseModel):
    receipt_id: str
    subject_ref: str
    verified: bool
    residue_total: int
    records_scoped: int
    stores: dict[str, dict[str, int]]
    receipt_hash: str
    audit_seq: int | None
    completed_at: datetime


class ErasureOut(BaseModel):
    id: str
    subject_ref: str
    status: ErasureStatus
    reason: str
    scope: dict[str, Any]
    phases: list[Phase]
    steps: list[StoreStep]
    receipt: Receipt | None
    error: ErrorInfo | None
    created_at: datetime
    completed_at: datetime | None


class AuditEventOut(BaseModel):
    tenant_seq: int
    event_type: str
    actor: str
    resource: str
    outcome: str
    policy_version: str
    occurred_at: str
    payload: dict[str, Any]
    prev_hash: str
    event_hash: str


class AuditVerifyOut(BaseModel):
    tenant_id: str
    events_checked: int
    valid: bool
    first_broken_seq: int | None
    head_hash: str
