"""Consent rule: every record names a lawful basis and a reference that proves it.

The reference prefix must match the basis, so a consent record cannot be filed under a contract
reference, and a legitimate-interest record must point at an assessment ("lia-" prefix).
"""

from ..contracts import ConsentBasis, DomainError

REFERENCE_PREFIX: dict[str, str] = {
    "consent": "cr-",
    "contract": "ct-",
    "legal_obligation": "lo-",
    "legitimate_interest": "lia-",
}


def require_consent_reference(basis: ConsentBasis, reference: str) -> None:
    prefix = REFERENCE_PREFIX[basis]
    if not reference.startswith(prefix) or len(reference) <= len(prefix):
        raise DomainError(
            422,
            "CONSENT_REFERENCE_INVALID",
            f"A {basis} record needs a reference starting with '{prefix}'",
            "validation",
        )
