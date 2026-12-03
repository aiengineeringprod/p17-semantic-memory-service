"""Store operation: read one memory, only when the caller's read scope includes it."""

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from .list_memories import _view
from .recall_memories import scope_clause


async def get_memory(
    engine: AsyncEngine, *, tenant_id: str, memory_id: str, pairs: list[tuple[str, str]], now: datetime
) -> dict | None:
    clause, params = scope_clause(pairs)
    params |= {"tenant": tenant_id, "id": memory_id, "now": now}
    async with engine.connect() as connection:
        row = (
            (
                await connection.execute(
                    text(
                        "SELECT id, tenant_id, owner_id, scope, fact_key, content, content_hash, confidence, status, "
                        "superseded_by, pii_kinds, created_by, embedding_model, created_at, expires_at "
                        f"FROM memories_v1 WHERE tenant_id = :tenant AND id = CAST(:id AS uuid) "
                        f"AND expires_at > :now AND ({clause})"
                    ),
                    params,
                )
            )
            .mappings()
            .first()
        )
    return None if row is None else _view(row)
