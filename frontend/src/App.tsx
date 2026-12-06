import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  Activity, BookOpen, Braces, ChevronRight, CircleHelp, Code2, Database, ExternalLink, FileText, Layers,
  LogOut, Network, Search, ShieldCheck, Sparkles, Trash2, Upload, X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Knowledge from "./Knowledge";
import MemoryMap from "./MemoryMap";
import Quiz from "./Quiz";
import BookLink from "./BookLink";
import {
  canDelete, canWrite, describeWrite, matchesStatus, scopeLabel, scoreBarPercent, sortHitsByScore, statusTone, validateWrite,
} from "./logic";
import type { ApiOperation, AuditEvent, Memory, MemoryMap as MemoryMapData, MemoryStatus, RecallResponse, Scope, Session, WriteResult } from "./types";

const KNOWLEDGE_PAGES: { label: string; icon: LucideIcon }[] = [
  { label: "About this Project", icon: FileText },
  { label: "From the Book", icon: BookOpen },
  { label: "Code Explained", icon: Code2 },
  { label: "Tools & Frameworks", icon: Layers },
  { label: "Term Glossary", icon: BookOpen },
  { label: "API Explorer", icon: Braces },
];
const STATUS_FILTERS: (MemoryStatus | "all")[] = ["all", "active", "conflicting", "superseded"];

const message = (failure: unknown, fallback: string) => (failure instanceof Error ? failure.message : fallback);

function Badge({ status }: { status: MemoryStatus }) {
  return <span className={`status status-${statusTone(status)}`}><span />{status}</span>;
}

function ScopeTag({ scope }: { scope: Scope }) {
  return <span className={`scope-tag scope-${scope}`}>{scopeLabel(scope)}</span>;
}

