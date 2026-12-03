"""Store operation: hard-delete one memory the caller may see. Deletion is audited in the same transaction."""

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from .audit_event import AuditRecord, insert_audit
from .errors import DatabaseUnavailable
from .recall_memories import scope_clause


async def delete_memory(
    engine: AsyncEngine, *, tenant_id: str, memory_id: str, pairs: list[tuple[str, str]], audit: AuditRecord
) -> bool:
    clause, params = scope_clause(pairs)
    params |= {"tenant": tenant_id, "id": memory_id}
    try:
        async with engine.begin() as connection:
            deleted = await connection.scalar(
                text(
                    "DELETE FROM memories_v1 WHERE tenant_id = :tenant AND id = CAST(:id AS uuid) "
                    f"AND ({clause}) RETURNING 1"
                ),
                params,
            )
            if deleted:
                await insert_audit(connection, audit)
    except SQLAlchemyError as exc:
        raise DatabaseUnavailable("Delete failed; nothing was removed") from exc
    return bool(deleted)
