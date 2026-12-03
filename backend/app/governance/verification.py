"""Verification: count what remains in every store after a deletion. Erasure is proven only at zero.

The receipt hash covers the verified residue and the scope, so a receipt cannot be edited later
without the hash failing to match.
"""

from sqlalchemy.ext.asyncio import async_sessionmaker

from ..contracts import canonical_json, sha256_text


async def measure_residue(
    sessions: async_sessionmaker,
    stores: list,
    *,
    tenant_id: str,
    subject_ref: str | None,
    record_ids: list[str],
) -> dict[str, int]:
    residue: dict[str, int] = {}
    async with sessions() as session:
        for store in stores:
            residue[store.name] = await store.residue(session, tenant_id, subject_ref, record_ids)
    return residue


def receipt_hash(payload: dict) -> str:
    return sha256_text(canonical_json(payload))
