"""FastAPI dependencies: hand each router the service it needs from the app's container."""
from __future__ import annotations

from fastapi import Request

from backend.core.settings import Settings
from backend.services import DocumentService, EvaluationService, QueryService
from backend.services.container import ServiceContainer


def get_container(request: Request) -> ServiceContainer:
    return request.app.state.container


def get_settings_dep(request: Request) -> Settings:
    return get_container(request).settings


def get_document_service(request: Request) -> DocumentService:
    return get_container(request).documents


def get_query_service(request: Request) -> QueryService:
    return get_container(request).query


def get_evaluation_service(request: Request) -> EvaluationService:
    return get_container(request).evaluation


def get_indexing_service(request: Request):
    return get_container(request).indexing


def get_search_service(request: Request):
    return get_container(request).search


def get_graph_service(request: Request):
    return get_container(request).graph


def get_rag_service(request: Request):
    return get_container(request).rag
