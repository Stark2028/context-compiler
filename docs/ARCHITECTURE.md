# Architecture

The HTTP and stdio transports share a Python service layer. Each transport validates input and establishes an owner before the service accesses storage. The HTTP owner is a random browser session cookie. MCP uses its own trusted local owner. Only MCP accepts a relative import path.

| Module | Responsibility |
| --- | --- |
| ingestion | Verify byte signatures and extensions, convert in a timed subprocess |
| storage | Manage SQLite schema, document snapshots, stable chunks, and deletion |
| chunking | Preserve Markdown structure and converted source locations |
| retrieval | Score evidence with inverted-index BM25, trigrams, or local embeddings |
| service | Rank, deduplicate, budget, assemble, and meter context |
| workflow | Compare evidence strategies or run the bounded model graph |
| workflow_api | Run control, durable traces, and memory endpoints |
| evaluation_api | Load measured artifacts or rerun fixed offline cases |

## Storage and isolation

Documents reference a versioned conversion key derived from the format and content hash. A transaction commits a document and its chunks together. The same upload and chunk options return an existing record for the owner. SQLite WAL permits concurrent reads. A compilation reads its requested corpus in a single transaction. The browser's cookie is a bearer capability. Use an authenticated ingress for a shared deployment.

Expansions resolve a stable chunk ID through the owning document. Source deletion removes the chunks and their linked facts, clears owner history and runs that could reference deleted content, and garbage-collects unused conversions. Persisted model summaries remain separate from verified source excerpts. Expiring memory can be reused across process restarts for the same browser.

## Model execution

Planner derives task facets. Retrieval obtains compiled evidence and uses search plus expand during a bounded recovery loop. Verification checks that every supplied source label resolves and that each quote appears in that source. A model then assesses entailment against the verified quotes. The final response carries claim-level source references. A failed quote or entailment check reduces the answer rather than replacing evidence with invented material.

Runs use process-local tasks and pollable SQLite snapshots. The polling endpoint reads a committed timeline by run ID. Cancellation interrupts asynchronous provider work. Deleting a source also cancels the owner's active agents and clears their run snapshots. Calls to SQLite and the compiler use bounded thread waits. A timeout cannot terminate an already-running CPU thread.

An Agent run shares one Markdown evidence ceiling across compilation and recovery. Recovery-enabled runs reserve 40% for later evidence and count each proposed append, including citation metadata. The provider separately checks the serialized prompt against the configured window and reserves an estimated input plus completion allowance for each attempt. Transient errors use bounded exponential backoff. Reported usage is tracked when available.

A model execution route requires a separate operator credential. Browser unlock issues a short-lived HttpOnly proof bound to the existing session. The HTTP server validates allowed Host and Origin values and caps upload, retrieval, comparison, and benchmark concurrency.

## Deployment trade-offs

The SQLite store uses a thin connection and query boundary. It is implemented and tested for SQLite. For multi-replica deployment, a PostgreSQL adapter and durable queue would replace the in-process scheduler. Scale retrieval with a persistent inverted index and approximate vector search before adding replicas. The optional local embedding model scores chunks in a single process and caches normalized vectors in SQLite.
