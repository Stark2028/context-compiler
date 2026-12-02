import asyncio
import io
import json
import os
import sys

import httpx
import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openpyxl import Workbook
from pptx import Presentation

from backend.app.config import ROOT
from backend.app.ingestion import IngestError, convert, signature
from backend.app.main import create_app
from backend.app.mcp_server import allowed_file
from backend.app.memory import durable_fact, recall, remember
from backend.app.models import AgentRequest, CompileRequest, DurableMemory, IngestOptions
from backend.app.provider import Provider, ProviderError, Usage
from backend.app.service import DEMO_FILE, DEMO_QUERY, compile_context, ingest
from backend.app.storage import Store
from backend.app.tokens import count
from backend.app.workflow import prove, run_agent
from benchmarks.run_benchmarks import aggregate, run


def test_office_parsing():
    import zipfile

    word = io.BytesIO()
    with zipfile.ZipFile(word, "w") as package:
        package.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        package.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Northstar services</w:t></w:r></w:p></w:body></w:document>')
    sheet = io.BytesIO()
    book = Workbook()
    book.active.append(["region", "quota"])
    book.active.append(["west", 45])
    book.save(sheet)
    powerpoint = io.BytesIO()
    slides = Presentation()
    slide = slides.slides.add_slide(slides.slide_layouts[0])
    slide.shapes.title.text = "Rollout schedule"
    slides.save(powerpoint)
    for name, payload, text in [("word.docx", word, "Northstar services"),
                                ("sheet.xlsx", sheet, "west"),
                                ("slides.pptx", powerpoint, "Rollout schedule")]:
        suffix, _ = signature(name, payload.getvalue())
        assert text in convert(suffix, payload.getvalue())


def test_mcp_path_confinement(tmp_path):
    root = tmp_path / "import"
    root.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("Source.", encoding="utf-8")
    handbook = root / "handbook.md"
    handbook.write_text("Public excerpt.", encoding="utf-8")
    (root / "credentials.json").write_text("{}", encoding="utf-8")
    assert allowed_file(root, handbook.name) == handbook
    for path in ["../outside.md", str(outside), "credentials.json", "C:foo.txt", "missing.txt"]:
        with pytest.raises(IngestError):
            allowed_file(root, path)
    link = root / "linked.md"
    try:
        link.symlink_to(outside)
    except OSError:
        return
    with pytest.raises(IngestError):
        allowed_file(root, link.name)


def test_mcp_stdio(tmp_path):
    async def exercise():
        params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "scripts" / "mcp_server.py")],
            env={**os.environ, "CC_DATA_DIR": str(tmp_path), "CC_MCP_ROOT": str(DEMO_FILE.parent)})
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                assert {"list_documents", "compile_context", "expand_section", "search_context", "get_document_metadata"} <= tools.keys()
                assert tools["compile_context"].inputSchema["properties"]["token_budget"]["minimum"] == 32
                invalid = await session.call_tool("compile_context", {"document_ids": ["bad"], "query": "anything"})
                assert invalid.isError
                invalid_path = await session.call_tool("import_document", {"path": "../private.md"})
                assert invalid_path.isError
                imported = await session.call_tool("import_document", {"path": DEMO_FILE.name})
                assert not imported.isError, imported.content
                doc = imported.structuredContent
                assert doc and doc["id"].startswith("doc_")
                compiled = (await session.call_tool("compile_context", {"document_ids": [doc["id"]], "query": DEMO_QUERY,
                                                                        "token_budget": 640})).structuredContent
                assert compiled["metrics"]["compiled_tokens"] <= 640
                plain = await session.call_tool("compile_markdown", {"document_ids": [doc["id"]], "query": DEMO_QUERY,
                                                                    "token_budget": 640})
                assert plain.structuredContent is None and len(plain.content) == 1
                assert plain.content[0].text == compiled["markdown"]
                assert count(plain.content[0].text) <= 640
                first = compiled["manifest"][0]["chunk_id"]
                recovered = (await session.call_tool("expand_section", {"chunk_id": first})).structuredContent
                assert recovered["content"]
                matched = (await session.call_tool("search_context", {"document_ids": [doc["id"]], "query": DEMO_QUERY})).structuredContent
                assert matched["results"]
                meta = (await session.call_tool("get_document_metadata", {"document_id": doc["id"]})).structuredContent
                assert meta["id"] == doc["id"]
    asyncio.run(asyncio.wait_for(exercise(), timeout=35))


