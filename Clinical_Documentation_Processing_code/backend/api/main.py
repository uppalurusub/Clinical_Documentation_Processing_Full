"""FastAPI application factory and Uvicorn entry point.

Run from the Clinical_NLP folder:
    uvicorn backend.api.main:app --reload
    python -m backend.api.main            # host/port/reload from CNLP_* settings
Then open http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import logging
import sys
import time
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse

from backend.core.settings import Settings, get_settings
from backend.monitoring.performance import RequestLog
from backend.services.container import ServiceContainer
from backend.services.errors import ServiceError
from backend.deploy.storage import StorageLock
from .routers import demo, documents, evaluation, graph, health, index, monitoring, query, rag, search, system

log = logging.getLogger("api")

DESCRIPTION = """
File-based multi-agent API for clinical document review.

* **Documents** - upload TXT/PDF/DOCX files; AG-1 classifies, AG-2 extracts sections and entities.
* **RAG Query** - ask questions; AG-3 retrieves, AG-4 answers with citations, AG-5 validates.
* **Semantic Search / Vector Index** - AG-3.1 embeds chunks (Sentence Transformers) into ChromaDB.
* **Clinical RAG Graph** - LangGraph connects the five agents; uploads and /query run through it.
* **RAG + LLM** - top-K semantic retrieval, grounded prompt, Llama 3.3 70B Instruct via OpenRouter,
  answer validation and document references.
* **Evaluation** - labelled evaluation dataset, full metric suite, KPI scorecard, history.
* **Monitoring** - token usage, LLM cost, document processing time, query latency (all from files).

* **System** - version, effective configuration, storage health; a demo page at `/demo`.

All data is stored as files (set `CNLP_STORAGE_DIR` to keep uploads, outputs and the embedded ChromaDB
vector store under one folder); there is no database server.
"""

TAGS = [
    {"name": "Health", "description": "Liveness and readiness checks."},
    {"name": "Documents", "description": "Upload, list, inspect and delete documents."},
    {"name": "RAG Query", "description": "Question answering with citations."},
    {"name": "Semantic Search", "description": "Nearest-neighbour search over the ChromaDB index."},
    {"name": "Vector Index", "description": "Embedding, indexing, statistics and validation."},
    {"name": "Clinical RAG Graph", "description": "LangGraph orchestration of the five agents."},
    {"name": "RAG + LLM", "description": "Answers from Llama 3.3 70B (OpenRouter) with document references."},
    {"name": "Monitoring", "description": "Token usage, LLM cost, processing time, latency, API metrics."},
    {"name": "Evaluation", "description": "KPI scorecards and QA evaluation runs."},
    {"name": "System", "description": "Version, effective configuration (no secrets) and storage health."},
]


def setup_logging(settings: Settings) -> None:
    settings.outputs_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    if not any(getattr(h, "_cnlp", False) for h in root.handlers):
        fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        for h in (logging.StreamHandler(sys.stdout),
                  logging.FileHandler(settings.outputs_dir / "api.log", encoding="utf-8")):
            h.setFormatter(fmt)
            h._cnlp = True
            root.addHandler(h)
    root.setLevel(settings.log_level.upper())


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        setup_logging(settings)
        lock = StorageLock(settings, owner=f"api {settings.host}:{settings.port}")
        if settings.storage_lock:
            lock.acquire()                     # one server per storage folder (file stores are single-process)
        app.state.container = ServiceContainer.build(settings)
        app.state.request_log = RequestLog(settings.outputs_dir, settings.metrics_log_requests)
        c = app.state.container
        log.info("%s %s started (%s) | documents: %d | embeddings: %s | vectors: %d", settings.app_name,
                 settings.app_version, settings.environment, len(c.repository.list_ids()),
                 c.embedder.model_name, c.vector_store.chunks.count())
        try:
            yield
        finally:
            lock.release()
            log.info("%s stopped", settings.app_name)

    app = FastAPI(title=settings.app_name, version=settings.app_version, description=DESCRIPTION,
                  openapi_tags=TAGS, lifespan=lifespan)

    # ---- request timing (written to the log and a response header) ----
    @app.middleware("http")
    async def timing(request: Request, call_next):
        t0 = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - t0) * 1000
        response.headers["X-Process-Time-ms"] = f"{ms:.1f}"
        req_log = getattr(request.app.state, "request_log", None)
        if req_log is not None and request.url.path not in ("/docs", "/redoc", "/openapi.json", "/favicon.ico"):
            # group by route template: /api/v1/documents/abc123 -> /api/v1/documents/{doc_id}
            template = request.url.path
            for name, value in request.path_params.items():
                template = template.replace(f"/{value}", f"/{{{name}}}")
            req_log.write(request.method, template, request.url.path, response.status_code, ms)
        log.info("%s %s -> %d (%.1f ms)", request.method, request.url.path, response.status_code, ms)
        return response

    # ---- uniform error bodies ----
    @app.exception_handler(ServiceError)
    async def service_error(request: Request, exc: ServiceError):
        return JSONResponse(status_code=exc.status_code,
                            content={"error": exc.code, "detail": exc.detail, "path": request.url.path})

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        detail = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        return JSONResponse(status_code=422,
                            content={"error": "validation_error", "detail": detail, "path": request.url.path})

    # ---- routes: router -> service -> implementation ----
    app.include_router(health.router)
    app.include_router(documents.router, prefix=settings.api_prefix)
    app.include_router(query.router, prefix=settings.api_prefix)
    app.include_router(search.router, prefix=settings.api_prefix)
    app.include_router(index.router, prefix=settings.api_prefix)
    app.include_router(graph.router, prefix=settings.api_prefix)
    app.include_router(rag.router, prefix=settings.api_prefix)
    app.include_router(monitoring.router, prefix=settings.api_prefix)
    app.include_router(evaluation.router, prefix=settings.api_prefix)
    app.include_router(system.router, prefix=settings.api_prefix)
    app.include_router(demo.router)

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse(url="/docs")

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    s = get_settings()
    uvicorn.run("backend.api.main:app", host=s.host, port=s.port, reload=s.reload,
                log_level=s.log_level.lower())
