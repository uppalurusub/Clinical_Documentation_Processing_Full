"""Health-check endpoints."""
from __future__ import annotations

import importlib.util
import os
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response, status

from backend.api.dependencies import get_container
from backend.planning import validate
from backend.schemas import HealthResponse, ReadinessCheck, ReadinessResponse
from backend.services.container import ServiceContainer

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness check")
def health(c: ServiceContainer = Depends(get_container)) -> HealthResponse:
    """Returns 200 while the process is running."""
    s = c.settings
    return HealthResponse(app_name=s.app_name, version=s.app_version, environment=s.environment,
                          timestamp=datetime.now(timezone.utc),
                          uptime_seconds=round(time.time() - c.started_at, 2))


@router.get("/health/ready", response_model=ReadinessResponse, summary="Readiness check",
            responses={503: {"model": ReadinessResponse, "description": "A required check failed"}})
def ready(response: Response, c: ServiceContainer = Depends(get_container)) -> ReadinessResponse:
    """Checks the requirement config, writable folders and optional file parsers."""
    report = validate(c.project_config)
    checks = [
        ReadinessCheck(name="project_config", ok=report.passed,
                       detail="valid" if report.passed else "; ".join(report.errors[:3])),
        ReadinessCheck(name="uploads_dir_writable", ok=os.access(c.settings.uploads_dir, os.W_OK),
                       detail=str(c.settings.uploads_dir)),
        ReadinessCheck(name="outputs_dir_writable", ok=os.access(c.settings.outputs_dir, os.W_OK),
                       detail=str(c.settings.outputs_dir)),
    ]
    try:
        vs = c.vector_store.stats()
        checks.append(ReadinessCheck(name="vector_store", ok=True,
                                     detail=f"ChromaDB at {vs['path']} | {vs['chunk_count']} chunks, "
                                            f"{vs['document_count']} documents"))
    except Exception as exc:                                   # pragma: no cover
        checks.append(ReadinessCheck(name="vector_store", ok=False, detail=str(exc)[:200]))
    required_ok = all(ch.ok for ch in checks)
    # optional parsers: reported but do not fail readiness
    for mod, ext in (("pymupdf", ".pdf (primary)"), ("pdfplumber", ".pdf (fallback)"), ("docx", ".docx")):
        found = importlib.util.find_spec(mod) is not None
        checks.append(ReadinessCheck(name=f"parser_{mod}", ok=found,
                                     detail=f"{ext} {'enabled' if found else 'needs pip install'}"))
    emb = c.embedder
    semantic = emb.provider == "sentence_transformers"
    checks.append(ReadinessCheck(
        name="embedding_model", ok=semantic,
        detail=(f"{emb.model_name} (dim {emb.dim})" if semantic else
                f"offline hashing fallback (lexical) - {getattr(emb, 'load_error', 'set CNLP_EMBEDDING_PROVIDER')}")))
    ans = c.rag.config()
    checks.append(ReadinessCheck(
        name="llm", ok=ans["provider"] == "openrouter",
        detail=(f"OpenRouter {ans['model']} (key configured)" if ans["provider"] == "openrouter"
                else f"extractive answers only - {ans['setup_note']}")))
    model = c.settings.classifier_model_path
    checks.append(ReadinessCheck(
        name="classifier_model", ok=model.exists(),
        detail=(f"{c.settings.classifier_mode} mode, model loaded" if model.exists()
                else f"{c.settings.classifier_mode} mode, no model file -> rules only "
                     "(python -m backend.ingestion.train_classifier)")))
    if not required_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(status="ready" if required_ok else "not_ready", checks=checks,
                             documents_indexed=len(c.repository.list_ids()))
