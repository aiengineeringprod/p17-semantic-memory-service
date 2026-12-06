# Verification record

## Current fixture container release (2026-12-06)

[Source-matched report](../../../quality/ci-checks/p17-browser-release/results.json):
**90 backend / 17 frontend / 1 browser test passed, zero skipped**.
Compose configuration, runtime/test image builds, readiness, OpenAPI/Swagger,
browser scenarios and cleanup passed. Seven fresh README-linked screenshots
are persisted in `docs/screenshots/`.

The browser exercises semantic writes, idempotent replay, redaction, scoped recall,
the memory map/store, audit, live source/API views and mobile layout. All five
seven-question learning tracks are answered and graded. A component regression
covers the repaired Knowledge Base icon mapping.

Repeat from this project:

```bash
python3 .github/scripts/compose_ci.py --project-id p17 --browser
```

This was an isolated working-tree fixture run, not hosted Actions, a clean-checkout
release, live Azure verification or independent acceptance. Existing databases
were untouched; the temporary stack and volumes were removed. Historical latency
measurements below were not rerun.

## Historical native verification

Build: P17 Semantic Memory Service, API 1.0.0, policy 2026-12-01.1. Verified on a developer laptop (macOS),
native PostgreSQL 18.7 with pgvector 0.8.7 on 127.0.0.1:55441, Python 3.14 and Node 26 locally.

## What was run

| Check | Command (from the project) | Result |
|---|---|---|
| Docker engine | `timeout 15 docker info` (once) | Not responsive (exit 1). Engine was not restarted. **Compose was not run.** |
| Backend tests | `TEST_DATABASE_URL=... python -m pytest` in `backend/` | **90 passed, 0 failed** (39 unit, 34 integration incl. pgvector, 17 adversarial) |
| Backend lint | `ruff check app tests` | Passed |
| Frontend types | `tsc --noEmit` | Passed |
| Frontend unit tests | `vitest run` from a colon-free mirror copy | **16 passed, 0 failed** (13 logic, 3 quiz) |
| Frontend build | `vite build` (npm run build) | Passed |
| OpenAPI export | `GET /openapi.json` from the running API, saved to `api/openapi.json` | 12 operations, all with summaries |
| End-to-end | Playwright (`node node_modules/@playwright/test/cli.js test`) against API 8217 and UI 5217 | **1 passed** (write, replay, recall with map, store, audit, knowledge base, quiz, mobile) |
| Screenshots | captured by the end-to-end run | **7 PNG files** in `docs/screenshots/` |
| Latency benchmark | `eval/latency_bench.py`: 200 writes, 300 recalls, concurrency 8, fixture provider | Writes p50 22.3 ms, p95 50.3 ms, p99 95.3 ms (298 rps). Recalls p50 15.7 ms, p95 28.8 ms, p99 37.8 ms (465 rps). 0 errors. |

Notes on the environment:
- The workspace path contains a colon, which breaks Vitest's jsdom suites. Vitest and the Playwright run
  used a colon-free mirror copy of `frontend/`. Source was identical; the mirror was re-synced before each run.
- Python 3.14 was used locally. The Dockerfile targets Python 3.11; that image was **not built or tested**.
- The end-to-end run expects an empty `memories_v1` table, because repeating the same fact returns `unchanged`.

## Acceptance criteria to tests

