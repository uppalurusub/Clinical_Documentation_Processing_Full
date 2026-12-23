"""RAG engine backed by the Phase 1 agents: AG-3 Retrieval -> AG-4 QA -> AG-5 Validation.

Baseline only: lexical retrieval and extractive answers. An embedding/LLM engine
will be registered alongside it later and selected with CNLP_RAG_ENGINE.
"""
from __future__ import annotations

import copy

from backend.agents import QuestionAnsweringAgent, RetrievalAgent, ValidationAgent
from backend.agents.contracts import DocumentState
from .base import RAGEngine


class AgentBaselineRAGEngine(RAGEngine):
    name = "agent_baseline"

    def __init__(self, min_confidence: float = 0.6):
        self.qa = QuestionAnsweringAgent()
        self.validator = ValidationAgent(min_confidence=min_confidence)

    def answer(self, question: str, documents: list[DocumentState], top_k: int) -> list[DocumentState]:
        retriever = RetrievalAgent(top_k=top_k)
        results = []
        for doc in documents:
            state = copy.deepcopy(doc)
            state.question = question
            state.trace = []
            for agent in (retriever, self.qa, self.validator):
                state = agent(state)
            results.append(state)
        return results
