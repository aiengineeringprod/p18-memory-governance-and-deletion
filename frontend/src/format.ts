import type { AuditEvent, Erasure, MemoryRecord } from "./types";

const storeNames: Record<string, string> = {
  recall_cache: "Recall cache",
  memory_summaries: "Summaries",
  memory_vectors: "Vector index",
  memory_records: "Source records",
};

const outcomeNames: Record<string, string> = {
  deleted: "Deleted",
  already_absent: "Nothing to delete",
  retried_ok: "Retried after lost reply",
  unknown_outcome: "Unknown outcome",
  unavailable: "Store unavailable",
  not_started: "Not started",
};

const basisNames: Record<string, string> = {
  consent: "Consent",
  contract: "Contract",
  legal_obligation: "Legal obligation",
  legitimate_interest: "Legitimate interest",
};

export function storeLabel(store: string): string {
  return storeNames[store] ?? store.replaceAll("_", " ");
}

export function outcomeLabel(outcome: string): string {
  return outcomeNames[outcome] ?? outcome.replaceAll("_", " ");
}

export function basisLabel(basis: string): string {
  return basisNames[basis] ?? basis.replaceAll("_", " ");
}

export function statusLabel(status: string): string {
  return status.replaceAll("_", " ");
}

/** Short, copyable prefix of a hash. Full values stay in the receipt JSON. */
export function shortHash(hash: string | null | undefined, length = 12): string {
  return hash ? hash.slice(0, length) : "none";
}

/** Shows "N copies" with correct plural, used in footprints and scope summaries. */
export function copiesText(count: number): string {
  return count === 1 ? "1 copy" : `${count} copies`;
}

export function previewText(record: MemoryRecord, limit = 120): string {
  const collapsed = record.content.replace(/\s+/g, " ").trim();
  return collapsed.length <= limit ? collapsed : `${collapsed.slice(0, limit - 3)}...`;
}

export function receiptSentence(erasure: Erasure): string {
  const receipt = erasure.receipt;
  if (!receipt) return "No receipt yet. A receipt is issued only after verification runs.";
  if (receipt.verified) {
    return `Verified: ${receipt.residue_total} rows remain across ${Object.keys(receipt.stores).length} stores.`;
  }
  return `Not verified: ${receipt.residue_total} rows still remain. Re-run erasure after the failing store recovers.`;
}

export function auditSummary(event: AuditEvent): string {
  return `${event.event_type} by ${event.actor}, ${event.outcome}`;
}

export function errorText(failure: unknown, fallback: string): string {
  return failure instanceof Error ? failure.message : fallback;
}
