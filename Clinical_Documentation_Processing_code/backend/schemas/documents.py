from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from .common import AgentStep


class SectionOut(BaseModel):
    name: str
    start: int
    end: int
    text: str


class EntityOut(BaseModel):
    text: str
    label: str = Field(..., examples=["medication"])
    start: int
    end: int
    negated: bool = False


class DocumentSummary(BaseModel):
    doc_id: str
    file_name: str
    document_type: str = Field(..., examples=["discharge_summary"])
    type_confidence: float
    num_sections: int
    num_entities: int
    num_characters: int
    uploaded_at: Optional[datetime] = None
    status: Literal["processed", "failed"] = "processed"
    errors: list[str] = []
    num_pages: int = 0
    num_chunks: int = 0
    category_group: Optional[str] = Field(None, examples=["clinical_care"])
    extraction_method: Optional[str] = Field(None, examples=["pymupdf"])
    checksum: Optional[str] = Field(None, description="SHA-256 of the uploaded file")
    indexed: bool = Field(False, description="Embedded and stored in the vector index")


class ClassificationAlternative(BaseModel):
    document_type: str
    confidence: float


class ClassificationOut(BaseModel):
    document_type: str = Field(..., examples=["discharge_summary"])
    confidence: float
    category_group: Optional[str] = None
    method: str = Field(..., examples=["hybrid"])
    scores: dict[str, float]
    evidence: list[str]
    alternatives: list[ClassificationAlternative] = []


class DocumentDetail(DocumentSummary):
    sections: list[SectionOut]
    entities: list[EntityOut]
    classification: Optional[ClassificationOut] = None
    metadata: dict[str, Any] = {}
    trace: list[AgentStep] = []
    text: Optional[str] = Field(None, description="Included when include_text=true")


class ClassifyRequest(BaseModel):
    text: str = Field(..., min_length=20, description="Raw document text to classify (not stored)")
    mode: Optional[Literal["rules", "ml", "hybrid"]] = Field(None, description="Override CNLP_CLASSIFIER_MODE")


class CategoryGroupOut(BaseModel):
    id: str
    name: str
    description: str
    document_types: list[str]


class PageOut(BaseModel):
    page_number: int
    char_start: int
    char_end: int
    n_chars: int
    has_text_layer: bool
    text: Optional[str] = None


class PagesResponse(BaseModel):
    doc_id: str
    num_pages: int
    pages: list[PageOut]


class ChunkOut(BaseModel):
    chunk_id: str = Field(..., examples=["discharge_summary_001_ab12cd34::c0003"])
    doc_id: str
    chunk_index: int
    text: str
    char_start: int
    char_end: int
    page_start: int
    page_end: int
    section: str
    document_type: str
    n_chars: int
    n_words: int


class ChunksResponse(BaseModel):
    doc_id: str
    total: int
    offset: int
    limit: int
    chunking: dict[str, Any]
    chunks: list[ChunkOut]


class RechunkRequest(BaseModel):
    chunk_size: Optional[int] = Field(None, ge=50, le=20000)
    chunk_overlap: Optional[int] = Field(None, ge=0)
    unit: Optional[Literal["chars", "words"]] = None
    respect_sections: Optional[bool] = None


class RechunkResponse(BaseModel):
    doc_id: str
    chunking: dict[str, Any]
    num_chunks: int
    avg_size: float
    min_size: int
    max_size: int
    preview: list[ChunkOut]


class UploadResult(BaseModel):
    file_name: str
    accepted: bool
    document: Optional[DocumentSummary] = None
    reason: Optional[str] = None
    duplicate_of: Optional[str] = Field(None, description="Existing doc_id with identical content")
    graph_run_id: Optional[str] = Field(None, description="LangGraph run file: outputs/graph_runs/<id>.json")
    graph_route: list[str] = []


class UploadResponse(BaseModel):
    received: int
    accepted: int
    rejected: int
    results: list[UploadResult]


class DocumentListResponse(BaseModel):
    total: int
    documents: list[DocumentSummary]


class DocumentTypeOut(BaseModel):
    id: str
    name: str
    priority: str
    description: str
    typical_sections: list[str]
    key_entities: list[str]


class DeleteResponse(BaseModel):
    doc_id: str
    deleted: bool
