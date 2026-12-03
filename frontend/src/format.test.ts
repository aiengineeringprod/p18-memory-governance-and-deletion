import { describe, expect, test } from "vitest";
import { basisLabel, copiesText, outcomeLabel, previewText, receiptSentence, shortHash, storeLabel } from "./format";
import type { Erasure, MemoryRecord } from "./types";

const record = (content: string): MemoryRecord => ({
  id: "r1", subject_ref: "s", kind: "preference", content, consent_basis: "consent", consent_reference: "cr-1",
  purpose: "Purpose text", content_sha256: "h", created_at: "2026-12-03T00:00:00Z", untrusted_content: true,
});

describe("format helpers", () => {
  test("labels known stores, outcomes and bases and falls back for unknown values", () => {
    expect(storeLabel("memory_vectors")).toBe("Vector index");
    expect(storeLabel("new_store_name")).toBe("new store name");
    expect(outcomeLabel("retried_ok")).toBe("Retried after lost reply");
    expect(outcomeLabel("odd_value")).toBe("odd value");
    expect(basisLabel("legitimate_interest")).toBe("Legitimate interest");
  });

  test("pluralises copy counts correctly", () => {
    expect(copiesText(1)).toBe("1 copy");
    expect(copiesText(0)).toBe("0 copies");
    expect(copiesText(3)).toBe("3 copies");
  });

  test("collapses whitespace and truncates previews with an ellipsis", () => {
    expect(previewText(record("  Likes   tea \n today  "))).toBe("Likes tea today");
    const long = previewText(record("word ".repeat(60)), 20);
    expect(long.length).toBe(20);
    expect(long.endsWith("...")).toBe(true);
  });

  test("shortens hashes and reports absence", () => {
    expect(shortHash("abcdef0123456789", 6)).toBe("abcdef");
    expect(shortHash(null)).toBe("none");
  });

  test("receipt sentence states verification honestly in both directions", () => {
    const base = { id: "e", status: "completed", phases: [], steps: [], error: null, subject_ref: "s", reason: "r", scope: {} as Erasure["scope"], created_at: "", completed_at: null };
    const verified = { ...base, receipt: { receipt_id: "x", subject_ref: "s", verified: true, residue_total: 0, records_scoped: 1, stores: { memory_records: { deleted: 1, residue_after: 0 } }, receipt_hash: "h", audit_seq: 3, completed_at: "" } } as Erasure;
    expect(receiptSentence(verified)).toBe("Verified: 0 rows remain across 1 stores.");
    const failed = { ...base, status: "failed", receipt: { ...verified.receipt!, verified: false, residue_total: 2 } } as Erasure;
    expect(receiptSentence(failed)).toContain("Not verified: 2 rows still remain");
    expect(receiptSentence({ ...base, receipt: null } as Erasure)).toContain("No receipt yet");
  });
});
