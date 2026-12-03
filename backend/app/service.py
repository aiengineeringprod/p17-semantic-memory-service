"""Orchestration: policy gate, deadlines, concurrency budget and error mapping.

Order for every write: identity -> role -> instruction screen -> redaction -> embedding
(deadline, bounded retries) -> one store transaction (deadline). A timeout before the
store transaction means nothing was written (504). A timeout or lost COMMIT inside the
transaction means the outcome is unknown (503 UNKNOWN_OUTCOME): retry with the same
Idempotency-Key and the write is reconciled, not duplicated.
"""
from __future__ import annotations  # defers annotations: the class defines a method named list

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from opentelemetry import trace
from sqlalchemy.ext.asyncio import AsyncEngine

from .config import Settings
from .contracts import (
    AuditEvent,
    Contradiction,
    DomainError,
    MemoryMap,
    MemoryMapPoint,
    MemoryStatus,
    MemoryView,
    MemoryWriteRequest,
    Principal,
    RecallHit,
    RecallRequest,
    RecallResponse,
    Scope,
    WriteResult,
)
from .embedding import Embedder
from .mapping import METHOD, project_all
from .policy import (
    can_delete,
    can_write,
    content_hash,
    owner_for,
    policy_version,
    read_pairs,
    redact,
    screen_instructions,
)
from .store.audit_event import AuditRecord, record_audit
from .store.delete_memory import delete_memory
from .store.errors import CommitOutcomeUnknown, ConcurrentWrite, DatabaseUnavailable, IdempotencyConflict
from .store.get_memory import get_memory
from .store.list_audit_events import list_audit_events
from .store.list_memories import list_memories
from .store.memory_map import load_map_rows
from .store.recall_memories import recall_memories
from .store.write_memory import MemoryRecord, write_memory
from .telemetry import memory_writes, operation_seconds, policy_denials, tracer


def _trace_id() -> str:
    span = trace.get_current_span().get_span_context()
    return format(span.trace_id, "032x") if span.trace_id else uuid4().hex


def _now() -> datetime:
    return datetime.now(UTC)


def _fingerprint(body: MemoryWriteRequest) -> str:
    canonical = body.model_dump(mode="json", exclude={"request_id"})
    return hashlib.sha256(json.dumps(canonical, sort_keys=True).encode("utf-8")).hexdigest()


def _view(row: dict) -> MemoryView:
    return MemoryView(
        id=row["id"], tenant_id=row["tenant_id"], owner_id=row["owner_id"], scope=Scope(row["scope"]),
        fact_key=row["fact_key"], content=row["content"], content_hash=row["content_hash"],
        confidence=row["confidence"], status=MemoryStatus(row["status"]), superseded_by=row["superseded_by"],
        pii_kinds=row["pii_kinds"], created_by=row["created_by"], embedding_model=row["embedding_model"],
        created_at=row["created_at"], expires_at=row["expires_at"],
    )


def _denied(principal: Principal, action: str, code: str, status: int, message: str, resource: str | None = None):
    policy_denials.labels(reason=code).inc()
    return DomainError(status, code, message), AuditRecord(
        tenant_id=principal.tenant_id, actor_id=principal.caller_id, role=principal.role, action=action,
        resource_id=resource, outcome="denied", reason_code=code, policy_version=policy_version(),
        trace_id=_trace_id(), created_at=_now(),
    )


@dataclass
class ServiceResponse:
    result: WriteResult
    status_code: int


