"""End-to-end RAG endpoints: ask (LLM answer with references), retrieve, config, LLM test."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from backend.api.dependencies import get_rag_service
from backend.schemas import ErrorResponse
from backend.schemas.rag import (AskRequest, AskResponse, LLMTestResponse, Reference, RetrieveRequest,
                                 RetrieveResponse)
from backend.services.rag_service import RAGService

router = APIRouter(prefix="/rag", tags=["RAG + LLM"])


@router.post("/ask", response_model=AskResponse, summary="Answer a question with Llama 3.3 70B and cite the documents",
             responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}})
def ask(req: AskRequest, svc: RAGService = Depends(get_rag_service)) -> AskResponse:
    """Embeds the question, retrieves the top-K chunks from ChromaDB (Clinical Retrieval Agent),
    builds a grounded prompt with numbered sources, calls Llama 3.3 70B Instruct via OpenRouter,
    validates the answer (citations, numbers, sentence support) and returns it with references.
    Invalid answers are regenerated once; if still invalid, a quoted answer is returned and flagged."""
    r = svc.ask(req.question, req.doc_ids, req.document_types, req.category_group, req.top_k)
    gen_llm = r.get("llm")
    return AskResponse(
        run_id=r["run_id"], question=req.question, answer=r.get("answer", ""), status=r.get("status", "failed"),
        review_required=r.get("review_required", True), review_reason=r.get("review_reason", ""),
        confidence=r.get("confidence", 0.0), evidence_relevance=r.get("evidence_relevance"), references=[Reference(**x) for x in r.get("references", [])],
        validation=r.get("validation_report"), llm=gen_llm, retrieval_strategy=r.get("retrieval_strategy"),
        retrieval_attempts=r.get("attempts", 0), generations=sum(t["node"] == "answer" for t in r.get("trace", [])),
        route=r.get("route", []), warnings=r.get("warnings", []), rejected_answer=r.get("rejected_answer"),
        seconds=r.get("seconds", 0.0))


@router.post("/retrieve", response_model=RetrieveResponse, summary="Top-K semantic retrieval only (no LLM)",
             responses={409: {"model": ErrorResponse}})
def retrieve(req: RetrieveRequest, svc: RAGService = Depends(get_rag_service)) -> RetrieveResponse:
    return RetrieveResponse(**svc.retrieve(req.question, req.top_k, req.strategy, req.doc_ids, req.document_types,
                                           req.category_group, req.page, req.min_score))


@router.get("/config", summary="Active LLM, prompt and retrieval settings (the API key is never returned)")
def config(svc: RAGService = Depends(get_rag_service)) -> dict[str, Any]:
    return svc.config()


@router.post("/llm/test", response_model=LLMTestResponse, summary="Send one tiny prompt to check the OpenRouter key")
def llm_test(svc: RAGService = Depends(get_rag_service)) -> LLMTestResponse:
    return LLMTestResponse(**svc.test_llm())
