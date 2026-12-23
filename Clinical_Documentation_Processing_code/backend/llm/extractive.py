"""Offline 'LLM' that writes an answer by quoting the best source sentences, with [S#] tags.

No network, no key, no cost. Used when CNLP_LLM_PROVIDER=extractive, when the OpenRouter key
is missing, or as the fallback after OpenRouter errors. It produces the same answer format as
the real model, so the prompt, validation and reference code paths are identical.
"""
from __future__ import annotations

import re

from backend.agents.retrieval_agent import tokens
from backend.nlp.clinical_terms import term_coverage
from .base import LLMClient, LLMResponse

SOURCE_BLOCK = re.compile(r"^\[(S\d+)\]([^\n]*)\n(.*?)(?=^\[S\d+\]|\Z)", re.S | re.M)
SENT = re.compile(r"(?:[^\n.]|\.(?=\d))+\.?")
HEADING = re.compile(r"^[A-Za-z][A-Za-z /&()'-]{1,60}:$")
INSUFFICIENT = "The provided documents do not contain enough information to answer this question."
MIN_COVERAGE = 0.5          # share of the question's content terms a quoted sentence (+ heading) must cover
LIST_QUESTION = re.compile(r"^\s*(list|name)\b|\b(all|which)\b.*\b(medications|drugs|diagnoses|tests|results|"
                           r"criteria|findings|allergies|problems)\b", re.I)


def _title_like(sentence: str) -> bool:
    """Short line without numbers or end punctuation: a document title or label, not an answer."""
    s = sentence.strip()
    return len(s.split()) <= 4 and not re.search(r"\d", s) and not s.endswith((".", "!", "?"))


class ExtractiveLLM(LLMClient):
    provider = "extractive"
    model = "extractive-quote"

    def chat(self, messages: list[dict[str, str]], **params) -> LLMResponse:
        # the question + sources live in the first user turn (later turns may be a regenerate request)
        user = next((m["content"] for m in messages if m["role"] == "user" and "Question:" in m["content"]),
                    messages[-1]["content"] if messages else "")
        q = re.search(r"Question:\s*(.+)", user)
        question = q.group(1) if q else ""
        q_all = set(tokens(question))
        cands = []                                       # (coverage, sid, heading, sentence, raw overlap)
        for sid, header, body in SOURCE_BLOCK.findall(user.split("Answer the question")[0]):
            section = header.split("section:")[-1] if "section:" in header else ""
            current = section.split("|")[0].strip()      # first section of a packed chunk; updated by headings
            for m in SENT.finditer(body):
                s = m.group(0).strip()
                if HEADING.match(s):
                    current = s.rstrip(":")
                    continue
                if len(s) < 3:
                    continue
                # coverage of content terms decides; all question words (e.g. "result" ~ "Test Results")
                # break ties
                raw = len(q_all & set(tokens(f"{s} {current}"))) / (len(q_all) or 1)
                cands.append((term_coverage(question, f"{s} {current}"), sid, current, s, raw))
        seen, unique = set(), []
        # a bare title line ("Medication Order") never beats a sentence with content          [D-22]
        for c in sorted(cands, key=lambda x: (-x[0], _title_like(x[3]), -x[4])):
            if c[3] not in seen:
                seen.add(c[3])
                unique.append(c)
        if not unique or unique[0][0] < MIN_COVERAGE:    # not enough of the question is covered -> abstain [D-05]
            text = INSUFFICIENT
        elif LIST_QUESTION.search(question):              # every item under the best heading               [D-06]
            _, sid, heading, _, _ = unique[0]
            items = [c for c in cands if c[1] == sid and c[2] == heading][:10]
            text = " ".join(f"{c[3].rstrip('.')}. [{c[1]}]" for c in items)
        else:
            top = unique[0][0]
            picked = [c for c in unique[:2] if c[0] >= 0.75 * top]
            text = " ".join(f"{c[3].rstrip('.')}. [{c[1]}]" for c in picked)
        return LLMResponse(text=text, model=self.model, provider=self.provider,
                           usage={"prompt_tokens": len(user.split()), "completion_tokens": len(text.split()),
                                  "estimated": True})
