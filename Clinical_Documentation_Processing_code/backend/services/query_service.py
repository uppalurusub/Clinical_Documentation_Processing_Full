"""RAG query use case: pick documents, run the engine, rank answers, save a query log file."""
from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone

from backend.agents.contracts import DocumentState
from backend.core.file_store import FileStore
from backend.core.settings import Settings
from backend.implementations.base import DocumentRepository, RAGEngine
from backend.ingestion.chunker import PageMap
from backend.schemas import (Citation, DocumentAnswer, QueryRequest, QueryResponse,
                             RetrievedPassage)
from .errors import NoDocumentsError, NotFoundError

log = logging.getLogger("api.query")
NO_ANSWER = "No supporting passage found in the selected documents."


class QueryService:
    def __init__(self, settings: Settings, repository: DocumentRepository,
                 engine: RAGEngine, store: FileStore, graph=None):
        self.settings = settings
        self.repo = repository
        self.engine = engine
        self.store = store
        self.graph = graph                       # GraphService; used when CNLP_ORCHESTRATOR=langgraph

    def _select(self, req: QueryRequest) -> list[DocumentState]:
        if req.doc_ids:
            missing = [d for d in req.doc_ids if self.repo.get(d) is None]
            if missing:
                raise NotFoundError(f"Unknown doc_ids: {', '.join(missing)}")
            docs = [self.repo.get(d) for d in req.doc_ids]
        else:
            docs = [self.repo.get(d) for d in self.repo.list_ids()]
        if req.document_types:
            docs = [d for d in docs if d.document_type in req.document_types]
        docs = [d for d in docs if d and d.raw_text]
        if not docs:
            raise NoDocumentsError("No processed documents match the request. Upload documents first.")
        return docs

    @staticmethod
    def _cite(state: DocumentState, c) -> Citation:
        """Add page references to a citation using the document's page map."""
        if state.pages:
            pmap = PageMap(state.pages)
            return Citation(**vars(c), page_start=pmap.page_at(c.start), page_end=pmap.page_at(max(c.end - 1, c.start)))
        return Citation(**vars(c))

    @classmethod
    def _to_answer(cls, state: DocumentState, include_trace: bool) -> DocumentAnswer:
        return DocumentAnswer(
            doc_id=state.doc_id,
            document_type=state.document_type,
            answer=state.answer,
            citations=[cls._cite(state, c) for c in state.citations],
            confidence=state.confidence,
            review_required=state.review_required,
            review_reason=state.review_reason,
            retrieval_score=state.retrieved_chunks[0].score if state.retrieved_chunks else 0.0,
            passages=[RetrievedPassage(chunk_id=c.chunk_id, section=c.section, text=c.text, score=c.score)
                      for c in state.retrieved_chunks],
            trace=state.trace if include_trace else None,
        )

    def _query_with_graph(self, req: QueryRequest, docs: list[DocumentState], t0: float) -> QueryResponse:
        """Clinical RAG graph, query workflow: retrieval -> answer -> validation (-> retry)."""
        run = self.graph.query(req.question, [d.doc_id for d in docs], None, None, req.top_k, req.max_documents)
        steps = [{"agent": t["agent"], "name": t["node"], "seconds": t["seconds"], "notes": t["notes"]}
                 for t in run.get("trace", [])]
        results = [DocumentAnswer(
            doc_id=a["doc_id"], document_type=a["document_type"], answer=a["answer"],
            citations=[Citation(**c) for c in a["citations"]], confidence=a["confidence"],
            review_required=a["review_required"], review_reason=a["review_reason"],
            retrieval_score=a["retrieval_score"], passages=[RetrievedPassage(**p) for p in a["passages"]],
            trace=steps if req.include_trace else None) for a in run.get("answers", [])]
        return QueryResponse(
            query_id=f"q_{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{uuid.uuid4().hex[:6]}",
            question=req.question, answer=run.get("answer") or NO_ANSWER, best_doc_id=run.get("best_doc_id"),
            review_required=run.get("review_required", True), documents_searched=len(docs), results=results,
            elapsed_seconds=round(time.perf_counter() - t0, 4),
            engine=f"langgraph:{run.get('retrieval_strategy', '-')}", graph_run_id=run["run_id"],
            graph_route=run.get("route", []), retrieval_attempts=run.get("attempts", 0))

    def query(self, req: QueryRequest) -> QueryResponse:
        t0 = time.perf_counter()
        docs = self._select(req)
        if self.graph is not None and self.settings.orchestrator == "langgraph":
            resp = self._query_with_graph(req, docs, t0)
            self.store.save_json(resp.model_dump(mode="json"), "queries", f"{resp.query_id}.json")
            log.info("Query %s via graph %s -> best=%s", resp.query_id, resp.graph_run_id, resp.best_doc_id)
            return resp
        top_k = req.top_k or self.settings.top_k
        max_docs = req.max_documents or self.settings.max_documents_per_query

        states = self.engine.answer(req.question, docs, top_k)
        answers = [self._to_answer(s, req.include_trace) for s in states if s.citations]
        answers.sort(key=lambda a: (a.retrieval_score, a.confidence), reverse=True)
        answers = answers[:max_docs]
        best = answers[0] if answers else None

        resp = QueryResponse(
            query_id=f"q_{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{uuid.uuid4().hex[:6]}",
            question=req.question,
            answer=best.answer if best else NO_ANSWER,
            best_doc_id=best.doc_id if best else None,
            review_required=best.review_required if best else True,
            documents_searched=len(docs),
            results=answers,
            elapsed_seconds=round(time.perf_counter() - t0, 4),
            engine=self.engine.name,
        )
        self.store.save_json(resp.model_dump(mode="json"), "queries", f"{resp.query_id}.json")
        log.info("Query %s over %d docs -> best=%s (%.3fs)", resp.query_id, len(docs),
                 resp.best_doc_id, resp.elapsed_seconds)
        return resp
