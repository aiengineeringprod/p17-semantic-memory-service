"""Store operation: write one memory idempotently, with contradiction handling.

Order inside ONE transaction:
  1. Idempotency-Key replay: same key and same body returns the original memory;
     same key with a different body is refused (IDEMPOTENCY_CONFLICT).
  2. Content dedupe: identical normalised content in the same scope and owner is
     reported as unchanged. Nothing is written.
  3. Fact slot: if an active memory holds the same fact_key, the higher-confidence
     fact wins. The previous one becomes superseded; a lower or equal confidence
     newcomer is stored as conflicting and held for review.
  4. Insert, idempotency row and audit row commit together.
COMMIT errors are reported as CommitOutcomeUnknown, never as a clean failure.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from .audit_event import AuditRecord, insert_audit
from .errors import CommitOutcomeUnknown, ConcurrentWrite, DatabaseUnavailable, IdempotencyConflict
from .vectors import vector_literal


@dataclass(frozen=True)
class MemoryRecord:
    id: UUID
    tenant_id: str
    owner_id: str
    scope: str
    fact_key: str | None
    content: str
    content_hash: str
    confidence: float
    pii_kinds: list[str]
    purpose: str
    created_by: str
    vector: list[float]
    embedding_model: str
    now: datetime
    expires_at: datetime


@dataclass(frozen=True)
class WriteOutcome:
    memory_id: str
    outcome: str  # created | unchanged | replayed
    contradiction: dict | None


async def write_memory(
    engine: AsyncEngine,
    record: MemoryRecord,
    *,
    idempotency_key: str | None,
    fingerprint: str,
    audit: AuditRecord,
) -> WriteOutcome:
    async with engine.connect() as connection:
        transaction = await connection.begin()
        try:
            if idempotency_key:
                prior = (
                    (
                        await connection.execute(
                            text(
                                "SELECT fingerprint, memory_id FROM memory_idempotency_v1 "
                                "WHERE tenant_id = :tenant AND idempotency_key = :key"
                            ),
                            {"tenant": record.tenant_id, "key": idempotency_key},
                        )
                    )
                    .mappings()
                    .first()
                )
                if prior is not None:
                    if prior["fingerprint"] != fingerprint:
                        raise IdempotencyConflict("Idempotency-Key was used for a different request")
                    await insert_audit(connection, _with_outcome(audit, "replayed"))
                    await transaction.commit()
                    return WriteOutcome(str(prior["memory_id"]), "replayed", None)

            existing = await connection.scalar(
                text(
                    "SELECT id FROM memories_v1 WHERE tenant_id = :tenant AND scope = :scope "
                    "AND owner_id = :owner AND content_hash = :hash"
                ),
                {"tenant": record.tenant_id, "scope": record.scope, "owner": record.owner_id,
                 "hash": record.content_hash},
            )
            contradiction: dict | None = None
            if existing is not None:
                memory_id, outcome = str(existing), "unchanged"
            else:
                status = "active"
                if record.fact_key is not None:
                    active = (
                        (
                            await connection.execute(
                                text(
                                    "SELECT id, confidence FROM memories_v1 WHERE tenant_id = :tenant "
                                    "AND scope = :scope AND owner_id = :owner AND fact_key = :fact "
                                    "AND status = 'active' FOR UPDATE"
                                ),
                                {"tenant": record.tenant_id, "scope": record.scope,
                                 "owner": record.owner_id, "fact": record.fact_key},
                            )
                        )
                        .mappings()
                        .first()
                    )
                    if active is not None:
                        if record.confidence > active["confidence"]:
                            await connection.execute(
                                text("UPDATE memories_v1 SET status = 'superseded', superseded_by = :new, "
                                     "updated_at = :now WHERE id = :old"),
                                {"new": record.id, "old": active["id"], "now": record.now},
                            )
                            contradiction = {"resolution": "superseded_previous",
                                             "related_memory_id": str(active["id"])}
                        else:
                            status = "conflicting"
                            contradiction = {"resolution": "held_for_review",
                                             "related_memory_id": str(active["id"])}
                inserted = await connection.scalar(
                    text(
                        "INSERT INTO memories_v1 (id, tenant_id, owner_id, scope, fact_key, content, content_hash, "
                        "confidence, status, superseded_by, pii_kinds, purpose, created_by, embedding, "
                        "embedding_model, created_at, updated_at, expires_at) VALUES (:id, :tenant, :owner, "
                        ":scope, :fact, :content, :hash, :confidence, :status, NULL, :pii, :purpose, :creator, "
                        "CAST(:embedding AS vector), :model, :now, :now, :expires) "
                        "ON CONFLICT DO NOTHING RETURNING id"
                    ),
                    {
                        "id": record.id, "tenant": record.tenant_id, "owner": record.owner_id,
                        "scope": record.scope, "fact": record.fact_key, "content": record.content,
                        "hash": record.content_hash, "confidence": record.confidence, "status": status,
                        "pii": record.pii_kinds, "purpose": record.purpose, "creator": record.created_by,
                        "embedding": vector_literal(record.vector), "model": record.embedding_model,
                        "now": record.now, "expires": record.expires_at,
                    },
                )
                if inserted is None:
                    raise ConcurrentWrite("Another writer took this content or fact slot first")
                memory_id, outcome = str(record.id), "created"
            if idempotency_key:
                await connection.execute(
                    text(
                        "INSERT INTO memory_idempotency_v1 (tenant_id, idempotency_key, caller_id, fingerprint, "
                        "memory_id, outcome, created_at) VALUES (:tenant, :key, :caller, :fp, :memory, :outcome, :now)"
                    ),
                    {"tenant": record.tenant_id, "key": idempotency_key, "caller": record.created_by,
                     "fp": fingerprint, "memory": UUID(memory_id), "outcome": outcome, "now": record.now},
                )
            await insert_audit(connection, _with_outcome(audit, outcome, memory_id))
        except (IdempotencyConflict, ConcurrentWrite):
            await transaction.rollback()
            raise
        except SQLAlchemyError as exc:
            await transaction.rollback()
            raise DatabaseUnavailable("Database write failed before commit") from exc
        try:
            await transaction.commit()
        except SQLAlchemyError as exc:
            raise CommitOutcomeUnknown("COMMIT result not received") from exc
    return WriteOutcome(memory_id, outcome, contradiction)


def _with_outcome(audit: AuditRecord, outcome: str, resource_id: str | None = None) -> AuditRecord:
    return AuditRecord(
        tenant_id=audit.tenant_id, actor_id=audit.actor_id, role=audit.role, action=audit.action,
        resource_id=resource_id or audit.resource_id, outcome=outcome, reason_code=audit.reason_code,
        policy_version=audit.policy_version, trace_id=audit.trace_id, created_at=audit.created_at,
    )
