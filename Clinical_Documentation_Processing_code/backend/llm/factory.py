"""Build the LLM clients from settings.

Returns (primary, fallback, note):
  primary   OpenRouter client (Llama 3.3 70B) or the extractive client
  fallback  extractive client used after OpenRouter errors (None if CNLP_LLM_FALLBACK_EXTRACTIVE=false)
  note      why the primary is extractive, if it is (e.g. missing API key)
"""
from __future__ import annotations

from typing import Optional

from backend.core.settings import Settings
from .base import LLMClient, LLMConfigError
from .extractive import ExtractiveLLM
from .openrouter import OpenRouterClient


def build_llm(settings: Settings, transport=None) -> tuple[LLMClient, Optional[LLMClient], Optional[str]]:
    fallback = ExtractiveLLM() if settings.llm_fallback_extractive else None
    if settings.llm_provider == "extractive" or settings.answer_mode == "extractive":
        return ExtractiveLLM(), None, "CNLP_LLM_PROVIDER/CNLP_ANSWER_MODE set to extractive"
    try:
        client = OpenRouterClient(
            settings.openrouter_api_key, settings.llm_model, settings.openrouter_base_url,
            settings.llm_timeout_seconds, settings.llm_max_retries, settings.llm_backoff_seconds,
            settings.openrouter_site_url, settings.openrouter_app_name,
            defaults={"temperature": settings.llm_temperature, "top_p": settings.llm_top_p,
                      "max_tokens": settings.llm_max_tokens, "seed": settings.llm_seed,
                      **({"usage": {"include": True}} if settings.llm_request_usage else {})},
            transport=transport)
        return client, fallback, None
    except LLMConfigError as exc:
        if fallback is None:
            raise
        return ExtractiveLLM(), fallback, f"{exc} Using the offline extractive answerer."
