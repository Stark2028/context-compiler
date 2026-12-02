# Context Compiler

**Intelligent context engineering for AI agents.** Select evidence from large documents, compile it under a token ceiling, and recover any omitted section later. The core compiler and evaluation suite run without an LLM API key.

## Start on Windows

From the repository root in PowerShell:

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pip==26.3
.\.venv\Scripts\python.exe -m pip install -e './backend[test]'
.\.venv\Scripts\python.exe scripts\prepare_tokenizer.py
npm.cmd --prefix frontend ci
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
~~~

In a second terminal:

~~~powershell
npm.cmd --prefix frontend run dev
~~~

Open [the app](http://localhost:3000) and choose **Run the handbook demo**. The demo imports the fictional Northstar engineering handbook, compiles a deployment question at 640 tokens, and shows measured savings and omitted evidence. Expand a section or export the output. See [Swagger](http://127.0.0.1:8000/docs) for HTTP endpoints.

The vocabulary bootstrap downloads tiktoken's hash-verified encoding once into the project cache. Compilation reads the cache without contacting the registry. Without a verified local vocabulary the compiler switches to a labeled conservative UTF-8 byte bound. The tokenizer and chunker revision affect new chunk IDs and budget accounting. Re-upload existing files after changing the encoding or chunk size.

## Architecture

~~~mermaid
flowchart LR
    Source[Web upload or MCP import] --> Convert[Validate and convert]
    Convert --> SQLite[(SQLite)]
    SQLite --> Chunk[Heading-aware chunks]
    Task[Task and token ceiling] --> Rank[BM25 and optional embeddings]
    Chunk --> Rank
    Rank --> Pack[Coverage-aware selection]
    Pack --> Text[Cited Markdown]
    Pack --> Manifest[Recovery manifest]
    Manifest --> Expand[Expand by chunk ID]
    Text --> Workflows[Prove or LangGraph agent]
    Expand --> Workflows
    Workflows --> Trace[Trace and memory]
~~~

- **Ingestion** converts PDF, DOCX, XLSX, PPTX, CSV, HTML, Markdown, TXT, JSON, and common source formats. The backend hashes bytes with SHA-256, caches conversions, and records Markdown line ranges and PDF pages.
- **Retrieval** uses a deterministic BM25 index, with optional local Sentence Transformers cosine similarity and reciprocal rank fusion. Without embeddings, hybrid modes can use character-trigram overlap. This secondary signal handles spelling variants and is lexical.
- **Compilation** implements truncation, BM25, hybrid, and greedy coverage-aware strategies. It restores source order and measures the exact Markdown sent as context with headings, citations, and instructions. The manifest has its own token count and stays outside the advertised Markdown budget.
- **Prove** compares model responses to full and compiled evidence with identical generation settings. It reports provider usage where available, estimated input cost, per-call latency, and exact source quote checks.
- **Agent** runs planner, retrieval, and verification roles in one LangGraph workflow with limits, recovery, cancellation, and a persisted timeline. The single-pass baseline skips recovery and model-based verification.
- **Memory** persists tasks, generated summaries, retrieved evidence, and approved exact excerpts in SQLite. Every HTTP lookup is scoped to the browser's session cookie.
- **MCP** exposes validated local import, list, metadata, search, compile, and expansion tool schemas using the official Python SDK.
- **Evaluations** compare six strategies against annotated evidence and abstention cases. The browser dashboard loads measured JSON, reruns the suite, and exports JSON or CSV.

The frontend uses Next.js, React, TypeScript, Tailwind CSS, Lucide, and Recharts. Accessible native controls use local components. The service uses Python 3.12, FastAPI, Pydantic, MarkItDown, pypdf, tiktoken, LangGraph, and SQLite. See [Architecture](docs/ARCHITECTURE.md), [Algorithms](docs/ALGORITHMS.md), and the [Technical audit](docs/TECHNICAL_AUDIT.md).

## Optional model modes

Copy the environment template to .env at the repository root. Set CC_LLM_API_KEY and CC_LLM_MODEL. Generate an independent operator token with the command below and set CC_MODEL_ACCESS_TOKEN. Restart the backend, then unlock Prove or Agent with the operator token. API clients can present the operator token as an Authorization bearer credential. The provider key stays server-side. Use an HTTPS OpenAI-compatible API root for CC_LLM_BASE_URL or a local loopback HTTP stub. Set CC_LLM_CONTEXT_WINDOW and CC_LLM_OUTPUT_LIMIT to match the model. Prove and Agent send requested evidence to the configured provider. Actual model usage can differ from local estimates. [.env.example](.env.example)

~~~powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
~~~

Set CC_INPUT_PRICE in USD per million input tokens, or change the workspace estimate under Settings. To use local semantic embeddings, install pip install -e './backend[semantic]' and set CC_EMBEDDING_MODEL to an already downloaded local Sentence Transformers folder. Configure CC_TOKENIZER for the desired tiktoken encoding. See the environment template for data storage and CORS.

For metadata-only OTLP export, install the backend telemetry extra and set OTEL_EXPORTER_OTLP_TRACES_ENDPOINT. Langfuse accepts the same spans when LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, and the matching LANGFUSE_BASE_URL are set. [Langfuse OTLP setup](https://langfuse.com/integrations/native/opentelemetry)

## Verify and benchmark

~~~powershell
.\.venv\Scripts\python.exe -m pytest backend/tests
.\.venv\Scripts\python.exe -m benchmarks.run_benchmarks
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe -m playwright install chromium
# Run the backend and frontend as above before running the browser suite.
.\.venv\Scripts\python.exe -m pytest tests/e2e
~~~

The bundled dataset and handbook are original and MIT-licensed. The evaluation uses ten cases and budgets of 256, 512, and 1,024 tokens for five compressed methods, with the full document baseline alongside them. It checks human-annotated source fragments and correct abstention. The [evaluation guide](docs/EVALUATIONS.md) explains the weakest cases and how to read the [measured JSON](benchmarks/results/latest.json) and [CSV](benchmarks/results/latest.csv). [Interview notes](docs/INTERVIEW_GUIDE.md) cover trade-offs and complexity.

At the 512-token ceiling, coverage-aware selection completed 9 of 10 cases with 226.2 tokens on average, a 92.3% reduction from the 2,927-token full input. BM25 also completed 9 cases, averaging 414.6 tokens. For the built-in deployment task, the compiler selected the two relevant handbook sections and used 214 of 640 budgeted tokens.

## Connect Codex

Install Python dependencies as above and follow [MCP setup](docs/MCP_SETUP.md) for the Windows TOML configuration and round-trip test. The web server is optional for MCP. Its local library has its own document identifiers.

## Deploy

~~~powershell
docker compose up --build
~~~

Compose exposes port 3000 for the app and 8000 for Swagger on loopback and uses a named volume for SQLite. To deploy the API alone, build using the repository root as the Docker build context and backend/Dockerfile. Mount persistent storage at /var/lib/context-compiler. Use a private deployment with TLS and an authenticated ingress. Set CC_COOKIE_SECURE=1 behind HTTPS and add the exact frontend origin to CC_ORIGINS.

For Vercel, select frontend as the project root and set CC_BACKEND_URL at build time to the trusted backend origin. Set CC_ORIGINS to include the frontend origin and CC_ALLOWED_HOSTS to include the backend hostname. Confirm deployment limits for upload sizes and the timeout for Prove requests. The Next.js rewrite keeps browser API calls same-origin and forwards the session cookie. Configure CC_GITHUB_URL on the frontend to display a repository link.

## Security and limitations

The local workspace uses an opaque HttpOnly session cookie and SQLite. Multipart requests, individual documents, conversion time, Office archive expansion, PDF pages, and agent calls are bounded. Conversion runs in a subprocess. Raw uploads are discarded after conversion. MCP imports are confined to a dedicated directory, with symlinks and sensitive filenames denied. The app renders user content as plain text. Provider keys and document bodies stay out of request and tool logs by default.

Use an authenticated ingress for shared deployments. Model prompts treat excerpts as untrusted, and verification checks citations and quotes. Semantic entailment still depends on the configured model. Image-only PDFs require OCR before upload, and conversion may lose layout. Full manifest size grows with the corpus. The API uses SQLite and single-process model orchestration. Shared durable job workers, PostgreSQL/pgvector, and resumable graph checkpoints are future work. Trace events are durable, while restarting the process ends active runs. Provider and deployment test status is recorded in [Implementation status](docs/IMPLEMENTATION_STATUS.md).

## Attribution

Inspired by the [original Context Compiler project](https://github.com/shenba1712/context-compiler) and the [OpenAI × NamasteDev hackathon](https://namastedev.com/hackathon). This implementation, sample handbook, and dataset were written independently. The project explores the six systems engineering pillars described by [Colligence Research](https://colligence.in/). See [LICENSE](LICENSE).
