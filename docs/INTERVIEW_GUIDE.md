# Interview guide

**Thirty-second explanation.** Context Compiler treats context as a constrained resource. It converts documents to Markdown, ranks heading-aware chunks for each part of a task, and greedily packs them under an exact serialized token budget. The output carries citations and a manifest identifying everything it left out. An agent can recover a section through MCP or HTTP. The project tests evidence recovery against fixed ground truth without needing a model key.

| Question | Answer |
| --- | --- |
| 1. Why context engineering? | Attention and input tokens are limited. Fetching relevant evidence compresses the prompt and lets the model focus on the task. |
| 2. What does compilation take? | Document IDs, task text, a token ceiling, and a retrieval strategy. |
| 3. What does compilation return? | Markdown with source citations, selected records, an omitted manifest, and measured analytics. |
| 4. How does BM25 rank evidence? | It combines inverse document frequency, saturating term frequency, and chunk length normalization. |
| 5. Why favor headings? | A heading often contains specific vocabulary absent from the body. Its extra term occurrence boosts relevant sections without changing the source text. |
| 6. How does the index handle identifiers? | Tokenization retains underscore and hyphen compounds and indexes their component terms too. |
| 7. How does it handle multilingual text? | Unicode normalization and case folding are general. CJK runs use bigrams. Devanagari vowel signs can remain attached to their words. |
| 8. How are tables preserved? | A pipe table is a block. Oversized tables split preferentially between rows and repeat a small header. |
| 9. What happens to code fences? | Heading detection ignores their contents. Large fences split and repeat valid opening and closing markers when size permits. |
| 10. Why hybrid ranking? | Exact terms and semantic proximity catch different passages. The implementation fuses their ranks instead of assuming score scales agree. |
| 11. How does cosine scoring work? | Sentence vectors are normalized. A dot product then equals cosine similarity. |
| 12. What if the model cannot load? | BM25 still runs. Hybrid mode can add character-trigram overlap, which remains a lexical signal. |
| 13. How does the selector compute marginal value? | It weighs relevance, novel matched terms, newly covered facets, section diversity, and length. |
| 14. Why stop with an unfilled budget? | Extra evidence with weak marginal value increases input cost and can distract the model. |
| 15. Where is the budget enforced? | The compiler reassembles every tentative Markdown with ordered citations and counts the complete string. |
| 16. How is the manifest accounted for? | It has a separately measured JSON token count. Callers pass only the Markdown as model evidence. |
| 17. Why can naive RAG fail? | Global top-k can overrepresent one facet, repeat similar excerpts, and discard evidence needed for a compound task. |
| 18. How can an agent recover a miss? | The manifest supplies a stable chunk ID, heading, relevance, preview, and omission reason. Expand by chunk ID retrieves the text. |
| 19. What stabilizes chunk identity? | The document identity, content and converted structure, chunk ordinal, and tokenizer settings deterministically identify that version. |
| 20. What makes MCP independent of HTTP? | Both call the same services over SQLite. MCP uses its official stdio transport and a separate local library. |
| 21. How is file access bounded? | The tool validates relative paths beneath an explicit root, rejects link traversal and sensitive filenames, and caps imports. |
| 22. How does LangGraph manage control flow? | A typed state carries the query plan, evidence, gaps, IDs, and answer through an explicit bounded graph. |
| 23. What are the cooperating roles? | Planner sets facets, Retrieval operates on the corpus, and Verification assesses gaps and checks cited claims. |
| 24. How are model loops bounded? | The graph has a deadline, expansion count, recursion limit, per-call timeout, and cumulative estimated token reservations. |
| 25. What does verification prove? | It verifies citation IDs and quote occurrence deterministically. A model separately evaluates entailment, which can still be wrong. |
| 26. How is memory kept trustworthy? | Generated summaries have a distinct type and expiry. A durable fact needs user approval and exact source text. |
| 27. Why SQLite? | It provides transactions, indexing, persistence, and WAL with no separate database service. |
| 28. What do offline evaluations measure? | Retrieval precision, annotated evidence recall, evidence completion or abstention, tokens, runtime, and estimated cost. |
| 29. What trade-off did iterative recovery show? | It matched coverage-aware completion in the measured suite and used fewer tokens at the two lower budgets. Targeted searches added latency. |
| 30. What dominates scaling? | Normalization and postings cost O(T). Candidate ordering is O(N log N), with repeated ordering and BPE reserialization during greedy packing. A persistent index and bounded candidates would reduce repeated work. |
| 31. How are model baselines kept comparable? | Prove uses the same provider, model, task, and generation configuration for both variants and explicitly rejects an oversized full baseline. |
| 32. What happens if an agent process restarts? | Its committed trace is readable. Its in-memory execution ends, so the API reports the previous running job as interrupted. |
