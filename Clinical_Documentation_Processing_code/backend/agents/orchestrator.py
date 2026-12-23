"""Sequential orchestrator for the five agents (replaced by LangGraph in Phase 4).

Ingestion:  AG-1 -> AG-2              (document record saved to outputs/documents/)
Question:   AG-3 -> AG-4 -> AG-5      (answer saved to outputs/answers/)
"""
from __future__ import annotations

import copy
from dataclasses import asdict
from pathlib import Path

from backend.core.file_store import FileStore
from backend.core.models import ProjectConfig
from .contracts import DocumentState
from .extraction_agent import ExtractionAgent
from .intake_agent import IntakeClassificationAgent
from .qa_agent import QuestionAnsweringAgent
from .retrieval_agent import RetrievalAgent
from .validation_agent import ValidationAgent


class Orchestrator:
    def __init__(self, cfg: ProjectConfig, store: FileStore | None = None):
        self.store = store or FileStore()
        self.ingest_agents = [IntakeClassificationAgent(cfg.document_types),
                              ExtractionAgent(cfg.document_types)]
        self.question_agents = [RetrievalAgent(), QuestionAnsweringAgent(), ValidationAgent()]
        self._answer_counter: dict[str, int] = {}

    def ingest(self, file_path: Path) -> DocumentState:
        state = DocumentState(doc_id=Path(file_path).stem, file_path=str(file_path))
        for agent in self.ingest_agents:
            state = agent(state)
        record = {k: v for k, v in asdict(state).items()
                  if k not in ("question", "retrieved_chunks", "answer", "citations")}
        self.store.save_json(record, "documents", f"{state.doc_id}.json")
        return state

    def ask(self, doc_state: DocumentState, question: str) -> DocumentState:
        state = copy.deepcopy(doc_state)
        state.question = question
        state.trace = []
        for agent in self.question_agents:
            state = agent(state)
        n = self._answer_counter.get(state.doc_id, 0) + 1
        self._answer_counter[state.doc_id] = n
        self.store.save_json({
            "doc_id": state.doc_id, "document_type": state.document_type,
            "question": state.question, "answer": state.answer,
            "citations": state.citations, "confidence": state.confidence,
            "review_required": state.review_required, "review_reason": state.review_reason,
            "trace": state.trace,
        }, "answers", f"{state.doc_id}_{n:02d}.json")
        return state
