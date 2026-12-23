"""Interfaces for the implementation layer.

Services depend only on these abstract classes. Concrete classes are chosen by name
from settings (see implementations/__init__.py), so a later LLM or LangGraph engine
plugs in without changing routers or services.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from backend.agents.contracts import DocChunk, DocumentState


class DocumentRepository(ABC):
    """Stores uploaded files and processed document records (files only)."""

    @abstractmethod
    def new_doc_id(self, file_name: str) -> str: ...

    @abstractmethod
    def save_upload(self, doc_id: str, file_name: str, content: bytes) -> Path: ...

    @abstractmethod
    def attach_metadata(self, doc_id: str, **meta) -> None: ...

    @abstractmethod
    def get(self, doc_id: str) -> Optional[DocumentState]: ...

    @abstractmethod
    def get_metadata(self, doc_id: str) -> dict: ...

    @abstractmethod
    def list_ids(self) -> list[str]: ...

    @abstractmethod
    def get_chunks(self, doc_id: str) -> list[DocChunk]: ...

    @abstractmethod
    def find_by_checksum(self, checksum: str) -> Optional[str]: ...

    @abstractmethod
    def delete(self, doc_id: str) -> bool: ...

    @abstractmethod
    def refresh(self, doc_id: str) -> None: ...


class DocumentProcessor(ABC):
    """Turns a stored file into a processed DocumentState (AG-1, AG-2)."""
    name: str = "processor"

    @abstractmethod
    def process(self, file_path: Path) -> DocumentState: ...


class RAGEngine(ABC):
    """Answers a question over a set of processed documents (AG-3, AG-4, AG-5)."""
    name: str = "engine"

    @abstractmethod
    def answer(self, question: str, documents: list[DocumentState], top_k: int) -> list[DocumentState]:
        """Return one answered state per document, in any order."""


class Evaluator(ABC):
    """Scores measured metrics against KPI targets."""
    name: str = "evaluator"

    @abstractmethod
    def score(self, metrics: dict[str, float]) -> tuple[list[dict], dict[str, int]]: ...
