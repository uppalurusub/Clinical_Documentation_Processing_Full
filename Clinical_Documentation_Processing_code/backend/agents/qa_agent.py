"""AG-4 Question Answering Agent.

Phase 1 baseline: extractive answer = best retrieved passages, each with a citation.
Phase 3 replaces composition with an LLM prompt that must quote cited passages.
"""
from __future__ import annotations

from .contracts import BaseAgent, Citation, DocumentState


class QuestionAnsweringAgent(BaseAgent):
    agent_id = "AG-4"
    name = "Question Answering Agent"

    def __init__(self, max_passages: int = 2):
        self.max_passages = max_passages

    def run(self, state: DocumentState) -> DocumentState:
        if not state.question:
            return state
        if not state.retrieved_chunks:
            state.answer = "No supporting passage found in the document."
            state.citations = []
            return state
        best = state.retrieved_chunks[0].score
        picked = []
        for c in state.retrieved_chunks:
            if c.score < 0.7 * best or len(picked) == self.max_passages:
                break
            if any(c.start < p.end and p.start < c.end for p in picked):
                continue                      # overlaps a passage already picked
            picked.append(c)
        state.answer = " ".join(c.text for c in picked)
        state.citations = [Citation(state.doc_id, c.section, c.start, c.end, c.text) for c in picked]
        return state
