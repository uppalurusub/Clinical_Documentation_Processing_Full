"""Shared state and base interface for the five agents.

DocumentState maps 1:1 to the LangGraph state used in Phase 4.
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Section:
    name: str
    text: str
    start: int
    end: int


@dataclass
class Entity:
    text: str
    label: str
    start: int
    end: int
    negated: bool = False


@dataclass
class Chunk:
    chunk_id: str
    section: str
    text: str
    start: int
    end: int
    score: float = 0.0


@dataclass
class Citation:
    doc_id: str
    section: str
    start: int
    end: int
    quote: str


@dataclass
class Page:
    """One source page; char_start/char_end index into DocumentState.raw_text."""
    page_number: int            # 1-based, as printed in the PDF viewer
    text: str
    char_start: int
    char_end: int
    has_text_layer: bool = True


@dataclass
class DocChunk:
    """A retrieval chunk that keeps its document id and page references."""
    chunk_id: str               # "<doc_id>::c0003"
    doc_id: str
    chunk_index: int
    text: str
    char_start: int
    char_end: int
    page_start: int
    page_end: int
    section: str = ""
    document_type: str = "unknown"
    n_chars: int = 0
    n_words: int = 0


@dataclass
class DocumentState:
    doc_id: str
    file_path: str
    raw_text: str = ""
    document_type: str = "unknown"
    type_confidence: float = 0.0
    sections: list[Section] = field(default_factory=list)
    entities: list[Entity] = field(default_factory=list)
    question: Optional[str] = None
    retrieved_chunks: list[Chunk] = field(default_factory=list)
    answer: str = ""
    citations: list[Citation] = field(default_factory=list)
    confidence: float = 0.0
    review_required: bool = False
    review_reason: str = ""
    errors: list[str] = field(default_factory=list)
    trace: list[dict] = field(default_factory=list)
    # added for the ingestion pipeline (defaults keep earlier code working)
    pages: list[Page] = field(default_factory=list)
    chunks: list[DocChunk] = field(default_factory=list)
    classification: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)


class BaseAgent(ABC):
    agent_id: str = "AG-?"
    name: str = "Base agent"

    def __call__(self, state: DocumentState) -> DocumentState:
        t0 = time.perf_counter()
        try:
            state = self.run(state)
            note = "ok"
        except Exception as exc:              # keep the pipeline running, record the failure
            state.errors.append(f"{self.agent_id}: {exc}")
            note = f"error: {exc}"
        state.trace.append({"agent": self.agent_id, "name": self.name,
                            "seconds": round(time.perf_counter() - t0, 4), "notes": note})
        return state

    @abstractmethod
    def run(self, state: DocumentState) -> DocumentState:
        ...
