import { useState } from "react";
import type { FormEvent } from "react";
import { Database, Search, ShieldCheck } from "lucide-react";
import { basisLabel, copiesText, previewText, storeLabel } from "./format";
import type { ConsentBasis, Footprint, MemoryKind, MemoryRecord, SearchHit, Session } from "./types";

export type Api = <T,>(path: string, init?: RequestInit) => Promise<T>;

const kinds: MemoryKind[] = ["preference", "conversation_note", "profile_fact", "document_excerpt"];
const bases: ConsentBasis[] = ["consent", "contract", "legal_obligation", "legitimate_interest"];
const referencePrefix: Record<ConsentBasis, string> = {
  consent: "cr-", contract: "ct-", legal_obligation: "lo-", legitimate_interest: "lia-",
};

export default function LedgerPage({ api, session, onError }: {
  api: Api; session: Session; onError: (message: string) => void;
}) {
  const [subject, setSubject] = useState("subject-0042");
  const [kind, setKind] = useState<MemoryKind>("preference");
  const [content, setContent] = useState("Prefers a weekly summary by email, not by text message.");
  const [basis, setBasis] = useState<ConsentBasis>("consent");
  const [reference, setReference] = useState("cr-2026-0042");
  const [purpose, setPurpose] = useState("Personalise the weekly digest");
  const [busy, setBusy] = useState(false);
  const [lastWrite, setLastWrite] = useState<MemoryRecord | null>(null);
  const [records, setRecords] = useState<MemoryRecord[]>([]);
  const [footprint, setFootprint] = useState<Footprint | null>(null);
  const [query, setQuery] = useState("weekly summary email");
  const [hits, setHits] = useState<SearchHit[]>([]);
  const isEngineer = session.role === "engineer";

  const write = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      const record = await api<MemoryRecord>("/api/v1/memories", {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ subject_id: subject, kind, content, consent_basis: basis, consent_reference: reference, purpose }),
      });
      setLastWrite(record);
      await refresh(subject);
    } catch (failure) {
      onError(failure instanceof Error ? failure.message : "Write failed");
    } finally {
      setBusy(false);
    }
  };

  const refresh = async (target: string) => {
    const [list, footprintResult] = await Promise.all([
      api<MemoryRecord[]>(`/api/v1/memories?subject_id=${encodeURIComponent(target)}`),
      api<Footprint>(`/api/v1/subjects/${encodeURIComponent(target)}/footprint`),
    ]);
    setRecords(list);
    setFootprint(footprintResult);
  };

  const runSearch = async (event: FormEvent) => {
    event.preventDefault();
    try {
      const result = await api<{ hits: SearchHit[] }>("/api/v1/memories/search", {
        method: "POST",
        body: JSON.stringify({ query, top_k: 5, subject_id: subject || undefined }),
      });
      setHits(result.hits);
    } catch (failure) {
      onError(failure instanceof Error ? failure.message : "Search failed");
    }
  };

  return <section className="fade-in">
    <div className="page-title"><div><span className="eyebrow">PROJECT 18 / CONSENTED MEMORY</span><h1>Memory Ledger</h1>
      <p>Store a memory only with a lawful basis. Every write lands in four stores at once: the source record, its vector, its summary and its recall cache.</p></div>
      <span className="chapter-tag"><Database size={14} /> Chapter 13</span></div>
    <div className="lab-grid">
      <article className="card configuration">
        <div className="card-heading"><div><span className="eyebrow">01 / CONSENTED WRITE</span><h2>Store one memory</h2></div><ShieldCheck size={20} className="teal" /></div>
        <div className="form-grid">
          <label>Subject ID<input aria-label="Subject ID" value={subject} onChange={(event) => setSubject(event.target.value)} /></label>
          <label>Kind<select aria-label="Kind" value={kind} onChange={(event) => setKind(event.target.value as MemoryKind)}>
            {kinds.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
          <label>Consent basis<select aria-label="Consent basis" value={basis} onChange={(event) => {
            const next = event.target.value as ConsentBasis;
            setBasis(next); setReference(`${referencePrefix[next]}2026-0042`);
          }}>{bases.map((item) => <option key={item} value={item}>{basisLabel(item)}</option>)}</select></label>
          <label>Consent reference<input aria-label="Consent reference" value={reference} onChange={(event) => setReference(event.target.value)} /></label>
        </div>
        <label className="purpose-label">Content (untrusted text, stored as data)<textarea aria-label="Content" rows={3} maxLength={2000} value={content} onChange={(event) => setContent(event.target.value)} /></label>
        <label className="purpose-label">Purpose<input aria-label="Purpose" value={purpose} minLength={5} maxLength={200} onChange={(event) => setPurpose(event.target.value)} /></label>
        <p className="muted small">The reference prefix must match the basis: {referencePrefix[basis]}. A mismatch is refused with CONSENT_REFERENCE_INVALID.</p>
        <button className="primary" disabled={busy || !subject || content.length < 1} onClick={(event) => { void write(event); }}>
          {busy ? "Writing..." : "Store with consent"}</button>
        {lastWrite && <p className="notice">Stored record {lastWrite.id.slice(0, 8)} for subject reference {lastWrite.subject_ref.slice(0, 10)}.</p>}
      </article>

      <article className="card evidence-panel">
        <div className="card-heading"><div><span className="eyebrow">02 / FOOTPRINT</span><h2>Copies for this subject</h2></div></div>
        <button className="secondary" disabled={!subject} onClick={() => { void refresh(subject).catch((failure: unknown) => onError(failure instanceof Error ? failure.message : "Lookup failed")); }}>
          Look up subject</button>
        {footprint && <>
          <div className="mini-metrics">{Object.entries(footprint.stores).map(([store, count]) =>
            <div key={store}><strong>{count}</strong><span>{storeLabel(store)}</span></div>)}</div>
          <p className="muted small">{copiesText(footprint.stores.memory_records ?? 0)} of source records. {footprint.active_legal_hold ? "An active legal hold applies." : "No active legal hold."}</p>
          <small>Subject reference {footprint.subject_ref.slice(0, 16)}</small>
        </>}
        {records.length > 0 && <ul className="record-list">{records.map((record) =>
          <li key={record.id}><strong>{record.kind}</strong> <span className="chip">{basisLabel(record.consent_basis)}</span>
            <p>{previewText(record)}</p><small>{new Date(record.created_at).toLocaleString()}</small></li>)}</ul>}
      </article>
    </div>

    <div className="section-subheading"><div><span className="eyebrow">RECALL / TENANT-BOUND</span><h2>Semantic recall</h2></div></div>
    <article className="card">
      <form className="search-row" onSubmit={(event) => { void runSearch(event); }}>
        <label>Query<input aria-label="Recall query" value={query} onChange={(event) => setQuery(event.target.value)} maxLength={500} /></label>
        <button className="secondary" disabled={!query.trim()}><Search size={14} /> Recall</button>
      </form>
      {hits.length === 0 ? <p className="muted small">No recall results yet. Results are limited to this tenant.</p> :
        <ol className="evidence-list">{hits.map((hit) => <li key={hit.record.id}><span className="step-check">{hit.distance.toFixed(3)}</span>
          <div>{previewText(hit.record, 160)} <small>Untrusted content, shown as data.</small></div></li>)}</ol>}
      {isEngineer && <p className="muted small">Engineer credential: recall and writes are allowed. Governance actions are not.</p>}
    </article>
  </section>;
}