class MemoryService:
    def __init__(self, engine: AsyncEngine, embedder: Embedder, settings: Settings) -> None:
        self.engine = engine
        self.embedder = embedder
        self.settings = settings
        self.write_budget = asyncio.Semaphore(settings.max_concurrent_writes)

    async def _embed(self, text: str) -> list[float]:
        with tracer.start_as_current_span("embed") as span:
            span.set_attribute("embedding.model", self.embedder.name)
            try:
                async with asyncio.timeout(self.settings.request_deadline_seconds):
                    return (await self.embedder.embed([text]))[0]
            except TimeoutError as exc:
                raise DomainError(504, "DEPENDENCY_TIMEOUT", "Embedding exceeded the request deadline") from exc

    async def write(
        self, principal: Principal, body: MemoryWriteRequest, idempotency_key: str | None
    ) -> ServiceResponse:
        started = time.perf_counter()
        with tracer.start_as_current_span("memory.write") as root:
            root.set_attribute("tenant.id", principal.tenant_id)
            root.set_attribute("memory.scope", body.scope.value)
            trace_id = _trace_id()
            with tracer.start_as_current_span("policy.check"):
                if body.tenant_id != principal.tenant_id or body.caller_id != principal.caller_id:
                    error, audit = _denied(principal, "memory.write", "IDENTITY_MISMATCH", 403,
                                           "Tenant and caller must match the credential")
                    await record_audit(self.engine, audit)
                    raise error
                if not can_write(principal):
                    error, audit = _denied(principal, "memory.write", "ROLE_REQUIRED", 403,
                                           "This action requires contributor or steward role")
                    await record_audit(self.engine, audit)
                    raise error
                matched = screen_instructions(body.content)
                if matched:
                    error, audit = _denied(principal, "memory.write", "POLICY_DENIED", 422,
                                           "Content issues instructions and is not stored as memory", None)
                    await record_audit(self.engine, audit)
                    raise error
            redacted = redact(body.content)
            try:
                await asyncio.wait_for(self.write_budget.acquire(), timeout=0.05)
            except TimeoutError as exc:
                raise DomainError(429, "CAPACITY_EXHAUSTED", "Too many concurrent writes; retry shortly") from exc
            try:
                vector = await self._embed(redacted.text)
                record = MemoryRecord(
                    id=uuid4(), tenant_id=principal.tenant_id, owner_id=owner_for(principal, body.scope),
                    scope=body.scope.value, fact_key=body.fact_key, content=redacted.text,
                    content_hash=content_hash(redacted.text), confidence=body.confidence,
                    pii_kinds=redacted.kinds, purpose=body.purpose, created_by=principal.caller_id,
                    vector=vector, embedding_model=self.embedder.name, now=_now(),
                    expires_at=_now() + timedelta(days=self.settings.retention_days),
                )
                audit = AuditRecord(
                    tenant_id=principal.tenant_id, actor_id=principal.caller_id, role=principal.role,
                    action="memory.write", resource_id=None, outcome="pending", reason_code=None,
                    policy_version=policy_version(), trace_id=trace_id, created_at=record.now,
                )
                outcome = await self._store_write(record, body, idempotency_key, audit)
            finally:
                self.write_budget.release()
            pairs = [(body.scope.value, owner_for(principal, body.scope))]
            row = await get_memory(self.engine, tenant_id=principal.tenant_id, memory_id=outcome.memory_id,
                                   pairs=pairs, now=_now())
            if row is None:
                raise DomainError(503, "DATABASE_UNAVAILABLE", "Written memory could not be read back")
            memory_writes.labels(outcome=outcome.outcome).inc()
            operation_seconds.labels(operation="write").observe(time.perf_counter() - started)
            contradiction = Contradiction(**outcome.contradiction) if outcome.contradiction else None
            result = WriteResult(outcome=outcome.outcome, memory=_view(row), contradiction=contradiction,
                                 policy_version=policy_version(), trace_id=trace_id)
            return ServiceResponse(result=result, status_code=201 if outcome.outcome == "created" else 200)

    async def _store_write(self, record, body, idempotency_key, audit):
        fingerprint = _fingerprint(body)
        for attempt in range(2):
            try:
                with tracer.start_as_current_span("store.commit"):
                    async with asyncio.timeout(self.settings.request_deadline_seconds):
                        return await write_memory(
                            self.engine, record, idempotency_key=idempotency_key,
                            fingerprint=fingerprint, audit=audit,
                        )
            except TimeoutError as exc:
                raise DomainError(
                    503, "UNKNOWN_OUTCOME",
                    "Write exceeded the deadline; the outcome is unknown. Retry with the same Idempotency-Key",
                ) from exc
            except CommitOutcomeUnknown as exc:
                raise DomainError(503, "UNKNOWN_OUTCOME",
                                  "COMMIT result was not received. Retry with the same Idempotency-Key") from exc
            except IdempotencyConflict as exc:
                raise DomainError(409, "IDEMPOTENCY_CONFLICT",
                                  "This Idempotency-Key was already used for a different request") from exc
            except ConcurrentWrite as exc:
                if attempt == 1:
                    raise DomainError(409, "CONCURRENT_WRITE", "Another writer changed this memory; retry") from exc
            except DatabaseUnavailable as exc:
                raise DomainError(503, "DATABASE_UNAVAILABLE", "Database write failed; nothing was stored") from exc
        raise AssertionError("unreachable")  # pragma: no cover

    async def recall(self, principal: Principal, body: RecallRequest) -> RecallResponse:
        started = time.perf_counter()
        with tracer.start_as_current_span("memory.recall") as span:
            span.set_attribute("recall.top_k", body.top_k)
            pairs = read_pairs(principal, body.scopes)
            vector = await self._embed(body.query)
            now = _now()
            try:
                async with asyncio.timeout(self.settings.request_deadline_seconds):
                    rows, candidates = await recall_memories(
                        self.engine, tenant_id=principal.tenant_id, pairs=pairs, vector=vector,
                        top_k=body.top_k, now=now,
                    )
            except TimeoutError as exc:
                raise DomainError(504, "DEPENDENCY_TIMEOUT", "Recall exceeded the request deadline") from exc
            hits = [
                RecallHit(memory_id=row["id"], scope=Scope(row["scope"]), fact_key=row["fact_key"],
                          content=row["content"], confidence=row["confidence"],
                          score=round(float(row["score"]), 4), created_at=row["created_at"])
                for row in rows if float(row["score"]) >= body.min_score
            ]
            trace_id = _trace_id()
            await record_audit(self.engine, AuditRecord(
                tenant_id=principal.tenant_id, actor_id=principal.caller_id, role=principal.role,
                action="memory.recall", resource_id=None, outcome="ok", reason_code=None,
                policy_version=policy_version(), trace_id=trace_id, created_at=now,
            ))
            operation_seconds.labels(operation="recall").observe(time.perf_counter() - started)
            return RecallResponse(policy_version=policy_version(), scopes_applied=body.scopes,
                                  scoped_candidates=candidates, hits=hits, trace_id=trace_id)

    async def memory_map(self, principal: Principal, query: str | None) -> MemoryMap:
        pairs = read_pairs(principal, [Scope.PERSONAL, Scope.TEAM])
        rows = await load_map_rows(self.engine, tenant_id=principal.tenant_id, pairs=pairs, now=_now(), limit=200)
        query_vector = await self._embed(query) if query else None
        coords, query_point, ratios = project_all([row["vector"] for row in rows], query_vector)
        points = [
            MemoryMapPoint(memory_id=row["id"], x=x, y=y, scope=Scope(row["scope"]),
                           status=MemoryStatus(row["status"]), fact_key=row["fact_key"], label=row["label"])
            for row, (x, y) in zip(rows, coords, strict=True)
        ]
        return MemoryMap(method=METHOD, explained_variance=ratios, points=points, query_point=query_point)

    async def list(self, principal: Principal, status: str | None) -> list[MemoryView]:
        rows = await list_memories(self.engine, tenant_id=principal.tenant_id,
                                   pairs=read_pairs(principal, [Scope.PERSONAL, Scope.TEAM]),
                                   status=status, now=_now())
        return [_view(row) for row in rows]

    async def get(self, principal: Principal, memory_id: str) -> MemoryView:
        row = await get_memory(self.engine, tenant_id=principal.tenant_id, memory_id=_uuid(memory_id),
                               pairs=read_pairs(principal, [Scope.PERSONAL, Scope.TEAM]), now=_now())
        if row is None:
            raise DomainError(404, "MEMORY_NOT_FOUND", "No readable memory with that ID")
        return _view(row)

    async def delete(self, principal: Principal, memory_id: str) -> None:
        pairs = read_pairs(principal, [Scope.PERSONAL, Scope.TEAM])
        row = await get_memory(self.engine, tenant_id=principal.tenant_id, memory_id=_uuid(memory_id),
                               pairs=pairs, now=_now())
        if row is None:
            raise DomainError(404, "MEMORY_NOT_FOUND", "No readable memory with that ID")
        scope = Scope(row["scope"])
        if not can_delete(principal, scope, row["owner_id"]):
            error, audit = _denied(principal, "memory.delete", "ROLE_REQUIRED", 403,
                                   "Team memories need a steward; personal memories need their owner", memory_id)
            await record_audit(self.engine, audit)
            raise error
        deleted = await delete_memory(
            self.engine, tenant_id=principal.tenant_id, memory_id=memory_id,
            pairs=[(scope.value, row["owner_id"])],
            audit=AuditRecord(tenant_id=principal.tenant_id, actor_id=principal.caller_id, role=principal.role,
                              action="memory.delete", resource_id=memory_id, outcome="deleted", reason_code=None,
                              policy_version=policy_version(), trace_id=_trace_id(), created_at=_now()),
        )
        if not deleted:
            raise DomainError(404, "MEMORY_NOT_FOUND", "No readable memory with that ID")

    async def audit(self, principal: Principal) -> list[AuditEvent]:
        if principal.role != "steward":
            error, _ = _denied(principal, "audit.list", "ROLE_REQUIRED", 403, "Audit events require a steward")
            raise error
        rows = await list_audit_events(self.engine, tenant_id=principal.tenant_id)
        return [AuditEvent(**row) for row in rows]


def _uuid(value: str) -> str:
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise DomainError(404, "MEMORY_NOT_FOUND", "No readable memory with that ID") from exc

