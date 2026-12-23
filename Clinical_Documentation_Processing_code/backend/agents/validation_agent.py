"""AG-5 Validation & Review Agent.

Checks that the answer is grounded in its citations and sets the human-review flag.
Phase 4 adds an LLM-as-judge check on top of these rules.
"""
from __future__ import annotations

from .contracts import BaseAgent, DocumentState
from .retrieval_agent import tokens


class ValidationAgent(BaseAgent):
    agent_id = "AG-5"
    name = "Validation & Review Agent"

    def __init__(self, min_confidence: float = 0.6, min_type_confidence: float = 0.35):
        self.min_confidence = min_confidence
        self.min_type_confidence = min_type_confidence

    @staticmethod
    def grounding(state: DocumentState) -> float:
        """Share of answer tokens that appear in the cited source spans."""
        ans = tokens(state.answer)
        if not ans:
            return 0.0
        cited = set()
        for c in state.citations:
            source = state.raw_text[c.start:c.end]
            cited.update(tokens(source))
        return sum(1 for t in ans if t in cited) / len(ans)

    def run(self, state: DocumentState) -> DocumentState:
        reasons = []
        if state.type_confidence < self.min_type_confidence:
            reasons.append(f"low document-type confidence ({state.type_confidence})")
        if state.question:
            g = self.grounding(state)
            q_tokens = set(tokens(state.question))
            hit = set(tokens(" ".join(c.text + " " + c.section for c in state.retrieved_chunks)))
            coverage = len(q_tokens & hit) / len(q_tokens) if q_tokens else 0.0
            state.confidence = round(0.6 * g + 0.4 * coverage, 3)
            if not state.citations:
                reasons.append("answer has no citation")
            if g < 1.0:
                reasons.append(f"answer not fully grounded ({g:.0%})")
            if state.confidence < self.min_confidence:
                reasons.append(f"low answer confidence ({state.confidence})")
        else:
            state.confidence = state.type_confidence
        if state.errors:
            reasons.append("pipeline errors: " + "; ".join(state.errors))
        state.review_required = bool(reasons)
        state.review_reason = "; ".join(reasons) or "passed checks"
        return state
