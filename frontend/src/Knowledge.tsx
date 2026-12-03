import { ArrowRight, BookOpen, CheckCircle2, Code2, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";

export const CODE_TABS: [string, string][] = [
  ["service", "Orchestration: policy, deadlines, budget, errors"],
  ["policy", "Policy gate: roles, scope pairs, redaction, instruction screen"],
  ["write", "Store operation: idempotent write and contradictions"],
  ["recall", "Store operation: scoped vector recall"],
  ["embedding", "Embedding adapters and bounded retries"],
  ["mapping", "Deterministic PCA projection for the memory map"],
  ["schema", "Tables, uniqueness rules and the HNSW index"],
  ["api", "HTTP routes, auth and error envelope"],
];

/** Inline SVG: the write path, from identity to one transaction. The dot travels the path. */
export function WriteFlowInfographic() {
  const stages = ["Identity", "Policy gate", "Redact", "Embed", "One transaction"];
  const captions = ["key sets tenant", "role + screen", "hash after", "deadline", "row + key + audit"];
  return <figure className="infographic" aria-label="Write path: identity, policy gate, redact, embed, one transaction">
    <svg viewBox="0 0 900 180" role="img" aria-labelledby="write-flow-title">
      <title id="write-flow-title">Write path with one transaction at the end</title>
      {stages.map((label, index) => {
        const x = 10 + index * 178;
        return <g key={label} className="infographic-node" style={{ animationDelay: `${index * 0.12}s` }}>
          <rect x={x} y={50} width={150} height={64} rx={12} />
          <text x={x + 75} y={80} textAnchor="middle">{label}</text>
          <text x={x + 75} y={100} textAnchor="middle" className="infographic-caption">{captions[index]}</text>
          {index < stages.length - 1 && <line x1={x + 150} y1={82} x2={x + 178} y2={82} className="infographic-link" />}
        </g>;
      })}
      <circle r={6} className="infographic-dot"><animateMotion dur="5s" repeatCount="indefinite" path="M 85 82 L 813 82" /></circle>
      <text x={450} y={150} textAnchor="middle" className="infographic-caption">
        A refused write is audited and returns before any embedding. A lost COMMIT answer is UNKNOWN_OUTCOME, not a silent success.
      </text>
    </svg>
  </figure>;
}

/** Inline SVG: scope first, then ranking. Rows outside the filter never enter the ordering. */
export function RecallInfographic() {
  return <figure className="infographic" aria-label="Recall: scope filter, then cosine ordering, then top-k">
    <svg viewBox="0 0 900 190" role="img" aria-labelledby="recall-title">
      <title id="recall-title">Scope filter happens before the vector order</title>
      <rect x={20} y={30} width={250} height={110} rx={12} className="infographic-node-soft" />
      <text x={40} y={60} className="infographic-caption">All memories in the store</text>
      <text x={40} y={84} className="infographic-caption">other tenants, other callers' personal</text>
      <text x={40} y={108} className="infographic-caption">expired, superseded: excluded</text>
      <path d="M 276 85 L 314 85" className="infographic-link" />
      <rect x={320} y={30} width={250} height={110} rx={12} className="infographic-node" />
      <text x={340} y={60} className="infographic-caption">WHERE tenant, status, expiry, scope/owner</text>
      <text x={340} y={96} className="infographic-caption">ORDER BY cosine distance (HNSW)</text>
      <text x={340} y={120} className="infographic-caption">LIMIT k, then min_score</text>
      <line x1={570} y1={85} x2={620} y2={85} className="infographic-link" />
      <rect x={622} y={30} width={260} height={110} rx={12} className="infographic-node-soft" />
      <text x={642} y={60} className="infographic-caption">Top-k hits with scores</text>
      <text x={642} y={84} className="infographic-caption">returned as untrusted data</text>
      <text x={642} y={108} className="infographic-caption">plus scoped_candidates count</text>
    </svg>
  </figure>;
}

/** Inline SVG: the three lifecycle states and the rule that moves a memory between them. */
export function LifecycleInfographic() {
  return <figure className="infographic" aria-label="Lifecycle: active, superseded, conflicting">
    <svg viewBox="0 0 900 200" role="img" aria-labelledby="lifecycle-title">
      <title id="lifecycle-title">Memory lifecycle for a fact slot</title>
      <rect x={30} y={70} width={220} height={60} rx={14} className="state-active" />
      <text x={140} y={106} textAnchor="middle">active: recalled</text>
      <rect x={340} y={20} width={220} height={60} rx={14} className="state-muted" />
      <text x={450} y={56} textAnchor="middle">superseded: kept for history</text>
      <rect x={340} y={120} width={220} height={60} rx={14} className="state-warn" />
      <text x={450} y={156} textAnchor="middle">conflicting: held for review</text>
      <path d="M 250 90 C 290 60, 300 50, 340 50" className="infographic-link" />
      <path d="M 250 100 C 290 130, 300 140, 340 150" className="infographic-link" />
      <text x={700} y={60} className="infographic-caption">higher confidence arrives:</text>
      <text x={700} y={84} className="infographic-caption">the old active row is superseded</text>
      <text x={700} y={140} className="infographic-caption">equal or lower confidence arrives:</text>
      <text x={700} y={164} className="infographic-caption">the newcomer is held, never recalled</text>
    </svg>
  </figure>;
}

export function Architecture() {
  return <div className="architecture" aria-label="Authenticate, decide, store, recall with evidence">
    {[["01", "Authenticate", "Tenant and role from the key"], ["02", "Decide", "Policy gate and scope pairs"],
      ["03", "Store", "One transaction with audit"], ["04", "Recall", "Scoped vector search with scores"]].map(
      ([number, title, caption], index) => <div className="arch-pair" key={number}>
        <div className={`arch-node node-${index}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
        {index < 3 && <ArrowRight className="flow-arrow" size={18} />}
      </div>)}
  </div>;
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P17</span>
      <h1>{page}</h1><p>Memory design, the trade-offs behind it, and what is deliberately out of scope.</p></div>
    {page === "About this Project" && <>
      <article className="hero knowledge-hero"><div><span className="pill">THEME / MEMORY</span>
        <h2>Reusable facts, scoped before ranking.<br />Contradictions are resolved, not overwritten.</h2>
        <p>Store short facts as pgvector embeddings with tenant, scope and owner metadata. Writes are idempotent. Recall filters first and only then orders by similarity.</p></div>
        <ShieldCheck size={100} strokeWidth={1} /></article>
      <WriteFlowInfographic />
      <div className="knowledge-grid">
        <article className="card"><BookOpen className="teal" /><h2>Idempotent by content and key</h2>
          <p>Identical normalised content in the same scope returns unchanged. An Idempotency-Key replays the original result, and reuse with a different body is refused.</p></article>
        <article className="card"><Layers className="teal" /><h2>Scope before similarity</h2>
          <p>Tenant, status, expiry and the caller's read pairs are in the same WHERE clause as the vector order. Other callers' personal memories never enter the ranking.</p></article>
        <article className="card"><ShieldCheck className="teal" /><h2>Confidence decides slots</h2>
          <p>A higher-confidence fact supersedes the active one. Equal or lower confidence is held for review. The database allows only one active fact per slot.</p></article>
        <article className="card"><CheckCircle2 className="teal" /><h2>Honest limits</h2>
          <p>The default embedder is deterministic, not semantic. Azure embeddings were not called in this build. No cross-replica load test, no reranker, no LLM-based fact extraction.</p></article>
      </div>
      <RecallInfographic />
      <LifecycleInfographic />
      <Architecture />
    </>}
    {page === "Term Glossary" && <div className="glossary-grid">{glossary.map(([term, definition], index) =>
      <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
        <h2>{term}</h2><p>{definition}</p></article>)}</div>}
    {page === "Tools & Frameworks" && <div className="tools-grid">{tools.map(([name, description, tag]) =>
      <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" />
        <h2>{name}</h2><p>{description}</p></article>)}</div>}
    {page === "Code Explained" && <>
      <div className="card code-intro"><Code2 className="teal" /><div><h2>Read the code that is actually running</h2>
        <p>These are allowlisted backend source files, read from the API container. Configuration and secrets are never exposed.</p></div></div>
      <div className="tabs" role="tablist">{CODE_TABS.map(([name]) =>
        <button key={name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}.py</button>)}</div>
      <div className="code-caption">{CODE_TABS.find(([name]) => name === module)?.[1]}</div>
      <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
    </>}
  </section>;
}
