"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Clipboard, FlaskConical, Play, Square, Terminal, Trash2 } from "lucide-react";
import { ApiError, api, defaultPrefs, download, message, modelTask, number, post, prefs, usd, type Doc, type Mode, type Prefs, type Task } from "./api";
import { Budget, Button, DocChoices, ModeControl, Notice } from "./controls";

type SettingsData = { llm_configured: boolean; model_access_granted: boolean; model: string; tokenizer: string; input_price: number; embedding_model_configured: boolean; telemetry: string };
type Claim = { text: string; source: string; quote: string; chunk_id?: string; document_name?: string; heading?: string;
  source_location?: { page?: number; line_start: number; line_end: number } };
type Answer = { claims: Claim[]; insufficient: boolean; rejected: number };
type ProofAnswer = Answer & { context_tokens: number; usage: { input_tokens: number; output_tokens: number; latency_ms: number; input_cost: number; estimated: boolean } };
type Proof = { model: string; full: ProofAnswer; compiled: ProofAnswer; quality_method: string };
type RunSummary = { id: string; status: string; created: string; model: string };
type Trace = RunSummary & { result: (Answer & { expansions: number; reserved_tokens: number; evidence_tokens?: number }) | null; error?: string; request_id: string;
  events: {event: string; time: string; message: string; attributes: Record<string, string | number | boolean>}[] };

export function ExtraPage({ section }: { section: string }) {
  if (section === "mcp") return <Mcp />;
  if (section === "settings") return <Settings />;
  if (section === "memory") return <Memory />;
  if (section === "evaluations") return <Evaluations />;
  return <ModelPage key={section} agent={section === "agent"} />;
}

function Heading({ title, children }: { title: string; children: string }) {
  return <div className="pageIntro"><div><h1>{title}</h1><p>{children}</p></div></div>;
}

