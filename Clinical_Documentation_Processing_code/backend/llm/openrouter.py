"""OpenRouter chat-completions client (OpenAI-compatible API).

POST {base_url}/chat/completions
  headers: Authorization: Bearer <key>, optional HTTP-Referer and X-Title (app attribution)
  body:    model, messages, temperature, top_p, max_tokens, seed

Error handling
  401/402/403      -> LLMAuthError        (no retry: fix the key or credits)
  400/413/422      -> LLMBadRequestError  (no retry)
  429              -> LLMRateLimitError   (retry, honours Retry-After)
  408/5xx/network  -> LLMUnavailableError (retry with exponential backoff + jitter)
  200 with an `error` object or empty content -> LLMBadResponseError (retry)
"""
from __future__ import annotations

import logging
import random
import time
from typing import Any, Optional

import httpx

from .base import (LLMAuthError, LLMBadRequestError, LLMBadResponseError, LLMClient, LLMConfigError, LLMError,
                   LLMRateLimitError, LLMResponse, LLMUnavailableError)

log = logging.getLogger("llm.openrouter")


class OpenRouterClient(LLMClient):
    provider = "openrouter"

    def __init__(self, api_key: str, model: str, base_url: str = "https://openrouter.ai/api/v1",
                 timeout: float = 60.0, max_retries: int = 3, backoff: float = 2.0,
                 site_url: str = "", app_name: str = "", defaults: Optional[dict] = None,
                 transport: Optional[httpx.BaseTransport] = None, sleep=time.sleep):
        if not api_key:
            raise LLMConfigError("OpenRouter API key is missing. Set OPENROUTER_API_KEY in .env.")
        self.model, self.max_retries, self.backoff, self.sleep = model, max_retries, backoff, sleep
        self.defaults = defaults or {}
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        if site_url:
            headers["HTTP-Referer"] = site_url
        if app_name:
            headers["X-Title"] = app_name
        # `transport` lets tests plug in httpx.MockTransport instead of the network
        self.http = httpx.Client(base_url=base_url.rstrip("/"), headers=headers, timeout=timeout, transport=transport)

    # ---------- error mapping ----------
    @staticmethod
    def _error_from_response(r: httpx.Response) -> LLMError:
        try:
            body = r.json()
            msg = (body.get("error") or {}).get("message") or r.text[:300]
        except ValueError:
            msg = r.text[:300]
        retry_after = None
        if r.headers.get("Retry-After"):
            try:
                retry_after = float(r.headers["Retry-After"])
            except ValueError:
                pass
        s = r.status_code
        if s in (401, 402, 403):
            return LLMAuthError(f"OpenRouter {s}: {msg}", s)
        if s == 429:
            return LLMRateLimitError(f"OpenRouter 429 rate limited: {msg}", s, retry_after)
        if s == 408 or s >= 500:
            return LLMUnavailableError(f"OpenRouter {s}: {msg}", s, retry_after)
        return LLMBadRequestError(f"OpenRouter {s}: {msg}", s)

    @staticmethod
    def _usage(raw: Any, messages: list[dict], text: str) -> dict:
        """Normalise usage. Missing or null token counts are estimated (~4 characters per token)
        and flagged, so tokens and cost are never silently recorded as zero.             [D-07]"""
        u = dict(raw) if isinstance(raw, dict) else {}

        def num(v):
            try:
                return int(float(v))
            except (TypeError, ValueError):
                return None
        p, c = num(u.get("prompt_tokens")), num(u.get("completion_tokens"))
        estimated = []
        if p is None:
            p = max(1, round(sum(len(m.get("content", "")) for m in messages) / 4))
            estimated.append("prompt_tokens")
        if c is None:
            c = max(1, round(len(text) / 4))
            estimated.append("completion_tokens")
        u.update(prompt_tokens=p, completion_tokens=c, total_tokens=p + c)
        if u.get("cost") is not None:
            try:
                u["cost"] = float(u["cost"])
            except (TypeError, ValueError):
                u.pop("cost")
        if estimated:
            u["estimated"] = True
            u["estimated_fields"] = estimated
        return u

    def _parse(self, data: dict[str, Any], latency: float, attempt: int, messages: list[dict] = ()) -> LLMResponse:
        if data.get("error"):
            raise LLMBadResponseError(f"OpenRouter error in body: {data['error'].get('message', data['error'])}")
        choices = data.get("choices") or []
        if not choices:
            raise LLMBadResponseError("OpenRouter returned no choices")
        ch = choices[0]
        if ch.get("error"):
            raise LLMBadResponseError(f"Provider error: {ch['error'].get('message', ch['error'])}")
        text = ((ch.get("message") or {}).get("content") or "").strip()
        if not text:
            raise LLMBadResponseError(f"Empty completion (finish_reason={ch.get('finish_reason')})")
        return LLMResponse(text=text, model=data.get("model", self.model), provider=self.provider,
                           finish_reason=ch.get("finish_reason") or "stop",
                           usage=self._usage(data.get("usage"), list(messages), text),
                           latency_seconds=round(latency, 3), attempts=attempt, response_id=data.get("id"))

    # ---------- public ----------
    def chat(self, messages: list[dict[str, str]], **params) -> LLMResponse:
        body = {"model": self.model, "messages": messages, **self.defaults,
                **{k: v for k, v in params.items() if v is not None}}
        last: Optional[LLMError] = None
        for attempt in range(1, self.max_retries + 2):
            t0 = time.perf_counter()
            try:
                r = self.http.post("/chat/completions", json=body)
                if r.status_code != 200:
                    raise self._error_from_response(r)
                return self._parse(r.json(), time.perf_counter() - t0, attempt, messages)
            except httpx.TimeoutException as exc:
                last = LLMUnavailableError(f"OpenRouter timeout: {exc}")
            except httpx.TransportError as exc:
                last = LLMUnavailableError(f"OpenRouter connection error: {exc}")
            except ValueError as exc:                       # invalid JSON
                last = LLMBadResponseError(f"Invalid JSON from OpenRouter: {exc}")
            except LLMError as exc:
                last = exc
            if not last.retryable or attempt > self.max_retries:
                break
            wait = last.retry_after if last.retry_after is not None else self.backoff * 2 ** (attempt - 1)
            wait = min(wait, 60.0) * (1 + random.uniform(0, 0.25))
            log.warning("OpenRouter attempt %d failed (%s); retrying in %.1fs", attempt, last, wait)
            self.sleep(wait)
        raise last

    def describe(self) -> dict:
        return {"provider": self.provider, "model": self.model, "base_url": str(self.http.base_url),
                "max_retries": self.max_retries}
