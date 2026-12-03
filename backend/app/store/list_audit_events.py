"""Store operation: latest audit events in a tenant (steward view)."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


async def list_audit_events(engine: AsyncEngine, *, tenant_id: str, limit: int = 50) -> list[dict]:
    async with engine.connect() as connection:
        rows = (
            (
                await connection.execute(
                    text(
                        "SELECT id, actor_id, role, action, resource_id, outcome, reason_code, policy_version, "
                        "trace_id, created_at FROM audit_events_v1 WHERE tenant_id = :tenant "
                        "ORDER BY id DESC LIMIT :limit"
                    ),
                    {"tenant": tenant_id, "limit": limit},
                )
            )
            .mappings()
            .all()
        )
    return [dict(row) for row in rows]
