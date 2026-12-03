"""Store operation: list the memories a caller may read, optionally filtered by status."""

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from .recall_memories import scope_clause


async def list_memories(
    engine: AsyncEngine, *, tenant_id: str, pairs: list[tuple[str, str]], status: str | None, now: datetime
) -> list[dict]:
    clause, params = scope_clause(pairs)
    params |= {"tenant": tenant_id, "now": now, "status": status}
    async with engine.connect() as connection:
        rows = (
            (
                await connection.execute(
                    text(
                        "SELECT id, tenant_id, owner_id, scope, fact_key, content, content_hash, confidence, status, "
                        "superseded_by, pii_kinds, created_by, embedding_model, created_at, expires_at "
                        "FROM memories_v1 WHERE tenant_id = :tenant AND expires_at > :now "
                        "AND (CAST(:status AS varchar) IS NULL OR status = CAST(:status AS varchar)) "
                        f"AND ({clause}) ORDER BY created_at DESC LIMIT 100"
                    ),
                    params,
                )
            )
            .mappings()
            .all()
        )
    return [_view(row) for row in rows]


def _view(row) -> dict:
    return {
        **row,
        "id": str(row["id"]),
        "superseded_by": str(row["superseded_by"]) if row["superseded_by"] else None,
        "pii_kinds": list(row["pii_kinds"] or []),
    }
