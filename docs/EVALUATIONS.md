# Evaluation methodology

Run the fixed suite with:

~~~powershell
.\.venv\Scripts\python.exe -m benchmarks.run_benchmarks --budgets 256 512 1024
~~~

The dataset pairs ten questions with annotated evidence from the fictional handbook and operations appendix. It includes single facts, a two-part deployment procedure, multi-document synthesis, technical identifiers, tables, and two unanswerable queries. All source documents and annotations are MIT-licensed.

Each case runs six methods. The full baseline reads all 2,927 source tokens. The naive baseline fills the available window from document order, including citation overhead. BM25, hybrid, and coverage-aware modes use the production compiler. Iterative recovery gives 60% of the ceiling to an initial compile and uses the rest to search uncovered facets and append omitted evidence.

Precision measures the share of delivered chunks that contain annotated evidence. Recall measures how many expected evidence fragments arrived. A case completes when all fragments arrive or an unanswerable query returns zero chunks. Citation validity is covered by integration tests. Completion is a retrieval measurement. With a configured model, run Prove to record provider usage, response latency, and source quote validity on a selected task.

## Measured results at 512 tokens

| Strategy | Completion | Evidence recall | Mean context tokens | Mean reduction |
| --- | ---: | ---: | ---: | ---: |
| Full document | 80% | 80% | 2,927.0 | 0.0% |
| Naive truncation | 10% | 10% | 512.0 | 82.5% |
| BM25 | 90% | 90% | 414.6 | 85.8% |
| Hybrid with trigrams | 90% | 90% | 437.0 | 85.1% |
| Coverage-aware | 90% | 90% | 226.2 | 92.3% |
| Iterative recovery | 90% | 90% | 185.9 | 93.6% |

The coverage-aware policy matched BM25 on completion at all three budgets and used fewer tokens at each budget. At 512 tokens, it averaged 10.99 ms versus 7.80 ms for BM25. Iterative recovery added further latency, used fewer tokens at the 256- and 512-token ceilings, and restored required evidence in three cases at 256 tokens. The compressed retrieval methods struggled with the adjacent unanswerable query about a lunar data center because its production API vocabulary matched relevant-looking sections. The full baseline includes all evidence on answerable cases and loses both abstention cases under this scoring rule. Those two cases explain its 80% score.

The charts and export include latency and estimated input cost at the configured price. Latency depends on hardware and corpus size. The reported run used cl100k_base and the no-key character-trigram fallback. The paid-model answer comparison and local embedding model quality were outside this run.

[Measured JSON](../benchmarks/results/latest.json) · [Measured CSV](../benchmarks/results/latest.csv)