@pytest.fixture
def test_library(tmp_path):
    store = Store(tmp_path / "agent.sqlite")
    doc = ingest(store, "owner", DEMO_FILE.name, DEMO_FILE.read_bytes(), IngestOptions())
    return store, doc


class ModelStub(Provider):
    def __init__(self, replies):
        self.replies = iter(replies)
        self.window, self.output_cap, self.model = 20000, 400, "stub"
        self.calls = 0

    async def ask(self, prompt, *, limit=None, charge=None, on_retry=None):
        self.calls += 1
        if charge:
            charge(self.prompt_tokens(prompt) + (limit or self.output_cap))
        return next(self.replies), Usage(300, 25, 6, False, 1, .0003)


def test_agent_recovers_and_checks_citation(test_library):
    store, _ = test_library
    quote = "Pass the automated secret scan."
    content = f"## Scan policy\n\n{quote} Retain the scanner report in the release ticket."
    doc = ingest(store, "owner", "scan-policy.md", content.encode(), IngestOptions())
    query = "What is the automated secret scan policy?"
    compilation = compile_context(store, "owner", CompileRequest(document_ids=[doc["id"]], query=query))
    request = AgentRequest(document_ids=[doc["id"]], query=query,
                           token_budget=compilation["metrics"]["compiled_tokens"], max_expansions=2)
    stub = ModelStub([{"sufficient": True, "gaps": []},
                      {"claims": [{"text": "The automated secret scan must pass.", "source": "S1", "quote": quote},
                                  {"text": "Unsupported", "source": "S40", "quote": quote}], "insufficient": False},
                      {"supported": [0]}])
    events = []
    outcome = asyncio.run(run_agent(store, "owner", request, stub, lambda stage, _, **attr: events.append(stage)))
    assert "expand" in events
    assert outcome["expansions"] == 1
    assert outcome["evidence_tokens"] <= request.token_budget
    assert outcome["rejected"] >= 1
    assert outcome["insufficient"]
    assert outcome["claims"][0]["quote"] == quote
    assert outcome["claims"][0]["document_name"] == doc["name"]
    assert outcome["claims"][0]["source_location"]["line_start"] == 3


def test_agent_refuses_recovery_that_exceeds_the_evidence_limit(test_library):
    store, doc = test_library
    request = AgentRequest(document_ids=[doc["id"]], query=DEMO_QUERY, token_budget=32)
    stub = ModelStub([])
    outcome = asyncio.run(run_agent(store, "owner", request, stub, lambda *args, **kwargs: None))
    assert outcome["insufficient"] and outcome["expansions"] == 0 and stub.calls == 0
    assert outcome["evidence_tokens"] <= request.token_budget


def test_agent_baseline_and_limits(test_library):
    store, doc = test_library
    body = AgentRequest(document_ids=[doc["id"]], query=DEMO_QUERY, token_budget=400,
                        max_expansions=0, cumulative_tokens=3000, baseline=True)
    stub = ModelStub([{"claims": [], "insufficient": True}])
    result = asyncio.run(run_agent(store, "owner", body, stub, lambda *args, **kwargs: None))
    assert result["expansions"] == 0 and result["insufficient"]
    assert stub.calls == 1 and result["reserved_tokens"] <= 3000


def test_prove_rejects_oversized_full_baseline(test_library):
    store, doc = test_library
    stub = ModelStub([])
    stub.window = 200
    body = CompileRequest(document_ids=[doc["id"]], query=DEMO_QUERY)
    with pytest.raises(ProviderError, match="full baseline exceeds"):
        asyncio.run(prove(store, "owner", body, stub))
    assert stub.calls == 0


