import io
import json

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from backend.app.chunking import chunk_document
from backend.app.ingestion import IngestError, convert, signature
from backend.app.main import create_app
from backend.app.models import CompileRequest, IngestOptions
from backend.app.retrieval import BM25, rank, terms
from backend.app.service import DEMO_FILE, DEMO_QUERY, compile_context, ingest
from backend.app.storage import Store
from backend.app.tokens import count, prefix


@pytest.fixture
def corpus(tmp_path):
    store = Store(tmp_path / "test.sqlite")
    doc = ingest(store, "owner", DEMO_FILE.name, DEMO_FILE.read_bytes(), IngestOptions())
    return store, doc


@pytest.mark.parametrize("text", ["hello world", "हिंदी पाठ", "中文内容", "👋🏽 hello", "<|endoftext|>"])
def test_token_prefix(text):
    for size in range(count(text) + 1):
        cut = prefix(text, size)
        assert text.startswith(cut)
        assert count(cut) <= size


def test_chunking():
    assert chunk_document("doc", "", IngestOptions()) == []
    table = "| SKU | quantity |\n| --- | --- |\n" + "\n".join(f"| item-{i:03d} | {i} |" for i in range(170))
    fence = chr(96) * 3
    text = f"# Root\n## Inventory\n{table}\n\n{fence}python\n# inside fence\nprint(1)\n{fence}\n\n" + "अनुच्छेद 日本語 " * 400
    options = IngestOptions(size=96, overlap=14)
    chunks = chunk_document("doc", text, options)
    assert chunks == chunk_document("doc", text, options)
    assert all(c.token_count <= 96 and c.heading == "Root / Inventory" for c in chunks)
    assert all(c.source_location["line_start"] <= c.source_location["line_end"] for c in chunks)
    assert all("SKU" in c.content for c in chunks if "item-" in c.content)
    assert "item-169" in "".join(c.content for c in chunks)
    assert any("# inside fence" in c.content for c in chunks)


def test_conversion():
    assert "| west | 42 |" in convert(".csv", b"region,total\nwest,42")
    assert '"flag": true' in convert(".json", b'{"flag":true}')
    assert "## Test" in convert(".html", b"<html><body><h2>Test</h2><p>Meaning.</p></body></html>")
    with pytest.raises(IngestError):
        convert(".json", b"{broken")
    with pytest.raises(IngestError):
        signature("pretend.pdf", b"ordinary text")
    with pytest.raises(IngestError):
        signature("fake.docx", b"ordinary text")
    with pytest.raises(IngestError):
        signature("binary.txt", b"\x00\x01")
    blank = io.BytesIO()
    pdf = PdfWriter()
    pdf.add_blank_page(width=120, height=120)
    pdf.write(blank)
    with pytest.raises(IngestError, match="OCR"):
        convert(".pdf", blank.getvalue())


def test_text_pdf_ingestion_and_recoverable_page_reference(tmp_path):
    text = b"BT /F1 12 Tf 25 50 Td (Quarterly release matrix) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(text)} >>\nstream\n".encode() + text + b"\nendstream",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, item in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode() + item + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())

    store = Store(tmp_path / "pdf.sqlite")
    doc = ingest(store, "owner", "release-matrix.pdf", bytes(pdf), IngestOptions())
    result = compile_context(store, "owner", CompileRequest(document_ids=[doc["id"]], query="quarterly release matrix"))
    assert "Quarterly release matrix" in result["markdown"]
    assert "p. 1" in result["markdown"]
    assert store.expand("owner", result["selected"][0]["chunk_id"]).source_location["page"] == 1


def test_retrieval(corpus):
    index = BM25([terms("cache ttl_seconds"), terms("regional office")])
    assert 0 in index.scores(set(terms("ttl_seconds")))
    assert 1 not in index.scores(set(terms("ttl_seconds")))
    store, doc = corpus
    _, chunks = store.corpus("owner", [doc["id"]])
    ranked, plan, backend = rank(chunks, DEMO_QUERY, "hybrid", True, store)
    assert len(plan) == 2
    assert "BM25" in backend
    assert "deployment" in ranked[0].chunk.heading.lower()
    lexical, _, backend = rank(chunks, DEMO_QUERY, "hybrid", False, store)
    assert backend == "BM25" and lexical[0].score > 0