function ModelPage({ agent }: { agent: boolean }) {
  const [docs, setDocs] = useState<Doc[]>([]);
  const [ids, setIds] = useState<string[]>([]);
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [query, setQuery] = useState("");
  const [budget, setBudget] = useState(1200);
  const [mode, setMode] = useState<Mode>("coverage");
  const [expansions, setExpansions] = useState(3);
  const [cumulative, setCumulative] = useState(12000);
  const [baseline, setBaseline] = useState(false);
  const [proof, setProof] = useState<Proof | null>(null);
  const [run, setRun] = useState<Trace | null>(null);
  const [history, setHistory] = useState<RunSummary[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [accessToken, setAccessToken] = useState("");
  const [unlocking, setUnlocking] = useState(false);

  const loadHistory = useCallback(() => api<RunSummary[]>("/agent/runs").then(setHistory), []);
  useEffect(() => {
    const local = prefs();
    setBudget(local.budget); setMode(local.mode);
    const task = modelTask();
    if (task) {
      setQuery(task.query); setBudget(task.token_budget); setMode(task.retrieval_mode);
    }
    void api<Doc[]>("/documents").then(items => {
      setDocs(items);
      setIds(task ? task.document_ids.filter(id => items.some(item => item.id === id)) : items.slice(0, 1).map(item => item.id));
      return api<SettingsData>("/settings");
    }).then(setSettings).then(() => agent ? loadHistory() : null).catch(e => setError(message(e)));
  }, [agent, loadHistory]);
  useEffect(() => {
    if (run?.status !== "running") return;
    const id = run.id;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const update = await api<Trace>(`/agent/runs/${id}`);
        if (disposed) return;
        setRun(update);
        if (update.status === "running") timer = setTimeout(poll, 650);
        else await loadHistory();
      } catch (e) {
        if (!disposed) {
          setError(message(e));
          if (e instanceof ApiError && e.status === 404) {
            setRun(null);
            setHistory(items => items.filter(item => item.id !== id));
          } else {
            timer = setTimeout(poll, 1800);
          }
        }
      }
    }
    timer = setTimeout(poll, 400);
    return () => { disposed = true; clearTimeout(timer); };
  }, [run?.id, run?.status, loadHistory]);

  async function submit(event: React.FormEvent) {
    event.preventDefault(); setError(""); setNotice(""); setBusy(true);
    const local = prefs();
    const task: Task = { document_ids: ids, query, token_budget: budget, retrieval_mode: mode, semantic: local.semantic, input_price: local.price };
    try {
      if (agent) setRun(await post<Trace>("/agent/run", {...task, cumulative_tokens: cumulative, max_expansions: expansions, baseline}));
      else setProof(await post<Proof>("/prove/run", task));
    } catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }
  async function cancel() {
    if (!run) return;
    try { setRun(await post<Trace>(`/agent/runs/${run.id}/cancel`)); }
    catch (e) { setError(message(e)); }
  }
  async function unlock(event: React.FormEvent) {
    event.preventDefault();
    setUnlocking(true); setError("");
    try {
      await post("/model-access", { token: accessToken });
      setSettings(await api<SettingsData>("/settings"));
    } catch (e) { setError(message(e)); }
    finally { setUnlocking(false); setAccessToken(""); }
  }
  return <main id="main" className="workShell subpage">
    {agent ? <Heading title="Agent playground">Run a bounded workflow that can recover omitted evidence and verify its citations.</Heading>
      : <Heading title="Prove">Compare a full-document answer and a compiled-context answer using the same model.</Heading>}
    {error && <Notice>{error}</Notice>}{notice && <p className="success" role="status">{notice}</p>}
    {settings && !settings.llm_configured && <p className="notice">Configure a server-side model to run this mode. <Link href="/settings">View configuration</Link></p>}
    {settings?.llm_configured && !settings.model_access_granted && <form className="panel panelPad formPanel taskForm" onSubmit={unlock}>
      <label className="field">Operator access token<input type="password" required autoComplete="off" maxLength={512}
        value={accessToken} onChange={event => setAccessToken(event.target.value)} /></label>
      <Button className="compileButton" busy={unlocking} disabled={!accessToken}>Unlock model access</Button>
    </form>}
    <form className="panel formPanel" onSubmit={submit}>
      <div className="panelTitle"><Play size={17} /><h2>{agent ? "Execution settings" : "Comparison settings"}</h2>{settings?.model && <span>{settings.model}</span>}</div>
      <div className="panelPad taskForm">
        <DocChoices docs={docs} ids={ids} update={setIds} />
        <label className="field">Task<textarea minLength={2} required rows={3} maxLength={3000} value={query} onChange={e => setQuery(e.target.value)} /></label>
        <div className="taskOptions"><Budget value={budget} onChange={setBudget} /><ModeControl value={mode} onChange={setMode} /></div>
        {agent && <><div className="taskOptions">
          <label className="field">Maximum expansions<input type="number" min={0} max={8} value={expansions} onChange={e => setExpansions(Number(e.target.value))} /></label>
          <label className="field">Cumulative model tokens<input type="number" min={1000} max={64000} value={cumulative} onChange={e => setCumulative(Number(e.target.value))} /></label></div>
          <label className="fine"><input type="checkbox" checked={baseline} onChange={e => setBaseline(e.target.checked)} /> Single-pass baseline</label></>}
        <div className="actions"><Button className="primary" busy={busy} disabled={!settings?.model_access_granted || !settings?.llm_configured || !ids.length || query.trim().length < 2 || run?.status === "running"}>
          <Play size={15} />{agent ? "Run agent" : "Run comparison"}</Button>
          {run?.status === "running" && <Button type="button" onClick={() => void cancel()}><Square size={14} /> Cancel run</Button>}</div>
      </div>
    </form>
    {proof && <><p className="fine mb-3">{proof.model} · {proof.quality_method}. Quote checks measure traceability and support inspection.</p><div className="spread"><ProofPanel title="Full context" data={proof.full} /><ProofPanel title="Compiled context" data={proof.compiled} /></div></>}
    {run && <section className="panel"><div className="panelTitle"><Terminal size={18} /><h2>Execution trace</h2><span role="status">{run.status}</span></div>
      <p className="panelPad fine mono">Run {run.id} · Request {run.request_id}</p>
      <ol className="trace">{run.events.map((event, i) => <li key={i}><div><strong>{event.message}</strong><div className="fine">{Object.entries(event.attributes).map(([k,v]) => `${k.replaceAll("_", " ")} ${v}`).join(" · ")}</div></div>
        <time dateTime={event.time}>{new Date(event.time).toLocaleTimeString()}</time></li>)}</ol>
      {run.error && <div className="panelPad"><Notice>{run.error}</Notice></div>}
      {run.result && <div className="panelPad"><h2 className="mb-3">Grounded answer</h2><p className="fine">{run.result.expansions} expansions · {number.format(run.result.reserved_tokens)} reserved model tokens
        {run.result.evidence_tokens !== undefined && ` · ${number.format(run.result.evidence_tokens)} evidence tokens`}</p>
        <Claims answer={run.result} onSave={async claim => {
          try {
            const source = await post<{ document_id: string }>("/context/expand", {chunk_id: claim.chunk_id});
            await post("/memory", {text: claim.quote, document_id: source.document_id, chunk_id: claim.chunk_id});
            setNotice("Source excerpt saved as a durable fact.");
          } catch (e) { setError(message(e)); }
        }} /></div>}
    </section>}
    {agent && history.length > 0 && <section className="panel"><div className="panelTitle"><h2>Recent runs</h2></div><div className="panelPad actions">
      {history.map(row => <Button key={row.id} disabled={run?.id === row.id} onClick={() => void api<Trace>(`/agent/runs/${row.id}`).then(setRun).catch(e => setError(message(e)))}>
        {new Date(row.created).toLocaleString()} · {row.status}</Button>)}</div></section>}
  </main>;
}

