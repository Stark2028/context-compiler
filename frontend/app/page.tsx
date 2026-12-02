import Link from "next/link";
import { Braces, FileText, Layers3, ListTree, ScanSearch, Terminal } from "lucide-react";
import { LandingBenchmark } from "../components/landing-benchmark";

export default function Landing() {
  return <main id="main" className="landing">
    <section className="hero">
      <div className="heroCopy">
        <h1>Give agents the context they need.</h1>
        <p>Compile large documents into cited, token-efficient context. Recover any section when the task needs more evidence.</p>
        <div className="actions"><Link className="button primary" href="/workspace?demo=1">Run the handbook demo</Link><Link className="button" href="/workspace">Open workspace</Link></div>
        <p className="localNote"><span className="statusDot" /> Local compilation · No API key required</p>
      </div>
      <div className="artifact">
        <div className="artifactTop"><span><Terminal size={16} /> Compilation preview</span><span className="mono">sample.md</span></div>
        <div className="artifactBody">
          <div className="previewTask"><span>Task</span><p>What are the mandatory security checks before deploying a production API?</p></div>
          <div className="previewOutput"><div className="sourceTag">S1 · Engineering Handbook</div><h2>Production API deployment security checks</h2><p>Before deploying a production API, complete all four mandatory security gates. Run the dependency and container vulnerability scans and resolve every critical finding. Pass the automated secret scan.</p></div>
          <div className="artifactFoot"><ListTree size={17} /> Open the demo to inspect the full recovery manifest.</div>
        </div>
      </div>
    </section>
    <section className="pipeline"><h2>From documents to evidence</h2>
      <div className="pipelineRow">
        <div><FileText /><h3>Ingest</h3><p>Convert PDFs, Office files, Markdown, and code into structured text.</p></div>
        <div><ScanSearch /><h3>Rank</h3><p>Use BM25 and optional local embeddings to find evidence for each task facet.</p></div>
        <div><Layers3 /><h3>Compile</h3><p>Assemble cited excerpts and count the full Markdown against your token ceiling.</p></div>
        <div><Braces /><h3>Recover</h3><p>Expand an omitted section in the workspace or through the local MCP server.</p></div>
      </div>
    </section>
    <LandingBenchmark />
    <footer className="landingFooter"><Link href="/mcp">MCP setup</Link>{process.env.CC_GITHUB_URL && <a href={process.env.CC_GITHUB_URL}>GitHub</a>}</footer>
  </main>;
}
