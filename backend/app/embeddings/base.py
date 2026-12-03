"""Embedding adapter interface. Every embedder returns vectors of EMBEDDING_DIMENSION."""

from typing import Protocol

EMBEDDING_DIMENSION = 256


class Embedder(Protocol):
    name: str
    configured: bool

    async def embed(self, text: str) -> list[float]: ...

    async def aclose(self) -> None: ...
