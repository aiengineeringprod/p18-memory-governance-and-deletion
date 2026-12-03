import type { Erasure } from "./types";

/** The stages of the animated deletion flow, in the order the PRD requires. */
export const FLOW_STAGES = ["request", "scope", "hold_check", "deletion", "verification", "receipt"] as const;

/** Deletion order is derived copies first, then the source record. */
export const STORE_ORDER = ["recall_cache", "memory_summaries", "memory_vectors", "memory_records"] as const;

export type Tone = "done" | "active" | "pending" | "failed" | "blocked";

/** Index of the stage the flow is showing. -1 before any request, FLOW_STAGES.length once finished. */
export function activeStageIndex(erasure: Erasure | null): number {
  if (!erasure) return -1;
  const index = FLOW_STAGES.findIndex((stage) => {
    const phase = erasure.phases.find((item) => item.name === stage);
    return !phase || phase.status !== "done";
  });
  return index === -1 ? FLOW_STAGES.length : index;
}

export function toneFor(status: string): Tone {
  if (status === "done") return "done";
  if (status === "failed") return "failed";
  if (status === "blocked") return "blocked";
  return "pending";
}

export interface StoreRow {
  store: string;
  planned: number;
  deleted: number;
  residue: number;
  outcome: string;
  attempts: number;
}

/** One row per store with what was planned, what was deleted, what remains and how the step ended. */
export function storeRows(erasure: Erasure): StoreRow[] {
  return STORE_ORDER.map((store) => {
    const step = erasure.steps.find((item) => item.store === store);
    return {
      store,
      planned: erasure.scope.planned_by_store[store] ?? 0,
      deleted: step?.deleted ?? 0,
      residue: step?.residue_after ?? 0,
      outcome: step?.outcome ?? "not_started",
      attempts: step?.attempts ?? 0,
    };
  });
}

export type Verdict = "verified" | "incomplete" | "blocked" | "pending";

export function verdictFor(erasure: Erasure | null): Verdict {
  if (!erasure) return "pending";
  if (erasure.status === "completed") return "verified";
  if (erasure.status === "blocked") return "blocked";
  if (erasure.status === "failed") return "incomplete";
  return "pending";
}

/** Reduced-motion users get the final state immediately; everyone else sees the stages animate. */
export function animationDelayMs(stageIndex: number, reducedMotion: boolean): number {
  return reducedMotion ? 0 : stageIndex * 450;
}
