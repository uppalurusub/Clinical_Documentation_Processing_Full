"""Document Classification Agent (AG-1.2, second half of the AG-1 intake stage).

Assigns one of the eight document types (or "unknown"), a confidence, the category group
and the evidence behind the decision, then stamps the type onto every chunk.
"""
from __future__ import annotations

from backend.ingestion.classifier import DocumentClassifier
from .contracts import BaseAgent, DocumentState


class DocumentClassificationAgent(BaseAgent):
    agent_id = "AG-1.2"
    name = "Document Classification Agent"

    def __init__(self, classifier: DocumentClassifier):
        self.classifier = classifier

    def run(self, state: DocumentState) -> DocumentState:
        result = self.classifier.classify(state.raw_text)
        state.document_type = result.document_type
        state.type_confidence = result.confidence
        state.classification = result.as_dict()
        for chunk in state.chunks:
            chunk.document_type = result.document_type
        return state
