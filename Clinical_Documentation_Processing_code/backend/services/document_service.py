"""Document use cases: upload (with PDF checks and de-duplication), list, get, delete,
pages, chunks, re-chunking, classification of raw text, categories and sample loading."""
from __future__ import annotations

import logging
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from backend.agents.contracts import DocumentState
from backend.core.models import ProjectConfig
from backend.core.settings import Settings
from backend.implementations.base import DocumentProcessor, DocumentRepository
from backend.ingestion.classifier import DocumentClassifier
from backend.ingestion.pdf_handler import sha256, validate_pdf_bytes
from backend.ingestion.text_cleaner import TextCleaner
from backend.schemas import (CategoryGroupOut, ChunkOut, ChunksResponse, ClassificationOut,
                             DocumentDetail, DocumentSummary, DocumentTypeOut, PageOut, PagesResponse,
                             RechunkRequest, RechunkResponse, UploadResponse, UploadResult)
from .errors import InvalidInputError, NotFoundError

log = logging.getLogger("api.documents")


class DocumentService:
    def __init__(self, settings: Settings, cfg: ProjectConfig,
                 repository: DocumentRepository, processor: DocumentProcessor,
                 classifier: Optional[DocumentClassifier] = None, cleaner: Optional[TextCleaner] = None,
                 category_groups: Optional[dict] = None, classifier_factory=None, indexer=None,
                 graph=None):
        self.settings = settings
        self.cfg = cfg
        self.repo = repository
        self.processor = processor
        self.classifier = classifier
        self.cleaner = cleaner
        self.category_groups = category_groups or {}
        self.classifier_factory = classifier_factory     # builds a classifier for a given mode
        self.indexer = indexer                           # IndexingService (embeddings + ChromaDB)
        self.graph = graph                               # GraphService (LangGraph orchestration)

    # ---------- mapping ----------
    def _require(self, doc_id: str) -> DocumentState:
        state = self.repo.get(doc_id)
        if state is None:
            raise NotFoundError(f"Document '{doc_id}' not found")
        return state

    def _summary(self, state: DocumentState) -> DocumentSummary:
        meta = self.repo.get_metadata(state.doc_id)
        return DocumentSummary(
            doc_id=state.doc_id,
            file_name=meta.get("file_name", Path(state.file_path).name),
            document_type=state.document_type,
            type_confidence=state.type_confidence,
            num_sections=len(state.sections),
            num_entities=len(state.entities),
            num_characters=len(state.raw_text),
            uploaded_at=meta.get("uploaded_at"),
            status="failed" if state.errors else "processed",
            errors=state.errors,
            num_pages=len(state.pages) or (1 if state.raw_text else 0),
            num_chunks=state.metadata.get("num_chunks", 0),
            category_group=state.classification.get("category_group"),
            extraction_method=state.metadata.get("extraction_method"),
            checksum=meta.get("checksum"),
            indexed=bool(meta.get("index")),
        )

    # ---------- file checks ----------
    def _check_file(self, file_name: str, content: bytes) -> Optional[str]:
        ext = Path(file_name).suffix.lower()
        if ext not in self.settings.allowed_extensions:
            return f"Unsupported file type '{ext}'. Allowed: {', '.join(self.settings.allowed_extensions)}"
        if not content:
            return "File is empty"
        if len(content) > self.settings.max_upload_bytes:
            return f"File is larger than {self.settings.max_upload_mb} MB"
        if ext == ".pdf":
            check = validate_pdf_bytes(content, self.settings.max_pdf_pages)
            if not check.ok:
                return check.reason
        return None

    # ---------- upload ----------
    def ingest_bytes(self, file_name: str, content: bytes) -> UploadResult:
        reason = self._check_file(file_name, content)
        if reason:
            return UploadResult(file_name=file_name, accepted=False, reason=reason)

        checksum = sha256(content)
        if self.settings.deduplicate_uploads:
            existing = self.repo.find_by_checksum(checksum)
            if existing and self.repo.get(existing):
                return UploadResult(file_name=file_name, accepted=True, duplicate_of=existing,
                                    document=self._summary(self.repo.get(existing)),
                                    reason=f"Identical content already stored as '{existing}'")

        doc_id = self.repo.new_doc_id(file_name)
        path = self.repo.save_upload(doc_id, file_name, content)
        if self.graph is not None and self.settings.orchestrator == "langgraph":
            return self._ingest_with_graph(doc_id, path, file_name, checksum, len(content))
        state = self.processor.process(path)
        self.repo.attach_metadata(doc_id, file_name=file_name, checksum=checksum,
                                  size_bytes=len(content),
                                  uploaded_at=datetime.now(timezone.utc).isoformat(),
                                  processor=self.processor.name)
        index_note = None
        if self.indexer and self.settings.auto_index and not state.errors:
            res = self.indexer.index_document(doc_id, force=True)
            if res["status"] != "indexed" or res.get("reason"):
                index_note = f"indexing {res['status']}: {res.get('reason')}"
        stored = self.repo.get(doc_id) or state
        log.info("Uploaded %s -> %s (%s, %.2f, %d pages, %d chunks)", file_name, doc_id,
                 stored.document_type, stored.type_confidence, len(stored.pages),
                 stored.metadata.get("num_chunks", 0))
        reasons = [r for r in ("; ".join(stored.errors), stored.metadata.get("warning"), index_note) if r]
        return UploadResult(file_name=file_name, accepted=not stored.errors, document=self._summary(stored),
                            reason="; ".join(reasons) or None)

    def _ingest_with_graph(self, doc_id: str, path: Path, file_name: str, checksum: str,
                           size: int) -> UploadResult:
        """Clinical RAG graph, ingest workflow: intake -> extraction -> retrieval (index) -> validation."""
        run = self.graph.ingest(doc_id, str(path), file_name, checksum, size)
        stored = self.repo.get(doc_id)
        notes = run.get("errors", []) + run.get("warnings", [])
        if run.get("status") == "needs_review":
            failed = [k for k, ok in run.get("ingest_checks", {}).items() if not ok]
            notes.append(f"needs review: {', '.join(failed)}")
        log.info("Uploaded %s -> %s via graph run %s (%s)", file_name, doc_id, run["run_id"], run.get("status"))
        return UploadResult(file_name=file_name, accepted=run.get("status") != "failed",
                            document=self._summary(stored) if stored else None,
                            reason="; ".join(notes) or None, graph_run_id=run["run_id"],
                            graph_route=run.get("route", []))

    def upload(self, files: list[tuple[str, bytes]]) -> UploadResponse:
        results = [self.ingest_bytes(name, data) for name, data in files]
        accepted = sum(r.accepted for r in results)
        return UploadResponse(received=len(results), accepted=accepted,
                              rejected=len(results) - accepted, results=results)

    def _load_folder(self, folder: Path) -> UploadResponse:
        if not Path(folder).exists():
            raise NotFoundError(f"Folder not found: {folder}")
        files = sorted(p for p in Path(folder).rglob("*")
                       if p.is_file() and p.suffix.lower() in self.settings.allowed_extensions)
        return self.upload([(p.name, p.read_bytes()) for p in files])

    def load_samples(self) -> UploadResponse:
        return self._load_folder(self.settings.samples_dir)

    def load_dataset(self) -> UploadResponse:
        return self._load_folder(self.settings.dataset_dir)

    # ---------- read / delete ----------
    def list_documents(self, document_type: Optional[str] = None,
                       category_group: Optional[str] = None) -> list[DocumentSummary]:
        out = []
        for doc_id in self.repo.list_ids():
            state = self.repo.get(doc_id)
            if not state:
                continue
            if document_type and state.document_type != document_type:
                continue
            if category_group and state.classification.get("category_group") != category_group:
                continue
            out.append(self._summary(state))
        return out

    def get_document(self, doc_id: str, include_text: bool = False) -> DocumentDetail:
        state = self._require(doc_id)
        return DocumentDetail(
            **self._summary(state).model_dump(),
            sections=[{"name": s.name, "start": s.start, "end": s.end, "text": s.text} for s in state.sections],
            entities=[vars(e) for e in state.entities],
            classification=ClassificationOut(**state.classification) if state.classification else None,
            metadata=state.metadata,
            trace=state.trace,
            text=state.raw_text if include_text else None,
        )

    def delete_document(self, doc_id: str) -> bool:
        if self.indexer and self.repo.get(doc_id):
            self.indexer.delete(doc_id)                  # vectors go with the document
        if not self.repo.delete(doc_id):
            raise NotFoundError(f"Document '{doc_id}' not found")
        log.info("Deleted %s", doc_id)
        return True

    # ---------- pages & chunks ----------
    def get_pages(self, doc_id: str, include_text: bool = True) -> PagesResponse:
        state = self._require(doc_id)
        pages = [PageOut(page_number=p.page_number, char_start=p.char_start, char_end=p.char_end,
                         n_chars=len(p.text), has_text_layer=p.has_text_layer,
                         text=p.text if include_text else None) for p in state.pages]
        return PagesResponse(doc_id=doc_id, num_pages=len(pages), pages=pages)

    def get_chunks(self, doc_id: str, offset: int = 0, limit: int = 50,
                   page: Optional[int] = None) -> ChunksResponse:
        state = self._require(doc_id)
        chunks = self.repo.get_chunks(doc_id)
        if page is not None:
            chunks = [c for c in chunks if c.page_start <= page <= c.page_end]
        return ChunksResponse(doc_id=doc_id, total=len(chunks), offset=offset, limit=limit,
                              chunking=state.metadata.get("chunking", {}),
                              chunks=[ChunkOut(**vars(c)) for c in chunks[offset:offset + limit]])

    def rechunk(self, doc_id: str, req: RechunkRequest) -> RechunkResponse:
        state = self._require(doc_id)
        if not hasattr(self.processor, "rechunk"):
            raise InvalidInputError(f"Processor '{self.processor.name}' does not support re-chunking")
        try:
            state = self.processor.rechunk(state, size=req.chunk_size, overlap=req.chunk_overlap,
                                           unit=req.unit, respect_sections=req.respect_sections)
        except ValueError as exc:
            raise InvalidInputError(str(exc)) from None
        self.repo.refresh(doc_id)
        if self.indexer and self.settings.auto_index:
            self.indexer.index_document(doc_id, force=True)   # keep the vector index in step
        sizes = [c.n_chars if state.metadata["chunking"]["unit"] == "chars" else c.n_words for c in state.chunks]
        return RechunkResponse(
            doc_id=doc_id, chunking=state.metadata["chunking"], num_chunks=len(state.chunks),
            avg_size=round(statistics.mean(sizes), 1) if sizes else 0.0,
            min_size=min(sizes, default=0), max_size=max(sizes, default=0),
            preview=[ChunkOut(**vars(c)) for c in state.chunks[:3]])

    # ---------- classification ----------
    def classify_text(self, text: str, mode: Optional[str] = None) -> ClassificationOut:
        if self.classifier is None:
            raise InvalidInputError("No document classifier configured")
        clf = self.classifier_factory(mode) if (mode and self.classifier_factory) else self.classifier
        cleaned = self.cleaner.clean_text(text) if self.cleaner else text
        return ClassificationOut(**clf.classify(cleaned).as_dict())

    def categories(self) -> list[CategoryGroupOut]:
        return [CategoryGroupOut(id=k, name=v["name"], description=v["description"],
                                 document_types=v["document_types"]) for k, v in self.category_groups.items()]

    def document_types(self) -> list[DocumentTypeOut]:
        return [DocumentTypeOut(**{k: getattr(d, k) for k in DocumentTypeOut.model_fields})
                for d in self.cfg.document_types]
