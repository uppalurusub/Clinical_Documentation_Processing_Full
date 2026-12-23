from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class KPIDefinition(BaseModel):
    id: str
    name: str
    formula: str
    target: float
    direction: Literal["higher", "lower"]
    unit: str
    measured_from: str


class KPIScore(BaseModel):
    kpi_id: str
    name: str
    target: float
    direction: str
    unit: str
    measured: Optional[float] = None
    status: Literal["met", "not met", "not measured"]


class ScoreRequest(BaseModel):
    run_name: str = Field("manual-scorecard", max_length=100)
    metrics: dict[str, float] = Field(..., examples=[{"KPI-01": 0.99, "KPI-02": 0.87}],
                                      description="Measured values keyed by KPI id")


class QAItem(BaseModel):
    question: str = Field(..., min_length=3)
    expected_answer: str = Field(..., min_length=1,
                                 description="Text that a correct answer must contain (case-insensitive)")
    doc_id: Optional[str] = Field(None, description="Restrict this question to one document")


class QAEvaluationRequest(BaseModel):
    run_name: str = Field("qa-baseline", max_length=100)
    items: list[QAItem] = Field(..., min_length=1, max_length=500)


class QAItemResult(BaseModel):
    question: str
    expected_answer: str
    answer: str
    best_doc_id: Optional[str]
    correct: bool
    has_citation: bool
    review_required: bool
    seconds: float


class EvaluationRun(BaseModel):
    run_id: str
    run_name: str
    kind: Literal["scorecard", "qa"]
    created_at: datetime
    evaluator: str
    metrics: dict[str, float]
    scorecard: list[KPIScore]
    summary: dict[str, int]
    items: list[QAItemResult] = []


class EvaluationRunSummary(BaseModel):
    run_id: str
    run_name: str
    kind: str
    created_at: datetime
    summary: dict[str, int]


class EvaluationRunList(BaseModel):
    total: int
    runs: list[EvaluationRunSummary]