| Criterion (PRD section 12) | Evidence | Status |
|---|---|---|
| Setup and execution work from a clean checkout using documented commands | Native steps were run in this workspace. Compose was not run (Docker unresponsive). | **Partly verified** |
| API contracts and configuration are versioned | `api/openapi.json` (version 1.0.0, path `/api/v1`); `policy_version` in every write, recall, audit row and `/health/ready`; `test_health_and_session_report_fixture_mode_and_policy_version`; schema tests in `unit/test_contracts.py` | Verified |
| At least 10 positive, negative and boundary tests | `unit/test_contracts.py` boundaries (`test_confidence_boundaries_are_enforced`, `test_confidence_exact_bounds_are_accepted`, `test_top_k_boundaries`, `test_content_length_limit_is_inclusive_at_2000`, `test_fact_key_must_be_a_safe_slot_name`); `integration/test_api.py` (`test_identical_content_is_unchanged_and_writes_no_second_row`, `test_min_score_threshold_filters_low_similarity_hits`, `test_expired_memories_are_not_recalled`, `test_reader_cannot_write_and_is_told_which_role_is_needed`) | Verified (90 tests in total) |
| Authorization and tenant isolation tests pass | `test_other_tenants_are_invisible_to_recall_and_to_direct_reads`, `test_other_callers_personal_memories_are_never_recalled`, `test_body_tenant_must_match_the_credential`, `test_delete_rules_team_needs_steward_personal_needs_owner`, `test_missing_or_unknown_key_is_unauthenticated`; adversarial `test_cross_tenant_id_probing_returns_not_found_not_forbidden`, `test_tenant_cannot_be_spoofed_through_the_body`, `test_reader_cannot_escalate_by_writing_team_memories` | Verified |
| Timeout, retry and unknown-outcome behaviour is demonstrated | `test_timeout_before_storage_is_reported_and_nothing_is_written` (504, nothing stored); `test_lost_commit_result_is_unknown_outcome_and_retry_reconciles_without_duplicates` (503 UNKNOWN_OUTCOME, then `replayed`, one row); `unit/test_embedding.py` bounded retries (`test_azure_retries_transient_status_then_succeeds`, `test_azure_gives_up_after_the_bounded_retry_budget`) | Verified with fault injection (not with a real Azure outage) |
| Traces and operational metrics are queryable | `/metrics` (steward only) exposes `p17_memory_writes`, `p17_policy_denials`, `p17_operation_seconds` (`test_metrics_are_steward_only`); `/api/v1/audit-events` returns decisions with trace ids (`test_listing_filters_by_status_and_audit_is_steward_only`). Spans are created in `service.py`. | Metrics and audit verified. **Jaeger query not verified** (Compose not run). |
| README includes architecture, local run, test, security and troubleshooting | `README.md`, `docs/architecture.md` | Checked by inspection |
| Known limitations and deferred production controls documented | `README.md` section "Known limits", `docs/architecture.md` residual risks | Checked by inspection |

Functional requirements:
- FR1 validated request with tenant, caller, purpose and correlation: contracts tests; `X-Request-ID` header.
- FR3 validate proposals before use: `test_instruction_payloads_are_refused_and_audited` (4 payloads), scenario `reader-and-injection-refusals-v1`.
- FR4 deadlines, budgets, retries, cancellation: deadlines and bounded retries are tested. The write budget (429 `CAPACITY_EXHAUSTED`) is implemented but **has no dedicated test**. **Cancellation is not implemented** (the synchronous API has no job to cancel).
- FR5 persist idempotency and audit state: `test_idempotency_key_replay_returns_the_original_and_conflicting_body_is_refused`.
- FR7 health and metrics: `test_health_and_session_report_fixture_mode_and_policy_version`, `test_metrics_are_steward_only`.
- FR8 deterministic fixtures and replayable scenarios: `fixtures/scenarios.json` (4 scenarios) replayed by `integration/test_scenarios.py`.

## Not verified (explicit list)
1. Docker Compose: `docker compose config` and `docker compose up --build -d` were **not run**. The Docker engine did not respond. `/health/ready` through nginx was not checked.
2. Images: the backend and frontend Dockerfiles were not built.
3. Python 3.11 (the image runtime): tests ran only on Python 3.14.
4. Live Azure OpenAI: not reachable here. Every test and benchmark used `MODEL_PROVIDER=fixture`. Retry behaviour was tested with a mocked transport.
5. Semantic quality: the fixture embedder is feature hashing, not a semantic model. Recall scores in the screenshots are low for this reason. No retrieval-quality claim is made.
6. Jaeger / OTLP export: spans are created; the export to a collector was not checked.
7. Load beyond the benchmark: one API worker, one database, eight concurrent clients, 500 requests in total. No soak or failover test.
8. Azure Bicep: not compiled (no Azure CLI or Bicep tooling here).
9. Playwright ran in one browser (Chromium, desktop plus one 390 px mobile viewport).
