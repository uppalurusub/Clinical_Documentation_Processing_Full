"""Schemas for semantic search and the vector index."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=2000, examples=["patient discharged on blood thinner"])
    top_k: Optional[int] = Field(None, ge=1, le=100, description="Defaults to CNLP_SEARCH_TOP_K")
    scope: Literal["chunks", "documents"] = Field("chunks", description="Search chunks or whole-document cards")
    doc_ids: Optional[list[str]] = None
    document_types: Optional[list[str]] = Field(None, examples=[["discharge_summary"]])
    category_group: Optional[str] = Field(None, examples=["clinical_care"])
    page: Optional[int] = Field(None, ge=1, description="Only chunks that touch this page")
    min_score: Optional[float] = Field(None, ge=-1.0, le=1.0, description="Drop hits below this similarity")


class SearchHitOut(BaseModel):
    rank: int
    score: float = Field(..., description="Similarity, higher is better (cosine: 1 - distance)")
    id: str
    doc_id: str
    text: str
    file_name: Optional[str] = None
    document_type: Optional[str] = None
    category_group: Optional[str] = None
    section: Optional[str] = None
    chunk_index: Optional[int] = None
    page_start: Optional[int] = None
    page_end: Optional[int] = None


class SearchResponse(BaseModel):
    query: str
    scope: str
    embedding_model: str
    provider: str
    total: int
    took_ms: float
    hits: list[SearchHitOut]


class IndexResult(BaseModel):
    doc_id: str
    status: Literal["indexed", "skipped", "failed"]
    vectors: int
    seconds: float
    reason: Optional[str] = None


class RebuildRequest(BaseModel):
    force: bool = Field(False, description="Re-embed even unchanged documents")
    reset: bool = Field(False, description="Drop the current model's collections first")


class RebuildResponse(BaseModel):
    total: int
    indexed: int
    skipped: int
    failed: int
    seconds: float
    results: list[IndexResult]


class IndexStats(BaseModel):
    embedding: dict[str, Any]
    store: dict[str, Any]
    documents_in_repository: int
    documents_indexed: int
    documents_not_indexed: list[str]


class IndexedDocument(BaseModel):
    doc_id: str
    file_name: Optional[str] = None
    document_type: Optional[str] = None
    category_group: Optional[str] = None
    num_pages: Optional[int] = None
    num_chunks: Optional[int] = None
    embedding_model: Optional[str] = None
    indexed_at: Optional[str] = None


class ValidationRequest(BaseModel):
    k: int = Field(5, ge=1, le=50, description="Top-k used for the excerpt retrieval probe")
    max_chunks: int = Field(300, ge=1, le=100000, description="Sample size for retrieval probes")


class IndexValidationReport(BaseModel):
    passed: bool
    validated_at: str
    embedding_model: str
    provider: str
    documents_checked: int
    documents_not_indexed: list[str]
    chunks_expected: int
    chunks_in_store: int
    missing_chunks: int
    unexpected_chunks: int
    text_mismatches: int
    metadata_mismatches: int
    probes: int
    exact_self_retrieval_at_1: Optional[float]
    probes_with_identical_vectors: int = 0
    excerpt_probes: int
    excerpt_mrr: Optional[float]
    k: int
    seconds: float
    model_config = {"extra": "allow"}             # keeps excerpt_recall_at_<k>
