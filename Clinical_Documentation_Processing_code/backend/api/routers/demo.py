"""Demo page for the pilot demonstration (static HTML calling the public API) and its scenarios."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

from backend.core.config_loader import load_yaml
from backend.core.paths import CONFIG_DIR

router = APIRouter(tags=["System"])
PAGE = Path(__file__).resolve().parents[1] / "static" / "demo.html"


@router.get("/demo", include_in_schema=False)
def demo_page() -> FileResponse:
    return FileResponse(PAGE, media_type="text/html")


@router.get("/demo/scenarios", summary="Demonstration scenarios (config/demo.yaml)")
def scenarios() -> dict:
    return load_yaml(CONFIG_DIR / "demo.yaml")
