"""End-to-end RAG: question -> Clinical Retrieval Agent -> prompt -> Llama 3.3 70B (OpenRouter)
-> validated answer with document references. Runs through the Clinical RAG graph."""
from __future__ import annotations

import time
from typing import Optional

from backend.core.settings import Settings
from backend.graph.nodes import GraphDeps
from backend.llm.base import LLMError
from .errors import NoDocumentsError
from .graph_service import GraphService


class RAGService:
    def __init__(self, settings: Settings, deps: GraphDeps, graph: GraphService):
        self.settings, self.deps, self.graph = settings, deps, graph

    def ask(self, question: str, doc_ids=None, document_types=None, category_group=None,
            top_k: Optional[int] = None) -> dict:
        """Full graph query run in LLM mode; `top_k` overrides CNLP_RAG_TOP_K for this call."""
        s = self.settings
        if top_k:
            self.deps.settings = s.model_copy(update={"rag_top_k": top_k})
        try:
            return self.graph.query(question, doc_ids, document_types, category_group)
        finally:
            self.deps.settings = s

    def retrieve(self, question: str, k: int, strategy: str = "semantic", doc_ids=None, document_types=None,
                 category_group=None, page=None, min_score: float = -1.0) -> dict:
        if not self.deps.repo.list_ids():
            raise NoDocumentsError("No processed documents. Upload documents first.")
        r = self.deps.retriever.retrieve(question, strategy, k, doc_ids, document_types, category_group, page, min_score)
        return {"question": question, "strategy": r.strategy, "k": r.k, "embedding_model": r.embedding_model,
                "query_embedding_dim": r.query_dim, "took_ms": r.took_ms, "warnings": r.warnings,
                "passages": r.passages}

    def config(self) -> dict:
        s, a = self.settings, self.deps.answerer
        return {"answer_mode": s.answer_mode, "provider": a.llm.provider, "model": a.llm.model,
                "configured_model": s.llm_model, "openrouter_base_url": s.openrouter_base_url,
                "api_key_configured": bool(s.openrouter_api_key), "fallback": a.fallback.provider if a.fallback else None,
                "setup_note": a.setup_note, "temperature": s.llm_temperature, "max_tokens": s.llm_max_tokens,
                "top_k": s.rag_top_k, "context_char_budget": s.rag_context_char_budget,
                "min_support": s.rag_min_support, "max_generation_attempts": s.llm_max_generation_attempts,
                "prompt_version": a.prompts.version, "cache": s.llm_cache, "retrieval_strategy": s.graph_retrieval}

    def test_llm(self) -> dict:
        """One tiny completion to check the key, credits and model availability (costs a few tokens)."""
        client = self.deps.answerer.llm
        t0 = time.perf_counter()
        try:
            r = client.chat([{"role": "user", "content": "Reply with the single word OK."}], max_tokens=5)
            return {"ok": True, "provider": r.provider, "model": r.model, "reply": r.text[:50],
                    "latency_seconds": round(time.perf_counter() - t0, 3), "usage": r.usage, "error": None}
        except LLMError as exc:
            return {"ok": False, "provider": client.provider, "model": client.model, "reply": None,
                    "latency_seconds": round(time.perf_counter() - t0, 3), "usage": {},
                    "error": {"code": exc.code, "status": exc.status, "message": str(exc)[:300]}}