function Claims({ answer, onSave }: { answer: Answer; onSave?: (claim: Claim) => Promise<void> }) {
  return <div className="prose claims">
    {answer.insufficient && <p className="muted">Available evidence was insufficient to support all parts of the task.</p>}
    {answer.claims.map((claim, i) => <div key={i}><p>{claim.text} <span className="sourceTag">[{claim.source}]</span></p>
      <details><summary>Supporting excerpt</summary>{claim.document_name && <p className="fine">{claim.document_name}
        {claim.heading && ` · ${claim.heading}`}{claim.source_location && ` · line ${claim.source_location.line_start}`}</p>}
        <blockquote>{claim.quote}</blockquote>{onSave && claim.chunk_id &&
      <Button className="quiet" onClick={() => void onSave(claim)}>Save source excerpt</Button>}</details></div>)}
  </div>;
}
function ProofPanel({ title, data }: { title: string; data: ProofAnswer }) {
  return <section className="panel"><div className="panelTitle"><h2>{title}</h2></div><div className="panelPad">
    <dl className="metrics"><dt>Context tokens</dt><dd>{number.format(data.context_tokens)}</dd>
      <dt>{data.usage.estimated ? "Estimated input tokens" : "Provider input tokens"}</dt><dd>{number.format(data.usage.input_tokens)}</dd>
      <dt>Output tokens</dt><dd>{number.format(data.usage.output_tokens)}</dd>
      <dt>Latency</dt><dd>{data.usage.latency_ms} ms</dd><dt>Estimated input cost</dt><dd>{usd(data.usage.input_cost)}</dd>
      <dt>Valid source quotes</dt><dd>{data.claims.length}</dd><dt>Rejected claims</dt><dd>{data.rejected}</dd></dl>
    <Claims answer={data} /></div></section>;
}

const labels: Record<string, string> = {full:"Full context", naive:"Truncation", bm25:"BM25", hybrid:"Hybrid", coverage:"Coverage-aware", recovery:"Iterative recovery"};
const colors = ["#9d9dad", "#e2a879", "#87b6e9", "#cba9ef", "#80d4b2", "#e9bd6e"];
type BenchmarkRow = { method: string; budget: number; case: string; precision: number; recall: number; complete: number; tokens: number; token_reduction: number; latency_ms: number; cost: number; recovered: number; expected: number; found: number };
type BenchmarkSummary = Omit<BenchmarkRow, "case" | "expected" | "found" | "recovered"> & { recovery_successes: number };
type Benchmark = {created: string; tokenizer: string; methodology: string; dataset_size: number; rows: BenchmarkRow[]; summary: BenchmarkSummary[]};

