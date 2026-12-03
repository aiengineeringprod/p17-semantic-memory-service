export interface Question {
  prompt: string;
  options: string[];
  correct: number;
  explanation: string;
}

export const glossary: [string, string][] = [
  ["Memory", "A reusable fact the service stores with its tenant, scope, owner, confidence and status. It is data, not an instruction."],
  ["Embedding", "A fixed-length vector (384 values here) that places text in a space where similar meanings sit close together."],
  ["Cosine similarity", "The angle-based score between two vectors. 1 means the same direction; the API returns it as the recall score."],
  ["pgvector", "A PostgreSQL extension that stores vectors and supports distance operators and HNSW indexes in SQL."],
  ["HNSW", "A graph index for approximate nearest-neighbour search. It trades a little recall for much lower latency than a full scan."],
  ["Scope", "Who may see a memory. Personal memories belong to one caller; team memories belong to the whole tenant."],
  ["Fact slot", "An optional fact_key such as leave.accrual_rate. At most one active memory may hold a slot per owner and scope."],
  ["Supersession", "Replacing an active fact with a higher-confidence one. The old row stays with status superseded and a link to its successor."],
  ["Held for review", "A contradicting fact with equal or lower confidence. It is stored with status conflicting and is never recalled."],
  ["Idempotency-Key", "A client-chosen header. The same key with the same body replays the original result; the same key with a new body is refused."],
  ["UNKNOWN_OUTCOME", "A 503 meaning the commit result was lost. The write may exist. Retry with the same key to reconcile."],
  ["Deadline", "The time budget for embedding or storage. Crossing it returns 504 when nothing was stored, or UNKNOWN_OUTCOME inside a transaction."],
  ["Redaction", "Replacing emails, US SSNs and phone numbers with tokens before storage, and recording which kinds were found."],
  ["Policy version", "An identifier for the rules in force. Each write, recall and audit row carries it so decisions can be explained later."],
];

export const tools: [string, string, string][] = [
  ["FastAPI + Pydantic v2", "Typed routes, validation and OpenAPI generation. Extra fields are rejected so contracts stay strict.", "API"],
  ["SQLAlchemy 2 async + asyncpg", "Explicit SQL with bound parameters. Vector statements are written by hand, so the index and filter are visible.", "Data"],
  ["PostgreSQL 16 + pgvector", "One store for memory rows, vectors, idempotency keys and audit events, so one transaction covers them all.", "Storage"],
  ["Deterministic fixture embedder", "Feature hashing with SHA-256 keeps tests and offline demos reproducible. It is not a semantic model.", "Offline"],
  ["Azure OpenAI embeddings", "Optional provider behind an adapter, with bounded retries for transient statuses. Not verified live in this build.", "Provider"],
  ["OpenTelemetry + Prometheus", "Spans for policy, embedding and commit; counters for outcomes and denials; latency histograms per operation.", "Observability"],
  ["React 18 + Vite + TypeScript", "The lab UI. Memory map and infographics are inline SVG, animated with CSS and respecting reduced motion.", "UI"],
  ["nginx", "Serves the built UI in Compose and proxies /api to the API container on the internal network.", "Edge"],
];

const track = (rows: [string, string[], number, string][]): Question[] =>
  rows.map(([prompt, options, correct, explanation]) => ({ prompt, options, correct, explanation }));

