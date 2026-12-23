"""Evaluation endpoints (skeleton - full benchmarking is added later)."""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from backend.api.dependencies import get_container
from backend.evaluation.dataset import load as load_eval_set, summary as eval_set_summary
from backend.evaluation.run import history, run_suite
from backend.services.container import ServiceContainer
from backend.services.errors import NotFoundError

from backend.api.dependencies import get_evaluation_service
from backend.schemas import (ErrorResponse, EvaluationRun, EvaluationRunList, KPIDefinition,
                             QAEvaluationRequest, ScoreRequest)
from backend.services import EvaluationService

router = APIRouter(prefix="/evaluation", tags=["Evaluation"])


@router.get("/kpis", response_model=list[KPIDefinition], summary="KPI definitions and targets")
def kpis(svc: EvaluationService = Depends(get_evaluation_service)) -> list[KPIDefinition]:
    return svc.kpis()


@router.post("/score", response_model=EvaluationRun, status_code=status.HTTP_201_CREATED,
             summary="Score measured KPI values against targets",
             responses={422: {"model": ErrorResponse, "description": "Unknown KPI id"}})
def score(req: ScoreRequest, svc: EvaluationService = Depends(get_evaluation_service)) -> EvaluationRun:
    return svc.score(req)


@router.post("/qa", response_model=EvaluationRun, status_code=status.HTTP_201_CREATED,
             summary="Run a gold question set through the RAG query API",
             responses={404: {"model": ErrorResponse, "description": "Unknown doc_id"}})
def run_qa(req: QAEvaluationRequest, svc: EvaluationService = Depends(get_evaluation_service)) -> EvaluationRun:
    """Measures KPI-05 (answer accuracy), KPI-06 (citation coverage) and KPI-08 (median latency)."""
    return svc.run_qa(req)


@router.get("/runs", response_model=EvaluationRunList, summary="List saved evaluation runs")
def list_runs(svc: EvaluationService = Depends(get_evaluation_service)) -> EvaluationRunList:
    runs = svc.list_runs()
    return EvaluationRunList(total=len(runs), runs=runs)


@router.get("/runs/{run_id}", response_model=EvaluationRun, summary="Get one evaluation run",
            responses={404: {"model": ErrorResponse, "description": "Run not found"}})
def get_run(run_id: str, svc: EvaluationService = Depends(get_evaluation_service)) -> EvaluationRun:
    return svc.get_run(run_id)


# ---------------- evaluation suite (dataset + all metrics, logged to files) ----------------
class SuiteRequest(BaseModel):
    verified_only: bool = Field(False, description="Use only labels a person verified")
    limit: int = Field(0, ge=0, description="Max questions for the answer stage (0 = all)")
    skip_answers: bool = Field(False, description="Skip the LLM stage (no tokens)")
    mock_llm: bool = Field(False, description="Simulated OpenRouter (offline, no cost)")
    k: int = Field(5, ge=1, le=20)


@router.get("/dataset", summary="Evaluation dataset summary (data/evaluation/)")
def dataset(c: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    try:
        return eval_set_summary(load_eval_set(c.settings.evaluation_dir))
    except FileNotFoundError as exc:
        raise NotFoundError(str(exc)) from None


@router.post("/suite", status_code=status.HTTP_201_CREATED,
             summary="Run the full evaluation suite (classification, extraction, retrieval, answers, tokens, cost, timing)")
def suite(req: SuiteRequest = SuiteRequest(), c: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    """Runs in throw-away folders (your documents and index are untouched) and logs the results to
    outputs/evaluations/suite/<run_id>/. With a real OpenRouter key the answer stage spends tokens:
    use `limit`, `skip_answers` or `mock_llm` to control that."""
    r = run_suite(c.settings, req.verified_only, req.limit, req.skip_answers, req.mock_llm, req.k, write_docs=False)
    return {k: r[k] for k in ("run_id", "seconds", "log_dir", "kpis", "kpi_summary", "classification",
                              "extraction", "retrieval", "answers", "tokens_and_cost", "options")}


@router.get("/suite/runs", summary="Evaluation history (outputs/evaluations/history.jsonl)")
def suite_runs(limit: int = 50, c: ServiceContainer = Depends(get_container)) -> list[dict[str, Any]]:
    return history(c.settings.outputs_dir, limit)


@router.get("/suite/runs/{run_id}", summary="Full metrics of one evaluation run")
def suite_run(run_id: str, c: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    p = c.settings.outputs_dir / "evaluations" / "suite" / run_id / "metrics.json"
    if not p.exists():
        raise NotFoundError(f"Evaluation run '{run_id}' not found")
    return json.loads(p.read_text(encoding="utf-8"))
