"""Load config/ingestion.yaml and build the cleaner, chunker and classifier from settings."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from backend.core.config_loader import load_yaml
from backend.core.models import ProjectConfig
from backend.core.settings import Settings
from .chunker import Chunker, ChunkingConfig
from .classifier import DocumentClassifier, MLClassifier, RuleBasedClassifier
from .text_cleaner import TextCleaner


def load_ingestion_config(config_dir: Path) -> dict:
    return load_yaml(Path(config_dir) / "ingestion.yaml")


def chunking_config(settings: Settings, **overrides) -> ChunkingConfig:
    base = dict(size=settings.chunk_size, overlap=settings.chunk_overlap,
                unit=settings.chunk_unit, respect_sections=settings.chunk_respect_sections)
    base.update({k: v for k, v in overrides.items() if v is not None})
    return ChunkingConfig(**base)


def build_cleaner(ing: dict) -> TextCleaner:
    return TextCleaner(ing.get("cleaning", {}))


def build_chunker(settings: Settings, **overrides) -> Chunker:
    return Chunker(chunking_config(settings, **overrides))


def build_classifier(cfg: ProjectConfig, ing: dict, settings: Settings,
                     mode: Optional[str] = None) -> DocumentClassifier:
    cls_cfg = ing["classification"]
    rules = RuleBasedClassifier(cfg.document_types, cls_cfg)
    mode = mode or settings.classifier_mode
    ml = MLClassifier.load(settings.classifier_model_path) if mode != "rules" else None
    return DocumentClassifier(rules, ing["category_groups"], mode=mode, ml=ml,
                              ml_weight=settings.ml_weight,
                              min_confidence=cls_cfg.get("min_confidence", 0.35))
