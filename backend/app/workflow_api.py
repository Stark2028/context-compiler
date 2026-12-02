import asyncio
import json
import logging
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request

from .limits import BusyError, WorkLimit
from .memory import durable_fact, recall, remember
from .model_access import model_access_granted, operator_key
from .models import AgentRequest, CompileRequest, DurableMemory
from .provider import Provider, ProviderError
from .storage import now
from .telemetry import tracer

router = APIRouter()
logger = logging.getLogger("context_compiler.agent")
comparisons = WorkLimit(2)


def context(request: Request):
    return request.app.state.store, request.state.session


def provider(request: Request) -> Provider:
    try:
        model = Provider()
    except ProviderError as exc:
        raise HTTPException(503, str(exc)) from exc
    if not model.available or not operator_key():
        raise HTTPException(503, "Configure the backend model and a separate model access token.")
    if not model_access_granted(request):
        raise HTTPException(403, "Unlock model access for this session first.")
    return model


@router.post("/api/prove/run")
async def prove_route(body: CompileRequest, request: Request):
    model = provider(request)
    if body.input_price is not None:
        model.input_price = body.input_price
    from .workflow import prove

    try:
        with comparisons.reserve():
            return await asyncio.wait_for(prove(*context(request), body, model), timeout=45)
    except ProviderError as exc:
        raise HTTPException(422 if "context window" in str(exc) else 502, str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(504, "Comparison exceeded the execution deadline.") from exc


@router.post("/api/agent/run", status_code=202)
async def agent_run(body: AgentRequest, request: Request):
    model = provider(request)
    if body.input_price is not None:
        model.input_price = body.input_price
    tasks = request.app.state.agent_tasks
    if len(tasks) >= 4:
        raise HTTPException(429, "All agent execution slots are in use.")
    from .workflow import run_agent

    store, owner = context(request)
    for doc_id in dict.fromkeys(body.document_ids):
        store.document(owner, doc_id)
    run_id = uuid4().hex
    run = {"id": run_id, "created": now(), "status": "running", "events": [],
           "request_id": request.state.request_id, "model": model.model, "result": None, "error": None}

    def persist():
        with store.connect() as db:
            db.execute("UPDATE runs SET data=? WHERE id=?", (json.dumps(run), run_id))

    def emit(event, message, **attributes):
        run["events"].append({"event": event, "message": message, "time": now(), "attributes": attributes})
        logger.info("run=%s event=%s request=%s", run_id, event, run["request_id"])
        with tracer().start_as_current_span(f"agent.{event}", record_exception=False) as span:
            span.set_attribute("run.id", run_id)
            span.set_attribute("request.id", run["request_id"])
            for key, value in attributes.items():
                span.set_attribute(key, value)
        persist()

    async def execute():
        try:
            emit("start", "Agent started")
            run["result"] = await run_agent(store, owner, body, model, emit)
            remember(store, owner, "task", body.query, run_id=run_id)
            summary = " ".join(claim["text"] for claim in run["result"]["claims"])[:2000]
            if summary:
                remember(store, owner, "conversation_summary", summary, run_id=run_id)
            for claim in run["result"]["claims"]:
                remember(store, owner, "evidence", claim["quote"], claim["chunk_id"], run_id=run_id)
            run["status"] = "complete"
            emit("complete", "Agent run finished")
        except asyncio.CancelledError:
            run["status"] = "cancelled"
            emit("cancel", "Agent run cancelled")
        except (TimeoutError, ProviderError, KeyError, BusyError) as exc:
            run["status"] = "failed"
            run["error"] = "Execution deadline exceeded." if isinstance(exc, TimeoutError) else str(exc)
            emit("failure", "Agent run failed")
        except Exception:
            logger.exception("Agent run %s failed unexpectedly", run_id)
            run["status"], run["error"] = "failed", "Execution failed. Check the local trace."
            emit("failure", "Agent run failed")

    with store.connect() as db:
        db.execute("INSERT INTO runs VALUES (?,?,?,?)", (run_id, owner, json.dumps(run), run["created"]))
        db.execute("DELETE FROM runs WHERE owner=? AND id NOT IN (SELECT id FROM runs WHERE owner=? ORDER BY created DESC LIMIT 100)", (owner, owner))
    task = asyncio.create_task(execute())
    tasks[run_id] = (owner, task)

    def cleanup(finished):
        tasks.pop(run_id, None)
        if finished.cancelled() and run["status"] == "running":
            run["status"] = "cancelled"
            emit("cancel", "Agent run cancelled")

    task.add_done_callback(cleanup)
    return run


@router.get("/api/agent/runs")
def all_runs(request: Request):
    store, owner = context(request)
    with store.connect() as db:
        runs = [json.loads(row[0]) for row in db.execute(
            "SELECT data FROM runs WHERE owner=? ORDER BY created DESC LIMIT 25", (owner,))]
    return [{key: run[key] for key in ("id", "created", "status", "model")} for run in runs]


@router.get("/api/agent/runs/{run_id}")
def get_run(run_id: str, request: Request):
    store, owner = context(request)
    with store.connect() as db:
        row = db.execute("SELECT data FROM runs WHERE id=? AND owner=?", (run_id, owner)).fetchone()
    if row is None:
        raise KeyError("Run not found.")
    run = json.loads(row[0])
    if run["status"] == "running" and run_id not in request.app.state.agent_tasks:
        run["status"], run["error"] = "failed", "The server restarted before this run completed."
    return run


@router.post("/api/agent/runs/{run_id}/cancel")
async def cancel(run_id: str, request: Request):
    snapshot = get_run(run_id, request)
    active = request.app.state.agent_tasks.get(run_id)
    if active and snapshot["status"] == "running":
        _, task = active
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    return get_run(run_id, request)


@router.get("/api/memory")
def get_memory(request: Request, query: str = Query("", max_length=250),
               kind: str | None = Query(None, pattern="^(task|conversation_summary|evidence|verified_fact)$"),
               limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    return recall(*context(request), query, kind, limit, offset)


@router.post("/api/memory", status_code=201)
def save_memory(body: DurableMemory, request: Request):
    try:
        durable_fact(*context(request), body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"saved": True}


@router.delete("/api/memory/{memory_id}", status_code=204)
def erase_memory(memory_id: str, request: Request):
    store, owner = context(request)
    with store.connect() as db:
        if not db.execute("DELETE FROM memory WHERE owner=? AND id=?", (owner, memory_id)).rowcount:
            raise KeyError("Memory record not found.")
