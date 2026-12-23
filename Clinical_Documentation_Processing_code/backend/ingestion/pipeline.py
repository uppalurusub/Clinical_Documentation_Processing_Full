"""Document ingestion pipeline.

    AG-1.1 Text Extraction and Chunking  ->  AG-1.2 Document Classification
        ->  AG-2 Section & Entity Extraction (Phase 1 agent, reused)

Saving is done by the caller (implementations/ingestion_processor.py) so the pipeline
can also be used offline for evaluation without writing files.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from backend.agents.classification_agent import DocumentClassificationAgent
from backend.agents.contracts import DocumentState
from backend.agents.extraction_agent import ExtractionAgent
from backend.agents.text_extraction_chunking_agent import TextExtractionChunkingAgent
from backend.core.models import ProjectConfig
from backend.core.settings import Settings
from .config import build_chunker, build_classifier, build_cleaner, load_ingestion_config


class IngestionPipeline:
    def __init__(self, cfg: ProjectConfig, settings: Settings, classifier_mode: Optional[str] = None):
        self.settings = settings
        self.ing = load_ingestion_config(settings.config_dir)
        self.cleaner = build_cleaner(self.ing)
        self.classifier = build_classifier(cfg, self.ing, settings, classifier_mode)
        self.sections_entities = ExtractionAgent(cfg.document_types)              # AG-2
        self.extract_chunk = TextExtractionChunkingAgent(
            self.cleaner, build_chunker(settings), self.sections_entities,
            self.ing.get("cleaning", {}).get("min_chars_text_layer", 20))          # AG-1.1
        self.classify = DocumentClassificationAgent(self.classifier)               # AG-1.2

    @property
    def agents(self):
        return [self.extract_chunk, self.classify, self.sections_entities]

    def process(self, file_path: Path, doc_id: Optional[str] = None) -> DocumentState:
        state = DocumentState(doc_id=doc_id or Path(file_path).stem, file_path=str(file_path))
        state = self.extract_chunk(state)
        if state.errors:                       # nothing to classify if extraction failed
            return state
        state = self.classify(state)
        return self.sections_entities(state)

    def rechunk(self, state: DocumentState, **overrides) -> DocumentState:
        """Re-chunk an already processed document with different size/overlap/unit."""
        chunker = build_chunker(self.settings, **overrides)
        state = self.extract_chunk.chunk(state, chunker)
        for c in state.chunks:
            c.document_type = state.document_type
        return state
