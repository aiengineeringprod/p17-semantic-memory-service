# P17 | Semantic Memory Service

Stores reusable facts as pgvector embeddings with tenant, scope and owner metadata. Writes are idempotent,
contradictions on a fact slot are resolved by confidence, and recall filters by scope **before** it ranks.
The UI includes an animated memory map and top-k recall with cosine scores.

## Run with Docker Compose (primary path)

```sh
cp .env.example .env                      # then set P17_API_KEY and POSTGRES_PASSWORD
openssl rand -hex 32                      # use the output for P17_API_KEY (and another for the DB password)
docker compose up --build -d
curl -s http://127.0.0.1:8217/health/ready
```

| Service | URL | Notes |
|---|---|---|
| UI (Knowledge Base, Write, Recall, Store, Check My Understanding) | http://127.0.0.1:5217 | Enter `P17_API_KEY` from `.env` |
| API (OpenAPI, Swagger) | http://127.0.0.1:8217/docs | Raw spec at `/openapi.json` |
| Traces (Jaeger) | http://127.0.0.1:16717 | Spans for policy, embed and commit |

Run the test suites in containers with `docker compose --profile test run --rm tests` and
`docker compose --profile test run --rm ui-tests`.

> **Status of this build:** the Docker engine did not respond when verification ran, so Compose was **not**
> run for this release. The commands above are the intended path. The native run below was verified.
> See `docs/verification.md`.

## Screenshots

| | |
|---|---|
| ![Write a memory, then replay the same request](docs/screenshots/write-memory.png) | ![Recall with scores and the memory map](docs/screenshots/recall-map.png) |
| ![Memory store with lifecycle status and audit](docs/screenshots/memory-store.png) | ![Knowledge base: about this project](docs/screenshots/knowledge-base.png) |
| ![API Explorer with embedded Swagger](docs/screenshots/api-explorer.png) | ![Check My Understanding](docs/screenshots/understanding.png) |
| ![Phone width layout](docs/screenshots/mobile.png) | |

## Architecture in brief

Requests carry `X-API-Key`; the key maps to tenant, caller and role, and the body cannot override them.
The policy gate checks identity, role and instruction-like content, then redacts personal identifiers. Embedding
runs under a deadline. One transaction stores the memory, resolves its fact slot, and writes the idempotency
and audit rows. Recall applies tenant, status, expiry and scope filters in the same SQL statement that orders by
cosine distance. Full diagrams, the failure table, the STRIDE threat model and the runbook are in
[`docs/architecture.md`](docs/architecture.md). Design decisions are in [`docs/ADR/`](docs/ADR/).

## Run natively (without Docker)

Needs PostgreSQL 16+ with the `pgvector` extension, Python 3.11+, Node 22+.

```sh
# database (once)
createdb p17 && psql -d p17 -c "CREATE EXTENSION IF NOT EXISTS vector"

# API
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install "fastapi>=0.115,<1" "uvicorn>=0.34,<1" "pydantic>=2.9,<3" "sqlalchemy[asyncio]>=2.0.38,<2.1" \
  "asyncpg>=0.30,<1" "httpx>=0.28,<1" "azure-identity>=1.20,<2" "prometheus-client>=0.21,<1" \
  "opentelemetry-sdk>=1.30,<2" "opentelemetry-exporter-otlp-proto-http>=1.30,<2"
export DATABASE_URL="postgresql+asyncpg://USER:PASSWORD@127.0.0.1:5432/p17"
export AUTH_KEYS="{\"$P17_API_KEY\":{\"tenant_id\":\"learning-lab\",\"caller_id\":\"local-engineer\",\"role\":\"steward\"}}"
uvicorn app.main:app --host 127.0.0.1 --port 8217

# UI (second terminal)
cd frontend && npm ci
P17_API_UPSTREAM=http://127.0.0.1:8217 node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5217
```

Use a random key of at least 32 characters for `P17_API_KEY`. Keep it in `.env` or your shell, never in a
committed file. Without `MODEL_PROVIDER=azure`, the deterministic fixture embedder is used.

## Tests

```sh
# backend: needs an isolated database whose name starts with p17_test
cd backend
TEST_DATABASE_URL="postgresql+asyncpg://USER:PASSWORD@127.0.0.1:5432/p17_test" python -m pytest -q
ruff check app tests

# frontend
cd frontend
node node_modules/typescript/bin/tsc --noEmit
node node_modules/vitest/vitest.mjs run     # see note below about paths with ':'
npm run build

# end-to-end (API and UI running, database empty)
P17_API_KEY=... P17_BASE_URL=http://127.0.0.1:5217 node node_modules/@playwright/test/cli.js test

# latency benchmark (writes results to eval/results.json)
P17_API_KEY=... python eval/latency_bench.py --base http://127.0.0.1:8217
```

