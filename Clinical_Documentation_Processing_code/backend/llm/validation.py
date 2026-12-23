"""Basic answer validation for generated clinical answers.

Checks (all deterministic, no second LLM call):
  non_empty            the model returned text
  has_citations        an answerable reply cites at least one [S#] source
  citations_valid      every cited [S#] exists in the prompt
  numbers_supported    every number in the answer (dose, value, date, BP) appears in a cited source
                       or in the question - the main guard against hallucinated clinical values
  sentence_support     share of sentences whose content words are found in the sources they cite
                       (>= CNLP_RAG_MIN_SUPPORT)
An explicit "not enough information" reply is valid but not answerable.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from backend.agents.retrieval_agent import tokens
from .prompts import Source

TAG_GROUP = re.compile(r"\[\s*(S\d+(?:\s*[,;]\s*S\d+)*)\s*\]")
# sentence ends: after . ! ? (unless a [S#] tag follows) or after a closing [S#] tag
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?!\[S)|(?<=\])\s+(?!\[S)|\n+")
NUMBER = re.compile(r"\d+(?:[.,/:]\d+)*")


@dataclass
class SentenceCheck:
    sentence: str
    cited: list[str]
    support: float
    supported: bool
    unsupported_numbers: list[str] = field(default_factory=list)


@dataclass
class ValidationReport:
    valid: bool
    answerable: bool
    confidence: float
    problems: list[str]
    cited_ids: list[str]
    invalid_ids: list[str]
    unsupported_numbers: list[str]
    support_ratio: float
    sentences: list[SentenceCheck]
    checks: dict[str, bool]

    def as_dict(self) -> dict:
        return asdict(self)


def _numbers(text: str) -> set[str]:
    return {n.rstrip(".,") for n in NUMBER.findall(text)}


def _same_number(n: str, pool: set[str]) -> bool:
    if n in pool:
        return True
    try:
        v = float(n.replace(",", ""))
        return any(abs(float(p.replace(",", "")) - v) < 1e-9 for p in pool if re.fullmatch(r"[\d.,]+", p))
    except ValueError:
        return False


class AnswerValidator:
    def __init__(self, min_support: float = 0.5, insufficient_marker: str = "do not contain enough information"):
        self.min_support = min_support
        self.marker = insufficient_marker.lower()

    @staticmethod
    def cited(text: str) -> list[str]:
        ids = []
        for group in TAG_GROUP.findall(text):
            ids += [x.strip() for x in re.split(r"[,;]", group)]
        return list(dict.fromkeys(ids))

    def validate(self, answer: str, sources: list[Source], question: str = "",
                 retrieval_score: float = 0.0) -> ValidationReport:
        by_id = {s.sid: s for s in sources}
        answer = (answer or "").strip()
        cited = self.cited(answer)
        invalid = [c for c in cited if c not in by_id]
        answerable = self.marker not in answer.lower()
        q_numbers = _numbers(question)

        checks: list[SentenceCheck] = []
        for sent in [s.strip() for s in SENT_SPLIT.split(answer) if s.strip()]:
            ids = [c for c in self.cited(sent) if c in by_id]
            body = TAG_GROUP.sub("", sent).strip()
            if not body:
                continue
            words = {t for t in tokens(body) if not t[0].isdigit()}
            src_text = " ".join(by_id[i].text for i in ids)
            src_words = set(tokens(src_text))
            support = len(words & src_words) / len(words) if words else 1.0
            pool = _numbers(src_text) | q_numbers
            bad_nums = [n for n in _numbers(body) if not _same_number(n, pool)]
            short = len(words) <= 2 and not bad_nums
            checks.append(SentenceCheck(body, ids, round(support, 3),
                                        bool(ids) and support >= 0.5 and not bad_nums or short, bad_nums))

        unsupported_numbers = sorted({n for c in checks for n in c.unsupported_numbers})
        ratio = round(sum(c.supported for c in checks) / len(checks), 3) if checks else 0.0
        result = {
            "non_empty": bool(answer),
            "has_citations": bool(cited) or not answerable,
            "citations_valid": not invalid,
            "numbers_supported": not unsupported_numbers or not answerable,
            "sentence_support": ratio >= self.min_support or not answerable,
        }
        problems = []
        if not result["non_empty"]:
            problems.append("The answer is empty.")
        if not result["has_citations"]:
            problems.append("No [S#] source tags were given.")
        if invalid:
            problems.append(f"Cited sources that do not exist: {', '.join(invalid)}.")
        if not result["numbers_supported"]:
            problems.append(f"Numbers not found in the cited sources: {', '.join(unsupported_numbers)}.")
        if not result["sentence_support"]:
            weak = [c.sentence[:80] for c in checks if not c.supported][:3]
            problems.append(f"Only {ratio:.0%} of sentences are supported by the sources they cite "
                            f"(need {self.min_support:.0%}). Unsupported: {weak}")
        valid = all(result.values())
        evidence = max(0.0, min(1.0, retrieval_score / 0.6)) if retrieval_score else 0.0
        confidence = 0.0 if not (valid and answerable) else round(
            0.45 * ratio + 0.2 * result["numbers_supported"] + 0.15 * result["citations_valid"] + 0.2 * evidence, 4)
        return ValidationReport(valid, answerable, confidence, problems, cited, invalid, unsupported_numbers,
                                ratio, checks, result)
