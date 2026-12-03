# Implementation status

## Plan

1. Set up FastAPI and Next.js, review upstream, and establish the development toolchain.
2. Build ingestion, durable document storage, exact budgeting, retrieval, and recovery. Verify with core tests.
3. Connect the dark workspace and landing demonstration to the API. Add the hybrid backend and MCP tools.
4. Build the bounded model workflows, memory, evaluations, and packaging. Verify and record results.

## Implemented and verified

| Phase | Delivered |
| --- | --- |
| Foundation | FastAPI and Next.js, SQLite, lockfile, setup commands and documented toolchain |
| Core compiler | Validated document conversions, stable chunk IDs, BM25, strict serialized token packing, citations, and section recovery |
| Interface | Landing demo, three-panel workspace, real analytics, Markdown and JSON exports, Prove, Agent, evaluations, memory, MCP, and settings |
| Advanced retrieval | Coverage-aware selection, weighted lexical and secondary ranking, and an optional local embedding adapter |
| MCP | Official stdio server with seven tools and an end-to-end SDK round trip |
| Model workflows | Bounded LangGraph orchestration, recovery, cancellation, persisted traces, exact source quote checks, and SQLite memory |
| Evaluations | Ten annotated cases, six modes, three budgets, recorded JSON and CSV, and a browser dashboard |
| Packaging | Dockerfiles, Compose, a GitHub Actions workflow, and a Windows guide |

The audited backend suite passed 35 tests, including text PDF conversion, memory isolation, mocked model calls, strict evidence limits, and real MCP stdio. The Next.js 16.4.5 production build passed. Three Playwright tests passed in Chromium, including operator unlock, Agent, and Prove through a loopback model stub. Docker Compose configuration validated locally. [Technical audit](TECHNICAL_AUDIT.md)

## Hosted pilot

Vercel serves the Next.js frontend. An AWS Lightsail instance in Mumbai runs FastAPI behind Nginx over TLS, with SQLite on the instance disk and a systemd timer for certificate renewal. The demo API requires authentication. [Live demo](https://context-compiler-stark2028.vercel.app/)

On December 3, 2026, authenticated checks through the Vercel URL passed for handbook ingestion, Markdown upload, document isolation, BM25 search, compilation, omitted-section recovery, and deletion. Compilation used 214 tokens of a 640-token ceiling and returned 29 recovery entries. A fresh evaluation ran 10 cases across six methods and three budgets. A browser check confirmed that the handbook demo rendered cited Markdown and the evaluations chart loaded. AWS HTTPS health returned 200 and anonymous API requests returned 401. The hosted pilot runs without a model provider.

## Environment and remaining work

- The Docker CLI is present. The Docker engine is offline, so container startup could not be verified.
- Prove and Agent were tested with mocked model responses. Live provider calls, a downloaded semantic model, and remote telemetry export remain unverified.
- SQLite is the implemented persistence backend. PostgreSQL/pgvector, resumable graph jobs, OCR, and generalized model answer benchmarks are deferred.
- The upstream README and repository license label, Colligence site, and hackathon showcase were accessible. The upstream architecture file, standalone license text, source tree, and live demo remained inaccessible across fetch attempts. The implementation was independently authored.
- The frontend uses Tailwind with local native React controls. The npm cache supplied compatible packages after the network registry failed.