Backend suites: 39 unit, 34 integration (real pgvector), 17 adversarial. Frontend: 16 Vitest tests.
Vitest's jsdom suites fail when the checkout path contains a colon. In that case run them from a copy of
`frontend/` at a colon-free path.

## API

All routes are under `/api/v1` except health and metrics. Every request except health needs `X-API-Key`.

| Method and path | Purpose | Roles |
|---|---|---|
| `POST /api/v1/memories` | Write one fact (201 created, 200 unchanged or replayed). Optional `Idempotency-Key` | contributor, steward |
| `GET /api/v1/memories?status=` | List memories the caller may read | any |
| `GET /api/v1/memories/{id}` | One memory with supersession link | any (if visible) |
| `DELETE /api/v1/memories/{id}` | Delete. Team: steward. Personal: owner | see left |
| `POST /api/v1/recall` | Top-k scoped recall with cosine scores | any |
| `GET /api/v1/memory-map?query=` | 2-D projection of visible memories, optional query point | any |
| `GET /api/v1/audit-events` | Latest tenant audit decisions | steward |
| `GET /api/v1/session` | Identity, provider, policy version | any |
| `GET /health/live`, `GET /health/ready` | Liveness and database readiness | none |
| `GET /metrics` | Prometheus metrics | steward |

Errors use `{"error":{"code","message"},"request_id"}`. Codes include `AUTHENTICATION_REQUIRED`,
`IDENTITY_MISMATCH`, `ROLE_REQUIRED`, `POLICY_DENIED`, `MEMORY_NOT_FOUND`, `IDEMPOTENCY_CONFLICT`,
`CONCURRENT_WRITE`, `CAPACITY_EXHAUSTED`, `DEPENDENCY_TIMEOUT`, `UNKNOWN_OUTCOME` and `DATABASE_UNAVAILABLE`.
The UI's **API Explorer** lists every operation from the live spec.

## Security

- Tenant, caller and role come from the key only. A body that names another tenant or caller is refused.
- Readers recall and list; they cannot write or delete. Team deletion needs a steward.
- Personal memories are visible only to their owner. Other callers' personal rows are never candidates.
- Instruction-like content is refused at write time and the refusal is audited.
- Email, SSN and phone numbers are redacted before storage. Redaction kinds are recorded.
- Stored and recalled text is labelled untrusted data. The UI renders it as text.
- `.env` is gitignored. Only `.env.example` (placeholders) is committed.
- Azure: managed identity is the intended path; `AZURE_OPENAI_API_KEY` is optional for local work only.

## Troubleshooting

- **`/health/ready` returns 503 `DATABASE_UNAVAILABLE`:** check `DATABASE_URL` and that the database has pgvector
  (`CREATE EXTENSION vector`).
- **`VALIDATION_FAILED` on write:** field names are listed in the message, not values. Check the fact slot pattern
  (lowercase, digits, `.`, `_`, `-`), purpose length (5 to 200) and confidence (0 to 1).
- **`UNKNOWN_OUTCOME`:** repeat the same request with the same `Idempotency-Key`. You will get `replayed` or `created`.
- **Recall returns fewer than `top_k`:** `min_score` removed hits, or the scope has fewer readable memories. Check `scoped_candidates`.
- **Vitest fails with path or module errors:** the path contains a colon. Run from a colon-free copy.
- **UI shows "Connect" errors:** the key in the UI must equal `P17_API_KEY` used by the API process.

## Known limits (deferred)

- Compose, container images and the Jaeger export were not verified in this release (see `docs/verification.md`).
- Live Azure OpenAI was not called. The default fixture embedder is not semantic, so recall scores are only illustrative.
- No cancellation of in-flight writes (requests are synchronous). Deadlines and a concurrency budget are enforced.
- No LLM-based fact extraction, reranking, cross-replica load test or soak test.
- Equal-confidence conflicts are held for review; there is no steward workflow to resolve them.
- Retention sets `expires_at`; a physical purge job is not implemented.
- Single-key roles: no key rotation API, no per-key rate limit, no external audit sink.
- Instruction screening is a short deterministic list, not a classifier.
- Azure Bicep is a template. It has not been compiled or deployed.

## Bind mounts replaced by build-time copies

Docker Desktop cannot bind-mount from a path containing a colon, so these mounts were replaced by copying the content into the image at build time. Runtime paths are unchanged.

- `tests` service: `./fixtures` is now baked into the test image at `/fixtures` (`backend/Dockerfile` test stage, via `additional_contexts`).

After editing these files, rebuild with `docker compose build <service>`.

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
Browser scenarios are not part of this project's baseline CI gate.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p17
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
