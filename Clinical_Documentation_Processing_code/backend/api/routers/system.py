"""System endpoints: version, effective configuration (secrets removed) and storage health."""
from __future__ import annotations

import json
import platform
import time
from pathlib import Path

from fastapi import APIRouter, Depends, Query

from backend.api.dependencies import get_container
from backend.deploy import storage
from backend.services.container import ServiceContainer

router = APIRouter(prefix="/system", tags=["System"])
SECRET_FIELDS = {"openrouter_api_key"}


def effective_config(s) -> dict:
    """All settings as the server uses them; secrets are replaced by whether they are set."""
    data = json.loads(s.model_dump_json(exclude=SECRET_FIELDS))
    data["openrouter_api_key_set"] = bool(s.openrouter_api_key)
    return data


def latest_evaluation(outputs_dir: Path) -> dict | None:
    hist = Path(outputs_dir) / "evaluations" / "history.jsonl"
    if not hist.exists():
        return None
    lines = [l for l in hist.read_text(encoding="utf-8").splitlines() if l.strip()]
    return json.loads(lines[-1]) if lines else None


@router.get("/info", summary="Version, models, storage summary and latest KPI results")
def info(c: ServiceContainer = Depends(get_container)) -> dict:
    s = c.settings
    st = storage.status(s)
    return {
        "app_name": s.app_name, "version": s.app_version, "environment": s.environment,
        "python": platform.python_version(), "platform": platform.platform(terse=True),
        "uptime_seconds": round(time.time() - c.started_at, 1),
        "embedding": {"provider": c.embedder.provider, "model": c.embedder.model_name, "dim": c.embedder.dim},
        "llm": {**c.rag.config(), "api_key_set": bool(s.openrouter_api_key)},
        "storage": {"storage_dir": st["storage_dir"], "documents": st["documents"],
                    "indexed_documents": st["indexed_documents"], "vectors": c.vector_store.chunks.count(),
                    "folders": {k: v["path"] for k, v in st["folders"].items()}},
        "latest_evaluation": latest_evaluation(s.outputs_dir),
    }


@router.get("/config", summary="Effective configuration (API key hidden)")
def config(c: ServiceContainer = Depends(get_container)) -> dict:
    return effective_config(c.settings)


@router.get("/storage", summary="Storage folders, sizes, counts; ?verify=true cross-checks documents and vectors")
def storage_health(verify: bool = Query(False, description="Also check documents <-> chunks <-> vectors"),
                   c: ServiceContainer = Depends(get_container)) -> dict:
    out = storage.status(c.settings)
    if verify:
        v = storage.verify(c.settings, c)
        out["verify"] = {k: v[k] for k in ("ok", "documents", "chunks", "vectors", "embedding", "problems")}
    return out
