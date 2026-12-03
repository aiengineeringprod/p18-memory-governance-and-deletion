"""Pseudonymous subject references. Raw subject identifiers never reach a table, log or receipt.

The reference is a SHA-256 over tenant and subject, so the same subject maps to the same reference
inside one tenant and to a different one across tenants. This is pseudonymisation, not anonymisation:
whoever holds the subject identifier can still compute the reference.
"""

from ..contracts import sha256_text


def subject_ref_for(tenant_id: str, subject_id: str) -> str:
    return sha256_text(f"p18-subject\x1f{tenant_id}\x1f{subject_id}")
