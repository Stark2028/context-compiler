# Context Compiler

**Budgeted evidence retrieval and recovery for AI agents.**

Context Compiler turns a document collection and a task into cited Markdown under a strict token ceiling. Every omitted section remains addressable by chunk ID, so an agent can retrieve more evidence when it needs it. Ingestion, retrieval, compilation, and evaluation run without a model API key.

[![Verify](https://github.com/Stark2028/context-compiler/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Stark2028/context-compiler/actions/workflows/ci.yml)

[Live demo](https://context-compiler-stark2028.vercel.app/) · [Technical audit](docs/TECHNICAL_AUDIT.md) · [Benchmark results](benchmarks/results/latest.json) · [MCP setup](docs/MCP_SETUP.md)

## Try the handbook demo

The hosted pilot uses Next.js on Vercel and FastAPI with SQLite on AWS Lightsail. With demo credentials, [sign in](https://context-compiler-stark2028.vercel.app/api/settings), then [run the handbook demo](https://context-compiler-stark2028.vercel.app/workspace?demo=1). The bundled, fictional engineering handbook produced **214 tokens against a 640-token ceiling** in the live verification. Expand an omitted section to see its source text, or export the compiled Markdown and recovery manifest.

![Context Compiler workspace showing the handbook, cited Markdown, token analytics, and omitted sections](docs/images/workspace.png)

The local quickstart provides the same compiler workflow without hosted credentials. Hosted Agent and Prove require a configured model provider and operator access.

## How it works

```mermaid
flowchart LR
    A[Documents] --> B[Validate and convert]
    B --> C[(SQLite chunks)]
    C --> D[Rank evidence]
    Q[Task and token ceiling] --> D
    D --> E[Pack and recount Markdown]
    E --> F[Cited context]
    E --> G[Recovery manifest]
    G --> H[Expand by chunk ID]
    C --> H
```

1. **Ingest.** Convert supported PDF, Office, text, and source files into heading-aware chunks. Store stable IDs, source locations, and content hashes in SQLite.
2. **Retrieve.** Rank candidates with BM25. Hybrid modes combine lexical ranking with character-trigram overlap or optional local Sentence Transformers embeddings.
3. **Compile.** Select evidence by relevance and task coverage, restore source order, and recount the serialized Markdown with headings and citations against the requested ceiling. The separately counted manifest stays out of the Markdown context.
4. **Recover.** Fetch omitted or partially included evidence by chunk ID. The optional LangGraph agent uses a shared evidence ceiling across its initial compilation and recovery steps, then records its execution and source quote checks.

[Architecture](docs/ARCHITECTURE.md) · [Retrieval and packing algorithms](docs/ALGORITHMS.md) · [Agent and evaluation trade-offs](docs/INTERVIEW_GUIDE.md)

## Benchmarks

The checked-in benchmark covers **10 annotated cases, six methods, and three ceilings** of 256, 512, and 1,024 tokens. Completion means finding all annotated evidence or correctly abstaining when the corpus lacks an answer. These measurements cover evidence retrieval and packing. Generated answer accuracy and provider costs require separate evaluation.

| Strategy at the 512-token ceiling | Evidence completion | Mean context tokens | Reduction vs. full input |
| --- | ---: | ---: | ---: |
| Full input baseline | 8/10 | 2,927.0 | 0.0% |
| Naive truncation | 1/10 | 512.0 | 82.5% |
| BM25 | 9/10 | 414.6 | 85.8% |
| Hybrid with trigrams | 9/10 | 437.0 | 85.1% |
| Coverage-aware | 9/10 | 226.2 | 92.3% |
| Iterative recovery | 9/10 | 185.9 | 93.6% |

Coverage-aware compilation matched BM25 on completion while using about **45% fewer context tokens** on average. The [evaluation guide](docs/EVALUATIONS.md) explains the dataset, abstention cases, and recovery checks. [Measured JSON](benchmarks/results/latest.json) · [CSV](benchmarks/results/latest.csv)

## Run locally

Use Python 3.12 and Node.js 22. Run these commands from the repository root on macOS or Linux.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install pip==26.3
python -m pip install -e './backend[test]'
python scripts/prepare_tokenizer.py
npm --prefix frontend ci
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

<details>
<summary>Windows PowerShell setup</summary>

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pip==26.3
.\.venv\Scripts\python.exe -m pip install -e './backend[test]'
.\.venv\Scripts\python.exe scripts\prepare_tokenizer.py
npm.cmd --prefix frontend ci
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

</details>

In a second terminal, run <code>npm --prefix frontend run dev</code> (<code>npm.cmd</code> on PowerShell). Open the [local workspace](http://localhost:3000) or the [FastAPI endpoint docs](http://127.0.0.1:8000/docs). The tokenizer bootstrap fetches a hash-verified vocabulary once. Without it, compilation uses a labeled conservative UTF-8 byte bound.

To verify the backend, rebuild the frontend, and reproduce the published evaluation locally, use the same virtual environment.

```bash
python -m pytest backend/tests
python -m benchmarks.run_benchmarks
npm --prefix frontend run build
```

With both services running, install Chromium with <code>python -m playwright install chromium</code> and run <code>python -m pytest tests/e2e</code>. The model-mode browser case requires an operator token and a configured model stub. The audited release passed **35 backend tests** and **3 Chromium cases** with a loopback model stub. [Technical audit](docs/TECHNICAL_AUDIT.md) · [CI workflow](.github/workflows/ci.yml)

## Agent and MCP integrations

- **Local MCP.** Use the stdio server to import, search, compile, and recover documents from an operator-managed directory. Choose <code>compile_markdown</code> for a budgeted text-only response. Choose <code>compile_context</code> when the caller also needs structured metadata and the manifest. [Configure Codex or another MCP client](docs/MCP_SETUP.md)
- **Model workflows.** Prove compares full and compiled evidence using the same model settings. Agent runs a bounded LangGraph workflow for planning, retrieval, recovery, and verification. Both require server-side provider configuration and an independent operator token. [Environment options](.env.example)

## Deployment and limits

<code>docker compose up --build</code> defines a local stack with loopback ports and a persistent SQLite volume. For hosted deployments, set <code>CC_BACKEND_URL</code> at frontend build time and configure <code>CC_ORIGINS</code>, <code>CC_ALLOWED_HOSTS</code>, and secure cookies on the backend. The Vercel pilot forwards same-origin API requests to an authenticated TLS ingress. [Compose configuration](docker-compose.yml) · [Implementation status](docs/IMPLEMENTATION_STATUS.md)

The pilot is a single-instance deployment. Document sessions use HttpOnly cookies and SQLite. Model runs use in-process scheduling with persisted traces. Tenant identity, durable job execution, and sandboxed conversion workers are required for a broader rollout. Image-only PDFs require OCR before upload. [Remaining production work](docs/TECHNICAL_AUDIT.md#remaining-limitations-and-production-changes)

## License and attribution

MIT-licensed. The implementation, sample handbook, and benchmark dataset were authored independently, inspired by the original Context Compiler project and the OpenAI × NamasteDev hackathon. [License](LICENSE) · [Original project](https://github.com/shenba1712/context-compiler) · [Hackathon](https://namastedev.com/hackathon) · [Colligence Research](https://colligence.in/)
