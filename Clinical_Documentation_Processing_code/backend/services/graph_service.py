"""Runs the Clinical RAG graph for the API: ingestion, query, ingest-and-query, structure, run files."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Optional

from backend.graph.builder import EDGES, NODE_INFO, build_clinical_rag_graph, mermaid
from backend.graph.nodes import GraphDeps
from backend.graph.run_store import RunStore, serialisable
from backend.graph.state import new_ingest_state, new_query_state
from .errors import NoDocumentsError, NotFoundError

log = logging.getLogger("api.graph")


class GraphService:
    def __init__(self, deps: GraphDeps):
        self.deps = deps
        self.settings = deps.settings
        self.graph = build_clinical_rag_graph(deps)
        self.runs = RunStore(deps.files)

    def _run(self, state: dict) -> dict:
        t0 = time.perf_counter()
        final = self.graph.invoke(state, config={"recursion_limit": self.settings.graph_recursion_limit})
        final["finished_at"] = datetime.now(timezone.utc).isoformat()
        final["seconds"] = round(time.perf_counter() - t0, 4)
        if self.settings.graph_save_runs:
            self.runs.save(final)
        log.info("Graph run %s (%s) -> %s in %.2fs | route: %s", final["run_id"], final["mode"],
                 final.get("status"), final["seconds"], " > ".join(final.get("route", [])))
        return final

    # ---------- workflows ----------
    def ingest(self, doc_id: str, file_path: str, file_name: str, checksum: str = "", size_bytes: int = 0,
               question: Optional[str] = None) -> dict:
        s = self.settings
        return self._run(new_ingest_state(doc_id, file_path, file_name, checksum, size_bytes, question,
                                          s.top_k, 1, s.graph_max_attempts))

    def query(self, question: str, doc_ids: Optional[list[str]] = None, document_types: Optional[list[str]] = None,
              category_group: Optional[str] = None, top_k: Optional[int] = None,
              max_documents: Optional[int] = None) -> dict:
        repo = self.deps.repo
        if doc_ids:
            missing = [d for d in doc_ids if repo.get(d) is None]
            if missing:
                raise NotFoundError(f"Unknown doc_ids: {', '.join(missing)}")
        if not repo.list_ids():
            raise NoDocumentsError("No processed documents match the request. Upload documents first.")
        s = self.settings
        return self._run(new_query_state(question, doc_ids, document_types, category_group,
                                         top_k or s.top_k, max_documents or s.max_documents_per_query,
                                         s.graph_max_attempts))

    # ---------- introspection ----------
    def structure(self) -> dict:
        return {"nodes": [{"name": n, "agent": a, "description": d} for n, (a, d) in NODE_INFO.items()],
                "edges": [{"source": a, "condition": c, "target": b} for a, c, b in EDGES],
                "mermaid": mermaid(self.graph),
                "settings": {"first_retrieval_strategy": self.settings.graph_retrieval,
                             "max_attempts": self.settings.graph_max_attempts,
                             "recursion_limit": self.settings.graph_recursion_limit,
                             "orchestrator": self.settings.orchestrator}}

    def list_runs(self, limit: int = 50) -> list[dict]:
        return self.runs.list(limit)

    def get_run(self, run_id: str) -> dict:
        run = self.runs.get(run_id)
        if run is None:
            raise NotFoundError(f"Graph run '{run_id}' not found")
        return run

    @staticmethod
    def public(state: dict) -> dict:
        return serialisable(state)
