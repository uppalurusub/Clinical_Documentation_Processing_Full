"""Clinical RAG graph endpoints (LangGraph orchestration of the five agents)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status

from backend.api.dependencies import get_document_service, get_graph_service
from backend.schemas import (ErrorResponse, GraphIngestResponse, GraphQueryRequest, GraphRunResponse,
                             GraphRunSummary, GraphStructure)
from backend.services import DocumentService
from backend.services.errors import InvalidInputError
from backend.services.graph_service import GraphService

router = APIRouter(prefix="/graph", tags=["Clinical RAG Graph"])


@router.get("/structure", response_model=GraphStructure, summary="Nodes, edges and Mermaid diagram")
def structure(svc: GraphService = Depends(get_graph_service)) -> GraphStructure:
    return GraphStructure(**svc.structure())


@router.post("/query", response_model=GraphRunResponse, summary="Run the query workflow",
             responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}})
def query(req: GraphQueryRequest, svc: GraphService = Depends(get_graph_service)) -> GraphRunResponse:
    """retrieval (AG-3) -> answer (AG-4) -> validation (AG-5). If nothing is found or the answer
    needs review, validation routes back to retrieval for a wider hybrid search (up to
    CNLP_GRAPH_MAX_ATTEMPTS). Returns the full route, per-node timings and all passages."""
    run = svc.query(req.question, req.doc_ids, req.document_types, req.category_group, req.top_k, req.max_documents)
    return GraphRunResponse.from_state(svc.public(run))


@router.post("/ingest", response_model=GraphIngestResponse, status_code=status.HTTP_201_CREATED,
             summary="Run the ingestion workflow for uploaded files")
async def ingest(files: list[UploadFile] = File(...),
                 docs: DocumentService = Depends(get_document_service),
                 svc: GraphService = Depends(get_graph_service)) -> GraphIngestResponse:
    """intake (AG-1) -> extraction (AG-2) -> retrieval/indexing (AG-3) -> validation (AG-5).
    File checks and duplicate detection run first, exactly as for /documents/upload."""
    payload = [(f.filename or "unnamed", await f.read()) for f in files]
    runs = []
    for res in docs.upload(payload).results:
        if res.graph_run_id:
            runs.append(GraphRunResponse.from_state(svc.get_run(res.graph_run_id)))
        else:                                    # rejected or duplicate: no graph run
            runs.append(GraphRunResponse(run_id="-", mode="ingest", status="failed" if not res.accepted else "completed",
                                         route=[], trace=[], seconds=0.0, file_name=res.file_name,
                                         doc_id=res.duplicate_of, errors=[res.reason] if res.reason else []))
    return GraphIngestResponse(received=len(runs), runs=runs)


@router.post("/ingest-and-query", response_model=GraphRunResponse, status_code=status.HTTP_201_CREATED,
             summary="Ingest one file and answer a question about it in a single graph run")
async def ingest_and_query(file: UploadFile = File(...), question: str = Form(..., min_length=3),
                           docs: DocumentService = Depends(get_document_service),
                           svc: GraphService = Depends(get_graph_service)) -> GraphRunResponse:
    """Full path through all five nodes: after the ingestion quality gate passes, validation routes
    the same run into the query workflow, limited to the new document."""
    name, content = file.filename or "unnamed", await file.read()
    reason = docs._check_file(name, content)
    if reason:
        raise InvalidInputError(reason)
    from backend.ingestion.pdf_handler import sha256
    doc_id = docs.repo.new_doc_id(name)
    path = docs.repo.save_upload(doc_id, name, content)
    run = svc.ingest(doc_id, str(path), name, sha256(content), len(content), question=question)
    return GraphRunResponse.from_state(svc.public(run))


@router.get("/runs", response_model=list[GraphRunSummary], summary="Saved graph runs (newest first)")
def runs(limit: int = Query(50, ge=1, le=500), svc: GraphService = Depends(get_graph_service)) -> list[GraphRunSummary]:
    return [GraphRunSummary(**r) for r in svc.list_runs(limit)]


@router.get("/runs/{run_id}", response_model=GraphRunResponse, summary="One saved graph run",
            responses={404: {"model": ErrorResponse}})
def get_run(run_id: str, svc: GraphService = Depends(get_graph_service)) -> GraphRunResponse:
    return GraphRunResponse.from_state(svc.get_run(run_id))
