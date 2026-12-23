"""Document processor backed by the Phase 1 five-agent orchestrator (AG-1 -> AG-2)."""
from __future__ import annotations

from pathlib import Path

from backend.agents import Orchestrator
from backend.agents.contracts import DocumentState
from backend.core.file_store import FileStore
from backend.core.models import ProjectConfig
from .base import DocumentProcessor


class AgentPipelineProcessor(DocumentProcessor):
    name = "agent_pipeline"

    def __init__(self, cfg: ProjectConfig, store: FileStore):
        self.orchestrator = Orchestrator(cfg, store)     # reused as-is from Phase 1

    def process(self, file_path: Path) -> DocumentState:
        # Orchestrator.ingest runs AG-1 and AG-2 and writes outputs/documents/<doc_id>.json
        return self.orchestrator.ingest(file_path)