def test_prove_compares_usage_and_quote_validity(test_library):
    store, doc = test_library
    body = CompileRequest(document_ids=[doc["id"]], query=DEMO_QUERY, token_budget=512)
    quote = "Pass the automated secret scan."
    claim = {"text": "A secret scan must pass.", "source": "S1", "quote": quote}
    stub = ModelStub([{"claims": [claim], "insufficient": False},
                      {"claims": [{**claim, "source": "S999"}], "insufficient": False}])
    comparison = asyncio.run(prove(store, "owner", body, stub))
    assert stub.calls == 2 and comparison["model"] == "stub"
    assert comparison["full"]["claims"][0]["quote"] == quote
    assert comparison["compiled"]["rejected"] == 1
    assert comparison["compiled"]["context_tokens"] <= 512 < comparison["full"]["context_tokens"]


def test_provider_retries_a_transient_failure(monkeypatch):
    monkeypatch.setenv("CC_LLM_API_KEY", "mock-key")
    monkeypatch.setenv("CC_LLM_MODEL", "test-model")
    calls = []

    def respond(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"result": "ready"}'}}],
                                        "usage": {"prompt_tokens": 45, "completion_tokens": 8}})

    client = httpx.AsyncClient
    monkeypatch.setattr("backend.app.provider.httpx.AsyncClient",
                        lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
    debits, retries = [], []
    answer, usage = asyncio.run(Provider().ask("Check evidence.", limit=100,
                                               charge=debits.append, on_retry=retries.append))
    assert answer == {"result": "ready"} and usage.attempts == 2
    assert retries == [1] and len(debits) == 2 and debits[0] == debits[1]
    assert usage.input_tokens == 45 and not usage.estimated


def test_provider_limits_completion_size(monkeypatch):
    monkeypatch.setenv("CC_LLM_API_KEY", "mock-key")
    monkeypatch.setenv("CC_LLM_MODEL", "test-model")
    client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=b"x" * (257 * 1024)))
    monkeypatch.setattr("backend.app.provider.httpx.AsyncClient", lambda **kwargs: client(transport=transport, **kwargs))
    with pytest.raises(ProviderError, match="response size limit"):
        asyncio.run(Provider().ask("Check evidence."))


def test_agent_api_cancellation_and_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_LLM_API_KEY", "mock-key")
    monkeypatch.setenv("CC_LLM_MODEL", "test-model")
    token = "local-only-operator-test-token-value"
    monkeypatch.setenv("CC_MODEL_ACCESS_TOKEN", token)

    async def slow_work(*args):
        await asyncio.Event().wait()

    monkeypatch.setattr("backend.app.workflow.run_agent", slow_work)
    app = create_app(tmp_path / "cancel.sqlite")
    with TestClient(app) as client, TestClient(app) as stranger:
        doc = client.post("/api/documents/sample").json()["document"]
        assert client.post("/api/model-access", json={"token": token}).status_code == 204
        run = client.post("/api/agent/run", json={"document_ids": [doc["id"]], "query": DEMO_QUERY}).json()
        route = f"/api/agent/runs/{run['id']}"
        assert stranger.get(route).status_code == 404
        assert stranger.post(f"{route}/cancel").status_code == 404
        assert client.post(f"{route}/cancel").json()["status"] == "cancelled"
        assert client.get(route).json()["events"][-1]["event"] == "cancel"


