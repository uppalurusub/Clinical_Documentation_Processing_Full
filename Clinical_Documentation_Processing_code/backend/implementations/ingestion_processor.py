"""Document processor backed by the ingestion pipeline (AG-1.1 -> AG-1.2 -> AG-2).

Writes:
    outputs/documents/<doc_id>.json   document record with pages, sections, entities, classification
    outputs/chunks/<doc_id>.jsonl     one chunk per line with doc id and page references
"""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from backend.agents.contracts import DocumentState
from backend.core.file_store import FileStore
from backend.core.models import ProjectConfig
from backend.core.settings import Settings
from backend.ingestion.pipeline import IngestionPipeline
from .base import DocumentProcessor

QUERY_ONLY_FIELDS = {"question", "retrieved_chunks", "answer", "citations", "confidence",
                     "review_required", "review_reason", "chunks"}


def save_document(store: FileStore, state: DocumentState) -> None:
    record = {k: v for k, v in asdict(state).items() if k not in QUERY_ONLY_FIELDS}
    try:   # keep upload/index metadata (file_name, checksum, index ...) written earlier [D-19]
        previous = store.load_json("documents", f"{state.doc_id}.json")
        record = {**{k: v for k, v in previous.items() if k not in record}, **record}
    except (FileNotFoundError, ValueError):
        pass
    store.save_json(record, "documents", f"{state.doc_id}.json")
    store.save_jsonl(state.chunks, "chunks", f"{state.doc_id}.jsonl")


class IngestionPipelineProcessor(DocumentProcessor):
    name = "ingestion_pipeline"

    def __init__(self, cfg: ProjectConfig, settings: Settings, store: FileStore):
        self.pipeline = IngestionPipeline(cfg, settings)
        self.store = store

    def process(self, file_path: Path) -> DocumentState:
        state = self.pipeline.process(file_path)
        save_document(self.store, state)
        return state

    def rechunk(self, state: DocumentState, **overrides) -> DocumentState:
        state = self.pipeline.rechunk(state, **overrides)
        save_document(self.store, state)
        return state
