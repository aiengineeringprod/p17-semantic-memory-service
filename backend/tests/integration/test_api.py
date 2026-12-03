"""Contract and behaviour tests through the HTTP API against a real PostgreSQL + pgvector database."""

import asyncio

from app.contracts import DomainError
from app.store.errors import CommitOutcomeUnknown
from tests.conftest import CONTRIBUTOR, ERIN, READER, STEWARD, TENANT_B

TEAM_RATE = {
    "tenant_id": "tenant-a", "caller_id": "bob", "purpose": "Share the leave accrual rule",
    "scope": "team", "fact_key": "leave.accrual_rate",
    "content": "Employees accrue 1.5 days of annual leave per month of service.", "confidence": 0.9,
}
LEAVE_QUESTION = {"query": "How is annual leave accrued?", "top_k": 3}


def body(**overrides) -> dict:
    return TEAM_RATE | overrides


async def write(client, headers=CONTRIBUTOR, key=None, **overrides):
    extra = {"Idempotency-Key": key} if key else {}
    return await client.post("/api/v1/memories", json=body(**overrides), headers=headers | extra)


async def test_health_and_session_report_fixture_mode_and_policy_version(make_client):
    async with make_client() as (client, _):
        assert (await client.get("/health/live")).json()["status"] == "alive"
        ready = await client.get("/health/ready")
        assert ready.status_code == 200 and ready.json()["status"] == "ready"
        session = (await client.get("/api/v1/session", headers=CONTRIBUTOR)).json()
        assert session["provider"] == "fixture" and session["embedding_dimension"] == 384
        assert session["role"] == "contributor" and session["policy_version"]


async def test_first_write_is_created_with_201_and_a_location(make_client):
    async with make_client() as (client, _):
        response = await write(client)
        assert response.status_code == 201
        result = response.json()
        assert result["outcome"] == "created" and result["contradiction"] is None
        assert result["memory"]["scope"] == "team" and result["memory"]["owner_id"] == "*"
        assert response.headers["Location"] == f"/api/v1/memories/{result['memory']['id']}"


async def test_identical_content_is_unchanged_and_writes_no_second_row(make_client):
    async with make_client() as (client, _):
        first = (await write(client)).json()
        second = await write(client)
        assert second.status_code == 200 and second.json()["outcome"] == "unchanged"
        assert second.json()["memory"]["id"] == first["memory"]["id"]
        assert len((await client.get("/api/v1/memories", headers=CONTRIBUTOR)).json()) == 1


async def test_idempotency_key_replay_returns_the_original_and_conflicting_body_is_refused(make_client):
    async with make_client() as (client, _):
        original = await write(client, key="req-2026-0001")
        replay = await write(client, key="req-2026-0001")
        assert replay.status_code == 200 and replay.json()["outcome"] == "replayed"
        assert replay.json()["memory"]["id"] == original.json()["memory"]["id"]
        conflict = await write(client, key="req-2026-0001", content="A different fact entirely.")
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


async def test_reader_cannot_write_and_is_told_which_role_is_needed(make_client):
    async with make_client() as (client, _):
        response = await write(client, headers=READER, caller_id="carol")
        assert response.status_code == 403 and response.json()["error"]["code"] == "ROLE_REQUIRED"


async def test_body_tenant_must_match_the_credential(make_client):
    async with make_client() as (client, _):
        response = await write(client, tenant_id="tenant-b")
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "IDENTITY_MISMATCH"
        assert response.json()["request_id"]


async def test_missing_or_unknown_key_is_unauthenticated(make_client):
    async with make_client() as (client, _):
        assert (await client.get("/api/v1/memories")).status_code == 401
        bad = await client.get("/api/v1/memories", headers={"X-API-Key": "not-a-real-key-that-is-long-enough"})
        assert bad.status_code == 401 and bad.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


async def test_personal_memory_is_redacted_and_the_kinds_are_recorded(make_client):
    async with make_client() as (client, _):
        response = await write(client, scope="personal", fact_key=None,
                               content="Contact jo@example.com about the leave policy exception.")
        memory = response.json()["memory"]
        assert "jo@example.com" not in memory["content"] and "[EMAIL]" in memory["content"]
        assert memory["pii_kinds"] == ["email"]


async def test_a_higher_confidence_fact_supersedes_and_a_lower_one_is_held_for_review(make_client):
    async with make_client() as (client, _):
        first = (await write(client, content="Leave accrues at 1.5 days per month.", confidence=0.6)).json()
        newer = (await write(client, content="Leave accrues at 2 days per month.", confidence=0.95)).json()
        assert newer["contradiction"] == {"resolution": "superseded_previous",
                                          "related_memory_id": first["memory"]["id"]}
        held = (await write(client, content="Leave accrues at 3 days per month.", confidence=0.5)).json()
        assert held["contradiction"]["resolution"] == "held_for_review"
        assert held["memory"]["status"] == "conflicting"
        old = (await client.get(f"/api/v1/memories/{first['memory']['id']}", headers=CONTRIBUTOR)).json()
        assert old["status"] == "superseded" and old["superseded_by"] == newer["memory"]["id"]


