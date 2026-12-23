"""RAG engine that retrieves with ChromaDB semantic search instead of keyword overlap.

AG-3 (vector retrieval) -> AG-4 Question Answering -> AG-5 Validation (Phase 1 agents reused).
Select with CNLP_RAG_ENGINE=semantic.
"""
from __future__ import annotations

import copy
from collections import defaultdict

from backend.agents import QuestionAnsweringAgent, ValidationAgent
from backend.agents.contracts import BaseAgent, Chunk, DocumentState
from backend.vectorstore.chroma_store import ChromaVectorStore
from backend.vectorstore.embeddings import EmbeddingProvider
from .base import RAGEngine


class VectorRetrievalAgent(BaseAgent):
    """AG-3 retrieval backed by the vector index; fills state.retrieved_chunks."""
    agent_id = "AG-3"
    name = "Retrieval Agent (vector)"

    def __init__(self, hits_by_doc: dict):
        self.hits_by_doc = hits_by_doc

    def run(self, state: DocumentState) -> DocumentState:
        state.retrieved_chunks = [
            Chunk(h.id, h.metadata.get("section", ""), h.text,
                  int(h.metadata.get("char_start", 0)), int(h.metadata.get("char_end", 0)), h.score)
            for h in self.hits_by_doc.get(state.doc_id, [])]
        return state


class SemanticRAGEngine(RAGEngine):
    name = "semantic"

    def __init__(self, embedder: EmbeddingProvider, store: ChromaVectorStore, min_confidence: float = 0.6):
        self.embedder, self.store = embedder, store
        self.qa = QuestionAnsweringAgent()
        self.validator = ValidationAgent(min_confidence=min_confidence)

    def answer(self, question: str, documents: list[DocumentState], top_k: int) -> list[DocumentState]:
        ids = [d.doc_id for d in documents]
        hits = self.store.search_chunks(self.embedder.embed_query(question), min(top_k * len(ids), 500),
                                        self.store.where(doc_ids=ids))
        by_doc = defaultdict(list)
        for h in hits:
            if len(by_doc[h.metadata.get("doc_id")]) < top_k:
                by_doc[h.metadata.get("doc_id")].append(h)
        retriever = VectorRetrievalAgent(by_doc)
        results = []
        for doc in documents:
            state = copy.deepcopy(doc)
            state.question, state.trace = question, []
            for agent in (retriever, self.qa, self.validator):
                state = agent(state)
            results.append(state)
        return results
