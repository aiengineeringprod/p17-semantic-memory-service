# Architecture, threat model and runbook

Layout follows `IMPLEMENTATION_STANDARD.md` (`backend/`, `frontend/`, `deploy/`, `docs/`, `api/`, `eval/`, `fixtures/`), not the PRD's suggested `src/` tree.

## Components
```text
Browser (React, Vite build, nginx in Compose)
   |  /api  (proxied)
   v
FastAPI API  -- X-API-Key -> Principal(tenant, caller, role)
   |-- service.py     policy order, deadlines, write budget, error mapping
   |-- policy.py      roles, read/write pairs, redaction, instruction screen
   |-- embedding.py   Azure OpenAI embeddings (bounded retries) or deterministic fixture
   |-- store/*.py     one file per store operation (write, recall, list, get, delete, map, audit)
   |-- mapping.py     deterministic 2-D PCA for the memory map
   v
PostgreSQL 16 + pgvector: memories_v1, memory_idempotency_v1, audit_events_v1
OpenTelemetry spans  -> OTLP (Jaeger in Compose)        Prometheus counters -> /metrics (steward)
```

## Write path
1. Identity: body tenant and caller must equal the credential (`IDENTITY_MISMATCH`).
2. Role: readers cannot write (`ROLE_REQUIRED`).
3. Instruction screen: instruction-like content is refused (`POLICY_DENIED`, audited).
4. Redaction: emails, SSNs and phone numbers become tokens; kinds are recorded.
5. Concurrency budget: at most `MAX_CONCURRENT_WRITES` in flight; waiting 50 ms more returns `CAPACITY_EXHAUSTED`.
6. Embedding under the request deadline (`REQUEST_DEADLINE_SECONDS`): timeout returns `DEPENDENCY_TIMEOUT` with nothing stored.
7. One transaction for dedupe, slot resolution, insert, idempotency and audit. A timeout or lost COMMIT is `UNKNOWN_OUTCOME`.

## Recall path
Read pairs come from the credential. One SQL statement filters tenant, status, expiry and pairs, then orders by cosine distance with `LIMIT k`. `min_score` is applied after ranking. The response reports `scoped_candidates` so the filter is visible.

## Data model (summary)
| Table | Purpose | Key constraints |
|---|---|---|
| `memories_v1` | fact, scope, owner, confidence, status, `vector(384)`, expiry | unique content per owner+scope; partial unique active slot |
| `memory_idempotency_v1` | replay of Idempotency-Key | primary key (tenant, key); fingerprint must match |
| `audit_events_v1` | one row per write, replay, recall, delete, denial | append-only from the app; carries policy version |

## Failure modes
| Failure | Behaviour | Client action |
|---|---|---|
| Embedding slow or down | 504 or 503 with a stable code; nothing stored | retry later |
| Database down before COMMIT | 503 `DATABASE_UNAVAILABLE`; nothing stored | retry |
| COMMIT result lost or deadline during store | 503 `UNKNOWN_OUTCOME` | retry with the same Idempotency-Key |
| Two writers race on one fact | second writer retries once, then 409 `CONCURRENT_WRITE` | retry |
| Too many concurrent writes | 429 `CAPACITY_EXHAUSTED` | back off |

## Threat model (STRIDE, condensed)
| Threat | Example | Control | Residual risk |
|---|---|---|---|
| Spoofing | Body names another tenant | Tenant from key only; mismatch refused | Leaked key grants that key's role |
| Tampering | Injected instructions stored as memory | Instruction screen; stored text is data | Screen is a short list, not a classifier |
| Repudiation | Denies a delete or write | Audit row per decision with policy version and trace id | Audit lives in the same DB; no external log sink in v1 |
| Information disclosure | Probe for another tenant's IDs | 404 for unreadable rows; personal pairs use caller id | Timing differences are not normalised |
| Denial of service | Flood of writes or slow embeddings | Write budget, deadlines, bounded retries | No per-key rate limit in v1 |
| Elevation of privilege | Reader writes or steward-only delete | Role checks at the enforcement point (service), tests for each | Roles are static per key; no key rotation workflow |

Untrusted content: stored memories and recall results are labelled `untrusted data` in the API schema; the
UI renders them as text. Egress: the API calls only the configured Azure embeddings endpoint.

## Runbook
- **Health:** `GET /health/live` (process), `GET /health/ready` (database and pgvector).
- **Metrics:** `GET /metrics` with a steward key. Watch `p17_memory_writes{outcome}`, `p17_policy_denials{reason}` and `p17_operation_seconds`.
- **Audit:** `GET /api/v1/audit-events` (steward). Filter by `action` and `outcome` client-side for now.
- **Delete a memory:** steward for team scope; the owner for personal scope. Deleting does not restore a superseded predecessor.
- **Retention:** `MEMORY_RETENTION_DAYS` sets `expires_at` at write time. Expired rows are excluded from reads but not yet physically purged; a purge job is deferred.
- **Unknown outcome:** repeat the same request with the same Idempotency-Key. Expect `replayed`, or `created` if the first attempt never committed.
- **Rotate keys:** replace the value in `AUTH_KEYS` (or `.env`) and restart the API. Old keys stop working at restart.

## Azure deployment (template only)
`deploy/azure/main.bicep` describes Container Apps for the API and UI, managed identity for Azure OpenAI and
PostgreSQL Flexible Server with pgvector. Not deployed or compiled here. See `deploy/azure/README.md`.
