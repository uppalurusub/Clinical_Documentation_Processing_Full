"""Evaluation use cases (skeleton).

- score():  turn measured KPI values into a pass/fail scorecard (Phase 1 KPI targets)
- run_qa(): run a small gold question set through the RAG query service and derive
            KPI-05 (answer accuracy), KPI-06 (citation coverage) and KPI-08 (latency)
Full benchmarking (classification F1, entity F1, Recall@5, hallucination rate) plugs in later.
"""
from __future__ import annotations

import statistics
import time
import uuid
from datetime import datetime, timezone

from backend.core.file_store import FileStore
from backend.core.models import ProjectConfig
from backend.implementations.base import Evaluator
from backend.schemas import (EvaluationRun, EvaluationRunSummary, KPIDefinition, KPIScore,
                             QAEvaluationRequest, QAItemResult, QueryRequest, ScoreRequest)
from .errors import InvalidInputError, NotFoundError, ServiceError
from .query_service import QueryService

FOLDER = "evaluations"


class EvaluationService:
    def __init__(self, cfg: ProjectConfig, evaluator: Evaluator,
                 query_service: QueryService, store: FileStore):
        self.cfg = cfg
        self.evaluator = evaluator
        self.query_service = query_service
        self.store = store

    def kpis(self) -> list[KPIDefinition]:
        return [KPIDefinition(**vars(k)) for k in self.cfg.kpis]

    def _new_run(self, run_name: str, kind: str, metrics: dict[str, float], items=None) -> EvaluationRun:
        kpi_metrics = {k: v for k, v in metrics.items() if k.startswith("KPI-")}
        rows, summary = self.evaluator.score(kpi_metrics)
        run = EvaluationRun(
            run_id=f"eval_{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{uuid.uuid4().hex[:6]}",
            run_name=run_name, kind=kind, created_at=datetime.now(timezone.utc),
            evaluator=self.evaluator.name, metrics=metrics,
            scorecard=[KPIScore(**r) for r in rows], summary=summary, items=items or [],
        )
        self.store.save_json(run.model_dump(mode="json"), FOLDER, f"{run.run_id}.json")
        return run

    def score(self, req: ScoreRequest) -> EvaluationRun:
        known = {k.id for k in self.cfg.kpis}
        unknown = [k for k in req.metrics if k not in known]
        if unknown:
            raise InvalidInputError(f"Unknown KPI ids: {', '.join(unknown)}")
        return self._new_run(req.run_name, "scorecard", req.metrics)

    def run_qa(self, req: QAEvaluationRequest) -> EvaluationRun:
        results = []
        for item in req.items:
            t0 = time.perf_counter()
            try:
                resp = self.query_service.query(QueryRequest(
                    question=item.question, doc_ids=[item.doc_id] if item.doc_id else None))
                answer, best, review = resp.answer, resp.best_doc_id, resp.review_required
                cited = bool(resp.results and resp.results[0].citations)
            except NotFoundError:
                raise
            except ServiceError as exc:
                answer, best, review, cited = f"error: {exc.detail}", None, True, False
            results.append(QAItemResult(
                question=item.question, expected_answer=item.expected_answer, answer=answer,
                best_doc_id=best, correct=item.expected_answer.lower() in answer.lower(),
                has_citation=cited, review_required=review,
                seconds=round(time.perf_counter() - t0, 4)))

        n = len(results)
        metrics = {
            "KPI-05": round(sum(r.correct for r in results) / n, 4),
            "KPI-06": round(sum(r.has_citation for r in results) / n, 4),
            "KPI-08": round(statistics.median(r.seconds for r in results), 4),
            "review_flag_rate": round(sum(r.review_required for r in results) / n, 4),
            "questions": n,
        }
        return self._new_run(req.run_name, "qa", metrics, results)

    def list_runs(self) -> list[EvaluationRunSummary]:
        runs = []
        for path in self.store.list_json(FOLDER):
            data = self.store.load_json(FOLDER, path.name)
            runs.append(EvaluationRunSummary(**{k: data[k] for k in EvaluationRunSummary.model_fields}))
        return sorted(runs, key=lambda r: r.created_at, reverse=True)

    def get_run(self, run_id: str) -> EvaluationRun:
        try:
            return EvaluationRun(**self.store.load_json(FOLDER, f"{run_id}.json"))
        except FileNotFoundError:
            raise NotFoundError(f"Evaluation run '{run_id}' not found") from None
