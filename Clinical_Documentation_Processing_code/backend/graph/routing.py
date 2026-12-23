"""Conditional routing for the Clinical RAG graph.

Routers only read the state and return a label; the label-to-node mapping lives in builder.py.

    START       --ingest--> intake           --query--> retrieval
    intake      --ok------> extraction       --failed--> validation
    extraction  --ok------> retrieval        --failed--> validation
    retrieval   --validate> validation        (ingest stage: document indexed)
                --answer--> answer            (query stage: passages found)
                --retry---> retrieval         (query stage: nothing found, attempts left)
                --give_up-> validation        (query stage: nothing found, no attempts left)
    answer      ----------> validation
    validation  --end-----> END
                --start_query--> retrieval    (ingest_and_query: document ready, now answer the question)
                --retry_retrieval--> retrieval (answer needs review and attempts are left)
                --regenerate--> answer        (LLM answer failed validation: rewrite it once with feedback)
"""
from __future__ import annotations

from .state import ClinicalRAGState


def route_start(state: ClinicalRAGState) -> str:
    return "query" if state.get("mode") == "query" else "ingest"


def route_after_intake(state: ClinicalRAGState) -> str:
    doc = state.get("document")
    return "failed" if state.get("errors") or doc is None or not doc.chunks else "ok"


def route_after_extraction(state: ClinicalRAGState) -> str:
    return "failed" if state.get("errors") else "ok"


def route_after_retrieval(state: ClinicalRAGState) -> str:
    if state.get("stage") == "ingest":
        return "validate"
    if state.get("retrieved"):
        return "answer"
    return "retry" if state.get("attempts", 0) < state.get("max_attempts", 2) else "give_up"


def route_after_validation(state: ClinicalRAGState) -> str:
    return state.get("next_action", "end")
