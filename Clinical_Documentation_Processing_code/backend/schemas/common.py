"""Schemas shared by several endpoints."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    error: str = Field(..., examples=["not_found"])
    detail: Any = Field(None, examples=["Document 'abc' not found"])
    path: Optional[str] = None


class Citation(BaseModel):
    doc_id: str
    section: str
    start: int = Field(..., description="Character offset in the normalised document text")
    end: int
    quote: str
    page_start: Optional[int] = Field(None, description="1-based page where the quote starts")
    page_end: Optional[int] = None


class AgentStep(BaseModel):
    agent: str = Field(..., examples=["AG-3"])
    name: str
    seconds: float
    notes: str
