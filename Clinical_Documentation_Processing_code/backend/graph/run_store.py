"""Saves graph runs as JSON files (outputs/graph_runs/<run_id>.json) - no database."""
from __future__ import annotations

from typing import Any, Optional

from backend.core.file_store import FileStore

FOLDER = "graph_runs"
WORKING_OBJECTS = {"document", "answer_states", "prompt_messages"}   # not saved (prompts: see llm_calls log)


def serialisable(state: dict) -> dict[str, Any]:
    out = {k: v for k, v in state.items() if k not in WORKING_OBJECTS}
    doc = state.get("document")
    if doc is not None:
        out["document_summary"] = {"doc_id": doc.doc_id, "document_type": doc.document_type,
                                   "pages": len(doc.pages), "chunks": len(doc.chunks),
                                   "sections": len(doc.sections), "entities": len(doc.entities),
                                   "errors": doc.errors}
    return out


class RunStore:
    def __init__(self, files: FileStore):
        self.files = files

    def save(self, state: dict) -> dict:
        data = serialisable(state)
        self.files.save_json(data, FOLDER, f"{data['run_id']}.json")
        return data

    def get(self, run_id: str) -> Optional[dict]:
        try:
            return self.files.load_json(FOLDER, f"{run_id}.json")
        except FileNotFoundError:
            return None

    def list(self, limit: int = 50) -> list[dict]:
        runs = []
        for p in sorted(self.files.list_json(FOLDER), reverse=True)[:limit]:
            d = self.files.load_json(FOLDER, p.name)
            runs.append({k: d.get(k) for k in ("run_id", "mode", "status", "started_at", "finished_at",
                                               "doc_id", "file_name", "question", "best_doc_id",
                                               "attempts", "seconds")} | {"route": d.get("route", [])})
        return runs
