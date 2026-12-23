"""AG-3 Retrieval Agent.

Phase 1 baseline: sentence-level chunks + token-overlap scoring (no extra libraries).
Phase 3 swaps in sentence-transformers + FAISS with the index saved under outputs/index/.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from .contracts import BaseAgent, Chunk, DocumentState

STOPWORDS = set("""a an the of to in on for and or is was were be been with at by from as
what which who whom when where how did does do patient patients this that it its are""".split())
TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def stem(t: str) -> str:
    """Crude suffix stripper so 'discharged'/'discharge' and 'results'/'result' match."""
    for suf in ("ing", "ed", "es", "s"):
        if len(t) > 4 and t.endswith(suf):
            t = t[: -len(suf)]
            break
    return t[:-1] if len(t) > 4 and t.endswith("e") else t


def tokens(text: str) -> list[str]:
    return [stem(t) for t in TOKEN.findall(text.lower()) if t not in STOPWORDS]


class RetrievalAgent(BaseAgent):
    agent_id = "AG-3"
    name = "Retrieval Agent"

    def __init__(self, top_k: int = 3):
        self.top_k = top_k

    @staticmethod
    def chunk(state: DocumentState) -> list[Chunk]:
        chunks = []
        for s_idx, sec in enumerate(state.sections):
            # sentence-like pieces; a dot followed by a digit (7.8) does not end a sentence
            for c_idx, m in enumerate(re.finditer(r"(?:[^\n.]|\.(?=\d))+\.?", state.raw_text[sec.start:sec.end])):
                piece = m.group(0).strip()
                if len(piece) < 3 or piece.rstrip(":").strip().lower() == sec.name.lower():
                    continue                  # skip empty bits and header-only lines
                start = sec.start + m.start()
                chunks.append(Chunk(f"{state.doc_id}-s{s_idx}-c{c_idx}", sec.name, piece, start, start + len(m.group(0))))
            # whole-section chunk, used when the question names the section ("discharge medications")
            chunks.append(Chunk(f"{state.doc_id}-s{s_idx}-sec", sec.name,
                                state.raw_text[sec.start:sec.end].strip(), sec.start, sec.end))
        return chunks

    def run(self, state: DocumentState) -> DocumentState:
        if not state.question:
            return state
        chunks = self.chunk(state)
        q = Counter(tokens(state.question))
        df = Counter(t for c in chunks for t in set(tokens(c.text)))
        n = max(len(chunks), 1)
        for c in chunks:
            ct = Counter(tokens(c.text)) + Counter(tokens(c.section))
            score = sum(math.log(1 + n / df.get(t, 1)) for t in q if t in ct)
            if c.chunk_id.endswith("-sec"):
                sec_tokens = set(tokens(c.section))
                # boost a whole section only when the question names it; otherwise prefer sentences
                score *= 2.0 if sec_tokens and sec_tokens <= set(q) else 0.9
            c.score = round(score, 4)
        ranked = sorted(chunks, key=lambda c: (-c.score, len(c.text)))
        state.retrieved_chunks = [c for c in ranked if c.score > 0][: self.top_k]
        return state
