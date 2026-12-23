"""LLM client interface, response object and error classes."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class LLMResponse:
    text: str
    model: str
    provider: str
    finish_reason: str = "stop"
    usage: dict[str, Any] = field(default_factory=dict)      # prompt_tokens, completion_tokens, total_tokens, cost
    latency_seconds: float = 0.0
    attempts: int = 1
    response_id: Optional[str] = None
    cached: bool = False


class LLMError(Exception):
    """Base class. `retryable` tells the client whether another attempt may succeed."""
    retryable = False
    code = "llm_error"

    def __init__(self, message: str, status: Optional[int] = None, retry_after: Optional[float] = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class LLMConfigError(LLMError):          # no API key, unknown provider
    code = "llm_not_configured"


class LLMAuthError(LLMError):            # 401 invalid key, 402 no credits, 403 forbidden/moderated
    code = "llm_auth_or_credits"


class LLMBadRequestError(LLMError):      # 400 invalid request / context too long
    code = "llm_bad_request"


class LLMRateLimitError(LLMError):       # 429
    code = "llm_rate_limited"
    retryable = True


class LLMUnavailableError(LLMError):     # 408 / 5xx / network errors / timeouts
    code = "llm_unavailable"
    retryable = True


class LLMBadResponseError(LLMError):     # 200 but no usable content
    code = "llm_bad_response"
    retryable = True


class LLMClient(ABC):
    provider: str = "base"
    model: str = ""

    @abstractmethod
    def chat(self, messages: list[dict[str, str]], **params) -> LLMResponse:
        """Send chat messages and return the assistant's reply."""

    def describe(self) -> dict:
        return {"provider": self.provider, "model": self.model}
