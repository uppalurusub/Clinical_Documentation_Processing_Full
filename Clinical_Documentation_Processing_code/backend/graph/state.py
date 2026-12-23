"""Shared graph state for the Clinical RAG graph.

One TypedDict carries everything the five nodes read and write. Keys a node returns are merged
into the state by LangGraph; keys annotated with `operator.add` are appended instead of
replaced, so every node can add to the route, trace, errors and warnings without overwriting
what earlier nodes wrote.

`document` and `answer_states` hold working Python objects (DocumentState) between nodes; they
are left out when a run is saved to outputs/graph_runs/ (see run_store.py).
"""
from __future__ import annotations

import operator
import uuid
from datetime import datetime, timezone
from typing import Annotated, Any, Literal, Optional, TypedDict

from backend.agents.contracts import DocumentState

Mode = Literal["ingest", "query", "ingest_and_query"]
Stage = Literal["ingest", "query"]
Strategy = Literal["semantic", "keyword", "hybrid"]
NextAction = Literal["end", "start_query", "retry_retrieval", "regenerate"]


class ClinicalRAGState(TypedDict, total=False):
    # ---- run control ----
    run_id: str
    mode: Mode                       # what the caller asked for
    stage: Stage                     # where the graph is now
    started_at: str
    status: Literal["running", "completed", "needs_review", "failed"]
    next_action: NextAction          # set by the validation node, read by the router

    # ---- ingestion input / output ----
    doc_id: str
    file_path: str
    file_name: str
    checksum: str
    size_bytes: int
    document: DocumentState          # working object (not saved in run files)
    document_type: str
    type_confidence: float
    category_group: Optional[str]
    num_pages: int
    num_chunks: int
    num_entities: int
    indexed: bool
    index_result: dict[str, Any]
    ingest_checks: dict[str, Any]

    # ---- query input ----
    question: str
    doc_ids: Optional[list[str]]
    document_types: Optional[list[str]]
    category_group_filter: Optional[str]
    top_k: int
    max_documents: int
    retrieval_strategy: Strategy     # strategy of the latest attempt
    attempts: int
    max_attempts: int

    # ---- query output ----
    retrieved: list[dict[str, Any]]  # passages of the latest attempt
    answer_states: list[DocumentState]   # working objects (not saved in run files)
    answers: list[dict[str, Any]]    # one per document, best first
    answer: str
    best_doc_id: Optional[str]
    citations: list[dict[str, Any]]
    confidence: float
    review_required: bool
    review_reason: str

    # ---- LLM answer generation (CNLP_ANSWER_MODE=llm)
    generation: dict[str, Any]       # sources [S1..], draft, status, llm call info, prompt version
    prompt_messages: list[dict[str, str]]   # last prompt sent (saved only when requested)
    gen_attempts: int                # generations for the current retrieval attempt
    llm: dict[str, Any]              # provider, model, usage, latency, cached
    validation_report: dict[str, Any]
    references: list[dict[str, Any]] # supporting document references
    evidence_relevance: float        # question vs cited evidence (0-1); below CNLP_GRAPH_MIN_EVIDENCE -> review
    rejected_answer: Optional[str]   # LLM draft that failed validation twice (kept for audit)

    # ---- shared logs (appended by every node) ----
    route: Annotated[list[str], operator.add]
    trace: Annotated[list[dict[str, Any]], operator.add]
    errors: Annotated[list[str], operator.add]
    warnings: Annotated[list[str], operator.add]


def _base(mode: Mode, stage: Stage) -> ClinicalRAGState:
    return ClinicalRAGState(
        run_id=f"run_{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{uuid.uuid4().hex[:6]}",
        mode=mode, stage=stage, started_at=datetime.now(timezone.utc).isoformat(), status="running",
        attempts=0, route=[], trace=[], errors=[], warnings=[])


def new_ingest_state(doc_id: str, file_path: str, file_name: str, checksum: str = "", size_bytes: int = 0,
                     question: Optional[str] = None, top_k: int = 3, max_documents: int = 1,
                     max_attempts: int = 2) -> ClinicalRAGState:
    s = _base("ingest_and_query" if question else "ingest", "ingest")
    s.update(doc_id=doc_id, file_path=str(file_path), file_name=file_name, checksum=checksum,
             size_bytes=size_bytes, top_k=top_k, max_documents=max_documents, max_attempts=max_attempts)
    if question:
        s["question"] = question
    return s


def new_query_state(question: str, doc_ids: Optional[list[str]] = None,
                    document_types: Optional[list[str]] = None, category_group: Optional[str] = None,
                    top_k: int = 3, max_documents: int = 5, max_attempts: int = 2) -> ClinicalRAGState:
    s = _base("query", "query")
    s.update(question=question, doc_ids=doc_ids, document_types=document_types,
             category_group_filter=category_group, top_k=top_k, max_documents=max_documents,
             max_attempts=max_attempts)
    return s
