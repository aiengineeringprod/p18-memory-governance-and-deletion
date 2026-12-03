import { useEffect, useState } from "react";
import { Gavel, ScrollText, Trash2 } from "lucide-react";
import type { Api } from "./LedgerPage";
import { shortHash, statusLabel } from "./format";
import type { AuditEvent, AuditVerify, LegalHold, MemoryKind, RetentionPolicy, Session, SweepResult } from "./types";

const kinds: MemoryKind[] = ["preference", "conversation_note", "profile_fact", "document_excerpt"];

export default function GovernancePage({ api, session, onError }: {
  api: Api; session: Session; onError: (message: string) => void;
}) {
  const governance = session.role === "governance";
  const [policies, setPolicies] = useState<RetentionPolicy[]>([]);
  const [holds, setHolds] = useState<LegalHold[]>([]);
  const [kind, setKind] = useState<MemoryKind>("conversation_note");
  const [days, setDays] = useState(30);
  const [subject, setSubject] = useState("subject-0042");
  const [reason, setReason] = useState("Litigation hold for matter 7");
  const [sweep, setSweep] = useState<SweepResult | null>(null);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [verify, setVerify] = useState<AuditVerify | null>(null);

  const load = async () => {
    try {
      setPolicies(await api<RetentionPolicy[]>("/api/v1/retention-policies"));
      setHolds(await api<LegalHold[]>("/api/v1/legal-holds"));
      if (governance) {
        setEvents(await api<AuditEvent[]>("/api/v1/audit/events"));
      }
    } catch (failure) {
      onError(failure instanceof Error ? failure.message : "Loading governance state failed");
    }
  };

  useEffect(() => { void load(); }, [session.role]);

  const run = async (action: () => Promise<void>) => {
    try {
      await action();
      await load();
    } catch (failure) {
      onError(failure instanceof Error ? failure.message : "Governance action failed");
    }
  };

  return <section className="fade-in">
    <div className="page-title"><div><span className="eyebrow">PROJECT 18 / GOVERNANCE</span><h1>Retention, Holds and Audit</h1>
      <p>Versioned retention per memory kind, legal holds that outrank deletion, and a hash-chained log that shows every decision.</p></div>
      <span className="chapter-tag"><Gavel size={14} /> Governance role</span></div>
    {!governance && <div className="notice">Retention changes, holds, sweeps and the audit chain need a governance credential. Your engineer credential can read policies and holds.</div>}
    <div className="lab-grid">
      <article className="card configuration">
        <div className="card-heading"><div><span className="eyebrow">01 / RETENTION</span><h2>Policy by kind</h2></div></div>
        <table className="taxonomy"><thead><tr><th>Kind</th><th>Max age</th><th>Version</th></tr></thead><tbody>
          {policies.map((policy) => <tr key={policy.kind}><td><code>{policy.kind}</code></td><td>{policy.max_age_days} days</td><td>v{policy.version}</td></tr>)}
        </tbody></table>
        <div className="form-grid">
          <label>Kind<select aria-label="Policy kind" value={kind} onChange={(event) => setKind(event.target.value as MemoryKind)}>
            {kinds.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
          <label>Max age (days)<input aria-label="Max age in days" type="number" min={1} max={3650} value={days} onChange={(event) => setDays(Number(event.target.value))} /></label>
        </div>
        <button className="secondary" disabled={!governance} onClick={() => { void run(async () => {
          await api("/api/v1/retention-policies", { method: "POST", body: JSON.stringify({ kind, max_age_days: days }) });
        }); }}>Save new policy version</button>
        <button className="primary" disabled={!governance} onClick={() => { void run(async () => {
          setSweep(await api<SweepResult>("/api/v1/retention/sweep", { method: "POST" }));
        }); }}><Trash2 size={13} /> Run retention sweep</button>
        {sweep && <div className="receipt-card verdict-verified" role="status">
          <strong>Sweep: {sweep.expired} expired, {sweep.deleted} deleted, {sweep.skipped_held_subjects} held and skipped.</strong>
          <p>Residue after sweep: {sweep.residue_after}. Policy versions: {Object.entries(sweep.policy_versions).map(([k, v]) => `${k} v${v}`).join(", ")}.</p>
        </div>}
      </article>

      <article className="card evidence-panel">
        <div className="card-heading"><div><span className="eyebrow">02 / LEGAL HOLDS</span><h2>Holds in this tenant</h2></div></div>
        <div className="form-grid">
          <label>Subject ID<input aria-label="Hold subject" value={subject} onChange={(event) => setSubject(event.target.value)} /></label>
          <label>Reason<input aria-label="Hold reason" value={reason} minLength={5} maxLength={200} onChange={(event) => setReason(event.target.value)} /></label>
        </div>
        <button className="primary" disabled={!governance || reason.length < 5} onClick={() => { void run(async () => {
          await api("/api/v1/legal-holds", { method: "POST", body: JSON.stringify({ subject_id: subject, reason }) });
        }); }}>Place hold</button>
        {holds.length === 0 ? <p className="muted small">No holds yet.</p> : <table className="taxonomy"><thead><tr><th>Subject</th><th>Reason</th><th>State</th><th /></tr></thead><tbody>
          {holds.map((hold) => <tr key={hold.id}><td><code>{shortHash(hold.subject_ref, 10)}</code></td><td>{hold.reason}</td>
            <td>{hold.released_at ? "released" : "active"}</td>
            <td>{!hold.released_at && <button className="text-button" disabled={!governance} onClick={() => { void run(async () => {
              await api(`/api/v1/legal-holds/${hold.id}/release`, { method: "POST" });
            }); }}>Release</button>}</td></tr>)}
        </tbody></table>}
      </article>
    </div>

    <div className="section-subheading"><div><span className="eyebrow">03 / TAMPER EVIDENCE</span><h2>Audit chain</h2></div>
      <button className="secondary" disabled={!governance} onClick={() => { void run(async () => {
        setVerify(await api<AuditVerify>("/api/v1/audit/verify"));
      }); }}><ScrollText size={14} /> Verify chain</button></div>
    {verify && <div className={`receipt-card ${verify.valid ? "verdict-verified" : "verdict-incomplete"}`} role="status">
      <strong>{verify.valid ? "Chain valid" : `Chain broken at sequence ${verify.first_broken_seq}`}</strong>
      <p>{verify.events_checked} events checked. Head {shortHash(verify.head_hash, 16)}.</p>
    </div>}
    <article className="card history-table">
      {!governance ? <p className="muted small">Audit events are visible to governance credentials.</p> :
        <table><thead><tr><th>Seq</th><th>Event</th><th>Outcome</th><th>Policy</th><th>Hash</th></tr></thead><tbody>
          {events.map((event) => <tr key={event.tenant_seq}><td>{event.tenant_seq}</td><td>{statusLabel(event.event_type)}<small>{event.actor}</small></td>
            <td>{event.outcome}</td><td><code>{event.policy_version}</code></td><td><code>{shortHash(event.event_hash, 12)}</code></td></tr>)}
        </tbody></table>}
    </article>
  </section>;
}
