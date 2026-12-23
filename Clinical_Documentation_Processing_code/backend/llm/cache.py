"""File cache for LLM responses and a JSONL call log (no database).

cache:  outputs/llm_cache/<sha256 of model+params+messages>.json  - identical prompts are free
log:    outputs/llm_calls/<yyyy-mm-dd>.jsonl                       - one line per call (no API key)
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .base import LLMResponse
from backend.core.file_store import atomic_write_text


class LLMCache:
    def __init__(self, root: Path, enabled: bool = True):
        self.dir = Path(root) / "llm_cache"
        self.enabled = enabled

    @staticmethod
    def key(model: str, messages: list[dict], params: dict) -> str:
        payload = json.dumps({"model": model, "messages": messages, "params": params}, sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()

    def get(self, key: str) -> Optional[LLMResponse]:
        p = self.dir / f"{key}.json"
        if not (self.enabled and p.exists()):
            return None
        r = LLMResponse(**json.loads(p.read_text(encoding="utf-8")))
        r.cached, r.latency_seconds = True, 0.0
        return r

    def put(self, key: str, resp: LLMResponse) -> None:
        if not self.enabled:
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.dir / f"{key}.json", json.dumps(asdict(resp), indent=2))


class CallLog:
    def __init__(self, root: Path, enabled: bool = True):
        self.dir = Path(root) / "llm_calls"
        self.enabled = enabled

    def write(self, record: dict) -> None:
        if not self.enabled:
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        with open(self.dir / f"{now:%Y-%m-%d}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": now.isoformat(), **record}, ensure_ascii=False) + "\n")
