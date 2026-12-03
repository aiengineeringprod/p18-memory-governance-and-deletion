import { ArrowRight, BookOpen, CheckCircle2, Code2, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";

export const sourceModules = [
  "contracts", "db", "service", "erasure_service", "audit_chain", "retention", "legal_hold", "consent", "faults",
  "erasure_scope", "erasure_cascade", "verification", "store_base", "records", "vectors", "summaries", "cache",
  "embeddings_fixture", "main",
] as const;

const moduleCaptions: Record<string, string> = {
  contracts: "Versioned Pydantic contracts. Extra fields are forbidden, so tenant identity cannot come from the body.",
  db: "ORM models for every memory store, the audit chain and governance tables, with subjects held only as references.",
  service: "Consented writes, recall, retention policies, legal holds and the retention sweep, all tenant-bound.",
  erasure_service: "The erasure state machine: request, scope, hold check, cascade, verification and receipt.",
  audit_chain: "A per-tenant SHA-256 hash chain. Verification recomputes every link and reports the first break.",
  retention: "Versioned maximum ages per memory kind and the inclusive expiry boundary.",
  legal_hold: "Active holds per subject. Placing a second hold is refused; releasing one deletes nothing.",
  consent: "The consent gate: each lawful basis needs a reference with its own prefix.",
  faults: "Deny-by-default fault plans that let the lab show a lost reply and an unavailable store.",
  erasure_scope: "Finds every record and derived copy of one subject across all four stores before deletion.",
  erasure_cascade: "Deletes store by store with a deadline, bounded retries and an explicit unknown-outcome state.",
  verification: "Counts residue after deletion. The receipt hash covers those counts.",
  store_base: "The store contract and the tenant-bound scope predicate shared by every adapter.",
  records: "Adapter for the source of truth: consented records with idempotent inserts.",
  vectors: "Adapter for pgvector embeddings. Derived data, erased with its record.",
  summaries: "Adapter for preview copies. A summary is personal data too.",
  cache: "Adapter for the recall cache, the copy most often forgotten.",
  embeddings_fixture: "Deterministic offline embeddings. Useful for tests, not a semantic model.",
  main: "FastAPI routes, authentication, the governance role check and the allowlisted source endpoint.",
};

export function Architecture() {
  const nodes = [
    ["01", "Authenticate", "Key sets tenant and role"],
    ["02", "Consent gate", "Basis and reference checked"],
    ["03", "Stores", "Four copies, one tenant"],
    ["04", "Hold check", "Blocks erasure and sweeps"],
    ["05", "Receipt", "Residue counted and hashed"],
  ];
  return <div className="architecture" aria-label="Memory passes a consent gate, lands in four stores, is checked for holds, then receipted">
    {nodes.map(([number, title, caption], index) => <div className="arch-pair" key={number}>
      <div className={`arch-node node-${index % 4}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
      {index < nodes.length - 1 && <ArrowRight className="flow-arrow" size={18} />}
    </div>)}
  </div>;
}

export function CascadeFigure() {
  const stores = ["Recall cache", "Summaries", "Vector index", "Source records"];
  return <figure className="retry-flow card" aria-label="Cascade deletion order">
    <svg viewBox="0 0 760 170" role="img" aria-labelledby="cascade-title">
      <title id="cascade-title">Derived copies are deleted before the source record, then residue is counted in every store</title>
      <path className="flow-track" d="M70 85 H690" />
      <path className="flow-pulse" d="M70 85 H690" />
      {stores.map((label, index) => {
        const x = 70 + index * 207;
        return <g key={label}>
          <rect x={x - 62} y={62} width={124} height={46} rx={10} className={index === 3 ? "node-back" : "node-step"} />
          <text x={x} y={90} textAnchor="middle" className="svg-label">{label}</text>
        </g>;
      })}
      <path className="flow-return" d="M690 118 C690 160 70 160 70 118" />
      <text x={380} y={156} textAnchor="middle" className="svg-caption">residue is counted after the last step: a step result alone never proves erasure</text>
    </svg>
    <figcaption>Copies go first so nothing outlives its source. Verification then counts what is still there.</figcaption>
  </figure>;
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P18</span>
      <h1>{page}</h1><p>Govern what is kept, prove what is removed, and keep the record of both.</p></div>
    {page === "About this Project" && <>
      <article className="hero knowledge-hero"><div><span className="pill">MEMORY GOVERNANCE</span>
        <h2>Keep only what<br />you may keep.<br />Prove what is gone.</h2>
        <p>Store consented memory, apply retention and legal holds, erase a subject across every copy, and check the result with a receipt and a hash-chained audit log.</p></div>
        <ShieldCheck size={100} strokeWidth={1} /></article>
      <Architecture />
      <CascadeFigure />
      <div className="knowledge-grid">
        <article className="card"><BookOpen className="teal" /><h2>Erasure reaches copies</h2>
          <p>A summary, a vector or a cache entry is personal data when it came from a person. The erasure scope lists every copy before deletion starts.</p></article>
        <article className="card"><ShieldCheck className="teal" /><h2>Holds beat deletion</h2>
          <p>An active legal hold blocks erasure and retention for that subject. The request is recorded as blocked, and nothing is deleted.</p></article>
        <article className="card"><Layers className="teal" /><h2>Verification, not hope</h2>
          <p>A lost delete reply is an unknown outcome. The cascade retries an idempotent delete, and verification counts residue before a receipt is issued.</p></article>
        <article className="card"><CheckCircle2 className="teal" /><h2>Evidence you can check</h2>
          <p>Each audit event is chained to the one before it. Editing or removing an event breaks verification at that sequence number.</p></article>
      </div></>}
    {page === "Term Glossary" && <div className="glossary-grid">{glossary.map(([term, definition], index) =>
      <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
        <h2>{term}</h2><p>{definition}</p></article>)}</div>}
    {page === "Tools & Frameworks" && <div className="tools-grid">{tools.map(([name, description, tag]) =>
      <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" />
        <h2>{name}</h2><p>{description}</p></article>)}</div>}
    {page === "Code Explained" && <>
      <div className="card code-intro"><Code2 className="teal" /><div><h2>Read the code that is actually running</h2>
        <p>These are allowlisted backend modules, read from the API. Configuration, keys and environment files are never exposed.</p></div></div>
      <div className="tabs">{sourceModules.map((name) =>
        <button key={name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}.py</button>)}</div>
      <div className="code-caption">{moduleCaptions[module]}</div>
      <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
    </>}
  </section>;
}
