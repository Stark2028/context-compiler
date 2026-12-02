import asyncio
import json
from dataclasses import asdict
from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from .models import AgentRequest, CompileRequest, SearchRequest
from .provider import BudgetExhausted, Provider, ProviderError, evidence_prompt, validate_answer
from .retrieval import facets
from .service import citation, compile_context, search_context
from .storage import Store
from .tokens import count

Emit = Callable[..., None]


class RunState(TypedDict, total=False):
    plan: list[str]
    context: str
    sources: dict[str, str]
    ids: dict[str, str]
    references: dict[str, dict]
    used: list[str]
    sufficient: bool
    recovery_stalled: bool
    gaps: list[str]
    expanded: int
    initial_sources: int
    answer: dict


async def threaded(fn, *args, **kwargs):
    return await asyncio.wait_for(asyncio.to_thread(fn, *args, **kwargs), timeout=14)


def source_ref(item: dict) -> dict:
    return {key: item[key] for key in ("document_name", "heading", "source_location")}


def attach_references(result: dict, references: dict) -> dict:
    return {**result, "claims": [{**claim, **references[claim["source"]]} for claim in result["claims"]]}


async def compile_sources(store: Store, owner: str, request: CompileRequest, snapshot=None):
    if snapshot is None:
        snapshot = await threaded(store.corpus, owner, request.document_ids)
    compilation = await threaded(compile_context, store, owner, request, persist=False, corpus=snapshot)
    chunks = {chunk.chunk_id: chunk.content for chunk in snapshot[1]}
    sources, ids, refs = {}, {}, {}
    for item in compilation["selected"]:
        label, chunk_id = item["citation"], item["chunk_id"]
        sources[label] = item.get("included_excerpt", chunks[chunk_id])
        ids[label] = chunk_id
        refs[label] = source_ref(item)
    return compilation, sources, ids, refs


async def prove(store: Store, owner: str, request: CompileRequest, provider: Provider) -> dict:
    snapshot = await threaded(store.corpus, owner, request.document_ids)
    documents, _ = snapshot
    sources = {f"S{i}": doc["markdown"] for i, doc in enumerate(documents, 1)}
    full = "\n\n".join(f"### [{label}]\n{text}" for label, text in sources.items())
    full_prompt = evidence_prompt(request.query, full)
    if provider.prompt_tokens(full_prompt) + provider.output_cap > provider.window:
        raise ProviderError("The full baseline exceeds the configured model context window. No runs were sent.")
    compiled, selected, _, compiled_refs = await compile_sources(store, owner, request, snapshot)
    compiled_prompt = evidence_prompt(request.query, compiled["markdown"])
    provider.check_prompt(compiled_prompt, provider.output_cap)
    full_refs = {f"S{i}": {"document_name": doc["name"]} for i, doc in enumerate(documents, 1)}

    async def evaluate(prompt: str, evidence: dict, refs: dict, context_tokens: int):
        data, usage = await provider.ask(prompt)
        return {**attach_references(validate_answer(data, evidence), refs), "usage": asdict(usage),
                "context_tokens": context_tokens}

    jobs = [asyncio.create_task(evaluate(full_prompt, sources, full_refs, count(full))),
            asyncio.create_task(evaluate(compiled_prompt, selected, compiled_refs, compiled["metrics"]["compiled_tokens"]))]
    try:
        original, optimized = await asyncio.gather(*jobs)
    finally:
        for job in jobs:
            if not job.done():
                job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
    return {"model": provider.model, "full": original, "compiled": optimized, "compilation": compiled,
            "quality_method": "Exact source quote and citation validation"}


