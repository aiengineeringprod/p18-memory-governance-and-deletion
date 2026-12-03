"""Runtime configuration. Secrets come from the environment, never from source."""

import json
import os
from dataclasses import dataclass, field

from .contracts import Principal


@dataclass(frozen=True)
class Settings:
    database_url: str
    auth_keys: dict[str, Principal] = field(default_factory=dict)
    embedding_provider: str = "fixture"
    azure_endpoint: str = ""
    azure_embedding_deployment: str = ""
    azure_api_version: str = "2024-10-21"
    azure_api_key: str = ""
    # Fault injection is a lab seam for the deletion flow. It is denied unless explicitly enabled.
    allow_fault_injection: bool = False
    # Deadline for one store delete attempt, and the bounded number of attempts per store.
    store_timeout_seconds: float = 2.0
    max_attempts: int = 2
    backoff_seconds: float = 0.05

    @classmethod
    def from_env(cls) -> "Settings":
        keys = json.loads(os.environ["AUTH_KEYS"])
        if not isinstance(keys, dict) or not keys:
            raise ValueError("AUTH_KEYS must be a non-empty object")
        if any(len(key) < 32 or key.startswith("replace-") for key in keys):
            raise ValueError("Every API key must be random and at least 32 characters")
        return cls(
            database_url=os.environ["DATABASE_URL"],
            auth_keys={key: Principal.model_validate(value) for key, value in keys.items()},
            embedding_provider=os.getenv("EMBEDDING_PROVIDER", "fixture"),
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT", ""),
            azure_embedding_deployment=os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", ""),
            azure_api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21"),
            azure_api_key=os.getenv("AZURE_OPENAI_API_KEY", ""),
            allow_fault_injection=os.getenv("ALLOW_FAULT_INJECTION", "false").lower()
            in {"1", "true", "yes"},
        )
