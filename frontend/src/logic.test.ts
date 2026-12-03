import { describe, expect, test } from "vitest";
import {
  canDelete, canWrite, describeWrite, matchesStatus, scoreBarPercent, sortHitsByScore, staggerMs, toSvg, validateWrite,
} from "./logic";
import type { Memory, RecallHit, Session, WriteResult } from "./types";

const memory = (overrides: Partial<Memory> = {}): Memory => ({
  id: "m1", tenant_id: "tenant-a", owner_id: "*", scope: "team", fact_key: "leave.accrual_rate", content: "Leave accrues.",
  content_hash: "a".repeat(64), confidence: 0.9, status: "active", superseded_by: null, pii_kinds: [], created_by: "bob",
  embedding_model: "fixture", created_at: "", expires_at: "", ...overrides,
});

const session = (role: Session["role"], caller = "bob"): Session => ({
  tenant_id: "tenant-a", caller_id: caller, role, provider: "fixture", embedding_model: "fixture",
  embedding_dimension: 384, policy_version: "v", retention_days: 365,
});

const draft = { content: "Employees accrue leave.", purpose: "Store a team rule", factKey: "leave.rate", confidence: 0.8 };

describe("write validation", () => {
  test("accepts a well-formed draft", () => {
    expect(validateWrite(draft)).toBeNull();
  });

  test("rejects blank content and content over the contract limit", () => {
    expect(validateWrite({ ...draft, content: "   " })).toMatch(/plain words/);
    expect(validateWrite({ ...draft, content: "x".repeat(2001) })).toMatch(/2000/);
    expect(validateWrite({ ...draft, content: "x".repeat(2000) })).toBeNull();
  });

  test("enforces purpose length boundaries", () => {
    expect(validateWrite({ ...draft, purpose: "abcd" })).toMatch(/Purpose/);
    expect(validateWrite({ ...draft, purpose: "abcde" })).toBeNull();
    expect(validateWrite({ ...draft, purpose: "a".repeat(201) })).toMatch(/Purpose/);
  });

  test("allows an empty slot but rejects unsafe slot names", () => {
    expect(validateWrite({ ...draft, factKey: "" })).toBeNull();
    expect(validateWrite({ ...draft, factKey: "Leave Rate" })).toMatch(/Fact slot/);
    expect(validateWrite({ ...draft, factKey: "x'; drop" })).toMatch(/Fact slot/);
  });

  test("confidence must be a finite number between 0 and 1", () => {
    expect(validateWrite({ ...draft, confidence: 0 })).toBeNull();
    expect(validateWrite({ ...draft, confidence: 1 })).toBeNull();
    expect(validateWrite({ ...draft, confidence: 1.01 })).toMatch(/Confidence/);
    expect(validateWrite({ ...draft, confidence: Number.NaN })).toMatch(/Confidence/);
  });
});

describe("outcome wording", () => {
  const base: WriteResult = {
    outcome: "created", memory: memory(), contradiction: null, policy_version: "v", trace_id: "t",
  };

  test("explains each outcome without implying a stored row that does not exist", () => {
    expect(describeWrite(base)).toMatch(/Created and active/);
    expect(describeWrite({ ...base, outcome: "unchanged" })).toMatch(/No row was added/);
    expect(describeWrite({ ...base, outcome: "replayed" })).toMatch(/Nothing new was written/);
    expect(describeWrite({ ...base, contradiction: { resolution: "superseded_previous", related_memory_id: "x" } }))
      .toMatch(/superseded/);
    expect(describeWrite({ ...base, contradiction: { resolution: "held_for_review", related_memory_id: "x" } }))
      .toMatch(/held for review/);
  });
});

describe("permissions mirror the server", () => {
  test("readers cannot write; contributors and stewards can", () => {
    expect(canWrite("reader")).toBe(false);
    expect(canWrite("contributor")).toBe(true);
    expect(canWrite(undefined)).toBe(false);
  });

  test("only stewards delete team memories; owners delete their own personal memories", () => {
    expect(canDelete(session("contributor"), memory())).toBe(false);
    expect(canDelete(session("steward", "alice"), memory())).toBe(true);
    const own = memory({ scope: "personal", owner_id: "bob" });
    expect(canDelete(session("contributor", "bob"), own)).toBe(true);
    expect(canDelete(session("contributor", "erin"), own)).toBe(false);
    expect(canDelete(session("reader", "bob"), own)).toBe(false);
    expect(canDelete(null, own)).toBe(false);
  });

  test("status filters include everything for 'all' and only the matching status otherwise", () => {
    expect(matchesStatus(memory({ status: "superseded" }), "all")).toBe(true);
    expect(matchesStatus(memory({ status: "superseded" }), "active")).toBe(false);
  });
});

describe("recall presentation", () => {
  const hit = (memoryId: string, score: number): RecallHit => ({
    memory_id: memoryId, scope: "team", fact_key: null, content: "c", confidence: 0.5, score, created_at: "",
  });

  test("orders hits by score descending with a stable tie-break", () => {
    const ordered = sortHitsByScore([hit("b", 0.4), hit("a", 0.9), hit("c", 0.4)]);
    expect(ordered.map((item) => item.memory_id)).toEqual(["a", "b", "c"]);
  });

  test("score bars never go negative or above full", () => {
    expect(scoreBarPercent(-0.3)).toBe(0);
    expect(scoreBarPercent(0.5)).toBe(50);
    expect(scoreBarPercent(1.4)).toBe(100);
  });
});

describe("memory map geometry", () => {
  test("projects the [-1, 1] square inside the padded SVG area with y pointing down", () => {
    expect(toSvg(-1, 1, 640, 420, 36)).toEqual([36, 36]);
    expect(toSvg(1, -1, 640, 420, 36)).toEqual([604, 384]);
    expect(toSvg(0, 0, 640, 420, 36)).toEqual([320, 210]);
  });

  test("clamps out-of-range coordinates and staggers animation deterministically", () => {
    expect(toSvg(5, -5, 640, 420, 36)).toEqual([604, 384]);
    expect(staggerMs(0)).toBe(0);
    expect(staggerMs(3)).toBe(105);
    expect(staggerMs(1000)).toBe(1400);
  });
});
