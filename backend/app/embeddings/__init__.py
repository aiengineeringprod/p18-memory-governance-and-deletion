from ..config import Settings
from .azure import AzureEmbedder
from .base import EMBEDDING_DIMENSION, Embedder
from .fixture import FixtureEmbedder

__all__ = ["EMBEDDING_DIMENSION", "AzureEmbedder", "Embedder", "FixtureEmbedder", "build_embedder"]


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider == "azure_openai":
        return AzureEmbedder(
            settings.azure_endpoint,
            settings.azure_embedding_deployment,
            settings.azure_api_version,
            settings.azure_api_key,
        )
    return FixtureEmbedder()
