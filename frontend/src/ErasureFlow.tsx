import { useEffect, useState } from "react";
import { Check, CircleAlert, FileCheck2, Layers, ShieldCheck, Trash2 } from "lucide-react";
import { activeStageIndex, FLOW_STAGES, storeRows, toneFor, verdictFor } from "./erasure-state";
import { outcomeLabel, receiptSentence, shortHash, storeLabel } from "./format";
import type { Erasure } from "./types";

const stageMeta = [
  { label: "Request", icon: FileCheck2 },
  { label: "Scope", icon: Layers },
  { label: "Hold check", icon: ShieldCheck },
  { label: "Deletion", icon: Trash2 },
  { label: "Verification", icon: Check },
  { label: "Receipt", icon: FileCheck2 },
];

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/**
 * Animated deletion flow: request -> scope resolution -> deletion across stores -> verification receipt.
 * Stages reveal one by one from the real API state. Reduced-motion users see the final state at once.
 */
export default function ErasureFlow({ erasure }: { erasure: Erasure | null }) {
  const target = activeStageIndex(erasure);
  const [shown, setShown] = useState(target);

  useEffect(() => {
    if (prefersReducedMotion() || target <= 0) {
      setShown(target);
      return undefined;
    }
    setShown(0);
    let step = 0;
    const timer = window.setInterval(() => {
      step += 1;
      setShown(Math.min(step, target));
      if (step >= target) window.clearInterval(timer);
    }, 450);
    return () => window.clearInterval(timer);
  }, [erasure?.id, erasure?.status, target]);

  if (!erasure) {
    return <article className="card erasure-flow empty-flow">
      <Trash2 size={36} strokeWidth={1.2} /><h3>No erasure request selected</h3>
      <p>Open a request for a subject. The flow shows scope, deletion across each store, and the verification receipt.</p>
    </article>;
  }

  const rows = storeRows(erasure);
  const verdict = verdictFor(erasure);
  return <article className="card erasure-flow" aria-label="Erasure flow">
    <ol className="flow-stages" aria-label="Erasure stages">
      {stageMeta.map((meta, index) => {
        const phase = erasure.phases.find((item) => item.name === FLOW_STAGES[index]);
        const tone = phase ? toneFor(phase.status) : "pending";
        const revealed = index <= shown;
        const state = !revealed ? "pending" : index === shown && shown < target ? "active" : tone;
        const Icon = meta.icon;
        return <li key={meta.label} className={`flow-stage ${state}`} data-stage={FLOW_STAGES[index]}>
          <span className="stage-dot"><Icon size={15} /></span>
          <strong>{meta.label}</strong>
          <small>{revealed && phase ? phase.detail : "Waiting"}</small>
        </li>;
      })}
    </ol>

    <h3 className="panel-subheading">Deletion across stores</h3>
    <div className="store-table" role="table" aria-label="Deletion per store">
      <div className="store-row store-head" role="row">
        <span role="columnheader">Store</span><span role="columnheader">Planned</span>
        <span role="columnheader">Deleted</span><span role="columnheader">Residue</span><span role="columnheader">Outcome</span>
      </div>
      {rows.map((row, index) => {
        const visible = shown >= 3;
        return <div className={`store-row ${visible ? "revealed" : ""}`} role="row" key={row.store}
          style={{ animationDelay: `${index * 140}ms` }} data-store={row.store}>
          <span role="cell"><strong>{storeLabel(row.store)}</strong></span>
          <span role="cell">{row.planned}</span>
          <span role="cell">{visible ? row.deleted : "-"}</span>
          <span role="cell" className={visible && row.residue > 0 ? "residue-bad" : ""}>{visible ? row.residue : "-"}</span>
          <span role="cell"><small>{visible ? outcomeLabel(row.outcome) : "Waiting"}</small>
            {visible && row.attempts > 1 && <small>{row.attempts} attempts</small>}</span>
        </div>;
      })}
    </div>

    {erasure.error && <div className="error-card" role="status">
      <CircleAlert size={18} /><div><strong>{erasure.error.code}</strong><p>{erasure.error.message}</p></div>
    </div>}

    <div className={`receipt-card verdict-${verdict}`} data-testid="receipt">
      <div className="receipt-title"><FileCheck2 size={18} /><strong>Verification receipt</strong>
        <span className="tag">{verdict === "verified" ? "Verified" : verdict === "blocked" ? "Blocked" : verdict === "incomplete" ? "Not verified" : "Pending"}</span></div>
      <p>{shown >= 5 ? receiptSentence(erasure) : "Verification has not run yet."}</p>
      {erasure.receipt && shown >= 5 && <dl className="receipt-facts">
        <div><dt>Receipt</dt><dd>{shortHash(erasure.receipt.receipt_id, 8)}</dd></div>
        <div><dt>Hash</dt><dd>{shortHash(erasure.receipt.receipt_hash, 16)}</dd></div>
        <div><dt>Audit sequence</dt><dd>{erasure.receipt.audit_seq ?? "none"}</dd></div>
        <div><dt>Residue</dt><dd>{erasure.receipt.residue_total}</dd></div>
      </dl>}
    </div>
  </article>;
}
