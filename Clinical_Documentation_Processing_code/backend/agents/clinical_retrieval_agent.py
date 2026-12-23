"""Clinical Retrieval Agent (AG-3, query side).

1. Embeds the user question with the same Sentence Transformers model used for indexing.
2. Runs top-K semantic retrieval in ChromaDB, with doc / type / category / page filters.
3. Returns the relevant clinical chunks with document id, file, pages, section and score.
Strategies: semantic (default), keyword (Phase 1 lexical scorer) and hybrid (both, merged with
reciprocal-rank fusion) - the graph switches to hybrid when a first attempt is weak.
"""
from __future__ import annotations

import copy
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Optional

from backend.implementations.base import DocumentRepository
from backend.ingestion.chunker import PageMap
from backend.vectorstore.chroma_store import ChromaVectorStore
from backend.vectorstore.embeddings import EmbeddingProvider
from backend.nlp.clinical_terms import expand_query
from .retrieval_agent import RetrievalAgent

RRF_K = 60


@dataclass
class RetrievalResult:
    passages: list[dict]
    strategy: str
    k: int
    embedding_model: str
    query_dim: int = 0
    took_ms: float = 0.0
    warnings: list[str] = field(default_factory=list)


def _passage(doc_id, chunk_id, text, section, start, end, score, source, doc_type, pages=(None, None),
             file_name=None) -> dict:
    return {"chunk_id": chunk_id, "doc_id": doc_id, "text": text, "section": section, "char_start": int(start),
            "char_end": int(end), "score": round(float(score), 6), "source": source, "document_type": doc_type,
            "page_start": pages[0], "page_end": pages[1], "file_name": file_name}


class ClinicalRetrievalAgent:
    agent_id = "AG-3"
    name = "Clinical Retrieval Agent"

    def __init__(self, embedder: EmbeddingProvider, store: ChromaVectorStore, repo: DocumentRepository):
        self.embedder, self.store, self.repo = embedder, store, repo

    # ---------- 1. question embedding ----------
    def embed_question(self, question: str) -> list[float]:
        return self.embedder.embed_query(question)

    # ---------- 2-3. top-K semantic retrieval ----------
    def semantic(self, question: str, k: int, doc_ids=None, document_types=None, category_group=None,
                 page: Optional[int] = None, min_score: float = -1.0, q_vec=None) -> list[dict]:
        where = self.store.where(doc_ids, document_types, category_group, page)
        hits = self.store.search_chunks(q_vec or self.embed_question(question), k, where)
        return [_passage(m.get("doc_id"), h.id, h.text, m.get("section", ""), m.get("char_start", 0),
                         m.get("char_end", 0), h.score, "semantic", m.get("document_type", ""),
                         (m.get("page_start"), m.get("page_end")), m.get("file_name"))
                for h in hits for m in [h.metadata] if h.score >= min_score]

    def keyword(self, question: str, k_per_doc: int, doc_ids=None, document_types=None,
                category_group=None) -> list[dict]:
        agent, out = RetrievalAgent(top_k=k_per_doc), []
        for doc_id in doc_ids or self.repo.list_ids():
            doc = self.repo.get(doc_id)
            if not doc or not doc.raw_text or (document_types and doc.document_type not in document_types) \
                    or (category_group and doc.classification.get("category_group") != category_group):
                continue
            st = copy.deepcopy(doc)
            st.question = question
            st = agent.run(st)
            pm = PageMap(st.pages) if st.pages else None
            fname = self.repo.get_metadata(doc_id).get("file_name")
            stored = self.repo.get_chunks(doc_id)
            for c in st.retrieved_chunks:
                pages = (pm.page_at(c.start), pm.page_at(max(c.end - 1, c.start))) if pm else (None, None)
                # report the stored chunk that contains this passage, so every reference is traceable [D-17]
                owner = next((x.chunk_id for x in stored if x.char_start <= c.start < x.char_end), c.chunk_id)
                out.append(_passage(doc_id, owner, c.text, c.section, c.start, c.end, c.score, "keyword",
                                    doc.document_type, pages, fname))
        return sorted(out, key=lambda p: -p["score"])

    @staticmethod
    def fuse(*ranked: list[dict]) -> list[dict]:
        """Reciprocal rank fusion of lists whose scores are on different scales."""
        fused: "OrderedDict[tuple, dict]" = OrderedDict()
        for lst in ranked:
            for rank, p in enumerate(lst):
                key = (p["doc_id"], p["char_start"], p["char_end"])
                e = fused.setdefault(key, {**p, "score": 0.0})
                e["score"] += 1.0 / (RRF_K + rank + 1)
                if e["source"] != p["source"]:
                    e["source"] = "hybrid"
        return sorted(fused.values(), key=lambda p: -p["score"])

    def retrieve(self, question: str, strategy: str = "semantic", k: int = 6, doc_ids=None,
                 document_types=None, category_group=None, page: Optional[int] = None,
                 min_score: float = -1.0) -> RetrievalResult:
        t0 = time.perf_counter()
        warnings = []
        question = expand_query(question)                       # "blood pressure" <-> "BP"  [D-04]
        if strategy in ("semantic", "hybrid") and self.store.chunks.count() == 0:
            strategy, warnings = "keyword", ["vector index is empty - used keyword retrieval"]
        q_vec = self.embed_question(question) if strategy != "keyword" else None
        if strategy == "semantic":
            passages = self.semantic(question, k, doc_ids, document_types, category_group, page, min_score, q_vec)
        elif strategy == "keyword":
            passages = self.keyword(question, max(2, k // 2), doc_ids, document_types, category_group)[:k]
        else:
            passages = self.fuse(self.semantic(question, k, doc_ids, document_types, category_group, page, min_score, q_vec),
                                 self.keyword(question, max(2, k // 2), doc_ids, document_types, category_group))[:k]
        return RetrievalResult(passages, strategy, k, self.embedder.model_name, len(q_vec or []),
                               round((time.perf_counter() - t0) * 1000, 1), warnings)