function Evaluations() {
  const [result, setResult] = useState<Benchmark | null>(null);
  const [budget, setBudget] = useState(512);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { void api<Benchmark>("/evaluations").then(setResult).catch(e => setError(message(e))); }, []);
  async function run() {
    setError(""); setBusy(true);
    try { setResult(await post<Benchmark>("/evaluations/run")); }
    catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }
  const budgets = [...new Set(result?.summary.map(row => row.budget) ?? [])];
  const current = result?.summary.filter(row => row.budget === budget) ?? [];
  const curves = budgets.map(value => ({ budget: value, ...Object.fromEntries(result?.summary.filter(row => row.budget === value).map(row => [row.method, Math.round(row.complete * 100)]) ?? []) }));
  function exportCsv() {
    if (!result?.rows.length) return;
    const fields = Object.keys(result.rows[0]) as (keyof BenchmarkRow)[];
    const csv = [fields.join(","), ...result.rows.map(row => fields.map(key => JSON.stringify(row[key])).join(","))].join("\n");
    download("benchmark.csv", csv, "text/csv");
  }
  return <main id="main" className="workShell subpage">
    <Heading title="Evaluations">Compare retrieval methods against source passages with known answers.</Heading>
    {error && <Notice>{error}</Notice>}
    <div className="actions mb-4"><Button className="primary" busy={busy} onClick={() => void run()}><FlaskConical size={17} /> Run offline benchmark</Button>
      {result && <><Button onClick={exportCsv}>Export CSV</Button><Button onClick={() => download("benchmark.json", JSON.stringify(result, null, 2), "application/json")}>Export JSON</Button></>}</div>
    {result && <>
      <p className="muted mb-4">{result.dataset_size} cases · {result.tokenizer} · {new Date(result.created).toLocaleString()}. The charts measure ground-truth evidence coverage and correct abstention.</p>
      <div className="spread">
        <section className="panel"><div className="panelTitle"><h2>Evidence completion by budget</h2></div><div className="panelPad chart">
          <ResponsiveContainer width="100%" height="100%"><LineChart data={curves}><CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
            <XAxis dataKey="budget" stroke="var(--muted)" /><YAxis domain={[0, 100]} unit="%" stroke="var(--muted)" /><Tooltip contentStyle={{background:"var(--surface)", borderColor:"var(--border)"}} /><Legend />
            {Object.entries(labels).map(([key, label], i) => <Line key={key} dataKey={key} name={label} stroke={colors[i]} strokeWidth={2} isAnimationActive={false} />)}</LineChart></ResponsiveContainer></div></section>
        <section className="panel"><div className="panelTitle"><h2>Average latency</h2><span>{budget} token budget</span></div><div className="panelPad chart">
          <ResponsiveContainer width="100%" height="100%"><BarChart data={current.map(row => ({...row, name: labels[row.method]}))}>
            <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" /><XAxis dataKey="name" stroke="var(--muted)" tick={{fontSize:11}} />
            <YAxis unit=" ms" stroke="var(--muted)" /><Tooltip contentStyle={{background:"var(--surface)", borderColor:"var(--border)"}} />
            <Bar dataKey="latency_ms" name="Latency (ms)" fill="var(--accent)" isAnimationActive={false} /></BarChart></ResponsiveContainer></div></section>
      </div>
      <section className="panel"><div className="panelTitle"><h2>Method comparison</h2><label className="ml-auto fine">Budget <select className="!w-auto" value={budget} onChange={e => setBudget(Number(e.target.value))}>{budgets.map(b => <option key={b}>{b}</option>)}</select></label></div>
        <div className="tableWrap"><table><thead><tr>{["Method", "Completion", "Precision", "Recall", "Avg. tokens", "Reduction", "Est. cost", "Recovered"].map(x => <th key={x}>{x}</th>)}</tr></thead>
          <tbody>{current.map(row => <tr key={row.method}><td>{labels[row.method]}</td><td>{Math.round(row.complete * 100)}%</td><td>{Math.round(row.precision * 100)}%</td>
            <td>{Math.round(row.recall * 100)}%</td><td>{row.tokens.toFixed(1)}</td><td>{row.token_reduction.toFixed(1)}%</td><td>{usd(row.cost)}</td><td>{row.recovery_successes ?? "—"}</td></tr>)}</tbody></table></div></section>
      <section className="panel"><div className="panelTitle"><h2>Failed cases</h2><span>{budget} token budget</span></div><div className="tableWrap"><table>
        <thead><tr><th>Case</th><th>Method</th><th>Evidence found</th></tr></thead><tbody>
          {result.rows.filter(row => row.budget === budget && !row.complete).map(row => <tr key={row.case + row.method}><td>{row.case.replaceAll("-", " ")}</td><td>{labels[row.method]}</td><td>{row.expected ? `${row.found} / ${row.expected}` : "Unexpected evidence returned"}</td></tr>)}</tbody></table></div></section>
    </>}
  </main>;
}

