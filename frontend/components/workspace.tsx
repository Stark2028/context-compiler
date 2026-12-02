"use client";

import { ArrowDownToLine, BookOpen, Check, ChevronRight, Clipboard, FileJson, FileText, FolderOpen, History as HistoryIcon, Layers3, ScanSearch, Trash2, Upload, Zap } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api, defaultPrefs, download, message, number, post, prefs, usd, type Compilation, type Doc, type History, type Mode, type Source, type Task } from "./api";
import { Budget, Button, ModeControl, Notice } from "./controls";

export function Workspace({ demo }: { demo: boolean }) {
  const router = useRouter();
  const [docs, setDocs] = useState<Doc[]>([]);
  const [ids, setIds] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [budget, setBudget] = useState(1200);
  const [mode, setMode] = useState<Mode>("coverage");
  const [result, setResult] = useState<Compilation | null>(null);
  const [history, setHistory] = useState<History[]>([]);
  const [settings, setSettings] = useState(defaultPrefs);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notification, setNotification] = useState("");
  const [tab, setTab] = useState<"manifest" | "selected">("manifest");
  const [shown, setShown] = useState(10);
  const [deleting, setDeleting] = useState("");
  const upload = useRef<HTMLInputElement>(null);
  const didInit = useRef(false);

  const load = useCallback(async () => {
    const documents = await api<Doc[]>("/documents");
    setDocs(documents);
    setHistory(await api<History[]>("/history"));
    return documents;
  }, []);
  const compile = useCallback(async (task: Task) => {
    const compiled = await post<Compilation>("/context/compile", task);
    setResult(compiled);
    setShown(10);
    setTab("manifest");
    setHistory(await api<History[]>("/history"));
  }, []);
  const addDemo = useCallback(async (auto: boolean) => {
    setBusy("sample"); setError(""); setNotification("");
    try {
      const sample = await post<{document: Doc; query: string}>("/documents/sample");
      setQuery(sample.query);
      setIds([sample.document.id]);
      await load();
      if (auto) {
        setBudget(640); setMode("coverage");
        await compile({ document_ids: [sample.document.id], query: sample.query, token_budget: 640, retrieval_mode: "coverage", semantic: true });
      }
    } catch (e) { setError(message(e)); }
    finally { setBusy(""); }
  }, [load, compile]);
  useEffect(() => {
    if (didInit.current) return;
    didInit.current = true;
    const local = prefs();
    setSettings(local); setBudget(local.budget); setMode(local.mode);
    setBusy("load");
    void load().then(items => {
      if (demo) return addDemo(true);
      setIds(items.slice(0, 1).map(item => item.id));
      setBusy("");
    }).catch(e => { setError(message(e)); setBusy(""); });
  }, [demo, addDemo, load]);

  async function importFiles(files: FileList | null) {
    if (!files?.length) return;
    setBusy("upload"); setError(""); setNotification("");
    try {
      const list = Array.from(files);
      const form = new FormData();
      if (list.length > 3) throw new Error("Select up to three files per upload.");
      list.forEach(file => form.append("files", file));
      form.append("size", String(settings.size)); form.append("overlap", String(settings.overlap));
      const response = await api<{ documents: Doc[]; errors: { name: string; message: string }[] }>("/documents/upload", { method: "POST", body: form });
      await load();
      setIds(old => [...new Set([...old, ...response.documents.map(doc => doc.id)])].slice(0, 12));
      setNotification(response.documents.map(doc => `${doc.name}${doc.duplicate ? " already in library" : " imported"}`).join(" · "));
      if (response.errors.length) setError(response.errors.map(row => `${row.name} — ${row.message}`).join(" · "));
    } catch (e) { setError(message(e)); }
    finally { setBusy(""); if (upload.current) upload.current.value = ""; }
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault(); setError(""); setNotification(""); setBusy("compile");
    try { await compile({ document_ids: ids, query, token_budget: budget, retrieval_mode: mode, semantic: settings.semantic, input_price: settings.price }); }
    catch (e) { setError(message(e)); }
    finally { setBusy(""); }
  }

  async function remove(id: string) {
    setBusy("delete"); setError("");
    try {
      await api(`/documents/${id}`, { method: "DELETE" });
      setIds(old => old.filter(key => key !== id));
      if (result?.document_ids.includes(id)) setResult(null);
      await load();
    } catch (e) { setError(message(e)); }
    finally { setBusy(""); setDeleting(""); }
  }

  function restore(item: History) {
    setQuery(item.query); setIds(item.document_ids.filter(id => docs.some(doc => doc.id === id)));
    setBudget(item.token_budget); setMode(item.retrieval_mode);
    setNotification("Compilation settings restored."); setResult(null);
  }
  function continueWith(destination: "/prove" | "/agent") {
    if (!result) return;
    sessionStorage.setItem("cc-model-task", JSON.stringify({
      document_ids: result.document_ids, query: result.query, token_budget: result.token_budget,
      retrieval_mode: result.retrieval_mode,
    }));
    router.push(destination);
  }
  const rows = result ? result[tab] : [];
  return <main id="main" className="workShell">
    <div className="pageIntro"><div><h1>Workspace</h1><p>Select sources, compile evidence, and inspect what was left out.</p></div>
      <span className="localNote"><span className="statusDot" /> Offline compile</span></div>
    {error && <Notice>{error}</Notice>}
    {notification && <p className="success" role="status">{notification}</p>}
    <div className="workGrid">
      <aside className="panel library" aria-label="Document library">
        <div className="panelTitle"><FolderOpen size={18} /><h2>Library</h2><span>{docs.length}</span></div>
        <div className="panelPad">
          <input ref={upload} type="file" aria-label="Document files" multiple hidden onChange={e => void importFiles(e.target.files)} />
          <Button className="upload" busy={busy === "upload"} disabled={Boolean(busy)} onClick={() => upload.current?.click()}><Upload size={18} /> Upload documents</Button>
          <p className="fine">PDF, Office, text, data, or code · 10 MiB per file</p>
          {!docs.length && <p className="muted emptyLibrary">Your library is empty.</p>}
          <div className="documentList">{docs.map(doc => <div className="docRow" key={doc.id}>
            <label><input type="checkbox" checked={ids.includes(doc.id)} disabled={ids.length >= 12 && !ids.includes(doc.id)} onChange={e => setIds(e.target.checked ? [...ids, doc.id] : ids.filter(id => id !== doc.id))} />
              <span><strong title={doc.name}>{doc.name}</strong><small>{number.format(doc.tokens)} tokens · {doc.chunk_count} sections</small></span>
            </label>
            <details><summary>Metadata</summary><dl><dt>Size</dt><dd>{number.format(doc.size)} bytes</dd><dt>SHA-256</dt><dd className="hash">{doc.sha256}</dd><dt>Added</dt><dd>{new Date(doc.created).toLocaleDateString()}</dd></dl>
              {deleting === doc.id ? <div className="actions"><Button disabled={Boolean(busy)} onClick={() => void remove(doc.id)}>Delete source</Button><Button onClick={() => setDeleting("")}>Keep</Button></div>
                : <Button className="quiet" onClick={() => setDeleting(doc.id)}><Trash2 size={15} /> Remove</Button>}</details>
          </div>)}</div>
          <Button className="sample" busy={busy === "sample"} disabled={Boolean(busy)} onClick={() => void addDemo(false)}><BookOpen size={17} /> Load sample handbook</Button>
        </div>
        <div className="panelTitle divided"><HistoryIcon size={17} /><h2>Recent compilations</h2></div>
        <div className="historyList">{history.slice(0, 8).map(item => <button key={item.id} className="historyItem" onClick={() => restore(item)}>
          <span>{item.query}</span><small>{number.format(item.metrics.compiled_tokens)} tokens · {new Date(item.created).toLocaleDateString()}</small></button>)}
          {history.length === 0 && <p className="fine">Compilations appear here after a run.</p>}</div>
      </aside>
      <div className="workMain">
        <form className="panel" onSubmit={submit}>
          <div className="panelTitle"><ScanSearch size={18} /><h2>Compile context</h2><span>{ids.length} selected</span></div>
          <div className="panelPad taskForm">
            <label className="field">Task<textarea required minLength={2} maxLength={3000} rows={4} value={query} onChange={e => setQuery(e.target.value)} placeholder="What do you need to know from these documents?" /></label>
            <div className="taskOptions"><Budget value={budget} onChange={setBudget} /><ModeControl value={mode} onChange={setMode} /></div>
            <Button className="primary compileButton" busy={busy === "compile"} disabled={Boolean(busy) || !ids.length || query.trim().length < 2 || budget < 32 || budget > 32000}><Zap size={17} /> Compile context</Button>
          </div>
        </form>
        <section className="panel output">
          <div className="panelTitle"><FileText size={18} /><h2>Compiled Markdown</h2>
            {result && <div className="iconActions">
              <button className="iconButton" aria-label="Copy Markdown" onClick={async () => { try { await navigator.clipboard.writeText(result.markdown); setNotification("Markdown copied."); } catch (e) { setError(message(e)); } }}><Clipboard size={17} /></button>
              <button className="iconButton" aria-label="Download Markdown" onClick={() => download("compiled-context.md", result.markdown, "text/markdown")}><ArrowDownToLine size={17} /></button>
              <button className="iconButton" aria-label="Export JSON" onClick={() => download("compilation.json", JSON.stringify(result, null, 2), "application/json")}><FileJson size={17} /></button>
            </div>}
          </div>
          {result?.markdown ? <pre tabIndex={0}>{result.markdown}</pre> : <div className="emptyOutput"><Layers3 size={27} /><strong>{result ? "No sections fit this task and budget" : "Your compiled context will appear here"}</strong>
            <p>{result ? "Try a more specific task, increase the budget, or inspect the recovery manifest." : "Add a document and enter a task to see the Markdown and its source citations."}</p></div>}
          {result && <div className="outputActions actions">
            <Button onClick={() => continueWith("/prove")}>Compare in Prove</Button>
            <Button onClick={() => continueWith("/agent")}>Run in Agent</Button>
          </div>}
        </section>
      </div>
      <aside className="inspector" aria-label="Compilation inspector">
        <Analytics result={result} />
        <section className="panel">
          <div className="panelTitle"><Layers3 size={17} /><h2>Evidence</h2></div>
          {result ? <>
            <div className="tabs" role="group" aria-label="Evidence view"><button aria-pressed={tab === "manifest"} onClick={() => { setTab("manifest"); setShown(10); }}>Omitted <span>{result.manifest.length}</span></button>
              <button aria-pressed={tab === "selected"} onClick={() => { setTab("selected"); setShown(10); }}>Selected <span>{result.selected.length}</span></button></div>
            <div className="evidenceList">{rows.slice(0, shown).map(row => <Evidence key={`${result.id}-${tab}-${row.chunk_id}`} row={row} />)}
              {!rows.length && <p className="fine">No {tab === "manifest" ? "omitted" : "selected"} sections.</p>}
              {rows.length > shown && <Button className="quiet" onClick={() => setShown(shown + 10)}>Show more sections</Button>}</div></>
            : <p className="panelPad muted">Selected and recoverable sections appear after compilation.</p>}
        </section>
      </aside>
    </div>
  </main>;
}

