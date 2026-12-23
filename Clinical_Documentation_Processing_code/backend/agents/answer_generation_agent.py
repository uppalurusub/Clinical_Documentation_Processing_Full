"""Answer Generation and Validation Agent (AG-4 generation + AG-5 validation for LLM answers).

generate():  retrieved chunks -> numbered sources [S1..Sn] within a character budget -> prompt
             (config/prompts.yaml) -> Llama 3.3 70B Instruct via OpenRouter -> draft answer.
             Errors: retries inside the client; then falls back to the offline extractive answerer
             (flagged), so the API always returns an answer or a clear error.
validate():  citation, number and sentence-support checks (backend/llm/validation.py).
references(): the cited sources as document references (doc id, file, pages, section, quote).
Responses are cached by prompt and every call is logged to outputs/llm_calls/*.jsonl.
"""
from __future__ import annotations

import logging
from typing import Callable, Optional

from backend.nlp.clinical_terms import term_coverage
from backend.agents.retrieval_agent import tokens
from backend.llm.extractive import HEADING, SENT
from backend.llm.base import LLMClient, LLMError
from backend.llm.cache import CallLog, LLMCache
from backend.llm.prompts import PromptBuilder, Source
from backend.llm.validation import AnswerValidator, ValidationReport

log = logging.getLogger("agents.answer")


class AnswerGenerationValidationAgent:
    agent_id = "AG-4/AG-5"
    name = "Answer Generation and Validation Agent"

    def __init__(self, llm: LLMClient, prompts: PromptBuilder, validator: AnswerValidator,
                 fallback: Optional[LLMClient] = None, cache: Optional[LLMCache] = None,
                 call_log: Optional[CallLog] = None, top_k: int = 6, setup_note: Optional[str] = None):
        self.llm, self.fallback, self.prompts, self.validator = llm, fallback, prompts, validator
        self.cache, self.call_log, self.top_k, self.setup_note = cache, call_log, top_k, setup_note

    # ---------- LLM call with cache, log and fallback ----------
    def _call(self, client: LLMClient, messages: list[dict], run_id: str) -> dict:
        key = self.cache.key(client.model, messages, {}) if self.cache else None
        resp = self.cache.get(key) if self.cache else None
        if resp is None:
            resp = client.chat(messages)
            if self.cache and client.provider != "extractive":
                self.cache.put(key, resp)
        if self.call_log:
            self.call_log.write({"run_id": run_id, "provider": resp.provider, "model": resp.model,
                                 "cached": resp.cached, "attempts": resp.attempts, "latency": resp.latency_seconds,
                                 "usage": resp.usage, "finish_reason": resp.finish_reason,
                                 "prompt_version": self.prompts.version, "messages": messages, "answer": resp.text})
        return {"text": resp.text, "provider": resp.provider, "model": resp.model, "usage": resp.usage,
                "latency_seconds": resp.latency_seconds, "attempts": resp.attempts, "cached": resp.cached,
                "finish_reason": resp.finish_reason, "response_id": resp.response_id}

    def generate(self, question: str, passages: list[dict], k: Optional[int] = None,
                 previous_answer: Optional[str] = None, problems: Optional[list[str]] = None,
                 run_id: str = "", file_names: Optional[dict] = None) -> dict:
        sources = self.prompts.select_sources(passages, k or self.top_k, file_names)
        if not sources:
            return {"sources": [], "draft": "", "status": "no_context", "llm": None, "error": None,
                    "prompt_version": self.prompts.version}
        messages = self.prompts.messages(question, sources, previous_answer, problems)
        status, error, llm = "ok", None, None
        try:
            llm = self._call(self.llm, messages, run_id)
            if self.llm.provider == "extractive":
                status = "extractive"             # configured (or no API key): validated like any answer
        except LLMError as exc:
            error = {"code": exc.code, "message": str(exc)[:500], "status": exc.status}
            log.warning("LLM call failed (%s): %s", exc.code, exc)
            if self.fallback is None:
                raise
            llm, status = self._call(self.fallback, messages, run_id), "fallback"
        return {"sources": [s.as_dict() for s in sources], "draft": llm["text"], "status": status,
                "llm": llm, "error": error, "prompt_version": self.prompts.version,
                "messages": messages, "regenerated": previous_answer is not None}

    # ---------- validation and references ----------
    @staticmethod
    def _sources(gen: dict) -> list[Source]:
        return [Source(**{k: v for k, v in s.items() if k != "pages"}) for s in gen.get("sources", [])]

    def validate(self, question: str, gen: dict) -> ValidationReport:
        sources = self._sources(gen)
        top = max((s.score for s in sources), default=0.0)
        return self.validator.validate(gen.get("draft", ""), sources, question, top)

    @staticmethod
    def _evidence_span(source: dict, answer_text: str, question: str = "") -> tuple[int, int, str, str]:
        """The sentence inside a source chunk that best matches the answer (absolute offsets),
        plus the heading it sits under (e.g. 'Discharge Medications').
        When the same fact appears twice (Findings and Impression), the sentence whose text and
        heading cover the question's terms wins [D-21]."""
        a_terms = set(tokens(answer_text))
        heading = (source.get("section") or "").split("|")[0].strip()
        best = (0.0, source["char_start"], source["char_start"] + len(source["text"]), source["text"], heading)
        for m in SENT.finditer(source["text"]):
            piece = m.group(0).strip()
            if HEADING.match(piece):
                heading = piece.rstrip(":")
                continue
            if len(piece) < 3:
                continue
            score = len(a_terms & set(tokens(piece))) / (len(set(tokens(piece))) or 1)
            if score > 0 and question:
                score += 0.5 * term_coverage(question, f"{piece} {heading}")
            if score > best[0]:
                lead = len(m.group(0)) - len(m.group(0).lstrip())
                start = source["char_start"] + m.start() + lead
                best = (score, start, start + len(piece), piece, heading)
        return best[1], best[2], best[3], best[4]

    def references(self, gen: dict, report: ValidationReport,
                   page_of: Optional[Callable[[str, int], Optional[int]]] = None,
                   question: str = "") -> list[dict]:
        """Supporting document references: the sources the answer cites (all sources if it cites none).
        Each reference is narrowed to the sentence that supports the answer, with its own page."""
        by_id = {s["sid"]: s for s in gen.get("sources", [])}
        ids = [i for i in report.cited_ids if i in by_id] or list(by_id)
        refs = []
        for i in ids:
            src = by_id[i]
            citing = " ".join(c.sentence for c in report.sentences if i in c.cited) or gen.get("draft", "")
            start, end, quote, heading = self._evidence_span(src, citing, question)
            p0 = page_of(src["doc_id"], start) if page_of else src["page_start"]
            p1 = page_of(src["doc_id"], max(end - 1, start)) if page_of else src["page_end"]
            refs.append({"id": i, "doc_id": src["doc_id"], "file_name": src["file_name"],
                         "document_type": src["document_type"], "section": src["section"],
                         "page_start": p0 or src["page_start"], "page_end": p1 or src["page_end"],
                         "chunk_id": src["chunk_id"], "score": src["score"], "char_start": start, "char_end": end,
                         "quote": quote[:400], "evidence_heading": heading, "chunk_pages": src["pages"],
                         "cited": i in report.cited_ids})
        return refs

    def describe(self) -> dict:
        return {"llm": self.llm.describe(), "fallback": self.fallback.describe() if self.fallback else None,
                "prompt_version": self.prompts.version, "top_k": self.top_k, "setup_note": self.setup_note}
