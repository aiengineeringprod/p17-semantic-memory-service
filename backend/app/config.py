"""Process configuration. Secrets come from the environment, never from source."""

import json
import os
from dataclasses import dataclass, field

from .contracts import Principal

POLICY_VERSION = "2026-12-01.1"
API_VERSION = "1.0.0"


@dataclass(frozen=True)
class Settings:
    database_url: str
    auth_keys: dict[str, Principal]
    provider: str = "fixture"
    azure_endpoint: str = ""
    azure_embedding_deployment: str = ""
    azure_api_version: str = "2024-10-21"
    azure_api_key: str = field(default="", repr=False)
    retention_days: int = 365
    request_deadline_seconds: float = 5.0
    embedding_max_retries: int = 2
    max_concurrent_writes: int = 8
    max_content_chars: int = 2000
    max_top_k: int = 10

    @classmethod
    def from_env(cls) -> "Settings":
        keys = json.loads(os.environ["AUTH_KEYS"])
        if not isinstance(keys, dict) or not keys:
            raise ValueError("AUTH_KEYS must be a non-empty object")
        if any(len(key) < 32 or key.startswith("replace-") for key in keys):
            raise ValueError("Every API key must be random and at least 32 characters")
        provider = os.getenv("MODEL_PROVIDER", "fixture")
        if provider not in {"fixture", "azure"}:
            raise ValueError("MODEL_PROVIDER must be fixture or azure")
        endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "")
        deployment = os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "")
        if provider == "azure" and not (endpoint and deployment):
            raise ValueError("Azure provider requires endpoint and embedding deployment")
        return cls(
            database_url=os.environ["DATABASE_URL"],
            auth_keys={key: Principal.model_validate(value) for key, value in keys.items()},
            provider=provider,
            azure_endpoint=endpoint,
            azure_embedding_deployment=deployment,
            azure_api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21"),
            azure_api_key=os.getenv("AZURE_OPENAI_API_KEY", ""),
            retention_days=int(os.getenv("MEMORY_RETENTION_DAYS", "365")),
            request_deadline_seconds=float(os.getenv("REQUEST_DEADLINE_SECONDS", "5")),
            max_concurrent_writes=int(os.getenv("MAX_CONCURRENT_WRITES", "8")),
        )
