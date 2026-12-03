# ADR 0002: Idempotency by content and key, and contradictions resolved by confidence

Status: accepted (P17 v1.0.0, policy 2026-12-01.1)

## Context
Agents retry. Networks lose responses after a COMMIT. Two sources can assert conflicting facts about the
same slot. The service must not duplicate memories, must not silently overwrite a fact, and must tell
the client what happened.

## Decision
1. **Content dedupe.** Content is normalised (NFC, single spaces) and hashed after PII redaction. The
   unique key is (tenant, scope, owner, hash). An identical write returns `unchanged` and writes nothing.
2. **Idempotency-Key.** A key maps to a SHA-256 fingerprint of the canonical request body and to the
   memory it produced. Same key and same body returns `replayed`; same key and a different body is
   refused with `IDEMPOTENCY_CONFLICT`.
3. **Fact slots.** An optional `fact_key` names a slot. A partial unique index allows one active memory
   per (tenant, scope, owner, slot). A newcomer with strictly higher confidence supersedes the active
   row (the old row keeps `superseded` status and points to the newcomer). Equal or lower confidence is
   stored as `conflicting` and is excluded from recall.
4. **One transaction.** Memory row, supersession, idempotency row and audit row commit together.
5. **Unknown outcome.** If COMMIT's result is lost, the API returns `503 UNKNOWN_OUTCOME`. The client
   retries with the same key, which reconciles to `replayed` instead of creating a duplicate.

## Alternatives considered
- **Last write wins.** Simple, but silently destroys history and lets a low-quality source overwrite a
  better one. Rejected.
- **Ask a model to adjudicate contradictions.** Non-deterministic and outside the policy boundary. The
  rule stays deterministic; a model may propose facts, never decide the slot. Rejected for v1.
- **Mutable rows with a version counter.** Equivalent history, but supersession links are clearer for
  audit and need no read-modify-write races.

## Consequences
- Equal confidence is held for review, not resolved. A steward workflow for conflicts is deferred.
- Content dedupe spans statuses: re-submitting text that was once superseded returns `unchanged` with
  the superseded row. The client sees the status and can decide.
- Deleting a superseding memory leaves the predecessor superseded (no automatic restoration).
