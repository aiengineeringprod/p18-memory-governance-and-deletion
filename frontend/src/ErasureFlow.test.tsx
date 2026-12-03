// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, expect, test } from "vitest";
import ErasureFlow from "./ErasureFlow";
import type { Erasure } from "./types";

afterEach(cleanup);

// Reduced motion shows the final stage at once, so the assertions see the finished state.
beforeAll(() => {
  window.matchMedia = (query: string) => ({
    matches: true, media: query, onchange: null, addListener: () => undefined, removeListener: () => undefined,
    addEventListener: () => undefined, removeEventListener: () => undefined, dispatchEvent: () => false,
  }) as unknown as MediaQueryList;
});

const completed: Erasure = {
  id: "e-9", subject_ref: "abcdef1234567890", status: "completed", reason: "Erasure drill", created_at: "", completed_at: "",
  scope: { record_count: 1, planned_by_store: { recall_cache: 1, memory_summaries: 1, memory_vectors: 1, memory_records: 1 }, legal_hold_active: false, legal_hold_id: null, deletion_order: [] },
  phases: ["request", "scope", "hold_check", "deletion", "verification", "receipt"].map((name) => ({ name, status: "done", detail: `${name} done` })),
  steps: [{ store: "memory_vectors", outcome: "retried_ok", attempts: 2, deleted: 1, residue_after: 0, detail: "" }],
  receipt: { receipt_id: "r-1234567890", subject_ref: "abcdef", verified: true, residue_total: 0, records_scoped: 1,
    stores: { memory_records: { deleted: 1, residue_after: 0 } }, receipt_hash: "1f2e3d4c5b6a7980aabbccdd", audit_seq: 7, completed_at: "" },
  error: null,
};

test("shows an empty state before any request is selected", () => {
  render(<ErasureFlow erasure={null} />);
  expect(screen.getByText("No erasure request selected")).toBeTruthy();
});

test("renders the receipt verdict, the hash prefix and the audit sequence for a completed erasure", () => {
  render(<ErasureFlow erasure={completed} />);
  const receipt = screen.getByTestId("receipt");
  expect(receipt.textContent).toContain("Verified");
  expect(receipt.textContent).toContain("1f2e3d4c5b6a");
  expect(receipt.textContent).toContain("7");
  expect(screen.getByRole("table", { name: "Deletion per store" }).textContent).toContain("Retried after lost reply");
});

test("a blocked erasure shows the policy code and never a verified receipt", () => {
  const blocked: Erasure = { ...completed, status: "blocked", receipt: null,
    error: { code: "LEGAL_HOLD_ACTIVE", message: "An active legal hold blocks erasure for this subject" } };
  render(<ErasureFlow erasure={blocked} />);
  expect(screen.getByRole("status").textContent).toContain("LEGAL_HOLD_ACTIVE");
  expect(screen.getByTestId("receipt").textContent).toContain("Blocked");
});