@pytest.mark.parametrize("mode", ["coverage", "hybrid", "bm25", "naive"])
def test_budget_manifest_and_citations(corpus, mode):
    store, doc = corpus
    for budget in [32, 80, 320, 840]:
        result = compile_context(store, "owner", CompileRequest(document_ids=[doc["id"]], query=DEMO_QUERY,
                                                                 token_budget=budget, retrieval_mode=mode))
        m = result["metrics"]
        assert m["compiled_tokens"] == count(result["markdown"]) <= budget
        assert m["token_reduction"] == round((1 - m["compiled_tokens"] / m["original_tokens"]) * 100, 2)
        assert m["manifest_tokens"] == count(json.dumps(result["manifest"], ensure_ascii=False, separators=(",", ":")))
        for entry in result["selected"]:
            assert f"[{entry['citation']}]" in result["markdown"]
        for entry in result["manifest"]:
            assert store.expand("owner", entry["chunk_id"]).content
    assert store.history("owner")
    if mode == "coverage":
        assert all(f["covered"] for f in result["facets"])
        assert "Production API deployment security checks" in result["markdown"]
        assert "Deployment failure and rollback" in result["markdown"]


def test_api_session_duplicate_and_expansion(tmp_path):
    app = create_app(tmp_path / "api.sqlite")
    with TestClient(app) as client, TestClient(app) as stranger:
        assert client.get("/health").json()["status"] == "ok"
        sample = client.post("/api/documents/sample").json()["document"]
        assert client.post("/api/documents/sample").json()["document"]["duplicate"]
        assert stranger.get("/api/documents").json() == []
        assert stranger.get(f"/api/documents/{sample['id']}").status_code == 404
        invalid = client.post("/api/context/compile", json={"document_ids": [sample["id"]], "query": "test", "token_budget": 12})
        assert invalid.status_code == 422
        upload = client.post("/api/documents/upload", files=[("files", ("example.txt", b"Unicorn budget 400."))])
        assert upload.status_code == 201
        compiled = client.post("/api/context/compile", json={"document_ids": [sample["id"]], "query": DEMO_QUERY}).json()
        omitted = compiled["manifest"][0]["chunk_id"]
        assert client.post("/api/context/expand", json={"chunk_id": omitted}).status_code == 200
        assert stranger.post("/api/context/expand", json={"chunk_id": omitted}).status_code == 404
        assert client.delete(f"/api/documents/{sample['id']}").status_code == 204
        assert client.post("/api/context/expand", json={"chunk_id": omitted}).status_code == 404
        assert client.post("/api/documents/sample", headers={"Origin": "https://untrusted.invalid"}).status_code == 403


def test_compilation_does_not_restore_deleted_history(corpus, monkeypatch):
    store, doc = corpus

    def rank_after_removal(*args, **kwargs):
        store.delete_document("owner", doc["id"])
        return rank(*args, **kwargs)

    monkeypatch.setattr("backend.app.service.rank", rank_after_removal)
    result = compile_context(store, "owner", CompileRequest(document_ids=[doc["id"]], query=DEMO_QUERY))
    assert result["selected"]
    assert store.history("owner") == []


def test_chunking_bounds_large_unbroken_text():
    options = IngestOptions(size=96, overlap=64)
    chunks = chunk_document("doc", "# Long input\n\n" + "界" * 4000 + " sentinel", options)
    assert chunks and chunks[-1].content.endswith("sentinel")
    assert all(0 < item.token_count <= options.size for item in chunks)


def test_hosts_origins_and_upload_quota(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.service.MAX_LIBRARY_DOCUMENTS", 1)
    with TestClient(create_app(tmp_path / "limits.sqlite")) as client:
        assert client.get("/health", headers={"Host": "untrusted.invalid"}).status_code == 400
        cross = client.post("/api/documents/sample", headers={"Origin": "http://testserver"})
        assert cross.status_code == 403 and "X-Request-ID" in cross.headers
        uploaded = client.post("/api/documents/upload", files={"files": ("first.md", b"One document.")})
        assert uploaded.status_code == 201
        assert client.post("/api/documents/sample").status_code == 422
        duplicate = client.post("/api/documents/upload", files={"files": ("first.md", b"One document.")})
        assert duplicate.json()["documents"][0]["duplicate"]


def test_tokenizer_missing_cache_never_calls_registry(tmp_path, monkeypatch):
    import tiktoken
    from backend.app.tokens import encoder

    monkeypatch.setenv("TIKTOKEN_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(tiktoken, "get_encoding", lambda _: pytest.fail("Runtime tokenizer attempted a download."))
    encoder.cache_clear()
    try:
        assert count("€") == 3
    finally:
        encoder.cache_clear()


def test_bm25_preserves_single_digit_identifiers():
    bm25 = BM25([terms("Tier 1 storage"), terms("Tier 2 storage")])
    scores = bm25.scores(set(terms("Tier 2")))
    assert scores[1] > scores[0]


def test_corpus_limit_applies_before_decoding_chunks(corpus, monkeypatch):
    from backend.app.limits import CorpusLimitError

    store, doc = corpus
    monkeypatch.setattr("backend.app.storage.MAX_CORPUS_CHUNKS", 1)
    with pytest.raises(CorpusLimitError, match="section limit"):
        compile_context(store, "owner", CompileRequest(document_ids=[doc["id"]], query=DEMO_QUERY))
