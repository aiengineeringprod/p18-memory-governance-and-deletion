import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Body, Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from .config import Settings
from .contracts import (
    CONTRACT_VERSION,
    ERROR_TAXONOMY,
    AuditEventOut,
    AuditVerifyOut,
    DomainError,
    ErasureExecuteIn,
    ErasureOut,
    ErasureRequestIn,
    ErrorResponse,
    FootprintOut,
    LegalHoldIn,
    LegalHoldOut,
    MemoryOut,
    MemoryWrite,
    Principal,
    RetentionPolicyIn,
    RetentionPolicyOut,
    SearchOut,
    SearchRequest,
    SweepOut,
    TaxonomyEntry,
)
from .db import AuditEvent, Database
from .embeddings import build_embedder
from .erasure_service import ErasureService
from .governance.audit_chain import verify_chain
from .service import MemoryService
from .stores import build_stores
from .telemetry import configure_tracing, policy_denials

logger = logging.getLogger("p18")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)
VERSION = "1.0.0"

SOURCE_MODULES = {
    "contracts": "contracts.py",
    "db": "db.py",
    "service": "service.py",
    "erasure_service": "erasure_service.py",
    "audit_chain": "governance/audit_chain.py",
    "retention": "governance/retention.py",
    "legal_hold": "governance/legal_hold.py",
    "consent": "governance/consent.py",
    "faults": "governance/faults.py",
    "erasure_scope": "governance/erasure_scope.py",
    "erasure_cascade": "governance/erasure_cascade.py",
    "verification": "governance/verification.py",
    "store_base": "stores/base.py",
    "records": "stores/records.py",
    "vectors": "stores/vectors.py",
    "summaries": "stores/summaries.py",
    "cache": "stores/cache.py",
    "embeddings_fixture": "embeddings/fixture.py",
    "main": "main.py",
}


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError(401, "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key", "authentication")


Identity = Annotated[Principal, Depends(authenticate)]
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\w.-]+$")
]


def require_governance(principal: Principal) -> Principal:
    if principal.role != "governance":
        policy_denials.labels("governance_role_required").inc()
        raise DomainError(
            403,
            "GOVERNANCE_ROLE_REQUIRED",
            "This action needs a governance credential",
            "authorization",
        )
    return principal


def governance_dependency(principal: Identity) -> Principal:
    return require_governance(principal)


