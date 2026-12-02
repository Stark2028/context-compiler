import argparse
import csv
import hashlib
import json
import statistics
import tempfile
import time
from pathlib import Path

from backend.app.models import CompileRequest
from backend.app.models import IngestOptions
from backend.app.config import PRICE
from backend.app.service import DEMO_FILE, citation, compile_context, ingest
from backend.app.storage import Store, now
from backend.app.tokens import count, tokenizer_name

HERE = Path(__file__).resolve().parent
DATASETS = HERE / "datasets"
RESULTS = HERE / "results"
METHODS = ("full", "naive", "bm25", "hybrid", "coverage", "recovery")


def aggregate(rows):
    groups = []
    for budget in sorted({r["budget"] for r in rows}):
        for method in METHODS:
            group = [r for r in rows if r["method"] == method and r["budget"] == budget]
            if not group:
                continue
            fields = ["precision", "recall", "complete", "token_reduction", "tokens", "latency_ms", "cost"]
            groups.append({"budget": budget, "method": method, "cases": len(group),
                           **{field: round(statistics.mean(r[field] for r in group), 8) for field in fields},
                           "recovery_successes": sum(r["recovered"] for r in group)})
    return groups


def evidence_matches(parts, expected, documents):
    found, relevant = set(), set()
    for i, (chunk, content) in enumerate(parts):
        for j, (document, heading, needle) in enumerate(expected):
            if (chunk.document_id == documents[document]["id"] and chunk.heading.endswith(heading)
                    and needle.casefold() in content.casefold()):
                found.add(j)
                relevant.add(i)
    return found, relevant


def run(budgets=(256, 512, 1024)):
    cases_file = (DATASETS / "cases.json").read_bytes()
    cases = json.loads(cases_file)
    rows = []
    backends = set()
    with tempfile.TemporaryDirectory(prefix="cc-eval-") as temporary:
        store = Store(Path(temporary) / "eval.sqlite")
        documents = {}
        for label, file in [("handbook", DEMO_FILE), ("appendix", DATASETS / "operations.md")]:
            doc = ingest(store, "benchmark", file.name, file.read_bytes(), IngestOptions(size=180, overlap=0))
            documents[label] = doc
        doc_ids = [doc["id"] for doc in documents.values()]
        docs, chunks = store.corpus("benchmark", doc_ids)
        chunks_by_id = {c.chunk_id: c for c in chunks}
        original = count("\n\n".join(doc["markdown"] for doc in docs))
        for budget in budgets:
            for case in cases:
                expected = case["expected"]
                for method in METHODS:
                    start = time.perf_counter()
                    initial_found = set()
                    parts = []
                    if method == "full":
                        parts = [(c, c.content) for c in chunks]
                        tokens = count("\n\n".join(doc["markdown"] for doc in docs))
                    else:
                        initial_budget = max(32, budget * 3 // 5) if method == "recovery" else budget
                        request = CompileRequest(document_ids=doc_ids, query=case["query"], token_budget=initial_budget,
                                                 retrieval_mode="coverage" if method == "recovery" else method)
                        result = compile_context(store, "benchmark", request, persist=False, corpus=(docs, chunks))
                        backends.add(result["retrieval_backend"])
                        selected = {item["chunk_id"] for item in result["selected"]}
                        parts = [(chunks_by_id[item["chunk_id"]], item.get("included_excerpt",
                                  chunks_by_id[item["chunk_id"]].content)) for item in result["selected"]]
                        markdown = result["markdown"]
                        if method == "recovery":
                            initial_found, _ = evidence_matches(parts, expected, documents)
                            queries = [f["text"] for f in result["facets"] if not f["covered"]]
                            for query in queries:
                                sub = request.model_copy(update={"query": query, "token_budget": budget})
                                candidate = compile_context(store, "benchmark", sub, persist=False, corpus=(docs, chunks))
                                for item in candidate["selected"]:
                                    chunk = chunks_by_id[item["chunk_id"]]
                                    if item["chunk_id"] in selected:
                                        continue
                                    label = len(parts) + 1
                                    extra = citation(chunk, label, item["document_name"])
                                    attempt = f"{markdown}\n\n{extra}".strip()
                                    if count(attempt) <= budget:
                                        selected.add(item["chunk_id"])
                                        parts.append((chunk, chunk.content))
                                        markdown = attempt
                                        break
                        tokens = count(markdown)
                    found, relevant = evidence_matches(parts, expected, documents)
                    complete = len(found) == len(expected) if expected else not parts
                    rows.append({
                        "case": case["id"], "budget": budget, "method": method, "tokens": tokens,
                        "precision": len(relevant) / len(parts) if parts else int(not expected),
                        "recall": len(found) / len(expected) if expected else int(not parts),
                        "complete": int(complete), "token_reduction": round((1 - tokens / original) * 100, 4),
                        "latency_ms": round((time.perf_counter() - start) * 1000, 3),
                        "cost": tokens * PRICE / 1e6,
                        "recovered": int(method == "recovery" and len(found) > len(initial_found) and bool(complete)),
                        "expected": len(expected), "found": len(found),
                    })
    return {"created": now(), "protocol_version": 2, "tokenizer": tokenizer_name(), "price_per_million": PRICE,
            "original_tokens": original,
            "case_file_sha256": hashlib.sha256(cases_file).hexdigest(),
            "sources": [{"name": doc["name"], "sha256": doc["sha256"]} for doc in docs],
            "retrieval_backends": sorted(backends),
            "dataset_size": len(cases), "rows": rows, "summary": aggregate(rows),
            "methodology": "Offline exact evidence checks. Completion measures evidence coverage or correct abstention, not generated answer accuracy."}


def save(result):
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "latest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    with (RESULTS / "latest.csv").open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(result["rows"][0]))
        writer.writeheader()
        writer.writerows(result["rows"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the no-API-key evidence benchmark.")
    parser.add_argument("--budgets", nargs="+", type=int, default=[256, 512, 1024])
    args = parser.parse_args()
    if len(args.budgets) > 8 or not all(64 <= budget <= 32000 for budget in args.budgets):
        parser.error("Use one to eight budgets between 64 and 32000 tokens.")
    results = run(tuple(sorted(set(args.budgets))))
    save(results)
    for item in results["summary"]:
        print(f"{item['budget']:>5} {item['method']:<10} completion={item['complete']:.0%} "
              f"recall={item['recall']:.0%} tokens={item['tokens']:.1f} ms={item['latency_ms']:.2f}")
