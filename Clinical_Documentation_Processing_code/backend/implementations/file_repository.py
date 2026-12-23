"""File-based document repository.

Uploaded files  -> <uploads_dir>/<doc_id><ext>
Document record -> <outputs_dir>/documents/<doc_id>.json  (same file the Phase 1 orchestrator writes)
Chunks          -> <outputs_dir>/chunks/<doc_id>.jsonl    (written by the ingestion pipeline)
No database: the JSON files are the source of truth; an in-memory cache speeds up reads.
"""
from __future__ import annotations

import re
import threading
import uuid
from pathlib import Path
from typing import Optional

from backend.agents.contracts import DocChunk, DocumentState, Entity, Page, Section
from backend.core.file_store import FileStore
from .base import DocumentRepository

STATE_FIELDS = set(DocumentState.__dataclass_fields__)


def state_from_record(record: dict) -> DocumentState:
    """Rebuild a DocumentState from its saved JSON record."""
    data = {k: v for k, v in record.items() if k in STATE_FIELDS}
    data["sections"] = [Section(**s) for s in data.get("sections", [])]
    data["entities"] = [Entity(**e) for e in data.get("entities", [])]
    data["pages"] = [Page(**p) for p in data.get("pages", [])]
    data["chunks"] = [DocChunk(**c) for c in data.get("chunks", [])]
    return DocumentState(**data)


class FileDocumentRepository(DocumentRepository):
    FOLDER = "documents"
    CHUNKS = "chunks"

    def __init__(self, uploads_dir: Path, store: FileStore):
        self.uploads_dir = Path(uploads_dir)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.store = store
        self._lock = threading.Lock()
        self._cache: dict[str, DocumentState] = {}
        self._meta: dict[str, dict] = {}
        for path in self.store.list_json(self.FOLDER):
            self._load(path.stem)

    # ---------- helpers ----------
    def _load(self, doc_id: str) -> None:
        try:
            record = self.store.load_json(self.FOLDER, f"{doc_id}.json")
        except (FileNotFoundError, ValueError):
            return
        self._cache[doc_id] = state_from_record(record)
        self._meta[doc_id] = {k: v for k, v in record.items() if k not in STATE_FIELDS}

    # ---------- interface ----------
    def new_doc_id(self, file_name: str) -> str:
        stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(file_name).stem).strip("_")[:60] or "document"
        return f"{stem}_{uuid.uuid4().hex[:8]}"

    def save_upload(self, doc_id: str, file_name: str, content: bytes) -> Path:
        path = self.uploads_dir / f"{doc_id}{Path(file_name).suffix.lower()}"
        path.write_bytes(content)
        return path

    def attach_metadata(self, doc_id: str, **meta) -> None:
        with self._lock:
            record = self.store.load_json(self.FOLDER, f"{doc_id}.json")
            record.update(meta)
            self.store.save_json(record, self.FOLDER, f"{doc_id}.json")
            self._load(doc_id)

    def refresh(self, doc_id: str) -> None:
        with self._lock:
            self._load(doc_id)

    def get(self, doc_id: str) -> Optional[DocumentState]:
        return self._cache.get(doc_id)

    def get_metadata(self, doc_id: str) -> dict:
        return dict(self._meta.get(doc_id, {}))

    def get_chunks(self, doc_id: str) -> list[DocChunk]:
        return [DocChunk(**c) for c in self.store.load_jsonl(self.CHUNKS, f"{doc_id}.jsonl")]

    def find_by_checksum(self, checksum: str) -> str | None:
        return next((d for d, m in self._meta.items() if m.get("checksum") == checksum), None)

    def list_ids(self) -> list[str]:
        return sorted(self._cache)

    def delete(self, doc_id: str) -> bool:
        with self._lock:
            if doc_id not in self._cache:
                return False
            state = self._cache.pop(doc_id)
            self._meta.pop(doc_id, None)
            (self.store.root / self.FOLDER / f"{doc_id}.json").unlink(missing_ok=True)
            (self.store.root / self.CHUNKS / f"{doc_id}.jsonl").unlink(missing_ok=True)
            upload = Path(state.file_path)
            if upload.parent.resolve() == self.uploads_dir.resolve():
                upload.unlink(missing_ok=True)      # only delete files this API stored
            return True
