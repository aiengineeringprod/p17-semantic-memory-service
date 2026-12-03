# ADR 0001: pgvector in the same PostgreSQL, with scope applied in SQL before ordering

Status: accepted (P17 v1.0.0, policy 2026-12-01.1)

## Context
Recall must never rank a memory the caller may not read. Scope, tenant and expiry are security
boundaries, not display filters. The service also needs transactional writes that include the
idempotency record and the audit row.

## Decision
- Store memories, embeddings (`vector(384)`), idempotency keys and audit events in one PostgreSQL 16+
  database with the pgvector extension.
- Recall runs one statement whose WHERE clause holds tenant, `status = 'active'`, `expires_at > now()`
  and the (scope, owner) pairs from the credential. Only then does it `ORDER BY embedding <=> query LIMIT k`.
- Use `SET LOCAL hnsw.iterative_scan = relaxed_order` inside the recall transaction so an HNSW scan keeps
  going until it has k rows that pass the filter.
- Build the read pairs from the credential in `policy.read_pairs`. A personal pair always uses the
  caller's own id.

## Alternatives considered
- **A separate vector database.** Would split the authorisation boundary from the rows it protects and
  make the write, index and audit one distributed transaction. Rejected for this slice.
- **Post-filtering in Python.** Retrieves top-k across all tenants, then drops rows. Under load from one
  tenant this returns too few results and can leak timing or counts. Rejected.
- **Partitioning by tenant.** Strong isolation but operationally heavy for a learning slice. Deferred.

## Consequences
- The vector index depends on pgvector 0.8 or later for `iterative_scan`. The compose image
  `pgvector/pgvector:pg16` provides it; older images would silently return fewer rows under a filter.
- With very small tables PostgreSQL may use a btree index on (tenant, scope) instead of HNSW. This is
  correct and exact for the scoped subset; the HNSW index is used for large unfiltered or
  well-populated scopes. Tests assert an index scan, not a specific index.
- Approximate search means the ranking can differ slightly from an exact scan. The scoped candidate
  count in each response shows how many rows were eligible.