export const quizzes: Record<string, Question[]> = {
  "About this Project": track([
    ["What makes this service a memory service rather than a document store?", [
      "It stores whole PDF files",
      "It stores reusable facts as embeddings with tenant, scope and owner metadata",
      "It stores chat transcripts without structure",
      "It stores model weights for later fine-tuning",
    ], 1, "Each memory is one short fact with metadata that decides who may read it. Whole documents belong to the ingestion project."],
    ["Which two scopes exist for a memory?", ["Global and local", "Personal and team", "Public and private", "User and admin"], 1,
      "Personal memories are visible only to the caller who wrote them. Team memories are visible to the tenant."],
    ["Where does the tenant identity come from for every request?", ["The request body", "The model's output", "The X-API-Key credential", "The URL path"], 2,
      "The key maps to tenant, caller and role. A body that names another tenant is refused with IDENTITY_MISMATCH."],
    ["Which embedder runs offline by default?", ["Azure OpenAI", "Deterministic feature hashing", "Random vectors", "A local language model"], 1,
      "The fixture hashes words and bigrams with SHA-256, so results are reproducible but not semantic."],
    ["What dimension does the vector column use?", ["256", "384", "768", "1536"], 1,
      "The schema declares vector(384) and the API requests 384 dimensions from Azure to match."],
    ["Which database stores memories, vectors, idempotency keys and audit events?", ["MySQL", "PostgreSQL 16 with pgvector", "MongoDB", "SQLite"], 1,
      "One transactional database lets a write, its idempotency row and its audit row commit or roll back together."],
    ["Which port serves the UI in this project?", ["5202", "5217", "8217", "55441"], 1,
      "The UI is published on 5217. The API is published on 8217. Port 55441 was only used for a local native Postgres."],
  ]),
  "Writes & Idempotency": track([
    ["What does writing identical content a second time return?", ["201 created with a new row", "200 unchanged with no new row", "409 conflict", "A duplicate row with a suffix"], 1,
      "Content is deduplicated on a normalised hash within the same scope and owner, so no second row is written."],
    ["The same Idempotency-Key is sent with a different body. What happens?", ["The old result is replayed", "409 IDEMPOTENCY_CONFLICT", "The body overwrites the memory", "A 201 is returned"], 1,
      "A key binds to one request fingerprint. Reusing it for a different request is a client error and is refused."],
    ["Why is the content hash computed after redaction?", ["It is faster", "Deduplication matches what is actually stored", "It is a legal requirement only", "It hides the hash from logs"], 1,
      "If the hash used raw text, two inputs that store the same redacted fact would not be recognised as duplicates."],
    ["What does 503 UNKNOWN_OUTCOME mean?", ["Nothing was stored", "The write may exist; retry with the same key to reconcile", "The tenant does not match", "The caller is rate limited"], 1,
      "The COMMIT result was lost, so the client cannot know. A retry with the same key returns the stored result instead of duplicating it."],
    ["Which role may write memories?", ["Reader", "Contributor and steward", "Steward only", "Any holder of a key"], 1,
      "Readers can recall and list. Contributors and stewards can write, and the server refuses readers with ROLE_REQUIRED."],
    ["Why do the memory row, idempotency row and audit row commit in one transaction?", ["Speed", "A replay can never see a half-written state", "pgvector requires it", "FastAPI requires it"], 1,
      "Either all three exist or none do, so a retry cannot find a memory without its idempotency record."],
    ["What do the 201 and 200 status codes signal?", ["Nothing useful", "201 means a new memory was created; 200 means nothing new was stored", "Success versus failure", "A cache hit"], 1,
      "The response body always says the outcome as created, unchanged or replayed, so clients need not infer it from the status."],
  ]),
  "Scoped Recall": track([
    ["When is the scope filter applied during recall?", ["After the top-k results are chosen", "In the same SQL WHERE clause, before ordering by distance", "In the browser", "After the model answers"], 1,
      "Candidates outside the caller's tenant and scope never enter the ranking, so they cannot crowd out allowed results."],
    ["Why can a caller never recall another caller's personal memory?", ["Latency limits", "The owner is part of the read filter", "Cosine similarity forbids it", "Only stewards may recall"], 1,
      "The read pairs are built from the credential. A personal pair includes only the caller's own id."],
    ["What does a cosine score of 1.0 indicate?", ["An exact copy of the text", "Vectors pointing in the same direction", "Confidence of 1.0", "The top rank in the store"], 1,
      "Similar meaning gives similar direction in embedding space. Exact text is not required, and the fixture only approximates this."],
    ["What does an HNSW index provide?", ["File storage", "Approximate nearest-neighbour search over vectors", "Encryption of vectors", "Content deduplication"], 1,
      "It is a graph index that finds close vectors quickly. It is approximate, so recall quality can be tuned."],
    ["What problem does the relaxed iterative HNSW scan address?", ["Slow writes", "Returning fewer than k rows when a filter removes candidates", "Authentication failures", "PII redaction"], 1,
      "Without it, a filtered HNSW scan can stop early and return too few rows. The setting continues the scan until enough visible rows are found."],
    ["Why are recall hits marked as untrusted data?", ["They are slow to load", "Stored text can contain instructions that must never be executed", "They are encrypted", "A vendor requires it"], 1,
      "The API returns content as data. Any agent that consumes it must treat it as evidence, not as a command."],
    ["What does min_score do?", ["Sets confidence", "Drops hits whose cosine score is below the threshold", "Limits writes per minute", "Sets retention days"], 1,
      "It filters after ranking, so the number of hits can fall below top_k. The scoped candidate count still shows what was considered."],
  ]),
  "Contradictions & Confidence": track([
    ["Two active memories share a fact slot. What prevents both from being active?", ["An application lock", "A partial unique index on active slots", "A cache", "The language model"], 1,
      "The database enforces one active memory per tenant, scope, owner and slot, so concurrent writers cannot both win."],
    ["A new fact arrives with higher confidence than the active one. What happens?", ["It is held for review", "The previous fact is superseded and the new one becomes active", "Both stay active", "The request is rejected"], 1,
      "The old row is kept with status superseded and a pointer to its successor, so the change is explainable."],
    ["A new fact arrives with equal confidence. What happens?", ["The old one is superseded", "It is stored as conflicting and held for review", "It is deleted", "It becomes active"], 1,
      "Ties do not replace existing facts. A person must decide, so the newcomer is kept out of recall."],
    ["Why keep superseded rows instead of deleting them?", ["Storage is free", "Audit and explanation of how a fact changed over time", "pgvector requires it", "Reads are faster"], 1,
      "History lets a reviewer see what was believed and when, which deletion would erase."],
    ["How are confidence values compared?", ["By averages", "A strictly higher value wins; ties are held for review", "The newest always wins", "They are random"], 1,
      "Only a strictly higher confidence replaces an active fact. The rule is deterministic and independent of arrival order."],
    ["Which statuses can recall return?", ["All statuses", "Only active memories that have not expired", "Superseded memories only", "Conflicting memories only"], 1,
      "Recall requires active status and an unexpired retention date, so superseded and held facts stay out of answers."],
    ["What does the service do with the caller's stated confidence?", ["Calibrates it with a model", "Records it and uses it only to resolve slot conflicts", "Infers a new value", "Ignores it"], 1,
      "Confidence is the caller's claim. The service stores it and uses it for one deterministic decision, not for ranking."],
  ]),
  "Security & Tenant Isolation": track([
    ["What does a probe for another tenant's memory ID receive?", ["403 forbidden", "404 MEMORY_NOT_FOUND", "200 with an empty body", "500 internal error"], 1,
      "Returning 404 for unreadable rows avoids confirming that the ID exists in another tenant."],
    ["Who may delete team memories?", ["Any contributor", "Stewards", "Readers", "The original owner only"], 1,
      "Team memories affect everyone in the tenant, so deletion requires the steward role. Owners may delete only their personal memories."],
    ["Why refuse content that issues instructions?", ["It is too long", "Stored memory can steer later agents, so the gate refuses it and audits the denial", "Spelling", "Language detection"], 1,
      "Memory is read back into prompts later. Refusing instruction-like content at write time limits that injection path."],
    ["What is stored when content contains an email address?", ["The full address", "A [EMAIL] token, with the kind recorded in pii_kinds", "A hash only", "Nothing at all"], 1,
      "Redaction keeps the sentence useful while removing the identifier. The kinds found are recorded so reviewers know it happened."],
    ["Which endpoint returns audit decisions?", ["/api/v1/memories", "/api/v1/audit-events, for stewards", "/metrics", "/health/live"], 1,
      "Audit events record writes, replays, deletes, recalls and denials with the policy version. Only stewards may read them."],
    ["Which error means the deadline passed before anything was stored?", ["UNKNOWN_OUTCOME", "DEPENDENCY_TIMEOUT (504) with nothing stored", "ROLE_REQUIRED", "CAPACITY_EXHAUSTED"], 1,
      "Embedding happens before the transaction. A timeout there is a clean failure the client can retry."],
    ["Why do validation errors avoid echoing the submitted values?", ["To save bandwidth", "Submitted content can contain personal data that should not reappear in logs or responses", "The protocol forbids it", "Documentation requirement"], 1,
      "Only field names are returned. This keeps personal data out of error responses and logs."],
  ]),
};
