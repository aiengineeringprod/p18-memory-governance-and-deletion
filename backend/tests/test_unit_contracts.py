"""Unit tests: contracts, consent, retention, fault plans, embeddings and scope helpers. No database."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.contracts import (
    ERROR_TAXONOMY,
    DomainError,
    ErasureExecuteIn,
    MemoryWrite,
    Principal,
)
from app.embeddings import EMBEDDING_DIMENSION, FixtureEmbedder
from app.governance.consent import require_consent_reference
from app.governance.faults import FaultPlan
from app.governance.retention import RetentionRule, default_rule, is_expired
from app.governance.subject import subject_ref_for


def valid_write(**overrides) -> dict:
    base = {
        "subject_id": "subject-1",
        "kind": "preference",
        "content": "Likes short summaries.",
        "consent_basis": "consent",
        "consent_reference": "cr-1001",
        "purpose": "Personalise digests",
    }
    base.update(overrides)
    return base


def test_memory_write_accepts_a_valid_consented_record():
    body = MemoryWrite(**valid_write())
    assert body.kind == "preference"


def test_memory_write_rejects_tenant_identity_in_the_body():
    with pytest.raises(ValidationError):
        MemoryWrite(**valid_write(tenant_id="tenant-b"))


def test_memory_write_rejects_unknown_kind_and_oversized_content():
    with pytest.raises(ValidationError):
        MemoryWrite(**valid_write(kind="secret_dump"))
    with pytest.raises(ValidationError):
        MemoryWrite(**valid_write(content="x" * 2001))


def test_memory_write_fingerprint_is_stable_and_payload_sensitive():
    first = MemoryWrite(**valid_write()).fingerprint()
    assert first == MemoryWrite(**valid_write()).fingerprint()
    assert first != MemoryWrite(**valid_write(content="Different")).fingerprint()


def test_principal_forbids_unknown_roles_and_fields():
    with pytest.raises(ValidationError):
        Principal(tenant_id="t", caller_id="c", role="admin")
    with pytest.raises(ValidationError):
        Principal(tenant_id="t", caller_id="c", role="engineer", extra="x")


def test_fault_scenario_is_a_closed_enum():
    assert (
        ErasureExecuteIn(fault_scenario="cache_unavailable").fault_scenario == "cache_unavailable"
    )
    with pytest.raises(ValidationError):
        ErasureExecuteIn(fault_scenario="drop_everything")


def test_taxonomy_covers_every_pr_error_category():
    required = {
        "validation",
        "authentication",
        "authorization",
        "conflict",
        "dependency_timeout",
        "rate_limit",
        "unknown_remote_outcome",
        "internal",
    }
    assert required <= set(ERROR_TAXONOMY)


@pytest.mark.parametrize(
    ("basis", "reference", "allowed"),
    [
        ("consent", "cr-42", True),
        ("contract", "ct-42", True),
        ("legal_obligation", "lo-42", True),
        ("legitimate_interest", "lia-42", True),
        ("consent", "ct-42", False),
        ("legitimate_interest", "lia-", False),
        ("consent", "cr-", False),
    ],
)
def test_consent_reference_must_match_its_basis(basis, reference, allowed):
    if allowed:
        require_consent_reference(basis, reference)
    else:
        with pytest.raises(DomainError) as caught:
            require_consent_reference(basis, reference)
        assert caught.value.code == "CONSENT_REFERENCE_INVALID"


def test_retention_expiry_boundary_is_inclusive_at_the_cutoff():
    now = datetime(2026, 12, 3, tzinfo=UTC)
    rule = RetentionRule("preference", 30, 2)
    assert is_expired(now - timedelta(days=30), rule, now) is True
    assert is_expired(now - timedelta(days=29, hours=23), rule, now) is False


def test_default_retention_rule_is_version_zero():
    rule = default_rule("profile_fact")
    assert rule.version == 0
    assert rule.max_age_days == 365
    assert rule.label == "retention:profile_fact:v0"


def test_fault_injection_is_denied_unless_enabled():
    with pytest.raises(DomainError) as caught:
        FaultPlan("vector_timeout_once", allowed=False)
    assert caught.value.status == 403
    assert FaultPlan("none", allowed=False).scenario == "none"


def test_fault_plan_targets_one_store_and_attempt():
    plan = FaultPlan("vector_timeout_once", allowed=True)
    assert plan.decide("memory_vectors", 1) == "lost_reply"
    assert plan.decide("memory_vectors", 2) == "none"
    assert plan.decide("recall_cache", 1) == "none"
    cache = FaultPlan("cache_unavailable", allowed=True)
    assert cache.decide("recall_cache", 1) == "unavailable"
    assert cache.decide("recall_cache", 2) == "unavailable"


async def test_fixture_embedding_is_deterministic_normalised_and_sized():
    embedder = FixtureEmbedder()
    first = await embedder.embed("Likes weekly summaries by email")
    second = await embedder.embed("Likes weekly summaries by email")
    assert first == second
    assert len(first) == EMBEDDING_DIMENSION
    assert abs(sum(value * value for value in first) - 1.0) < 1e-9


async def test_fixture_embedding_ranks_shared_words_closer():
    embedder = FixtureEmbedder()
    query = await embedder.embed("weekly summaries")
    related = await embedder.embed("prefers weekly summaries")
    unrelated = await embedder.embed("invoice payment terms")

    def dot(a, b):
        return sum(x * y for x, y in zip(a, b, strict=True))

    assert dot(query, related) > dot(query, unrelated)


def test_subject_reference_is_tenant_scoped_and_not_the_raw_id():
    a = subject_ref_for("tenant-a", "subject-1")
    b = subject_ref_for("tenant-b", "subject-1")
    assert a != b
    assert "subject-1" not in a
    assert len(a) == 64