async def test_fact_slots_are_separate_per_owner(make_client):
    async with make_client() as (client, _):
        bob = await write(client, scope="personal", fact_key="timezone", content="Bob works in IST.", confidence=0.7)
        erin = await write(client, headers=ERIN, scope="personal", fact_key="timezone",
                           caller_id="erin", content="Erin works in CET.", confidence=0.4)
        assert bob.json()["contradiction"] is None and erin.json()["contradiction"] is None
        assert erin.json()["memory"]["status"] == "active"


async def test_recall_returns_scored_hits_and_the_most_similar_memory_first(make_client):
    async with make_client() as (client, _):
        await write(client, content="Employees accrue 1.5 days of annual leave per month of service.")
        await write(client, fact_key="expenses.receipt", content="Receipts are required above 25 dollars.")
        result = (await client.post("/api/v1/recall", json=LEAVE_QUESTION, headers=READER)).json()
        assert result["scopes_applied"] == ["personal", "team"]
        assert result["scoped_candidates"] == 2
        scores = [hit["score"] for hit in result["hits"]]
        assert scores == sorted(scores, reverse=True) and all(-1 <= s <= 1 for s in scores)
        assert "annual leave" in result["hits"][0]["content"]
        assert result["hits"][0]["scope"] == "team"


async def test_recall_scope_filter_excludes_the_other_scope(make_client):
    async with make_client() as (client, _):
        await write(client, scope="personal", fact_key=None, content="Bob prefers morning standups.")
        team_only = await client.post("/api/v1/recall", json=LEAVE_QUESTION | {"scopes": ["team"]}, headers=CONTRIBUTOR)
        assert team_only.json()["scoped_candidates"] == 0 and team_only.json()["hits"] == []


async def test_other_callers_personal_memories_are_never_recalled(make_client):
    async with make_client() as (client, _):
        await write(client, scope="personal", fact_key=None,
                    content="Annual leave accrues in a private note only Bob reads.")
        for_erin = await client.post("/api/v1/recall", json=LEAVE_QUESTION, headers=ERIN)
        assert all("private note" not in hit["content"] for hit in for_erin.json()["hits"])


async def test_other_tenants_are_invisible_to_recall_and_to_direct_reads(make_client):
    async with make_client() as (client, _):
        mine = (await write(client)).json()["memory"]
        recall_b = await client.post("/api/v1/recall", json=LEAVE_QUESTION, headers=TENANT_B)
        assert recall_b.json()["hits"] == []
        direct = await client.get(f"/api/v1/memories/{mine['id']}", headers=TENANT_B)
        assert direct.status_code == 404 and direct.json()["error"]["code"] == "MEMORY_NOT_FOUND"


async def test_scope_is_applied_before_ranking_so_top_k_is_full_under_other_tenant_load(make_client):
    async with make_client() as (client, _):
        for index in range(25):  # other tenant: many near-identical, highly similar rows
            await write(client, headers=TENANT_B, tenant_id="tenant-b", caller_id="dave",
                        fact_key=None, content=f"Employees accrue leave variant {index} monthly.")
        for index in range(3):
            await write(client, fact_key=None, content=f"Annual leave rule number {index} for staff.")
        result = (await client.post("/api/v1/recall", json={"query": "annual leave rule", "top_k": 3},
                                    headers=CONTRIBUTOR)).json()
        assert len(result["hits"]) == 3 and result["scoped_candidates"] == 3


async def test_expired_memories_are_not_recalled(make_client):
    async with make_client(retention_days=0) as (client, _):
        await write(client)
        result = (await client.post("/api/v1/recall", json=LEAVE_QUESTION, headers=CONTRIBUTOR)).json()
        assert result["hits"] == [] and result["scoped_candidates"] == 0


async def test_min_score_threshold_filters_low_similarity_hits(make_client):
    async with make_client() as (client, _):
        await write(client)
        result = (await client.post("/api/v1/recall", json=LEAVE_QUESTION | {"min_score": 0.999},
                                    headers=CONTRIBUTOR)).json()
        assert all(hit["score"] >= 0.999 for hit in result["hits"])


