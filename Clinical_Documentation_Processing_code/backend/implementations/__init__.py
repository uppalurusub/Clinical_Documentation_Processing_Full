"""Implementation registry: settings pick a class by name.

To add an engine later (e.g. an LLM or LangGraph one), write the class and add it here;
then set CNLP_RAG_ENGINE=<name>. Routers and services stay unchanged.
"""
from __future__ import annotations

from backend.core.file_store import FileStore
from backend.core.models import ProjectConfig
from backend.core.settings import Settings
from .agent_processor import AgentPipelineProcessor
from .agent_rag_engine import AgentBaselineRAGEngine
from .base import DocumentProcessor, DocumentRepository, Evaluator, RAGEngine
from .file_repository import FileDocumentRepository, state_from_record
from .ingestion_processor import IngestionPipelineProcessor
from .kpi_evaluator import KPIBaselineEvaluator
from .semantic_rag_engine import SemanticRAGEngine

PROCESSORS = {
    "ingestion_pipeline": lambda s, cfg, store: IngestionPipelineProcessor(cfg, s, store),   # default
    "agent_pipeline": lambda s, cfg, store: AgentPipelineProcessor(cfg, store),             # Phase 1 baseline
}
RAG_ENGINES = {
    "agent_baseline": lambda s, cfg, **deps: AgentBaselineRAGEngine(s.min_answer_confidence),   # keyword
    "semantic": lambda s, cfg, **deps: SemanticRAGEngine(deps["embedder"], deps["vector_store"],
                                                         s.min_answer_confidence),          # ChromaDB
}
EVALUATORS = {"kpi_baseline": lambda s, cfg: KPIBaselineEvaluator(cfg)}


def _pick(registry: dict, name: str, kind: str):
    if name not in registry:
        raise ValueError(f"Unknown {kind} '{name}'. Available: {', '.join(registry)}")
    return registry[name]


def build_processor(s: Settings, cfg: ProjectConfig, store: FileStore) -> DocumentProcessor:
    return _pick(PROCESSORS, s.document_processor, "document processor")(s, cfg, store)


def build_rag_engine(s: Settings, cfg: ProjectConfig, **deps) -> RAGEngine:
    """deps: embedder and vector_store, needed by the semantic engine."""
    return _pick(RAG_ENGINES, s.rag_engine, "RAG engine")(s, cfg, **deps)


def build_evaluator(s: Settings, cfg: ProjectConfig) -> Evaluator:
    return _pick(EVALUATORS, s.evaluator, "evaluator")(s, cfg)


__all__ = ["DocumentProcessor", "DocumentRepository", "Evaluator", "RAGEngine",
           "FileDocumentRepository", "AgentPipelineProcessor", "IngestionPipelineProcessor", "AgentBaselineRAGEngine", "SemanticRAGEngine",
           "KPIBaselineEvaluator", "state_from_record", "build_processor",
           "build_rag_engine", "build_evaluator", "PROCESSORS", "RAG_ENGINES", "EVALUATORS"]
