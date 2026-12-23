"""Semantic search over the ChromaDB index (chunks or whole documents)."""
from __future__ import annotations

import logging
import time

from backend.schemas.search import SearchHitOut, SearchRequest, SearchResponse
from backend.vectorstore.chroma_store import ChromaVectorStore
from backend.vectorstore.embeddings import EmbeddingProvider
from .errors import NoDocumentsError

log = logging.getLogger("api.search")


class SearchService:
    def __init__(self, embedder: EmbeddingProvider, store: ChromaVectorStore, default_k: int = 5,
                 default_min_score: float = 0.0):
        self.embedder = embedder
        self.store = store
        self.default_k = default_k
        self.default_min_score = default_min_score

    def search(self, req: SearchRequest) -> SearchResponse:
        col = self.store.chunks if req.scope == "chunks" else self.store.documents
        if col.count() == 0:
            raise NoDocumentsError("The vector index is empty. Upload documents or call POST /api/v1/index/rebuild.")
        t0 = time.perf_counter()
        k = req.top_k or self.default_k
        min_score = self.default_min_score if req.min_score is None else req.min_score
        where = self.store.where(req.doc_ids, req.document_types, req.category_group,
                                 req.page if req.scope == "chunks" else None)
        vec = self.embedder.embed_query(req.query)
        hits = (self.store.search_chunks if req.scope == "chunks" else self.store.search_documents)(vec, k, where)
        out = []
        for h in hits:
            if h.score < min_score:
                continue
            m = h.metadata
            out.append(SearchHitOut(
                rank=len(out) + 1, score=h.score, id=h.id, doc_id=m.get("doc_id", h.id),
                text=h.text, file_name=m.get("file_name"), document_type=m.get("document_type"),
                category_group=m.get("category_group"), section=m.get("section"),
                chunk_index=m.get("chunk_index"), page_start=m.get("page_start"), page_end=m.get("page_end")))
        ms = round((time.perf_counter() - t0) * 1000, 1)
        log.info("Search '%s' (%s) -> %d hits in %.1f ms", req.query[:60], req.scope, len(out), ms)
        return SearchResponse(query=req.query, scope=req.scope, embedding_model=self.embedder.model_name,
                              provider=self.embedder.provider, total=len(out), took_ms=ms, hits=out)
