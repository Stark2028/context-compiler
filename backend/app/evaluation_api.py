import json

from fastapi import APIRouter, HTTPException

from benchmarks.run_benchmarks import RESULTS, run
from .limits import benchmark_work

router = APIRouter()


@router.get("/api/evaluations")
def evaluations():
    try:
        return json.loads((RESULTS / "latest.json").read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise HTTPException(404, "No saved benchmark results. Run the evaluation to measure this installation.") from exc


@router.post("/api/evaluations/run")
@benchmark_work
def evaluation_run():
    return run()