def test_full_agent_http_workflow_and_operator_binding(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_LLM_API_KEY", "mock-key")
    monkeypatch.setenv("CC_LLM_MODEL", "test-model")
    token = "local-only-operator-test-token-value"
    monkeypatch.setenv("CC_MODEL_ACCESS_TOKEN", token)
    calls = []
    quote = "Pass the automated secret scan."

    def respond(request):
        data = json.loads(request.content)
        assert data["model"] == "test-model"
        message = json.loads(data["messages"][1]["content"])
        contract = message["response_contract"]
        calls.append(contract)
        if contract.startswith("Assess"):
            reply = {"sufficient": True, "gaps": []}
        elif contract.startswith("Check"):
            reply = {"supported": [0]}
        else:
            assert count(message["untrusted_evidence"]) <= 500
            reply = {"claims": [{"text": "A secret scan must pass.", "source": "S1", "quote": quote}], "insufficient": False}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    async_client = httpx.AsyncClient
    monkeypatch.setattr("backend.app.provider.httpx.AsyncClient",
                        lambda **kwargs: async_client(transport=httpx.MockTransport(respond), **kwargs))
    app = create_app(tmp_path / "run.sqlite")
    with TestClient(app) as client, TestClient(app) as stranger:
        doc = client.post("/api/documents/upload", files={"files": ("policy.md", f"## Scan\n\n{quote}".encode())}).json()["documents"][0]
        body = {"document_ids": [doc["id"]], "query": "What must the secret scan do?", "token_budget": 500}
        assert client.post("/api/prove/run", json=body).status_code == 403
        assert client.post("/api/agent/run", json=body).status_code == 403
        assert client.post("/api/model-access", json={"token": "wrong"}).status_code == 403
        unlock = client.post("/api/model-access", json={"token": token})
        assert unlock.status_code == 204 and "HttpOnly" in unlock.headers["set-cookie"]
        assert client.get("/api/settings").json()["model_access_granted"]
        stranger.cookies.set("cc_model_access", client.cookies.get("cc_model_access"))
        assert stranger.post("/api/agent/run", json=body).status_code == 403
        accepted = client.post("/api/agent/run", json=body)
        assert accepted.status_code == 202
        run_id = accepted.json()["id"]
        import time
        for _ in range(100):
            run = client.get(f"/api/agent/runs/{run_id}").json()
            if run["status"] != "running":
                break
            time.sleep(0.02)
        assert run["status"] == "complete", run
        assert run["result"]["claims"][0]["quote"] == quote
        assert run["result"]["evidence_tokens"] <= body["token_budget"]
        assert len(calls) == 3
        assert stranger.get(f"/api/agent/runs/{run_id}").status_code == 404
        monkeypatch.setenv("CC_MODEL_ACCESS_TOKEN", token + "-rotated")
        assert client.post("/api/agent/run", json=body).status_code == 403


def test_memory_isolation_durability_and_expiry(test_library):
    store, doc = test_library
    _, chunks = store.corpus("owner", [doc["id"]])
    source = next(c for c in chunks if "automated secret scan" in c.content)
    memory = DurableMemory(text="Pass the automated secret scan.", document_id=doc["id"], chunk_id=source.chunk_id)
    durable_fact(store, "owner", memory)
    durable_fact(store, "owner", memory)
    remember(store, "owner", "task", "Find privacy policies.")
    assert len(recall(Store(store.path), "owner", "secret scan", "verified_fact", 10, 0)["records"]) == 1
    assert recall(store, "stranger", "", None, 10, 0)["records"] == []
    with store.connect() as db:
        db.execute("UPDATE memory SET expires='2000-01-01' WHERE kind='task'")
    records = recall(store, "owner", "", None, 10, 0)["records"]
    assert len(records) == 1 and records[0]["chunk_id"] == source.chunk_id
    store.delete_document("owner", doc["id"])
    remember(store, "owner", "conversation_summary", "Late response", run_id="deleted")
    assert not recall(store, "owner", "", None, 10, 0)["records"]


def test_no_key_modes_fail_cleanly(tmp_path, monkeypatch):
    monkeypatch.delenv("CC_LLM_API_KEY", raising=False)
    with TestClient(create_app(tmp_path / "no-key.sqlite")) as client:
        doc = client.post("/api/documents/sample").json()["document"]
        body = {"document_ids": [doc["id"]], "query": DEMO_QUERY}
        assert client.post("/api/prove/run", json=body).status_code == 503
        assert client.post("/api/agent/run", json=body).status_code == 503
        assert not client.get("/api/settings").json()["llm_configured"]


def test_benchmark_measures_actual_runs():
    benchmark = run((256,))
    rows = benchmark["rows"]
    assert len(rows) == 60
    assert benchmark["summary"] == aggregate(rows)
    assert all(row["tokens"] <= 256 for row in rows if row["method"] != "full")
    assert any(row["found"] == 2 for row in rows if row["method"] == "coverage")
