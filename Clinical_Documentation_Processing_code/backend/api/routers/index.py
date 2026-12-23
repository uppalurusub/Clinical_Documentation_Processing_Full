"""Vector index endpoints: index, rebuild, stats, list, delete, validate."""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Query

from backend.api.dependencies import get_indexing_service
from backend.schemas import ErrorResponse
from backend.schemas.search import (IndexedDocument, IndexResult, IndexStats, IndexValidationReport,
                                    RebuildRequest, RebuildResponse, ValidationRequest)
from backend.services.indexing_service import IndexingService

router = APIRouter(prefix="/index", tags=["Vector Index"])
NOT_FOUND = {404: {"model": ErrorResponse, "description": "Document not found"}}


@router.get("/stats", response_model=IndexStats, summary="Embedding model and ChromaDB statistics")
def stats(svc: IndexingService = Depends(get_indexing_service)) -> IndexStats:
    return IndexStats(**svc.stats())


@router.get("/documents", response_model=list[IndexedDocument], summary="Documents in the vector index")
def indexed_documents(svc: IndexingService = Depends(get_indexing_service)) -> list[IndexedDocument]:
    return [IndexedDocument(**{k: m.get(k) for k in IndexedDocument.model_fields}) for m in svc.indexed_documents()]


@router.post("/documents/{doc_id}", response_model=IndexResult, responses=NOT_FOUND,
             summary="Embed and index one document")
def index_document(doc_id: str, force: bool = Query(False, description="Re-embed even if unchanged"),
                   svc: IndexingService = Depends(get_indexing_service)) -> IndexResult:
    """Runs AG-3.1: embeds the document's chunks with the configured Sentence Transformers model
    and stores vectors, chunk text and metadata in ChromaDB. Unchanged documents are skipped."""
    return IndexResult(**svc.index_document(doc_id, force))


@router.delete("/documents/{doc_id}", summary="Remove a document's vectors (the document itself is kept)")
def delete_document_vectors(doc_id: str, svc: IndexingService = Depends(get_indexing_service)) -> dict:
    return {"doc_id": doc_id, "vectors_deleted": svc.delete(doc_id)}


@router.post("/rebuild", response_model=RebuildResponse, summary="Index every processed document")
def rebuild(req: RebuildRequest = RebuildRequest(),
            svc: IndexingService = Depends(get_indexing_service)) -> RebuildResponse:
    t0 = time.perf_counter()
    results = [IndexResult(**r) for r in svc.rebuild(req.force, req.reset)]
    count = lambda s: sum(r.status == s for r in results)
    return RebuildResponse(total=len(results), indexed=count("indexed"), skipped=count("skipped"),
                           failed=count("failed"), seconds=round(time.perf_counter() - t0, 3), results=results)


@router.post("/validate", response_model=IndexValidationReport,
             summary="Check every indexed chunk is stored correctly and can be retrieved")
def validate(req: ValidationRequest = ValidationRequest(),
             svc: IndexingService = Depends(get_indexing_service)) -> IndexValidationReport:
    """Compares ChromaDB with outputs/chunks/*.jsonl (ids, text, page metadata), then probes retrieval:
    each chunk's stored vector must return itself first, and a sentence taken from the chunk is
    used as a natural-language query to measure excerpt Recall@k and MRR."""
    return IndexValidationReport(**svc.validate(req.k, req.max_chunks))
