"""Shared fixtures. Integration and adversarial tests need TEST_DATABASE_URL (an isolated p17_test* database)."""

import os

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.config import Settings
from app.contracts import Principal
from app.embedding import FixtureEmbedder
from app.main import create_app

KEYS = {
    "steward-key-tenant-a-0123456789abcdef": {"tenant_id": "tenant-a", "caller_id": "alice", "role": "steward"},
    "contributor-key-tenant-a-0123456789ab": {"tenant_id": "tenant-a", "caller_id": "bob", "role": "contributor"},
    "reader-key-tenant-a-0123456789abcdefg": {"tenant_id": "tenant-a", "caller_id": "carol", "role": "reader"},
    "second-contributor-tenant-a-0123456789": {"tenant_id": "tenant-a", "caller_id": "erin", "role": "contributor"},
    "contributor-key-tenant-b-0123456789abc": {"tenant_id": "tenant-b", "caller_id": "dave", "role": "contributor"},
}
STEWARD = {"X-API-Key": "steward-key-tenant-a-0123456789abcdef"}
CONTRIBUTOR = {"X-API-Key": "contributor-key-tenant-a-0123456789ab"}
READER = {"X-API-Key": "reader-key-tenant-a-0123456789abcdefg"}
ERIN = {"X-API-Key": "second-contributor-tenant-a-0123456789"}
TENANT_B = {"X-API-Key": "contributor-key-tenant-b-0123456789abc"}


def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url or not url.rsplit("/", 1)[-1].startswith("p17_test"):
        pytest.fail("Set TEST_DATABASE_URL to an isolated PostgreSQL database named p17_test*")
    return url


def make_settings(**overrides) -> Settings:
    base = {
        "database_url": database_url(),
        "auth_keys": {key: Principal.model_validate(value) for key, value in KEYS.items()},
        "retention_days": 365,
        "request_deadline_seconds": 2.0,
        "max_concurrent_writes": 32,
    }
    return Settings(**(base | overrides))


@pytest.fixture
def make_client():
    """Factory: an ASGI client against a freshly truncated database, with optional overrides."""
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def factory(embedder=None, **overrides):
        app = create_app(make_settings(**overrides), embedder or FixtureEmbedder())
        async with app.router.lifespan_context(app):
            async with app.state.engine.begin() as connection:
                await connection.execute(text(
                    "TRUNCATE memories_v1, memory_idempotency_v1, audit_events_v1 RESTART IDENTITY"))
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                yield client, app

    return factory


