"""A local stand-in for the OpenRouter API, for tests and offline demos (no network, no key).

    client = OpenRouterClient("test-key", model, transport=MockOpenRouter().transport())

It speaks the same JSON as /api/v1/chat/completions. By default it answers like a well-behaved
model (quotes the best source sentence with its [S#] tag). Queue scripted replies to simulate
failures:  mock.queue(status=429, headers={"Retry-After": "0"}), mock.queue(text="HbA1c is 9.9 [S1]").
"""
from __future__ import annotations

import json
from collections import deque
from typing import Optional

import httpx

from .extractive import ExtractiveLLM


class MockOpenRouter:
    def __init__(self):
        self.requests: list[dict] = []
        self.script: deque = deque()

    def queue(self, text: Optional[str] = None, status: int = 200, headers: Optional[dict] = None,
              body: Optional[dict] = None, raise_timeout: bool = False) -> "MockOpenRouter":
        self.script.append({"text": text, "status": status, "headers": headers or {}, "body": body,
                            "timeout": raise_timeout})
        return self

    def _reply(self, request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        self.requests.append({"headers": dict(request.headers), "json": payload, "url": str(request.url)})
        step = self.script.popleft() if self.script else {"text": None, "status": 200, "headers": {},
                                                           "body": None, "timeout": False}
        if step["timeout"]:
            raise httpx.ReadTimeout("simulated timeout", request=request)
        if step["status"] != 200:
            return httpx.Response(step["status"], headers=step["headers"],
                                  json={"error": {"code": step["status"], "message": f"simulated {step['status']}"}})
        if step["body"] is not None:
            return httpx.Response(200, json=step["body"])
        text = step["text"] if step["text"] is not None else ExtractiveLLM().chat(payload["messages"]).text
        return httpx.Response(200, json={
            "id": f"gen-mock-{len(self.requests)}", "model": payload.get("model"), "object": "chat.completion",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": sum(len(m["content"].split()) for m in payload["messages"]),
                      "completion_tokens": len(text.split()), "total_tokens": 0}})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._reply)
