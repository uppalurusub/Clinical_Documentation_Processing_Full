"""Clinical term handling shared by retrieval, answering and validation.

expand_query()   "What was the blood pressure?" -> adds "BP"; "BP?" -> adds "blood pressure"   [D-04]
content_terms()  question/evidence terms (stemmed) without generic question words, with
                 abbreviations mapped to one canonical form                                   [D-05]
term_coverage()  share of a question's content terms found in a piece of evidence
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from backend.agents.retrieval_agent import stem, tokens
from backend.core.config_loader import load_yaml
from backend.core.paths import CONFIG_DIR


@lru_cache(maxsize=4)
def _load(config_dir: str = str(CONFIG_DIR)) -> tuple[dict[str, str], frozenset]:
    path = Path(config_dir) / "abbreviations.yaml"
    if not path.exists():
        return {}, frozenset()
    data = load_yaml(path)
    abbr = {k.lower(): v.lower() for k, v in (data.get("abbreviations") or {}).items()}
    generic = frozenset(stem(w.lower()) for w in data.get("generic_question_words", []))
    return abbr, generic


def expand_query(text: str) -> str:
    """Append the expansion of every abbreviation in the text, and the abbreviation of every
    expansion, so both forms can match."""
    abbr, _ = _load()
    low = text.lower()
    extra = []
    for short, long in abbr.items():
        if re.search(rf"\b{re.escape(short)}\b", low) and long not in low:
            extra.append(long)
        elif long in low and not re.search(rf"\b{re.escape(short)}\b", low):
            extra.append(short.upper())
    return f"{text} ({'; '.join(extra)})" if extra else text


def _canonical(text: str) -> str:
    """Replace long forms with their abbreviation so both spellings give the same token."""
    abbr, _ = _load()
    low = text.lower()
    for short, long in sorted(abbr.items(), key=lambda kv: -len(kv[1])):
        low = low.replace(long, f" {short} ")
    return low


def content_terms(text: str) -> set[str]:
    _, generic = _load()
    return {t for t in tokens(_canonical(text)) if len(t) >= 2 and t not in generic and not t[0].isdigit()}


def _same(a: str, b: str) -> bool:
    """Terms match exactly, or share a 5-letter prefix ("exclud" ~ "exclusion")."""
    return a == b or (len(a) >= 5 and len(b) >= 5 and a[:5] == b[:5])


def term_coverage(question: str, evidence: str) -> float:
    q = content_terms(question)
    if not q:
        return 1.0
    ev = content_terms(evidence)
    return sum(any(_same(t, e) for e in ev) for t in q) / len(q)
