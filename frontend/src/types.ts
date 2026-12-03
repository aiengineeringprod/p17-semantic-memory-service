export type Role = "reader" | "contributor" | "steward";
export type Scope = "personal" | "team";
export type MemoryStatus = "active" | "superseded" | "conflicting";

export interface Session {
  tenant_id: string;
  caller_id: string;
  role: Role;
  provider: "fixture" | "azure";
  embedding_model: string;
  embedding_dimension: number;
  policy_version: string;
  retention_days: number;
}

export interface Memory {
  id: string;
  tenant_id: string;
  owner_id: string;
  scope: Scope;
  fact_key: string | null;
  content: string;
  content_hash: string;
  confidence: number;
  status: MemoryStatus;
  superseded_by: string | null;
  pii_kinds: string[];
  created_by: string;
  embedding_model: string;
  created_at: string;
  expires_at: string;
}

export interface Contradiction {
  resolution: "superseded_previous" | "held_for_review";
  related_memory_id: string;
}

export interface WriteResult {
  outcome: "created" | "unchanged" | "replayed";
  memory: Memory;
  contradiction: Contradiction | null;
  policy_version: string;
  trace_id: string;
}

export interface RecallHit {
  memory_id: string;
  scope: Scope;
  fact_key: string | null;
  content: string;
  confidence: number;
  score: number;
  created_at: string;
}

export interface RecallResponse {
  policy_version: string;
  scopes_applied: Scope[];
  scoped_candidates: number;
  hits: RecallHit[];
  trace_id: string;
}

export interface MapPoint {
  memory_id: string;
  x: number;
  y: number;
  scope: Scope;
  status: MemoryStatus;
  fact_key: string | null;
  label: string;
}

export interface MemoryMap {
  method: string;
  explained_variance: number[];
  points: MapPoint[];
  query_point: [number, number] | null;
}

export interface ApiOperation {
  path: string;
  method: string;
  summary: string;
}

export interface AuditEvent {
  id: number;
  actor_id: string;
  role: string;
  action: string;
  resource_id: string | null;
  outcome: string;
  reason_code: string | null;
  policy_version: string;
  trace_id: string;
  created_at: string;
}
