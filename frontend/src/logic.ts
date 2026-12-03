import type { Memory, MemoryStatus, RecallHit, Role, Scope, Session, WriteResult } from "./types";

export const FACT_KEY_PATTERN = /^[a-z0-9][a-z0-9_.-]{0,119}$/;
export const MAX_CONTENT_CHARS = 2000;
export const MIN_PURPOSE_CHARS = 5;
export const MAX_PURPOSE_CHARS = 200;
export const WRITER_ROLES: Role[] = ["contributor", "steward"];

export function canWrite(role: Role | undefined): boolean {
  return role !== undefined && WRITER_ROLES.includes(role);
}

/** Mirrors the server rule: team memories need a steward; personal memories need their owner. */
export function canDelete(session: Session | null, memory: Memory): boolean {
  if (!session) return false;
  if (memory.scope === "team") return session.role === "steward";
  return canWrite(session.role) && memory.owner_id === session.caller_id;
}

export interface WriteDraft {
  content: string;
  purpose: string;
  factKey: string;
  confidence: number;
}

/** Returns the first problem with a draft, or null when it can be sent. Mirrors the API contract. */
export function validateWrite(draft: WriteDraft): string | null {
  const content = draft.content.trim();
  if (!content) return "Write the fact in plain words before saving.";
  if (content.length > MAX_CONTENT_CHARS) return `Facts must be ${MAX_CONTENT_CHARS} characters or fewer.`;
  if (draft.purpose.trim().length < MIN_PURPOSE_CHARS || draft.purpose.length > MAX_PURPOSE_CHARS) {
    return `Purpose must be ${MIN_PURPOSE_CHARS} to ${MAX_PURPOSE_CHARS} characters.`;
  }
  if (draft.factKey && !FACT_KEY_PATTERN.test(draft.factKey)) {
    return "Fact slot must use lowercase letters, digits, dots, dashes or underscores.";
  }
  if (!Number.isFinite(draft.confidence) || draft.confidence < 0 || draft.confidence > 1) {
    return "Confidence must be between 0 and 1.";
  }
  return null;
}

export function describeWrite(result: WriteResult): string {
  if (result.outcome === "replayed") return "Replayed: this Idempotency-Key already stored this write. Nothing new was written.";
  if (result.outcome === "unchanged") return "Unchanged: identical content already exists in this scope. No row was added.";
  const contradiction = result.contradiction;
  if (contradiction?.resolution === "superseded_previous") {
    return "Created and active. The earlier fact in this slot was superseded because this one has higher confidence.";
  }
  if (contradiction?.resolution === "held_for_review") {
    return "Created but held for review. It contradicts an active fact with equal or higher confidence, so it is not recalled.";
  }
  return "Created and active.";
}

export function statusTone(status: MemoryStatus): "good" | "muted" | "warn" {
  if (status === "active") return "good";
  if (status === "conflicting") return "warn";
  return "muted";
}

/** Cosine similarity shown as a bar: negative similarity is shown as an empty bar, never a negative width. */
export function scoreBarPercent(score: number): number {
  return Math.round(Math.min(1, Math.max(0, score)) * 1000) / 10;
}

export function sortHitsByScore(hits: RecallHit[]): RecallHit[] {
  return [...hits].sort((a, b) => b.score - a.score || a.memory_id.localeCompare(b.memory_id));
}

export function scopeLabel(scope: Scope): string {
  return scope === "team" ? "Team" : "Personal";
}

/** Maps a [-1, 1] projected coordinate into SVG space, with padding and y pointing down. */
export function toSvg(x: number, y: number, width: number, height: number, padding = 36): [number, number] {
  const clamp = (value: number) => Math.min(1, Math.max(-1, value));
  const sx = padding + ((clamp(x) + 1) / 2) * (width - padding * 2);
  const sy = padding + ((1 - (clamp(y) + 1) / 2)) * (height - padding * 2);
  return [Math.round(sx * 10) / 10, Math.round(sy * 10) / 10];
}

/** Stable stagger so points appear one after another without randomness in tests. */
export function staggerMs(index: number, step = 35, cap = 1400): number {
  return Math.min(cap, index * step);
}

export function matchesStatus(memory: Memory, filter: MemoryStatus | "all"): boolean {
  return filter === "all" || memory.status === filter;
}
