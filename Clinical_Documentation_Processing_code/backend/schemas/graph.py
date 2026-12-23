"""Schemas for the Clinical RAG graph endpoints."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from .common import Citation


class GraphQueryRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=1000, examples=["What is the HbA1c result?"])
    doc_ids: Optional[list[str]] = None
    document_types: Optional[list[str]] = None
    category_group: Optional[str] = None
    top_k: Optional[int] = Field(None, ge=1, le=20)
    max_documents: Optional[int] = Field(None, ge=1, le=50)


class GraphStep(BaseModel):
    node: str
    agent: str
    stage: Optional[str] = None
    seconds: float
    notes: str


class GraphPassage(BaseModel):
    chunk_id: str
    doc_id: str
    text: str
    section: str = ""
    score: float
    source: str = Field(..., description="semantic | keyword | hybrid")
    file_name: Optional[str] = None
    document_type: str = ""
    page_start: Optional[int] = None
    page_end: Optional[int] = None


class GraphAnswer(BaseModel):
    doc_id: str
    document_type: str
    answer: str
    citations: list[Citation]
    confidence: float
    review_required: bool
    review_reason: str
    retrieval_score: float


class GraphRunResponse(BaseModel):
    run_id: str
    mode: str
    status: str = Field(..., description="completed | needs_review | failed")
    route: list[str] = Field(..., description="Nodes visited, in order, with their stage")
    trace: list[GraphStep]
    seconds: float
    errors: list[str] = []
    warnings: list[str] = []
    # ingestion
    doc_id: Optional[str] = None
    file_name: Optional[str] = None
    document_type: Optional[str] = None
    type_confidence: Optional[float] = None
    category_group: Optional[str] = None
    num_pages: Optional[int] = None
    num_chunks: Optional[int] = None
    num_entities: Optional[int] = None
    indexed: Optional[bool] = None
    ingest_checks: Optional[dict[str, bool]] = None
    # query
    question: Optional[str] = None
    retrieval_strategy: Optional[str] = None
    attempts: int = 0
    answer: Optional[str] = None
    best_doc_id: Optional[str] = None
    citations: list[Citation] = []
    confidence: Optional[float] = None
    review_required: Optional[bool] = None
    review_reason: Optional[str] = None
    answers: list[GraphAnswer] = []
    retrieved: list[GraphPassage] = []
    # LLM answer generation
    references: list[dict[str, Any]] = []
    llm: Optional[dict[str, Any]] = None
    validation_report: Optional[dict[str, Any]] = None
    rejected_answer: Optional[str] = None

    @classmethod
    def from_state(cls, s: dict) -> "GraphRunResponse":
        return cls(**{k: v for k, v in s.items() if k in cls.model_fields and v is not None})


class GraphIngestResponse(BaseModel):
    received: int
    runs: list[GraphRunResponse]


class GraphStructure(BaseModel):
    nodes: list[dict[str, str]]
    edges: list[dict[str, str]]
    mermaid: str
    settings: dict[str, Any]


class GraphRunSummary(BaseModel):
    run_id: str
    mode: Optional[str] = None
    status: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    doc_id: Optional[str] = None
    file_name: Optional[str] = None
    question: Optional[str] = None
    best_doc_id: Optional[str] = None
    attempts: Optional[int] = None
    seconds: Optional[float] = None
    route: list[str] = []
