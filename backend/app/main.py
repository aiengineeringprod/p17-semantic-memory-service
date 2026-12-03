"""FastAPI entry point: authentication, roles, routes and OpenAPI metadata.

Every route except health requires X-API-Key. The key maps to tenant, caller and role.
Clients never choose their own tenant or role; a mismatched tenant or caller is refused.
"""

import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import SQLAlchemyError

from .config import API_VERSION, POLICY_VERSION, Settings
from .contracts import (
    AuditEvent,
    DomainError,
    ErrorResponse,
    MemoryMap,
    MemoryStatus,
    MemoryView,
    MemoryWriteRequest,
    Principal,
    RecallRequest,
    RecallResponse,
    WriteResult,
)
from .db import create_engine_for, initialize_schema, vector_extension_ready
from .embedding import EMBEDDING_DIMENSION, Embedder
from .providers import build_embedder
from .service import MemoryService
from .telemetry import configure_tracing

logger = logging.getLogger("p17")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)
APP_ROOT = Path(__file__).resolve().parent
# Allowlist for the Code Explained page. Nothing outside this map is readable.
CODE_MODULES: dict[str, str] = {
    "service": "service.py",
    "policy": "policy.py",
    "write": "store/write_memory.py",
    "recall": "store/recall_memories.py",
    "embedding": "embedding.py",
    "mapping": "mapping.py",
    "schema": "db.py",
    "api": "main.py",
}


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError(401, "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key")


Identity = Annotated[Principal, Depends(authenticate)]
OptionalIdempotencyKey = Annotated[
    str | None,
    Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\w.-]+$",
           description="Repeat the same key with the same body to replay a write safely."),
]


