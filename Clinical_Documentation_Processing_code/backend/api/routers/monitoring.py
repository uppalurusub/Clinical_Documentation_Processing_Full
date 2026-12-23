"""Monitoring endpoints: token usage, cost, processing time, latency, API metrics (read from files)."""
from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Query

from backend.api.dependencies import get_container
from backend.evaluation.run import history
from backend.monitoring.performance import PerformanceMonitor
from backend.monitoring.pricing import Pricing
from backend.monitoring.usage import UsageTracker
from backend.services.container import ServiceContainer

router = APIRouter(prefix="/monitoring", tags=["Monitoring"])


def _usage(c: ServiceContainer) -> UsageTracker:
    return UsageTracker(c.settings.outputs_dir, Pricing.load(c.settings.config_dir))


@router.get("/summary", summary="One-page operational summary")
def summary(days: Optional[int] = Query(None, ge=1, description="Only the last N days"),
            c: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    perf = PerformanceMonitor(c.settings.outputs_dir)
    p = perf.processing()
    last_eval = history(c.settings.outputs_dir, 1)
    return {"tokens_and_cost": _usage(c).summary(days)["totals"],
            "document_processing": {k: p["document_processing"][k] for k in ("documents", "seconds_per_document", "status")},
            "query_latency": {k: p["query_latency"][k] for k in ("queries", "seconds", "status")},
            "api": {k: v for k, v in perf.requests().items() if k != "by_endpoint"},
            "documents_stored": len(c.repository.list_ids()), "vectors": c.vector_store.chunks.count(),
            "llm": c.rag.config()["model"], "last_evaluation": last_eval[0] if last_eval else None}


@router.get("/tokens", summary="Input/output token usage from outputs/llm_calls/*.jsonl")
def tokens(group_by: Optional[Literal["day", "model", "provider", "run_id", "prompt_version"]] = "day",
           days: Optional[int] = Query(None, ge=1), c: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return _usage(c).summary(days, group_by)


@router.get("/costs", summary="LLM cost (actual when OpenRouter returns it, otherwise estimated) and projection")
def costs(queries_per_day: int = Query(100, ge=1, description="For the monthly projection"),
          days: Optional[int] = Query(None, ge=1), c: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    u = _usage(c)
    pricing = Pricing.load(c.settings.config_dir)
    return {"by_day": u.summary(days, "day"), "by_model": u.summary(days, "model")["groups"] if u.calls(days) else {},
            "projection": u.projection(queries_per_day, days),
            "prices": {"as_of": pricing.as_of, "currency": pricing.currency, "models": pricing.models}}


@router.get("/performance", summary="Document processing time and query latency (from graph run files)")
def performance(limit: Optional[int] = Query(None, ge=1, description="Only the newest N runs"),
                c: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return PerformanceMonitor(c.settings.outputs_dir).processing(limit)


@router.get("/requests", summary="API latency and error rates per endpoint (outputs/metrics/)")
def requests(c: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return PerformanceMonitor(c.settings.outputs_dir).requests()
