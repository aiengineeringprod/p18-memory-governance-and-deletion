export type Role = "engineer" | "governance";
export type MemoryKind = "preference" | "conversation_note" | "profile_fact" | "document_excerpt";
export type ConsentBasis = "consent" | "contract" | "legal_obligation" | "legitimate_interest";
export type FaultScenario = "none" | "vector_timeout_once" | "cache_unavailable";
export type ErasureStatus = "scoped" | "executing" | "blocked" | "failed" | "completed";

export interface Session {
  tenant_id: string;
  caller_id: string;
  role: Role;
}

export interface MemoryRecord {
  id: string;
  subject_ref: string;
  kind: string;
  content: string;
  consent_basis: string;
  consent_reference: string;
  purpose: string;
  content_sha256: string;
  created_at: string;
  untrusted_content: boolean;
}

export interface SearchHit {
  record: MemoryRecord;
  distance: number;
}

export interface Footprint {
  subject_ref: string;
  stores: Record<string, number>;
  active_legal_hold: boolean;
}

export interface RetentionPolicy {
  kind: string;
  max_age_days: number;
  version: number;
  updated_at: string;
}

export interface SweepResult {
  evaluated: number;
  expired: number;
  deleted: number;
  skipped_held_subjects: number;
  residue_after: number;
  policy_versions: Record<string, number>;
  audit_seq: number | null;
}

export interface LegalHold {
  id: string;
  subject_ref: string;
  reason: string;
  placed_by: string;
  placed_at: string;
  released_at: string | null;
}

export interface Phase {
  name: string;
  status: string;
  detail: string;
}

export interface StoreStep {
  store: string;
  outcome: string;
  attempts: number;
  deleted: number;
  residue_after: number;
  detail: string;
}

export interface Receipt {
  receipt_id: string;
  subject_ref: string;
  verified: boolean;
  residue_total: number;
  records_scoped: number;
  stores: Record<string, { deleted: number; residue_after: number }>;
  receipt_hash: string;
  audit_seq: number | null;
  completed_at: string;
}

export interface ErasureScope {
  record_count: number;
  planned_by_store: Record<string, number>;
  legal_hold_active: boolean;
  legal_hold_id: string | null;
  deletion_order: string[];
}

export interface Erasure {
  id: string;
  subject_ref: string;
  status: ErasureStatus;
  reason: string;
  scope: ErasureScope;
  phases: Phase[];
  steps: StoreStep[];
  receipt: Receipt | null;
  error: { code: string; message: string; category?: string | null } | null;
  created_at: string;
  completed_at: string | null;
}

export interface AuditEvent {
  tenant_seq: number;
  event_type: string;
  actor: string;
  resource: string;
  outcome: string;
  policy_version: string;
  occurred_at: string;
  payload: Record<string, unknown>;
  prev_hash: string;
  event_hash: string;
}

export interface AuditVerify {
  tenant_id: string;
  events_checked: number;
  valid: boolean;
  first_broken_seq: number | null;
  head_hash: string;
}

export interface ApiOperation {
  path: string;
  method: string;
  summary: string;
}

export interface TaxonomyEntry {
  category: string;
  retryable: boolean;
  http_status: number;
  meaning: string;
}