Governance = Annotated[Principal, Depends(governance_dependency)]


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        app.state.settings = configured
        app.state.db = Database(configured.database_url)
        app.state.stores = build_stores()
        app.state.embedder = build_embedder(configured)
        app.state.memory = MemoryService(
            app.state.db, app.state.stores, app.state.embedder, configured
        )
        app.state.erasure = ErasureService(app.state.db, app.state.stores, configured)
        tracing = configure_tracing()
        try:
            await app.state.db.initialize()
            yield
        finally:
            await app.state.db.close()
            await app.state.embedder.aclose()
            if tracing:
                tracing.shutdown()

    app = FastAPI(
        title="P18 | Memory Governance and Deletion",
        version=VERSION,
        description=(
            "Consented memory records with retention policies, legal holds, right-to-erasure that cascades "
            "across every memory store and returns a verification receipt, and a per-tenant SHA-256 hash-chained "
            "audit log. Tenant comes from the X-API-Key credential, never from the body. Governance operations "
            "need a governance credential. Mutating writes take Idempotency-Key. Errors use one shape: "
            "error.code, error.message and request_id."
        ),
        lifespan=lifespan,
        responses={
            code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 423, 429, 500, 503)
        },
        swagger_ui_parameters={"persistAuthorization": False},
        openapi_tags=[
            {
                "name": "Memory",
                "description": "Consented writes, recall and the subject footprint.",
            },
            {"name": "Retention", "description": "Versioned retention policies and sweeps."},
            {
                "name": "Legal Holds",
                "description": "Holds that block erasure and retention deletion.",
            },
            {
                "name": "Erasure",
                "description": "Right-to-erasure: scope, cascade deletion and receipts.",
            },
            {"name": "Audit", "description": "Hash-chained audit events and chain verification."},
            {"name": "Contracts", "description": "Error taxonomy and contract version."},
            {"name": "Operations", "description": "Health, readiness and metrics."},
            {"name": "Knowledge", "description": "Allowlisted learning source."},
            {"name": "Session", "description": "Authenticated identity."},
        ],
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_response(
        request: Request, status: int, code: str, message: str, category: str | None = None
    ):
        return JSONResponse(
            status_code=status,
            content={
                "error": {"code": code, "message": message, "category": category},
                "request_id": getattr(request.state, "request_id", str(uuid4())),
            },
        )

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        logger.warning("request_rejected code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, exc.status, exc.code, exc.message, exc.category)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo request input: memory content is user data.
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())
        logger.warning("validation_rejected request_id=%s", request.state.request_id)
        return error_response(
            request, 422, "VALIDATION_FAILED", f"Invalid fields: {fields}", "validation"
        )

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error(
            "request_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id
        )
        return error_response(
            request, 500, "INTERNAL_FAILURE", "See server logs using request_id", "internal"
        )

    @app.get("/health/live", tags=["Operations"], summary="Process liveness")
    async def live() -> dict[str, str]:
        return {"status": "alive", "version": VERSION, "contract": CONTRACT_VERSION}

    @app.get("/health/ready", tags=["Operations"], summary="Database readiness")
    async def ready(request: Request) -> dict[str, str]:
        try:
            await request.app.state.db.ready()
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            logger.error("readiness_failed type=%s", type(exc).__name__)
            raise DomainError(
                503, "DATABASE_UNAVAILABLE", "Database is not ready", "dependency_unavailable"
            ) from exc
        return {"status": "ready"}

    @app.get("/api/v1/session", tags=["Session"], summary="Authenticated identity")
    async def session(principal: Identity) -> Principal:
        return principal

    @app.get(
        "/api/v1/taxonomy",
        response_model=list[TaxonomyEntry],
        tags=["Contracts"],
        summary="Normalised error taxonomy",
    )
    async def taxonomy(principal: Identity) -> list[TaxonomyEntry]:
        return [
            TaxonomyEntry(
                category=category, retryable=retryable, http_status=status, meaning=meaning
            )
            for category, (retryable, status, meaning) in ERROR_TAXONOMY.items()
        ]

    @app.get("/metrics", tags=["Operations"], summary="Governance-only Prometheus metrics")
    async def metrics(principal: Identity) -> Response:
        require_governance(principal)
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    @app.post(
        "/api/v1/memories",
        response_model=MemoryOut,
        status_code=201,
        tags=["Memory"],
        summary="Store one consented memory record",
        description=(
            "Validates the consent basis and its reference, then writes the record, its vector, summary and recall "
            "cache in one transaction, with an audit event. Returns 201 for a new record and 200 when the same "
            "Idempotency-Key and payload are replayed. Returns 409 when the key is reused with a different payload."
        ),
    )
    async def create_memory(
        body: Annotated[
            MemoryWrite,
            Body(
                openapi_examples={
                    "consented_preference": {
                        "summary": "Consent-based preference",
                        "value": {
                            "subject_id": "subject-0042",
                            "kind": "preference",
                            "content": "Prefers weekly summaries by email.",
                            "consent_basis": "consent",
                            "consent_reference": "cr-2026-0042",
                            "purpose": "Personalise the weekly digest",
                        },
                    }
                }
            ),
        ],
        request: Request,
        response: Response,
        principal: Identity,
        idempotency_key: IdempotencyKey,
    ) -> MemoryOut:
        record, created = await request.app.state.memory.write(principal, body, idempotency_key)
        if not created:
            response.status_code = 200
        return record

    @app.get(
        "/api/v1/memories",
        response_model=list[MemoryOut],
        tags=["Memory"],
        summary="List memory records",
    )
    async def list_memories(
        request: Request, principal: Identity, subject_id: str | None = None
    ) -> list[MemoryOut]:
        return await request.app.state.memory.list_records(principal, subject_id)

    @app.post(
        "/api/v1/memories/search",
        response_model=SearchOut,
        tags=["Memory"],
        summary="Semantic recall within the tenant",
    )
    async def search_memories(
        body: SearchRequest, request: Request, principal: Identity
    ) -> SearchOut:
        return await request.app.state.memory.search(principal, body)

    @app.get(
        "/api/v1/subjects/{subject_id}/footprint",
        response_model=FootprintOut,
        tags=["Memory"],
        summary="Copies of one subject's data in every store",
    )
    async def footprint(subject_id: str, request: Request, principal: Identity) -> FootprintOut:
        return await request.app.state.memory.footprint(principal, subject_id)

    @app.get(
        "/api/v1/retention-policies",
        response_model=list[RetentionPolicyOut],
        tags=["Retention"],
        summary="Retention policies in force",
    )
    async def list_policies(request: Request, principal: Identity) -> list[RetentionPolicyOut]:
        return await request.app.state.memory.list_policies(principal)

    @app.post(
        "/api/v1/retention-policies",
        response_model=RetentionPolicyOut,
        status_code=201,
        tags=["Retention"],
        summary="Set a retention policy (new version)",
    )
    async def set_policy(
        body: RetentionPolicyIn, request: Request, principal: Identity
    ) -> RetentionPolicyOut:
        return await request.app.state.memory.set_policy(require_governance(principal), body)

    @app.post(
        "/api/v1/retention/sweep",
        response_model=SweepOut,
        tags=["Retention"],
        summary="Delete expired records, skipping held subjects",
    )
    async def sweep(request: Request, principal: Governance) -> SweepOut:
        return await request.app.state.memory.sweep(principal)

    @app.get(
        "/api/v1/legal-holds",
        response_model=list[LegalHoldOut],
        tags=["Legal Holds"],
        summary="Legal holds in this tenant",
    )
    async def list_holds(request: Request, principal: Identity) -> list[LegalHoldOut]:
        return await request.app.state.memory.list_holds(principal)

    @app.post(
        "/api/v1/legal-holds",
        response_model=LegalHoldOut,
        status_code=201,
        tags=["Legal Holds"],
        summary="Place a legal hold on a subject",
    )
    async def place_hold(
        body: LegalHoldIn, request: Request, principal: Governance
    ) -> LegalHoldOut:
        return await request.app.state.memory.place_hold(principal, body)

    @app.post(
        "/api/v1/legal-holds/{hold_id}/release",
        response_model=LegalHoldOut,
        tags=["Legal Holds"],
        summary="Release a legal hold (deletes nothing)",
    )
    async def release_hold(hold_id: UUID, request: Request, principal: Governance) -> LegalHoldOut:
        return await request.app.state.memory.release_hold(principal, str(hold_id))

    @app.get(
        "/api/v1/erasure-requests",
        response_model=list[ErasureOut],
        tags=["Erasure"],
        summary="Recent erasure requests",
    )
    async def list_erasures(request: Request, principal: Identity) -> list[ErasureOut]:
        return await request.app.state.erasure.list(principal)

    @app.post(
        "/api/v1/erasure-requests",
        response_model=ErasureOut,
        status_code=201,
        tags=["Erasure"],
        summary="Open an erasure request and resolve its scope",
        description="Resolves every record and derived copy for the subject. Deletes nothing yet. Returns 200 on replay of the same key.",
    )
    async def create_erasure(
        body: ErasureRequestIn,
        request: Request,
        response: Response,
        principal: Governance,
        idempotency_key: IdempotencyKey,
    ) -> ErasureOut:
        result, created = await request.app.state.erasure.create(principal, body, idempotency_key)
        if not created:
            response.status_code = 200
        return result

    @app.get(
        "/api/v1/erasure-requests/{erasure_id}",
        response_model=ErasureOut,
        tags=["Erasure"],
        summary="Read an erasure request, its steps and receipt",
    )
    async def get_erasure(erasure_id: UUID, request: Request, principal: Identity) -> ErasureOut:
        return await request.app.state.erasure.get(principal, str(erasure_id))

    @app.post(
        "/api/v1/erasure-requests/{erasure_id}/execute",
        response_model=ErasureOut,
        tags=["Erasure"],
        summary="Run the cascade deletion and verify it",
        description=(
            "Deletes across recall cache, summaries, vectors and records, then counts residue in every store. "
            "Completed requests return their stored receipt. Blocked requests delete nothing. fault_scenario is "
            "honoured only when ALLOW_FAULT_INJECTION is enabled; otherwise it returns 403."
        ),
    )
    async def execute_erasure(
        erasure_id: UUID, body: ErasureExecuteIn, request: Request, principal: Governance
    ) -> ErasureOut:
        return await request.app.state.erasure.execute(
            principal, str(erasure_id), body.fault_scenario
        )

    @app.get(
        "/api/v1/audit/events",
        response_model=list[AuditEventOut],
        tags=["Audit"],
        summary="Recent audit events for this tenant",
    )
    async def audit_events(request: Request, principal: Governance) -> list[AuditEventOut]:
        async with request.app.state.db.sessions() as session:
            rows = (
                await session.execute(
                    select(AuditEvent)
                    .where(AuditEvent.tenant_id == principal.tenant_id)
                    .order_by(AuditEvent.tenant_seq.desc())
                    .limit(100)
                )
            ).scalars()
            return [
                AuditEventOut(
                    tenant_seq=row.tenant_seq,
                    event_type=row.event_type,
                    actor=row.actor,
                    resource=row.resource,
                    outcome=row.outcome,
                    policy_version=row.policy_version,
                    occurred_at=row.occurred_at,
                    payload=row.payload,
                    prev_hash=row.prev_hash,
                    event_hash=row.event_hash,
                )
                for row in rows
            ]

    @app.get(
        "/api/v1/audit/verify",
        response_model=AuditVerifyOut,
        tags=["Audit"],
        summary="Verify the tenant's hash chain",
    )
    async def audit_verify(request: Request, principal: Governance) -> AuditVerifyOut:
        async with request.app.state.db.sessions() as session:
            result = await verify_chain(session, principal.tenant_id)
        return AuditVerifyOut(
            tenant_id=principal.tenant_id,
            events_checked=result.events_checked,
            valid=result.valid,
            first_broken_seq=result.first_broken_seq,
            head_hash=result.head_hash,
        )

    @app.get("/api/v1/code/{module}", tags=["Knowledge"], summary="Allowlisted learning source")
    async def code(module: str, principal: Identity) -> dict[str, str]:
        if module not in SOURCE_MODULES:
            raise DomainError(
                404, "MODULE_NOT_FOUND", f"Choose one of: {', '.join(SOURCE_MODULES)}", "not_found"
            )
        path = Path(__file__).parent / SOURCE_MODULES[module]
        return {"module": f"app/{SOURCE_MODULES[module]}", "source": path.read_text()}

    return app


app = create_app()
