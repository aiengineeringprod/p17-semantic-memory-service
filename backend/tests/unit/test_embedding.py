import math

import httpx
import pytest

from app.contracts import DomainError
from app.embedding import AzureEmbedder, FixtureEmbedder, hash_embed


def test_fixture_embedding_is_deterministic_and_unit_length():
    first = hash_embed("annual leave accrues monthly")
    assert first == hash_embed("annual leave accrues monthly")
    assert math.isclose(sum(v * v for v in first), 1.0, rel_tol=1e-9)
    assert len(first) == 384


async def test_fixture_embedder_returns_one_vector_per_text():
    vectors = await FixtureEmbedder().embed(["a", "b"])
    assert len(vectors) == 2 and all(len(v) == 384 for v in vectors)


def _azure(handler, retries=2):
    return AzureEmbedder("https://example.test", "embed", "2024-10-21", "key",
                         max_retries=retries, backoff_seconds=0.0,
                         transport=httpx.MockTransport(handler))


def _ok(texts_count: int):
    return httpx.Response(200, json={"data": [{"index": i, "embedding": [0.1] * 384} for i in range(texts_count)]})


async def test_azure_retries_transient_status_then_succeeds():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] == 1 else _ok(1)

    assert len(await _azure(handler).embed(["x"])) == 1
    assert calls["n"] == 2


async def test_azure_does_not_retry_a_rejected_request():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(400)

    with pytest.raises(DomainError) as raised:
        await _azure(handler).embed(["x"])
    assert raised.value.code == "EMBEDDING_REJECTED" and calls["n"] == 1


async def test_azure_gives_up_after_the_bounded_retry_budget():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(429)

    with pytest.raises(DomainError) as raised:
        await _azure(handler, retries=2).embed(["x"])
    assert raised.value.code == "DEPENDENCY_UNAVAILABLE" and calls["n"] == 3


async def test_azure_rejects_wrong_dimension_as_contract_violation():
    def handler(request):
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1] * 10}]})

    with pytest.raises(DomainError) as raised:
        await _azure(handler).embed(["x"])
    assert raised.value.code == "EMBEDDING_CONTRACT_VIOLATION"


async def test_azure_timeout_maps_to_dependency_timeout():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(DomainError) as raised:
        await _azure(handler, retries=0).embed(["x"])
    assert raised.value.code == "DEPENDENCY_TIMEOUT" and raised.value.status == 504