async def test_delete_rules_team_needs_steward_personal_needs_owner(make_client):
    async with make_client() as (client, _):
        team = (await write(client)).json()["memory"]
        refused = await client.delete(f"/api/v1/memories/{team['id']}", headers=CONTRIBUTOR)
        assert refused.status_code == 403 and refused.json()["error"]["code"] == "ROLE_REQUIRED"
        removed = await client.delete(f"/api/v1/memories/{team['id']}", headers=STEWARD)
        assert removed.status_code == 204
        assert (await client.get(f"/api/v1/memories/{team['id']}", headers=STEWARD)).status_code == 404
        own = (await write(client, scope="personal", fact_key=None, content="Bob keeps notes on tea.")).json()
        assert (await client.delete(f"/api/v1/memories/{own['memory']['id']}", headers=ERIN)).status_code == 404
        assert (await client.delete(f"/api/v1/memories/{own['memory']['id']}", headers=CONTRIBUTOR)).status_code == 204


async def test_timeout_before_storage_is_reported_and_nothing_is_written(make_client):
    class SlowEmbedder:
        name = "slow-test"
        dimension = 384

        async def embed(self, texts):
            await asyncio.sleep(1.0)
            return [[0.0] * 384]

    async with make_client(embedder=SlowEmbedder(), request_deadline_seconds=0.05) as (client, _):
        response = await write(client)
        assert response.status_code == 504 and response.json()["error"]["code"] == "DEPENDENCY_TIMEOUT"
        assert (await client.get("/api/v1/memories", headers=CONTRIBUTOR)).json() == []


async def test_lost_commit_result_is_unknown_outcome_and_retry_reconciles_without_duplicates(make_client, monkeypatch):
    import app.service as service
    from app.store.write_memory import write_memory as real_write

    async def commit_then_lose_the_answer(engine, record, **kwargs):
        await real_write(engine, record, **kwargs)  # the row really commits ...
        raise CommitOutcomeUnknown("COMMIT result not received")  # ... but the client never hears so

    async with make_client() as (client, _):
        monkeypatch.setattr(service, "write_memory", commit_then_lose_the_answer)
        lost = await write(client, key="retry-me-0001")
        assert lost.status_code == 503 and lost.json()["error"]["code"] == "UNKNOWN_OUTCOME"
        monkeypatch.undo()
        retried = await write(client, key="retry-me-0001")
        assert retried.status_code == 200 and retried.json()["outcome"] == "replayed"
        assert len((await client.get("/api/v1/memories", headers=CONTRIBUTOR)).json()) == 1


async def test_concurrent_identical_writes_create_exactly_one_memory(make_client):
    async with make_client() as (client, _):
        responses = await asyncio.gather(*(write(client) for _ in range(10)))
        assert {r.status_code for r in responses} <= {200, 201, 409}
        outcomes = [r.json().get("outcome") for r in responses if r.status_code in (200, 201)]
        assert outcomes.count("created") == 1
        assert len((await client.get("/api/v1/memories", headers=CONTRIBUTOR)).json()) == 1


async def test_memory_map_projects_visible_memories_with_an_optional_query_point(make_client):
    async with make_client() as (client, _):
        for text in ["Leave accrues monthly.", "Receipts above 25 dollars.", "Travel needs pre-approval."]:
            await write(client, fact_key=None, content=text)
        result = (await client.get("/api/v1/memory-map", params={"query": "leave accrual"}, headers=READER)).json()
        assert result["method"] == "pca-2d-power-iteration" and len(result["explained_variance"]) == 2
        assert len(result["points"]) == 3 and result["query_point"] is not None
        assert all(-1 <= p["x"] <= 1 and -1 <= p["y"] <= 1 for p in result["points"])


async def test_listing_filters_by_status_and_audit_is_steward_only(make_client):
    async with make_client() as (client, _):
        await write(client, content="Leave accrues at 1.5 days.", confidence=0.6)
        await write(client, content="Leave accrues at 2 days.", confidence=0.9)
        active = (await client.get("/api/v1/memories", params={"status": "active"}, headers=CONTRIBUTOR)).json()
        superseded = (await client.get("/api/v1/memories", params={"status": "superseded"}, headers=CONTRIBUTOR)).json()
        assert len(active) == 1 and len(superseded) == 1
        assert (await client.get("/api/v1/audit-events", headers=READER)).status_code == 403
        events = (await client.get("/api/v1/audit-events", headers=STEWARD)).json()
        assert {event["action"] for event in events} >= {"memory.write"} and events[0]["trace_id"]


async def test_metrics_are_steward_only(make_client):
    async with make_client() as (client, _):
        assert (await client.get("/metrics", headers=CONTRIBUTOR)).status_code == 403
        metrics = await client.get("/metrics", headers=STEWARD)
        assert metrics.status_code == 200 and "p17_memory_writes" in metrics.text


async def test_domain_error_type_carries_status_and_code():
    error = DomainError(409, "CONCURRENT_WRITE", "retry")
    assert (error.status, error.code) == (409, "CONCURRENT_WRITE")
