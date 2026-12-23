"""Evaluator backed by the Phase 1 KPI definitions and scorer."""
from __future__ import annotations

from backend.core.models import ProjectConfig
from backend.planning import evaluate_kpis, kpi_summary
from .base import Evaluator


class KPIBaselineEvaluator(Evaluator):
    name = "kpi_baseline"

    def __init__(self, cfg: ProjectConfig):
        self.cfg = cfg

    def score(self, metrics: dict[str, float]) -> tuple[list[dict], dict[str, int]]:
        rows = evaluate_kpis(self.cfg, metrics)
        return rows, kpi_summary(rows)
