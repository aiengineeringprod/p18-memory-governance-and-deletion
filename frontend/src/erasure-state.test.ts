import { describe, expect, test } from "vitest";
import { activeStageIndex, animationDelayMs, FLOW_STAGES, storeRows, toneFor, verdictFor } from "./erasure-state";
import type { Erasure, Phase } from "./types";

function erasureWith(phases: Phase[], overrides: Partial<Erasure> = {}): Erasure {
  return {
    id: "e-1", subject_ref: "s", status: "scoped", reason: "reason text", created_at: "", completed_at: null,
    scope: { record_count: 2, planned_by_store: { recall_cache: 2, memory_summaries: 2, memory_vectors: 2, memory_records: 2 }, legal_hold_active: false, legal_hold_id: null, deletion_order: [] },
    phases, steps: [], receipt: null, error: null, ...overrides,
  };
}

const done = (name: string): Phase => ({ name, status: "done", detail: "ok" });
const allDone = FLOW_STAGES.map(done);

describe("erasure flow state", () => {
  test("no request means no stage is active", () => {
    expect(activeStageIndex(null)).toBe(-1);
  });

  test("the active stage is the first stage that is not done", () => {
    expect(activeStageIndex(erasureWith([done("request"), done("scope")]))).toBe(2);
    expect(activeStageIndex(erasureWith(allDone))).toBe(FLOW_STAGES.length);
  });

  test("a failed or blocked stage stops the flow at that stage", () => {
    const failed = erasureWith([done("request"), done("scope"), done("hold_check"), { name: "deletion", status: "failed", detail: "x" }]);
    expect(activeStageIndex(failed)).toBe(3);
    expect(toneFor("blocked")).toBe("blocked");
    expect(toneFor("failed")).toBe("failed");
    expect(toneFor("pending")).toBe("pending");
  });

  test("store rows follow deletion order and join planned counts with step results", () => {
    const withSteps = erasureWith(allDone, {
      steps: [{ store: "memory_vectors", outcome: "retried_ok", attempts: 2, deleted: 2, residue_after: 0, detail: "" }],
    });
    const rows = storeRows(withSteps);
    expect(rows.map((row) => row.store)).toEqual(["recall_cache", "memory_summaries", "memory_vectors", "memory_records"]);
    const vectors = rows[2];
    expect(vectors).toMatchObject({ planned: 2, deleted: 2, residue: 0, outcome: "retried_ok", attempts: 2 });
    expect(rows[0].outcome).toBe("not_started");
  });

  test("verdict maps terminal statuses to the receipt language", () => {
    expect(verdictFor(null)).toBe("pending");
    expect(verdictFor(erasureWith(allDone, { status: "completed" }))).toBe("verified");
    expect(verdictFor(erasureWith(allDone, { status: "failed" }))).toBe("incomplete");
    expect(verdictFor(erasureWith([], { status: "blocked" }))).toBe("blocked");
  });

  test("reduced motion removes stage delays", () => {
    expect(animationDelayMs(3, true)).toBe(0);
    expect(animationDelayMs(3, false)).toBe(1350);
  });
});