function Analytics({ result }: { result: Compilation | null }) {
  const m = result?.metrics;
  return <section className="panel">
    <div className="panelTitle"><Zap size={17} /><h2>Token analytics</h2></div>
    {m ? <div className="panelPad analytics">
      <div className="statLine"><strong>{m.token_reduction}%</strong><span>token reduction</span></div>
      <div className="tokenBar" role="meter" aria-label="Budget utilization" aria-valuemin={0} aria-valuemax={100} aria-valuenow={m.budget_utilization}><span style={{ width: `${m.budget_utilization}%` }} /></div>
      <p className="fine">{number.format(m.compiled_tokens)} / {number.format(result.token_budget)} tokens · {m.budget_utilization}% used</p>
      <dl className="metrics">
        <dt>Original</dt><dd>{number.format(m.original_tokens)}</dd>
        <dt>Compiled</dt><dd>{number.format(m.compiled_tokens)}</dd>
        <dt>Selected text</dt><dd>{number.format(m.selected_tokens)}</dd>
        <dt>Omitted estimate</dt><dd>{number.format(m.omitted_tokens)}</dd>
        <dt>Manifest, separate</dt><dd>{number.format(m.manifest_tokens)}</dd>
        <dt>Latency</dt><dd>{m.latency_ms} ms</dd>
        <dt>Est. original cost</dt><dd>{usd(m.original_cost)}</dd>
        <dt>Est. compiled cost</dt><dd>{usd(m.compiled_cost)}</dd>
        <dt>Est. savings</dt><dd>{usd(m.cost_savings)}</dd>
      </dl>
      <p className="fine">{m.tokenizer} · {result.retrieval_backend}</p>
      <ul className="facets" aria-label="Task facet coverage">{result.facets.map((f, i) => <li key={i}>{f.covered ? <Check size={14} /> : <ChevronRight size={14} />}<span>{f.text} <small>· {f.covered ? "covered" : "uncovered"}</small></span></li>)}</ul>
    </div> : <p className="panelPad muted">Compile a task to measure context size and cost.</p>}
  </section>;
}

function Evidence({ row }: { row: Source }) {
  const [content, setContent] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function expand() {
    if (content) { setContent(""); return; }
    setError(""); setBusy(true);
    try { const section = await post<{content: string}>("/context/expand", {chunk_id: row.chunk_id}); setContent(section.content); }
    catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }
  return <article className="evidenceRow">
    <strong>{row.citation && <span className="sourceTag">[{row.citation}] </span>}{row.heading.split(" / ").at(-1)}</strong>
    <small>{row.document_name} · {row.source_location.page ? `p. ${row.source_location.page}` : `line ${row.source_location.line_start}`}</small>
    <small>{row.token_count} tokens · score {row.score.toFixed(2)}{row.reason ? ` · ${row.reason.replaceAll("_", " ")}` : ""}</small>
    {row.score > 0 && <small>{row.explanation}</small>}
    <Button className="quiet" busy={busy} aria-expanded={Boolean(content)} onClick={() => void expand()}>{content ? "Collapse section" : "Expand section"}</Button>
    {error && <Notice>{error}</Notice>}{content && <pre tabIndex={0}>{content}</pre>}
  </article>;
}