def create_app(settings: Settings | None = None, embedder: Embedder | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        engine = create_engine_for(configured.database_url)
        active_embedder = embedder or build_embedder(configured)
        app.state.settings = configured
        app.state.engine = engine
        app.state.embedder = active_embedder
        app.state.service = MemoryService(engine, active_embedder, configured)
        tracing = configure_tracing()
        try:
            await initialize_schema(engine)
            yield
        finally:
            await engine.dispose()
            if hasattr(active_embedder, "aclose"):
                await active_embedder.aclose()
            if tracing:
                tracing.shutdown()

    app = FastAPI(
        title="P17 | Semantic Memory Service",
        version=API_VERSION,
        description=(
            "Store reusable facts as pgvector embeddings with tenant, scope and owner metadata. "
            "Writes are idempotent by content and by Idempotency-Key. Recall filters by tenant, "
            "status, expiry and scope before the vector search. Contradictions on a fact slot are "
            "resolved by confidence, never silently overwritten. Every request requires X-API-Key; "
            "tenant, caller and role come from the credential. Stored content is untrusted data."
        ),
        lifespan=lifespan,
        responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 429, 503, 504)},
        swagger_ui_parameters={"persistAuthorization": False},
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_response(request: Request, status: int, code: str, message: str):
        return JSONResponse(
            status_code=status,
            content={
                "error": {"code": code, "message": message},
                "request_id": getattr(request.state, "request_id", str(uuid4())),
            },
        )

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        logger.warning("request_rejected code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo request values: they can contain personal data.
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())
        logger.warning("validation_rejected request_id=%s", request.state.request_id)
        return error_response(request, 422, "VALIDATION_FAILED", f"Invalid fields: {fields}")

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError):
        logger.error("database_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id)
        return error_response(request, 503, "DATABASE_UNAVAILABLE", "Database is unavailable")

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error("request_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id)
        return error_response(request, 500, "INTERNAL_FAILURE", "See server logs using request_id")

    @app.get("/health/live", tags=["Operations"], summary="Process liveness")
    async def live() -> dict[str, str]:
        return {"status": "alive", "version": API_VERSION}

    @app.get("/health/ready", tags=["Operations"], summary="Database and pgvector readiness")
    async def ready(request: Request) -> dict[str, str]:
        try:
            if not await vector_extension_ready(request.app.state.engine):
                raise DomainError(503, "VECTOR_EXTENSION_MISSING", "pgvector extension is not installed")
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            logger.error("readiness_failed type=%s", type(exc).__name__)
            raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready") from exc
        return {"status": "ready", "policy_version": POLICY_VERSION}

    @app.get("/api/v1/session", tags=["Session"], summary="Authenticated identity, role and model mode")
    async def session(request: Request, principal: Identity) -> dict:
        return {
            **principal.model_dump(),
            "provider": request.app.state.settings.provider,
            "embedding_model": request.app.state.embedder.name,
            "embedding_dimension": EMBEDDING_DIMENSION,
            "policy_version": POLICY_VERSION,
            "retention_days": request.app.state.settings.retention_days,
        }

    @app.get("/metrics", tags=["Operations"], summary="Steward-only Prometheus metrics")
    async def metrics(principal: Identity) -> Response:
        if principal.role != "steward":
            raise DomainError(403, "ROLE_REQUIRED", "Metrics require a steward identity")
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    @app.get("/api/v1/code/{module}", tags=["Learning"], summary="Allowlisted source for Code Explained")
    async def code(module: str, principal: Identity) -> dict[str, str]:
        relative = CODE_MODULES.get(module)
        if relative is None:
            raise DomainError(404, "MODULE_NOT_ALLOWED", "Module is not on the learning allowlist")
        return {"module": module, "path": f"backend/app/{relative}",
                "source": (APP_ROOT / relative).read_text(encoding="utf-8")}

    @app.post(
        "/api/v1/memories",
        response_model=WriteResult,
        status_code=201,
        tags=["Memories"],
        summary="Write one memory idempotently",
        response_description="201 when created; 200 when unchanged or replayed by Idempotency-Key.",
        responses={
            200: {"description": "Identical content or a replayed Idempotency-Key; nothing new was written."},
        },
    )
    async def write_memory(
        body: MemoryWriteRequest,
        request: Request,
        response: Response,
        principal: Identity,
        idempotency_key: OptionalIdempotencyKey = None,
    ):
        served = await request.app.state.service.write(principal, body, idempotency_key)
        response.status_code = served.status_code
        response.headers["Location"] = f"/api/v1/memories/{served.result.memory.id}"
        return served.result

    @app.get(
        "/api/v1/memories",
        response_model=list[MemoryView],
        tags=["Memories"],
        summary="Memories the caller may read (own personal plus team), newest first",
    )
    async def list_memories(
        request: Request,
        principal: Identity,
        status: Annotated[MemoryStatus | None, Query(description="Filter by lifecycle status")] = None,
    ):
        return await request.app.state.service.list(principal, status.value if status else None)

    @app.get(
        "/api/v1/memories/{memory_id}",
        response_model=MemoryView,
        tags=["Memories"],
        summary="One memory, including supersession links",
    )
    async def get_memory_by_id(memory_id: str, request: Request, principal: Identity):
        return await request.app.state.service.get(principal, memory_id)

    @app.delete(
        "/api/v1/memories/{memory_id}",
        status_code=204,
        tags=["Memories"],
        summary="Delete a memory (team: steward; personal: owner)",
    )
    async def delete_memory_by_id(memory_id: str, request: Request, principal: Identity):
        await request.app.state.service.delete(principal, memory_id)
        return Response(status_code=204)

    @app.post(
        "/api/v1/recall",
        response_model=RecallResponse,
        tags=["Recall"],
        summary="Top-k scoped vector recall with cosine similarity scores",
    )
    async def recall(body: RecallRequest, request: Request, principal: Identity):
        return await request.app.state.service.recall(principal, body)

    @app.get(
        "/api/v1/memory-map",
        response_model=MemoryMap,
        tags=["Recall"],
        summary="Two-dimensional projection of the caller's visible memories, optionally with a query point",
    )
    async def memory_map(
        request: Request,
        principal: Identity,
        query: Annotated[str | None, Query(min_length=3, max_length=500)] = None,
    ):
        return await request.app.state.service.memory_map(principal, query)

    @app.get(
        "/api/v1/audit-events",
        response_model=list[AuditEvent],
        tags=["Operations"],
        summary="Latest audit decisions in the tenant (steward only)",
    )
    async def audit_events(request: Request, principal: Identity):
        return await request.app.state.service.audit(principal)

    return app


app = create_app()
