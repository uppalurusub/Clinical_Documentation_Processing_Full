"""Builds and holds the service objects for one app instance (simple dependency injection)."""
from __future__ import annotations

import time
from dataclasses import dataclass

from backend.core.config_loader import load_project_config
from backend.core.file_store import FileStore
from backend.core.models import ProjectConfig
from backend.core.settings import Settings
from backend.implementations import (FileDocumentRepository, build_evaluator, build_processor,
                                     build_rag_engine)
from backend.graph.nodes import GraphDeps
from backend.ingestion.config import build_classifier, build_cleaner, load_ingestion_config
from backend.ingestion.pipeline import IngestionPipeline
from backend.vectorstore.chroma_store import ChromaVectorStore
from backend.vectorstore.embeddings import EmbeddingProvider, build_embedder
from .document_service import DocumentService
from .evaluation_service import EvaluationService
from .indexing_service import IndexingService
from .query_service import QueryService
from backend.agents.answer_generation_agent import AnswerGenerationValidationAgent
from backend.llm.cache import CallLog, LLMCache
from backend.llm.factory import build_llm
from backend.llm.prompts import PromptBuilder, load_templates
from backend.llm.validation import AnswerValidator
from .graph_service import GraphService
from .rag_service import RAGService
from .search_service import SearchService


@dataclass
class ServiceContainer:
    settings: Settings
    project_config: ProjectConfig
    store: FileStore
    repository: FileDocumentRepository
    documents: DocumentService
    query: QueryService
    evaluation: EvaluationService
    started_at: float
    embedder: EmbeddingProvider
    vector_store: ChromaVectorStore
    indexing: IndexingService
    search: SearchService
    graph: GraphService
    rag: RAGService

    @classmethod
    def build(cls, settings: Settings) -> "ServiceContainer":
        settings.ensure_dirs()
        cfg = load_project_config(settings.config_dir)
        store = FileStore(settings.outputs_dir)
        repo = FileDocumentRepository(settings.uploads_dir, store)
        ing = load_ingestion_config(settings.config_dir)
        embedder = build_embedder(settings)
        vstore = ChromaVectorStore(settings.vector_store_dir, embedder.fingerprint, embedder.dim,
                                   settings.chroma_collection_prefix, settings.vector_distance)
        indexing = IndexingService(settings, repo, embedder, vstore)
        search = SearchService(embedder, vstore, settings.search_top_k, settings.search_min_score)
        processor = build_processor(settings, cfg, store)
        pipeline = getattr(processor, "pipeline", None) or IngestionPipeline(cfg, settings)
        llm, llm_fallback, llm_note = build_llm(settings)
        answerer = AnswerGenerationValidationAgent(
            llm, PromptBuilder(load_templates(settings.config_dir), settings.rag_context_char_budget),
            AnswerValidator(settings.rag_min_support,
                            load_templates(settings.config_dir).get("insufficient_marker", "do not contain enough information")),
            fallback=llm_fallback, cache=LLMCache(settings.outputs_dir, settings.llm_cache),
            call_log=CallLog(settings.outputs_dir, settings.llm_log_calls), top_k=settings.rag_top_k,
            setup_note=llm_note)
        deps = GraphDeps(settings, pipeline, repo, store, indexing, embedder, vstore, answerer=answerer)
        graph = GraphService(deps)
        rag = RAGService(settings, deps, graph)
        documents = DocumentService(
            settings, cfg, repo, processor,
            classifier=build_classifier(cfg, ing, settings), cleaner=build_cleaner(ing),
            category_groups=ing["category_groups"],
            classifier_factory=lambda mode: build_classifier(cfg, ing, settings, mode),
            indexer=indexing, graph=graph)
        query = QueryService(settings, repo,
                             build_rag_engine(settings, cfg, embedder=embedder, vector_store=vstore), store,
                             graph=graph)
        evaluation = EvaluationService(cfg, build_evaluator(settings, cfg), query, store)
        return cls(settings, cfg, store, repo, documents, query, evaluation, time.time(),
                   embedder, vstore, indexing, search, graph, rag)
