"""Store operation: vectors for the memory map, limited to what the caller may read."""

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from .recall_memories import scope_clause
from .vectors import parse_vector


async def load_map_rows(
    engine: AsyncEngine, *, tenant_id: str, pairs: list[tuple[str, str]], now: datetime, limit: int
) -> list[dict]:
    clause, params = scope_clause(pairs)
    params |= {"tenant": tenant_id, "now": now, "limit": limit}
    async with engine.connect() as connection:
        rows = (
            (
                await connection.execute(
                    text(
                        "SELECT id, scope, fact_key, status, left(content, 60) AS label, "
                        "embedding::text AS vector_text FROM memories_v1 "
                        "WHERE tenant_id = :tenant AND expires_at > :now AND status IN ('active','conflicting') "
                        f"AND ({clause}) ORDER BY created_at DESC LIMIT :limit"
                    ),
                    params,
                )
            )
            .mappings()
            .all()
        )
    return [
        {"id": str(row["id"]), "scope": row["scope"], "fact_key": row["fact_key"], "status": row["status"],
         "label": row["label"], "vector": parse_vector(row["vector_text"])}
        for row in rows
    ]
