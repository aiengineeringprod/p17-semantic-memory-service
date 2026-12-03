"""Store operation: scoped vector recall.

The tenant, status, expiry and scope/owner filter are part of the WHERE clause of the
same statement that orders by cosine distance. Other tenants' and other callers'
personal rows are never candidates. pgvector's relaxed iterative HNSW scan keeps
the top-k complete under a filter instead of returning fewer rows.
"""

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from .vectors import vector_literal


def scope_clause(pairs: list[tuple[str, str]]) -> tuple[str, dict]:
    clauses, params = [], {}
    for index, (scope, owner) in enumerate(pairs):
        clauses.append(f"(scope = :scope{index} AND owner_id = :owner{index})")
        params[f"scope{index}"], params[f"owner{index}"] = scope, owner
    return " OR ".join(clauses), params


async def recall_memories(
    engine: AsyncEngine,
    *,
    tenant_id: str,
    pairs: list[tuple[str, str]],
    vector: list[float],
    top_k: int,
    now: datetime,
) -> tuple[list[dict], int]:
    clause, params = scope_clause(pairs)
    where = f"tenant_id = :tenant AND status = 'active' AND expires_at > :now AND ({clause})"
    params |= {"tenant": tenant_id, "now": now, "query": vector_literal(vector), "k": top_k}
    async with engine.begin() as connection:
        await connection.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
        candidates = await connection.scalar(text(f"SELECT count(*) FROM memories_v1 WHERE {where}"), params)
        rows = (
            (
                await connection.execute(
                    text(
                        "SELECT id, scope, fact_key, content, confidence, created_at, "
                        "1 - (embedding <=> CAST(:query AS vector)) AS score FROM memories_v1 "
                        f"WHERE {where} ORDER BY embedding <=> CAST(:query AS vector) LIMIT :k"
                    ),
                    params,
                )
            )
            .mappings()
            .all()
        )
    return [dict(row) | {"id": str(row["id"])} for row in rows], int(candidates or 0)
