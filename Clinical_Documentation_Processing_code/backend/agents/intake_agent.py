"""AG-1 Intake & Classification Agent.

Phase 1 baseline: file reading + keyword-score classifier built from document_types.yaml.
Phase 2 swaps the classifier for scikit-learn; Phase 3 adds an LLM option.
"""
from __future__ import annotations

import re
from pathlib import Path

from backend.core.models import DocumentType
from .contracts import BaseAgent, DocumentState


def read_file(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return path.read_text(encoding="utf-8", errors="replace")
    if suffix == ".pdf":
        try:
            import pdfplumber                      # installed from Phase 2
        except ImportError as exc:
            raise RuntimeError("pdfplumber not installed (pip install pdfplumber)") from exc
        with pdfplumber.open(path) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    if suffix == ".docx":
        try:
            import docx                            # python-docx, installed from Phase 2
        except ImportError as exc:
            raise RuntimeError("python-docx not installed (pip install python-docx)") from exc
        return "\n".join(p.text for p in docx.Document(path).paragraphs)
    raise ValueError(f"Unsupported file format: {suffix}")


def normalise(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    text = re.sub(r"[  ]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


class IntakeClassificationAgent(BaseAgent):
    agent_id = "AG-1"
    name = "Intake & Classification Agent"

    def __init__(self, document_types: list[DocumentType]):
        self.document_types = document_types

    def classify(self, text: str) -> tuple[str, float]:
        lower = text.lower()
        scores = {}
        for dt in self.document_types:
            kw_hits = sum(1 for kw in dt.keywords if re.search(rf"\b{re.escape(kw)}\b", lower))
            sec_hits = sum(1 for s in dt.typical_sections if s.lower() in lower)
            scores[dt.id] = kw_hits + 1.5 * sec_hits
        best = max(scores, key=scores.get)
        total = sum(scores.values())
        if scores[best] == 0:
            return "unknown", 0.0
        return best, round(scores[best] / total, 3)

    def run(self, state: DocumentState) -> DocumentState:
        if not state.raw_text:
            state.raw_text = normalise(read_file(Path(state.file_path)))
        state.document_type, state.type_confidence = self.classify(state.raw_text)
        return state
