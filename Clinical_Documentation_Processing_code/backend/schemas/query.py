from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, field_validator

from .common import AgentStep, Citation


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=1000,
                          examples=["What medications was the patient discharged on?"])
    doc_ids: Optional[list[str]] = Field(
        None, description="Limit the search to these documents. Omit to search all documents.")
    document_types: Optional[list[str]] = Field(
        None, description="Limit the search to these document types, e.g. ['lab_report'].")
    top_k: Optional[int] = Field(None, ge=1, le=20, description="Passages retrieved per document")
    max_documents: Optional[int] = Field(None, ge=1, le=100, description="Documents returned")
    include_trace: bool = Field(False, description="Return per-agent timings")

    @field_validator("question")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("question must contain at least 3 characters")
        return v


class RetrievedPassage(BaseModel):
    chunk_id: str
    section: str
    text: str
    score: float


class DocumentAnswer(BaseModel):
    doc_id: str
    document_type: str
    answer: str
    citations: list[Citation]
    confidence: float
    review_required: bool
    review_reason: str
    retrieval_score: float
    passages: list[RetrievedPassage] = []
    trace: Optional[list[AgentStep]] = None


class QueryResponse(BaseModel):
    query_id: str
    question: str
    answer: str = Field(..., description="Best answer across the searched documents")
    best_doc_id: Optional[str] = None
    review_required: bool
    documents_searched: int
    results: list[DocumentAnswer]
    elapsed_seconds: float
    engine: str
    graph_run_id: Optional[str] = None
    graph_route: list[str] = []
    retrieval_attempts: int = 1
