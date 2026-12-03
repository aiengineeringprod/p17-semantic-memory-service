"""Engine construction and schema. Vector DDL is explicit SQL, not generated ORM metadata.

Mirrored in deploy/init.sql for compose; the statements here are idempotent.
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

# Each statement runs separately (asyncpg rejects multi-statement prepared SQL).
SCHEMA_STATEMENTS: tuple[str, ...] = (
    "CREATE EXTENSION IF NOT EXISTS vector",
    """
    CREATE TABLE IF NOT EXISTS memories_v1 (
      id uuid PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      owner_id varchar(80) NOT NULL,
      scope varchar(16) NOT NULL CHECK (scope IN ('personal','team')),
      fact_key varchar(120),
      content text NOT NULL CHECK (char_length(content) BETWEEN 1 AND 2000),
      content_hash char(64) NOT NULL,
      confidence double precision NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
      status varchar(16) NOT NULL CHECK (status IN ('active','superseded','conflicting')),
      superseded_by uuid,
      pii_kinds text[] NOT NULL DEFAULT '{}',
      purpose varchar(200) NOT NULL,
      created_by varchar(80) NOT NULL,
      embedding vector(384) NOT NULL,
      embedding_model varchar(80) NOT NULL,
      created_at timestamptz NOT NULL,
      updated_at timestamptz NOT NULL,
      expires_at timestamptz NOT NULL,
      CONSTRAINT uq_memory_content UNIQUE (tenant_id, scope, owner_id, content_hash)
    )
    """,
    # At most one active fact per slot. Concurrent writers cannot both win the slot.
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_memory_active_fact ON memories_v1 (tenant_id, scope, owner_id, fact_key) "
    "WHERE status = 'active' AND fact_key IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS memories_scope_idx ON memories_v1 (tenant_id, scope, owner_id, status)",
    "CREATE INDEX IF NOT EXISTS memories_embedding_hnsw ON memories_v1 "
    "USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)",
    """
    CREATE TABLE IF NOT EXISTS memory_idempotency_v1 (
      tenant_id varchar(80) NOT NULL,
      idempotency_key varchar(128) NOT NULL,
      caller_id varchar(80) NOT NULL,
      fingerprint char(64) NOT NULL,
      memory_id uuid NOT NULL,
      outcome varchar(16) NOT NULL,
      created_at timestamptz NOT NULL,
      PRIMARY KEY (tenant_id, idempotency_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_events_v1 (
      id bigserial PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      actor_id varchar(80) NOT NULL,
      role varchar(16) NOT NULL,
      action varchar(32) NOT NULL,
      resource_id varchar(64),
      outcome varchar(16) NOT NULL,
      reason_code varchar(64),
      policy_version varchar(32) NOT NULL,
      trace_id char(32) NOT NULL,
      created_at timestamptz NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS audit_tenant_time_idx ON audit_events_v1 (tenant_id, created_at)",
)


def create_engine_for(database_url: str) -> AsyncEngine:
    return create_async_engine(
        database_url,
        pool_pre_ping=True,
        pool_timeout=5,
        connect_args={"timeout": 5, "command_timeout": 10},
    )


async def initialize_schema(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        for statement in SCHEMA_STATEMENTS:
            await connection.execute(text(statement))


async def vector_extension_ready(engine: AsyncEngine) -> bool:
    async with engine.connect() as connection:
        found = await connection.scalar(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'"))
    return found is not None