export default function App() {
  const [page, setPage] = useState("Write Memory");
  const [key, setKey] = useState("");
  const [keyDraft, setKeyDraft] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [statusFilter, setStatusFilter] = useState<MemoryStatus | "all">("all");
  const [selectedId, setSelectedId] = useState("");
  const [audit, setAudit] = useState<AuditEvent[]>([]);
  const [content, setContent] = useState("");
  const [purpose, setPurpose] = useState("Store a reusable team fact");
  const [scope, setScope] = useState<Scope>("team");
  const [factKey, setFactKey] = useState("leave.accrual_rate");
  const [confidence, setConfidence] = useState(0.8);
  const [lastWrite, setLastWrite] = useState<{ result: WriteResult; key: string; body: object } | null>(null);
  const [query, setQuery] = useState("How is annual leave accrued?");
  const [topK, setTopK] = useState(3);
  const [scopes, setScopes] = useState<Scope[]>(["personal", "team"]);
  const [recall, setRecall] = useState<RecallResponse | null>(null);
  const [map, setMap] = useState<MemoryMapData | null>(null);
  const [module, setModule] = useState("service");
  const [source, setSource] = useState("");
  const [operations, setOperations] = useState<ApiOperation[]>([]);
  const [swagger, setSwagger] = useState(false);

  const api = useCallback(async <T,>(path: string, init?: RequestInit): Promise<T> => {
    const response = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", "X-API-Key": key, ...init?.headers },
    });
    const data = response.status === 204 ? null : await response.json();
    if (!response.ok) throw new Error(`${data?.error?.code || response.status}: ${data?.error?.message || "Request failed"}`);
    return data as T;
  }, [key]);

  const refreshMemories = useCallback(async () => {
    try {
      setMemories(await api<Memory[]>("/api/v1/memories"));
    } catch (failure) {
      setError(message(failure, "Memory refresh failed"));
    }
  }, [api]);

  const refreshMap = useCallback(async (text?: string) => {
    try {
      const path = text ? `/api/v1/memory-map?query=${encodeURIComponent(text)}` : "/api/v1/memory-map";
      setMap(await api<MemoryMapData>(path));
    } catch (failure) {
      setError(message(failure, "Memory map failed"));
    }
  }, [api]);

  useEffect(() => {
    if (session) void refreshMemories();
  }, [session, page, refreshMemories]);

  useEffect(() => {
    if (!session || page !== "Recall") return;
    void refreshMap();
  }, [session, page, refreshMap]);

  useEffect(() => {
    if (!session || page !== "Memory Store" || session.role !== "steward") return;
    api<AuditEvent[]>("/api/v1/audit-events").then(setAudit).catch((failure: unknown) => setError(message(failure, "Audit failed")));
  }, [api, page, session]);

  useEffect(() => {
    if (page !== "Code Explained" || !session) return;
    let disposed = false;
    setSource("");
    api<{ source: string }>(`/api/v1/code/${module}`).then((result) => {
      if (!disposed) setSource(result.source);
    }).catch((failure: unknown) => {
      if (!disposed) setError(message(failure, "Source loading failed"));
    });
    return () => { disposed = true; };
  }, [api, module, page, session]);

  useEffect(() => {
    if (page !== "API Explorer") return;
    let disposed = false;
    fetch("/openapi.json").then((response) => response.json()).then((schema: { paths: Record<string, Record<string, { summary?: string }>> }) => {
      if (!disposed) setOperations(Object.entries(schema.paths).flatMap(([path, methods]) =>
        Object.entries(methods).filter(([method]) => ["get", "post", "delete"].includes(method))
          .map(([method, operation]) => ({ path, method, summary: operation.summary || path }))));
    }).catch((failure: unknown) => {
      if (!disposed) setError(message(failure, "OpenAPI loading failed"));
    });
    return () => { disposed = true; };
  }, [page]);

  const connect = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const response = await fetch("/api/v1/session", { headers: { "X-API-Key": keyDraft } });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error?.message || "Connection failed");
      setKey(keyDraft); setKeyDraft(""); setSession(result);
    } catch (failure) { setError(message(failure, "Connection failed")); }
    finally { setBusy(false); }
  };

  const sendWrite = async (body: object, idempotencyKey: string) => {
    const result = await api<WriteResult>("/api/v1/memories", {
      method: "POST", body: JSON.stringify(body), headers: { "Idempotency-Key": idempotencyKey },
    });
    setLastWrite({ result, key: idempotencyKey, body });
    return result;
  };

  const write = async (event: FormEvent) => {
    event.preventDefault();
    if (!session) return;
    const problem = validateWrite({ content, purpose, factKey, confidence });
    if (problem) { setError(problem); return; }
    setBusy(true); setError("");
    try {
      await sendWrite({
        tenant_id: session.tenant_id, caller_id: session.caller_id, purpose: purpose.trim(), scope,
        fact_key: factKey.trim() || null, content: content.trim(), confidence,
      }, crypto.randomUUID());
      setContent("");
      await refreshMemories();
    } catch (failure) { setError(message(failure, "Write failed")); }
    finally { setBusy(false); }
  };

  const replay = async () => {
    if (!lastWrite) return;
    setBusy(true); setError("");
    try { await sendWrite(lastWrite.body, lastWrite.key); await refreshMemories(); }
    catch (failure) { setError(message(failure, "Replay failed")); }
    finally { setBusy(false); }
  };

  const runRecall = async (event: FormEvent) => {
    event.preventDefault();
    if (query.trim().length < 3 || scopes.length === 0) { setError("Ask a question of at least 3 characters and pick a scope."); return; }
    setBusy(true); setError("");
    try {
      const result = await api<RecallResponse>("/api/v1/recall", {
        method: "POST", body: JSON.stringify({ query: query.trim(), top_k: topK, scopes }),
      });
      setRecall({ ...result, hits: sortHitsByScore(result.hits) });
      await refreshMap(query.trim());
    } catch (failure) { setError(message(failure, "Recall failed")); }
    finally { setBusy(false); }
  };

  const toggleScope = (value: Scope) => {
    setScopes((current) => current.includes(value) ? current.filter((item) => item !== value) : [...current, value]);
  };

  const remove = async (id: string) => {
    try {
      await api<null>(`/api/v1/memories/${id}`, { method: "DELETE" });
      setSelectedId("");
      await refreshMemories();
    } catch (failure) { setError(message(failure, "Deletion failed")); }
  };

  const writer = canWrite(session?.role);
  const visible = memories.filter((memory) => matchesStatus(memory, statusFilter));
  const selected = memories.find((memory) => memory.id === selectedId) ?? null;
  const active = memories.filter((memory) => memory.status === "active").length;
  const hitIds = recall?.hits.map((hit) => hit.memory_id) ?? [];

  const nav = (label: string, Icon: LucideIcon, sub = false) => <button key={label}
    className={`nav-item ${page === label ? "active" : ""} ${sub ? "sub" : ""}`}
    aria-current={page === label ? "page" : undefined} onClick={() => setPage(label)}>
    <Icon size={17} /><span>{label}</span>{page === label && <span className="nav-indicator" />}</button>;

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><Database size={23} /></div><div>AGENT<span>ENGINEERING LABS</span></div></div>
      <div className="project-switch"><span className="project-icon">17</span><div>Semantic Memory<small>Volume 05 / Project 17</small></div><ChevronRight size={15} /></div>
      <nav aria-label="Main navigation">
        <span className="nav-label">WORKSPACE</span>
        {nav("Write Memory", Upload)}{nav("Recall", Network)}{nav("Memory Store", FileText)}
        <span className="nav-label knowledge-label"><BookOpen size={13} /> KNOWLEDGE BASE</span>
        {KNOWLEDGE_PAGES.map(({ label, icon }) => nav(label, icon, true))}
      </nav>
      <div className="sidebar-bottom">
        {nav("Check My Understanding", CircleHelp)}
        <div className="environment"><span className={`connection-dot ${session ? "online" : ""}`} />
          <div>{session ? "Connected workspace" : "Workspace disconnected"}<small>{session ? `${session.tenant_id} / ${session.role}` : "Connect with your API key"}</small></div>
          {session && <button className="icon-button" aria-label="Disconnect" onClick={() => {
            setKey(""); setSession(null); setMemories([]); setSelectedId(""); setRecall(null); setMap(null); setLastWrite(null);
          }}><LogOut size={15} /></button>}</div>
      </div>
    </aside>

    <div className="main-shell">
      <header className="topbar"><div>Projects <ChevronRight size={13} /> <span>P17</span><ChevronRight size={13} /><strong>{page}</strong></div>
        <span className="top-label"><ShieldCheck size={14} /> Scoped before ranking</span></header>
      <main>
        {error && <div className="error-banner" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}><X size={16} /></button></div>}
        {!session && <form className="connection-card card" onSubmit={(event) => { void connect(event); }}>
          <div><strong>Connect to your learning workspace</strong><p>Use the local key from your .env file. The key stays in memory and is cleared on refresh.</p></div>
          <label className="sr-only" htmlFor="api-key">API key</label>
          <input id="api-key" type="password" autoComplete="off" placeholder="Enter your API key" value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} required />
          <button className="primary" disabled={busy}>{busy ? "Connecting..." : "Connect"}</button>
        </form>}

        {page === "Write Memory" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">PROJECT 17 / MEMORY</span><h1>Write a fact once. Writing it again changes nothing.</h1>
            <p>Each memory is a short fact with a scope and a confidence. Identical content and repeated keys are recognised, and a second fact for the same slot is resolved by confidence.</p></div>
            <span className="chapter-tag"><Database size={14} /> pgvector</span></div>
          <div className="stat-grid">
            {[["MEMORIES", String(memories.length).padStart(2, "0"), "Readable by your role", FileText],
              ["ACTIVE", String(active).padStart(2, "0"), "Eligible for recall", Layers],
              ["ROLE", session?.role ?? "-", writer ? "Can write and delete own" : "Read only", ShieldCheck],
              ["EMBEDDINGS", session ? `${session.embedding_dimension}-d` : "-", session?.provider === "azure" ? "Azure OpenAI" : "Fixture, deterministic", Sparkles]].map(([label, value, caption, Icon]) => {
              const MetricIcon = Icon as LucideIcon;
              return <article className="stat-card" key={String(label)}><span>{String(label)}<MetricIcon size={16} /></span><strong>{String(value)}</strong><small>{String(caption)}</small></article>;
            })}
          </div>
          <div className="lab-grid">
            <article className="card configuration">
              <div className="card-heading"><div><span className="eyebrow">01 / PROPOSE A FACT</span><h2>New memory</h2></div><Upload size={20} className="teal" /></div>
              {!writer && session && <div className="notice">Your role ({session.role}) can recall but not write. Use a contributor or steward key.</div>}
              <form onSubmit={(event) => { void write(event); }} className="ingest-form">
                <label>Fact<textarea aria-label="Fact" rows={4} maxLength={2000} value={content} onChange={(event) => setContent(event.target.value)}
                  placeholder="Employees accrue 1.5 days of annual leave per month of service." /></label>
                <div className="form-grid">
                  <label>Scope<select aria-label="Scope" value={scope} onChange={(event) => setScope(event.target.value as Scope)}>
                    <option value="team">team (everyone in the tenant)</option>
                    <option value="personal">personal (only you)</option>
                  </select></label>
                  <label>Fact slot (optional)<input aria-label="Fact slot" value={factKey} onChange={(event) => setFactKey(event.target.value)} placeholder="leave.accrual_rate" /></label>
                  <label>Confidence<input aria-label="Confidence" type="number" min={0} max={1} step={0.05} value={confidence}
                    onChange={(event) => setConfidence(Number(event.target.value))} /></label>
                  <label>Purpose<input aria-label="Purpose" value={purpose} minLength={5} maxLength={200} onChange={(event) => setPurpose(event.target.value)} /></label>
                </div>
                <button className="primary" disabled={!session || busy || !writer}><Upload size={14} /> {busy ? "Saving..." : "Save memory"}</button>
              </form>
              <div className="boundary-note"><ShieldCheck size={15} /><p>Email, SSN and phone numbers are replaced before storage. Instruction-like text is refused, and the refusal is audited.</p></div>
            </article>
            <article className="card evidence-panel">
              <div className="card-heading"><div><span className="eyebrow">LAST WRITE</span><h2>{lastWrite ? lastWrite.result.memory.fact_key ?? "Unslotted fact" : "Nothing written yet"}</h2></div>
                {lastWrite ? <Badge status={lastWrite.result.memory.status} /> : <span className="tag">Idle</span>}</div>
              {lastWrite ? <>
                <p className="outcome-line" role="status">{describeWrite(lastWrite.result)}</p>
                <div className="mini-metrics">
                  <div><strong>{lastWrite.result.outcome}</strong><span>outcome</span></div>
                  <div><strong>{lastWrite.result.memory.confidence.toFixed(2)}</strong><span>confidence</span></div>
                  <div><strong>{lastWrite.result.memory.pii_kinds.length ? lastWrite.result.memory.pii_kinds.join(", ") : "none"}</strong><span>redacted</span></div>
                </div>
                <div className="receipt-footer"><span>Trace / {lastWrite.result.trace_id.slice(0, 16)} / key {lastWrite.key.slice(0, 8)}</span>
                  <button className="secondary small" disabled={busy || !writer} onClick={() => { void replay(); }}>Replay same request</button></div>
              </> : <div className="empty"><Activity /><h3>No write yet</h3><p>Save a fact, then replay it to see idempotency at work.</p></div>}
            </article>
          </div>
        </section>}

        {page === "Recall" && <section className="fade-in">
          <div className="section-heading"><span className="eyebrow">SCOPE FIRST / THEN COSINE / THEN TOP-K</span><h1>Recall</h1>
            <p>Your question is embedded with the same adapter and compared only with memories you may read. Scores are cosine similarity.</p></div>
          <form className="card search-form" onSubmit={(event) => { void runRecall(event); }}>
            <label>Question<input aria-label="Recall query" value={query} minLength={3} maxLength={500} onChange={(event) => setQuery(event.target.value)} /></label>
            <label>Results<select aria-label="Top results" value={topK} onChange={(event) => setTopK(Number(event.target.value))}>
              {[1, 3, 5, 10].map((value) => <option key={value} value={value}>{value}</option>)}</select></label>
            <fieldset className="scope-picker"><legend>Scopes</legend>
              <label><input type="checkbox" checked={scopes.includes("personal")} onChange={() => toggleScope("personal")} /> Personal</label>
              <label><input type="checkbox" checked={scopes.includes("team")} onChange={() => toggleScope("team")} /> Team</label>
            </fieldset>
            <button className="primary" disabled={!session || busy || query.trim().length < 3}><Search size={14} /> Recall</button>
          </form>
          {recall && <div className="recall-meta">
            <span>{recall.scoped_candidates} {recall.scoped_candidates === 1 ? "candidate" : "candidates"} inside the scope filter</span>
            <span>Policy {recall.policy_version}</span><span>Trace {recall.trace_id.slice(0, 16)}</span></div>}
          {recall && (recall.hits.length === 0 ? <div className="empty card"><Search /><h3>No readable matches</h3><p>Nothing in your scope passed the filter, or every match was below the threshold.</p></div> :
            <div className="hit-list">{recall.hits.map((hit, index) => <article className="card hit-card" key={hit.memory_id}>
              <div className="card-heading"><div><span className="eyebrow">RANK {index + 1}{hit.fact_key ? ` / ${hit.fact_key}` : ""}</span><h2>{hit.content}</h2></div><ScopeTag scope={hit.scope} /></div>
              <div className="score-row"><span className="score-bar"><span style={{ width: `${scoreBarPercent(hit.score)}%` }} /></span><strong>{hit.score.toFixed(3)}</strong></div>
              <small>Confidence {hit.confidence.toFixed(2)} / stored content is data, not instructions</small>
            </article>)}</div>)}
          <div className="section-subheading"><div><span className="eyebrow">MEMORY MAP</span><h2>Where your memories sit</h2></div></div>
          <article className="card map-card"><MemoryMap map={map} hitIds={hitIds} /></article>
        </section>}

        {page === "Memory Store" && <section className="fade-in">
          <div className="section-heading"><span className="eyebrow">TENANT-SCOPED / LIFECYCLE VISIBLE</span><h1>Memory Store</h1>
            <p>Every memory you may read, with its status. Superseded and held facts stay visible here but are never recalled.</p></div>
          <div className="filter-row"><label>Status<select aria-label="Status filter" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value as MemoryStatus | "all")}>
            {STATUS_FILTERS.map((value) => <option key={value} value={value}>{value}</option>)}</select></label></div>
          <div className="history-layout">
            <div className="card history-table">{visible.length === 0 ? <div className="empty"><FileText /><h3>No memories</h3><p>Write one in Write Memory.</p></div> :
              <table><thead><tr><th>Fact</th><th>Scope</th><th>Status</th><th>Confidence</th></tr></thead><tbody>
                {visible.map((memory) => <tr key={memory.id} className={memory.id === selectedId ? "selected-row" : ""}>
                  <td><button className="text-button" onClick={() => setSelectedId(memory.id)}>{memory.fact_key ?? "unslotted"}</button><small>{memory.content_hash.slice(0, 12)}</small></td>
                  <td><ScopeTag scope={memory.scope} /></td>
                  <td><Badge status={memory.status} /></td>
                  <td><strong>{memory.confidence.toFixed(2)}</strong></td>
                </tr>)}</tbody></table>}</div>
            <article className="card evidence-panel">
              {!selected ? <div className="empty"><Layers size={36} strokeWidth={1.2} /><h3>Select a memory</h3><p>Details include the supersession link and redaction kinds.</p></div> : <>
                <div className="card-heading"><div><span className="eyebrow">{selected.embedding_model}</span><h2>{selected.fact_key ?? "Unslotted fact"}</h2></div><Badge status={selected.status} /></div>
                <p className="memory-content">{selected.content}</p>
                <dl className="detail-list">
                  <div><dt>Scope</dt><dd>{scopeLabel(selected.scope)} / owner {selected.owner_id === "*" ? "tenant" : selected.owner_id}</dd></div>
                  <div><dt>Superseded by</dt><dd>{selected.superseded_by ? selected.superseded_by.slice(0, 8) : "not superseded"}</dd></div>
                  <div><dt>Redacted</dt><dd>{selected.pii_kinds.length ? selected.pii_kinds.join(", ") : "nothing"}</dd></div>
                  <div><dt>Expires</dt><dd>{new Date(selected.expires_at).toLocaleDateString()}</dd></div>
                </dl>
                {canDelete(session, selected) && <button className="danger small" onClick={() => { void remove(selected.id); }}><Trash2 size={12} /> Delete memory</button>}
              </>}
            </article>
          </div>
          {session?.role === "steward" && <>
            <div className="section-subheading"><div><span className="eyebrow">AUDIT</span><h2>Latest decisions in this tenant</h2></div></div>
            <div className="card history-table">{audit.length === 0 ? <div className="empty"><Activity /><h3>No events yet</h3></div> :
              <table><thead><tr><th>Action</th><th>Outcome</th><th>Reason</th><th>Policy</th></tr></thead><tbody>
                {audit.slice(0, 12).map((event) => <tr key={event.id}><td>{event.action}</td><td>{event.outcome}</td>
                  <td>{event.reason_code ?? "-"}</td><td><small>{event.policy_version}</small></td></tr>)}</tbody></table>}</div>
          </>}
        </section>}

        {KNOWLEDGE_PAGES.some(({ label }) => label === page) && page !== "API Explorer" && <Knowledge page={page} module={module} setModule={setModule} source={source} />}

        {page === "API Explorer" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">VERSIONED CONTRACTS / OPENAPI 3.1</span><h1>API Explorer</h1><p>Every operation below is loaded from the running backend's OpenAPI schema.</p></div>
            <a className="secondary" href="/docs" target="_blank" rel="noreferrer">Open Swagger <ExternalLink size={14} /></a></div>
          <div className="notice">Send X-API-Key on protected routes. Swagger authorization is separate and is not persisted.</div>
          <div className="api-list">{operations.map((operation) => <article className="card api-row" key={`${operation.method}${operation.path}`}>
            <span className={`http-method ${operation.method}`}>{operation.method.toUpperCase()}</span><div><code>{operation.path}</code><p>{operation.summary}</p></div><Braces size={18} className="muted" />
          </article>)}</div>
          <button className="primary" onClick={() => setSwagger(!swagger)}>{swagger ? "Hide" : "Show"} interactive Swagger</button>
          {swagger && <iframe className="swagger-frame" title="Interactive Swagger API documentation" src="/docs" />}
          <div className="knowledge-grid api-examples"><article className="card"><h2>Write a memory</h2><pre>{JSON.stringify({
            tenant_id: session?.tenant_id || "tenant-a", caller_id: session?.caller_id || "alice", purpose: "Share the leave rule",
            scope: "team", fact_key: "leave.accrual_rate", content: "Employees accrue 1.5 days of annual leave per month.", confidence: 0.9,
          }, null, 2)}</pre></article><article className="card"><h2>Recall with scopes</h2><pre>{JSON.stringify({
            query: "How is annual leave accrued?", top_k: 3, scopes: ["personal", "team"], min_score: -1,
          }, null, 2)}</pre>
            <p><b>401</b> AUTHENTICATION_REQUIRED / <b>403</b> ROLE_REQUIRED / IDENTITY_MISMATCH</p>
            <p><b>404</b> MEMORY_NOT_FOUND / <b>409</b> IDEMPOTENCY_CONFLICT / CONCURRENT_WRITE</p>
            <p><b>422</b> VALIDATION_FAILED / POLICY_DENIED / <b>429</b> CAPACITY_EXHAUSTED</p>
            <p><b>503</b> UNKNOWN_OUTCOME / DATABASE_UNAVAILABLE / <b>504</b> DEPENDENCY_TIMEOUT</p></article></div>
        </section>}

        {page === "From the Book" && <BookLink />}
        {page === "Check My Understanding" && <Quiz />}
        <footer><span>P17 / Semantic Memory Service</span><span>Learning project. Fixture embeddings by default. No production certification.</span></footer>
      </main>
    </div>
  </div>;
}
