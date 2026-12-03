"""Audit evidence: one row per decision (write, replay, delete, recall, denial).

Rows are append-only from the application's point of view and carry the policy
version so an auditor can tie each decision to the rules in force at the time.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine


@dataclass(frozen=True)
class AuditRecord:
    tenant_id: str
    actor_id: str
    role: str
    action: str
    resource_id: str | None
    outcome: str
    reason_code: str | None
    policy_version: str
    trace_id: str
    created_at: datetime


_INSERT = (
    "INSERT INTO audit_events_v1 (tenant_id, actor_id, role, action, resource_id, outcome, reason_code, "
    "policy_version, trace_id, created_at) VALUES (:tenant, :actor, :role, :action, :resource, :outcome, "
    ":reason, :policy, :trace, :now)"
)


def _params(record: AuditRecord) -> dict:
    return {
        "tenant": record.tenant_id, "actor": record.actor_id, "role": record.role, "action": record.action,
        "resource": record.resource_id, "outcome": record.outcome, "reason": record.reason_code,
        "policy": record.policy_version, "trace": record.trace_id, "now": record.created_at,
    }


async def insert_audit(connection: AsyncConnection, record: AuditRecord) -> None:
    """Insert inside the caller's transaction, so the audit row commits or rolls back with the change."""
    await connection.execute(text(_INSERT), _params(record))


async def record_audit(engine: AsyncEngine, record: AuditRecord) -> None:
    """Standalone audit row, used for denials that never open a write transaction."""
    async with engine.begin() as connection:
        await insert_audit(connection, record)
