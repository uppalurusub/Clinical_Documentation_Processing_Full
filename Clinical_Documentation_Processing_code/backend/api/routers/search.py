"""Semantic search endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.api.dependencies import get_search_service
from backend.schemas import ErrorResponse
from backend.schemas.search import SearchRequest, SearchResponse
from backend.services.search_service import SearchService

router = APIRouter(prefix="/search", tags=["Semantic Search"])


@router.post("", response_model=SearchResponse, summary="Semantic search over indexed chunks or documents",
             responses={409: {"model": ErrorResponse, "description": "Vector index is empty"}})
def search(req: SearchRequest, svc: SearchService = Depends(get_search_service)) -> SearchResponse:
    """Embeds the query with the same model used for indexing and returns the nearest chunks
    (or document cards) from ChromaDB, with similarity score, text, doc id, pages and section.
    Filter by doc_ids, document_types, category_group or page."""
    return svc.search(req)
