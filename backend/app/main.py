import asyncio
import logging
import os
import re
from collections import defaultdict, deque
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.requests import ClientDisconnect

from .config import COOKIE_SECURE, DATA, MAX_UPLOAD, ORIGINS, PRICE
from .ingestion import IngestError
from .limits import BusyError, CorpusLimitError, WorkLimit
from .model_access import model_access_granted, operator_key, unlock
from .models import CompileRequest, DocumentId, ExpandRequest, IngestOptions, ModelAccessRequest, SearchRequest
from .service import DEMO_FILE, DEMO_QUERY, compile_context, ingest, search_context
from .storage import Store
from .telemetry import tracer
from .tokens import tokenizer_name

logger = logging.getLogger("context_compiler")


def create_app(path: Path | None = None) -> FastAPI:
    app = FastAPI(title="Context Compiler", version="1.0.0")
    app.state.store = Store(path or DATA / "context.sqlite3")
    app.state.agent_tasks = {}
    app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_credentials=True,
                       allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type", "Authorization"])
    hosts = [value.strip() for value in os.getenv("CC_ALLOWED_HOSTS", "localhost,127.0.0.1,backend").split(",")
             if value.strip()]
    throttles = defaultdict(deque)
    lock = Lock()
    uploads = WorkLimit(2)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = uuid4().hex
        original = request.cookies.get("cc_session", "")
        session = original if re.fullmatch(r"[a-f0-9]{64}", original) else uuid4().hex + uuid4().hex
        request.state.session = session
        request.state.request_id = request_id
        is_upload = request.method == "POST" and request.url.path == "/api/documents/upload"

        def rejected(status, code, detail):
            response = error(status, code, detail)
            response.headers.update({"X-Request-ID": request_id, "Cache-Control": "no-store"})
            return response

        if request.method in {"POST", "DELETE"}:
            origin = request.headers.get("origin")
            if origin and origin not in ORIGINS:
                return rejected(403, "origin_denied", "Request origin is not allowed.")
            maximum = 3 * MAX_UPLOAD + 256 * 1024 if is_upload else 64 * 1024
            length = request.headers.get("content-length")
            if length and (len(length) > 12 or not length.isascii() or not length.isdecimal() or int(length) > maximum):
                return rejected(413, "body_too_large", "Request exceeds the size limit.")
            address = request.client.host if request.client else "local"
            stamp = monotonic()
            with lock:
                if len(throttles) >= 1024 and address not in throttles:
                    for key in list(throttles):
                        if not throttles[key] or stamp - throttles[key][-1] > 60:
                            del throttles[key]
                    if len(throttles) >= 1024:
                        return rejected(429, "rate_limited", "Too many active clients. Retry in one minute.")
                window = throttles[address]
                while window and stamp - window[0] > 60:
                    window.popleft()
                if len(window) >= 100:
                    return rejected(429, "rate_limited", "Too many requests. Retry in one minute.")
                window.append(stamp)

        async def dispatch():
            if request.method == "POST":
                body = bytearray()
                try:
                    async with asyncio.timeout(45 if is_upload else 10):
                        async for data in request.stream():
                            if len(body) + len(data) > maximum:
                                return rejected(413, "body_too_large", "Request exceeds the size limit.")
                            body.extend(data)
                except ClientDisconnect:
                    return rejected(400, "incomplete_request", "The request body did not finish.")
                except TimeoutError:
                    return rejected(408, "body_timeout", "The request body took too long to upload.")
                request._body = bytes(body)
            return await call_next(request)

        if is_upload:
            try:
                with uploads.reserve():
                    response = await dispatch()
            except BusyError as exc:
                return rejected(429, "busy", str(exc))
        else:
            response = await dispatch()
        response.headers["X-Request-ID"] = request_id
        anonymous = {"/api/settings", "/api/evaluations", "/api/evaluations/run"}
        if original != session and request.url.path.startswith("/api/") and request.url.path not in anonymous:
            response.set_cookie("cc_session", session, httponly=True, secure=COOKIE_SECURE,
                                samesite="lax", max_age=30 * 86400)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(KeyError)
    async def missing(_, exc):
        return error(404, "not_found", str(exc.args[0]))

    @app.exception_handler(IngestError)
    @app.exception_handler(CorpusLimitError)
    async def invalid_document(_, exc):
        return error(422, "invalid_document", str(exc))

    @app.exception_handler(BusyError)
    async def busy(_, exc):
        return error(429, "busy", str(exc))

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(ValidationError)
    async def validation(_, exc):
        fields = [{"field": ".".join(map(str, issue["loc"])), "message": issue["msg"]}
                  for issue in exc.errors()]
        return error(422, "validation_error", "Check the submitted fields.", fields)

    @app.exception_handler(HTTPException)
    async def http_error(_, exc):
        return error(exc.status_code, "request_failed", str(exc.detail))

    def owner(request: Request) -> str:
        return request.state.session

    session_dependency = Depends(owner)
    store = app.state.store

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/settings")
    def settings(request: Request):
        return {"tokenizer": tokenizer_name(), "default_budget": 1200, "input_price": PRICE,
                "llm_configured": bool(os.getenv("CC_LLM_API_KEY") and os.getenv("CC_LLM_MODEL") and operator_key()),
                "model_access_granted": model_access_granted(request), "model": os.getenv("CC_LLM_MODEL", ""),
                "embedding_model_configured": bool(os.getenv("CC_EMBEDDING_MODEL")),
                "telemetry": "Local request and agent traces"}

    @app.post("/api/model-access", status_code=204)
    def model_access(body: ModelAccessRequest, request: Request):
        return unlock(request, body.token)

    @app.get("/api/documents")
    def documents(session: str = session_dependency, limit: int = Query(50, ge=1, le=100),
                  offset: int = Query(0, ge=0)):
        return store.documents(session, limit, offset)

    @app.post("/api/documents/upload", status_code=201)
    def upload(files: list[UploadFile] = File(...), size: int = Form(360), overlap: int = Form(24),
               session: str = session_dependency):
        options = IngestOptions(size=size, overlap=overlap)
        if not 1 <= len(files) <= 3:
            raise HTTPException(422, "Upload one to three documents per request.")
        documents, failures = [], []
        unavailable = False
        for file in files:
            try:
                documents.append(ingest(store, session, file.filename or "", file.file.read(MAX_UPLOAD + 1), options))
            except (IngestError, CorpusLimitError, BusyError) as exc:
                unavailable |= isinstance(exc, BusyError)
                failures.append({"name": (file.filename or "")[:180], "message": str(exc)})
            finally:
                file.file.close()
        if not documents:
            return error(429 if unavailable else 422, "busy" if unavailable else "invalid_document",
                         failures[0]["message"], failures)
        return {"documents": documents, "errors": failures}

    @app.post("/api/documents/sample", status_code=201)
    def sample(session: str = session_dependency):
        document = ingest(store, session, DEMO_FILE.name, DEMO_FILE.read_bytes(), IngestOptions())
        return {"document": document, "query": DEMO_QUERY}

    @app.get("/api/documents/{document_id}")
    def document(document_id: DocumentId, session: str = session_dependency):
        return store.document(session, document_id)

    @app.delete("/api/documents/{document_id}", status_code=204)
    async def remove_document(document_id: DocumentId, session: str = session_dependency):
        await asyncio.to_thread(store.delete_document, session, document_id)
        # Deletion invalidates the owner's run snapshots in the same storage transaction.
        active = [task for owner_id, task in app.state.agent_tasks.values() if owner_id == session]
        for task in active:
            task.cancel()
        await asyncio.gather(*active, return_exceptions=True)

    @app.post("/api/context/compile")
    def compile_route(body: CompileRequest, request: Request, session: str = session_dependency):
        with tracer().start_as_current_span("context.compile", record_exception=False) as span:
            span.set_attribute("request.id", request.state.request_id)
            span.set_attribute("retrieval.mode", body.retrieval_mode)
            result = compile_context(store, session, body)
            for key in ("compiled_tokens", "original_tokens", "selected_chunks", "retrieval_ms", "latency_ms", "compiled_cost"):
                span.set_attribute(key, result["metrics"][key])
        result["request_id"] = request.state.request_id
        logger.info("compile request=%s session=%s tokens=%d selected=%d latency_ms=%.2f",
                    request.state.request_id, session[:8], result["metrics"]["compiled_tokens"],
                    result["metrics"]["selected_chunks"], result["metrics"]["latency_ms"])
        return result

    @app.post("/api/context/search")
    def search(body: SearchRequest, limit: int = Query(12, ge=1, le=50), session: str = session_dependency):
        return search_context(store, session, body, limit)

    @app.post("/api/context/expand")
    def expand(body: ExpandRequest, session: str = session_dependency):
        return store.expand(session, body.chunk_id)

    @app.get("/api/history")
    def history(session: str = session_dependency, limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0)):
        return store.history(session, limit, offset)

    @app.get("/api/analytics")
    def analytics(session: str = session_dependency):
        rows = store.history(session, 100)
        return {"recent_compilations": len(rows), "compiled_tokens": sum(r["metrics"]["compiled_tokens"] for r in rows),
                "original_tokens": sum(r["metrics"]["original_tokens"] for r in rows)}

    from .workflow_api import router as workflow
    from .evaluation_api import router as evaluations
    app.include_router(workflow)
    app.include_router(evaluations)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts, www_redirect=False)
    return app


def error(status: int, code: str, message: str, fields=None):
    return JSONResponse({"error": {"code": code, "message": message, "fields": fields or []}}, status_code=status)


app = create_app()
