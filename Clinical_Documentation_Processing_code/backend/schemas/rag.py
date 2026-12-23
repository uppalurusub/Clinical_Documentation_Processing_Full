"""Schemas for the end-to-end RAG endpoints."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=1000,
                          examples=["What medications was the patient discharged on?"])
    doc_ids: Optional[list[str]] = None
    document_types: Optional[list[str]] = None
    category_group: Optional[str] = None
    top_k: Optional[int] = Field(None, ge=1, le=30, description="Chunks in the prompt (default CNLP_RAG_TOP_K)")


class Reference(BaseModel):
    id: str = Field(..., examples=["S1"])
    doc_id: str
    file_name: Optional[str] = None
    document_type: Optional[str] = None
    section: Optional[str] = None
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    chunk_id: str
    score: float
    char_start: int = Field(..., description="Offset of the supporting sentence in the document text")
    char_end: int
    quote: str = Field(..., description="The sentence in the chunk that supports the answer")
    chunk_pages: Optional[str] = Field(None, description="Pages covered by the whole retrieved chunk")
    evidence_heading: Optional[str] = Field(None, description="Heading the supporting sentence sits under")
    cited: bool = Field(..., description="True if the answer cites this source")


class AskResponse(BaseModel):
    run_id: str
    question: str
    answer: str
    status: str = Field(..., description="completed | needs_review | failed")
    review_required: bool
    review_reason: str
    confidence: float
    evidence_relevance: Optional[float] = Field(None, description="Question vs cited evidence, 0-1")
    references: list[Reference]
    validation: Optional[dict[str, Any]] = None
    llm: Optional[dict[str, Any]] = Field(None, description="provider, model, usage, latency, cached")
    retrieval_strategy: Optional[str] = None
    retrieval_attempts: int = 0
    generations: int = 0
    route: list[str]
    warnings: list[str] = []
    rejected_answer: Optional[str] = Field(None, description="LLM draft rejected by validation (audit)")
    seconds: float


class RetrieveRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)
    top_k: int = Field(6, ge=1, le=50)
    strategy: Literal["semantic", "keyword", "hybrid"] = "semantic"
    doc_ids: Optional[list[str]] = None
    document_types: Optional[list[str]] = None
    category_group: Optional[str] = None
    page: Optional[int] = Field(None, ge=1)
    min_score: float = Field(-1.0, ge=-1.0, le=1.0)


class RetrieveResponse(BaseModel):
    question: str
    strategy: str
    k: int
    embedding_model: str
    query_embedding_dim: int
    took_ms: float
    warnings: list[str] = []
    passages: list[dict[str, Any]]


class LLMTestResponse(BaseModel):
    ok: bool
    provider: str
    model: str
    reply: Optional[str] = None
    latency_seconds: float
    usage: dict[str, Any] = {}
    error: Optional[dict[str, Any]] = None
