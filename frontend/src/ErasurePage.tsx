import { useEffect, useState } from "react";
import { Play, Trash2 } from "lucide-react";
import type { Api } from "./LedgerPage";
import ErasureFlow from "./ErasureFlow";
import { shortHash, statusLabel } from "./format";
import type { Erasure, FaultScenario, Session } from "./types";

const faults: FaultScenario[] = ["none", "vector_timeout_once", "cache_unavailable"];
const faultCopy: Record<FaultScenario, string> = {
  none: "No injected fault. The cascade should complete and verify.",
  vector_timeout_once: "The first vector delete commits, then its reply is lost. The retry confirms the state.",
  cache_unavailable: "The recall cache refuses deletes. Verification finds residue and the request fails.",
};

export default function ErasurePage({ api, session, onError }: {
  api: Api; session: Session; onError: (message: string) => void;
}) {
  const governance = session.role === "governance";
  const [subject, setSubject] = useState("subject-0042");
  const [reason, setReason] = useState("Data subject erasure request DSR-2026-0042");
  const [fault, setFault] = useState<FaultScenario>("none");
  const [items, setItems] = useState<Erasure[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [busy, setBusy] = useState(false);

  const refresh = async () => {
    try {
      setItems(await api<Erasure[]>("/api/v1/erasure-requests"));
    } catch (failure) {
      onError(failure instanceof Error ? failure.message : "Loading requests failed");
    }
  };

  useEffect(() => { void refresh(); }, [session.role]);

  const selected = items.find((item) => item.id === selectedId) ?? items[0] ?? null;

  const open = async () => {
    setBusy(true);
    try {
      const created = await api<Erasure>("/api/v1/erasure-requests", {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ subject_id: subject, reason }),
      });
      setSelectedId(created.id);
      await refresh();
    } catch (failure) {
      onError(failure instanceof Error ? failure.message : "Opening the request failed");
    } finally {
      setBusy(false);
    }
  };

  const execute = async () => {
    if (!selected) return;
    setBusy(true);
    try {
      const done = await api<Erasure>(`/api/v1/erasure-requests/${selected.id}/execute`, {
        method: "POST",
        body: JSON.stringify({ fault_scenario: fault }),
      });
      setItems((previous) => previous.map((item) => (item.id === done.id ? done : item)));
      setSelectedId(done.id);
    } catch (failure) {
      onError(failure instanceof Error ? failure.message : "Execution failed");
    } finally {
      setBusy(false);
    }
  };

  return <section className="fade-in">
    <div className="page-title"><div><span className="eyebrow">PROJECT 18 / RIGHT TO ERASURE</span><h1>Erasure Flow</h1>
      <p>Open a request, watch scope resolve, watch each store delete, then read the receipt. Completion is decided by residue counted in every store.</p></div>
      <span className="chapter-tag"><Trash2 size={14} /> Chapter 13</span></div>
    {!governance && <div className="notice">Opening, executing and releasing erasure needs a governance credential. You can view requests.</div>}
    <div className="lab-grid">
      <article className="card configuration">
        <div className="card-heading"><div><span className="eyebrow">01 / REQUEST</span><h2>Open an erasure request</h2></div></div>
        <label className="purpose-label">Subject ID<input aria-label="Erasure subject" value={subject} onChange={(event) => setSubject(event.target.value)} /></label>
        <label className="purpose-label">Reason<input aria-label="Erasure reason" value={reason} minLength={5} maxLength={200} onChange={(event) => setReason(event.target.value)} /></label>
        <button className="primary" disabled={!governance || busy || reason.length < 5} onClick={() => { void open(); }}>
          Open request and resolve scope</button>
        <h3 className="panel-subheading">Fault scenario for the next run</h3>
        <label>Scenario<select aria-label="Fault scenario" value={fault} onChange={(event) => setFault(event.target.value as FaultScenario)}>
          {faults.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
        <p className="muted small">{faultCopy[fault]} Injection is honoured only when the deployment enables it.</p>
        <button className="secondary" disabled={!governance || busy || !selected || selected.status === "completed"}
          onClick={() => { void execute(); }}><Play size={13} /> Run cascade deletion</button>
        <h3 className="panel-subheading">Requests</h3>
        {items.length === 0 ? <p className="muted small">No erasure requests yet.</p> :
          <ul className="record-list">{items.map((item) => <li key={item.id}>
            <button className={`text-button ${selected?.id === item.id ? "selected" : ""}`} onClick={() => setSelectedId(item.id)}>
              {shortHash(item.id, 8)}</button> <span className={`status status-${item.status}`}><span />{statusLabel(item.status)}</span>
            <small>Subject {shortHash(item.subject_ref, 10)} / {item.scope.record_count} record(s)</small></li>)}</ul>}
      </article>
      <ErasureFlow erasure={selected} />
    </div>
  </section>;
}
