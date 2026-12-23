"""Document upload and management endpoints."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Query, UploadFile, status

from backend.api.dependencies import get_document_service
from backend.schemas import (CategoryGroupOut, ChunksResponse, ClassificationOut, ClassifyRequest,
                             DeleteResponse, DocumentDetail, DocumentListResponse, DocumentTypeOut,
                             ErrorResponse, PagesResponse, RechunkRequest, RechunkResponse,
                             UploadResponse)
from backend.services import DocumentService

router = APIRouter(prefix="/documents", tags=["Documents"])
NOT_FOUND = {404: {"model": ErrorResponse, "description": "Document not found"}}


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED,
             summary="Upload one or more clinical documents")
async def upload_documents(
    files: list[UploadFile] = File(..., description="TXT, PDF or DOCX files"),
    svc: DocumentService = Depends(get_document_service),
) -> UploadResponse:
    """Checks each file (type, size; PDFs: valid header, not password-protected, page limit),
    skips exact duplicates, then runs AG-1.1 text extraction & chunking (PyMuPDF),
    AG-1.2 document classification and AG-2 sections & entities. Saves the document
    record (JSON) and its chunks (JSONL). Each file is accepted or rejected on its own."""
    payload = [(f.filename or "unnamed", await f.read()) for f in files]
    return svc.upload(payload)


@router.post("/load-samples", response_model=UploadResponse, status_code=status.HTTP_201_CREATED,
             summary="Load the synthetic sample documents")
def load_samples(svc: DocumentService = Depends(get_document_service)) -> UploadResponse:
    """Processes every file in data/samples/ as if it had been uploaded."""
    return svc.load_samples()


@router.post("/load-dataset", response_model=UploadResponse, status_code=status.HTTP_201_CREATED,
             summary="Load the sample clinical document dataset")
def load_dataset(svc: DocumentService = Depends(get_document_service)) -> UploadResponse:
    """Processes every PDF/TXT/DOCX under data/dataset/ (create it with
    `python -m backend.dataset.generate_dataset`)."""
    return svc.load_dataset()


@router.get("", response_model=DocumentListResponse, summary="List processed documents")
def list_documents(
    document_type: Optional[str] = Query(None, description="Filter by type, e.g. lab_report"),
    category_group: Optional[str] = Query(None, description="clinical_care | diagnostics | clinical_research"),
    svc: DocumentService = Depends(get_document_service),
) -> DocumentListResponse:
    docs = svc.list_documents(document_type, category_group)
    return DocumentListResponse(total=len(docs), documents=docs)


@router.get("/types", response_model=list[DocumentTypeOut], summary="Supported document types")
def document_types(svc: DocumentService = Depends(get_document_service)) -> list[DocumentTypeOut]:
    return svc.document_types()


@router.get("/categories", response_model=list[CategoryGroupOut], summary="Document category groups")
def categories(svc: DocumentService = Depends(get_document_service)) -> list[CategoryGroupOut]:
    return svc.categories()


@router.post("/classify", response_model=ClassificationOut, summary="Classify raw text (not stored)")
def classify(req: ClassifyRequest, svc: DocumentService = Depends(get_document_service)) -> ClassificationOut:
    """Runs the Document Classification Agent's classifier on pasted text and returns the type,
    confidence, category group, per-type scores and the evidence behind the decision."""
    return svc.classify_text(req.text, req.mode)


@router.get("/{doc_id}/pages", response_model=PagesResponse, responses=NOT_FOUND,
            summary="Cleaned text per page")
def get_pages(doc_id: str, include_text: bool = Query(True),
              svc: DocumentService = Depends(get_document_service)) -> PagesResponse:
    return svc.get_pages(doc_id, include_text)


@router.get("/{doc_id}/chunks", response_model=ChunksResponse, responses=NOT_FOUND,
            summary="Chunks with document id and page references")
def get_chunks(doc_id: str,
               offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=500),
               page: Optional[int] = Query(None, ge=1, description="Only chunks that touch this page"),
               svc: DocumentService = Depends(get_document_service)) -> ChunksResponse:
    return svc.get_chunks(doc_id, offset, limit, page)


@router.post("/{doc_id}/rechunk", response_model=RechunkResponse,
             responses={**NOT_FOUND, 422: {"model": ErrorResponse, "description": "Invalid chunk settings"}},
             summary="Re-chunk a document with a different size or overlap")
def rechunk(doc_id: str, req: RechunkRequest,
            svc: DocumentService = Depends(get_document_service)) -> RechunkResponse:
    """Fields left empty use the CNLP_CHUNK_* settings. Replaces outputs/chunks/<doc_id>.jsonl."""
    return svc.rechunk(doc_id, req)


@router.get("/{doc_id}", response_model=DocumentDetail, responses=NOT_FOUND,
            summary="Get a processed document")
def get_document(
    doc_id: str,
    include_text: bool = Query(False, description="Include the full normalised text"),
    svc: DocumentService = Depends(get_document_service),
) -> DocumentDetail:
    return svc.get_document(doc_id, include_text)


@router.delete("/{doc_id}", response_model=DeleteResponse, responses=NOT_FOUND,
               summary="Delete a document and its files")
def delete_document(doc_id: str, svc: DocumentService = Depends(get_document_service)) -> DeleteResponse:
    return DeleteResponse(doc_id=doc_id, deleted=svc.delete_document(doc_id))
