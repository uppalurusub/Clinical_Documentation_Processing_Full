"""Application settings from environment variables (and an optional .env file).

Every variable uses the prefix CNLP_, e.g. CNLP_PORT=8080 or CNLP_TOP_K=5.
See .env.example for the full list.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Optional

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from .paths import CONFIG_DIR, DATA_DIR, DOCS_DIR, OUTPUTS_DIR, PROJECT_ROOT, SAMPLES_DIR


def _read_version() -> str:
    try:
        return (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip() or "0.0.0"
    except OSError:
        return "0.0.0"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CNLP_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- application ---
    app_name: str = "Clinical NLP API"
    app_version: str = Field(_read_version(), description="From the VERSION file")
    environment: str = Field("local", description="local | dev | demo | pilot")
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # --- server (used by `python -m backend.api.main`) ---
    host: str = "127.0.0.1"
    port: int = 8000
    reload: bool = False

    # --- file locations (no database) ---
    # CNLP_STORAGE_DIR puts all persistent data under one folder, separate from the code:
    #   <storage>/uploads  <storage>/outputs  <storage>/vector_store  <storage>/backups
    #   <storage>/models (trained classifier + embedding model cache)
    # Folders set explicitly (CNLP_UPLOADS_DIR ...) still win.
    storage_dir: Optional[Path] = Field(None, description="Root folder for all persistent data")
    backup_dir: Optional[Path] = Field(None, description="Where storage backups go (default <storage>/backups)")
    storage_lock: bool = Field(True, description="Refuse to start a second server on the same storage")
    config_dir: Path = CONFIG_DIR
    uploads_dir: Path = DATA_DIR / "uploads"
    samples_dir: Path = SAMPLES_DIR
    outputs_dir: Path = OUTPUTS_DIR
    docs_dir: Path = DOCS_DIR

    # --- uploads ---
    max_upload_mb: float = 10.0
    # NoDecode: read "CNLP_ALLOWED_EXTENSIONS=.txt,.pdf" as plain text, split below
    allowed_extensions: Annotated[list[str], NoDecode] = [".txt", ".pdf", ".docx"]

    # --- PDF handling ---
    max_pdf_pages: int = Field(500, ge=1, description="Reject PDFs with more pages")
    deduplicate_uploads: bool = Field(True, description="Same file content -> return existing document")
    dataset_dir: Path = DATA_DIR / "dataset"

    # --- chunking ---
    chunk_size: int = Field(800, ge=50, le=20000, description="Chunk length in chunk_unit")
    chunk_overlap: int = Field(120, ge=0, description="Overlap between consecutive chunks")
    chunk_unit: Literal["chars", "words"] = "chars"
    chunk_respect_sections: bool = Field(True, description="Never let a chunk cross a section")

    # --- classification ---
    classifier_mode: Literal["rules", "ml", "hybrid"] = "hybrid"   # hybrid/ml fall back to rules if no model
    classifier_model_path: Path = OUTPUTS_DIR / "models" / "document_classifier.pkl"
    ml_weight: float = Field(0.5, ge=0.0, le=1.0, description="ML share in hybrid mode")

    # --- embeddings (see config/embeddings.yaml for the candidate models) ---
    embedding_provider: Literal["sentence_transformers", "hashing"] = "sentence_transformers"
    embedding_model: str = Field("sentence-transformers/all-MiniLM-L6-v2",
                                 description="Hugging Face id or a local model folder")
    embedding_device: str = "cpu"
    embedding_batch_size: int = Field(32, ge=1, le=1024)
    embedding_normalize: bool = True
    embedding_query_prefix: str = Field("", description="e.g. 'query: ' for e5 models")
    embedding_document_prefix: str = Field("", description="e.g. 'passage: ' for e5 models")
    embedding_cache_dir: Path = PROJECT_ROOT / "models" / "embeddings"
    embedding_fallback: bool = Field(True, description="Use the offline hashing embedder if the model can't load")
    hashing_dim: int = Field(1024, ge=64, le=16384)

    # --- vector store (ChromaDB embedded, persisted as files) ---
    vector_store_dir: Path = OUTPUTS_DIR / "vector_store"
    chroma_collection_prefix: str = "clinical"
    vector_distance: Literal["cosine", "l2", "ip"] = "cosine"
    auto_index: bool = Field(True, description="Index documents right after upload")
    search_top_k: int = Field(5, ge=1, le=100)
    search_min_score: float = Field(0.0, ge=-1.0, le=1.0)

    # --- LangGraph orchestration ---
    orchestrator: Literal["langgraph", "direct"] = Field(
        "langgraph", description="langgraph: uploads and /query run through the Clinical RAG graph")
    graph_retrieval: Literal["semantic", "keyword", "hybrid"] = Field(
        "semantic", description="First retrieval strategy; retries switch to hybrid")
    graph_max_attempts: int = Field(2, ge=1, le=5, description="Retrieval attempts before giving up")
    graph_recursion_limit: int = Field(25, ge=5, le=200)
    graph_flag_abstentions: bool = Field(False, description="Also flag 'not in the documents' answers for review")
    graph_min_term_coverage: float = Field(0.5, ge=0.0, le=1.0,
                                           description="Cited evidence must cover this share of question terms")
    graph_min_evidence: float = Field(0.3, ge=0.0, le=1.0,
                                      description="Best evidence score below this -> answer needs review")
    graph_save_runs: bool = Field(True, description="Write every run to outputs/graph_runs/<run_id>.json")

    # --- answer generation (LLM via OpenRouter) ---
    answer_mode: Literal["llm", "extractive"] = Field(
        "llm", description="llm: Llama 3.3 via OpenRouter; extractive: quote the best sentences (no LLM)")
    llm_provider: Literal["openrouter", "extractive"] = "openrouter"
    openrouter_api_key: str = Field("", validation_alias=AliasChoices("CNLP_OPENROUTER_API_KEY", "OPENROUTER_API_KEY"),
                                    repr=False, description="Read from the environment or .env, never logged")
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_site_url: str = Field("", description="Optional HTTP-Referer header (OpenRouter attribution)")
    openrouter_app_name: str = Field("Clinical NLP RAG", description="Optional X-Title header")
    llm_model: str = "meta-llama/llama-3.3-70b-instruct"
    llm_temperature: float = Field(0.1, ge=0.0, le=2.0)
    llm_top_p: float = Field(1.0, gt=0.0, le=1.0)
    llm_max_tokens: int = Field(600, ge=16, le=8192)
    llm_seed: Optional[int] = Field(42, description="Best-effort reproducibility; ignored by some providers")
    llm_timeout_seconds: float = Field(60.0, ge=1.0, le=600.0)
    llm_max_retries: int = Field(3, ge=0, le=10, description="Retries for 408/429/5xx/timeouts")
    llm_backoff_seconds: float = Field(2.0, ge=0.0, le=60.0, description="Base for exponential backoff")
    llm_fallback_extractive: bool = Field(True, description="If the LLM fails, answer extractively and flag review")
    llm_cache: bool = Field(True, description="Cache identical prompts in outputs/llm_cache/ (saves cost)")
    llm_log_calls: bool = Field(True, description="Append every call to outputs/llm_calls/<yyyy-mm-dd>.jsonl")
    llm_max_generation_attempts: int = Field(2, ge=1, le=4, description="1 + regenerations after failed validation")

    llm_request_usage: bool = Field(True, description="Ask OpenRouter to include actual cost in usage")

    # --- monitoring and evaluation ---
    metrics_log_requests: bool = Field(True, description="Append each API request to outputs/metrics/")
    evaluation_dir: Path = DATA_DIR / "evaluation"

    # --- RAG context ---
    rag_top_k: int = Field(6, ge=1, le=30, description="Chunks put into the prompt")
    rag_context_char_budget: int = Field(6000, ge=500, le=100000, description="Max characters of context")
    rag_min_support: float = Field(0.5, ge=0.0, le=1.0,
                                   description="Share of answer sentences that must be supported by cited text")

    # --- RAG / agents ---
    document_processor: str = Field("ingestion_pipeline", description="Registered document processor")
    rag_engine: str = Field("agent_baseline", description="Registered RAG engine")
    evaluator: str = Field("kpi_baseline", description="Registered evaluator")
    top_k: int = Field(3, ge=1, le=20)
    max_documents_per_query: int = Field(5, ge=1, le=100)
    min_answer_confidence: float = Field(0.6, ge=0.0, le=1.0)

    @field_validator("allowed_extensions", mode="before")
    @classmethod
    def _split_extensions(cls, v):
        # allow CNLP_ALLOWED_EXTENSIONS=.txt,.pdf as well as a JSON list
        if isinstance(v, str) and not v.strip().startswith("["):
            v = [x.strip() for x in v.split(",") if x.strip()]
        return [x.lower() if x.startswith(".") else f".{x.lower()}" for x in v]

    @model_validator(mode="after")
    def _check_chunking(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return self

    @field_validator("config_dir", "uploads_dir", "samples_dir", "outputs_dir", "docs_dir",
                     "dataset_dir", "classifier_model_path", "embedding_cache_dir", "vector_store_dir",
                     "evaluation_dir", "storage_dir", "backup_dir")
    @classmethod
    def _resolve_relative(cls, v: Optional[Path]) -> Optional[Path]:
        if v is None or str(v).strip() == "":
            return None
        v = Path(v)
        return v if v.is_absolute() else (PROJECT_ROOT / v).resolve()

    @model_validator(mode="after")
    def _storage_layout(self):
        if self.storage_dir is not None:
            for field, sub in (("uploads_dir", "uploads"), ("outputs_dir", "outputs"),
                               ("vector_store_dir", "vector_store"),
                               ("classifier_model_path", "models/document_classifier.pkl"),
                               ("embedding_cache_dir", "models/embeddings")):
                if field not in self.model_fields_set:
                    setattr(self, field, self.storage_dir / sub)
        if self.backup_dir is None:
            self.backup_dir = (self.storage_dir or PROJECT_ROOT) / "backups"
        return self

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)

    def ensure_dirs(self) -> None:
        for d in (self.uploads_dir, self.outputs_dir):
            Path(d).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