type MemoryRecord = { id: string; kind: string; text: string; created: string; expires?: string; document_name?: string; chunk_id?: string; score?: number };
function Memory() {
  const [records, setRecords] = useState<MemoryRecord[]>([]);
  const [backend, setBackend] = useState("");
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("");
  const [error, setError] = useState("");
  const [confirm, setConfirm] = useState("");
  const [source, setSource] = useState<{ id: string; content: string } | null>(null);
  const load = useCallback(async (q: string, k: string) => {
    const params = new URLSearchParams();
    if (q) params.set("query", q);
    if (k) params.set("kind", k);
    const data = await api<{ records: MemoryRecord[]; backend: string }>(`/memory?${params}`);
    setRecords(data.records); setBackend(data.backend);
  }, []);
  useEffect(() => { void load("", "").catch(e => setError(message(e))); }, [load]);
  async function remove(id: string) {
    setError("");
    try { await api(`/memory/${id}`, {method:"DELETE"}); await load(query, kind); setConfirm(""); }
    catch (e) { setError(message(e)); }
  }
  const kinds = { task: "Task history", conversation_summary: "Conversation summary", evidence: "Retrieved evidence", verified_fact: "Approved source fact" };
  return <main id="main" className="workShell subpage">
    <Heading title="Memory explorer">Search records in this browser session and inspect the source of saved evidence.</Heading>
    {error && <Notice>{error}</Notice>}
    <form className="panel panelPad actions" onSubmit={e => { e.preventDefault(); setError(""); void load(query, kind).catch(e => setError(message(e))); }}>
      <label className="field flex-1">Search memory<input type="search" value={query} maxLength={250} onChange={e => setQuery(e.target.value)} /></label>
      <label className="field">Record type<select value={kind} onChange={e => setKind(e.target.value)}><option value="">All types</option>
        {Object.entries(kinds).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></label><Button type="submit" className="mt-6">Search</Button>
    </form>
    <section className="panel"><div className="panelTitle"><h2>Memory records</h2><span>{backend}</span></div>
      {records.length === 0 && <p className="panelPad muted">No records match. Run an agent task to store evidence or approve a source excerpt from an answer.</p>}
      {records.map(row => <article className="evidenceRow" key={row.id}><strong>{kinds[row.kind as keyof typeof kinds]}</strong><p>{row.text}</p>
        <small>{new Date(row.created).toLocaleString()}{row.expires ? ` · Expires ${new Date(row.expires).toLocaleDateString()}` : " · Durable"}{row.document_name && ` · ${row.document_name}`}</small>
        <div className="actions">{row.chunk_id && <Button className="quiet" onClick={() => {
          if (source?.id === row.id) setSource(null);
          else void post<{content: string}>("/context/expand", {chunk_id: row.chunk_id}).then(chunk => setSource({id:row.id, content:chunk.content})).catch(e => setError(message(e)));
        }}>{source?.id === row.id ? "Hide source" : "View source"}</Button>}
        {confirm === row.id ? <><Button className="quiet" onClick={() => void remove(row.id)}>Confirm delete</Button><Button className="quiet" onClick={() => setConfirm("")}>Keep</Button></>
          : <Button className="quiet" onClick={() => setConfirm(row.id)}><Trash2 size={15} /> Delete</Button>}</div>
        {source?.id === row.id && <pre>{source.content}</pre>}</article>)}</section>
  </main>;
}

const mcpConfig = `[mcp_servers.context-compiler]
command = 'C:\\path\\to\\ContextCompiler\\.venv\\Scripts\\python.exe'
args = ['C:\\path\\to\\ContextCompiler\\scripts\\mcp_server.py']

[mcp_servers.context-compiler.env]
CC_MCP_ROOT = 'C:\\path\\to\\ContextCompiler\\samples'`;
const mcpExample = JSON.stringify({name:"compile_context", arguments:{document_ids:["doc_0123456789abcdef01234567"], query:"What checks block production rollout?", token_budget:640}}, null, 2);
function Mcp() {
  const [notice, setNotice] = useState("");
  return <main id="main" className="workShell subpage">
    <Heading title="MCP integration">Use Context Compiler from a local agent over the Model Context Protocol.</Heading>
    <section className="panel"><div className="panelTitle"><Terminal size={18} /><h2>Connect Codex over stdio</h2></div><div className="panelPad prose">
      <p>Install the Python project first. Add the following table to your Codex config.toml and replace both paths. Restart the MCP client after saving.</p>
      <pre className="codeBlock">{mcpConfig}</pre><div className="actions"><Button onClick={() => void navigator.clipboard.writeText(mcpConfig).then(() => setNotice("Configuration copied.")).catch(e => setNotice(message(e)))}><Clipboard size={16} /> Copy config</Button><span role="status">{notice}</span></div>
      <p>Use a dedicated import directory containing only documents you intend to share with the client.</p>
    </div></section>
    <section className="panel"><div className="panelTitle"><h2>Available tools</h2></div><div className="panelPad prose">
      <ul><li><code>import_document</code> reads a supported relative path from the configured directory.</li><li><code>list_documents</code> lists the local MCP library.</li>
      <li><code>get_document_metadata</code> reads file and token metadata by ID.</li><li><code>search_context</code> ranks sections and returns excerpts.</li>
      <li><code>compile_context</code> returns budgeted Markdown and the recovery manifest.</li>
      <li><code>compile_markdown</code> returns only the bounded Markdown for direct model input.</li>
      <li><code>expand_section</code> retrieves the content of a section by ID.</li></ul>
      <p>Import the sample handbook, then replace the ID in this tool call with its returned document ID.</p><pre className="codeBlock">{mcpExample}</pre>
    </div></section>
  </main>;
}
function Settings() {
  const [local, setLocal] = useState<Prefs>(defaultPrefs);
  const [server, setServer] = useState<SettingsData | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    setLocal(prefs());
    void api<SettingsData>("/settings").then(setServer).catch(e => setError(message(e)));
  }, []);
  return <main id="main" className="workShell subpage">
    <Heading title="Settings">Set workspace defaults and inspect backend configuration.</Heading>
    {error && <Notice>{error}</Notice>}{saved && <p className="success" role="status">Workspace settings saved.</p>}
    <form className="panel formPanel" onSubmit={e => { e.preventDefault(); localStorage.setItem("cc-prefs", JSON.stringify(local)); setSaved(true); }}>
      <div className="panelTitle"><h2>Workspace defaults</h2></div><div className="panelPad taskForm">
        <Budget value={local.budget} onChange={budget => setLocal({...local, budget})} /><ModeControl value={local.mode} onChange={mode => setLocal({...local, mode})} />
        <label><input type="checkbox" checked={local.semantic} onChange={e => setLocal({...local, semantic: e.target.checked})} /> Enable secondary retrieval</label>
        <div className="taskOptions"><label className="field">Chunk size<input type="number" min={96} max={1600} value={local.size} onChange={e => setLocal({...local, size:Number(e.target.value)})} /></label>
          <label className="field">Chunk overlap<input type="number" min={0} max={64} value={local.overlap} onChange={e => setLocal({...local, overlap:Number(e.target.value)})} /></label></div>
        <label className="field">Estimated input price (USD / million tokens)<input type="number" min={0} max={10000} step="any" placeholder={String(server?.input_price ?? 1)} value={local.price ?? ""} onChange={e => setLocal({...local, price:e.target.value ? Number(e.target.value) : undefined})} /></label>
        <Button className="primary compileButton">Save defaults</Button>
      </div></form>
    <section className="panel"><div className="panelTitle"><h2>Backend configuration</h2></div><div className="panelPad prose">
      {server && <dl className="metrics"><dt>Model</dt><dd>{server.llm_configured ? server.model : "Unconfigured"}</dd><dt>Tokenizer</dt><dd>{server.tokenizer}</dd>
        <dt>Local embedding path</dt><dd>{server.embedding_model_configured ? "Configured" : "Unconfigured"}</dd><dt>Observability</dt><dd>{server.telemetry}</dd></dl>}
      <p>Set <code>CC_LLM_API_KEY</code>, <code>CC_LLM_MODEL</code>, and a separate <code>CC_MODEL_ACCESS_TOKEN</code> in the backend environment. Restart the backend, then unlock Prove or Agent with the operator token.</p>
      <p><code>CC_TOKENIZER</code> selects the tiktoken encoding. <code>CC_EMBEDDING_MODEL</code> points to a locally downloaded Sentence Transformers model. Both settings apply on restart.</p>
    </div></section>
  </main>;
}
