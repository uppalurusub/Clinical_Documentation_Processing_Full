"""RAG query endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.api.dependencies import get_query_service
from backend.schemas import ErrorResponse, QueryRequest, QueryResponse
from backend.services import QueryService

router = APIRouter(prefix="/query", tags=["RAG Query"])


@router.post("", response_model=QueryResponse, summary="Ask a question over processed documents",
             responses={404: {"model": ErrorResponse, "description": "Unknown doc_ids"},
                        409: {"model": ErrorResponse, "description": "No documents to search"}})
def query(req: QueryRequest, svc: QueryService = Depends(get_query_service)) -> QueryResponse:
    """Runs AG-3 retrieval, AG-4 answering and AG-5 validation on each selected document,
    ranks the answers and returns the best one with citations. Each query is saved to
    outputs/queries/<query_id>.json."""
    return svc.query(req)
