"""Deterministic offline embedder. Hashed bag-of-words, L2-normalised. Not a semantic model."""

import hashlib
import math
import re

from .base import EMBEDDING_DIMENSION


class FixtureEmbedder:
    name = "fixture"
    configured = True

    async def embed(self, text: str) -> list[float]:
        vector = [0.0] * EMBEDDING_DIMENSION
        for token in re.findall(r"[a-z0-9]+", text.lower()):
            digest = hashlib.sha256(token.encode()).digest()
            index = int.from_bytes(digest[:4], "big") % EMBEDDING_DIMENSION
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0.0:
            vector[0] = 1.0
            return vector
        return [value / norm for value in vector]

    async def aclose(self) -> None:
        return None