async def run_agent(store: Store, owner: str, request: AgentRequest, provider: Provider, emit: Emit) -> dict:
    remaining = request.cumulative_tokens
    def debit(tokens: int):
        nonlocal remaining
        if tokens > remaining:
            raise BudgetExhausted("Cumulative model token budget exhausted.")
        remaining -= tokens

    async def ask(prompt, *, limit=None):
        data, usage = await provider.ask(prompt, limit=limit, charge=debit,
            on_retry=lambda attempt: emit("retry", "Model call retry", attempt=attempt))
        emit("model", "Model call completed", **asdict(usage))
        return data

    async def plan(_: RunState) -> RunState:
        subquestions = [part for part, _ in facets(request.query)]
        emit("plan", "Planner decomposed the task", facets=len(subquestions))
        return {"plan": subquestions, "expanded": 0}

    async def retrieve(_: RunState) -> RunState:
        initial = request.token_budget if request.baseline or not request.max_expansions else max(32, request.token_budget * 3 // 5)
        compiled, sources, ids, refs = await compile_sources(store, owner, request.model_copy(update={"token_budget": initial}))
        emit("compile", "Retrieval role compiled evidence", tokens=compiled["metrics"]["compiled_tokens"],
             selected=len(sources), omitted=len(compiled["manifest"]), latency_ms=compiled["metrics"]["latency_ms"])
        return {"sources": sources, "ids": ids, "references": refs, "used": list(ids.values()),
                "initial_sources": len(ids), "context": compiled["markdown"],
                "gaps": [f["text"] for f in compiled["facets"] if not f["covered"]]}

    async def assess(state: RunState) -> RunState:
        if request.baseline:
            return {"sufficient": bool(state["sources"])}
        if state.get("recovery_stalled"):
            return {"sufficient": False}
        if not state["sources"]:
            return {"sufficient": False, "gaps": state["plan"]}
        try:
            judgment = await ask(evidence_prompt(request.query, state["context"],
                'Assess evidence for each requested item. Return {"sufficient":true,"gaps":[]} or list short missing evidence queries.'), limit=250)
        except BudgetExhausted:
            emit("assess", "Model budget exhausted during evidence assessment")
            return {"sufficient": False, "recovery_stalled": True}
        gaps = judgment.get("gaps", [])
        gaps = [item[:250] for item in gaps if isinstance(item, str) and len(item.strip()) >= 2][:4] if isinstance(gaps, list) else []
        sufficient = judgment.get("sufficient") is True
        emit("assess", "Verification role assessed evidence", sufficient=sufficient, gaps=len(gaps))
        return {"sufficient": sufficient, "gaps": gaps or state["gaps"] or state["plan"]}

    async def expand(state: RunState) -> RunState:
        for gap in state["gaps"]:
            search = SearchRequest(document_ids=request.document_ids, query=gap, retrieval_mode=request.retrieval_mode, semantic=request.semantic)
            matches = await threaded(search_context, store, owner, search, 15)
            emit("search", "Retrieval role searched for missing evidence", matches=len(matches["results"]))
            for hit in matches["results"]:
                if hit["chunk_id"] in state["used"]:
                    continue
                section = await threaded(store.expand, owner, hit["chunk_id"])
                label = f"S{len(state['sources']) + 1}"
                context = "\n\n".join(part for part in (
                    state["context"], citation(section, len(state["sources"]) + 1, hit["document_name"])
                ) if part)
                if count(context) > request.token_budget:
                    continue
                if provider.prompt_tokens(evidence_prompt(request.query, context)) + provider.output_cap > min(provider.window, remaining):
                    continue
                emit("expand", "Recovered an omitted section", chunk_id=section.chunk_id, tokens=section.token_count)
                return {"context": context, "sources": {**state["sources"], label: section.content},
                        "ids": {**state["ids"], label: section.chunk_id},
                        "references": {**state["references"], label: source_ref(hit)},
                        "used": [*state["used"], section.chunk_id], "expanded": state["expanded"] + 1}
        emit("expand", "No additional evidence fit the recovery budget")
        return {"recovery_stalled": True}

    async def answer(state: RunState) -> RunState:
        if not state["sources"]:
            return {"answer": {"claims": [], "insufficient": True, "rejected": 0}}
        try:
            result = await ask(evidence_prompt(request.query, state["context"]))
        except BudgetExhausted:
            emit("answer", "Insufficient model budget to draft an answer")
            return {"answer": {"claims": [], "insufficient": True, "rejected": 0}}
        checked = validate_answer(result, state["sources"])
        checked["insufficient"] |= not state["sufficient"]
        return {"answer": checked}

    async def verify(state: RunState) -> RunState:
        checked = state["answer"]
        claims = checked["claims"]
        if claims and not request.baseline:
            try:
                verdict = await ask(evidence_prompt(request.query, json.dumps(claims, ensure_ascii=False),
                    'Check whether each claim is entailed by its quoted source. Return {"supported":[0,1]} containing only supported claim indexes.'), limit=220)
                indexes = verdict.get("supported")
                indexes = set(i for i in indexes if type(i) is int) if isinstance(indexes, list) else set()
            except ProviderError:
                indexes = set()
            checked = {**checked, "claims": [claim for i, claim in enumerate(claims) if i in indexes],
                       "rejected": checked["rejected"] + len(claims) - sum(i in indexes for i in range(len(claims))),
                       "insufficient": checked["insufficient"] or any(i not in indexes for i in range(len(claims)))}
        emit("verify", "Verification role checked source quotes and citations", supported=len(checked["claims"]),
             rejected=checked["rejected"], baseline=request.baseline)
        return {"answer": checked}

    graph = StateGraph(RunState)
    for name, node in [("plan", plan), ("retrieve", retrieve), ("assess", assess),
                       ("expand", expand), ("answer", answer), ("verify", verify)]:
        graph.add_node(name, node)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "retrieve")
    graph.add_edge("retrieve", "assess")
    graph.add_conditional_edges("assess", lambda s: "expand" if (
        not request.baseline and not s["sufficient"] and not s.get("recovery_stalled")
        and s["expanded"] < request.max_expansions
    ) else "answer", ["answer", "expand"])
    graph.add_edge("expand", "assess")
    graph.add_edge("answer", "verify")
    graph.add_edge("verify", END)
    # Preserve the application trace policy even when the host enables LangSmith globally.
    with tracing_context(enabled=False):
        state = await asyncio.wait_for(graph.compile().ainvoke({}, {"recursion_limit": 2 * request.max_expansions + 12}),
                                       timeout=request.deadline_seconds)
    answer_data = attach_references(state["answer"], state["references"])
    answer_data["claims"] = [{**claim, "chunk_id": state["ids"][claim["source"]]} for claim in answer_data["claims"]]
    return {**answer_data, "expansions": len(state["used"]) - state["initial_sources"], "evidence_tokens": count(state["context"]),
            "reserved_tokens": request.cumulative_tokens - remaining}
