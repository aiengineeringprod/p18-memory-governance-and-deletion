"""Azure OpenAI embeddings through the official openai SDK. Not verified live in this lab."""

import openai

from ..contracts import DomainError
from .base import EMBEDDING_DIMENSION


class AzureEmbedder:
    name = "azure_openai"

    def __init__(self, endpoint: str, deployment: str, api_version: str, api_key: str):
        self.configured = bool(endpoint and deployment and api_key)
        self.deployment = deployment
        self._client = (
            openai.AsyncAzureOpenAI(
                azure_endpoint=endpoint,
                api_version=api_version,
                api_key=api_key,
                timeout=10.0,
                max_retries=0,
            )
            if self.configured
            else None
        )

    async def embed(self, text: str) -> list[float]:
        if self._client is None:
            raise DomainError(
                503,
                "EMBEDDING_NOT_CONFIGURED",
                "Azure embeddings are not configured in this deployment",
                "dependency_unavailable",
            )
        try:
            response = await self._client.embeddings.create(
                model=self.deployment, input=text, dimensions=EMBEDDING_DIMENSION
            )
        except openai.APITimeoutError as exc:
            raise DomainError(
                504, "EMBEDDING_TIMEOUT", "Embedding provider timed out", "dependency_timeout"
            ) from exc
        except openai.OpenAIError as exc:
            raise DomainError(
                503,
                "EMBEDDING_UNAVAILABLE",
                "Embedding provider unavailable",
                "dependency_unavailable",
            ) from exc
        return list(response.data[0].embedding)

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.close()
