"""Database-level guarantees: vector type, HNSW index use, slot and content uniqueness."""

from uuid import uuid4

import pytest
from sqlalchemy import text

from app.embedding import hash_embed
from app.store.vectors import vector_literal


async def test_embedding_is_vector_384_with_cosine_hnsw_index(make_client):
    async with make_client() as (_, app):
        async with app.state.engine.connect() as connection:
            column = await connection.scalar(text(
                "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
                "WHERE attrelid = 'memories_v1'::regclass AND attname = 'embedding'"))
            index = await connection.scalar(text(
                "SELECT indexdef FROM pg_indexes WHERE indexname = 'memories_embedding_hnsw'"))
    assert column == "vector(384)" and "USING hnsw" in index and "vector_cosine_ops" in index


async def test_scoped_recall_plan_starts_from_an_index_not_a_full_scan(make_client):
    """The tenant/scope predicate is applied through an index, so other tenants are not ranked."""
    async with make_client() as (_, app):
        vector = vector_literal(hash_embed("annual leave"))
        async with app.state.engine.begin() as connection:
            plan = "\n".join(row[0] for row in (await connection.execute(text(
                "EXPLAIN SELECT id FROM memories_v1 WHERE tenant_id = 'x' AND status = 'active' "
                "ORDER BY embedding <=> CAST(:q AS vector) LIMIT 3"), {"q": vector})).all())
    assert "Index" in plan and "Seq Scan" not in plan


async def test_unfiltered_vector_search_can_use_the_hnsw_index(make_client):
    async with make_client() as (_, app):
        vector = vector_literal(hash_embed("annual leave"))
        async with app.state.engine.begin() as connection:
            await connection.execute(text("SET LOCAL enable_seqscan = off"))
            plan = "\n".join(row[0] for row in (await connection.execute(text(
                "EXPLAIN SELECT id FROM memories_v1 ORDER BY embedding <=> CAST(:q AS vector) LIMIT 3"),
                {"q": vector})).all())
    assert "memories_embedding_hnsw" in plan


async def test_database_refuses_two_active_facts_in_one_slot(make_client):
    async with make_client() as (_, app):
        insert = text(
            "INSERT INTO memories_v1 (id, tenant_id, owner_id, scope, fact_key, content, content_hash, confidence, "
            "status, pii_kinds, purpose, created_by, embedding, embedding_model, created_at, updated_at, expires_at) "
            "VALUES (:id, 't', '*', 'team', 'slot.one', :content, :hash, 0.5, 'active', '{}', 'purpose one', 'a', "
            "CAST(:v AS vector), 'fixture', now(), now(), now() + interval '1 day')")
        vector = vector_literal(hash_embed("slot"))
        async with app.state.engine.begin() as connection:
            await connection.execute(insert, {"id": uuid4(), "content": "first", "hash": "a" * 64, "v": vector})
        with pytest.raises(Exception, match="uq_memory_active_fact"):
            async with app.state.engine.begin() as connection:
                await connection.execute(insert, {"id": uuid4(), "content": "second", "hash": "b" * 64, "v": vector})


async def test_database_refuses_duplicate_content_in_the_same_owner_scope(make_client):
    async with make_client() as (_, app):
        insert = text(
            "INSERT INTO memories_v1 (id, tenant_id, owner_id, scope, content, content_hash, confidence, status, "
            "pii_kinds, purpose, created_by, embedding, embedding_model, created_at, updated_at, expires_at) "
            "VALUES (:id, 't', '*', 'team', 'same', :hash, 0.5, 'active', '{}', 'purpose one', 'a', "
            "CAST(:v AS vector), 'fixture', now(), now(), now() + interval '1 day')")
        vector = vector_literal(hash_embed("same"))
        async with app.state.engine.begin() as connection:
            await connection.execute(insert, {"id": uuid4(), "hash": "c" * 64, "v": vector})
        with pytest.raises(Exception, match="uq_memory_content"):
            async with app.state.engine.begin() as connection:
                await connection.execute(insert, {"id": uuid4(), "hash": "c" * 64, "v": vector})
